# netlist_gen: network description → SPICE netlist

`netgen.py` builds an LTspice- or ngspice-compatible transient netlist from a
YAML/JSON description of a DC network: converters, passive buses, cable lines,
earthing and faults. Component models and values match `VSC_1KM_CABLE.asc` and
the Python solvers `dc3t_fault_sim.py`, `dc3t_grid.py`, `dc3t_npc.py`.

## Usage

```bash
pip install pyyaml                      # only needed for .yaml configs
python netgen.py configs/ring.yaml      # -> out/ring.cir (LTspice)
python netgen.py configs/ring.yaml --dialect ngspice
python netgen.py configs/ring.yaml --set lines.L12.length_km=20 --set faults.F1.r_ohm=0.1
python netgen.py configs/ring.yaml --sweep converter_defaults.ner_ohm=0.1,1,10 --sweep faults.F1.type=PP,PG
python verify_ngspice.py configs/ring.yaml   # run in ngspice, print diode peak current and I2t
```

`--set PATH=VALUE` overrides any key (dotted path). `--sweep PATH=V1,V2,...`
writes one netlist per combination, suffixed with the swept values. Numbers may be
plain (`2e-3`) or SPICE-style strings (`"439.3u"`, `"2m"`, `"1meg"`).

## Config schema

Every key has a default in `DEFAULTS` at the top of `netgen.py`; a config only
lists what differs. `*_defaults` blocks apply to every item of that kind and are
overridden per item.

| Block | Key | Default | Meaning |
|---|---|---|---|
| `system` | `v_pole` | 1000 | Initial pole voltage [V] for cable capacitors |
| `sim` | `tstop`, `tstep`, `tmax` | 10 ms, 0.1 µs, 0.1 µs | `.tran` settings |
| | `uic` | true | Start from element ICs |
| | `options` | {} | Extra `.options` (e.g. `{method: gear}`) |
| `models` | `diode` | `D(Is=1e-14 N=1)` | `.model DFW` (LTspice default diode, as in the .asc) |
| | `diode_r_off` | 1e7 | Resistor across each diode (None = omit) |
| | `diode_ammeter_r` | 1e-3 | Series resistor in each diode used to measure its current (None = omit, use `@d[id]` / `I(D)`) |
| | `switch` | `SW(Ron=1u Roff=1G Vt=0.5 Vh=0)` | Timed-fault switch model |
| `cables.<name>` | `L_per_km`, `R_per_km` | 439.3 µH, 0.028 Ω | Series per pole |
| | `C_end_per_km` | 0.37 µF | P–sheath and sheath–N C at each section end |
| | `R_sheath_per_km`, `L_sheath_per_km` | 0.1 Ω, 0 | Sheath series impedance |
| `converter_defaults` / `converters.<T>` | `type` | `capacitor` | `capacitor` (.asc model), `bridge2l` (2-level diode bridge + grid), `npc` (NPC diodes + grid) |
| | `v_pole`, `c_pole` | system, 2 mF | DC link per pole |
| | `ner_ohm` | 1 | Midpoint → sheath bus |
| | `midpoint_earth_ohm` | 0 | 0 = midpoint is earth node |
| | `sheath_earth_ohm` | None | Optional sheath bus → earth |
| | `freewheel_diodes` | true | `capacitor` type: D1 mid→P, D2 N→mid |
| | `v_phase_pk`, `l_choke`, `r_source`, `f`, `alpha_deg`, `star_earthed` | 784 V, 8 mH, 0.01 Ω, 50 Hz, 0°, true | AC side (`bridge2l`, `npc`) |
| `buses.<B>` | `sheath_earth_ohm` | None | Passive junction; any line end that is not a converter becomes a bus |
| `line_defaults` / `lines.<L>` | `from`, `to`, `length_km` | — | Required per line |
| | `cable` | `nexans_al_35` | Key in `cables` |
| | `pi_per_km` | 1 | Section count = round(length × pi_per_km), min 1 |
| | `ammeter`, `ammeter_r` | `resistor`, 1e-5 | Terminal current sensing: `resistor` or `vsource` |
| `fault_defaults` / `faults.<F>` | `line` + `position` (0–1) or `km` | position 0.5 | Fault on a line; the line is split there |
| | `bus` | — | Fault at a bus/converter instead |
| | `type` | `PP` | `PP` P–N, `PG` P–sheath, `NG` N–sheath, `PE` P–earth, `NE` N–earth |
| | `r_ohm` | 1 | Fault resistance |
| | `t_on`, `t_off` | 0, None | 0 and no `t_off` = resistor from t = 0; else switch + PWL |
| `measure` | `diodes` | true | LTspice `.meas` of peak and I²t per diode |

## Node and element names

- Converter / bus `X`: `X_P`, `X_N`, `X_S` (sheath bus); midpoint is `0` unless `midpoint_earth_ohm` > 0 (`X_M`).
- Line `L` ends: `L_a_P/N/S` (from-side), `L_b_P/N/S` (to-side); fault points `L_x1_*`, `L_x2_*`, …
- Terminal currents (bus → line positive): `I(RI_<L>_<a|b><P|N|S>)`, or `I(VI_…)` with `ammeter: vsource`.
- Diode currents: `I(RM<T>_D…)`, the series sensing resistor of diode `D<T>_D…` (anode → `D<T>_D…_m` → `RM…` → cathode).
- Diodes: `D<T>_D1`, `D<T>_D2` (capacitor); `D<T>_Du<ph>`, `D<T>_Dl<ph>` (bridge2l); `D<T>_D1..4<ph>`, `D<T>_Dc1/2<ph>` (npc).

## Examples (`configs/`)

| File | Network |
|---|---|
| `radial.yaml` | T1 hub → T2, T3; 10 km; P–P fault at L12 midpoint |
| `ring.yaml` | Triangle T1–T2–T3; 10 km |
| `meshed.yaml` | Ring + passive hub H via 5.774 km (L/√3) spokes |
| `ring_grid_npc.yaml` | Ring with grid infeed: T1, T2 NPC, T3 2-level; P–G fault 2 km from T2 on L23 |
| `yang2012_sc.yaml` | Yang et al. 2012 Table I: one converter, 1 km to a bolted P–P fault |
| `yang2012_pg.yaml` | Yang et al. 2012 Table II: P–earth fault, R_F 0.5 Ω, no grid infeed |
| `yang2012_pg_grid.yaml` | As above with a 2-level bridge, 392 V phase peak, 8 mH choke |
| `example_4terminal.yaml` | 4 converters, earthed junction, two cable types, 2 pi/km on one line, N–G fault switched on at 1 ms and cleared at 6 ms |

## Verification (ngspice 42)

All five examples run to completion. Against the existing Python solvers
(10 km, NER 1 Ω, R_F 1 Ω, fault at L12 midpoint):

| Case | Diode | Python | ngspice |
|---|---|---|---|
| radial P–P, I²t 0–10 ms | T2 D1 / T3 D1 | 20.46 / 72.66 A²s | 19.98 / 72.67 A²s |
| ring P–P, I²t 0–10 ms | T3 D1 | 305.83 A²s | 305.30 A²s |
| meshed P–P, I²t 0–10 ms; peak | T3 D1 | 153.04 A²s; 423.5 A | 152.57 A²s; 421.2 A |
| ring NPC P–G, 0–40 ms, peak / I²t | T1 D1b | 176.7 A / 189.4 A²s | 176.7 A / 189.3 A²s |
| ring NPC P–G, 0–40 ms, peak / I²t | T3 D1b | 157.0 A / 149.9 A²s | 157.0 A / 149.8 A²s |

P–G capacitor cases: no diode conduction in 0–10 ms in either solver.

A wider comparison (Yang et al. 2012, and 26 cases of the earlier 3-terminal study
over 0–100 ms, including the 2-level and NPC grid-infeed models) is in
[`validation/RESULTS.md`](validation/RESULTS.md). All 531 simulation runs of that study
were re-run with `validation/rerun_studies.py` and compared with
`validation/compare_studies.py`; summary in [`validation/STUDIES.md`](validation/STUDIES.md).

## Notes

- `tmax` = 1 µs gives a numerical overshoot of the diode turn-on peak in ngspice
  (ring T3: 674 A vs 471 A at 0.1 µs); I²t is unaffected. Default is 0.1 µs.
  0.2 µs and 0.5 µs give the same diode peaks and I²t as 0.1 µs to < 0.01 % in the
  study cases checked; 0.5 µs keeps 100 ms runs of large networks under the hosted
  site's 25 M-value limit.
- ngspice's `@d[id]` diode current output shows non-physical spikes of tens of kA to
  MA, about 0.1 µs long, at bridge-diode commutations (KCL at the AC node is violated
  while node voltages are unaffected). Diode currents are therefore read from a series
  1 mΩ resistor (`models.diode_ammeter_r`). With 1e-5 Ω and 1e-4 Ω, some NPC cases
  failed with "timestep too small" at a switch node; 1e-3 Ω ran all 531 cases of
  `validation/rerun_studies.py`. 1 mΩ equals the on-resistance of the earlier
  piecewise-linear diode solver.
- `ammeter: vsource` with ngspice trapezoidal integration stalls at t = 0; add
  `sim.options.method: gear` if 0 V ammeters are wanted in ngspice.
- Element ICs are written as numbers; change voltages in the config and regenerate
  rather than editing the netlist.

## Web front end

`webapp/` is a browser front end for this generator: draw the network, edit all parameters,
import/export the YAML config, run ngspice (including sweeps) and view waveforms, peaks and I²t.
Windows: double-click `webapp\run_windows.bat`. See `webapp/README.md`.
