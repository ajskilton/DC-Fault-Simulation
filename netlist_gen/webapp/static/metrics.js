// Waveform metrics and min/max decimation (JS port of sim.py), used by the
// in-browser build. t: Float64Array; columns: Float32Array or Float64Array.

function lower(t, x) { let lo = 0, hi = t.length; while (lo < hi) { const m = (lo + hi) >> 1; if (t[m] < x) lo = m + 1; else hi = m; } return lo; }
function upper(t, x) { let lo = 0, hi = t.length; while (lo < hi) { const m = (lo + hi) >> 1; if (t[m] <= x) lo = m + 1; else hi = m; } return lo; }

export function computeMetrics(t, data, sigs, t0 = null, t1 = null) {
  const lo = t0 === null ? 0 : lower(t, t0);
  let hi = t1 === null ? t.length : upper(t, t1);
  hi = Math.max(hi, lo + 1);
  const rows = [];
  for (const s of sigs) {
    const y = data[s.id];
    if (!y) continue;
    let kmax = lo, kmin = lo, i2t = 0;
    for (let k = lo; k < hi; k++) {
      const v = y[k];
      if (v > y[kmax]) kmax = k;
      if (v < y[kmin]) kmin = k;
      if (k > lo) i2t += 0.5 * (v * v + y[k - 1] * y[k - 1]) * (t[k] - t[k - 1]);
    }
    const r = {
      id: s.id, label: s.label, group: s.group, kind: s.kind, unit: s.unit,
      max: y[kmax], t_max: t[kmax], min: y[kmin], t_min: t[kmin], final: y[hi - 1],
    };
    r.peak_abs = Math.max(Math.abs(r.max), Math.abs(r.min));
    if (s.unit === "A") r.i2t = i2t;
    rows.push(r);
  }
  const summary = {};
  for (const [kind, key] of [["idiode", "diode"], ["ifault", "fault"], ["iline", "line"]]) {
    const sel = rows.filter((r) => r.kind === kind);
    if (!sel.length) continue;
    const a = sel.reduce((p, q) => (q.peak_abs > p.peak_abs ? q : p));
    const b = sel.reduce((p, q) => (q.i2t > p.i2t ? q : p));
    summary[`${key}_peak_A`] = a.peak_abs; summary[`${key}_peak_at`] = a.label;
    summary[`${key}_i2t_A2s`] = b.i2t; summary[`${key}_i2t_at`] = b.label;
  }
  const sel = rows.filter((r) => r.kind === "vnode");
  if (sel.length) {
    const a = sel.reduce((p, q) => (q.peak_abs > p.peak_abs ? q : p));
    summary.v_peak_abs_V = a.peak_abs; summary.v_peak_at = a.label;
  }
  return { t0: t[lo], t1: t[hi - 1], rows, summary };
}

export function decimate(t, cols, t0, t1, n = 2000) {
  let lo = lower(t, t0), hi = upper(t, t1);
  lo = Math.max(0, lo - 1); hi = Math.min(t.length, hi + 1);
  const len = hi - lo;
  if (len <= 2 * n) {
    return { t: Array.from(t.subarray(lo, hi)), y: cols.map((c) => Array.from(c.subarray(lo, hi))) };
  }
  const ta = t[lo], tb = t[hi - 1];
  const edges = [];
  for (let j = 0; j <= n; j++) edges.push(j === n ? hi : lower(t, ta + ((tb - ta) * j) / n));
  const starts = [], ends = [];
  for (let j = 0; j < n; j++) if (edges[j + 1] > edges[j]) { starts.push(Math.max(lo, edges[j])); ends.push(edges[j + 1]); }
  const tout = new Array(2 * starts.length);
  starts.forEach((s, j) => {
    const a = t[s], b = t[ends[j] - 1];
    tout[2 * j] = a + 0.25 * (b - a); tout[2 * j + 1] = a + 0.75 * (b - a);
  });
  const y = cols.map((c) => {
    const o = new Array(2 * starts.length);
    starts.forEach((s, j) => {
      let kmx = s, kmn = s;
      for (let k = s; k < ends[j]; k++) { if (c[k] > c[kmx]) kmx = k; if (c[k] < c[kmn]) kmn = k; }
      if (kmn <= kmx) { o[2 * j] = c[kmn]; o[2 * j + 1] = c[kmx]; } else { o[2 * j] = c[kmx]; o[2 * j + 1] = c[kmn]; }
    });
    return o;
  });
  return { t: tout, y };
}
