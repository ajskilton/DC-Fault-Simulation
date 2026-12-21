// In-browser implementation of the server.py JSON API, used by the static
// (GitHub Pages) build. netgen.py runs in Pyodide (py-worker.js); ngspice runs
// as WebAssembly (sim-worker.js). Responses have the same shape as server.py.
import yaml from "./vendor/js-yaml/js-yaml.mjs";
import { computeMetrics, decimate } from "./metrics.js";

const BASE = new URL("./", import.meta.url);           // .../static/
const SITE = new URL("../", BASE);                      // site root
// Browser limit: stored values per case (time points x vectors). 40 ms of the
// NPC ring example (2e5 points x 80 vectors) needs ~1.7 GB in the simulator.
const MAX_VALUES = 25e6;
const WAVE_BUDGET = 1.2e9;                              // bytes of Float32 waveforms kept

/* ---------- Pyodide worker ---------- */
let pyw = null, pyId = 0;
const pyPending = new Map();
function py(op, args = {}) {
  if (!pyw) {
    pyw = new Worker(new URL("py-worker.js", BASE), { type: "module" });
    pyw.onmessage = (ev) => {
      const p = pyPending.get(ev.data.id);
      pyPending.delete(ev.data.id);
      if (p) ev.data.ok ? p.res(ev.data.result) : p.rej(new Error(ev.data.error));
    };
    pyw.onerror = (e) => { for (const p of pyPending.values()) p.rej(new Error("Python worker failed: " + e.message)); pyPending.clear(); };
  }
  const id = ++pyId;
  return new Promise((res, rej) => { pyPending.set(id, { res, rej }); pyw.postMessage({ id, op, ...args }); });
}

/* ---------- YAML (same layout as server.py dump_yaml) ---------- */
const KEY_ORDER = ["title", "name", "system", "sim", "models", "cables", "converter_defaults",
  "bus_defaults", "line_defaults", "fault_defaults", "measure", "converters", "buses", "lines", "faults", "layout"];
const isObj = (x) => x && typeof x === "object" && !Array.isArray(x);
const flat = (v) => (Array.isArray(v) ? v : Object.values(v)).every((x) => !(x && typeof x === "object"));
function sc(v) {
  if (typeof v === "number" && Number.isFinite(v)) {
    let s = String(+v.toPrecision(10));
    if (/e/i.test(s) && !/\./.test(s.split(/e/i)[0])) s = s.replace(/e/i, ".0e");  // PyYAML reads 1.0e-3 as float
    return s;
  }
  return yaml.dump(v, { flowLevel: 0, lineWidth: -1 }).trim();
}
function emit(obj, ind) {
  let out = "";
  for (const [k, v] of Object.entries(obj)) {
    const key = sc(k);
    if (Array.isArray(v)) out += `${ind}${key}: [${v.map(sc).join(", ")}]\n`;
    else if (isObj(v)) {
      if (!Object.keys(v).length) out += `${ind}${key}: {}\n`;
      else if (flat(v)) out += `${ind}${key}: {${Object.entries(v).map(([a, b]) => `${sc(a)}: ${Array.isArray(b) ? `[${b.map(sc).join(", ")}]` : sc(b)}`).join(", ")}}\n`;
      else out += `${ind}${key}:\n` + emit(v, ind + "  ");
    } else out += `${ind}${key}: ${sc(v)}\n`;
  }
  return out;
}
export function dumpYaml(cfg) {
  const ordered = {};
  for (const k of KEY_ORDER) if (k in cfg) ordered[k] = cfg[k];
  for (const k of Object.keys(cfg)) if (!(k in ordered)) ordered[k] = cfg[k];
  let out = (cfg.title ? `# ${cfg.title}\n` : "") + "# Written by netlist_gen/webapp. Run: python netgen.py <this file>\n";
  for (const [k, v] of Object.entries(ordered)) {
    out += emit({ [k]: v }, "");
    if (v && typeof v === "object") out += "\n";
  }
  return out;
}
function parseText(text, filename = "") {
  if (/\.json$/i.test(filename) || text.trimStart().startsWith("{")) return JSON.parse(text);
  return yaml.load(text) || {};
}
function parseScalar(s) { try { const v = yaml.load(s); return v === undefined ? s : v; } catch (e) { return s; } }
function setPath(cfg, dotted, value) {
  const keys = dotted.split(".");
  let d = cfg;
  for (const k of keys.slice(0, -1)) { if (!isObj(d[k])) d[k] = {}; d = d[k]; }
  d[keys[keys.length - 1]] = value;
}

/* ---------- jobs ---------- */
const jobs = new Map();
let wavesBytes = 0;
class Case {
  constructor(job, idx, cfg, label, overrides) {
    Object.assign(this, { job, idx, cfg, label, overrides, state: "queued", error: null, log: "", progress: 0,
      t_start: 0, t_end: 0, sigs: [], metrics: null, t: null, data: null, worker: null, dropped: false });
  }
  info(full = false) {
    const d = { idx: this.idx, label: this.label, overrides: this.overrides, state: this.state, error: this.error,
      progress: this.progress, elapsed: this.t_start ? ((this.t_end || performance.now()) - this.t_start) / 1000 : 0 };
    if (this.metrics) d.summary = this.metrics.summary;
    if (full) {
      d.log = this.log.slice(-6000);
      if (this.state === "done") { d.signals = this.sigs; d.metrics = this.metrics; }
    }
    return d;
  }
  bytes() { return this.data ? (this.t.byteLength + Object.values(this.data).reduce((a, c) => a + c.byteLength, 0)) : 0; }
}
function jobInfo(j) {
  const st = j.cases.map((c) => c.state);
  let state = "error";
  if (st.some((s) => s === "running" || s === "queued")) state = "running";
  else if (j.cancelled) state = "cancelled";
  else if (st.includes("done")) state = "done";
  return { id: j.id, state, cases: j.cases.map((c) => c.info()) };
}
function dropWaves(keep) {
  // free Float32 waveforms of other cases, oldest first, until under budget
  const all = [...jobs.values()].flatMap((j) => j.cases).filter((c) => c.data && c !== keep).sort((a, b) => a.t_end - b.t_end);
  for (const c of all) {
    if (wavesBytes <= WAVE_BUDGET) break;
    wavesBytes -= c.bytes();
    c.data = null; c.t = null; c.dropped = true;
  }
}
async function runJob(job) {
  for (const c of job.cases) {
    if (job.cancelled) { if (c.state === "queued") c.state = "cancelled"; continue; }
    c.state = "running";
    c.t_start = performance.now();
    try {
      await new Promise((resolve, reject) => {
        const w = new Worker(new URL("sim-worker.js", BASE), { type: "module" });
        c.worker = w;
        w.onmessage = (ev) => {
          const m = ev.data;
          if (m.type === "progress") { c.progress = m.value; return; }
          w.terminate();
          c.worker = null;
          c.log = m.log || "";
          if (m.type === "error") { reject(new Error(m.error)); return; }
          c.t = m.t;
          c.data = {};
          m.ids.forEach((id, k) => { c.data[id] = m.cols[k]; });
          c.sigs = c.sigs.filter((s) => s.id in c.data);
          c.metrics = m.metrics;
          resolve();
        };
        w.onerror = (e) => { w.terminate(); c.worker = null; reject(new Error("simulation worker failed: " + (e.message || "out of memory?"))); };
        c.abort = () => { w.terminate(); c.worker = null; reject(new Error("cancelled")); };
        w.postMessage({ text: c.text, sigs: c.sigs, tstop: c.tstop });
      });
      c.state = "done";
      c.progress = 1;
      c.t_end = performance.now();
      wavesBytes += c.bytes();
      dropWaves(c);
    } catch (e) {
      c.t_end = performance.now();
      c.state = job.cancelled ? "cancelled" : "error";
      c.error = String(e.message || e);
    }
  }
}
function caseData(c) {
  if (c.state !== "done") throw new Error(`case is ${c.state}`);
  if (!c.data) throw new Error("Waveforms of this case were dropped to keep browser memory under 1.2 GB; metrics are kept. Re-run the case to plot it.");
  return [c.t, c.data];
}

/* ---------- router ---------- */
async function call(path, body) {
  const u = new URL(path, "http://x");
  const p = u.pathname, q = Object.fromEntries(u.searchParams);
  if (p === "/api/info") {
    return { ngspice: "ngspice 45.2 (WebAssembly, runs in this browser)", yaml: true, static: true,
      defaults: await py("defaults"), fault_types: ["PP", "PG", "NG", "PE", "NE"],
      converter_types: ["capacitor", "bridge2l", "npc"] };
  }
  if (p === "/api/examples") return (await (await fetch(new URL("examples/index.json", SITE))).json());
  if (p.startsWith("/api/examples/")) {
    const name = decodeURIComponent(p.slice("/api/examples/".length));
    const r = await fetch(new URL(`examples/${encodeURIComponent(name)}`, SITE));
    if (!r.ok) throw new Error("no such example");
    const cfg = parseText(await r.text(), name);
    if (!cfg.name) cfg.name = name.replace(/\.[^.]+$/, "");
    return cfg;
  }
  if (p === "/api/yaml/parse") return parseText(body.text || "", body.filename || "");
  if (p === "/api/yaml/dump") return dumpYaml(body.cfg);
  if (p === "/api/netlist") return py("netlist", { cfg: body.cfg, dialect: body.dialect || "ltspice" });
  if (p === "/api/run") {
    const sweeps = [];
    for (const s of body.sweeps || []) {
      const vals = String(s.values).split(",").map((v) => v.trim()).filter(Boolean).map(parseScalar);
      if (s.path && vals.length) sweeps.push([s.path.trim(), vals]);
    }
    let combos = [[]];
    for (const [, vals] of sweeps) combos = combos.flatMap((c) => vals.map((v) => [...c, v]));
    if (combos.length > 200) throw new Error(`sweep has ${combos.length} cases; limit is 200`);
    const job = { id: Math.random().toString(16).slice(2, 12), cancelled: false, cases: [] };
    for (const [i, combo] of combos.entries()) {
      const cfg = JSON.parse(JSON.stringify(body.cfg));
      const ov = {};
      sweeps.forEach(([path], k) => { setPath(cfg, path, combo[k]); ov[path] = combo[k]; });
      const label = Object.entries(ov).map(([k, v]) => `${k.split(".").pop()}=${v}`).join(", ") || "base";
      const c = new Case(job, i, cfg, label, ov);
      const r = await py("case", { cfg });
      c.text = r.text; c.sigs = r.sigs; c.tstop = r.tstop;
      const npts = r.tstop / Math.min(r.tmax || r.tstop, r.tstep || r.tstop);
      const vals = npts * (r.sigs.length + 1);
      if (vals > MAX_VALUES) {
        throw new Error(`case '${label}': ${npts.toPrecision(3)} time points x ${r.sigs.length + 1} vectors = ${(vals / 1e6).toFixed(0)}M values; ` +
          `the in-browser simulator is limited to ${MAX_VALUES / 1e6}M (browser memory). Shorten tstop, raise tmax, or use the local server version.`);
      }
      job.cases.push(c);
    }
    jobs.set(job.id, job);
    runJob(job);
    return jobInfo(job);
  }
  const m = p.match(/^\/api\/jobs\/([^/]+)(?:\/([a-z]+)(?:\/(\d+))?)?$/);
  if (m) {
    const job = jobs.get(m[1]);
    if (!job) throw new Error("unknown job");
    const what = m[2];
    if (what === "cancel") {
      job.cancelled = true;
      for (const c of job.cases) { if (c.state === "queued") c.state = "cancelled"; if (c.worker && c.abort) c.abort(); }
      return { ok: true };
    }
    if (!what) return jobInfo(job);
    const c = job.cases[+(m[3] || 0)];
    if (!c) throw new Error("no such case");
    if (what === "case") return c.info(true);
    if (what === "netlist") return c.text;
    const [t, data] = caseData(c);
    const t0 = q.t0 !== undefined ? +q.t0 : t[0], t1 = q.t1 !== undefined ? +q.t1 : t[t.length - 1];
    if (what === "metrics") return computeMetrics(t, data, c.sigs, t0, t1);
    const ids = (q.ids || "").split(",").filter((s) => s in data);
    if (what === "data") {
      const d = decimate(t, ids.map((i) => data[i]), t0, t1, Math.min(+(q.n || 2000), 20000));
      return { t: d.t, ids, y: d.y };
    }
    if (what === "csv") {
      const labels = Object.fromEntries(c.sigs.map((s) => [s.id, s.label]));
      let lo = 0; while (lo < t.length && t[lo] < t0) lo++;
      let hi = lo; while (hi < t.length && t[hi] <= t1) hi++;
      const lines = [["time_s", ...ids.map((i) => `"${labels[i]}"`)].join(",")];
      for (let r = lo; r < hi; r++) lines.push([t[r].toPrecision(9), ...ids.map((i) => data[i][r].toPrecision(6))].join(","));
      return lines.join("\n") + "\n";
    }
  }
  throw new Error("not found: " + p);
}

export default { call };
