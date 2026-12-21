#!/usr/bin/env python3
"""Local web front end for netgen.py: draw a DC network, edit parameters,
import/export the YAML config, run ngspice and view waveforms and metrics.

Usage:
  python server.py                       # http://127.0.0.1:8050, opens a browser
  python server.py --port 8060 --no-browser
  python server.py --ngspice "C:\\Spice64\\bin\\ngspice_con.exe"

Only the Python standard library, numpy and PyYAML are required.
"""
import argparse
import atexit
import csv
import gc
import io
import json
import math
import os
import shutil
import sys
import tempfile
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sim  # noqa: E402
from sim import netgen  # noqa: E402

try:
    import yaml
except ImportError:
    yaml = None

STATIC = os.path.join(HERE, "static")
CONFIGS = os.path.join(os.path.dirname(HERE), "configs")
MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".txt": "text/plain; charset=utf-8",
        ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon"}

KEY_ORDER = ["title", "name", "system", "sim", "models", "cables", "converter_defaults",
             "bus_defaults", "line_defaults", "fault_defaults", "measure",
             "converters", "buses", "lines", "faults", "layout"]

RUNNER = None


# --------------------------------------------------------------------------
# YAML
# --------------------------------------------------------------------------
if yaml is not None:
    class _Dumper(yaml.SafeDumper):
        pass

    def _repr_dict(dumper, data):
        flat = all(not isinstance(v, (dict, list)) for v in data.values())
        return dumper.represent_mapping("tag:yaml.org,2002:map", data.items(),
                                        flow_style=bool(flat and data))

    def _repr_list(dumper, data):
        flat = all(not isinstance(v, (dict, list)) for v in data)
        return dumper.represent_sequence("tag:yaml.org,2002:seq", data, flow_style=flat)

    def _repr_float(dumper, x):
        if x != x or x in (math.inf, -math.inf):
            return dumper.represent_scalar("tag:yaml.org,2002:float", repr(x))
        s = f"{x:.10g}"
        if "e" in s and "." not in s.split("e")[0]:
            m, e = s.split("e")
            s = f"{m}.0e{e}"           # YAML 1.1 needs a dot to read 1e-3 as float
        elif "." not in s and "e" not in s:
            s += ".0"
        return dumper.represent_scalar("tag:yaml.org,2002:float", s)

    _Dumper.add_representer(dict, _repr_dict)
    _Dumper.add_representer(list, _repr_list)
    _Dumper.add_representer(float, _repr_float)


def dump_yaml(cfg):
    ordered = {k: cfg[k] for k in KEY_ORDER if k in cfg}
    ordered.update({k: v for k, v in cfg.items() if k not in ordered})
    title = cfg.get("title", "")
    head = (f"# {title}\n" if title else "") + "# Written by netlist_gen/webapp. Run: python netgen.py <this file>\n"
    if yaml is None:
        return head + json.dumps(ordered, indent=2)
    body = ""
    for k, v in ordered.items():
        if not isinstance(v, (dict, list)):
            body += yaml.dump({k: v}, Dumper=yaml.SafeDumper, sort_keys=False,
                              default_flow_style=False, width=1000, allow_unicode=True)
            continue
        body += yaml.dump({k: v}, Dumper=_Dumper, sort_keys=False, default_flow_style=False,
                          width=100, allow_unicode=True)
        body += "\n"
    return head + body


def parse_text(text, filename=""):
    if filename.lower().endswith(".json") or text.lstrip().startswith("{"):
        return json.loads(text)
    if yaml is None:
        raise ValueError("PyYAML not installed: pip install pyyaml")
    return yaml.safe_load(text) or {}


def jsonable(x):
    if isinstance(x, dict):
        return {str(k): jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [jsonable(v) for v in x]
    if isinstance(x, float) and (x != x or x in (math.inf, -math.inf)):
        return None
    if isinstance(x, (np.floating,)):
        return float(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    return x


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    server_version = "netgen-web/1"

    def log_message(self, fmt, *args):
        if os.environ.get("NETGEN_WEB_DEBUG"):
            super().log_message(fmt, *args)

    # helpers
    def _send(self, code, body, ctype="application/json", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(jsonable(body), separators=(",", ":"))
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _err(self, code, msg):
        self._send(code, {"error": msg})

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw.decode("utf-8") or "{}")

    # routes
    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[-1] for k, v in parse_qs(u.query).items()}
        p = u.path
        try:
            if p == "/" or p == "/index.html":
                return self._static("index.html")
            if p.startswith("/static/"):
                return self._static(p[len("/static/"):])
            if p == "/api/info":
                return self._send(200, {"ngspice": RUNNER.ngspice, "yaml": yaml is not None,
                                        "defaults": netgen.DEFAULTS,
                                        "fault_types": list(netgen.FAULT_PAIRS),
                                        "converter_types": ["capacitor", "bridge2l", "npc"]})
            if p == "/api/examples":
                names = sorted(f for f in os.listdir(CONFIGS) if f.endswith((".yaml", ".yml", ".json")))
                return self._send(200, names)
            if p.startswith("/api/examples/"):
                name = os.path.basename(p[len("/api/examples/"):])
                path = os.path.join(CONFIGS, name)
                if not os.path.isfile(path):
                    return self._err(404, "no such example")
                with open(path, encoding="utf-8") as fh:
                    cfg = parse_text(fh.read(), name)
                cfg.setdefault("name", os.path.splitext(name)[0])
                return self._send(200, cfg)
            if p.startswith("/api/jobs/"):
                return self._job_get(p.split("/")[3:], q)
            return self._err(404, "not found")
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            return self._err(500, f"{type(e).__name__}: {e}")

    def do_POST(self):
        p = urlparse(self.path).path
        try:
            body = self._body()
            if p == "/api/yaml/parse":
                return self._send(200, parse_text(body.get("text", ""), body.get("filename", "")))
            if p == "/api/yaml/dump":
                return self._send(200, dump_yaml(body["cfg"]), "text/plain; charset=utf-8")
            if p == "/api/netlist":
                cfg = netgen.deep_merge(netgen.DEFAULTS, body["cfg"])
                cfg.pop("layout", None)
                cfg["name"] = cfg.get("name") or "webapp"
                cfg["dialect"] = body.get("dialect", "ltspice")
                text, nl = netgen.build(cfg)
                return self._send(200, {"text": text, "diodes": len(nl.diodes),
                                        "elements": sum(1 for x in nl.lines if x[:1] not in "*.")})
            if p == "/api/run":
                sweeps = []
                for s in body.get("sweeps") or []:
                    vals = [netgen.parse_scalar(v.strip()) for v in str(s["values"]).split(",") if v.strip()]
                    if s.get("path") and vals:
                        sweeps.append((s["path"].strip(), vals))
                n = 1
                for _, v in sweeps:
                    n *= len(v)
                if n > 200:
                    return self._err(400, f"sweep has {n} cases; limit is 200")
                job = RUNNER.submit(body["cfg"], sweeps)
                return self._send(200, job.info())
            if p.startswith("/api/jobs/") and p.endswith("/cancel"):
                RUNNER.cancel(p.split("/")[3])
                return self._send(200, {"ok": True})
            return self._err(404, "not found")
        except (ValueError, KeyError, RuntimeError, TypeError) as e:
            return self._err(400, f"{type(e).__name__}: {e}")
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            return self._err(500, f"{type(e).__name__}: {e}")

    def _static(self, rel):
        path = os.path.normpath(os.path.join(STATIC, rel))
        if not path.startswith(STATIC) or not os.path.isfile(path):
            return self._err(404, "not found")
        with open(path, "rb") as fh:
            data = fh.read()
        self._send(200, data, MIME.get(os.path.splitext(path)[1], "application/octet-stream"))

    def _job_get(self, parts, q):
        job = RUNNER.jobs.get(parts[0])
        if not job:
            return self._err(404, "unknown job (server restarted or pruned)")
        if len(parts) == 1:
            return self._send(200, job.info())
        k = int(parts[2]) if len(parts) > 2 else 0
        if k >= len(job.cases):
            return self._err(404, "no such case")
        c = job.cases[k]
        what = parts[1] if len(parts) > 1 else ""
        if what == "case":
            return self._send(200, c.info(full=True))
        if what == "netlist":
            return self._send(200, c.text, "text/plain; charset=utf-8")
        if c.state != "done":
            return self._err(409, f"case is {c.state}")
        t, data = c.arrays()
        t0 = float(q.get("t0", t[0]))
        t1 = float(q.get("t1", t[-1]))
        if what == "metrics":
            return self._send(200, sim.compute_metrics(t, data, c.sigs, t0, t1))
        ids = [s for s in q.get("ids", "").split(",") if s in data]
        if what == "data":
            n = min(int(q.get("n", 2000)), 20000)
            tt, ys = sim.decimate(t, [data[i] for i in ids], t0, t1, n)
            return self._send(200, {"t": tt.tolist(), "ids": ids, "y": [y.tolist() for y in ys]})
        if what == "csv":
            lo = int(np.searchsorted(t, t0, "left"))
            hi = int(np.searchsorted(t, t1, "right"))
            buf = io.StringIO()
            w = csv.writer(buf)
            labels = {s["id"]: s["label"] for s in c.sigs}
            w.writerow(["time_s"] + [labels[i] for i in ids])
            cols = [np.asarray(data[i][lo:hi]) for i in ids]
            for r in range(hi - lo):
                w.writerow([f"{t[lo + r]:.9g}"] + [f"{col[r]:.6g}" for col in cols])
            return self._send(200, buf.getvalue(), "text/csv",
                              {"Content-Disposition": f'attachment; filename="case{k}_waveforms.csv"'})
        return self._err(404, "not found")


def main():
    global RUNNER
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8050)
    ap.add_argument("--ngspice", help="path to ngspice (Windows: ngspice_con.exe)")
    ap.add_argument("--workers", type=int, default=max(1, min(4, (os.cpu_count() or 2) // 2)),
                    help="parallel ngspice processes for sweeps")
    ap.add_argument("--runs-dir", help="folder for raw results (default: temporary, deleted on exit)")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()

    ng = sim.find_ngspice(a.ngspice)
    if a.runs_dir:
        root = os.path.abspath(a.runs_dir)
        os.makedirs(root, exist_ok=True)
    else:
        root = tempfile.mkdtemp(prefix="netgen_web_")
    RUNNER = sim.Runner(ng, root, a.workers)
    if not a.runs_dir:
        def cleanup():
            # drop memory maps first: Windows cannot delete files that are mapped
            for j in RUNNER.jobs.values():
                for c in j.cases:
                    c._data = c._t = None
            gc.collect()
            shutil.rmtree(root, True)
        atexit.register(cleanup)
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    url = f"http://{a.host}:{a.port}/"
    print(f"netgen web front end: {url}")
    print(f"ngspice: {ng or 'NOT FOUND (netlist export works; simulation disabled)'}")
    print(f"results folder: {root}")
    print("Ctrl+C to stop.")
    if not a.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
