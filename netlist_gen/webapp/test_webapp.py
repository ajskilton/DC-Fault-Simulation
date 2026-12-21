#!/usr/bin/env python3
"""Smoke test of the web front end API: starts the server on a free port, loads
the ring example, round-trips it through YAML, builds both netlist dialects,
runs a 2-case sweep in ngspice and checks the metrics.

  python test_webapp.py
"""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    base = f"http://127.0.0.1:{port}"
    srv = subprocess.Popen([sys.executable, os.path.join(HERE, "server.py"), "--no-browser",
                            "--port", str(port)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    def get(p, raw=False):
        r = urllib.request.urlopen(base + p).read()
        return r.decode() if raw else json.loads(r)

    def post(p, d, raw=False):
        req = urllib.request.Request(base + p, json.dumps(d).encode(), {"Content-Type": "application/json"})
        r = urllib.request.urlopen(req).read()
        return r.decode() if raw else json.loads(r)

    try:
        for _ in range(50):
            try:
                info = get("/api/info")
                break
            except OSError:
                time.sleep(0.1)
        print("ngspice:", info["ngspice"])
        cfg = get("/api/examples/ring.yaml")
        cfg["layout"] = {"T1": [0, -100], "T2": [90, 50], "T3": [-90, 50]}
        y = post("/api/yaml/dump", {"cfg": cfg}, raw=True)
        back = post("/api/yaml/parse", {"text": y})
        assert back["lines"] == cfg["lines"] and back["layout"] == cfg["layout"], "YAML round trip"
        for d in ("ltspice", "ngspice"):
            n = post("/api/netlist", {"cfg": cfg, "dialect": d})
            assert n["diodes"] == 6, n
        print("YAML round trip and netlists OK")
        if not info["ngspice"]:
            print("ngspice not found: simulation not tested")
            return 0
        job = post("/api/run", {"cfg": cfg, "sweeps": [{"path": "faults.F1.type", "values": "PP,PG"}]})
        while True:
            j = get(f"/api/jobs/{job['id']}")
            if j["state"] != "running":
                break
            time.sleep(0.5)
        assert j["state"] == "done", j
        c = get(f"/api/jobs/{job['id']}/case/0")
        rows = {r["label"]: r for r in c["metrics"]["rows"]}
        i2t = rows["T3_D1"]["i2t"]
        print(f"ring P-P, T3 D1 I2t 0-10 ms: {i2t:.2f} A2s (README reference 305.86)")
        assert abs(i2t - 305.86) / 305.86 < 0.01, i2t
        ids = ",".join(s["id"] for s in c["signals"][:2])
        d = get(f"/api/jobs/{job['id']}/data/0?ids={urllib.request.quote(ids)}&n=300")
        assert len(d["t"]) <= 600 and len(d["y"]) == 2
        print("simulation, metrics and decimation OK")
        return 0
    finally:
        srv.terminate()


if __name__ == "__main__":
    sys.exit(main())
