// Runs the workbench's own Python program inside the browser. The page asks it what it would ask the local server.
import { loadPyodide } from "./py-c16964f50a5d/pyodide.mjs";
const ready = (async () => { const py = await loadPyodide({ indexURL: new URL("./py-c16964f50a5d/", import.meta.url).href }); await py.loadPackage(["numpy", "scipy", "pillow", "lxml", "typing-extensions"]); return py; })();
ready.then(() => postMessage({ note: "python" }), e => postMessage({ note: "failed", text: String(e) }));

const MARK = new TextEncoder().encode("25c7bee9422f");
const PROGRAM = `
import sys, io, os
sys.path[:0] = ["/app/site", "/app"]
import cpw.server as sv
from cpw.store import Store
class Local:  # stands in for the network server: the page calls the request handler directly
    def __init__(self, address, handler): self.handler = handler
sv.Server = Local
store = Store("/data"); store.straight = True; store.master_at = MASTER or None; engine = sv.ShapeEngine(store); srv = sv.make_server(store, 0, engine)
def handle(method, path, headers, body):
    got, h = {}, object.__new__(srv.handler)
    h.path, h.headers, h.rfile = path, {"Host": "localhost", "X-Workbench": "1", "Content-Length": str(len(body)), **headers}, io.BytesIO(body)
    def send(body, ctype="application/json", status=200, name=None, cache=False):
        got.update(body=body if isinstance(body, bytes) else sv.json.dumps(body, ensure_ascii=False).encode(), type=ctype, status=status, name=name or "")
    h.send = send; h.handle_request(method)
    return got["body"], got["type"], got["status"], got["name"]
seen = {}
def changed():
    out, here = [], set()
    for folder, dirs, files in os.walk("/data"):
        dirs[:] = [d for d in dirs if d != "backups"]
        for f in files:
            p = os.path.join(folder, f); here.add(p); t = os.stat(p); k = (t.st_mtime_ns, t.st_size)
            if seen.get(p) != k and (folder == "/data/baseline" or not f.endswith((".xlsx", "-journal", ".partial", ".npz.tmp"))): out.append(p)
            seen[p] = k
    gone = [p for p in seen if p not in here]
    for p in gone: del seen[p]
    return [out, gone]
def forget(paths):
    for p in paths: seen.pop(p, None)
changed()
`;
// what the reader changes is kept in this browser
const idb = q => new Promise((ok, no) => { q.onsuccess = () => ok(q.result); q.onerror = () => no(q.error); });
let base, py, call, changed, forget;
const open = () => { const q = indexedDB.open("chinuk-pipa-workbench", 1); q.onupgradeneeded = () => q.result.createObjectStore("files"); return idb(q); };
const owed = new Set(); // deletions that could not be saved yet
async function save() {
  const list = changed(), [paths, now] = list.toJs(); list.destroy(); now.forEach(p => owed.add(p)); paths.forEach(p => owed.delete(p)); const gone = [...owed]; if (!paths.length && !gone.length) return;
  const put = () => new Promise((ok, no) => { const t = base.transaction("files", "readwrite", { durability: "strict" }), f = t.objectStore("files"); for (const p of paths) f.put(py.FS.readFile(p), p); for (const p of gone) f.delete(p); t.oncomplete = ok; t.onerror = t.onabort = () => no(t.error); });
  try {
    if (!base) throw new Error("this browser keeps nothing");
    try { await put(); } catch { base = await open(); await put(); } // the browser may have closed the connection meanwhile
    owed.clear();
  } catch (e) { const p = py.toPy(paths); forget(p); p.destroy(); postMessage({ note: "unkept", text: String(e) }); }
}
const jobs = {
  async start({ bundle, master, open: plain }) {
    py = await ready; py.unpackArchive(bundle, "zip", { extractDir: "/" });
    for (const [n, data] of plain || []) { // the sign table, fetched beside data.bin: where cpw looks for it (<app root>/third_party/chinuk-pipa)
      if (!/^[\w-]+(\.[\w-]+)*$/.test(n)) continue; // a plain file name, never a path
      py.FS.mkdirTree("/app/third_party/chinuk-pipa"); py.FS.writeFile("/app/third_party/chinuk-pipa/" + n, new Uint8Array(data));
    }
    let unkept = typeof indexedDB === "undefined";
    for (let n = 0; !unkept && !base; n++) try { base = await open(); } catch (e) { // never go on without looking: saving later would write over the reader's work
      if (n < 4) { await new Promise(r => setTimeout(r, 300 * 2 ** n)); continue; }
      throw new Error("this browser would not open the place where your work is kept (" + e + "). Your work has not been altered. Close other tabs with the workbench, or leave private browsing, and reload");
    }
    if (base) try { // if this fails, stop: starting afresh would write over the reader's saved work
      const f = base.transaction("files").objectStore("files"), [keys, files] = await Promise.all([idb(f.getAllKeys()), idb(f.getAll())]);
      const db = files[keys.indexOf("/data/dev/workbench.sqlite")];
      if (db && files[keys.indexOf("/backup/version")]?.join() !== MARK.join()) { // a newer program is about to open this: keep it as it was
        await new Promise((ok, no) => { const t = base.transaction("files", "readwrite", { durability: "strict" }), g = t.objectStore("files"); g.put(db, "/backup/before-update.sqlite"); g.put(MARK, "/backup/version"); t.oncomplete = ok; t.onerror = t.onabort = () => no(t.error); });
      }
      keys.forEach((k, i) => { if (k.startsWith("/backup/")) return; py.FS.mkdirTree(k.slice(0, k.lastIndexOf("/"))); py.FS.writeFile(k, files[i]); });
    } catch (e) { throw new Error("the changes kept in this browser could not be read (" + e + "). They have not been altered."); }
    py.globals.set("MASTER", typeof master === "string" ? master : ""); py.runPython(PROGRAM); call = py.globals.get("handle"); changed = py.globals.get("changed"); forget = py.globals.get("forget");
    const web = n => py.FS.readFile("/app/web/" + n, { encoding: "utf8" });
    return { html: web("index.html"), css: web("style.css"), js: ["theme.js", "say.js", "app.js", "show.js", "film.js", "link.js", "learn.js", "sources.js"].map((f, i) => i ? web(f).replace(/^"use strict";/, "") : web(f)).join("\n"), book: JSON.parse(py.FS.readFile("/app/book.json", { encoding: "utf8" })), unkept };
  },
  async pages({ files }) { for (const [n, data] of files) py.FS.writeFile(`/app/cpw/book/${n.padStart(3, "0")}.webp`, new Uint8Array(data)); return {}; }, // for the copy the reader can download
  async warm() { py.runPython("srv.warm()"); await save(); return {}; },
  async ask({ method, path, headers, body }) {
    const hd = py.toPy(headers || {}), by = py.toPy(new Uint8Array(body || 0)), b = by.tobytes ? by.tobytes() : by, r = call(method, path, hd, b), [data, type, status, name] = r.toJs(); r.destroy(); hd.destroy();
    if (method === "POST") await save();
    return { data: data.slice(), type, status, name };
  },
};
let line = Promise.resolve();
onmessage = ({ data: m }) => { line = line.then(async () => { try { const r = await jobs[m.job](m); postMessage({ id: m.id, r }, r.data ? [r.data.buffer] : []); } catch (e) { console.error(e); postMessage({ id: m.id, bad: String(e) }); } }); };
