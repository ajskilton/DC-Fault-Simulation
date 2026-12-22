#!/usr/bin/env python3
"""Re-run every simulation of the earlier 3-terminal DC fault study through the
web app's simulation path (cases.build_case -> ngspice -> sim.read_raw) and store
the metrics each study reported.

  python rerun_studies.py --jobs 4          # runs missing cases, appends to rerun_metrics.jsonl
  python rerun_studies.py --list            # print the case list

Case set (union of all result tables of the study, 0-100 ms each):
  capacitor ('nogrid')  topology x L {5,10,20,30} x NER {0.1,1,10} x {PP,PG} x R_F {0.1,1}
                        + PG at NER {30,100,300,1000}
  bridge2l ('grid')     the same set, 784 V phase peak, 8 mH choke, alpha 0
  npc                   10 km, R_F 0.1: PG at all 7 NER, PP at NER 1
                        P-P, NER 1, R_F 0.1 at 5/20/30 km (midpoint) and at x = 0, 0.1, 0.25 of L12
                        for 5 and 10 km
Step 0.2 us for all models. Compare with compare_studies.py.
"""
import argparse
import json
import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_validation as rv  # noqa: E402  (load, run, netgen, sim)

OUT = os.path.join(HERE, "rerun_metrics.jsonl")
TOPOS = ("radial", "ring", "meshed")
LENGTHS = (5, 10, 20, 30)
NER_LOW = (0.1, 1.0, 10.0)
NER_HIGH = (30.0, 100.0, 300.0, 1000.0)
MARKS = (5e-3, 10e-3, 20e-3, 50e-3, 100e-3)
THRESH = (50, 100, 200, 500, 1000, 2000, 3000, 4000)


def case_list():
    cs = []
    for model in ("capacitor", "bridge2l"):
        for topo in TOPOS:
            for L in LENGTHS:
                for rf in (0.1, 1.0):
                    for ner in NER_LOW:
                        for fault in ("PP", "PG"):
                            cs.append((model, topo, L, ner, fault, rf, 0.5))
                    for ner in NER_HIGH:
                        cs.append((model, topo, L, ner, "PG", rf, 0.5))
    for topo in TOPOS:
        for ner in NER_LOW + NER_HIGH:
            cs.append(("npc", topo, 10, ner, "PG", 0.1, 0.5))
        for L in LENGTHS:
            cs.append(("npc", topo, L, 1.0, "PP", 0.1, 0.5))
        for L in (5, 10):
            for x in (0.0, 0.1, 0.25):
                cs.append(("npc", topo, L, 1.0, "PP", 0.1, x))
    return cs


def key(c):
    return "|".join(str(v) for v in c)


EXTRA_SETS = []   # (path, value) applied to every case, from --set


def config(case):
    model, topo, L, ner, fault, rf, x = case
    sets = [("converter_defaults.type", model), ("converter_defaults.ner_ohm", ner),
            ("sim.tstop", 100e-3)]
    # 0.2 us: same diode peak and I2t as 0.1 us to < 0.01 % (ring P-P, R_F 0.1), half the run time
    sets += [("sim.tstep", 2e-7), ("sim.tmax", 2e-7)]
    cfg = rv.load(f"{topo}.yaml", sets + EXTRA_SETS)
    for ln in cfg["lines"].values():
        ln["length_km"] = L / math.sqrt(3) if ln["to"] == "H" else L
    if x == 0.0:
        cfg["faults"]["F1"] = {"bus": "T1", "type": fault, "r_ohm": rf}
    else:
        cfg["faults"]["F1"] = {"line": "L12", "position": x, "type": fault, "r_ohm": rf}
    return cfg


def first(t, mask):
    return float(t[int(np.argmax(mask))]) if mask.any() else None


def cumi2t(t, y):
    c = np.zeros_like(y)
    c[1:] = np.cumsum(0.5 * (y[1:] ** 2 + y[:-1] ** 2) * np.diff(t))
    return c


def metrics(case, t, d):
    model, topo, L, ner, fault, rf, x = case
    m = {"case": list(case)}
    # diodes
    dio = {k: v for k, v in d.items() if "_D" in k and not k.startswith(("L", "F"))}
    dm, run = {}, {}
    for k, y in dio.items():
        c = cumi2t(t, y)
        run[k] = c
        dm[k] = {"ipk": float(y.max()), "i100": float(y[-1]),
                 **{f"I2t_{int(round(mk * 1e3))}": float(np.interp(mk, t, c)) for mk in MARKS}}
    m["diodes"] = dm
    sw = [k for k in dio if "_Dc" not in k]
    worst = np.max(np.vstack([run[k] for k in sw]), axis=0)
    m["first_conduction_ms"] = (lambda v: v * 1e3 if v is not None else None)(
        first(t, np.max(np.vstack([dio[k] for k in sw]), axis=0) > 1.0))
    m["t_I2t_ms"] = {str(th): (lambda v: v * 1e3 if v is not None else None)(first(t, worst >= th))
                     for th in THRESH}
    # grid infeed onset: first AC choke current > 1 A
    ac = [v for k, v in d.items() if " AC I" in k]
    onset = first(t, np.max(np.abs(np.vstack(ac)), axis=0) > 1.0) if ac else None
    m["onset_ms"] = onset * 1e3 if onset is not None else None
    if onset is not None and onset + 30e-3 <= t[-1]:
        for k in dio:
            dm[k]["I2t_cut"] = float(np.interp(onset + 30e-3, t, run[k]))
        m["I2t_cut_exact"] = float(max(dm[k]["I2t_cut"] for k in sw))
        m["i_cut_worst"] = float(max(np.interp(onset + 30e-3, t, dio[k]) for k in sw))
    # fault current (t >= 20 us: the reference solver had 20 us output)
    fi = np.abs(d["F1 fault current"])
    k20 = t >= 20e-6
    kk = int(np.argmax(np.where(k20, fi, -1)))
    m["IF_peak"] = float(fi[kk])
    m["t_IF_peak_ms"] = float(t[kk] * 1e3)
    m["IF_peak_all"] = float(fi.max())
    # converters: sheath voltage, NER current, N pole to sheath
    conv = {}
    for T in ("T1", "T2", "T3"):
        vs = d[f"{T} V(sheath)"]
        kv = int(np.argmax(np.abs(vs)))
        conv[T] = {"VS_pk": float(abs(vs[kv])), "t_VS_pk_ms": float(t[kv] * 1e3),
                   "INER_pk": float(abs(vs[kv]) / ner),
                   "VS_60ms": float(np.interp(60e-3, t, vs)),
                   "VN_S_min": float((d[f"{T} V(N)"] - vs).min())}
    m["conv"] = conv
    # line terminals
    term = {}
    for lab, y in d.items():
        if " I" in lab and " @" in lab and lab.startswith("L"):
            ln, rest = lab.split(" ", 1)
            q, bus = rest.split(" @")
            e = term.setdefault(f"{ln}|{bus}", {})
            e[f"{q}_absmax"] = float(np.abs(y).max())
    for tk, e in term.items():
        bus = tk.split("|")[1]
        vp, vn, vs = d[f"{bus} V(P)"], d[f"{bus} V(N)"], d[f"{bus} V(sheath)"]
        e.update(VP_min=float(vp.min()), VP_max=float(vp.max()), VN_min=float(vn.min()),
                 VN_max=float(vn.max()), VS_absmax=float(np.abs(vs).max()))
    m["terminals"] = term
    m["t_end"] = float(t[-1])
    return m


def job(case):
    t, d = rv.run(config(case))
    return metrics(case, t, d)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--only", default="", help="substring filter on the case key")
    ap.add_argument("--set", action="append", default=[], help="path=value applied to every case")
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args()
    import yaml
    EXTRA_SETS.extend((k, yaml.safe_load(v)) for k, v in (s.split("=", 1) for s in a.set))
    cs = [c for c in case_list() if a.only in key(c)]
    out = a.out
    if a.list:
        print("\n".join(key(c) for c in cs), f"\n{len(cs)} cases")
        return
    done = set()
    if os.path.exists(out):
        for line in open(out):
            done.add(key(json.loads(line)["case"]))
    todo = [c for c in cs if key(c) not in done]
    # long runs first
    todo.sort(key=lambda c: (c[0] == "capacitor", -c[2]))
    print(f"{len(cs)} cases, {len(todo)} to run", flush=True)
    with ProcessPoolExecutor(a.jobs, initializer=EXTRA_SETS.extend, initargs=(list(EXTRA_SETS),)) as ex, \
            open(out, "a") as fh:
        futs = {ex.submit(job, c): c for c in todo}
        for n, f in enumerate(as_completed(futs), 1):
            c = futs[f]
            try:
                m = f.result()
            except Exception as e:  # keep going; report at the end
                print(f"FAILED {key(c)}: {str(e)[-300:]}", flush=True)
                continue
            fh.write(json.dumps(m) + "\n")
            fh.flush()
            print(f"{n}/{len(todo)} {key(c)}", flush=True)


if __name__ == "__main__":
    main()
