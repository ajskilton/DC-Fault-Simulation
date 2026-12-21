/* netgen web front end. Plain JS, no build step. The config object `S.cfg`
 * is the sparse user config (what is written to YAML); defaults come from
 * netgen.DEFAULTS via /api/info. Layout positions live in cfg.layout. */
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
const el = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null && v !== false) e.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids.flat()) if (k !== null && k !== undefined) e.append(k.nodeType ? k : String(k));
  return e;
};
const SVGNS = "http://www.w3.org/2000/svg";
const sv = (tag, attrs = {}) => {
  const e = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  return e;
};
const clone = (x) => (x === undefined ? undefined : JSON.parse(JSON.stringify(x)));
const isObj = (x) => x && typeof x === "object" && !Array.isArray(x);
function deepMerge(a, b) {
  const out = clone(a) || {};
  for (const [k, v] of Object.entries(b || {})) {
    out[k] = isObj(v) && isObj(out[k]) ? deepMerge(out[k], v) : clone(v);
  }
  return out;
}

/* ---------- numbers (port of netgen.num) ---------- */
const SUFFIX = { t: 1e12, g: 1e9, meg: 1e6, k: 1e3, m: 1e-3, u: 1e-6, "µ": 1e-6, n: 1e-9, p: 1e-12, f: 1e-15 };
function num(x) {
  if (x === null || x === undefined || typeof x === "boolean") return x;
  if (typeof x === "number") return x;
  const m = String(x).trim().toLowerCase().match(/^([-+]?[0-9]*\.?[0-9]+(?:e[-+]?[0-9]+)?)(meg|[tgkmuµnpf])?[a-z]*$/);
  if (!m) return NaN;
  return parseFloat(m[1]) * (m[2] ? SUFFIX[m[2]] : 1);
}
function eng(x, digits = 4) {
  if (x === null || x === undefined) return "";
  if (typeof x !== "number") return String(x);
  if (x === 0) return "0";
  const a = Math.abs(x);
  const tbl = [[1e9, "G"], [1e6, "meg"], [1e3, "k"], [1, ""], [1e-3, "m"], [1e-6, "u"], [1e-9, "n"], [1e-12, "p"]];
  for (const [f, s] of tbl) {
    if (a >= f * 0.9999999) return +(x / f).toPrecision(digits) + s;
  }
  return x.toExponential(3);
}
function fnum(x, d = 4) {
  if (x === null || x === undefined || Number.isNaN(x)) return "";
  const a = Math.abs(x);
  if (a !== 0 && (a >= 1e6 || a < 1e-3)) return x.toExponential(3);
  return (+x.toPrecision(d)).toString();
}

const fms = (t) => (Math.abs(t) < 1e-9 ? "0" : +(t * 1e3).toPrecision(5)).toString();

/* ---------- state ---------- */
const S = {
  info: null, cfg: null, sel: null, mode: "select", pending: null,
  view: { x: 0, y: 0, k: 1 }, undo: [], redo: [],
  job: null, caseIdx: 0, caseInfo: null, panels: [], active: 0, win: null, metrics: null,
  sort: { key: "i2t", dir: -1 },
};
const KIND = { converter: "converters", bus: "buses", line: "lines", fault: "faults" };
const COLORS = ["#2357b5", "#d1495b", "#00a07a", "#e09f3e", "#6b4fbb", "#1b998b", "#c03fb0", "#5c6b73", "#8f2d56", "#3d9be9", "#7a9e3b", "#b35c1e"];

async function api(path, body, raw = false) {
  if (window.NETGEN_STATIC) {
    // static (GitHub Pages) build: same API, implemented in the browser (localapi.js)
    const L = await (window.netgenLocal = window.netgenLocal || import("./localapi.js").then((m) => m.default));
    return L.call(path, body);
  }
  const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const r = await fetch(path, opt);
  const txt = await r.text();
  if (!r.ok) {
    let msg = txt;
    try { msg = JSON.parse(txt).error; } catch (e) { /* plain */ }
    throw new Error(msg);
  }
  return raw ? txt : JSON.parse(txt);
}
function status(html, cls = "") {
  $("#status").innerHTML = "";
  $("#status").append(el("span", { class: cls }, html));
}

/* ---------- config helpers ---------- */
function emptyCfg() {
  return {
    title: "New network", name: "network", sim: { tstop: 10e-3 },
    converters: {}, buses: {}, lines: {}, faults: {}, layout: {},
  };
}
function ensure(cfg) {
  for (const k of ["converters", "buses", "lines", "faults", "layout"]) if (!isObj(cfg[k])) cfg[k] = {};
  for (const [k, v] of Object.entries(cfg.converters)) if (!isObj(v)) cfg.converters[k] = {};
  for (const [k, v] of Object.entries(cfg.buses)) if (!isObj(v)) cfg.buses[k] = {};
  for (const ln of Object.values(cfg.lines)) {
    for (const end of ["from", "to"]) {
      const n = ln[end];
      if (n && !(n in cfg.converters) && !(n in cfg.buses)) cfg.buses[n] = {};
    }
  }
  const nodes = nodeNames(cfg);
  const missing = nodes.filter((n) => !Array.isArray(cfg.layout[n]));
  if (missing.length) autoLayout(cfg, missing.length === nodes.length ? null : missing);
  for (const k of Object.keys(cfg.layout)) if (!nodes.includes(k)) delete cfg.layout[k];
  return cfg;
}
const nodeNames = (cfg = S.cfg) => [...Object.keys(cfg.converters), ...Object.keys(cfg.buses)];
const allNames = (cfg = S.cfg) => [...nodeNames(cfg), ...Object.keys(cfg.lines), ...Object.keys(cfg.faults)];
function kindOf(name) {
  for (const [k, b] of Object.entries(KIND)) if (S.cfg[b] && name in S.cfg[b]) return k;
  return null;
}
function uniqueName(prefix, start = 1) {
  const used = new Set(allNames());
  for (let i = start; ; i++) if (!used.has(prefix + i)) return prefix + i;
}
function effDefaults(kind) {
  const D = S.info.defaults;
  const key = { converter: "converter_defaults", bus: "bus_defaults", line: "line_defaults", fault: "fault_defaults" }[kind];
  return deepMerge(D[key], S.cfg[key]);
}
function cables() {
  return deepMerge(S.info.defaults.cables, S.cfg.cables);
}
function faultPos(f) {
  const ln = S.cfg.lines[f.line];
  if (!ln) return 0.5;
  const fd = effDefaults("fault");
  const L = num(ln.length_km ?? effDefaults("line").length_km) || 1;
  if (f.km !== undefined && f.km !== null && f.km !== "") return Math.min(1, Math.max(0, num(f.km) / L));
  const p = f.position ?? fd.position ?? 0.5;
  return Math.min(1, Math.max(0, num(p)));
}

/* ---------- history ---------- */
function snapshot() {
  S.undo.push(JSON.stringify(S.cfg));
  if (S.undo.length > 100) S.undo.shift();
  S.redo = [];
}
function mutate(fn, redrawProps = true) {
  snapshot();
  fn();
  changed(redrawProps);
}
function changed(redrawProps = true) {
  render();
  if (redrawProps) renderProps();
  $("#title").value = S.cfg.title || "";
  try { localStorage.setItem("netgen_web_cfg", JSON.stringify(S.cfg)); } catch (e) { /* quota */ }
}
function undo() {
  if (!S.undo.length) return;
  S.redo.push(JSON.stringify(S.cfg));
  S.cfg = JSON.parse(S.undo.pop());
  if (S.sel && !kindOf(S.sel)) S.sel = null;
  changed();
}
function redo() {
  if (!S.redo.length) return;
  S.undo.push(JSON.stringify(S.cfg));
  S.cfg = JSON.parse(S.redo.pop());
  if (S.sel && !kindOf(S.sel)) S.sel = null;
  changed();
}
function setCfg(cfg, fit = true) {
  if (S.cfg) snapshot();
  S.cfg = ensure(clone(cfg) || emptyCfg());
  S.sel = null;
  S.pending = null;
  changed();
  if (fit) fitView();
}

/* ---------- layout ---------- */
function autoLayout(cfg = S.cfg, only = null) {
  const nodes = nodeNames(cfg);
  if (!nodes.length) return;
  const pos = {};
  const R = 60 + 45 * nodes.length;
  const conv = Object.keys(cfg.converters);
  nodes.forEach((n, i) => {
    if (only && Array.isArray(cfg.layout[n])) { pos[n] = cfg.layout[n].slice(); return; }
    const isConv = conv.includes(n);
    const list = isConv ? conv : nodes.filter((m) => !conv.includes(m));
    const j = list.indexOf(n);
    const r = isConv ? R : R * 0.35;
    const a = -Math.PI / 2 + (2 * Math.PI * j) / Math.max(1, list.length) + (isConv ? 0 : 0.4);
    pos[n] = [r * Math.cos(a), r * Math.sin(a)];
  });
  // spring relaxation (fixed nodes stay where they are when `only` is given)
  const edges = Object.values(cfg.lines).filter((l) => pos[l.from] && pos[l.to]).map((l) => [l.from, l.to]);
  const free = only ? new Set(only) : new Set(nodes);
  const L0 = 170;
  for (let it = 0; it < 400; it++) {
    const F = Object.fromEntries(nodes.map((n) => [n, [0, 0]]));
    for (let i = 0; i < nodes.length; i++) for (let j = i + 1; j < nodes.length; j++) {
      const a = nodes[i], b = nodes[j];
      let dx = pos[a][0] - pos[b][0], dy = pos[a][1] - pos[b][1];
      const d2 = Math.max(dx * dx + dy * dy, 100), f = (L0 * L0) / d2;
      const d = Math.sqrt(d2);
      F[a][0] += (f * dx) / d; F[a][1] += (f * dy) / d;
      F[b][0] -= (f * dx) / d; F[b][1] -= (f * dy) / d;
    }
    for (const [a, b] of edges) {
      const dx = pos[a][0] - pos[b][0], dy = pos[a][1] - pos[b][1];
      const d = Math.max(Math.hypot(dx, dy), 1), f = (d - L0) / L0;
      F[a][0] -= f * dx * 0.5; F[a][1] -= f * dy * 0.5;
      F[b][0] += f * dx * 0.5; F[b][1] += f * dy * 0.5;
    }
    const step = 0.08 * (1 - it / 400);
    for (const n of nodes) if (free.has(n)) {
      pos[n][0] += Math.max(-30, Math.min(30, F[n][0] * step * 10));
      pos[n][1] += Math.max(-30, Math.min(30, F[n][1] * step * 10));
    }
  }
  for (const n of nodes) if (!only || free.has(n)) cfg.layout[n] = [Math.round(pos[n][0] / 10) * 10, Math.round(pos[n][1] / 10) * 10];
}

/* ---------- drawing ---------- */
const world = () => $("#world");
function applyView() {
  const v = S.view;
  world().setAttribute("transform", `translate(${v.x},${v.y}) scale(${v.k})`);
}
function fitView() {
  const nodes = nodeNames();
  const r = $("#canvas").getBoundingClientRect();
  if (!nodes.length || !r.width) { S.view = { x: r.width / 2, y: r.height / 2, k: 1 }; applyView(); return; }
  const xs = nodes.map((n) => S.cfg.layout[n][0]), ys = nodes.map((n) => S.cfg.layout[n][1]);
  const x0 = Math.min(...xs) - 80, x1 = Math.max(...xs) + 80, y0 = Math.min(...ys) - 70, y1 = Math.max(...ys) + 70;
  const k = Math.min(1.3, r.width / (x1 - x0), r.height / (y1 - y0));
  S.view = { k, x: r.width / 2 - k * (x0 + x1) / 2, y: r.height / 2 - k * (y0 + y1) / 2 };
  applyView();
}
function toWorld(ev) {
  const r = $("#canvas").getBoundingClientRect();
  return [(ev.clientX - r.left - S.view.x) / S.view.k, (ev.clientY - r.top - S.view.y) / S.view.k];
}
function lineGeom(name) {
  const ln = S.cfg.lines[name];
  const A = S.cfg.layout[ln.from], B = S.cfg.layout[ln.to];
  if (!A || !B) return null;
  // parallel lines between the same pair are bowed apart
  const key = [ln.from, ln.to].sort().join("|");
  const sibs = Object.entries(S.cfg.lines).filter(([, l]) => [l.from, l.to].sort().join("|") === key).map(([n]) => n);
  const idx = sibs.indexOf(name), n = sibs.length;
  let off = (idx - (n - 1) / 2) * 46;
  if (ln.from > ln.to) off = -off;
  const mx = (A[0] + B[0]) / 2, my = (A[1] + B[1]) / 2;
  const dx = B[0] - A[0], dy = B[1] - A[1], d = Math.hypot(dx, dy) || 1;
  const C = [mx - (dy / d) * off * 2, my + (dx / d) * off * 2];
  const at = (s) => [(1 - s) ** 2 * A[0] + 2 * (1 - s) * s * C[0] + s * s * B[0],
                     (1 - s) ** 2 * A[1] + 2 * (1 - s) * s * C[1] + s * s * B[1]];
  return { A, B, C, at, d: `M${A[0]},${A[1]} Q${C[0]},${C[1]} ${B[0]},${B[1]}` };
}
function nearestS(g, p) {
  let best = 0.5, bd = Infinity;
  for (let i = 0; i <= 200; i++) {
    const s = i / 200, q = g.at(s), d = (q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2;
    if (d < bd) { bd = d; best = s; }
  }
  return best;
}
const TYPE_LABEL = { capacitor: "DC link", bridge2l: "2-level", npc: "NPC" };

function render() {
  const W = world();
  W.innerHTML = "";
  const gl = sv("g"), gn = sv("g"), gf = sv("g");
  W.append(gl, gn, gf);
  const ld = effDefaults("line");
  for (const name of Object.keys(S.cfg.lines)) {
    const g = lineGeom(name);
    if (!g) continue;
    const ln = S.cfg.lines[name];
    const grp = sv("g", { class: "line" + (S.sel === name ? " sel" : ""), "data-name": name, "data-kind": "line" });
    grp.append(sv("path", { class: "wire", d: g.d }), sv("path", { class: "hit", d: g.d }));
    const m = g.at(0.5), m2 = g.at(0.52);
    let nx = -(m2[1] - m[1]), ny = m2[0] - m[0];
    const nl = Math.hypot(nx, ny) || 1;
    nx /= nl; ny /= nl;
    if (ny > 0 || (ny === 0 && nx < 0)) { nx = -nx; ny = -ny; }
    const t = sv("text", { x: m[0] + nx * 12 + (Math.abs(nx) > 0.5 ? nx * 30 : 0), y: m[1] + ny * 12 + 4 });
    const cab = ln.cable && ln.cable !== ld.cable ? ` · ${ln.cable}` : "";
    t.textContent = `${name} · ${fnum(num(ln.length_km ?? ld.length_km))} km${cab}`;
    grp.append(t);
    gl.append(grp);
  }
  const cd = effDefaults("converter"), bd = effDefaults("bus");
  for (const name of nodeNames()) {
    const [x, y] = S.cfg.layout[name];
    const isConv = name in S.cfg.converters;
    const p = isConv ? deepMerge(cd, S.cfg.converters[name]) : deepMerge(bd, S.cfg.buses[name]);
    const cls = ["node", isConv ? p.type : "bus", S.sel === name ? "sel" : "", S.pending === name ? "pending" : ""].join(" ");
    const g = sv("g", { class: cls, transform: `translate(${x},${y})`, "data-name": name, "data-kind": isConv ? "converter" : "bus" });
    if (isConv) {
      g.append(sv("rect", { x: -50, y: -20, width: 100, height: 40, rx: 4 }));
      const a = sv("text", { class: "lbl", x: 0, y: -6 }); a.textContent = name;
      const b = sv("text", { class: "sub", x: 0, y: 9 }); b.textContent = `${TYPE_LABEL[p.type] || p.type} · NER ${eng(num(p.ner_ohm))}Ω`;
      g.append(a, b);
    } else {
      g.append(sv("circle", { class: "ring", r: 13 }), sv("circle", { class: "bus", r: 8 }));
      const a = sv("text", { class: "lbl", x: 0, y: -21 }); a.textContent = name;
      g.append(a);
    }
    const se = p.sheath_earth_ohm;
    if (se !== null && se !== undefined && se !== "") {
      const yy = isConv ? 20 : 8;
      g.append(sv("path", { class: "earth", d: `M0,${yy} v10 M-8,${yy + 10} h16 M-5,${yy + 13} h10 M-2,${yy + 16} h4` }));
    }
    gn.append(g);
  }
  const fd = effDefaults("fault");
  for (const [name, f0] of Object.entries(S.cfg.faults)) {
    const f = deepMerge(fd, f0);
    let pt;
    if (f.line && S.cfg.lines[f.line]) {
      const g = lineGeom(f.line);
      if (!g) continue;
      pt = g.at(faultPos(f0));
    } else if (f.bus && S.cfg.layout[f.bus]) {
      const [x, y] = S.cfg.layout[f.bus];
      pt = [x + 46, y + 26];
    } else continue;
    const g = sv("g", { class: "fault" + (S.sel === name ? " sel" : ""), transform: `translate(${pt[0]},${pt[1]})`, "data-name": name, "data-kind": "fault" });
    g.append(sv("circle", { r: 13, fill: "transparent" }), sv("path", { d: "M-3,-12 L5,-2 L0,-1 L4,11 L-5,0 L0,-1 Z" }));
    const t = sv("text", { x: 8, y: 14 });
    t.textContent = `${name} ${String(f.type).toUpperCase()} ${eng(num(f.r_ohm))}Ω`;
    g.append(t);
    gf.append(g);
  }
  applyView();
  const hints = {
    select: "Drag nodes; drag background to pan; wheel to zoom.",
    converter: "Click the canvas to place a converter.",
    bus: "Click the canvas to place a passive bus.",
    line: S.pending ? `From ${S.pending}: click the second node.` : "Click the first node of the line.",
    fault: "Click a line at the fault position, or click a node for a bus fault.",
  };
  $("#hint").textContent = hints[S.mode];
  $("#canvas").setAttribute("class", "mode-" + S.mode);
}

/* ---------- canvas interaction ---------- */
function setMode(m) {
  S.mode = m;
  S.pending = null;
  $$("#toolbar [data-mode]").forEach((b) => b.classList.toggle("active", b.dataset.mode === m));
  render();
}
function select(name) {
  S.sel = name;
  render();
  renderProps();
}
function addNode(kind, p) {
  const name = uniqueName(kind === "converter" ? "T" : "B");
  mutate(() => {
    S.cfg[KIND[kind]][name] = {};
    S.cfg.layout[name] = [Math.round(p[0] / 10) * 10, Math.round(p[1] / 10) * 10];
    S.sel = name;
  });
}
function lineName(a, b) {
  const da = a.match(/^[A-Za-z]+(\d+)$/), db = b.match(/^[A-Za-z]+(\d+)$/);
  let base = da && db ? `L${da[1]}${db[1]}` : `L_${a}_${b}`;
  if (!allNames().includes(base)) return base;
  for (let i = 2; ; i++) if (!allNames().includes(`${base}_${i}`)) return `${base}_${i}`;
}
function addLine(a, b) {
  if (a === b) return;
  const name = lineName(a, b);
  mutate(() => {
    S.cfg.lines[name] = { from: a, to: b, length_km: num(effDefaults("line").length_km) || 10 };
    S.sel = name;
  });
}
function addFault(spec) {
  const name = uniqueName("F");
  mutate(() => { S.cfg.faults[name] = spec; S.sel = name; });
}
function deleteSel() {
  const n = S.sel;
  if (!n) return;
  const k = kindOf(n);
  mutate(() => {
    if (k === "converter" || k === "bus") {
      for (const [ln, l] of Object.entries(S.cfg.lines)) if (l.from === n || l.to === n) deleteLine(ln);
      for (const [fn, f] of Object.entries(S.cfg.faults)) if (f.bus === n) delete S.cfg.faults[fn];
      delete S.cfg[KIND[k]][n];
      delete S.cfg.layout[n];
    } else if (k === "line") deleteLine(n);
    else if (k === "fault") delete S.cfg.faults[n];
    S.sel = null;
  });
}
function deleteLine(ln) {
  delete S.cfg.lines[ln];
  for (const [fn, f] of Object.entries(S.cfg.faults)) if (f.line === ln) delete S.cfg.faults[fn];
}
function rename(oldName, newName) {
  newName = newName.trim();
  if (newName === oldName) return true;
  if (!/^[A-Za-z][A-Za-z0-9_]*$/.test(newName)) { alert("Names: letters, digits and _, starting with a letter."); return false; }
  if (allNames().includes(newName)) { alert(`${newName} already exists.`); return false; }
  const k = kindOf(oldName);
  mutate(() => {
    const b = S.cfg[KIND[k]];
    const rebuilt = {};
    for (const [key, v] of Object.entries(b)) rebuilt[key === oldName ? newName : key] = v;
    S.cfg[KIND[k]] = rebuilt;
    if (k === "converter" || k === "bus") {
      S.cfg.layout[newName] = S.cfg.layout[oldName];
      delete S.cfg.layout[oldName];
      for (const l of Object.values(S.cfg.lines)) { if (l.from === oldName) l.from = newName; if (l.to === oldName) l.to = newName; }
      for (const f of Object.values(S.cfg.faults)) if (f.bus === oldName) f.bus = newName;
    }
    if (k === "line") for (const f of Object.values(S.cfg.faults)) if (f.line === oldName) f.line = newName;
    S.sel = newName;
  });
  return true;
}

function initCanvas() {
  const svg = $("#canvas");
  let drag = null;
  svg.addEventListener("mousedown", (ev) => {
    if (ev.button !== 0) return;
    svg.focus();
    const tgt = ev.target.closest("[data-name]");
    const p = toWorld(ev);
    const name = tgt?.dataset.name, kind = tgt?.dataset.kind;
    if (S.mode === "converter" || S.mode === "bus") {
      if (!tgt) { addNode(S.mode, p); if (!ev.shiftKey) setMode("select"); }
      return;
    }
    if (S.mode === "line") {
      if (kind === "converter" || kind === "bus") {
        if (!S.pending) { S.pending = name; render(); }
        else { const a = S.pending; S.pending = null; addLine(a, name); if (!ev.shiftKey) setMode("select"); }
      }
      return;
    }
    if (S.mode === "fault") {
      if (kind === "line") {
        const g = lineGeom(name);
        addFault({ line: name, position: Math.round(nearestS(g, p) * 100) / 100, type: "PP", r_ohm: 1 });
      } else if (kind === "converter" || kind === "bus") {
        addFault({ bus: name, type: "PP", r_ohm: 1 });
      } else return;
      if (!ev.shiftKey) setMode("select");
      return;
    }
    // select mode
    if (tgt) {
      if (S.sel !== name) select(name);
      if (kind === "converter" || kind === "bus") {
        drag = { type: "node", name, start: p, orig: S.cfg.layout[name].slice(), moved: false };
      } else if (kind === "fault" && S.cfg.faults[name].line) {
        drag = { type: "fault", name, moved: false };
      }
    } else {
      if (S.sel) select(null);
      drag = { type: "pan", sx: ev.clientX, sy: ev.clientY, vx: S.view.x, vy: S.view.y };
    }
  });
  window.addEventListener("mousemove", (ev) => {
    if (!drag) return;
    if (drag.type === "pan") {
      S.view.x = drag.vx + ev.clientX - drag.sx;
      S.view.y = drag.vy + ev.clientY - drag.sy;
      applyView();
      return;
    }
    const p = toWorld(ev);
    if (!drag.moved) { snapshot(); drag.moved = true; }
    if (drag.type === "node") {
      const snap = ev.altKey ? 1 : 10;
      S.cfg.layout[drag.name] = [Math.round((drag.orig[0] + p[0] - drag.start[0]) / snap) * snap,
                                 Math.round((drag.orig[1] + p[1] - drag.start[1]) / snap) * snap];
      render();
    } else if (drag.type === "fault") {
      const f = S.cfg.faults[drag.name];
      const s = Math.round(nearestS(lineGeom(f.line), p) * 100) / 100;
      if (f.km !== undefined) delete f.km;
      f.position = s;
      render();
    }
  });
  window.addEventListener("mouseup", () => {
    if (drag && drag.moved) changed(drag.type === "fault");
    drag = null;
  });
  svg.addEventListener("wheel", (ev) => {
    ev.preventDefault();
    const r = svg.getBoundingClientRect();
    const mx = ev.clientX - r.left, my = ev.clientY - r.top;
    const f = Math.exp(-ev.deltaY * 0.0015);
    const k = Math.min(5, Math.max(0.15, S.view.k * f));
    S.view.x = mx - ((mx - S.view.x) * k) / S.view.k;
    S.view.y = my - ((my - S.view.y) * k) / S.view.k;
    S.view.k = k;
    applyView();
  }, { passive: false });
  window.addEventListener("keydown", (ev) => {
    const inField = ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName);
    if ((ev.ctrlKey || ev.metaKey) && ev.key === "Enter") { ev.preventDefault(); runDialog(); return; }
    if (inField || $("#dlg").open) return;
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "z") { ev.preventDefault(); ev.shiftKey ? redo() : undo(); return; }
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "y") { ev.preventDefault(); redo(); return; }
    if (!$("#topo").classList.contains("active")) return;
    const k = ev.key.toLowerCase();
    if (ev.key === "Delete" || ev.key === "Backspace") { ev.preventDefault(); deleteSel(); }
    else if (ev.key === "Escape" || k === "v") setMode("select");
    else if (k === "c") setMode("converter");
    else if (k === "b") setMode("bus");
    else if (k === "l") setMode("line");
    else if (k === "f") setMode("fault");
  });
}

/* ---------- property forms ---------- */
const F_CONV = [
  { key: "type", label: "Type", type: "select", options: ["capacitor", "bridge2l", "npc"], help: "capacitor = DC link + freewheel diodes; bridge2l / npc = diode network + AC grid" },
  { key: "v_pole", label: "V pole", unit: "V", type: "num", nullable: true, nullText: "system" },
  { key: "c_pole", label: "C pole", unit: "F", type: "num" },
  { key: "ner_ohm", label: "NER", unit: "Ω", type: "num" },
  { key: "midpoint_earth_ohm", label: "Midpoint–earth R", unit: "Ω", type: "num", help: "0 = midpoint is the earth node" },
  { key: "sheath_earth_ohm", label: "Sheath–earth R", unit: "Ω", type: "num", nullable: true, nullText: "none" },
  { key: "freewheel_diodes", label: "Freewheel diodes", type: "bool", show: (p) => p.type === "capacitor" },
  { key: "v_phase_pk", label: "AC phase peak", unit: "V", type: "num", show: (p) => p.type !== "capacitor" },
  { key: "l_choke", label: "Choke L", unit: "H", type: "num", show: (p) => p.type !== "capacitor" },
  { key: "r_source", label: "Source R", unit: "Ω", type: "num", show: (p) => p.type !== "capacitor" },
  { key: "f", label: "Frequency", unit: "Hz", type: "num", show: (p) => p.type !== "capacitor" },
  { key: "alpha_deg", label: "Phase a angle", unit: "°", type: "num", show: (p) => p.type !== "capacitor" },
  { key: "star_earthed", label: "Star earthed", type: "bool", show: (p) => p.type !== "capacitor" },
];
const F_BUS = [{ key: "sheath_earth_ohm", label: "Sheath–earth R", unit: "Ω", type: "num", nullable: true, nullText: "floating" }];
const F_LINE = [
  { key: "from", label: "From", type: "node" },
  { key: "to", label: "To", type: "node" },
  { key: "length_km", label: "Length", unit: "km", type: "num" },
  { key: "cable", label: "Cable", type: "cable" },
  { key: "pi_per_km", label: "π sections per km", type: "num" },
  { key: "ammeter", label: "Ammeter", type: "select", options: ["resistor", "vsource"] },
  { key: "ammeter_r", label: "Ammeter R", unit: "Ω", type: "num", show: (p) => p.ammeter !== "vsource" },
];
const F_FAULT = [
  { key: "type", label: "Type", type: "select", options: ["PP", "PG", "NG", "PE", "NE"], help: "PP P–N · PG P–sheath · NG N–sheath · PE P–earth · NE N–earth" },
  { key: "r_ohm", label: "Fault R", unit: "Ω", type: "num" },
  { key: "t_on", label: "t on", unit: "s", type: "num", help: "0 = present from t = 0" },
  { key: "t_off", label: "t off", unit: "s", type: "num", nullable: true, nullText: "never" },
];
const F_FAULT_LOC = [
  { key: "position", label: "Position (0–1)", type: "num", help: "from the line's 'from' end; ignored if km is set" },
  { key: "km", label: "Distance", unit: "km", type: "num", nullable: true, nullText: "use position" },
];
const F_SIM = [
  { key: "tstop", label: "Stop time", unit: "s", type: "num" },
  { key: "tstep", label: "Print step", unit: "s", type: "num" },
  { key: "tmax", label: "Max step", unit: "s", type: "num", help: "ngspice: 0.1 µs avoids diode peak overshoot" },
  { key: "uic", label: "Use ICs (uic)", type: "bool" },
];
const F_MODELS = [
  { key: "diode", label: ".model DFW", type: "str" },
  { key: "diode_r_off", label: "R across diodes", unit: "Ω", type: "num", nullable: true, nullText: "omit" },
  { key: "switch", label: ".model SWF", type: "str" },
];
const F_CABLE = [
  { key: "L_per_km", label: "L per km", unit: "H", type: "num" },
  { key: "R_per_km", label: "R per km", unit: "Ω", type: "num" },
  { key: "C_end_per_km", label: "C each end per km", unit: "F", type: "num" },
  { key: "R_sheath_per_km", label: "Sheath R per km", unit: "Ω", type: "num" },
  { key: "L_sheath_per_km", label: "Sheath L per km", unit: "H", type: "num" },
];

function showDefault(v, f) {
  if (v === null || v === undefined) return f.nullText ? `(${f.nullText})` : "";
  if (typeof v === "boolean") return v ? "true" : "false";
  const n = num(v);
  return Number.isNaN(n) ? String(v) : eng(n) + (f.unit && !["°"].includes(f.unit) ? "" : "");
}

/** One input row. obj = sparse object being edited (may be created on write via getObj),
 *  dflt = effective default value. */
function field(f, getObj, dflt, onDone) {
  const obj = getObj(false) || {};
  const has = Object.prototype.hasOwnProperty.call(obj, f.key) && obj[f.key] !== undefined;
  const cur = has ? obj[f.key] : undefined;
  const lbl = el("label", { title: f.help || "" }, f.label, f.unit ? el("small", {}, ` [${f.unit}]`) : null);
  let inp;
  const write = (v, remove) => {
    mutate(() => {
      const o = getObj(true);
      if (remove) delete o[f.key]; else o[f.key] = v;
    }, false);
    onDone && onDone();
  };
  if (f.type === "select" || f.type === "bool" || f.type === "node" || f.type === "cable") {
    let opts = f.options;
    if (f.type === "bool") opts = [true, false];
    if (f.type === "node") opts = nodeNames();
    if (f.type === "cable") opts = Object.keys(cables());
    inp = el("select", { class: has ? "set" : "" });
    if (f.type !== "node") inp.append(el("option", { value: "__default" }, `default (${showDefault(dflt, f)})`));
    for (const o of opts) inp.append(el("option", { value: String(o) }, String(o)));
    inp.value = has ? String(cur) : (f.type === "node" ? "" : "__default");
    inp.addEventListener("change", () => {
      const v = inp.value;
      if (v === "__default") write(null, true);
      else write(f.type === "bool" ? v === "true" : v, false);
    });
  } else {
    const ph = showDefault(dflt, f);
    inp = el("input", { value: has ? (cur === null ? "" : String(cur)) : "", placeholder: ph, class: has ? "set" : "", spellcheck: "false" });
    if (has && cur === null) inp.placeholder = `(${f.nullText || "null"}) explicitly`;
    inp.title = f.help || (f.type === "num" ? "Number; SPICE suffixes allowed (439.3u, 2m, 1meg). Empty = default." : "");
    inp.addEventListener("change", () => {
      const s = inp.value.trim();
      if (s === "") { write(null, true); return; }
      if (f.type === "num") {
        if (f.nullable && ["none", "null", "~"].includes(s.toLowerCase())) { write(null, false); return; }
        const n = num(s);
        if (Number.isNaN(n)) { inp.classList.add("bad"); return; }
        write(/^[-+]?[0-9]*\.?[0-9]+(e[-+]?[0-9]+)?$/i.test(s) ? parseFloat(s) : s, false);
      } else write(s, false);
    });
  }
  return el("div", { class: "frow" }, lbl, inp);
}

function section(title, fields, getObj, dflts, opts = {}) {
  const box = el("div");
  if (title) box.append(el("h4", {}, title));
  const eff = deepMerge(dflts, getObj(false) || {});
  for (const f of fields) {
    if (f.show && !f.show(eff)) continue;
    box.append(field(f, getObj, dflts[f.key], opts.onDone || (() => renderProps())));
  }
  return box;
}
const objGetter = (path) => (create) => {
  let o = S.cfg;
  for (const k of path) {
    if (!isObj(o[k])) { if (!create) return null; o[k] = {}; }
    o = o[k];
  }
  return o;
};

function renderProps() {
  const P = $("#props");
  P.innerHTML = "";
  const n = S.sel;
  const k = n ? kindOf(n) : null;
  if (!k) return renderGlobal(P);
  const nameInp = el("input", { value: n, spellcheck: "false" });
  nameInp.addEventListener("change", () => { if (!rename(n, nameInp.value)) nameInp.value = n; });
  P.append(el("h3", {}, { converter: "Converter", bus: "Bus", line: "Line", fault: "Fault" }[k]),
    el("div", { class: "frow" }, el("label", {}, "Name"), nameInp));
  const getObj = objGetter([KIND[k], n]);
  if (k === "converter") {
    P.append(spicePreview(n));
    P.append(section("Parameters", F_CONV, getObj, withSystem(effDefaults("converter"))));
    P.append(el("div", { class: "small" }, "Blank fields inherit the converter defaults (global settings). Blue fields are set on this item."));
  } else if (k === "bus") {
    P.append(section("Parameters", F_BUS, getObj, effDefaults("bus")));
    const conv = el("button", { onclick: () => mutate(() => { S.cfg.converters[n] = {}; delete S.cfg.buses[n]; }) }, "Convert to converter");
    P.append(el("div", { class: "rowbtns" }, conv));
  } else if (k === "line") {
    P.append(section("Parameters", F_LINE, getObj, effDefaults("line")));
    const ln = deepMerge(effDefaults("line"), S.cfg.lines[n]);
    const cab = cables()[ln.cable];
    if (cab) {
      const L = num(ln.length_km), ns = Math.max(1, Math.round(L * num(ln.pi_per_km)));
      P.append(el("div", { class: "small" },
        `${ns} π section(s) of ${fnum(L / ns)} km. Total: L ${eng(num(cab.L_per_km) * L)}H, R ${eng(num(cab.R_per_km) * L)}Ω, C ${eng(num(cab.C_end_per_km) * L * 2)}F per pole–sheath.`));
    }
    const rev = el("button", { onclick: () => mutate(() => { const l = S.cfg.lines[n]; [l.from, l.to] = [l.to, l.from]; }) }, "Reverse direction");
    P.append(el("div", { class: "rowbtns" }, rev));
  } else if (k === "fault") {
    const f = S.cfg.faults[n];
    const locSel = el("select");
    locSel.append(el("option", { value: "line" }, "On a line"), el("option", { value: "bus" }, "At a node"));
    locSel.value = f.bus ? "bus" : "line";
    locSel.addEventListener("change", () => mutate(() => {
      if (locSel.value === "bus") { delete f.line; delete f.position; delete f.km; f.bus = nodeNames()[0]; }
      else { delete f.bus; f.line = Object.keys(S.cfg.lines)[0]; f.position = 0.5; }
    }));
    P.append(el("h4", {}, "Location"), el("div", { class: "frow" }, el("label", {}, "Location"), locSel));
    if (f.bus) {
      P.append(field({ key: "bus", label: "Node", type: "node" }, getObj, undefined, () => renderProps()));
    } else {
      const lineSel = el("select");
      for (const l of Object.keys(S.cfg.lines)) lineSel.append(el("option", { value: l }, l));
      lineSel.value = f.line;
      lineSel.addEventListener("change", () => mutate(() => { f.line = lineSel.value; }));
      P.append(el("div", { class: "frow" }, el("label", {}, "Line"), lineSel));
      P.append(section(null, F_FAULT_LOC, getObj, deepMerge({ position: 0.5, km: null }, effDefaults("fault"))));
      const ln = S.cfg.lines[f.line];
      if (ln) {
        const L = num(ln.length_km ?? effDefaults("line").length_km);
        P.append(el("div", { class: "small" }, `At ${fnum(faultPos(f) * L)} km from ${ln.from} (line ${fnum(L)} km). Drag the marker to move it.`));
      }
    }
    P.append(section("Fault", F_FAULT, getObj, effDefaults("fault")));
  }
  P.append(el("div", { class: "rowbtns" },
    el("button", { onclick: deleteSel }, "Delete"),
    el("button", { onclick: () => select(null) }, "Global settings")));
}
/* SPICE lines that netgen.py writes for one converter, regenerated on every edit. */
let spiceSeq = 0;
function spicePreview(name) {
  const dial = el("select", { title: "Netlist dialect" });
  dial.append(el("option", { value: "ltspice" }, "LTspice"), el("option", { value: "ngspice" }, "ngspice"));
  dial.value = S.spiceDialect || "ltspice";
  const pre = el("pre", { class: "spice" }, "Generating…");
  const load = async () => {
    const seq = ++spiceSeq;
    try {
      const r = await api("/api/netlist", { cfg: S.cfg, dialect: dial.value });
      if (seq !== spiceSeq) return;
      const lines = r.text.split("\n");
      const a = lines.findIndex((l) => l.startsWith(`* --- converter ${name}:`));
      if (a < 0) { pre.textContent = "(converter not found in netlist)"; return; }
      let b = a + 1;
      while (b < lines.length && !lines[b].startsWith("* ---") && !lines[b].startsWith(".")) b++;
      const models = lines.filter((l) => l.startsWith(".model"));
      pre.textContent = [...lines.slice(a, b).filter((l) => l.trim() && l.trim() !== "*"), "", ...models].join("\n");
    } catch (e) {
      if (seq === spiceSeq) pre.textContent = "Netlist error: " + e.message;
    }
  };
  dial.addEventListener("change", () => { S.spiceDialect = dial.value; load(); });
  load();
  return el("div", {},
    el("h4", { class: "spicehead" }, "SPICE netlist (this converter)", dial),
    el("div", { class: "small" }, "Lines generated by netgen.py for the current type and parameters. Nodes: <T>_P, <T>_N, <T>_S (sheath bus); 0 = earth, which is the DC midpoint when midpoint–earth R = 0."),
    pre);
}

function withSystem(d) {
  const out = clone(d);
  if (out.v_pole === null || out.v_pole === undefined) out.v_pole = null;
  return out;
}

function renderGlobal(P) {
  const D = S.info.defaults;
  P.append(el("h3", {}, "Global settings"));
  P.append(el("div", { class: "small" }, "Select an item on the canvas to edit it. Blank fields use netgen.py defaults (shown in grey)."));
  const nameInp = el("input", { value: S.cfg.name || "", placeholder: "network", spellcheck: "false" });
  nameInp.addEventListener("change", () => mutate(() => { S.cfg.name = nameInp.value.trim() || "network"; }));
  P.append(el("div", { class: "frow" }, el("label", { title: "Output file stem" }, "Name"), nameInp));
  P.append(section("System", [{ key: "v_pole", label: "V pole (initial)", unit: "V", type: "num" }], objGetter(["system"]), D.system));
  P.append(section("Simulation", F_SIM, objGetter(["sim"]), D.sim));
  P.append(section(null, [{ key: "method", label: "Integration", type: "select", options: ["trap", "gear"], help: "ngspice .options method" }],
    objGetter(["sim", "options"]), { method: "trap" }));
  const det = (title, ...kids) => { const d = el("details", {}, el("summary", {}, title), ...kids); return d; };
  P.append(det("Converter defaults", section(null, F_CONV, objGetter(["converter_defaults"]), withSystem(D.converter_defaults))));
  P.append(det("Line defaults", section(null, F_LINE.filter((f) => !["from", "to", "length_km"].includes(f.key)).concat(
    [{ key: "length_km", label: "Length (new lines)", unit: "km", type: "num" }]), objGetter(["line_defaults"]), deepMerge({ length_km: 10 }, D.line_defaults))));
  P.append(det("Fault defaults", section(null, F_FAULT, objGetter(["fault_defaults"]), D.fault_defaults)));
  P.append(det("Bus defaults", section(null, F_BUS, objGetter(["bus_defaults"]), D.bus_defaults)));
  P.append(det("Models", section(null, F_MODELS, objGetter(["models"]), D.models)));
  const cbox = el("div");
  for (const [cn] of Object.entries(cables())) {
    const builtin = cn in D.cables;
    const kids = [section(null, F_CABLE, objGetter(["cables", cn]), deepMerge({ L_sheath_per_km: 0 }, D.cables[cn] || {}))];
    if (!builtin) kids.push(el("div", { class: "rowbtns" }, el("button", {
      onclick: () => {
        const used = Object.entries(S.cfg.lines).filter(([, l]) => l.cable === cn).map(([n]) => n);
        if (used.length) { alert(`Used by ${used.join(", ")}`); return; }
        mutate(() => { delete S.cfg.cables[cn]; });
      },
    }, "Delete cable")));
    cbox.append(det(`Cable: ${cn}${builtin ? " (built-in)" : ""}`, ...kids));
  }
  cbox.append(el("div", { class: "rowbtns" }, el("button", {
    onclick: () => {
      const nm = prompt("New cable name (letters, digits, _):", "cable2");
      if (!nm || !/^[A-Za-z][A-Za-z0-9_]*$/.test(nm) || nm in cables()) return;
      mutate(() => { S.cfg.cables = S.cfg.cables || {}; S.cfg.cables[nm] = clone(D.cables.nexans_al_35); });
    },
  }, "Add cable type (copy of nexans_al_35)")));
  P.append(el("h4", {}, "Cables"), cbox);
  const counts = `${Object.keys(S.cfg.converters).length} converters, ${Object.keys(S.cfg.buses).length} buses, ${Object.keys(S.cfg.lines).length} lines, ${Object.keys(S.cfg.faults).length} faults`;
  P.append(el("h4", {}, "Network"), el("div", { class: "small" }, counts));
}

/* ---------- dialogs ---------- */
function dialog(title, body, buttons) {
  const d = $("#dlg");
  $("#dlgTitle").textContent = title;
  $("#dlgBody").innerHTML = "";
  $("#dlgBody").append(...[].concat(body));
  $("#dlgBtns").innerHTML = "";
  for (const [label, fn, cls] of buttons) {
    $("#dlgBtns").append(el("button", {
      class: cls || "", type: "button",
      onclick: async () => { const keep = fn ? await fn() : false; if (!keep) d.close(); },
    }, label));
  }
  if (!d.open) d.showModal();
}
function download(name, text, type = "text/plain") {
  const a = el("a", { href: URL.createObjectURL(new Blob([text], { type })), download: name });
  document.body.append(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
}
const stem = () => (S.cfg.name || "network").replace(/[^A-Za-z0-9_.-]/g, "_");

async function yamlDialog() {
  let txt;
  try { txt = await api("/api/yaml/dump", { cfg: S.cfg }, true); } catch (e) { alert(e.message); return; }
  const ta = el("textarea", { spellcheck: "false" });
  ta.value = txt;
  const err = el("div", { class: "err" });
  dialog("YAML config", [el("div", { class: "small" }, "Edit and Apply, or Download for use with netgen.py. layout: holds canvas positions and is ignored by netgen.py."), ta, err], [
    ["Download .yaml", () => { download(stem() + ".yaml", ta.value, "text/yaml"); return true; }],
    ["Apply", async () => {
      try { setCfg(await api("/api/yaml/parse", { text: ta.value })); return false; }
      catch (e) { err.textContent = e.message; return true; }
    }, "primary"],
    ["Close"],
  ]);
}
async function netlistDialog() {
  const sel = el("select");
  sel.append(el("option", { value: "ltspice" }, "LTspice"), el("option", { value: "ngspice" }, "ngspice"));
  const ta = el("textarea", { spellcheck: "false", readonly: true });
  const info = el("div", { class: "small" });
  const load = async () => {
    try {
      const r = await api("/api/netlist", { cfg: S.cfg, dialect: sel.value });
      ta.value = r.text;
      info.textContent = `${r.elements} elements, ${r.diodes} diodes`;
      info.className = "small";
    } catch (e) { ta.value = ""; info.textContent = e.message; info.className = "err"; }
  };
  sel.addEventListener("change", load);
  dialog("Netlist", [el("div", { class: "frow" }, el("label", {}, "Dialect"), sel), info, ta], [
    ["Download .cir", () => { download(`${stem()}_${sel.value}.cir`, ta.value); return true; }],
    ["Close"],
  ]);
  await load();
}
function sweepPaths() {
  const out = ["converter_defaults.ner_ohm", "fault_defaults.r_ohm", "sim.tstop", "system.v_pole"];
  for (const [n, f] of Object.entries(S.cfg.faults)) {
    out.push(`faults.${n}.type`, `faults.${n}.r_ohm`);
    if (f.line) out.push(`faults.${n}.position`, `faults.${n}.km`);
  }
  for (const n of Object.keys(S.cfg.lines)) out.push(`lines.${n}.length_km`);
  for (const n of Object.keys(S.cfg.converters)) out.push(`converters.${n}.ner_ohm`, `converters.${n}.type`, `converters.${n}.c_pole`);
  return out;
}
function runDialog() {
  if (!S.info.ngspice) { alert("ngspice was not found by the server. See webapp/README.md (start with --ngspice PATH)."); return; }
  const rows = el("div");
  const dl = el("datalist", { id: "sweepPaths" }, sweepPaths().map((p) => el("option", { value: p })));
  const saved = S.lastSweeps || [];
  const addRow = (p = "", v = "") => {
    const r = el("div", { class: "sweeprow" },
      el("input", { list: "sweepPaths", placeholder: "parameter path, e.g. lines.L12.length_km", value: p, spellcheck: "false" }),
      el("input", { placeholder: "values, e.g. 5,10,20", value: v, spellcheck: "false" }),
      el("button", { type: "button", onclick: () => r.remove() }, "×"));
    rows.append(r);
  };
  saved.forEach((s) => addRow(s.path, s.values));
  const simc = deepMerge(S.info.defaults.sim, S.cfg.sim);
  const tstop = num(simc.tstop), npts = tstop / Math.min(num(simc.tmax), num(simc.tstep));
  dialog("Run ngspice", [
    S.info.static ? el("div", { class: "small" }, "In-browser ngspice (WebAssembly): cases run one at a time, about 2x slower than native ngspice. Limit about 25 M stored values per case (time points × saved vectors), e.g. 40 ms of the 3-terminal NPC example. Use the local server version for longer runs.") : null,
    el("div", { class: "small" }, `Stop time ${eng(tstop)}s, ≥ ${eng(npts, 3)} time points per case (raw size ≈ ${eng(npts * 8 * 100, 2)}B per 100 saved signals). Optional parameter sweep: every combination is run (parallel ngspice processes).`),
    dl, rows,
    el("div", { class: "rowbtns" }, el("button", { type: "button", onclick: () => addRow() }, "Add sweep parameter")),
  ], [
    ["Run", async () => {
      const sweeps = $$(".sweeprow", rows).map((r) => ({ path: $$("input", r)[0].value.trim(), values: $$("input", r)[1].value.trim() }))
        .filter((s) => s.path && s.values);
      S.lastSweeps = sweeps;
      startRun(sweeps);
    }, "primary"],
    ["Cancel"],
  ]);
}

/* ---------- running ---------- */
let pollTimer = null;
async function startRun(sweeps) {
  try {
    const job = await api("/api/run", { cfg: S.cfg, sweeps });
    S.job = job;
    S.caseIdx = 0;
    S.caseInfo = null;
    $("#bRun").textContent = "Cancel";
    $("#bRun").classList.remove("primary");
    poll();
  } catch (e) {
    status("Run failed: " + e.message, "err");
    alert(e.message);
  }
}
async function poll() {
  clearTimeout(pollTimer);
  if (!S.job) return;
  let j;
  try { j = await api(`/api/jobs/${S.job.id}`); } catch (e) { status(e.message, "err"); return finishRun(); }
  S.job = j;
  const n = j.cases.length, done = j.cases.filter((c) => c.state === "done").length;
  const err = j.cases.filter((c) => c.state === "error").length;
  const run = j.cases.filter((c) => c.state === "running");
  if (j.state === "running") {
    const pr = run.some((c) => c.progress > 0) ? ` · ${run.map((c) => (c.progress * 100).toFixed(1) + "%").join(" ")}` : "";
    status(`Simulating: ${done}/${n} done${err ? `, ${err} failed` : ""}${pr} · ${fnum(Math.max(0, ...j.cases.map((c) => c.elapsed)), 3)} s`);
    if (n > 1) renderSweep();
    // show the first finished case as soon as it is ready
    if (done && !S.caseInfo) { const k = j.cases.findIndex((c) => c.state === "done"); await loadCase(k); }
    pollTimer = setTimeout(poll, 500);
    return;
  }
  finishRun();
  if (j.state === "done") {
    status(`Done: ${done}/${n} case(s)${err ? `, ${err} failed` : ""}`, err ? "err" : "ok");
    const k = S.caseInfo && j.cases[S.caseIdx]?.state === "done" ? S.caseIdx : j.cases.findIndex((c) => c.state === "done");
    await loadCase(k);
    showTab("results");
  } else if (j.state === "cancelled") {
    status("Cancelled", "err");
  } else {
    status("Simulation failed", "err");
    const c = await api(`/api/jobs/${j.id}/case/0`);
    dialog("ngspice error", [el("div", { class: "err" }, c.error || ""), el("pre", { class: "log" }, c.log || "")], [["Close"]]);
  }
  renderSweep();
}
function finishRun() {
  $("#bRun").textContent = "Run";
  $("#bRun").classList.add("primary");
}

/* ---------- results ---------- */
function showTab(t) {
  $$("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === t));
  $$(".tab").forEach((s) => s.classList.toggle("active", s.id === t));
  if (t === "results") S.panels.forEach((p) => p.u && resizePlot(p));
  if (t === "topo") fitViewIfNeeded();
}
let fitted = false;
function fitViewIfNeeded() { if (!fitted) { fitView(); fitted = true; } }

async function loadCase(k) {
  if (!S.job || k < 0) return;
  const c = await api(`/api/jobs/${S.job.id}/case/${k}`);
  if (c.state !== "done") {
    dialog(`Case ${k}: ${c.state}`, [el("div", { class: "err" }, c.error || ""), el("pre", { class: "log" }, c.log || "")], [["Close"]]);
    return;
  }
  const prevSel = S.panels.map((p) => p.ids.slice());
  const sameSignals = S.caseInfo && JSON.stringify(S.caseInfo.signals.map((s) => s.id)) === JSON.stringify(c.signals.map((s) => s.id));
  S.caseIdx = k;
  S.caseInfo = c;
  S.metrics = c.metrics;
  S.win = null;
  $("#resEmpty").style.display = "none";
  if (!(sameSignals && prevSel.length)) defaultPanels();
  renderSignalList();
  renderSweep();
  await refreshPlots();
  renderMetrics();
}
function sigById(id) { return S.caseInfo.signals.find((s) => s.id === id); }
function defaultPanels() {
  const sigs = S.caseInfo.signals, m = S.caseInfo.metrics.rows;
  const byI2t = (kind, n) => m.filter((r) => r.kind === kind).sort((a, b) => (b.i2t || 0) - (a.i2t || 0)).slice(0, n).map((r) => r.id);
  const panels = [];
  const fl = sigs.filter((s) => s.kind === "ifault").map((s) => s.id);
  if (fl.length) panels.push(fl);
  const dio = byI2t("idiode", 4);
  if (dio.length) panels.push(dio);
  panels.push(byI2t("iline", 4));
  const v = sigs.filter((s) => s.kind === "vnode" && s.cond !== "S" && s.node && s.node in S.cfg.converters).map((s) => s.id);
  if (v.length) panels.push(v.slice(0, 8));
  S.panels.forEach((p) => p.u && p.u.destroy());
  $("#plots").innerHTML = "";
  S.panels = [];
  panels.filter((p) => p.length).forEach((ids) => addPanel(ids, false));
  S.active = 0;
  markActive();
}
function addPanel(ids = [], refresh = true) {
  const p = { ids, u: null, el: null, body: null };
  const box = el("div", { class: "panel" });
  const head = el("div", { class: "phead" });
  const body = el("div");
  box.append(head, body);
  box.addEventListener("mousedown", () => { S.active = S.panels.indexOf(p); markActive(); });
  p.el = box; p.body = body; p.head = head;
  S.panels.push(p);
  $("#plots").append(box);
  S.active = S.panels.length - 1;
  markActive();
  if (refresh) refreshPlots();
  return p;
}
function markActive() {
  S.panels.forEach((p, i) => {
    p.el.classList.toggle("active", i === S.active);
    p.head.innerHTML = "";
    p.head.append(el("span", { class: "ptitle" }, `Plot ${i + 1}`), el("span", {}, `${p.ids.length} signal(s)`),
      el("span", { class: "spacer" }),
      el("button", { onclick: () => { p.ids = []; refreshPlots(); renderSignalList(); } }, "Clear"),
      el("button", { onclick: () => { p.u && p.u.destroy(); p.el.remove(); S.panels.splice(S.panels.indexOf(p), 1); S.active = 0; markActive(); renderSignalList(); } }, "Remove"));
  });
  renderSignalList();
}
function renderSignalList() {
  const box = $("#sigList");
  box.innerHTML = "";
  if (!S.caseInfo) return;
  const flt = $("#sigFilter").value.trim().toLowerCase();
  const act = S.panels[S.active];
  const groups = {};
  for (const s of S.caseInfo.signals) {
    if (flt && !(s.label.toLowerCase().includes(flt) || s.group.toLowerCase().includes(flt))) continue;
    (groups[s.group] = groups[s.group] || []).push(s);
  }
  const order = (g) => (g.startsWith("Fault") ? 0 : g.startsWith("Voltage") ? 1 : g.startsWith("Line") ? 2 : g.startsWith("Diode") ? 3 : 4);
  for (const g of Object.keys(groups).sort((a, b) => order(a) - order(b) || a.localeCompare(b, undefined, { numeric: true }))) {
    const anyOn = act && groups[g].some((s) => act.ids.includes(s.id));
    const d = el("details", { open: !!(flt || anyOn || g.startsWith("Fault")) }, el("summary", {}, `${g} (${groups[g].length})`));
    for (const s of groups[g]) {
      const cb = el("input", { type: "checkbox" });
      cb.checked = !!(act && act.ids.includes(s.id));
      cb.addEventListener("change", () => {
        let p = S.panels[S.active];
        if (!p) p = addPanel([], false);
        if (cb.checked) { if (!p.ids.includes(s.id)) p.ids.push(s.id); }
        else p.ids = p.ids.filter((x) => x !== s.id);
        markActive();
        refreshPanel(p);
      });
      d.append(el("label", {}, cb, " ", s.label));
    }
    box.append(d);
  }
}
function plotWidth() { return Math.max(300, $("#resMain").clientWidth - 40); }
function resizePlot(p) { p.u && p.u.setSize({ width: plotWidth(), height: 270 }); }
async function refreshPlots() {
  await Promise.all(S.panels.map((p) => refreshPanel(p)));
  const m = S.caseInfo?.metrics;
  if (m) {
    const w = S.win || [m.t0, m.t1];
    $("#winLabel").textContent = `Window ${fms(w[0])}–${fms(w[1])} ms`;
  }
}
let syncing = false;
async function refreshPanel(p) {
  if (!S.caseInfo) return;
  const m = S.caseInfo.metrics;
  const [t0, t1] = S.win || [m.t0, m.t1];
  let d = { t: [t0, t1], ids: [], y: [] };
  if (p.ids.length) {
    const q = `ids=${p.ids.map(encodeURIComponent).join(",")}&t0=${t0}&t1=${t1}&n=${Math.round(plotWidth())}`;
    d = await api(`/api/jobs/${S.job.id}/data/${S.caseIdx}?${q}`);
  }
  const sigs = d.ids.map(sigById);
  const units = [...new Set(sigs.map((s) => s.unit))];
  const scales = { x: { time: false, auto: false, range: () => [t0 * 1e3, t1 * 1e3] } };
  units.forEach((u) => { scales[u] = { auto: true }; });
  const axes = [{ label: "t [ms]", size: 36 }];
  units.forEach((u, i) => axes.push({ scale: u, label: u === "A" ? "Current [A]" : "Voltage [V]", side: i === 0 ? 3 : 1, size: 70, grid: { show: i === 0 },
    values: (uu, vals) => vals.map((v) => fnum(v, 6)) }));
  if (!units.length) axes.push({});
  const series = [{ label: "t [ms]", value: (u, v) => (v == null ? "" : v.toFixed(4)) }];
  sigs.forEach((s, i) => series.push({ label: s.label, scale: s.unit, stroke: COLORS[i % COLORS.length], width: 1.3, value: (u, v) => (v == null ? "" : fnum(v, 5)) }));
  const data = [d.t.map((x) => x * 1e3), ...d.y];
  const opts = {
    width: plotWidth(), height: 270, scales, axes, series,
    cursor: {
      sync: { key: "netgen", setSeries: false },
      drag: { x: true, y: false },
      bind: { dblclick: () => () => { setWindow(null); return null; } },
    },
    legend: { live: true },
    hooks: {
      setSelect: [(u) => {
        if (u.select.width < 3) return;
        const a = u.posToVal(u.select.left, "x") / 1e3, b = u.posToVal(u.select.left + u.select.width, "x") / 1e3;
        u.setSelect({ left: 0, width: 0, top: 0, height: 0 }, false);
        setWindow([a, b]);
      }],
    },
  };
  if (p.u) p.u.destroy();
  p.body.innerHTML = "";
  if (!sigs.length) { p.body.append(el("div", { class: "empty" }, "Tick signals in the list on the left to plot them here.")); p.u = null; return; }
  opts.cursor.drag.setScale = false;
  p.u = new uPlot(opts, data, p.body);
}
function setWindow(w) {
  S.win = w;
  refreshPlots();
}

function renderSweep() {
  const box = $("#sweepBox");
  box.innerHTML = "";
  if (!S.job) return;
  const cs = $("#caseBox");
  cs.innerHTML = "";
  if (S.job.cases.length > 1) {
    const sel = el("select");
    S.job.cases.forEach((c, i) => sel.append(el("option", { value: i, disabled: c.state !== "done" }, `${i}: ${c.label} (${c.state})`)));
    sel.value = S.caseIdx;
    sel.addEventListener("change", () => loadCase(+sel.value));
    cs.append(el("div", { class: "small" }, "Case"), sel);
  }
  if (S.job.cases.length < 2) return;
  const cols = [["diode_peak_A", "Diode peak [A]"], ["diode_i2t_A2s", "Diode I²t max [A²s]"], ["fault_peak_A", "Fault peak [A]"],
    ["fault_i2t_A2s", "Fault I²t [A²s]"], ["line_peak_A", "Line terminal peak [A]"], ["v_peak_abs_V", "|V| peak [V]"]];
  const keys = Object.keys(S.job.cases[0].overrides || {});
  const t = el("table", { class: "m" });
  t.append(el("tr", {}, el("th", {}, "#"), keys.map((k) => el("th", {}, k)), cols.map(([, l]) => el("th", {}, l)), el("th", {}, "State"), el("th", {}, "Time [s]")));
  S.job.cases.forEach((c, i) => {
    const s = c.summary || {};
    const tr = el("tr", { class: (i === S.caseIdx ? "cur " : "") + (c.state === "done" ? "click" : ""), onclick: () => c.state === "done" && loadCase(i) },
      el("td", {}, i), keys.map((k) => el("td", {}, String(c.overrides[k]))),
      cols.map(([k]) => el("td", { title: s[k.replace(/_(A|A2s|V)$/, "_at")] || "" }, s[k] !== undefined ? fnum(s[k]) : "")),
      el("td", {}, c.state), el("td", {}, fnum(c.elapsed, 3)));
    t.append(tr);
  });
  const csv = () => {
    const lines = [["case", ...keys, ...cols.map(([k]) => k), ...cols.map(([k]) => k.replace(/_(A|A2s|V)$/, "_at"))].join(",")];
    S.job.cases.forEach((c, i) => {
      const s = c.summary || {};
      lines.push([i, ...keys.map((k) => c.overrides[k]), ...cols.map(([k]) => s[k] ?? ""), ...cols.map(([k]) => s[k.replace(/_(A|A2s|V)$/, "_at")] ?? "")].join(","));
    });
    download(`${stem()}_sweep.csv`, lines.join("\n"), "text/csv");
  };
  box.append(el("div", { class: "mhead" }, el("h3", {}, `Sweep: ${S.job.cases.length} cases`), el("button", { onclick: csv }, "Sweep CSV")), t);
}

function renderMetrics() {
  const box = $("#metricsBox");
  box.innerHTML = "";
  const M = S.metrics;
  if (!M) return;
  const s = M.summary;
  const kv = el("div", { class: "kv" });
  const add = (v, unit, label, at) => { if (v !== undefined) kv.append(el("div", {}, el("b", {}, `${fnum(v)} ${unit}`), el("span", {}, `${label}${at ? ` · ${at}` : ""}`))); };
  add(s.fault_peak_A, "A", "Fault current peak", s.fault_peak_at);
  add(s.fault_i2t_A2s, "A²s", "Fault I²t", s.fault_i2t_at);
  add(s.diode_peak_A, "A", "Highest diode peak", s.diode_peak_at);
  add(s.diode_i2t_A2s, "A²s", "Highest diode I²t", s.diode_i2t_at);
  add(s.line_peak_A, "A", "Highest line terminal |I|", s.line_peak_at);
  add(s.v_peak_abs_V, "V", "Highest |V| (node)", s.v_peak_at);
  const flt = el("input", { placeholder: "Filter rows…", spellcheck: "false", value: S.mfilter || "" });
  const kindSel = el("select");
  [["all", "All signals"], ["idiode", "Diodes"], ["ifault", "Faults"], ["iline", "Line terminals"], ["vnode", "Node voltages"], ["iac", "AC currents"]]
    .forEach(([v, l]) => kindSel.append(el("option", { value: v }, l)));
  kindSel.value = S.mkind || "idiode";
  const tbl = el("div");
  const cols = [["label", "Signal"], ["max", "Max"], ["t_max", "t max [ms]"], ["min", "Min"], ["t_min", "t min [ms]"], ["peak_abs", "|peak|"], ["i2t", "I²t [A²s]"], ["final", "Final"]];
  const draw = () => {
    S.mfilter = flt.value; S.mkind = kindSel.value;
    let rows = M.rows.filter((r) => (kindSel.value === "all" || r.kind === kindSel.value) && r.label.toLowerCase().includes(flt.value.toLowerCase()));
    const { key, dir } = S.sort;
    rows = rows.slice().sort((a, b) => {
      const x = a[key], y = b[key];
      if (typeof x === "string" || typeof y === "string") return dir * String(x ?? "").localeCompare(String(y ?? ""), undefined, { numeric: true });
      return dir * ((x ?? -Infinity) - (y ?? -Infinity));
    });
    const t = el("table", { class: "m" });
    t.append(el("tr", {}, cols.map(([k, l]) => el("th", { onclick: () => { S.sort = { key: k, dir: S.sort.key === k ? -S.sort.dir : -1 }; draw(); } },
      l + (S.sort.key === k ? (S.sort.dir < 0 ? " ▼" : " ▲") : "")))));
    for (const r of rows.slice(0, 400)) {
      t.append(el("tr", { class: "click", title: "Click to add to the active plot", onclick: () => {
        let p = S.panels[S.active]; if (!p) p = addPanel([], false);
        if (!p.ids.includes(r.id)) p.ids.push(r.id);
        markActive(); refreshPanel(p);
      } }, cols.map(([k]) => {
        let v = r[k];
        if (k === "label") return el("td", {}, `${v} [${r.unit}]`);
        if (k.startsWith("t_")) v = v * 1e3;
        return el("td", {}, v === undefined ? "" : fnum(v));
      })));
    }
    tbl.innerHTML = "";
    tbl.append(t);
  };
  flt.addEventListener("input", draw);
  kindSel.addEventListener("change", draw);
  const csv = () => {
    const keys = ["label", "unit", "kind", "max", "t_max", "min", "t_min", "peak_abs", "i2t", "final"];
    const lines = [keys.join(",")].concat(M.rows.map((r) => keys.map((k) => (r[k] === undefined ? "" : r[k])).join(",")));
    download(`${stem()}_case${S.caseIdx}_metrics.csv`, lines.join("\n"), "text/csv");
  };
  box.append(el("div", { class: "mhead" }, el("h3", {}, `Metrics, ${fms(M.t0)}–${fms(M.t1)} ms` + (S.job.cases.length > 1 ? ` · case ${S.caseIdx}: ${S.job.cases[S.caseIdx].label}` : "")),
    kindSel, flt, el("button", { onclick: csv }, "Metrics CSV")), kv, tbl);
  draw();
}

/* ---------- init ---------- */
async function init() {
  if (window.NETGEN_STATIC) status("Loading netgen.py in the browser (Pyodide, first visit downloads ~13 MB)…");
  try { S.info = await api("/api/info"); }
  catch (e) { status("Server not reachable: " + e.message, "err"); return; }
  status(S.info.ngspice ? `ngspice: ${S.info.ngspice}` : "ngspice not found: netlist export only", S.info.ngspice ? "ok" : "err");
  try {
    const ex = await api("/api/examples");
    for (const f of ex) $("#selExample").append(el("option", { value: f }, f));
  } catch (e) { /* none */ }
  let cfg = null;
  try { cfg = JSON.parse(localStorage.getItem("netgen_web_cfg") || "null"); } catch (e) { cfg = null; }
  if (!cfg) { try { cfg = await api("/api/examples/ring.yaml"); } catch (e) { cfg = emptyCfg(); } }
  S.cfg = ensure(cfg);
  initCanvas();
  changed();
  fitView();
  fitted = true;

  $$("#toolbar [data-mode]").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));
  $$("#tabs button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
  $("#bDelete").onclick = deleteSel;
  $("#bUndo").onclick = undo;
  $("#bRedo").onclick = redo;
  $("#bLayout").onclick = () => { mutate(() => autoLayout()); fitView(); };
  $("#bFit").onclick = fitView;
  $("#title").addEventListener("change", () => mutate(() => { S.cfg.title = $("#title").value; }, false));
  $("#bNew").onclick = () => { if (confirm("Discard the current network?")) setCfg(emptyCfg()); };
  $("#selExample").addEventListener("change", async (ev) => {
    const f = ev.target.value;
    ev.target.value = "";
    if (!f) return;
    try { setCfg(await api(`/api/examples/${encodeURIComponent(f)}`)); } catch (e) { alert(e.message); }
  });
  $("#bImport").onclick = () => $("#fileImport").click();
  $("#fileImport").addEventListener("change", async (ev) => {
    const file = ev.target.files[0];
    ev.target.value = "";
    if (!file) return;
    try {
      const cfg = await api("/api/yaml/parse", { text: await file.text(), filename: file.name });
      if (!cfg.name) cfg.name = file.name.replace(/\.[^.]+$/, "");
      setCfg(cfg);
    } catch (e) { alert("Import failed: " + e.message); }
  });
  $("#bYaml").onclick = yamlDialog;
  $("#bNetlist").onclick = netlistDialog;
  $("#bRun").onclick = () => {
    if (S.job && S.job.state === "running") { api(`/api/jobs/${S.job.id}/cancel`, {}); return; }
    runDialog();
  };
  $("#bAddPlot").onclick = () => addPanel([]);
  $("#bResetZoom").onclick = () => setWindow(null);
  $("#bWinMetrics").onclick = async () => {
    if (!S.caseInfo) return;
    const m = S.caseInfo.metrics, [t0, t1] = S.win || [m.t0, m.t1];
    S.metrics = await api(`/api/jobs/${S.job.id}/metrics/${S.caseIdx}?t0=${t0}&t1=${t1}`);
    renderMetrics();
  };
  $("#bCsvWave").onclick = () => {
    const p = S.panels[S.active];
    if (!S.caseInfo || !p || !p.ids.length) return;
    const m = S.caseInfo.metrics, [t0, t1] = S.win || [m.t0, m.t1];
    api(`/api/jobs/${S.job.id}/csv/${S.caseIdx}?ids=${p.ids.map(encodeURIComponent).join(",")}&t0=${t0}&t1=${t1}`, undefined, true)
      .then((txt) => download(`${stem()}_case${S.caseIdx}_waveforms.csv`, txt, "text/csv"))
      .catch((e) => alert(e.message));
  };
  $("#bCaseNetlist").onclick = async () => {
    if (!S.job) return;
    const txt = await api(`/api/jobs/${S.job.id}/netlist/${S.caseIdx}`, undefined, true);
    const ta = el("textarea", { readonly: true }); ta.value = txt;
    dialog(`Netlist run for case ${S.caseIdx}`, ta, [["Download", () => { download(`${stem()}_case${S.caseIdx}.cir`, txt); return true; }], ["Close"]]);
  };
  $("#bCaseLog").onclick = async () => {
    if (!S.job) return;
    const c = await api(`/api/jobs/${S.job.id}/case/${S.caseIdx}`);
    dialog(`ngspice log, case ${S.caseIdx}`, el("pre", { class: "log" }, c.log || ""), [["Close"]]);
  };
  $("#sigFilter").addEventListener("input", renderSignalList);
  window.addEventListener("resize", () => S.panels.forEach(resizePlot));
}
init();
