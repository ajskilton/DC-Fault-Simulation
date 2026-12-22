#!/usr/bin/env python3
"""Validate netgen.py + ngspice (the web app's simulation path) against
  1. Yang, Fletcher, O'Reilly, IEEE TIE 59(10), 2012, Tables I and II
     (configs/yang2012_*.yaml), and
  2. the earlier Python MNA solvers of the 3-terminal study (dc3t_fault_sim.py,
     dc3t_grid.py, dc3t_npc.py), 10 km, NER 1 ohm, fault at the L12 midpoint:
     reference values in reference_dc3t_10km.csv and REF_NPC below.

  python run_validation.py [--jobs 3]      # writes results.csv and RESULTS.md
Requires ngspice on PATH (or NGSPICE), numpy, pyyaml.
"""
import argparse
import csv
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
NG = os.path.dirname(HERE)
sys.path.insert(0, NG)
sys.path.insert(0, os.path.join(NG, "webapp"))
import netgen  # noqa: E402
import sim  # noqa: E402

NGSPICE = sim.find_ngspice()
CONFIGS = os.path.join(NG, "configs")

# dc3t_npc.py results (npc_10km_summary.csv of the study), R_F = 0.1 ohm, 0-100 ms
REF_NPC = {
    ("ring", "PG"): dict(onset_ms=3.0, sw_I2t_100=995.27, sw_ipk=252.37, clamp_ipk=0.0, worst_sw="T2_D2b"),
    ("ring", "PP"): dict(onset_ms=1.71, sw_I2t_100=3813.09, sw_ipk=519.31, clamp_ipk=245.9, worst_sw="T1_D4c"),
}


def load(name, sets=()):
    cfg = netgen.load_config(os.path.join(CONFIGS, name))
    cfg.pop("dialect", None)
    for k, v in sets:
        netgen.set_path(cfg, k, v)
    return cfg


def run(cfg):
    full, text, sigs = sim.build_case(cfg)
    d = tempfile.mkdtemp(prefix="netgen_val_")
    with open(os.path.join(d, "case.cir"), "w") as fh:
        fh.write(text)
    p = subprocess.run([NGSPICE, "-b", "case.cir"], cwd=d, capture_output=True, text=True)
    raw = os.path.join(d, "out.raw")
    if not os.path.exists(raw) or "Timestep too small" in p.stdout + p.stderr:
        raise RuntimeError((p.stdout + p.stderr)[-2000:])
    names, arr = sim.read_raw(raw)
    idx = {n: k for k, n in enumerate(names)}
    t = np.array(arr[:, 0])
    data = {}
    for s in sigs:
        for a in sim._raw_alias(s["id"]):
            if a in idx:
                data[s["label"]] = np.array(arr[:, idx[a]])
                break
    del arr
    for f in os.listdir(d):
        os.remove(os.path.join(d, f))
    os.rmdir(d)
    return t, data


def i2t(t, y, t1=None):
    if t1 is not None:
        m = t <= t1 + 1e-12
        t, y = t[m], y[m]
    return float(np.sum(0.5 * (y[1:] ** 2 + y[:-1] ** 2) * np.diff(t)))


# ---------------------------------------------------------------- cases
def yang_sc(_):
    t, d = run(load("yang2012_sc.yaml"))
    i = d["L1F IP @T1"]
    vdc = d["T1 V(P)"] - d["T1 V(N)"]
    k1 = int(np.argmax(vdc <= 0))
    t1 = t[k1]
    k2 = int(np.argmin(abs(t - (t1 + 4.67e-3))))
    return [("Yang SC", "t1 (v_dc = 0) [ms]", 4.47, t1 * 1e3, "solver 4.47 (I0 = 0); paper 4.52 with I0 = -63 A"),
            ("Yang SC", "cable current at t1 [A]", 2618, i[k1], "solver 2618; paper 2585 with I0 = -63 A"),
            ("Yang SC", "peak cable current [A]", 2990, i.max(), "paper ~3000 (Fig. 4)"),
            ("Yang SC", "i(t1 + 4.67 ms) / i(t1)", 0.359, i[k2] / i[k1], "e^-1 = 0.368 without diode drop")]


def yang_pg(_):
    t, d = run(load("yang2012_pg.yaml"))
    vp, i = d["T1 V(P)"], d["L1F IP @T1"]
    out = [("Yang PG", f"v_dc,pos at {x} ms [V]", ref, float(np.interp(x * 1e-3, t, vp)), "eq. (10)")
           for x, ref in ((1, 475.0), (3.88, 365.6), (10, 206.1))]
    dmax = max(d["T1_D1"].max(), d["T1_D2"].max())
    out += [("Yang PG", "peak cable current [A]", 800, i.max(), "paper ~800 (Fig. 7a)"),
            ("Yang PG", "freewheel diode peak [A]", 0.0, max(dmax, 0.0), "overdamped: no conduction")]
    return out


def yang_grid(alpha):
    t, d = run(load("yang2012_pg_grid.yaml", [("converters.T1.alpha_deg", alpha)]))
    di = [k for k in d if k.startswith("T1_D")]
    pk = max(d[k].max() for k in di)
    on = min((t[int(np.argmax(d[k] > 1.0))] for k in di if d[k].max() > 1.0), default=float("nan"))
    return [(f"Yang PG grid a={alpha}", "diode peak [A]", 183.7, pk, "earlier solver 183.5-183.9; paper 185"),
            (f"Yang PG grid a={alpha}", "first conduction [ms]", 3.88, on * 1e3, "paper t1 = 3.88; earlier 3.87-6.48 by angle")]


def study(args):
    model, topo, fault, rf = args
    sets = [("converter_defaults.type", model), ("converter_defaults.ner_ohm", 1.0),
            ("faults.F1.type", fault), ("faults.F1.r_ohm", rf), ("faults.F1.line", "L12"),
            ("faults.F1.position", 0.5), ("sim.tstop", 100e-3)]
    if model != "capacitor":
        sets += [("sim.tstep", 2e-7), ("sim.tmax", 2e-7)]
    cfg = load(f"{topo}.yaml", sets)
    cfg["faults"]["F1"].pop("km", None)
    t, d = run(cfg)
    res = {}
    for k, y in d.items():
        if "_D" in k and not k.startswith(("L", "F")):
            res[k] = dict(ipk=float(y.max()), i2t10=i2t(t, y, 10e-3), i2t100=i2t(t, y))
    # The earlier solver used 2 us steps and 20 us output, so it does not show the
    # ~40 ns discharge of the cable capacitance at the fault node (V / R_F at t = 0+).
    # Compare the fault current from 20 us on; the full maximum is reported in the note.
    fi = np.abs(d["F1 fault current"])
    fpk = (float(fi[t >= 20e-6].max()), float(fi.max()))
    return (model, topo, fault, rf), res, fpk, t, d


def npc(args):
    topo, fault = args
    (_, res, fpk, t, d) = study(("npc", topo, fault, 0.1))
    sw = {k: v for k, v in res.items() if "_Dc" not in k}
    cl = {k: v for k, v in res.items() if "_Dc" in k}
    wk = max(sw, key=lambda k: sw[k]["i2t100"])
    on = min((t[int(np.argmax(d[k] > 1.0))] for k in sw if d[k].max() > 1.0), default=float("nan"))
    r = REF_NPC[(topo, fault)]
    tag = f"NPC {topo} {fault} RF 0.1"
    return [(tag, "worst switch-diode I2t 0-100 ms [A2s]", r["sw_I2t_100"], sw[wk]["i2t100"], f"worst {wk} (earlier {r['worst_sw']})"),
            (tag, "switch-diode peak [A]", r["sw_ipk"], max(v["ipk"] for v in sw.values()), ""),
            (tag, "clamp-diode peak [A]", r["clamp_ipk"], max(v["ipk"] for v in cl.values()), ""),
            (tag, "diode onset [ms]", r["onset_ms"], on * 1e3, "first diode > 1 A")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=3)
    a = ap.parse_args()
    if not NGSPICE:
        sys.exit("ngspice not found")
    ref = list(csv.DictReader(open(os.path.join(HERE, "reference_dc3t_10km.csv"))))
    cases = sorted({(r["model"], r["topology"], r["fault"], float(r["rf"])) for r in ref})
    rows = []
    with ProcessPoolExecutor(a.jobs) as ex:
        futs = [ex.submit(yang_sc, None), ex.submit(yang_pg, None)]
        futs += [ex.submit(yang_grid, al) for al in range(0, 360, 30)]
        futs += [ex.submit(npc, c) for c in REF_NPC]
        sfut = {c: ex.submit(study, c) for c in cases}
        for f in futs:
            rows += f.result()
        for c, f in sfut.items():
            _, res, fpk, _, _ = f.result()
            tag = f"{c[0]} {c[1]} {c[2]} RF {c[3]:g}"
            rr = [r for r in ref if (r["model"], r["topology"], r["fault"], float(r["rf"])) == c]
            fr = next(r for r in rr if r["diode"] == "FAULT")
            rows.append((tag, "fault current peak, t >= 20 us [A]", float(fr["ipk_A"]), fpk[0],
                         f"incl. t = 0+ cable-C discharge: {fpk[1]:.0f} A"))
            dr = [r for r in rr if r["diode"] != "FAULT"]
            w = max(dr, key=lambda r: float(r["I2t_100ms"]))
            mine = res.get(w["diode"], {})
            wk = max(res, key=lambda k: res[k]["i2t100"])
            for key, col, unit in (("ipk", "ipk_A", "peak [A]"), ("i2t10", "I2t_10ms", "I2t 0-10 ms [A2s]"),
                                   ("i2t100", "I2t_100ms", "I2t 0-100 ms [A2s]")):
                rows.append((tag, f"{w['diode']} {unit}", float(w[col]), mine.get(key, float("nan")),
                             "" if key != "i2t100" else f"worst here: {wk}"))
    with open(os.path.join(HERE, "results.csv"), "w", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(["case", "quantity", "reference", "netgen_ngspice", "diff_pct", "note"])
        for c, q, r, v, n in rows:
            dp = "" if not r else f"{100 * (v - r) / abs(r):+.2f}"
            wr.writerow([c, q, f"{r:.6g}", f"{v:.6g}", dp, n])
    print(open(os.path.join(HERE, "results.csv")).read())


if __name__ == "__main__":
    main()
