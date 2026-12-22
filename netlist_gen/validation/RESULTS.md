# Validation of netgen.py + ngspice

`run_validation.py` runs each case through the same path as the web app
(`cases.build_case` → ngspice 42, binary raw file) and compares it with

1. Yang, Fletcher, O'Reilly, "Short-circuit and ground fault analyses and location in
   VSC-based DC network cables", IEEE TIE 59(10), 2012, Tables I and II
   (`configs/yang2012_*.yaml`);
2. the Python MNA solvers of the earlier 3-terminal study (`dc3t_fault_sim.py`,
   `dc3t_grid.py`, `dc3t_npc.py`; trapezoidal, 2 µs step, 20 µs output). Reference
   values: `reference_dc3t_10km.csv` (10 km, NER 1 Ω, fault at the L12 midpoint) and
   `npc_10km_summary.csv` (in the script).

Run: `python validation/run_validation.py --jobs 3` (about 7 min on 3 cores). Output:
`results.csv`. Step 0.1 µs (capacitor) or 0.2 µs (bridge2l, npc), 0–100 ms. Diode currents are
read from a 1 mΩ series resistor (`models.diode_ammeter_r`).

The browser build (ngspice 45.2 WASM) gives the same numbers as native ngspice
(checked on the ring, Yang grid, 2-level and NPC examples).

## Result

All quantities agree within 2.5 % except those listed under *Differences*, which are
small early-time I²t values affected by the reference solver's 2 µs step, or the
angle-dependent conduction onset. 79 of the 99 compared quantities agree within 0.5 %.

## Yang et al. 2012

| case | quantity | reference | netgen + ngspice | diff % |
|---|---|---|---|---|
| Yang SC | t1 (v_dc = 0) [ms] | 4.47 | 4.47089 | +0.02 |
| Yang SC | cable current at t1 [A] | 2618 | 2616.77 | -0.05 |
| Yang SC | peak cable current [A] | 2990 | 2993.87 | +0.13 |
| Yang SC | i(t1 + 4.67 ms) / i(t1) | 0.359 | 0.357336 | -0.46 |
| Yang PG | v_dc,pos at 1 ms [V] | 475 | 474.979 | -0.00 |
| Yang PG | v_dc,pos at 3.88 ms [V] | 365.6 | 365.589 | -0.00 |
| Yang PG | v_dc,pos at 10 ms [V] | 206.1 | 206.087 | -0.01 |
| Yang PG | peak cable current [A] | 800 | 801.636 | +0.20 |
| Yang PG | freewheel diode peak [A] | 0 | 0 |  |

P–earth fault with grid infeed (`yang2012_pg_grid.yaml`), phase-a angle α at fault
inception. Earlier solver: 183.5–183.9 A, first conduction 3.87–6.48 ms by angle.
Paper: 185 A, t1 = 3.88 ms.

| α (deg) | diode peak (A) | first conduction (ms) |
|---|---|---|
| 0 | 183.4 | 4.33 |
| 30 | 183.7 | 3.87 |
| 60 | 183.7 | 6.48 |
| 90 | 183.5 | 5.32 |
| 120 | 183.4 | 4.33 |
| 150 | 183.7 | 3.87 |
| 180 | 183.7 | 6.48 |
| 210 | 183.5 | 5.32 |
| 240 | 183.4 | 4.33 |
| 270 | 183.7 | 3.87 |
| 300 | 183.7 | 6.48 |
| 330 | 183.5 | 5.32 |

## Earlier 3-terminal study, 10 km, NER 1 Ω

For each case the diode with the largest 0–100 ms I²t in the reference is compared.
Fault current peak is taken from t = 20 µs on: at t = 0+ the cable capacitance at the
fault node discharges through R_F (V/R_F, about 40 ns), which the reference solver
does not resolve (full maxima are in `results.csv`).

| case | quantity | reference | netgen + ngspice | diff % |
|---|---|---|---|---|
| bridge2l meshed PG RF 0.1 | fault current peak, t >= 20 us [A] | 876.988 | 879.184 | +0.25 |
| bridge2l meshed PG RF 0.1 | T1_Dub peak [A] | 241.045 | 240.986 | -0.02 |
| bridge2l meshed PG RF 0.1 | T1_Dub I2t 0-10 ms [A2s] | 0.94067 | 0.940284 | -0.04 |
| bridge2l meshed PG RF 0.1 | T1_Dub I2t 0-100 ms [A2s] | 984.145 | 983.497 | -0.07 |
| bridge2l meshed PP RF 0.1 | fault current peak, t >= 20 us [A] | 1733.5 | 1734.37 | +0.05 |
| bridge2l meshed PP RF 0.1 | T1_Dlc peak [A] | 495.746 | 495.579 | -0.03 |
| bridge2l meshed PP RF 0.1 | T1_Dlc I2t 0-10 ms [A2s] | 299.303 | 297.679 | -0.54 |
| bridge2l meshed PP RF 0.1 | T1_Dlc I2t 0-100 ms [A2s] | 3701.62 | 3695.62 | -0.16 |
| bridge2l radial PG RF 0.1 | fault current peak, t >= 20 us [A] | 841.069 | 842.279 | +0.14 |
| bridge2l radial PG RF 0.1 | T2_Dua peak [A] | 248.636 | 248.536 | -0.04 |
| bridge2l radial PG RF 0.1 | T2_Dua I2t 0-10 ms [A2s] | 221.416 | 221.24 | -0.08 |
| bridge2l radial PG RF 0.1 | T2_Dua I2t 0-100 ms [A2s] | 1022.33 | 1021.52 | -0.08 |
| bridge2l radial PP RF 0.1 | fault current peak, t >= 20 us [A] | 1674.46 | 1675.24 | +0.05 |
| bridge2l radial PP RF 0.1 | T2_Dlc peak [A] | 549.873 | 549.622 | -0.05 |
| bridge2l radial PP RF 0.1 | T2_Dlc I2t 0-10 ms [A2s] | 545.263 | 541.34 | -0.72 |
| bridge2l radial PP RF 0.1 | T2_Dlc I2t 0-100 ms [A2s] | 4302.55 | 4290.4 | -0.28 |
| bridge2l ring PG RF 0.1 | fault current peak, t >= 20 us [A] | 863.697 | 866.036 | +0.27 |
| bridge2l ring PG RF 0.1 | T1_Dub peak [A] | 252.496 | 252.442 | -0.02 |
| bridge2l ring PG RF 0.1 | T1_Dub I2t 0-10 ms [A2s] | 0.272961 | 0.272856 | -0.04 |
| bridge2l ring PG RF 0.1 | T1_Dub I2t 0-100 ms [A2s] | 997.391 | 996.74 | -0.07 |
| bridge2l ring PP RF 0.1 | fault current peak, t >= 20 us [A] | 1701.16 | 1699.43 | -0.10 |
| bridge2l ring PP RF 0.1 | T2_Dlc peak [A] | 487.277 | 487.084 | -0.04 |
| bridge2l ring PP RF 0.1 | T2_Dlc I2t 0-10 ms [A2s] | 318.132 | 316.15 | -0.62 |
| bridge2l ring PP RF 0.1 | T2_Dlc I2t 0-100 ms [A2s] | 3846.74 | 3841.48 | -0.14 |
| capacitor meshed PG RF 0.1 | fault current peak, t >= 20 us [A] | 876.982 | 879.19 | +0.25 |
| capacitor meshed PG RF 0.1 | T3_D1 peak [A] | 115.567 | 112.772 | -2.42 |
| capacitor meshed PG RF 0.1 | T3_D1 I2t 0-10 ms [A2s] | 0.0587752 | 0.0402881 | -31.45 |
| capacitor meshed PG RF 0.1 | T3_D1 I2t 0-100 ms [A2s] | 12.5222 | 12.4078 | -0.91 |
| capacitor meshed PP RF 0.1 | fault current peak, t >= 20 us [A] | 1727.31 | 1728.28 | +0.06 |
| capacitor meshed PP RF 0.1 | T3_D1 peak [A] | 905.016 | 906.789 | +0.20 |
| capacitor meshed PP RF 0.1 | T3_D1 I2t 0-10 ms [A2s] | 2980.8 | 2981.57 | +0.03 |
| capacitor meshed PP RF 0.1 | T3_D1 I2t 0-100 ms [A2s] | 6015.36 | 6004.28 | -0.18 |
| capacitor meshed PP RF 1 | fault current peak, t >= 20 us [A] | 1044.3 | 1044.48 | +0.02 |
| capacitor meshed PP RF 1 | T3_D1 peak [A] | 423.468 | 421.154 | -0.55 |
| capacitor meshed PP RF 1 | T3_D1 I2t 0-10 ms [A2s] | 153.037 | 152.572 | -0.30 |
| capacitor meshed PP RF 1 | T3_D1 I2t 0-100 ms [A2s] | 162.298 | 161.612 | -0.42 |
| capacitor radial PG RF 0.1 | fault current peak, t >= 20 us [A] | 840.538 | 842.285 | +0.21 |
| capacitor radial PG RF 0.1 | T3_D1 peak [A] | 172.101 | 173.125 | +0.60 |
| capacitor radial PG RF 0.1 | T3_D1 I2t 0-10 ms [A2s] | 5.41711e-11 | 6.80511e-21 | -100.00 |
| capacitor radial PG RF 0.1 | T3_D1 I2t 0-100 ms [A2s] | 87.0865 | 88.0693 | +1.13 |
| capacitor radial PP RF 0.1 | fault current peak, t >= 20 us [A] | 1669.55 | 1671.99 | +0.15 |
| capacitor radial PP RF 0.1 | T2_D2 peak [A] | 801.675 | 801.185 | -0.06 |
| capacitor radial PP RF 0.1 | T2_D2 I2t 0-10 ms [A2s] | 2104.43 | 2101.88 | -0.12 |
| capacitor radial PP RF 0.1 | T2_D2 I2t 0-100 ms [A2s] | 2709.79 | 2700.67 | -0.34 |
| capacitor radial PP RF 1 | fault current peak, t >= 20 us [A] | 1029.37 | 1030.39 | +0.10 |
| capacitor radial PP RF 1 | T3_D2 peak [A] | 297.05 | 297.28 | +0.08 |
| capacitor radial PP RF 1 | T3_D2 I2t 0-10 ms [A2s] | 72.656 | 72.6618 | +0.01 |
| capacitor radial PP RF 1 | T3_D2 I2t 0-100 ms [A2s] | 268.877 | 270.633 | +0.65 |
| capacitor ring PG RF 0.1 | fault current peak, t >= 20 us [A] | 863.697 | 866.041 | +0.27 |
| capacitor ring PG RF 0.1 | T3_D1 peak [A] | 262.776 | 262.099 | -0.26 |
| capacitor ring PG RF 0.1 | T3_D1 I2t 0-10 ms [A2s] | 44.9087 | 44.7305 | -0.40 |
| capacitor ring PG RF 0.1 | T3_D1 I2t 0-100 ms [A2s] | 47.488 | 47.2854 | -0.43 |
| capacitor ring PP RF 0.1 | fault current peak, t >= 20 us [A] | 1696.84 | 1694.22 | -0.15 |
| capacitor ring PP RF 0.1 | T3_D2 peak [A] | 769.605 | 769.814 | +0.03 |
| capacitor ring PP RF 0.1 | T3_D2 I2t 0-10 ms [A2s] | 1936.05 | 1936.85 | +0.04 |
| capacitor ring PP RF 0.1 | T3_D2 I2t 0-100 ms [A2s] | 4437.95 | 4431.44 | -0.15 |
| capacitor ring PP RF 1 | fault current peak, t >= 20 us [A] | 1036.87 | 1037.08 | +0.02 |
| capacitor ring PP RF 1 | T3_D1 peak [A] | 469.829 | 469.496 | -0.07 |
| capacitor ring PP RF 1 | T3_D1 I2t 0-10 ms [A2s] | 305.825 | 305.301 | -0.17 |
| capacitor ring PP RF 1 | T3_D1 I2t 0-100 ms [A2s] | 348.706 | 347.774 | -0.27 |

NPC converters (`converter_defaults.type: npc`, ring, R_F 0.1 Ω), against
`npc_10km_summary.csv`:

| case | quantity | reference | netgen + ngspice | diff % |
|---|---|---|---|---|
| NPC ring PG RF 0.1 | worst switch-diode I2t 0-100 ms [A2s] | 995.27 | 993.991 | -0.13 |
| NPC ring PG RF 0.1 | switch-diode peak [A] | 252.37 | 252.279 | -0.04 |
| NPC ring PG RF 0.1 | clamp-diode peak [A] | 0 | 7.26464e-05 |  |
| NPC ring PG RF 0.1 | diode onset [ms] | 3 | 2.99964 | -0.01 |
| NPC ring PP RF 0.1 | worst switch-diode I2t 0-100 ms [A2s] | 3813.09 | 3804.77 | -0.22 |
| NPC ring PP RF 0.1 | switch-diode peak [A] | 519.31 | 519.13 | -0.03 |
| NPC ring PP RF 0.1 | clamp-diode peak [A] | 245.9 | 245.848 | -0.02 |
| NPC ring PP RF 0.1 | diode onset [ms] | 1.71 | 1.70544 | -0.27 |

## Differences

| case | quantity | diff | cause |
|---|---|---|---|
| bridge2l P–P, 3 topologies | worst-diode I²t 0–10 ms | −1.4 to −3.2 % | Reference 2 µs step at the turn-on edge; peaks agree to 0.01 % and 0–100 ms I²t to < 0.7 % |
| capacitor meshed P–G | T3 D1 I²t 0–10 ms | 0.041 vs 0.059 A²s | Conduction starts just before 10 ms; absolute difference 0.02 A²s |
| capacitor radial P–G | T3 D1 I²t 0–10 ms | ≈ 0 vs 5e-11 A²s | No conduction in 0–10 ms in either |
| Yang PG grid | first conduction | 3.87–6.48 ms | Depends on α; same range as the earlier solver |

## Diode current measurement

The first runs read diode currents from ngspice's `@d[id]`. In bridge models these
showed spikes of 13–42 kA (Yang grid case) and up to MA (`ring_grid_npc.yaml`, T3),
5 points over about 0.1 µs. At the spike the two diodes of one leg read large and
opposite currents while the choke current and all node voltages are continuous, so
KCL at the AC node is violated: the output is wrong, the solution is not. Diode
currents now come from a 1 mΩ series resistor in each diode
(`models.diode_ammeter_r`). Yang grid case, α = 0:

| | `@d[id]` | series resistor | earlier solver | paper |
|---|---|---|---|---|
| Dub peak (A) | 13 600 | 183.4 | 183.5–183.9 | 185 |
| Dub I²t 0–40 ms (A²s) | 260.4 | 254.4 | | |

In the Yang short-circuit case the `@d[id]` D1 peak was 2917 A, above the cable
current at t1 (2617 A), which cannot occur; the resistor gives 2551 A. Diode values in
the capacitor and NPC examples that did not show spikes are unchanged
(ring T3 D1, 0–10 ms: 305.92 → 305.30 A²s; ring_grid_npc T1 D1b: 222.8 → 222.7 A,
379.4 → 379.3 A²s).
