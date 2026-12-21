"""ngspice runner, raw-file reader, waveform metrics and decimation for the
netgen web front end. Netlist construction is done by ../netgen.py only.
"""
import copy
import itertools
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid

import numpy as np

MAX_RAW_BYTES = 4e9          # refuse cases whose raw file would exceed this
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import netgen  # noqa: E402
from cases import build_case  # noqa: E402,F401  (shared with the browser build)


# --------------------------------------------------------------------------
# ngspice discovery
# --------------------------------------------------------------------------
def find_ngspice(explicit=None):
    """Return a path to an ngspice console executable, or None."""
    cands = []
    if explicit:
        cands.append(explicit)
    if os.environ.get("NGSPICE"):
        cands.append(os.environ["NGSPICE"])
    # Windows: ngspice_con.exe is the console build; ngspice.exe opens a GUI window.
    for name in ("ngspice_con", "ngspice"):
        p = shutil.which(name)
        if p:
            cands.append(p)
    if os.name == "nt":
        roots = [r"C:\Spice64\bin", r"C:\Spice\bin",
                 os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Spice64", "bin"),
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Spice64", "bin")]
        for r in roots:
            for exe in ("ngspice_con.exe", "ngspice.exe"):
                cands.append(os.path.join(r, exe))
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


# --------------------------------------------------------------------------
# Raw file
# --------------------------------------------------------------------------
def read_raw(path):
    """ngspice binary raw (real). Returns (names, memmap array [points, vars])."""
    with open(path, "rb") as fh:
        head = b""
        while True:
            line = fh.readline()
            if not line:
                raise ValueError("raw file: no Binary section")
            head += line
            if line.strip().lower() in (b"binary:",):
                break
        offset = fh.tell()
    txt = head.decode("latin-1")
    nv = int(re.search(r"No\. Variables:\s*(\d+)", txt).group(1))
    npnt = int(re.search(r"No\. Points:\s*(\d+)", txt).group(1))
    if "complex" in re.search(r"Flags:\s*(.*)", txt).group(1):
        raise ValueError("raw file: complex data not supported")
    vs = txt.split("Variables:")[-1].split("Binary:")[0].strip().splitlines()
    names = [ln.split()[1].lower() for ln in vs[:nv]]
    size = os.path.getsize(path) - offset
    npnt = min(npnt, size // (8 * nv))
    arr = np.memmap(path, dtype="<f8", mode="r", offset=offset, shape=(npnt, nv))
    return names, arr


def _norm(name):
    return name.lower().replace("#branch", "").replace(" ", "")


def _raw_alias(sig_id):
    """Alternative spellings ngspice uses for a saved vector."""
    s = sig_id.lower()
    out = {s}
    m = re.fullmatch(r"i\((v[^)]*)\)", s)
    if m:
        out |= {m.group(1) + "#branch", m.group(1)}
    if s.startswith("i(@"):
        out.add(s[2:-1])
    return out


# --------------------------------------------------------------------------
# Metrics
# --------------------------------------------------------------------------
def _i2t(t, y):
    y2 = y * y
    return float(np.sum(0.5 * (y2[1:] + y2[:-1]) * np.diff(t))) if len(t) > 1 else 0.0


def compute_metrics(t, data, sigs, t0=None, t1=None):
    lo = 0 if t0 is None else int(np.searchsorted(t, t0, "left"))
    hi = len(t) if t1 is None else int(np.searchsorted(t, t1, "right"))
    hi = max(hi, lo + 1)
    tt = np.asarray(t[lo:hi])
    rows = []
    for j, s in enumerate(sigs):
        col = data.get(s["id"])
        if col is None:
            continue
        y = np.asarray(col[lo:hi])
        k_max, k_min = int(np.argmax(y)), int(np.argmin(y))
        r = dict(id=s["id"], label=s["label"], group=s["group"], kind=s["kind"], unit=s["unit"],
                 max=float(y[k_max]), t_max=float(tt[k_max]),
                 min=float(y[k_min]), t_min=float(tt[k_min]),
                 final=float(y[-1]))
        r["peak_abs"] = max(abs(r["max"]), abs(r["min"]))
        if s["unit"] == "A":
            r["i2t"] = _i2t(tt, y)
        rows.append(r)
    summary = {}
    for kind, key in (("idiode", "diode"), ("ifault", "fault"), ("iline", "line")):
        sel = [r for r in rows if r["kind"] == kind]
        if sel:
            a = max(sel, key=lambda r: r["peak_abs"])
            b = max(sel, key=lambda r: r["i2t"])
            summary[f"{key}_peak_A"] = a["peak_abs"]
            summary[f"{key}_peak_at"] = a["label"]
            summary[f"{key}_i2t_A2s"] = b["i2t"]
            summary[f"{key}_i2t_at"] = b["label"]
    sel = [r for r in rows if r["kind"] == "vnode"]
    if sel:
        a = max(sel, key=lambda r: r["peak_abs"])
        summary["v_peak_abs_V"] = a["peak_abs"]
        summary["v_peak_at"] = a["label"]
    return dict(t0=float(tt[0]), t1=float(tt[-1]), rows=rows, summary=summary)


def decimate(t, cols, t0, t1, n=2000):
    """Min/max decimation on a shared time axis. cols: list of 1-D arrays.
    Returns (t_out, [y_out...]). Raw points are returned when few enough."""
    lo = int(np.searchsorted(t, t0, "left"))
    hi = int(np.searchsorted(t, t1, "right"))
    lo, hi = max(0, lo - 1), min(len(t), hi + 1)
    tt = np.asarray(t[lo:hi])
    if len(tt) <= 2 * n:
        return tt, [np.asarray(c[lo:hi]) for c in cols]
    edges = np.searchsorted(tt, np.linspace(tt[0], tt[-1], n + 1))
    edges[-1] = len(tt)
    edges = np.unique(edges)
    starts = edges[:-1]
    ends = edges[1:]
    keep = ends > starts
    starts, ends = starts[keep], ends[keep]
    # two points per bucket at its 1/4 and 3/4 times; values = min/max in time order
    tb0, tb1 = tt[starts], tt[ends - 1]
    t_out = np.empty(2 * len(starts))
    t_out[0::2] = tb0 + 0.25 * (tb1 - tb0)
    t_out[1::2] = tb0 + 0.75 * (tb1 - tb0)
    outs = []
    for c in cols:
        y = np.asarray(c[lo:hi])
        mx = np.maximum.reduceat(y, starts)
        mn = np.minimum.reduceat(y, starts)
        # order: which extreme occurs first in each bucket
        amx = np.array([s + np.argmax(y[s:e]) for s, e in zip(starts, ends)])
        amn = np.array([s + np.argmin(y[s:e]) for s, e in zip(starts, ends)])
        first_min = amn <= amx
        o = np.empty(2 * len(starts))
        o[0::2] = np.where(first_min, mn, mx)
        o[1::2] = np.where(first_min, mx, mn)
        outs.append(o)
    return t_out, outs


# --------------------------------------------------------------------------
# Jobs
# --------------------------------------------------------------------------
class Case:
    def __init__(self, job, idx, cfg, label, overrides):
        self.job, self.idx, self.cfg, self.label, self.overrides = job, idx, cfg, label, overrides
        self.dir = os.path.join(job.dir, f"case{idx:03d}")
        self.state = "queued"
        self.error = None
        self.log = ""
        self.progress = 0.0
        self.tstop = None
        self.t_start = self.t_end = None
        self.sigs = []
        self.metrics = None
        self.proc = None
        self._t = None
        self._data = None

    # lazily opened memmap of the raw file
    def arrays(self):
        if self._data is None:
            names, arr = read_raw(os.path.join(self.dir, "out.raw"))
            idx = {n: k for k, n in enumerate(names)}
            tcol = idx.get("time", 0)
            self._t = arr[:, tcol]
            data = {}
            for s in self.sigs:
                for alias in _raw_alias(s["id"]):
                    if alias in idx:
                        data[s["id"]] = arr[:, idx[alias]]
                        break
            self._data = data
            self.sigs = [s for s in self.sigs if s["id"] in data]
        return self._t, self._data

    def info(self, full=False):
        d = dict(idx=self.idx, label=self.label, overrides=self.overrides, state=self.state,
                 error=self.error, progress=self.progress,
                 elapsed=((self.t_end or time.time()) - self.t_start) if self.t_start else 0.0)
        if self.metrics:
            d["summary"] = self.metrics["summary"]
        if full:
            d["log"] = self.log[-6000:]
            if self.state == "done":
                d["signals"] = self.sigs
                d["metrics"] = self.metrics
        return d


class Job:
    def __init__(self, root, cfg, sweeps):
        self.id = uuid.uuid4().hex[:10]
        self.dir = os.path.join(root, self.id)
        os.makedirs(self.dir)
        self.cancelled = False
        self.created = time.time()
        self.cases = []
        combos = list(itertools.product(*[v for _, v in sweeps])) if sweeps else [()]
        for i, combo in enumerate(combos):
            c = copy.deepcopy(cfg)
            ov = {}
            for (path, _), v in zip(sweeps, combo):
                netgen.set_path(c, path, v)
                ov[path] = v
            label = ", ".join(f"{k.split('.')[-1]}={v}" for k, v in ov.items()) or "base"
            self.cases.append(Case(self, i, c, label, ov))

    @property
    def state(self):
        st = [c.state for c in self.cases]
        if any(s in ("running", "queued") for s in st):
            return "running"
        if self.cancelled:
            return "cancelled"
        return "done" if any(s == "done" for s in st) else "error"

    def info(self):
        return dict(id=self.id, state=self.state, cases=[c.info() for c in self.cases])


class Runner:
    def __init__(self, ngspice, root, workers=2):
        self.ngspice = ngspice
        self.root = root
        self.jobs = {}
        self.sem = threading.Semaphore(max(1, workers))
        self.lock = threading.Lock()

    def submit(self, cfg, sweeps):
        if not self.ngspice:
            raise RuntimeError("ngspice not found. Install it and set NGSPICE or use --ngspice PATH.")
        # validate every case before starting
        job = Job(self.root, cfg, sweeps)
        for c in job.cases:
            full, text, sigs = build_case(c.cfg)
            c.full, c.text, c.sigs = full, text, sigs
            c.tstop = netgen.num(full["sim"]["tstop"])
            dt = min(netgen.num(full["sim"]["tmax"]) or c.tstop, netgen.num(full["sim"]["tstep"]) or c.tstop)
            est = c.tstop / dt * (len(sigs) + 1) * 8
            if est > MAX_RAW_BYTES:
                raise ValueError(f"case '{c.label}': raw output would be ~{est / 1e9:.1f} GB "
                                 f"({c.tstop / dt:.3g} points x {len(sigs) + 1} vectors); "
                                 f"limit {MAX_RAW_BYTES / 1e9:.0f} GB. Shorten tstop or raise tmax.")
        with self.lock:
            self.jobs[job.id] = job
            self._prune()
        for c in job.cases:
            threading.Thread(target=self._run_case, args=(c,), daemon=True).start()
        return job

    def _prune(self, keep=8):
        old = sorted(self.jobs.values(), key=lambda j: j.created)[:-keep]
        for j in old:
            if j.state != "running":
                self.jobs.pop(j.id, None)
                for c in j.cases:
                    c._data = c._t = None
                import gc
                gc.collect()
                shutil.rmtree(j.dir, ignore_errors=True)

    def cancel(self, job_id):
        job = self.jobs.get(job_id)
        if not job:
            return
        job.cancelled = True
        for c in job.cases:
            if c.state == "queued":
                c.state = "cancelled"
            if c.proc and c.proc.poll() is None:
                c.proc.kill()

    def _run_case(self, c):
        with self.sem:
            if c.job.cancelled:
                c.state = "cancelled"
                return
            c.state = "running"
            c.t_start = time.time()
            os.makedirs(c.dir, exist_ok=True)
            cir = os.path.join(c.dir, "case.cir")
            with open(cir, "w", encoding="utf-8") as fh:
                fh.write(c.text)
            try:
                flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                c.proc = subprocess.Popen([self.ngspice, "-b", "case.cir"], cwd=c.dir,
                                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                          creationflags=flags)
                buf = b""
                while True:
                    chunk = c.proc.stdout.read(256)
                    if not chunk:
                        break
                    buf += chunk
                    m = re.findall(rb"Reference value\s*:\s*([0-9.eE+-]+)", buf[-400:])
                    if m and c.tstop:
                        try:
                            c.progress = min(1.0, float(m[-1]) / c.tstop)
                        except ValueError:
                            pass
                    if len(buf) > 200000:
                        buf = buf[-100000:]
                rc = c.proc.wait()
                c.log = re.sub(r"(Reference value\s*:\s*[0-9.eE+-]+\s*)+", "", buf.decode("latin-1", "replace"))
                if c.job.cancelled:
                    c.state = "cancelled"
                    return
                raw = os.path.join(c.dir, "out.raw")
                if rc != 0 or not os.path.exists(raw):
                    raise RuntimeError(f"ngspice exit code {rc}; see log")
                t, data = c.arrays()
                c.metrics = compute_metrics(t, data, c.sigs)
                c.progress = 1.0
                c.state = "done"
            except Exception as e:  # noqa: BLE001
                c.error = str(e)
                c.state = "error"
            finally:
                c.t_end = time.time()
