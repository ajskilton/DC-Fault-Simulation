# Earlier 3-terminal study re-run in the web app

531 simulation runs (`rerun_studies.py`) through the web app's simulation path (`cases.build_case` → ngspice 42), compared with every simulation result table of the study (`compare_studies.py`). All values: `study_comparison.csv`.

Relative differences are counted where the reference is at least 1 A, 1 A²s or 10 V. Times are absolute differences in ms.

**Result.** All 531 runs completed. The values the report quotes (worst-diode peak and I²t per case, I²t to AC-breaker opening, NPC switch-diode values, clearing times, onset times, sheath and NER peaks) agree with the earlier solvers: median difference 0.06–0.25 %, clearing and onset times within 0.4 ms. The larger differences are explained under *Causes* below; where they come from the earlier solver's 2 µs step, the web app value is the more accurate one.

Step: 0.2 µs for all models (0.1 µs gives the same diode peaks and I²t to < 0.01 %). On the hosted (in-browser) site, 100 ms runs of the 2-level, NPC and meshed cases exceed its 25 M-value limit at 0.2 µs; `sim.tmax: 5e-7` keeps them under it and gives the same peaks and I²t to < 0.01 % (checked: 2-level meshed 5 and 30 km, capacitor meshed 10 km). Spot checks in the browser build gave identical numbers to native ngspice.

| study | values compared | within 1 % | within 5 % | median abs. diff | max abs. diff | times: max abs. diff (ms) |
|---|---|---|---|---|---|---|
| Capacitor sweep (no grid) | 6624 | 2017 / 2582 | 2417 / 2582 | 0.34 % | 100.0 % |  |
| Worst diode per case (no grid) | 432 | 255 / 300 | 290 / 300 | 0.25 % | 17.6 % |  |
| 2-level grid sweep | 16128 | 8862 / 9374 | 9206 / 9374 | 0.07 % | 17.5 % |  |
| Worst diode per case (2-level grid) | 432 | 401 / 407 | 407 / 407 | 0.06 % | 1.7 % |  |
| Line terminals (no grid) | 8448 | 4593 / 6045 | 5059 / 6045 | 0.12 % | 100.5 % |  |
| Line terminals (2-level grid) | 8448 | 6777 / 7133 | 7123 / 7133 | 0.01 % | 5.3 % |  |
| NER sweep 0.1 ohm - 1 kohm | 3936 | 2548 / 2703 | 2693 / 2703 | 0.14 % | 17.6 % |  |
| I2t to AC breaker opening | 960 | 660 / 660 | 660 / 660 | 0.07 % | 0.4 % |  |
| Transients vs NER (10 km) | 225 | 134 / 144 | 143 / 144 | 0.08 % | 5.1 % | 0.37 (0 n/a) |
| NPC, 10 km | 150 | 54 / 66 | 60 / 66 | 0.17 % | 5.9 % | 0.02 (0 n/a) |
| Clearing time vs I2t rating | 54 | – | – | – | – | 0.11 (0 n/a) |
| Fault position (P-P, NPC) | 168 | 43 / 48 | 47 / 48 | 0.21 % | 5.8 % | 0.23 (0 n/a) |

## Largest relative differences

| study | case | quantity | reference | web app | diff % |
|---|---|---|---|---|---|
| Line terminals (no grid) | meshed 20 km NER 1 PG RF 1 | L1H@H VP_min | -17.47 | 0.09542 | +100.5 |
| Line terminals (no grid) | meshed 20 km NER 1 PG RF 1 | L2H@H VP_min | -17.47 | 0.09542 | +100.5 |
| Line terminals (no grid) | meshed 20 km NER 1 PG RF 1 | L3H@H VP_min | -17.47 | 0.09542 | +100.5 |
| Line terminals (no grid) | meshed 30 km NER 0.1 PG RF 1 | L1H@H VP_min | -17.37 | 0.09224 | +100.5 |
| Line terminals (no grid) | meshed 30 km NER 0.1 PG RF 1 | L2H@H VP_min | -17.37 | 0.09224 | +100.5 |
| Line terminals (no grid) | meshed 30 km NER 0.1 PG RF 1 | L3H@H VP_min | -17.37 | 0.09224 | +100.5 |
| Line terminals (no grid) | meshed 10 km NER 1 PG RF 1 | L3H@H VP_min | -19.15 | 0.006816 | +100.0 |
| Line terminals (no grid) | meshed 10 km NER 1 PG RF 1 | L1H@H VP_min | -19.15 | 0.006816 | +100.0 |
| Line terminals (no grid) | meshed 10 km NER 1 PG RF 1 | L2H@H VP_min | -19.15 | 0.006816 | +100.0 |
| Capacitor sweep (no grid) | radial 20 km NER 1 PG RF 1 | T1_D1 peak | 1.92 | 4.726e-07 | -100.0 |
| Line terminals (no grid) | meshed 5 km NER 1 PG RF 1 | L2H@H VP_min | -22.82 | -0.007916 | +100.0 |
| Line terminals (no grid) | meshed 5 km NER 1 PG RF 1 | L1H@H VP_min | -22.82 | -0.007916 | +100.0 |
| Line terminals (no grid) | meshed 5 km NER 1 PG RF 1 | L3H@H VP_min | -22.82 | -0.007916 | +100.0 |
| Line terminals (no grid) | meshed 5 km NER 0.1 PG RF 1 | L2H@H VP_min | -30.7 | -0.03509 | +99.9 |
| Line terminals (no grid) | meshed 5 km NER 0.1 PG RF 1 | L1H@H VP_min | -30.7 | -0.03509 | +99.9 |
| Line terminals (no grid) | meshed 5 km NER 0.1 PG RF 1 | L3H@H VP_min | -30.7 | -0.03509 | +99.9 |
| Line terminals (no grid) | meshed 10 km NER 0.1 PG RF 1 | L1H@H VP_min | -30.96 | -0.04166 | +99.9 |
| Line terminals (no grid) | meshed 10 km NER 0.1 PG RF 1 | L2H@H VP_min | -30.96 | -0.04166 | +99.9 |
| Line terminals (no grid) | meshed 10 km NER 0.1 PG RF 1 | L3H@H VP_min | -30.96 | -0.04166 | +99.9 |
| Line terminals (no grid) | meshed 20 km NER 0.1 PG RF 1 | L3H@H VP_min | -23.28 | -0.1029 | +99.6 |
| Line terminals (no grid) | meshed 20 km NER 0.1 PG RF 1 | L1H@H VP_min | -23.28 | -0.1029 | +99.6 |
| Line terminals (no grid) | meshed 20 km NER 0.1 PG RF 1 | L2H@H VP_min | -23.28 | -0.1029 | +99.6 |
| Line terminals (no grid) | meshed 20 km NER 1 PG RF 0.1 | L1H@H VP_min | -44.16 | -0.2666 | +99.4 |
| Line terminals (no grid) | meshed 20 km NER 1 PG RF 0.1 | L2H@H VP_min | -44.16 | -0.2666 | +99.4 |
| Line terminals (no grid) | meshed 20 km NER 1 PG RF 0.1 | L3H@H VP_min | -44.16 | -0.2666 | +99.4 |

## Largest time differences

| study | case | quantity | reference (ms) | web app (ms) |
|---|---|---|---|---|
| Transients vs NER (10 km) | meshed 10 km NER 1 PG RF 0.1 | sheath voltage peak time | 2.52 | 2.15 |
| Fault position (P-P, NPC) | meshed 10 km x 0 | t at 2000 A2s | 15.1 | 15.3 |
| Transients vs NER (10 km) | radial 10 km NER 1 PG RF 0.1 | fault current peak time | 2.05 | 2.25 |
| Transients vs NER (10 km) | ring 10 km NER 1 PP RF 0.1 | fault current peak time | 3.32 | 3.51 |
| Transients vs NER (10 km) | meshed 10 km NER 0.1 PG RF 0.1 | fault current peak time | 2.62 | 2.81 |
| Fault position (P-P, NPC) | meshed 10 km x 0.25 | t at 2000 A2s | 20.8 | 20.6 |
| Fault position (P-P, NPC) | radial 10 km x 0.25 | t at 2000 A2s | 29.8 | 30 |
| Transients vs NER (10 km) | radial 10 km NER 1 PP RF 0.1 | fault current peak time | 3.32 | 3.17 |
| Clearing time vs I2t rating | P-P 5 km | t at 4000 A2s | 55.5 | 55.6 |
| Fault position (P-P, NPC) | radial 5 km x 0 | t at 2000 A2s | 16.9 | 17 |
| Fault position (P-P, NPC) | meshed 10 km x 0.5 | t at 2000 A2s | 32.2 | 32.1 |
| Fault position (P-P, NPC) | meshed 5 km x 0.25 | t at 500 A2s | 6.6 | 6.5 |
| Fault position (P-P, NPC) | radial 5 km x 0.5 | t at 2000 A2s | 13.6 | 13.5 |
| Clearing time vs I2t rating | P-P 5 km | t at 2000 A2s | 13.6 | 13.5 |
| Fault position (P-P, NPC) | ring 10 km x 0.1 | t at 500 A2s | 5.1 | 5.01 |

## Causes of the larger differences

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

