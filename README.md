# DC Fault Simulation

Web front end for drawing DC network topologies (converters, buses, cable lines, faults) and
simulating DC faults with ngspice. Shows waveforms, peaks and I²t for diodes, line terminals and
faults, with parameter sweeps and YAML import/export.

**Live version:** <https://ajskilton.github.io/DC-Fault-Simulation/> (runs entirely in the browser;
netgen.py in Pyodide, ngspice 45.2 as WebAssembly).

| Path | Content |
|---|---|
| `netlist_gen/netgen.py` | YAML/JSON network description → LTspice/ngspice netlist ([README](netlist_gen/README.md)) |
| `netlist_gen/configs/` | Example networks (radial, ring, meshed, grid infeed with NPC, 4-terminal) |
| `netlist_gen/webapp/` | Web app: local server version (native ngspice, Windows launcher) and browser-only build ([README](netlist_gen/webapp/README.md)) |
| `.github/workflows/pages.yml` | Builds the browser-only version and deploys it to GitHub Pages |

Quick start, local version on Windows: install Python and ngspice (`C:\Spice64`), then run
`netlist_gen\webapp\run_windows.bat`. Details in `netlist_gen/webapp/README.md`.
