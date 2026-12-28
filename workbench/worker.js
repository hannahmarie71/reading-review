// Runs the workbench's own Python program inside the browser. The page asks it what it would ask the local server.
import { loadPyodide } from "./py/pyodide.mjs";
const ready = (async () => { const py = await loadPyodide({ indexURL: new URL("./py/", import.meta.url).href }); await py.loadPackage(["numpy", "scipy", "pillow", "lxml", "typing-extensions"]); return py; })();
ready.then(() => postMessage({ note: "python" }), e => postMessage({ note: "failed", text: String(e) }));

const PROGRAM = `
import sys, io, os
sys.path[:0] = ["/app/site", "/app"]
import cpw.server as sv
from cpw.store import Store
class Local:  # stands in for the network server: the page calls the request handler directly
    def __init__(self, address, handler): self.handler = handler
sv.Server = Local
store = Store("/data"); engine = sv.ShapeEngine(store); srv = sv.make_server(store, 0, engine)
def handle(method, path, headers, body):
    got, h = {}, object.__new__(srv.handler)
    h.path, h.headers, h.rfile = path, {"Host": "localhost", "X-Workbench": "1", "Content-Length": str(len(body)), **headers}, io.BytesIO(body)
    def send(body, ctype="application/json", status=200, name=None, cache=False):
        got.update(body=body if isinstance(body, bytes) else sv.json.dumps(body, ensure_ascii=False).encode(), type=ctype, status=status, name=name or "")
    h.send = send; h.handle_request(method)
    return got["body"], got["type"], got["status"], got["name"]
seen = {}
def changed():
    out = []
    for folder, dirs, files in os.walk("/data/dev"):
        dirs[:] = [d for d in dirs if d != "backups"]
        for f in files:
            p = os.path.join(folder, f); t = os.stat(p); k = (t.st_mtime_ns, t.st_size)
            if seen.get(p) != k and not f.endswith((".xlsx", "-journal")): out.append(p)
            seen[p] = k
    return out
def forget(paths):
    for p in paths: seen.pop(p, None)
changed()
`;
// what the reader changes is kept in this browser
const idb = q => new Promise((ok, no) => { q.onsuccess = () => ok(q.result); q.onerror = () => no(q.error); });
let base, py, call, changed, forget;
const open = () => { const q = indexedDB.open("chinuk-pipa-workbench", 1); q.onupgradeneeded = () => q.result.createObjectStore("files"); return idb(q); };
async function save() {
  const list = changed(), paths = list.toJs(); list.destroy(); if (!paths.length) return;
  try {
    base ||= await open();
    await new Promise((ok, no) => { const t = base.transaction("files", "readwrite", { durability: "strict" }), f = t.objectStore("files"); for (const p of paths) f.put(py.FS.readFile(p), p); t.oncomplete = ok; t.onerror = t.onabort = () => no(t.error); });
  } catch (e) { const p = py.toPy(paths); forget(p); p.destroy(); postMessage({ note: "unkept", text: String(e) }); }
}
const jobs = {
  async start({ bundle }) {
    py = await ready; py.unpackArchive(bundle, "zip", { extractDir: "/" });
    let unkept = false; try { base = await open(); } catch { unkept = true; }
    if (base) try { // if this fails, stop: starting afresh would write over the reader's saved work
      const f = base.transaction("files").objectStore("files"), [keys, files] = await Promise.all([idb(f.getAllKeys()), idb(f.getAll())]);
      keys.forEach((k, i) => { py.FS.mkdirTree(k.slice(0, k.lastIndexOf("/"))); py.FS.writeFile(k, files[i]); });
    } catch (e) { throw new Error("the changes kept in this browser could not be read (" + e + "). They have not been altered."); }
    py.runPython(PROGRAM); call = py.globals.get("handle"); changed = py.globals.get("changed"); forget = py.globals.get("forget");
    const web = n => py.FS.readFile("/app/web/" + n, { encoding: "utf8" });
    return { html: web("index.html"), css: web("style.css"), js: web("app.js"), unkept };
  },
  async warm() { py.runPython("srv.warm()"); await save(); return {}; },
  async ask({ method, path, headers, body }) {
    const hd = py.toPy(headers || {}), by = py.toPy(new Uint8Array(body || 0)), b = by.tobytes ? by.tobytes() : by, r = call(method, path, hd, b), [data, type, status, name] = r.toJs(); r.destroy(); hd.destroy();
    if (method === "POST") await save();
    return { data: data.slice(), type, status, name };
  },
};
let line = Promise.resolve();
onmessage = ({ data: m }) => { line = line.then(async () => { try { const r = await jobs[m.job](m); postMessage({ id: m.id, r }, r.data ? [r.data.buffer] : []); } catch (e) { console.error(e); postMessage({ id: m.id, bad: String(e) }); } }); };
