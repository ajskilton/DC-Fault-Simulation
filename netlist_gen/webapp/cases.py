"""Case construction shared by the local server (sim.py) and the in-browser
build (Pyodide): resolve a sparse config against netgen.DEFAULTS, build the
ngspice netlist with netgen.build() and list the vectors to save.
Standard library only, so it runs in Pyodide without numpy.
"""
import copy
import re

import netgen


# --------------------------------------------------------------------------
# Signal catalogue
# --------------------------------------------------------------------------
def build_case(cfg, control=True):
    """Resolve a user config (sparse, as in a YAML file) against DEFAULTS, build
    the ngspice netlist with netgen, and list the signals to save."""
    full = netgen.deep_merge(netgen.DEFAULTS, cfg)
    full.pop("layout", None)
    if not full.get("name"):
        full["name"] = "webapp"
    full["dialect"] = "ngspice"
    text, nl = netgen.build(copy.deepcopy(full))

    sigs = []  # dicts: id (raw vector name), label, group, unit, kind, extra

    def add(raw, label, group, unit, kind, **extra):
        sigs.append(dict(id=raw.lower(), label=label, group=group, unit=unit, kind=kind, **extra))

    convs = {netgen.safe(k): netgen.deep_merge(full["converter_defaults"], v or {})
             for k, v in (full["converters"] or {}).items()}
    lines = {netgen.safe(k): netgen.deep_merge(full["line_defaults"], v or {})
             for k, v in (full["lines"] or {}).items()}
    faults = {netgen.safe(k): netgen.deep_merge(full["fault_defaults"], v or {})
              for k, v in (full["faults"] or {}).items()}
    buses = set((full["buses"] or {}).keys())
    for ln in lines.values():
        for end in ("from", "to"):
            if ln[end] not in convs:
                buses.add(ln[end])

    for T in convs:
        for c, nm in (("P", "P"), ("N", "N"), ("S", "sheath")):
            add(f"v({T}_{c})", f"{T} V({nm})", f"Voltage: {T}", "V", "vnode", node=T, cond=c)
    for B in sorted(buses):
        for c, nm in (("P", "P"), ("N", "N"), ("S", "sheath")):
            add(f"v({B}_{c})", f"{B} V({nm})", f"Voltage: {B}", "V", "vnode", node=B, cond=c)
    for L, p in lines.items():
        for side in ("a", "b"):
            bus = p["from"] if side == "a" else p["to"]
            for c in "PNS":
                if p["ammeter"] == "vsource":
                    raw = f"i(VI_{L}_{side}{c})"
                else:
                    raw = f"i(@RI_{L}_{side}{c}[i])"
                add(raw, f"{L} I{c} @{bus}", f"Line current: {L}", "A", "iline",
                    line=L, side=side, bus=bus, cond=c)
    for F in faults:
        add(f"i(@RF_{F}[i])", f"{F} fault current", "Fault current", "A", "ifault", fault=F)
    for d in nl.diodes:
        conv = d[1:].split("_")[0]
        add("i(" + netgen.diode_vector(nl, d) + ")", d[1:], f"Diode current: {conv}", "A", "idiode", conv=conv, diode=d)
    for T, p in convs.items():
        if p["type"] in ("bridge2l", "npc"):
            for ph in "abc":
                add(f"i(V{T}_AC{ph})", f"{T} AC I{ph}", f"AC current: {T}", "A", "iac", conv=T)

    def save_token(raw):
        if raw.startswith("i(@"):
            return raw[2:-1]                 # @rf_f1[i]
        if raw.startswith("i(v"):
            return raw                        # i(vsource)
        return raw                            # v(node)

    save = []
    toks = [save_token(s["id"]) for s in sigs]
    for k in range(0, len(toks), 8):
        save.append(".save " + " ".join(toks[k:k + 8]))
    text = re.sub(r"\n\.save [^\n]*", "", text)
    ctrl = ".control\nset filetype=binary\nrun\nwrite out.raw\nquit\n.endc\n" if control else ""
    text = text.replace("\n.end\n", "\n" + "\n".join(save) + "\n" + ctrl + ".end\n")
    return full, text, sigs
