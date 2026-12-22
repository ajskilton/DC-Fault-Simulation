#!/usr/bin/env python3
"""Re-run the earlier study's own Python solvers (dc3t_fault_sim.py, dc3t_grid.py) at
their original 2 us step and at 0.2 us for the cases with the largest differences
from the web app, to tell step-size error from model differences.

  python refcheck_fine_step.py DIR       # DIR holds dc3t_fault_sim.py and dc3t_grid.py
"""
import importlib.util
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

DIR = sys.argv[1] if len(sys.argv) > 1 else "."

def mod(name):
    s = importlib.util.spec_from_file_location(name, os.path.join(DIR, name + ".py"))
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m

DIODE_CASES = [
    # label, model, topology, L, NER, fault, R_F, t_end, diodes
    ("2-level ring 5 km P-P, 0-6 ms", "grid", "ring", 5, 1.0, "PP", 0.1, 6e-3,
     ["T3_Dub", "T3_Duc", "T3_Dla", "T3_Dlb"]),
    ("2-level meshed 5 km P-P, 0-5 ms", "grid", "meshed", 5, 1.0, "PP", 0.1, 5e-3,
     ["T3_Dla", "T3_Dub", "T3_Duc", "T3_Dlb"]),
    ("2-level radial 30 km P-P, 0-10 ms", "grid", "radial", 30, 1.0, "PP", 0.1, 10e-3, ["T2_Dlb", "T2_Dub"]),
    ("2-level meshed 10 km P-P, 0-20 ms", "grid", "meshed", 10, 1.0, "PP", 0.1, 20e-3, ["T1_Duc"]),
    ("capacitor radial 30 km P-G NER 0.1, 0-100 ms", "cap", "radial", 30, 0.1, "PG", 0.1, 100e-3, ["T2_D1"]),
]

def diode_case(arg):
    lab, kind, topo, L, ner, fault, rf, tend, diodes = arg
    out = {}
    for dt in (2e-6, 2e-7):
        if kind == "grid":
            g = mod("dc3t_grid")
            net = g.build_grid(topo, L, ner, fault, rf)
            r = g.simulate_grid(net, tend=tend, dt=dt, dec=10**9, marks=())
        else:
            b = mod("dc3t_fault_sim")
            net = b.build(topo, L, ner, fault, rf)
            r = b.simulate(net, tend=tend, dt=dt, dec=10**9)
        tags = [x[2] for x in net.D]
        out[f"{dt * 1e6:g} us"] = {d: {"ipk_A": round(float(r["ipk"][tags.index(d)]), 2),
                                       "I2t_A2s": round(float(r["i2t"][tags.index(d)]), 3)} for d in diodes}
    return lab, out

def hub_case(dt):
    b = mod("dc3t_fault_sim")
    net = b.build("meshed", 5, 0.1, "PG", 0.1)
    r = b.simulate(net, tend=20e-3, dt=dt, dec=1)
    n = net.nodes
    return f"capacitor meshed 5 km P-G NER 0.1, hub H, 0-20 ms, {dt * 1e6:g} us", {
        "VP_min_V": round(float(r["v"][:, n["L1H_bP"]].min()), 2),
        "VN_max_V": round(float(r["v"][:, n["L1H_bN"]].max()), 2)}

if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex:
        for lab, o in ex.map(diode_case, DIODE_CASES):
            print(lab, json.dumps(o), flush=True)
        for lab, o in ex.map(hub_case, (2e-6, 2e-7)):
            print(lab, json.dumps(o), flush=True)
