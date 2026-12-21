// Module worker: runs ../netgen.py and cases.py in Pyodide (in-browser build).
// Messages: {id, op: "defaults" | "netlist" | "case", cfg, dialect}
import { loadPyodide } from "./vendor/pyodide/pyodide.mjs";

const ready = (async () => {
  const py = await loadPyodide({ indexURL: new URL("./vendor/pyodide/", import.meta.url).href });
  for (const f of ["netgen.py", "cases.py"]) {
    const r = await fetch(new URL(`../py/${f}`, import.meta.url));
    if (!r.ok) throw new Error(`cannot load ${f}`);
    py.FS.writeFile(`/home/pyodide/${f}`, await r.text());
  }
  py.runPython(`
import sys, json, copy
sys.path.insert(0, "/home/pyodide")
import netgen, cases

def _netlist(cfg_json, dialect):
    cfg = netgen.deep_merge(netgen.DEFAULTS, json.loads(cfg_json))
    cfg.pop("layout", None)
    cfg["name"] = cfg.get("name") or "webapp"
    cfg["dialect"] = dialect
    text, nl = netgen.build(cfg)
    return json.dumps({"text": text, "diodes": len(nl.diodes),
                       "elements": sum(1 for x in nl.lines if x[:1] not in "*.")})

def _case(cfg_json):
    full, text, sigs = cases.build_case(json.loads(cfg_json), control=False)
    sim = full["sim"]
    return json.dumps({"text": text, "sigs": sigs, "tstop": netgen.num(sim["tstop"]),
                       "tmax": netgen.num(sim["tmax"]), "tstep": netgen.num(sim["tstep"])}, default=str)

def _defaults():
    return json.dumps(netgen.DEFAULTS, default=str)
`);
  return py;
})();

self.onmessage = async (ev) => {
  const { id, op, cfg, dialect } = ev.data;
  try {
    const py = await ready;
    let out;
    if (op === "defaults") out = py.globals.get("_defaults")();
    else if (op === "netlist") out = py.globals.get("_netlist")(JSON.stringify(cfg), dialect);
    else if (op === "case") out = py.globals.get("_case")(JSON.stringify(cfg));
    else throw new Error("unknown op " + op);
    self.postMessage({ id, ok: true, result: JSON.parse(out) });
  } catch (e) {
    let msg = String(e && e.message || e);
    const m = msg.match(/(\w+Error: [^\n]*)\s*$/);   // last line of a Python traceback
    if (m) msg = m[1];
    self.postMessage({ id, ok: false, error: msg });
  }
};
