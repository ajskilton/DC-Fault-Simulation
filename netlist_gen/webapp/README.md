# netgen web front end

Browser front end for `../netgen.py`. Draw a DC network, edit every parameter,
import/export the YAML config, run ngspice (single case or parameter sweep) and
inspect waveforms, peaks and I²t. All netlist construction is done by
`netgen.py`; the app adds a canvas editor, an ngspice runner and post-processing.

![Topology editor](docs/topology.png)
![Results](docs/results.png)

Two ways to run it:

| Version | Runs | Needs | Use for |
|---|---|---|---|
| Local server (`server.py`) | Python + native ngspice on your PC | Python, numpy, PyYAML, ngspice | Long runs, large sweeps, fastest |
| Browser-only (`build_static.py`, GitHub Pages) | Everything inside the browser tab | Nothing installed; a modern browser | Sharing a URL, quick studies up to ~40–60 ms of a 3-terminal NPC network |

## Architecture

| Part | File | Function |
|---|---|---|
| HTTP server | `server.py` | Python standard library `http.server`; serves the UI and a JSON API on `127.0.0.1:8050` |
| Simulation | `sim.py` | Builds the ngspice netlist with `netgen.build()`, adds `.save` vectors and a `.control` block, runs `ngspice -b`, reads the binary raw file (memory-mapped), computes metrics, decimates waveforms |
| UI | `static/index.html`, `app.js`, `style.css` | No build step. Plots use the vendored uPlot 1.6.31 (MIT, `static/vendor/`) |
| Case builder | `cases.py` | Standard-library only; shared by the server and the Pyodide build |
| Browser-only API | `static/localapi.js`, `py-worker.js`, `sim-worker.js`, `metrics.js` | Same JSON API as `server.py`, implemented in the browser (see below) |
| Static build | `build_static.py`, `package.json` | Assembles `_site/` for GitHub Pages; `.github/workflows/pages.yml` runs it |
| Test | `test_webapp.py` | API smoke test: YAML round trip, both netlist dialects, 2-case ngspice sweep, I²t check against the netgen README |

Dependencies: Python ≥ 3.9, `numpy`, `pyyaml`, ngspice. No internet access needed at run time.

## Windows setup

1. **Python.** Install Python 3.11 or later from <https://www.python.org/downloads/windows/>. Tick *Add python.exe to PATH* in the installer.
2. **ngspice.** Download `ngspice-47_64.7z` (or the latest `ngspice-NN_64.7z`) from
   <https://sourceforge.net/projects/ngspice/files/ng-spice-rework/>. Extract it so that
   `C:\Spice64\bin\ngspice_con.exe` exists (Windows 11 Explorer opens `.7z`; otherwise use 7-Zip).
   The server looks for, in order: `--ngspice PATH`, the `NGSPICE` environment variable,
   `ngspice_con` / `ngspice` on `PATH`, `C:\Spice64\bin`, `C:\Spice\bin`,
   `%ProgramFiles%\Spice64\bin`, `%LOCALAPPDATA%\Spice64\bin`. The console build
   `ngspice_con.exe` is preferred; `ngspice.exe` is the GUI build.
3. **Start.** Double-click `netlist_gen\webapp\run_windows.bat`. The first run creates
   `webapp\.venv` and installs `numpy` and `pyyaml`; later runs start directly. The browser
   opens `http://127.0.0.1:8050/`. Close the console window (or Ctrl+C) to stop the server.

   Equivalent manual start from PowerShell:

   ```powershell
   cd netlist_gen\webapp
   py -3 -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   .venv\Scripts\python server.py --ngspice "C:\Spice64\bin\ngspice_con.exe"
   ```
4. **Check.** `.venv\Scripts\python test_webapp.py` should end with `simulation, metrics and decimation OK`.

If ngspice is not found, the status bar shows it in red; the editor, YAML export and
netlist export still work.

Server options: `--port`, `--host` (default 127.0.0.1, local only), `--ngspice PATH`,
`--workers N` (parallel ngspice processes for sweeps, default min(4, cores/2)),
`--runs-dir DIR` (keep raw results; default is a temporary folder deleted on exit),
`--no-browser`.

Linux/macOS: `pip install numpy pyyaml`, install ngspice (`apt install ngspice`, `brew install ngspice`), `python server.py`.

## Use

### Topology tab

| Action | How |
|---|---|
| Add converter / bus | *+ Converter* (C) or *+ Bus* (B), then click the canvas. Shift+click keeps the mode |
| Add line | *+ Line* (L), click the from node, then the to node |
| Add fault | *+ Fault* (F), click a line at the fault position (stored as `position`, 0–1 from the `from` end) or click a node (bus fault) |
| Move | Drag nodes (10-unit grid; hold Alt for free placement). Drag a fault marker along its line to change `position` |
| Pan / zoom | Drag the background / mouse wheel. *Fit* resets the view |
| Edit | Click an item; the right panel lists all of its `netgen.py` parameters. Blank = inherited default (shown grey); blue = set on this item. Numbers accept SPICE suffixes (`439.3u`, `2m`, `1meg`) |
| Global settings | Click empty canvas. System, `sim`, `models`, `*_defaults` blocks and cable types (add new cable types here) |
| Rename | Edit *Name*; references in lines, faults and layout are updated |
| Delete / undo | Del, Ctrl+Z, Ctrl+Y |

The current network is kept in browser local storage between sessions.

### Config files

- *Import* reads `.yaml`, `.yml` or `.json` (any `netgen.py` config; the `configs/` examples are also under *Examples*).
- *YAML* shows the config as written by the app; it can be edited in place and applied, or downloaded.
  The file is a valid `netgen.py` input: `python netgen.py my_network.yaml`.
- Canvas positions are stored in a `layout:` block (`name: [x, y]`). `netgen.py` ignores it.
  Imported configs without it get an automatic layout.
- Passive buses that are only referenced by lines are written to `buses:` with empty settings on import.
- *Netlist* shows and downloads the LTspice or ngspice netlist for the current config.

### Running

*Run* (Ctrl+Enter) opens the run dialog. Optional sweep rows take a dotted parameter
path (same syntax as `netgen.py --set/--sweep`, suggestions are listed) and comma-separated
values; every combination is run, up to 200 cases. The status bar shows progress from
ngspice's time reference; *Cancel* kills the running processes.

The simulated netlist is the `netgen.py` ngspice dialect with the `.save` line replaced by:
pole and sheath voltages at every converter and bus, P/N/sheath currents at both ends of every
line (`@RI_…[i]`, or `I(VI_…)` with `ammeter: vsource`), fault resistor currents
(`@RF_…[i]`), every diode current (`@RM…[i]`, the diode's series sensing resistor) and the AC source currents of
`bridge2l`/`npc` converters. *Case netlist* in the Results tab shows the exact file.

A case is refused if its raw file would exceed 4 GB (≈ tstop / min(tmax, tstep) × vectors × 8 bytes).
At the default 0.1 µs step, 40 ms with ~80 vectors is ≈ 260 MB.

### Results tab

- **Plots.** Tick signals in the left list to add them to the active (blue) plot; *Add plot* adds a panel.
  Drag horizontally on a plot to zoom all plots to that window; double-click or *Full time range* resets.
  Waveforms are min/max-decimated to the plot width and re-fetched at full resolution as you zoom,
  so peaks are never lost.
- **Metrics.** Per signal: max, min and their times, |peak|, I²t (∫i² dt, trapezoidal, on the
  full-resolution ngspice time points) and final value. Summary tiles: fault current peak and I²t,
  highest diode peak and I²t, highest line-terminal |I|, highest node |V|. *Metrics for visible
  window* recomputes over the zoomed window (e.g. to exclude the post-clearing interval).
  Rows can be sorted, filtered and clicked to plot.
- **Sweeps.** A table of the summary metrics per case; click a row to load the case.
- **Export.** *Metrics CSV*, *Sweep CSV*, *Waveforms CSV* (full resolution, active plot's
  signals, visible window), *Case netlist*, *ngspice log*.

Sign conventions are those of `netgen.py`: line terminal current is positive from the bus into the
line; diode current is anode to cathode; fault current flows through `RF_<F>` from the first to the
second node of the fault pair (P→N for PP).

## Browser-only version (GitHub Pages)

The same UI with no server: `netgen.py` and `cases.py` run in [Pyodide](https://pyodide.org)
(CPython compiled to WebAssembly, in a web worker) and the simulation runs in
[eecircuit-engine](https://github.com/eelab-dev/EEcircuit-engine), ngspice 45.2 compiled to
WebAssembly (single-threaded, so no cross-origin-isolation headers are needed and it works under
GitHub Pages' `/<repo>/` sub-path). Metrics and decimation are a JS port of `sim.py`
(`static/metrics.js`). Nothing is uploaded anywhere; all files and results stay in the browser.

### Verification against native ngspice 42 (local server)

| Case | Signal | Native | Browser |
|---|---|---|---|
| `ring.yaml` P–P, 10 ms | T3 D1 peak / I²t | 471.03 A / 305.86 A²s | 471.03 A / 305.86 A²s |
| `yang2012_pg_grid.yaml`, 40 ms | T1 Dua peak / I²t | 182.7 A / 190.9 A²s | 182.68 A / 190.89 A²s |
| `ring_grid_npc.yaml`, 40 ms | T1 D1b peak / I²t (`@d[id]`, before the series sensing resistor) | 222.8 A / 379.43 A²s | 222.76 A / 379.43 A²s |

### Limits (measured in headless Chromium, 4-core Linux VM)

| Case | Time points × vectors | Run time | Browser memory (all processes) |
|---|---|---|---|
| `ring.yaml`, 10 ms | 1.0e5 × 36 | ~9 s | ~0.8 GB (Node.js) |
| `ring_grid_npc.yaml`, 40 ms | 2.0e5 × 81 | 31 s (native: 16 s) | 2.2 GB |
| `ring_grid_npc.yaml`, 60 ms | 3.0e5 × 81 | 45 s | 3.0 GB |
| `ring_grid_npc.yaml`, 100 ms | 5.0e5 × 81 | refused | (3.6 GB in Node.js) |

- A case is refused above 25 M stored values (time points × saved vectors); WebAssembly memory is
  limited to 4 GB per tab and ngspice keeps all vectors in memory.
- Cases run one at a time (one worker each, discarded afterwards to free memory).
  Simulation is ~2× slower than native ngspice and there is no progress percentage, only elapsed time.
- Waveforms are kept as 32-bit floats (metrics over the full run are computed from 64-bit data before
  conversion). Waveforms of older cases are dropped above 1.2 GB; their metrics stay in the sweep table.
- First visit downloads ~35 MB (Pyodide 13 MB, ngspice 20 MB); later visits use the browser cache.

### Build and publish

Local build and check:

```bash
cd netlist_gen/webapp
npm ci                       # pyodide 0.27.7, eecircuit-engine 1.9.0, js-yaml 4.1.0 (pinned in package-lock.json)
python build_static.py       # -> _site/ (~35 MB)
python -m http.server -d _site 8000    # http://127.0.0.1:8000/
```

`index.html` must be served over http(s); opening it from disk does not work. Any static host works
(GitHub Pages, Netlify, a university web space).

GitHub Pages: `.github/workflows/pages.yml` builds `_site` and deploys it on every push to `main`
that touches `netlist_gen/`, or manually from the Actions tab. One-time setup by the repository owner:

1. Pages on a **private** repository requires a paid GitHub plan (Pro, Team or Enterprise). On GitHub
   Free the repository has to be public. A Pages site is public on the internet in either case,
   except on Enterprise Cloud with private Pages.
2. Settings → Pages → Build and deployment → Source: **GitHub Actions**.
3. Actions → *Pages (netgen web app)* → *Run workflow* (or push to `main`).
   The site is then at `https://<user>.github.io/<repo>/`.

Until step 2 is done, the deploy job of that workflow fails; the build job still shows whether the site builds.

Third-party runtime files are fetched by `npm ci` at build time and not stored in git:
Pyodide (MPL-2.0), eecircuit-engine (MIT; contains ngspice, modified BSD licence), js-yaml (MIT).

## Notes

- The ngspice caveats in `../README.md` apply (0.1 µs max step, no diode `Rs`, `method: gear` with
  `vsource` ammeters). The integration method is selectable under Global settings → Simulation.
- The default diode has no series resistance. If a DC link is driven to reverse polarity (for
  example after an inductive current is interrupted by a fault `t_off`), the bridge diodes conduct
  it with only the exponential diode law as limit and peaks in the MA range appear. Check the
  waveform before using such a peak.
- The server binds to 127.0.0.1 and has no authentication; do not expose it with `--host 0.0.0.0`
  on an untrusted network.
