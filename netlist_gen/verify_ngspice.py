#!/usr/bin/env python3
"""Generate an ngspice netlist from a config, run it in batch mode and report
peak current and I2t for every diode, plus the peak fault current.

Usage:
  python verify_ngspice.py configs/ring.yaml [--set PATH=VALUE ...] [--csv out.csv]
Requires ngspice on PATH.
"""
import argparse
import csv
import os
import subprocess
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import netgen  # noqa: E402


def run(cfg_path, sets=(), tmpdir=None):
    cfg = netgen.load_config(cfg_path)
    cfg["dialect"] = "ngspice"
    for s in sets:
        k, v = s.split("=", 1)
        netgen.set_path(cfg, k, netgen.parse_scalar(v))
    text, nl = netgen.build(cfg)
    tmpdir = tmpdir or tempfile.mkdtemp(prefix="netgen_")
    vecs = [netgen.diode_vector(nl, d) for d in nl.diodes]
    data = os.path.join(tmpdir, "diodes.txt")
    ctrl = (".control\nset wr_singlescale\nset wr_vecnames\nrun\n"
            f"wrdata {data} {' '.join(vecs)}\nquit\n.endc\n")
    cir = os.path.join(tmpdir, cfg["name"] + ".cir")
    with open(cir, "w") as fh:
        fh.write(text.replace("\n.end\n", "\n" + ctrl + ".end\n"))
    p = subprocess.run(["ngspice", "-b", cir], capture_output=True, text=True)
    if p.returncode != 0 or not os.path.exists(data):
        sys.stderr.write(p.stdout[-3000:] + p.stderr[-3000:])
        raise SystemExit(f"ngspice failed on {cir}")
    arr = np.loadtxt(data, skiprows=1)
    t, I = arr[:, 0], arr[:, 1:]
    I2 = I ** 2
    i2t = (0.5 * (I2[1:] + I2[:-1]) * np.diff(t)[:, None]).sum(axis=0)
    rows = [dict(diode=d, ipk_A=float(I[:, j].max()), I2t_A2s=float(i2t[j]))
            for j, d in enumerate(nl.diodes)]
    return cfg, rows, t, cir


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("--set", action="append", default=[])
    ap.add_argument("--csv")
    a = ap.parse_args()
    cfg, rows, t, cir = run(a.config, a.set)
    print(f"{cfg['name']}: ngspice OK, {len(t)} points to t = {t[-1] * 1e3:.2f} ms ({cir})")
    print(f"{'diode':<16}{'ipk [A]':>12}{'I2t [A2s]':>14}")
    for r in rows:
        print(f"{r['diode']:<16}{r['ipk_A']:>12.1f}{r['I2t_A2s']:>14.2f}")
    if a.csv:
        with open(a.csv, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


if __name__ == "__main__":
    main()
