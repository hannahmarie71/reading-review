"""The server that holds the shared master. Anyone may read it; only people with a password of their own may change it.

    python -m cpw.host FOLDER serve [--port 8780] [--allow https://address-of-the-private-link]
    python -m cpw.host FOLDER serve --site PAGES --password-file FILE [--listen 0.0.0.0]
                                              also serves the pages (a copy of the public repository) as an open site:
                                              everyone gets in without the password, which only Admin asks for
    python -m cpw.host FOLDER add NAME        gives NAME a password, shown once
    python -m cpw.host FOLDER add NAME --password-file FILE   NAME signs in with the password in FILE (capitals, spaces and signs do not matter)
    python -m cpw.host FOLDER off NAME        NAME can no longer change anything
    python -m cpw.host FOLDER people
    python -m cpw.host FOLDER history [N]
    python -m cpw.host FOLDER take-back N     undoes change number N, as a new change
    python -m cpw.host FOLDER restored        after putting back an older copy: tells every workbench to compare everything again

Listens on this computer only. A web server in front of it (Caddy, Cloudflare) gives it its address and https.
Every change is kept with who made it and what was there before, so nothing is ever lost.
"""
import argparse, datetime, hashlib, json, re, secrets, shutil, sqlite3, sys, threading, time, traceback, urllib.parse
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from .merge import merge

PLACES = [f"Variant {i}" for i in range(1, 51)]
KEY = re.compile(r"(word|picture):[^\x00-\x1f]{1,120}|title:D-[0-9A-Za-z_-]{1,60}")
LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"
PRIVATE = ("Notes", "Source file", "Page / row")  # of a picture: names the reader's own pages; not shown to visitors
LIMIT, PICTURE = 60_000_000, 6_000_000
BLOCK = 10_000  # every person gives new words numbers of their own on every computer, so that two never meet

DDL = """
CREATE TABLE IF NOT EXISTS row(key TEXT PRIMARY KEY, value TEXT, version INT);
CREATE INDEX IF NOT EXISTS row_version ON row(version);
CREATE TABLE IF NOT EXISTS log(id INTEGER PRIMARY KEY AUTOINCREMENT, version INT, ts TEXT, who TEXT, key TEXT, was TEXT, now TEXT);
CREATE TABLE IF NOT EXISTS person(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE, hash TEXT, active INT, ts TEXT);
CREATE TABLE IF NOT EXISTS sent(id TEXT PRIMARY KEY, ts TEXT);
CREATE TABLE IF NOT EXISTS block(id INTEGER PRIMARY KEY AUTOINCREMENT, person INT, copy TEXT, UNIQUE(person,copy));
CREATE TABLE IF NOT EXISTS mark(id INTEGER PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS restore(id INTEGER PRIMARY KEY, version INT);
"""


class Refused(Exception):
    def __init__(self, text, status=400):
        super().__init__(text)
        self.status = status


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def digest(password):
    return hashlib.sha256(re.sub(r"[^a-z0-9]", "", password.lower()).encode()).hexdigest()  # the passwords are long and random, so this is enough


def pack(v):
    return None if v is None else json.dumps(v, ensure_ascii=False, sort_keys=True)


def text_map(v):
    return isinstance(v, dict) and all(isinstance(k, str) and len(k) <= 200 and (x is None or isinstance(x, (str, int, float))) and len(str(x)) <= 20_000 for k, x in v.items())


def check(key, v):
    """Refuse anything that is not a word, a picture or a passage name as the workbench makes them."""
    if not isinstance(key, str) or not KEY.fullmatch(key):
        raise Refused("That is not a word or a picture.")
    if v is None:
        return
    if key.startswith("title:"):
        t = v.get("title") if isinstance(v, dict) and set(v) == {"title"} else None
        if not (isinstance(t, str) and 0 < len(t) <= 200 and t == t.strip() and not re.search(r"[\x00-\x1f\x7f]", t)):
            raise Refused("A change could not be read.")
        return
    ok = isinstance(v, dict) and text_map(v.get("fields")) and len(v["fields"]) <= 200
    if key.startswith("word:"):
        ok = ok and set(v) == {"fields", "seq"} and isinstance(v["seq"], (int, float)) and str(v["fields"].get("Headword") or "").strip()
    else:
        ok = ok and set(v) == {"fields", "word", "at", "sha"} and (v["word"] is None or isinstance(v["word"], str)) and (v["sha"] is None or isinstance(v["sha"], str) and re.fullmatch("[0-9a-f]{64}", v["sha"])) \
            and isinstance(v["at"], list) and len(v["at"]) <= 60 and all(isinstance(p, list) and len(p) == 2 and all(isinstance(x, str) for x in p) for p in v["at"])
    if not ok:
        raise Refused("A change could not be read.")


class Master:
    def __init__(self, folder):
        self.dir = Path(folder)
        self.pictures = self.dir / "pictures"
        self.pictures.mkdir(parents=True, exist_ok=True)
        self.db, self.lock = self.dir / "master.sqlite", threading.RLock()
        with self.open() as con:
            con.executescript("PRAGMA journal_mode=WAL;" + DDL)
            con.execute("INSERT OR IGNORE INTO mark VALUES(1,?)", (secrets.token_hex(8),))

    def open(self):
        master = self

        class Con:
            def __enter__(self):
                master.lock.acquire()
                try:
                    self.con = sqlite3.connect(master.db)
                except BaseException:
                    master.lock.release()
                    raise
                self.con.row_factory = sqlite3.Row
                return self.con

            def __exit__(self, kind, *e):
                try:
                    self.con.rollback() if kind else self.con.commit()
                finally:
                    self.con.close()
                    master.lock.release()
        return Con()

    # ---------- people ----------
    def add_person(self, name, word=None):
        """A password of its own for NAME, or the one given, kept only as a digest of its letters and digits."""
        word = word or "-".join("".join(secrets.choice(LETTERS) for _ in range(4)) for _ in range(4))
        with self.open() as con:
            con.execute("INSERT INTO person(name,hash,active,ts) VALUES(?,?,1,?) ON CONFLICT(name) DO UPDATE SET hash=excluded.hash,active=1", (name, digest(word), now()))
        return word

    def off(self, name):
        with self.open() as con:
            return con.execute("UPDATE person SET active=0 WHERE name=?", (name,)).rowcount

    def person(self, password):
        with self.open() as con:
            r = con.execute("SELECT id,name FROM person WHERE active=1 AND hash=?", (digest(password or ""),)).fetchone()
        return dict(r) if r else None

    def numbers(self, person, copy):
        with self.open() as con:
            con.execute("INSERT OR IGNORE INTO block(person,copy) VALUES(?,?)", (person, copy))
            return con.execute("SELECT id FROM block WHERE person=? AND copy=?", (person, copy)).fetchone()[0] * BLOCK

    # ---------- the master ----------
    def restored(self):
        with self.open() as con:
            con.executescript(DDL)  # the copy put back may be older than this table
            con.execute("UPDATE mark SET value=?", (secrets.token_hex(8),))
            con.execute("INSERT OR REPLACE INTO restore VALUES(1,?)", (self.version(con),))  # what is changed after this was done since the copy came back

    @staticmethod
    def mark(con):
        return con.execute("SELECT value FROM mark").fetchone()[0]

    def version(self, con):
        return con.execute("SELECT coalesce(max(version),0) FROM row").fetchone()[0]

    def since(self, v, whole=True, titles=False):
        """Everything that changed after version v. whole=False: as visitors see it. titles: with the names of passages too; a page older
        than them does not ask, and could not take them in."""
        with self.open() as con:
            rows = {r["key"]: json.loads(r["value"]) if r["value"] else None for r in con.execute("SELECT key,value FROM row WHERE version>? ORDER BY version,rowid", (v,))
                    if (v or r["value"]) and (titles or not r["key"].startswith("title:"))}
            at, mark = self.version(con), self.mark(con)
            back = None if v else self.restored_at(con)
            if back is not None:  # every row as the copy that was put back had it, where it was changed since: what others did after the restore is not undone
                before = {}
                for r in con.execute("SELECT key,was FROM log WHERE version>? ORDER BY id", (back,)):
                    if titles or not r["key"].startswith("title:"):
                        before.setdefault(r["key"], json.loads(r["was"]) if r["was"] else None)
        if not whole:
            for k, r in [*rows.items(), *(before.items() if back is not None else ())]:
                if r and k.startswith("picture:"):
                    r["fields"] = {a: b for a, b in r["fields"].items() if a not in PRIVATE}
        return dict(version=at, rows=rows, mark=mark, partial=not whole, **({"before": before} if back is not None else {}))

    @staticmethod
    def restored_at(con):
        """The version the master had when an older copy was last put back, if ever."""
        if con.execute("SELECT 1 FROM sqlite_master WHERE name='restore'").fetchone():
            r = con.execute("SELECT version FROM restore WHERE id=1").fetchone()
            return r[0] if r else None

    def change(self, who, changes, first=False, sent=None, seen=None, titles=False):
        """sent: the number it was sent under; what comes twice is applied once. seen: the version the sender has; the answer tells everything since
        (titles: see `since`). changes: [{key, was, now}]. first: only if the master is still empty. -> the rows as they are afterwards"""
        for c in changes:
            if not isinstance(c, dict):
                raise Refused("A change could not be read.")
            check(c.get("key"), c.get("was"))
            check(c.get("key"), c.get("now"))
        with self.open() as con:
            v = self.version(con) + 1
            if sent:
                if con.execute("SELECT 1 FROM sent WHERE id=?", (sent,)).fetchone():
                    return self.since(seen or 0, titles=titles)
                con.execute("INSERT INTO sent VALUES(?,?)", (sent, now()))
            if first and v > 1:
                raise Refused("The master has been started already.", 409)
            before, after = {}, {}
            for c in changes:
                k = c["key"]
                r = con.execute("SELECT value FROM row WHERE key=?", (k,)).fetchone()
                before[k] = cur = json.loads(r[0]) if r and r[0] else None
                if k.startswith("word:") and c.get("was") is None and c.get("now") and cur and cur["fields"]["Headword"] != c["now"]["fields"]["Headword"]:
                    raise Refused("Another word has that number already.", 409)
                after[k] = merge(c.get("was"), c.get("now"), cur)
                self.put(con, k, after[k], v)
            self.settle(con, before, after, v)
            gone = {f"picture:{k}": x["sha"] for k, x in ((k[8:], x) for k, x in after.items() if x and k.startswith("picture:")) if x["sha"] and not self.picture(x["sha"])}
            if gone:
                raise Refused(f"{len(gone)} pictures have not arrived yet.", 409)
            for k, x in after.items():
                if x != before[k]:
                    con.execute("INSERT INTO log(version,ts,who,key,was,now) VALUES(?,?,?,?,?,?)", (v, now(), who, k, pack(before[k]), pack(x)))
            return dict(version=self.version(con), rows={**(self.since(seen, titles=titles)["rows"] if seen else {}), **after}, mark=self.mark(con), partial=False)

    @staticmethod
    def put(con, k, x, v):
        r = con.execute("SELECT value FROM row WHERE key=?", (k,)).fetchone()
        if not r and x is None or r and r[0] == pack(x):
            return
        con.execute("INSERT INTO row VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,version=excluded.version", (k, pack(x), v))

    def settle(self, con, before, after, v):
        """What only the whole can tell: no picture on a word that is gone, and one picture in each place."""
        words = {r[0][5:] for r in con.execute("SELECT key FROM row WHERE key LIKE 'word:%' AND value IS NOT NULL")}
        held, pics = {}, {r[0]: json.loads(r[1]) for r in con.execute("SELECT key,value FROM row WHERE key LIKE 'picture:%' AND value IS NOT NULL")}
        for k, p in pics.items():
            if k not in after:
                for l, c in p["at"]:
                    held[l, c] = k
        for k, p in pics.items():
            at = [q for q in p["at"] if q[0] in words]
            if k in after:
                own, at = at, []
                for l, c in own:
                    if (l, c) in held:  # somebody else gave this place away meanwhile
                        c = next((q for q in PLACES if (l, q) not in held and [l, q] not in own), None)
                    if c:
                        held[l, c] = k
                        at.append([l, c])
            word = p["word"] if p["word"] in words else at[0][0] if at else None  # a picture may be shown under another word than its own
            if at != p["at"] or word != p["word"]:
                x = dict(p, at=at, word=word)
                self.put(con, k, x, v)
                before.setdefault(k, p)
                after[k] = x

    def history(self, n=30, titles=True):
        with self.open() as con:
            return [dict(r) for r in con.execute("SELECT * FROM log WHERE ? OR key NOT LIKE 'title:%' ORDER BY id DESC LIMIT ?", (titles, n))]

    def take_back(self, n, who="the keeper"):
        with self.open() as con:
            r = con.execute("SELECT * FROM log WHERE id=?", (n,)).fetchone()
        if not r:
            raise Refused("There is no change with that number.")
        return self.change(who, [dict(key=r["key"], was=json.loads(r["now"]) if r["now"] else None, now=json.loads(r["was"]) if r["was"] else None)])

    # ---------- pictures ----------
    def picture(self, sha):
        return next((p for e in ("png", "jpeg", "gif", "webp", "bmp") if (p := self.pictures / f"{sha}.{e}").is_file()), None)

    def add_picture(self, sha, data):
        kind = "png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "jpeg" if data[:3] == b"\xff\xd8\xff" else "gif" if data[:4] == b"GIF8" else "webp" if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else "bmp" if data[:2] == b"BM" else None
        if not kind or hashlib.sha256(data).hexdigest() != sha:
            raise Refused("That picture did not arrive whole.")
        if not self.picture(sha):
            tmp = self.pictures / f"{sha}.{secrets.token_hex(4)}.part"
            tmp.write_bytes(data)
            tmp.replace(self.pictures / f"{sha}.{kind}")

    def lacking(self, shas):
        return [s for s in shas if isinstance(s, str) and re.fullmatch("[0-9a-f]{64}", s) and not self.picture(s)]

    def backup(self, keep=60):
        """A copy of the master for every day it was changed on."""
        d = self.dir / "days"
        d.mkdir(exist_ok=True)
        to, tmp = d / f"{now()[:10]}.sqlite", d / f"{secrets.token_hex(4)}.part"
        with self.open() as con:
            if to.exists():
                return
            out = sqlite3.connect(tmp)
            con.backup(out)
            out.close()
            tmp.replace(to)
        for p in sorted(d.glob("*.sqlite"))[:-keep]:
            p.unlink()


class Site:
    """The pages of the open site. Each workbench/site.json gives the key of the data.bin beside it, worked out from the password,
    so that the page opens for everyone without asking; an update of the pages (git pull) brings a new data.bin, and with it a new key."""
    KINDS = {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".mjs": "text/javascript", ".json": "application/json", ".wasm": "application/wasm",
             ".bin": "application/octet-stream", ".zip": "application/zip", ".whl": "application/zip", ".webp": "image/webp", ".png": "image/png",
             ".svg": "image/svg+xml", ".css": "text/css", ".txt": "text/plain; charset=utf-8", ".ico": "image/x-icon", ".tar": "application/x-tar"}

    def __init__(self, folder, password_file):
        self.root, self.password = Path(folder).resolve(), Path(password_file).resolve()
        self.word = re.sub(r"[^a-z0-9]", "", Path(password_file).read_text("utf-8").lower())
        if not self.word:
            raise SystemExit("The password file holds no password.")
        self.keys, self.lock = {}, threading.Lock()

    def file(self, path):
        """-> (path of the file, kind) or None. Nothing hidden (.git), nothing outside the folder, not the server's own folder and never the password."""
        parts = [x for x in urllib.parse.unquote(path).split("/") if x]
        if any(x.startswith(".") or "\\" in x for x in parts) or parts[:1] == ["server"]:
            return None
        f = self.root.joinpath(*parts)
        if f.is_dir():
            f = f / "index.html"
        try:
            f = f.resolve(strict=True)
        except OSError:
            return None
        if f == self.password or f.name.lower().startswith("password"):
            return None
        return (f, self.KINDS.get(f.suffix, "application/octet-stream")) if f.is_file() and f.is_relative_to(self.root) else None

    def key(self, folder):
        """{key, master} for the data.bin in this folder, or None."""
        parts = [x for x in urllib.parse.unquote(folder).split("/") if x]
        if any(x.startswith(".") for x in parts):
            return None
        d = self.root.joinpath(*parts, "data.bin")
        try:
            t = d.stat()
        except OSError:
            return None
        with self.lock:
            k = self.keys.get(d)
            if not k or k[0] != (t.st_mtime_ns, t.st_size):
                with open(d, "rb") as f:
                    salt = f.read(16)
                k = self.keys[d] = ((t.st_mtime_ns, t.st_size), hashlib.pbkdf2_hmac("sha256", self.word.encode(), salt, 1_000_000, 32).hex())
        return dict(key=k[1], master="/master")


def make_host(master, port=8780, allow=(), site=None, listen="127.0.0.1"):
    wrong = {}

    class Handler(BaseHTTPRequestHandler):
        protocol_version, timeout = "HTTP/1.1", 60

        def log_message(self, *a):
            pass

        def send(self, body, status=200, kind="application/json", cache="no-store"):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(status)
            for k, v in {"Content-Type": kind, "Content-Length": len(body), "Cache-Control": cache, "X-Content-Type-Options": "nosniff"}.items():
                self.send_header(k, str(v))
            self.send_header("Connection", "close")  # so that nothing left unread is ever taken for the next request
            if self.headers.get("Origin") in allow:
                self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
                self.send_header("Vary", "Origin")
                if self.command == "OPTIONS":
                    self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT")
                    self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
                    self.send_header("Access-Control-Max-Age", "86400")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def who(self, need=True):
            given = self.headers.get("Authorization") or ""
            if not given and not need:
                return None
            ip = self.headers.get("CF-Connecting-IP") or self.client_address[0]
            p = master.person(given.removeprefix("Bearer "))
            if p:  # a right password always gets in, whoever else tried from there
                wrong.pop(ip, None)
                return p
            for k in [k for k, q in wrong.items() if time.time() - q[-1] > 900] if len(wrong) > 1000 else ():
                del wrong[k]
            if len(wrong) > 20_000:
                raise Refused("Too many wrong passwords. Try again in a quarter of an hour.", 429)
            q = wrong.setdefault(ip, deque(maxlen=20))
            if len(q) == 20 and time.time() - q[0] < 900:
                raise Refused("Too many wrong passwords. Try again in a quarter of an hour.", 429)
            q.append(time.time())
            raise Refused("That password is not known here.", 401)

        def body(self, most):
            n = self.headers.get("Content-Length") or "0"
            if self.headers.get("Transfer-Encoding") or not n.isdigit():
                raise Refused("That could not be read.")
            n = int(n)
            if n > most or n < 0:
                self.close_connection = True
                raise Refused("That is too large.", 413)
            return self.rfile.read(n)

        def handle_one(self, f):
            try:
                f()
            except Refused as e:
                self.close_connection = True  # what was sent may not have been read
                self.send(dict(error=str(e)), e.status)
            except ConnectionError:
                pass
            except Exception:
                traceback.print_exc()
                self.close_connection = True
                self.send(dict(error="Something went wrong on the server."), 500)

        def do_OPTIONS(self):
            self.send(b"", 204)

        def do_GET(self):
            self.handle_one(self.get)

        do_HEAD = do_GET

        def do_POST(self):
            self.handle_one(self.post)

        def do_PUT(self):
            self.handle_one(self.put)

        def page(self, u):
            """The open site: its pages, and the key beside each data.bin."""
            if u.path == "/" and site.file("/workbench/"):
                self.send_response(302); self.send_header("Location", "/workbench/"); self.send_header("Content-Length", "0"); self.send_header("Connection", "close"); self.end_headers()
                return
            if u.path.endswith("/site.json"):
                k = site.key(u.path[:-len("site.json")])
                if k:
                    return self.send(k)
                raise Refused("Not found.", 404)
            got = site.file(u.path)
            if not got:
                raise Refused("Not found.", 404)
            f, kind = got
            n = f.stat().st_size
            self.send_response(200)
            # a file asked for with its version, or in the runtime folder named after its contents, never changes: kept for good
            fresh = "public, max-age=31536000, immutable" if u.query.startswith("v=") or re.search(r"/py-[0-9a-f]{12}/", u.path) else "no-cache"
            for k, v in {"Content-Type": kind, "Content-Length": n, "Cache-Control": fresh, "X-Content-Type-Options": "nosniff", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer", "Connection": "close"}.items():
                self.send_header(k, str(v))
            self.end_headers()
            if self.command != "HEAD":
                with open(f, "rb") as r:
                    shutil.copyfileobj(r, self.wfile, 1 << 20)

        def get(self):
            u = urllib.parse.urlsplit(self.path)
            q = dict(urllib.parse.parse_qsl(u.query))
            if site and not (u.path == "/master" or u.path.startswith("/master/")):
                return self.page(u)
            if u.path == "/master":
                p = self.who(need=False)
                since = q.get("since", "0")
                if len(since) > 18:
                    raise Refused("That could not be read.")
                return self.send(master.since(int(since) if since.isdigit() else 0, whole=bool(p), titles=q.get("titles") == "1"))
            if m := re.fullmatch(r"/master/picture/([0-9a-f]{64})", u.path):
                p = master.picture(m[1])
                if p:
                    return self.send(p.read_bytes(), 200, f"image/{p.suffix[1:]}", "public, max-age=31536000, immutable")
            if u.path == "/master/me":
                p = self.who()
                n = master.numbers(p["id"], q.get("copy", "")[:60])
                with master.open() as con:
                    return self.send(dict(name=p["name"], numbers=n, version=master.version(con)))
            if u.path == "/master/history":
                self.who()
                return self.send(master.history(200, q.get("titles") == "1"))  # an older page could not show the name of a passage
            raise Refused("Not found.", 404)

        def post(self):
            p = self.who()
            try:
                v = json.loads(self.body(LIMIT))
                assert isinstance(v, dict)
            except (ValueError, AssertionError):
                raise Refused("That could not be read.")
            if self.path == "/master/lacking":
                return self.send(dict(lacking=master.lacking(v.get("pictures") or [])))
            if self.path == "/master":
                if not isinstance(v.get("changes"), list):
                    raise Refused("That could not be read.")
                try:
                    master.backup()
                except Exception:
                    traceback.print_exc()  # a copy that fails must not cost anybody a change
                sent, seen = v.get("id"), v.get("seen")
                return self.send(master.change(p["name"], v["changes"], v.get("first") is True, sent if isinstance(sent, str) and len(sent) < 80 else None, seen if isinstance(seen, int) and 0 <= seen < 2 ** 62 else None, v.get("titles") is True))
            raise Refused("Not found.", 404)

        def put(self):
            self.who()
            m = re.fullmatch(r"/master/picture/([0-9a-f]{64})", self.path)
            if not m:
                raise Refused("Not found.", 404)
            master.add_picture(m[1], self.body(PICTURE))
            self.send(dict(ok=True))

    class Server(ThreadingHTTPServer):
        daemon_threads = True
    return Server((listen, port), Handler)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    ap.add_argument("do", choices=["serve", "add", "off", "people", "history", "take-back", "restored"])
    ap.add_argument("what", nargs="?")
    ap.add_argument("--port", type=int, default=8780)
    ap.add_argument("--password-file", help="with add: the password, from this file; with serve --site: the password that opens the pages")
    ap.add_argument("--site", help="with serve: a folder of pages to serve as an open site (a copy of the public repository)")
    ap.add_argument("--listen", default="127.0.0.1", help="with serve: the address to listen on (0.0.0.0 inside a container)")
    ap.add_argument("--allow", action="append", default=[], help="the address of a page elsewhere that may use this server")
    a = ap.parse_args()
    m = Master(a.folder)
    if a.do in ("add", "off", "take-back") and not a.what:
        sys.exit("Say who, or which change.")
    if a.do == "serve":
        if a.site and not a.password_file:
            sys.exit("With --site, give --password-file too.")
        print(f"The shared master listens on {a.listen}:{a.port}" + (f", with the pages in {a.site}" if a.site else ""), flush=True)
        make_host(m, a.port, a.allow, Site(a.site, a.password_file) if a.site else None, a.listen).serve_forever()
    elif a.do == "add":
        if a.password_file:
            word = open(a.password_file, encoding="utf-8").read().strip()
            if not re.sub(r"[^a-z0-9]", "", word.lower()):
                sys.exit("That file holds no password.")
            m.add_person(a.what, word)
            print(f"{a.what} signs in with the password in {a.password_file}.")
        else:
            print(f"Password for {a.what} (shown only now): {m.add_person(a.what)}")
    elif a.do == "restored":
        m.restored()
        print("Every workbench will compare everything again.")
    elif a.do == "off":
        print("Switched off." if m.off(a.what) else "Nobody has that name.")
    elif a.do == "people":
        with m.open() as con:
            for r in con.execute("SELECT * FROM person ORDER BY id"):
                print(r["name"], "" if r["active"] else "(off)")
    elif a.do == "history":
        for r in m.history(int(a.what or 30)):
            print(r["id"], r["ts"], r["who"], r["key"], "removed" if not r["now"] else "added" if not r["was"] else "changed")
    else:
        try:
            m.take_back(int(a.what))
            print("Taken back.")
        except (Refused, ValueError) as e:
            sys.exit(str(e))


if __name__ == "__main__":
    main()
