#!/usr/bin/env python3
"""Compare rerun_metrics.jsonl (web app / ngspice) with the result tables of the
earlier 3-terminal study.

  python compare_studies.py [--ref DIR]      # writes study_comparison.csv, STUDIES.md

DIR holds the study's CSV files (summary_all_cases.csv, grid/, ...).
Every reported number that is a direct simulation output is compared. A relative
difference is computed where the reference magnitude is above a floor (1 A, 1 A2s,
10 V); below it the absolute difference is listed and not counted in the statistics.
Times are compared in ms (absolute difference).
"""
import argparse
import json
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
FLOOR = {"A": 1.0, "A2s": 1.0, "V": 10.0, "kV": 0.01}
MODEL = {"nogrid": "capacitor", "grid": "bridge2l"}

# REPORT.md, "Same for P-G, 10 km" table (not in a CSV): NER -> first conduction, t at thresholds
PG_BREAK = {0.1: [2.7, 6.0, 6.7, 7.6, 9.8, 44.5, 89.3, None, None],
            1.0: [2.9, 6.9, 7.8, 9.5, 47.8, 90.2, None, None, None]}
THRESH = ["50", "100", "200", "500", "1000", "2000", "3000", "4000"]


class Cmp:
    def __init__(s):
        s.rows = []

    def add(s, study, case, qty, ref, new, unit):
        if isinstance(ref, str) and ref.strip().startswith(">"):
            ref = None   # "> 100 ms": not reached in the 100 ms window
        if unit == "ms" and ref is None:
            # threshold not reached in the reference; it must not be reached here either
            s.rows.append(dict(study=study, case=case, quantity=qty, unit=unit, reference=np.nan,
                               webapp=np.nan if new is None else float(new),
                               diff=0.0 if new is None else np.nan, diff_pct=None))
            return
        if ref is None or (isinstance(ref, float) and np.isnan(ref)):
            return
        ref = float(ref)
        new = float("nan") if new is None else float(new)
        if unit == "ms":
            d, rel = new - ref, None
        elif abs(ref) >= FLOOR[unit]:
            d, rel = new - ref, 100.0 * (new - ref) / abs(ref)
        else:
            d, rel = new - ref, None
        s.rows.append(dict(study=study, case=case, quantity=qty, unit=unit, reference=ref,
                           webapp=new, diff=d, diff_pct=rel))


def cid(topo, L, ner, fault, rf, x=None):
    s = f"{topo} {L:g} km NER {ner:g} {fault} RF {rf:g}"
    return s if x is None else s + f" x {x:g}"


def worst(m, kind, sw_only=True):
    ds = {k: v for k, v in m["diodes"].items() if not (sw_only and "_Dc" in k)}
    return max(v[kind] for v in ds.values())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", required=True, help="folder with the study CSV files")
    a = ap.parse_args()
    R = lambda f: pd.read_csv(os.path.join(a.ref, f))  # noqa: E731
    M = {}
    for line in open(os.path.join(HERE, "rerun_metrics.jsonl")):
        m = json.loads(line)
        M[tuple(m["case"])] = m

    def get(model, topo, L, ner, fault, rf, x=0.5):
        return M.get((model, topo, int(L), float(ner), fault, float(rf), x))

    C = Cmp()
    missing = []

    # 1, 2: diode tables (capacitor, bridge2l)
    for f, model, study in (("summary_all_cases.csv", "capacitor", "Capacitor sweep (no grid)"),
                            ("grid/summary_all_cases_grid.csv", "bridge2l", "2-level grid sweep")):
        for _, r in R(f).iterrows():
            m = get(model, r.topology, r.L_km, r.NER_ohm, r.fault, r.RF_ohm)
            c = cid(r.topology, r.L_km, r.NER_ohm, r.fault, r.RF_ohm)
            if m is None:
                missing.append((study, c))
                continue
            C.add(study, c, "fault current peak", r.IF_peak_A, m["IF_peak"], "A")
            # worst-diode values, as quoted in the report
            ws = "Worst diode per case (" + ("no grid)" if model == "capacitor" else "2-level grid)")
            for q, suf, unit in (("peak", "_ipk_A", "A"), ("I2t 0-10 ms", "_I2t_10ms", "A2s"),
                                 ("I2t 0-100 ms", "_I2t_100ms", "A2s")):
                refv = max(r[k] for k in r.index if "_D" in k and k.endswith(suf))
                kind = {"_ipk_A": "ipk", "_I2t_10ms": "I2t_10", "_I2t_100ms": "I2t_100"}[suf]
                C.add(ws, c, f"worst diode {q}", refv, worst(m, kind), unit)
            for col in r.index:
                if "_D" in col and (col.endswith("_ipk_A") or "_I2t_" in col or col.endswith("_i_at_100ms")):
                    dname = col.split("_ipk_A")[0].split("_I2t_")[0].split("_i_at_")[0]
                    dm = m["diodes"].get(dname)
                    if dm is None:
                        missing.append((study, c + " " + dname))
                        continue
                    if col.endswith("_ipk_A"):
                        C.add(study, c, f"{dname} peak", r[col], dm["ipk"], "A")
                    elif col.endswith("_i_at_100ms"):
                        C.add(study, c, f"{dname} i(100 ms)", r[col], dm["i100"], "A")
                    else:
                        ms = col.rsplit("_", 1)[1].replace("ms", "")
                        C.add(study, c, f"{dname} I2t 0-{ms} ms", r[col], dm[f"I2t_{ms}"], "A2s")
                elif col.endswith("_INER_pk_A"):
                    C.add(study, c, col.replace("_pk_A", " peak"), r[col], m["conv"][col[:2]]["INER_pk"], "A")

    # 3: line terminal peaks
    for f, model, study in (("line_terminal_peaks_all_cases.csv", "capacitor", "Line terminals (no grid)"),
                            ("grid/line_terminal_peaks_all_cases_grid.csv", "bridge2l", "Line terminals (2-level grid)")):
        for _, r in R(f).iterrows():
            m = get(model, r.topology, r.L_km, r.NER_ohm, r.fault, r.RF_ohm)
            c = cid(r.topology, r.L_km, r.NER_ohm, r.fault, r.RF_ohm)
            if m is None:
                missing.append((study, c))
                continue
            e = m["terminals"].get(f"{r.line}|{r.terminal}")
            if e is None:
                missing.append((study, f"{c} {r.line}@{r.terminal}"))
                continue
            for q, unit in (("VP_min", "V"), ("VP_max", "V"), ("VN_min", "V"), ("VN_max", "V"),
                            ("VS_absmax", "V"), ("IP_absmax", "A"), ("IN_absmax", "A"), ("IS_absmax", "A")):
                C.add(study, c, f"{r.line}@{r.terminal} {q}", r[f"{q}_{unit}"], e[q], unit)

    # 4: NER sweep (P-G, 0.1 ohm to 1 kohm)
    study = "NER sweep 0.1 ohm - 1 kohm"
    for _, r in R("ner_sweep_PG_0p1_to_1k.csv").iterrows():
        model = MODEL[r.model]
        m = get(model, r.topology, r.L_km, r.NER_ohm, r.fault, r.RF_ohm)
        c = f"{r.model} " + cid(r.topology, r.L_km, r.NER_ohm, r.fault, r.RF_ohm)
        if m is None:
            missing.append((study, c))
            continue
        sw = model != "capacitor"
        C.add(study, c, "fault current peak", r.IF_peak_A, m["IF_peak"], "A")
        C.add(study, c, "worst diode peak", r.dev_ipk, worst(m, "ipk", sw), "A")
        for ms in ("5", "10", "20", "50", "100"):
            C.add(study, c, f"worst diode I2t 0-{ms} ms", r.get(f"I2t_{ms}ms"), worst(m, f"I2t_{ms}", sw), "A2s")
        for T in ("T1", "T2", "T3"):
            C.add(study, c, f"{T} NER current peak", r[f"{T}_INER_pk_A"], m["conv"][T]["INER_pk"], "A")
            C.add(study, c, f"{T} sheath voltage peak", r[f"{T}_VS_pk_V"], m["conv"][T]["VS_pk"], "V")

    # 5: I2t to AC breaker (onset + 30 ms)
    study = "I2t to AC breaker opening"
    for _, r in R("I2t_to_AC_breaker_all_cases.csv").iterrows():
        m = get("bridge2l", r.topology, r.L_km, r.NER_ohm, r.fault, r.RF_ohm)
        c = cid(r.topology, r.L_km, r.NER_ohm, r.fault, r.RF_ohm)
        if m is None:
            missing.append((study, c))
            continue
        w = {ms: worst(m, f"I2t_{ms}") for ms in ("20", "50", "100")}
        for ms in ("20", "50", "100"):
            C.add(study, c, f"worst diode I2t 0-{ms} ms", r[f"I2t_{ms}"], w[ms], "A2s")
        # The CSV column is the study's estimate for every row: linear interpolation between
        # the 20 and 50 ms snapshots at 31.7 ms (P-P) or 33 ms (P-G). The exact 10 km values
        # are compared under "Transients vs NER".
        tc = 31.7 if r.fault == "PP" else 33.0
        est = w["20"] + (w["50"] - w["20"]) * (tc - 20) / 30
        C.add(study, c, "worst diode I2t to breaker (estimate)", r.I2t_cut, est, "A2s")

    # 6: transients against NER, 10 km, grid model
    study = "Transients vs NER (10 km)"
    for _, r in R("transients_vs_NER_10km.csv").iterrows():
        m = get("bridge2l", r.topology, 10, r.NER, r.fault, 0.1)
        c = cid(r.topology, 10, r.NER, r.fault, 0.1)
        if m is None:
            missing.append((study, c))
            continue
        cv = m["conv"]["T1"]
        # sheath and NER peaks: largest over T1-T3 (as in the study); 60 ms value and
        # N-pole-to-sheath minimum: T1
        tp = max(m["conv"], key=lambda T: m["conv"][T]["VS_pk"])
        C.add(study, c, "fault current peak", r.IF_pk_A, m["IF_peak"], "A")
        C.add(study, c, "fault current peak time", r.t_IFpk_ms, m["t_IF_peak_ms"], "ms")
        C.add(study, c, "sheath voltage peak (max over T)", r.VS_pk_V, m["conv"][tp]["VS_pk"], "V")
        if r.VS_pk_V >= FLOOR["V"]:   # P-P: sheath stays below 1 V, its peak time is noise
            C.add(study, c, "sheath voltage peak time", r.t_VSpk_ms, m["conv"][tp]["t_VS_pk_ms"], "ms")
        C.add(study, c, "T1 sheath voltage at 60 ms", r.VS_60ms_V, cv["VS_60ms"], "V")
        C.add(study, c, "T1 N pole to sheath, min", r.Npole_sheath_min_kV, cv["VN_S_min"] / 1e3, "kV")
        C.add(study, c, "NER current peak (max over T)", r.INER_pk_A,
              max(v["INER_pk"] for v in m["conv"].values()), "A")
        C.add(study, c, "grid infeed onset", r.onset_ms, m["onset_ms"], "ms")
        C.add(study, c, "worst diode I2t to breaker", r.I2t_breaker, m.get("I2t_cut_exact", 0.0), "A2s")
        C.add(study, c, "worst diode I2t 0-100 ms", r.I2t_100ms, worst(m, "I2t_100"), "A2s")

    # 7: NPC 10 km
    study = "NPC, 10 km"
    for _, r in R("npc_10km_summary.csv").iterrows():
        m = get("npc", r.topology, 10, r.NER, r.fault, 0.1)
        c = cid(r.topology, 10, r.NER, r.fault, 0.1)
        if m is None:
            missing.append((study, c))
            continue
        D = m["diodes"]
        sw = {k: v for k, v in D.items() if "_Dc" not in k}
        cl = {k: v for k, v in D.items() if "_Dc" in k}
        C.add(study, c, "grid infeed onset", r.onset_ms, m["onset_ms"], "ms")
        C.add(study, c, "switch diode I2t 0-100 ms", r.sw_I2t_100, max(v["I2t_100"] for v in sw.values()), "A2s")
        C.add(study, c, "clamp diode I2t 0-100 ms", r.clamp_I2t_100, max(v["I2t_100"] for v in cl.values()), "A2s")
        C.add(study, c, "switch diode peak", r.sw_ipk, max(v["ipk"] for v in sw.values()), "A")
        C.add(study, c, "clamp diode peak", r.clamp_ipk, max(v["ipk"] for v in cl.values()), "A")
        if m["onset_ms"] is not None:
            C.add(study, c, "switch diode I2t to breaker", r.sw_I2t_brk, max(v.get("I2t_cut", np.nan) for v in sw.values()), "A2s")
            C.add(study, c, "clamp diode I2t to breaker", r.clamp_I2t_brk, max(v.get("I2t_cut", np.nan) for v in cl.values()), "A2s")

    # 8: clearing time against I2t rating (NPC, shortest over topologies)
    study = "Clearing time vs I2t rating"

    def tmin(ms_list):
        v = [x for x in ms_list if x is not None]
        return min(v) if v else None
    for _, r in R("breaking_time_vs_I2t_PP.csv").iterrows():
        L = int(r["L (km)"])
        ms = [get("npc", tp, L, 1.0, "PP", 0.1) for tp in ("radial", "ring", "meshed")]
        c = f"P-P {L} km"
        if None in ms:
            missing.append((study, c))
            continue
        C.add(study, c, "first diode conduction", r["first diode conduction (ms)"],
              tmin([m["first_conduction_ms"] for m in ms]), "ms")
        for th in THRESH:
            C.add(study, c, f"t at {th} A2s", r[th], tmin([m["t_I2t_ms"][th] for m in ms]), "ms")
    for ner, vals in PG_BREAK.items():
        ms = [get("npc", tp, 10, ner, "PG", 0.1) for tp in ("radial", "ring", "meshed")]
        c = f"P-G 10 km NER {ner:g}"
        if None in ms:
            missing.append((study, c))
            continue
        C.add(study, c, "first diode conduction", vals[0], tmin([m["first_conduction_ms"] for m in ms]), "ms")
        for th, v in zip(THRESH, vals[1:]):
            C.add(study, c, f"t at {th} A2s", v, tmin([m["t_I2t_ms"][th] for m in ms]), "ms")

    # 9: fault position (NPC, P-P). The CSV prints 0.25 as 0.2.
    study = "Fault position (P-P, NPC)"
    for _, r in R("breaking_time_vs_fault_location_PP.csv").iterrows():
        x = 0.25 if abs(r.x - 0.2) < 1e-9 else float(r.x)
        m = get("npc", r.topology, r.L_km, 1.0, "PP", 0.1, x)
        c = f"{r.topology} {r.L_km} km x {x:g}"
        if m is None:
            missing.append((study, c))
            continue
        C.add(study, c, "first diode conduction", r.first_ms, m["first_conduction_ms"], "ms")
        C.add(study, c, "switch diode peak", r.ipk, worst(m, "ipk"), "A")
        C.add(study, c, "switch diode I2t 0-100 ms", r.I2t_100, worst(m, "I2t_100"), "A2s")
        for th in ("100", "500", "1000", "2000"):
            C.add(study, c, f"t at {th} A2s", r[f"t_{th}"], m["t_I2t_ms"][th], "ms")

    df = pd.DataFrame(C.rows)
    df.to_csv(os.path.join(HERE, "study_comparison.csv"), index=False, float_format="%.6g")
    write_md(df, missing, len(M))


CAUSES = """## Causes of the larger differences

Checked by re-running the study's own solvers at their original 2 µs step and at 0.2 µs
(`refcheck_fine_step.py`, output in `refcheck_fine_step.log`).

1. **Step size of the earlier solver (2 µs, trapezoidal, piecewise-linear diodes).** When the
   DC voltage at a remote converter reaches zero, the cable current transfers from the DC
   capacitors to all six bridge diodes within a few µs. At 2 µs the old solver overshoots the
   per-diode peak; at 0.2 µs it gives the web app's value:

   | case | diode | old solver 2 µs | old solver 0.2 µs | web app |
   |---|---|---|---|---|
   | 2-level meshed 5 km P-P | T3 Dub peak | 490.5 A | 409.0 A | 409.1 A |
   | 2-level meshed 5 km P-P | T3 Dlb peak | 543.0 A | 469.8 A | 469.8 A |
   | 2-level ring 5 km P-P | T3 Dub peak | 400.5 A | 348.5 A | 348.6 A |
   | capacitor radial 30 km P-G | T2 D1 peak | 64.0 A | 61.0 A | 58.9 A |
   | capacitor meshed 5 km P-G | hub VP min / VN max | −77.7 / −894.6 V | −9.4 / −989.7 V | −3.3 / −995.5 V |

   I²t is not affected (same cases: within 0.1 %). These are not the worst diodes of their
   cases: the worst-diode peak and I²t quoted in the report agree within 1.7 % (2-level).
2. **Fault current peak, summary tables and NER sweep.** The study's `IF_peak_A` includes
   the discharge of the cable capacitance at the fault node, sampled at its first step
   (t = 2 µs). Its value is set by the step size (692.9 A for every 10–30 km P-G case at
   NER 10 Ω). The web app value is the peak from 20 µs on. Where the later peak is larger
   (low NER, P-P) the two agree within 0.3 %.
3. **Diode model** (old: 0.7 V + 1 mΩ piecewise-linear; web app: exponential diode + 1 mΩ
   sensing resistor). It changes how current shares between parallel legs when a diode only
   just conducts: P-G with R_F = 1 Ω in the capacitor model (worst-diode peaks of 2–35 A,
   up to −17.6 %, at most 1.6 A), early I²t of minor bridge diodes (30–40 A²s, up to −8 %;
   unchanged when the old solver is run at 0.2 µs) and NPC clamp-diode I²t (−4.5 to −5.9 %,
   at most 5 A²s).
4. **Noise-level values.** Healthy-pole line currents of 2–17 A in P-G cases and pole
   voltages near 0 V carry large relative differences with small absolute ones.
"""


def write_md(df, missing, nruns):
    out = ["# Earlier 3-terminal study re-run in the web app", "",
           f"{nruns} simulation runs (`rerun_studies.py`) through the web app's simulation path "
           "(`cases.build_case` → ngspice 42), compared with every simulation result table of the "
           "study (`compare_studies.py`). All values: `study_comparison.csv`.", "",
           "Relative differences are counted where the reference is at least 1 A, 1 A²s or 10 V. "
           "Times are absolute differences in ms.", "",
           "**Result.** All 531 runs completed. The values the report quotes (worst-diode peak and "
           "I²t per case, I²t to AC-breaker opening, NPC switch-diode values, clearing times, onset "
           "times, sheath and NER peaks) agree with the earlier solvers: median difference "
           "0.06–0.25 %, clearing and onset times within 0.4 ms. The larger differences are "
           "explained under *Causes* below; where they come from the earlier solver's 2 µs step, "
           "the web app value is the more accurate one.", "",
           "Step: 0.2 µs for all models (0.1 µs gives the same diode peaks and I²t to < 0.01 %). "
           "On the hosted (in-browser) site, 100 ms runs of the 2-level, NPC and meshed cases "
           "exceed its 25 M-value limit at 0.2 µs; `sim.tmax: 5e-7` keeps them under it and gives "
           "the same peaks and I²t to < 0.01 % (checked: 2-level meshed 5 and 30 km, capacitor "
           "meshed 10 km). Spot checks in the browser build gave identical numbers to native "
           "ngspice.", "",
           "| study | values compared | within 1 % | within 5 % | median abs. diff | max abs. diff | times: max abs. diff (ms) |",
           "|---|---|---|---|---|---|---|"]
    for st, g in df.groupby("study", sort=False):
        rel = g["diff_pct"].dropna().abs()
        tm = g[g.unit == "ms"]
        tdiff = (tm.webapp - tm.reference).abs()
        tdiff[tm.reference.isna() & tm.webapp.isna()] = 0.0
        if rel.empty:
            r1 = r5 = med = mx = "–"
        else:
            r1, r5 = f"{(rel <= 1).sum()} / {len(rel)}", f"{(rel <= 5).sum()} / {len(rel)}"
            med, mx = f"{rel.median():.2f} %", f"{rel.max():.1f} %"
        out.append(f"| {st} | {len(g)} | {r1} | {r5} | {med} | {mx} | "
                   f"{'' if tm.empty else f'{tdiff.max():.2f} ({tdiff.isna().sum()} n/a)'} |")
    out += ["", "## Largest relative differences", "",
            "| study | case | quantity | reference | web app | diff % |", "|---|---|---|---|---|---|"]
    top = df.dropna(subset=["diff_pct"]).assign(a=lambda d: d.diff_pct.abs()).sort_values("a", ascending=False)
    for _, r in top.head(25).iterrows():
        out.append(f"| {r.study} | {r.case} | {r.quantity} | {r.reference:.4g} | {r.webapp:.4g} | {r.diff_pct:+.1f} |")
    out += ["", "## Largest time differences", "",
            "| study | case | quantity | reference (ms) | web app (ms) |", "|---|---|---|---|---|"]
    tm = df[df.unit == "ms"].assign(a=lambda d: d["diff"].abs().fillna(1e9)).sort_values("a", ascending=False)
    for _, r in tm.head(15).iterrows():
        out.append(f"| {r.study} | {r.case} | {r.quantity} | {r.reference:.3g} | {r.webapp:.3g} |")
    out += ["", CAUSES]
    if missing:
        out += ["", f"Not found in the re-run: {len(missing)} entries", ""] + [f"- {a}: {b}" for a, b in missing[:20]]
    open(os.path.join(HERE, "STUDIES.md"), "w").write("\n".join(out) + "\n")
    print("\n".join(out[:20]))


if __name__ == "__main__":
    main()
