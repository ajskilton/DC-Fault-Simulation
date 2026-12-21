#!/usr/bin/env python3
"""Build the browser-only version of the web front end (for GitHub Pages or any
static web host). netgen.py runs in Pyodide and ngspice runs as WebAssembly
(eecircuit-engine), so no server process is needed.

  npm ci                      # in netlist_gen/webapp: fetches pyodide, eecircuit-engine, js-yaml
  python build_static.py      # -> _site/
  python -m http.server -d _site 8000   # local check: http://127.0.0.1:8000/

The site must be served over http(s); opening index.html as a file does not
work (module workers and WebAssembly need http).
"""
import argparse
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NG = os.path.dirname(HERE)
NM = os.path.join(HERE, "node_modules")

VENDOR = {
    "pyodide": ("pyodide", ["pyodide.mjs", "pyodide.asm.js", "pyodide.asm.wasm",
                            "python_stdlib.zip", "pyodide-lock.json", "package.json"]),
    "eecircuit": ("eecircuit-engine", ["dist/eecircuit-engine.mjs", "LICENSE", "package.json"]),
    "js-yaml": ("js-yaml", ["dist/js-yaml.mjs", "LICENSE", "package.json"]),
}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(HERE, "_site"))
    a = ap.parse_args()
    out = os.path.abspath(a.out)
    if not os.path.isdir(NM):
        sys.exit("node_modules missing: run 'npm ci' in netlist_gen/webapp first")
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(out)

    # static UI (uPlot included)
    shutil.copytree(os.path.join(HERE, "static"), os.path.join(out, "static"))
    with open(os.path.join(HERE, "static", "index.html"), encoding="utf-8") as fh:
        html = fh.read()
    flag = '<script>window.NETGEN_STATIC = true;</script>\n<script src="static/app.js"></script>'
    if '<script src="static/app.js"></script>' not in html:
        sys.exit("index.html: app.js script tag not found")
    html = html.replace('<script src="static/app.js"></script>', flag)
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(html)
    os.remove(os.path.join(out, "static", "index.html"))

    # third-party runtime files from node_modules
    for dst, (pkg, files) in VENDOR.items():
        d = os.path.join(out, "static", "vendor", dst)
        os.makedirs(d, exist_ok=True)
        for f in files:
            src = os.path.join(NM, pkg, f)
            if not os.path.isfile(src):
                sys.exit(f"missing {src}")
            shutil.copy2(src, os.path.join(d, os.path.basename(f)))

    # Python sources, executed in Pyodide
    os.makedirs(os.path.join(out, "py"))
    shutil.copy2(os.path.join(NG, "netgen.py"), os.path.join(out, "py", "netgen.py"))
    shutil.copy2(os.path.join(HERE, "cases.py"), os.path.join(out, "py", "cases.py"))

    # example configs
    ex = os.path.join(out, "examples")
    os.makedirs(ex)
    names = sorted(f for f in os.listdir(os.path.join(NG, "configs")) if f.endswith((".yaml", ".yml", ".json")))
    for f in names:
        shutil.copy2(os.path.join(NG, "configs", f), os.path.join(ex, f))
    with open(os.path.join(ex, "index.json"), "w") as fh:
        json.dump(names, fh)

    open(os.path.join(out, ".nojekyll"), "w").close()   # serve files as-is on GitHub Pages
    size = sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(out) for f in fs)
    print(f"static site: {out} ({size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
