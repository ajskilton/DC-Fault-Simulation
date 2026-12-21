// Module worker: one ngspice (WebAssembly, eecircuit-engine) run per worker.
// The worker is terminated after each case so the WebAssembly memory is freed.
// In:  {text, sigs, tstop}
// Out: {type: "progress", value} ... then {type: "done", t, cols, ids, metrics, log}
//      or {type: "error", error, log}
import { computeMetrics } from "./metrics.js";

let tstop = 0;
let logText = "";
const origLog = console.log.bind(console);
const tap = (...a) => {
  const s = a.join(" ");
  const m = s.match(/Reference value\s*:\s*([0-9.eE+-]+)/g);
  if (m && tstop) {
    const v = parseFloat(m[m.length - 1].split(":")[1]);
    if (v === v) self.postMessage({ type: "progress", value: Math.min(1, v / tstop) });
  } else if (logText.length < 200000) logText += s + "\n";
};
console.log = tap;
console.info = tap;

self.onmessage = async (ev) => {
  const { text, sigs } = ev.data;
  tstop = ev.data.tstop;
  try {
    const { Simulation } = await import("./vendor/eecircuit/eecircuit-engine.mjs");
    const sim = new Simulation();
    await sim.start();
    sim.setNetList(text);
    const r = await sim.runSim();
    const errs = sim.getError() || [];
    logText += (sim.getInfo() || "") + (errs.length ? "\n" + errs.join("\n") : "");
    if (!r || !r.numPoints || r.dataType !== "real") throw new Error("ngspice returned no data" + (errs.length ? ": " + errs.join("; ") : ""));
    const idx = {};
    r.data.forEach((d, k) => { idx[d.name.toLowerCase()] = k; });
    const tcol = r.data[idx["time"] ?? 0].values;
    const t = Float64Array.from(tcol);
    const data64 = {};
    const found = [];
    for (const s of sigs) {
      const al = [s.id];
      const mv = s.id.match(/^i\((v[^)]*)\)$/);
      if (mv) al.push(mv[1] + "#branch", mv[1]);
      if (s.id.startsWith("i(@")) al.push(s.id.slice(2, -1));
      const k = al.map((a) => idx[a]).find((k) => k !== undefined);
      if (k === undefined) continue;
      data64[s.id] = Float64Array.from(r.data[k].values);
      r.data[k].values = null;  // release as we go
      found.push(s);
    }
    const metrics = computeMetrics(t, data64, found);
    const cols = found.map((s) => Float32Array.from(data64[s.id]));
    self.postMessage({ type: "done", t, cols, ids: found.map((s) => s.id), metrics, log: logText },
      [t.buffer, ...cols.map((c) => c.buffer)]);
  } catch (e) {
    self.postMessage({ type: "error", error: String(e && e.message || e), log: logText });
  }
};
self.origLog = origLog;
