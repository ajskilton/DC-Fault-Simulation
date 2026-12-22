#!/usr/bin/env python3
"""Generic DC network -> SPICE netlist generator (LTspice / ngspice).

The network (converters, passive buses, cable lines, faults, earthing and
simulation settings) is described in a YAML or JSON file. Every value has a
default in DEFAULTS below; the config file only needs what differs.

Component models follow the existing study:
  * VSC_1KM_CABLE.asc: split DC link 2 x 2 mF, midpoint earthed, freewheel
    diodes D1 (mid->P) and D2 (N->mid), +/-1 kV initial, NER midpoint->sheath.
  * Cable pi section (Nexans AL MV11 1C 35 mm2 11 kV, per km): series
    L 439.3 uH + R 0.028 ohm on each pole, C 0.37 uF P-sheath and sheath-N at
    each section end, sheath series R 0.1 ohm.
  * dc3t_grid.py / dc3t_npc.py: 2-level diode bridge or NPC diode network,
    8 mH choke, 784 V phase-peak source, IGBTs blocked.

Usage:
  python netgen.py configs/ring.yaml                       # -> out/ring.cir
  python netgen.py configs/ring.yaml --dialect ngspice
  python netgen.py configs/ring.yaml --set lines.L12.length_km=20
  python netgen.py configs/ring.yaml --sweep converter_defaults.ner_ohm=0.1,1,10 \
                                     --sweep faults.F1.type=PP,PG
"""
import argparse
import copy
import itertools
import json
import os
import re
import sys

try:
    import yaml
except ImportError:  # JSON configs still work without PyYAML
    yaml = None

# --------------------------------------------------------------------------
# Defaults. Any key can be overridden in the config file or with --set.
# --------------------------------------------------------------------------
DEFAULTS = {
    "name": None,                     # output file stem; default = config file stem
    "title": "DC network fault study",
    "dialect": "ltspice",             # ltspice | ngspice
    "system": {
        "v_pole": 1000.0,             # initial pole-to-midpoint voltage [V] (cable ICs)
    },
    "sim": {
        "tstop": 10e-3,               # [s]
        "tstep": 1e-7,                # print step [s]
        "tmax": 1e-7,                 # max internal step [s]; 1e-6 overshoots
                                      # diode turn-on peaks in ngspice (I2t unaffected)
        "uic": True,                  # start from element ICs (no operating point)
        "options": {},                # extra .options, e.g. {reltol: 1e-4}
    },
    "models": {
        # Same text is valid in LTspice and ngspice; equals the LTspice default
        # diode used in VSC_1KM_CABLE.asc. Avoid Rs in ngspice with the bridge
        # models: it produced non-physical MA spikes in @d[id] (verified).
        # LTspice-only ideal diode alternative: "D(Ron=1m Roff=10Meg Vfwd=0.7)".
        "diode": "D(Is=1e-14 N=1)",
        # Resistor across every diode (off-state leakage, as GOFF = 1e-7 S in
        # dc3t_fault_sim.py). Keeps NPC inner nodes defined when all diodes
        # are off. None = omit.
        "diode_r_off": 1e7,
        # Series resistor in every diode used as its current sensor
        # (RM<name without D>, see Netlist.D). ngspice's @d[id] output showed
        # non-physical kA-MA spikes lasting ~0.1 us at bridge commutations
        # (KCL at the AC node violated, node voltages unaffected); the resistor
        # current is computed from the solved node voltages and has none.
        # 1e-5 and 1e-4 failed ("timestep too small" at an NPC switch node) in
        # some NPC cases; 1e-3 ran all 531 cases of validation/rerun_studies.py.
        # 1 mOhm is also the on-resistance of the earlier PWL-diode solver.
        # None = no sensor, use @d[id] / I(D).
        "diode_ammeter_r": 1e-3,
        "switch": "SW(Ron=1u Roff=1G Vt=0.5 Vh=0)",
    },
    "cables": {
        "nexans_al_35": {             # Nexans AL MV11 1C 35 mm2 11 kV, per km
            "L_per_km": 439.3e-6,     # series inductance per pole [H/km]
            "R_per_km": 0.028,        # series resistance per pole [ohm/km]
            "C_end_per_km": 0.37e-6,  # pole-sheath C at EACH end of a section [F/km]
            "R_sheath_per_km": 0.1,   # sheath series resistance [ohm/km]
            "L_sheath_per_km": 0.0,   # sheath series inductance [H/km] (0 = omitted)
        },
    },
    "line_defaults": {
        "cable": "nexans_al_35",
        "pi_per_km": 1.0,             # pi sections per km (1 = 1 km sections)
        # Line-terminal ammeters on P, N, S at both ends (current + = bus -> line):
        #   resistor: R = ammeter_r (as dc3t_fault_sim.py); current I(RI_<line>_<a|b><P|N|S>)
        #   vsource : 0 V source;  current I(VI_<line>_<a|b><P|N|S>). In ngspice use
        #             sim.options.method=gear with vsource (trapezoidal stalls at t = 0).
        "ammeter": "resistor",
        "ammeter_r": 1e-5,
    },
    "converter_defaults": {
        "type": "capacitor",          # capacitor | bridge2l | npc
        "v_pole": None,               # None -> system.v_pole
        "c_pole": 2e-3,               # DC-link capacitance per pole [F]
        "ner_ohm": 1.0,               # midpoint -> sheath bus
        "midpoint_earth_ohm": 0.0,    # 0 = midpoint is the earth node
        "sheath_earth_ohm": None,     # optional direct sheath-bus -> earth resistor
        "freewheel_diodes": True,     # capacitor type: D1 mid->P, D2 N->mid
        # AC side (bridge2l, npc)
        "v_phase_pk": 784.0,          # phase-to-star peak [V]
        "l_choke": 8e-3,              # per-phase choke [H]
        "r_source": 0.01,             # source series resistance [ohm]
        "f": 50.0,                    # [Hz]
        "alpha_deg": 0.0,             # phase-a angle at t = 0 [deg]
        "star_earthed": True,         # False -> star to earth via 1 Mohm
    },
    "bus_defaults": {
        "sheath_earth_ohm": None,     # passive bus sheath -> earth (None = floating)
    },
    "fault_defaults": {
        "type": "PP",                 # PP (P-N), PG (P-sheath), NG (N-sheath), PE (P-earth), NE (N-earth)
        "r_ohm": 1.0,
        "t_on": 0.0,                  # 0 = present from t = 0 (plain resistor)
        "t_off": None,                # optional clearing time [s]
    },
    "measure": {
        "diodes": True,               # LTspice .meas: peak and I2t per diode
    },
    "converters": {},
    "buses": {},
    "lines": {},
    "faults": {},
}

FAULT_PAIRS = {"PP": ("P", "N"), "PG": ("P", "S"), "NG": ("N", "S"),
               "PE": ("P", "0"), "NE": ("N", "0")}

_SUFFIX = {"t": 1e12, "g": 1e9, "meg": 1e6, "k": 1e3, "m": 1e-3, "u": 1e-6,
           "µ": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15}


# --------------------------------------------------------------------------
# Config handling
# --------------------------------------------------------------------------
def num(x):
    """Number from int/float or SPICE-style string ('439.3u', '2m', '1meg')."""
    if x is None or isinstance(x, bool):
        return x
    if isinstance(x, (int, float)):
        return float(x)
    s = str(x).strip().lower()
    m = re.fullmatch(r"([-+]?[0-9]*\.?[0-9]+(?:e[-+]?[0-9]+)?)(meg|[tgkmuµnpf])?[a-z]*", s)
    if not m:
        raise ValueError(f"cannot parse number: {x!r}")
    return float(m.group(1)) * (_SUFFIX[m.group(2)] if m.group(2) else 1.0)


def deep_merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def load_config(path):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if path.lower().endswith(".json"):
        data = json.loads(text)
    else:
        if yaml is None:
            raise SystemExit("PyYAML not installed: pip install pyyaml, or use a .json config")
        data = yaml.safe_load(text)
    cfg = deep_merge(DEFAULTS, data or {})
    if not cfg["name"]:
        cfg["name"] = os.path.splitext(os.path.basename(path))[0]
    return cfg


def parse_scalar(s):
    if yaml is not None:
        return yaml.safe_load(s)
    try:
        return json.loads(s)
    except ValueError:
        return s


def set_path(cfg, dotted, value):
    keys = dotted.split(".")
    d = cfg
    for k in keys[:-1]:
        if d.get(k) is None:
            d[k] = {}
        d = d[k]
    d[keys[-1]] = value


# --------------------------------------------------------------------------
# Netlist builder
# --------------------------------------------------------------------------
def fmt(x):
    return f"{x:.6g}"


def safe(name):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", str(name)):
        raise ValueError(f"name {name!r}: use letters, digits and _ (start with a letter)")
    return str(name)


class Netlist:
    def __init__(self, dialect, diode_r_off=None, diode_ammeter_r=None):
        self.dialect = dialect
        self.diode_r_off = diode_r_off
        self.diode_ammeter_r = diode_ammeter_r
        self.diode_sensor = {}        # diode name -> sensing resistor name
        self.lines = []
        self.diodes = []
        self.count = {}

    def comment(self, text=""):
        self.lines.append(f"* {text}" if text else "*")

    def _name(self, prefix, tag):
        n = f"{prefix}{tag}"
        k = self.count.get(n, 0)
        self.count[n] = k + 1
        return n if k == 0 else f"{n}_{k}"

    def R(self, tag, a, b, r):
        self.lines.append(f"{self._name('R', tag)} {a} {b} {fmt(r)}")

    def C(self, tag, a, b, c, ic=None):
        s = f"{self._name('C', tag)} {a} {b} {fmt(c)}"
        if ic is not None:
            s += f" IC={fmt(ic)}"
        self.lines.append(s)

    def L(self, tag, a, b, l, ic=None):
        s = f"{self._name('L', tag)} {a} {b} {fmt(l)}"
        if ic is not None:
            s += f" IC={fmt(ic)}"
        if self.dialect == "ltspice":
            s += " Rser=0"            # LTspice otherwise adds 1 mohm
        self.lines.append(s)

    def D(self, tag, anode, cathode):
        n = self._name("D", tag)
        if self.diode_ammeter_r:
            mid = f"{n}_m"
            self.lines.append(f"{n} {anode} {mid} DFW")
            rs = f"RM{n[1:]}"
            self.lines.append(f"{rs} {mid} {cathode} {fmt(self.diode_ammeter_r)}")
            self.diode_sensor[n] = rs
        else:
            self.lines.append(f"{n} {anode} {cathode} DFW")
        self.diodes.append(n)
        if self.diode_r_off:
            self.R(f"{tag}_off", anode, cathode, self.diode_r_off)

    def V(self, tag, a, b, spec):
        n = self._name("V", tag)
        self.lines.append(f"{n} {a} {b} {spec}")
        return n

    def S(self, tag, a, b, ca, cb):
        self.lines.append(f"{self._name('S', tag)} {a} {b} {ca} {cb} SWF")


def conv_nodes(T):
    return {"P": f"{T}_P", "N": f"{T}_N", "S": f"{T}_S"}


def add_converter(nl, T, p, v_sys):
    T = safe(T)
    t = p["type"]
    vp = num(p["v_pole"]) if p["v_pole"] is not None else v_sys
    P, N, S = f"{T}_P", f"{T}_N", f"{T}_S"
    mid_r = num(p["midpoint_earth_ohm"])
    M = "0"
    nl.comment(f"--- converter {T}: type={t} v_pole={fmt(vp)} c_pole={fmt(num(p['c_pole']))} "
               f"NER={fmt(num(p['ner_ohm']))}")
    if mid_r:
        M = f"{T}_M"
        nl.R(f"{T}_MID", M, "0", mid_r)
    nl.C(f"{T}_DCP", P, M, num(p["c_pole"]), vp)
    nl.C(f"{T}_DCN", M, N, num(p["c_pole"]), vp)
    nl.R(f"{T}_NER", M, S, num(p["ner_ohm"]))
    if p.get("sheath_earth_ohm") is not None:
        nl.R(f"{T}_SE", S, "0", num(p["sheath_earth_ohm"]))

    if t == "capacitor":
        if p["freewheel_diodes"]:
            nl.D(f"{T}_D1", M, P)
            nl.D(f"{T}_D2", N, M)
        return
    if t not in ("bridge2l", "npc"):
        raise ValueError(f"converter {T}: unknown type {t!r}")

    star = M
    if not p["star_earthed"]:
        star = f"{T}_star"
        nl.R(f"{T}_STAR", star, "0", 1e6)
    for k, ph in enumerate("abc"):
        x, src, vs = f"{T}_{ph}", f"{T}_src{ph}", f"{T}_vs{ph}"
        if t == "bridge2l":
            nl.D(f"{T}_Du{ph}", x, P)
            nl.D(f"{T}_Dl{ph}", N, x)
        else:
            u, l = f"{T}_u{ph}", f"{T}_l{ph}"
            nl.D(f"{T}_D1{ph}", u, P)
            nl.D(f"{T}_D2{ph}", x, u)
            nl.D(f"{T}_D3{ph}", l, x)
            nl.D(f"{T}_D4{ph}", N, l)
            nl.D(f"{T}_Dc1{ph}", M, u)
            nl.D(f"{T}_Dc2{ph}", l, M)
        nl.L(f"{T}_CH{ph}", x, src, num(p["l_choke"]), ic=0)
        nl.R(f"{T}_RS{ph}", src, vs, num(p["r_source"]))
        phase = num(p["alpha_deg"]) - 120.0 * k
        nl.V(f"{T}_AC{ph}", vs, star,
             f"SIN(0 {fmt(num(p['v_phase_pk']))} {fmt(num(p['f']))} 0 0 {fmt(phase)})")


def add_bus(nl, B, p):
    if p.get("sheath_earth_ohm") is not None:
        nl.comment(f"--- bus {B}: sheath earthed via {fmt(num(p['sheath_earth_ohm']))} ohm")
        nl.R(f"{B}_SE", f"{B}_S", "0", num(p["sheath_earth_ohm"]))


def add_span(nl, tag, A, B, length, cab, pi_per_km, shunt, sec_counter):
    """Cascade of pi sections from node prefix A to node prefix B (A/B + P,N,S).
    Shunt C at each section end is added to `shunt` (node prefix -> F) and
    written once per node, so adjacent sections share one capacitor."""
    n = max(1, int(round(length * pi_per_km)))
    seg = length / n
    Ls, Rs = num(cab["L_per_km"]) * seg, num(cab["R_per_km"]) * seg
    Cs, Rsh = num(cab["C_end_per_km"]) * seg, num(cab["R_sheath_per_km"]) * seg
    Lsh = num(cab.get("L_sheath_per_km") or 0.0) * seg
    prev = A
    for k in range(n):
        nxt = B if k == n - 1 else f"{tag}_k{sec_counter[0] + 1}_"
        sec_counter[0] += 1
        i = sec_counter[0]
        for c in "PN":
            mid = f"{tag}_m{i}{c}"
            nl.L(f"{tag}_{i}{c}", prev + c, mid, Ls, ic=0)
            nl.R(f"{tag}_{i}{c}", mid, nxt + c, Rs)
        if Lsh > 0:
            nl.L(f"{tag}_{i}S", prev + "S", f"{tag}_m{i}S", Lsh, ic=0)
            nl.R(f"{tag}_{i}S", f"{tag}_m{i}S", nxt + "S", Rsh)
        else:
            nl.R(f"{tag}_{i}S", prev + "S", nxt + "S", Rsh)
        for x in (prev, nxt):
            shunt[x] = shunt.get(x, 0.0) + Cs
        prev = nxt
    return n, seg


def diode_vector(nl, d):
    """ngspice vector holding the current of diode d (anode -> cathode)."""
    if d in nl.diode_sensor:
        return f"@{nl.diode_sensor[d].lower()}[i]"
    return f"@{d.lower()}[id]"


def build(cfg):
    dialect = cfg["dialect"]
    if dialect not in ("ltspice", "ngspice"):
        raise ValueError("dialect must be ltspice or ngspice")
    nl = Netlist(dialect, num(cfg["models"].get("diode_r_off")),
                 num(cfg["models"].get("diode_ammeter_r")))
    v_sys = num(cfg["system"]["v_pole"])

    convs = {safe(k): deep_merge(cfg["converter_defaults"], v or {})
             for k, v in (cfg["converters"] or {}).items()}
    lines = {safe(k): deep_merge(cfg["line_defaults"], v or {})
             for k, v in (cfg["lines"] or {}).items()}
    faults = {safe(k): deep_merge(cfg["fault_defaults"], v or {})
              for k, v in (cfg["faults"] or {}).items()}
    buses = {safe(k): deep_merge(cfg["bus_defaults"], v or {})
             for k, v in (cfg["buses"] or {}).items()}
    for ln in lines.values():
        for end in ("from", "to"):
            b = safe(ln[end])
            if b not in convs and b not in buses:
                buses[b] = copy.deepcopy(cfg["bus_defaults"])
    if not convs:
        raise ValueError("no converters defined")

    head = [f"* {cfg['title']}", f"* generated by netgen.py from config '{cfg['name']}'",
            f"* dialect: {dialect}", "*", "* Resolved configuration:"]
    head += ["*   " + s for s in json.dumps(
        {k: cfg[k] for k in ("system", "sim", "cables", "converters", "buses", "lines", "faults")},
        default=str, indent=1).split("\n")]
    nl.lines.extend(head)
    nl.comment()

    for T, p in convs.items():
        add_converter(nl, T, p, v_sys)
    for B, p in buses.items():
        add_bus(nl, B, p)

    # fault positions per line: fraction in (0,1) -> internal node
    line_breaks = {k: [] for k in lines}
    for F, f in faults.items():
        if f.get("line"):
            ln = safe(f["line"])
            if ln not in lines:
                raise ValueError(f"fault {F}: unknown line {ln}")
            L = num(lines[ln]["length_km"])
            if f.get("km") is not None:
                pos = num(f["km"]) / L
            else:
                pos = num(f.get("position", 0.5))
            if not 0.0 <= pos <= 1.0:
                raise ValueError(f"fault {F}: position outside line {ln}")
            f["_pos"] = pos
            if 0.0 < pos < 1.0:
                line_breaks[ln].append(pos)

    fault_nodes = {}
    for ln, p in lines.items():
        A, B = safe(p["from"]), safe(p["to"])
        L = num(p["length_km"])
        cab_name = p["cable"]
        if cab_name not in cfg["cables"]:
            raise ValueError(f"line {ln}: unknown cable {cab_name}")
        cab = cfg["cables"][cab_name]
        ppk = num(p["pi_per_km"])
        nl.comment(f"--- line {ln}: {A} -> {B}, {fmt(L)} km, cable {cab_name}, {fmt(ppk)} pi/km")
        ends = {}
        for side, bus in (("a", A), ("b", B)):
            pre = f"{ln}_{side}_"
            ends[side] = pre
            for c in "PNS":
                if p["ammeter"] == "vsource":
                    nl.V(f"I_{ln}_{side}{c}", f"{bus}_{c}", pre + c, "0")
                elif p["ammeter"] == "resistor":
                    nl.R(f"I_{ln}_{side}{c}", f"{bus}_{c}", pre + c, num(p["ammeter_r"]))
                else:
                    raise ValueError(f"line {ln}: ammeter must be resistor or vsource")
        brks = sorted(set(line_breaks[ln]))
        pts = [0.0] + brks + [1.0]
        names = [ends["a"]] + [f"{ln}_x{j + 1}_" for j in range(len(brks))] + [ends["b"]]
        counter = [0]
        shunt = {}
        for j in range(len(pts) - 1):
            n, seg = add_span(nl, ln, names[j], names[j + 1], (pts[j + 1] - pts[j]) * L,
                              cab, ppk, shunt, counter)
            nl.comment(f"    span {fmt(pts[j] * L)}-{fmt(pts[j + 1] * L)} km: {n} x {fmt(seg)} km")
        for x, cx in shunt.items():
            tagx = x[len(ln) + 1:-1]
            nl.C(f"{ln}_{tagx}PS", x + "P", x + "S", cx, v_sys)
            nl.C(f"{ln}_{tagx}SN", x + "S", x + "N", cx, v_sys)
        pos_node = {0.0: ends["a"], 1.0: ends["b"]}
        pos_node.update({b: names[j + 1] for j, b in enumerate(brks)})
        fault_nodes[ln] = pos_node

    if faults:
        nl.comment("--- faults")
    need_switch = False
    for F, f in faults.items():
        typ = f["type"].upper()
        if typ not in FAULT_PAIRS:
            raise ValueError(f"fault {F}: type must be one of {list(FAULT_PAIRS)}")
        if f.get("line"):
            pre = fault_nodes[safe(f["line"])][f["_pos"]]
            where = f"line {f['line']} at {fmt(f['_pos'] * num(lines[safe(f['line'])]['length_km']))} km"
        elif f.get("bus"):
            pre = safe(f["bus"]) + "_"
            where = f"bus {f['bus']}"
        else:
            raise ValueError(f"fault {F}: give line (+position or km) or bus")
        ca, cb = FAULT_PAIRS[typ]
        a = pre + ca
        b = "0" if cb == "0" else pre + cb
        r = num(f["r_ohm"])
        t_on, t_off = num(f["t_on"]) or 0.0, num(f.get("t_off"))
        nl.comment(f"fault {F}: {typ} at {where}, R={fmt(r)} ohm, t_on={fmt(t_on)} s"
                   + (f", t_off={fmt(t_off)} s" if t_off else ""))
        if t_on <= 0 and not t_off:
            nl.R(f"F_{F}", a, b, r)
        else:
            need_switch = True
            x, ctl = f"{F}_sw", f"{F}_ctl"
            nl.R(f"F_{F}", a, x, r)
            nl.S(f"F_{F}", x, b, ctl, "0")
            pts = [(0.0, 1.0 if t_on <= 0 else 0.0)]
            if t_on > 0:
                pts += [(t_on, 0.0), (t_on + 1e-9, 1.0)]
            if t_off:
                pts += [(t_off, 1.0), (t_off + 1e-9, 0.0)]
            nl.V(f"F_{F}_ctl", ctl, "0", "PWL(" + " ".join(f"{t:.12g} {v:g}" for t, v in pts) + ")")

    nl.comment()
    nl.lines.append(f".model DFW {cfg['models']['diode']}")
    if need_switch:
        nl.lines.append(f".model SWF {cfg['models']['switch']}")
    sim = cfg["sim"]
    opts = sim.get("options") or {}
    if opts:
        nl.lines.append(".options " + " ".join(f"{k}={v}" for k, v in opts.items()))
    nl.lines.append(f".tran {fmt(num(sim['tstep']))} {fmt(num(sim['tstop']))} 0 "
                    f"{fmt(num(sim['tmax']))}" + (" uic" if sim["uic"] else ""))
    if dialect == "ltspice" and cfg["measure"].get("diodes"):
        for d in nl.diodes:
            i = f"I({nl.diode_sensor[d]})" if d in nl.diode_sensor else f"I({d})"
            nl.lines.append(f".meas TRAN ipk_{d} MAX {i}")
            nl.lines.append(f".meas TRAN i2t_{d} INTEG {i}*{i}")
    if dialect == "ngspice":
        nl.lines.append(".save all " + " ".join(diode_vector(nl, d) for d in nl.diodes))
    nl.lines.append(".end")
    return "\n".join(nl.lines) + "\n", nl


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config", help="YAML or JSON network description")
    ap.add_argument("-o", "--outdir", default="out", help="output folder (default: out)")
    ap.add_argument("--dialect", choices=["ltspice", "ngspice"], help="override config dialect")
    ap.add_argument("--set", action="append", default=[], metavar="PATH=VALUE",
                    help="override one value, e.g. lines.L12.length_km=20 (repeatable)")
    ap.add_argument("--sweep", action="append", default=[], metavar="PATH=V1,V2,..",
                    help="write one netlist per combination (repeatable)")
    args = ap.parse_args(argv)

    cfg = load_config(args.config)
    if args.dialect:
        cfg["dialect"] = args.dialect
    for s in args.set:
        k, v = s.split("=", 1)
        set_path(cfg, k, parse_scalar(v))

    sweeps = []
    for s in args.sweep:
        k, v = s.split("=", 1)
        sweeps.append((k, [parse_scalar(x) for x in v.split(",")]))

    os.makedirs(args.outdir, exist_ok=True)
    ext = ".cir"
    combos = list(itertools.product(*[vals for _, vals in sweeps])) if sweeps else [()]
    for combo in combos:
        c = copy.deepcopy(cfg)
        suffix = ""
        for (k, _), v in zip(sweeps, combo):
            set_path(c, k, v)
            suffix += f"__{k.split('.')[-1]}-{v}"
        stem = re.sub(r"[^A-Za-z0-9_.\-]", "_", c["name"] + suffix)
        text, nl = build(c)
        path = os.path.join(args.outdir, stem + ext)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(f"{path}: {len(nl.lines)} lines, {len(nl.diodes)} diodes")


if __name__ == "__main__":
    sys.exit(main())
