"""Mise's local web app: a small HTTP server on 127.0.0.1 that serves the UI and a JSON API.

Only reachable from this computer. Every API call must carry the per-launch token embedded in the
page, so other websites open in your browser can't talk to it.
"""
import io
import json
import os
import secrets
import string
import subprocess
import sys
import threading
import time
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import core
from .core import read_json

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
TOKEN = secrets.token_urlsafe(24)
RECENT = os.path.join(core.HOME, "recent.json")
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon"}


class Job:
    """the one scan that can run at a time, and the plan it produced"""
    lock = threading.Lock()
    state = {"status": "idle"}
    plan = None
    thumbs = {}


def run_scan(root, use_ai):
    def progress(stage, done=0, total=0):
        Job.state.update(stage=stage, done=done, total=total)
    try:
        plan = core.make_plan(root, progress=progress, use_ai=use_ai)
        Job.plan, Job.thumbs = plan, {}
        remember_recent(root)
        Job.state = {"status": "ready", "root": plan["root"]}
    except core.SortError as e:
        Job.state = {"status": "error", "error": str(e)}
    except Exception as e:  # keep the app alive and say what happened
        Job.state = {"status": "error", "error": f"Scan failed: {e}"}


def public_plan(plan):
    moves = [{**{k: v for k, v in m.items() if k != "emb"}, "learnable": bool(m.get("emb"))} for m in plan["moves"]]
    return {"root": plan["root"], "created": plan["created"], "moves": moves}


def remember_recent(root):
    rec = [r for r in load_recent() if os.path.normcase(r) != os.path.normcase(root)]
    os.makedirs(core.HOME, exist_ok=True)
    with open(RECENT, "w", encoding="utf-8") as f:
        json.dump([root] + rec[:7], f)


def load_recent():
    try:
        return [r for r in read_json(RECENT) if os.path.isdir(r)]
    except (OSError, ValueError):
        return []


def loose_count(path):
    try:
        return sum(1 for e in os.scandir(path) if e.is_file() and e.name.lower() not in core.SKIP)
    except OSError:
        return None


def quick_places():
    home = os.path.expanduser("~")
    out = []
    for name in ("Downloads", "Desktop", "Documents", "Pictures"):
        for base in (home, os.path.join(home, "OneDrive")):
            p = os.path.join(base, name)
            if os.path.isdir(p):
                out.append({"name": name, "path": p, "loose": loose_count(p)})
                break
    return out


def memory_stats():
    try:
        mem = read_json(os.path.join(core.HOME, "memory.json"))
        return {"examples": len(mem["image"]) + len(mem["doc"]),
                "folders": len({x["label"] for k in mem for x in mem[k]})}
    except (OSError, ValueError, KeyError):
        return {"examples": 0, "folders": 0}


def drives():
    if os.name != "nt":
        return ["/"]
    return [f"{d}:\\" for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")]


def browse(path):
    if not path:
        return {"path": "", "parent": None, "dirs": [{"name": d, "path": d} for d in drives()]}
    path = os.path.abspath(path)
    dirs = []
    try:
        for e in sorted(os.scandir(path), key=lambda e: e.name.lower()):
            if e.is_dir() and not e.name.startswith((".", "$")) and e.name.lower() not in ("system volume information",):
                dirs.append({"name": e.name, "path": e.path})
    except OSError as err:
        return {"path": path, "parent": os.path.dirname(path), "dirs": [], "error": str(err)}
    parent = os.path.dirname(path)
    return {"path": path, "parent": parent if parent != path else "", "dirs": dirs, "loose": loose_count(path)}


def thumbnail(i):
    if i in Job.thumbs:
        return Job.thumbs[i]
    m = Job.plan["moves"][i]
    data = None
    try:
        from PIL import Image
        try:
            import pillow_heif
            pillow_heif.register_heif_opener()
        except ImportError:
            pass
        with Image.open(os.path.join(Job.plan["root"], m["src"])) as src:
            src.seek(0)
            src.thumbnail((320, 320))
            im = src.copy()
        if im.mode in ("RGBA", "LA", "P"):
            bg = Image.new("RGB", im.size, (255, 255, 255))
            im = im.convert("RGBA")
            bg.paste(im, mask=im.split()[-1])
            im = bg
        buf = io.BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=82)
        data = buf.getvalue()
    except Exception:
        data = None
    Job.thumbs[i] = data
    return data


class Handler(BaseHTTPRequestHandler):
    server_version = "Mise"

    def log_message(self, *a):
        pass

    def send_json(self, obj, status=200):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def fail(self, msg, status=400):
        self.send_json({"error": msg}, status)

    def authorised(self):
        host = self.headers.get("Host", "")
        return self.headers.get("X-Mise-Token") == TOKEN and host.split(":")[0] in ("127.0.0.1", "localhost")

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if not u.path.startswith("/api/"):
            return self.static(u.path)
        if u.path == "/api/thumb":           # <img> tags can't send headers: token goes in the query
            if q.get("t") != TOKEN or Job.plan is None:
                return self.fail("not allowed", 403)
            try:
                data = thumbnail(int(q.get("i", -1)))
            except (ValueError, IndexError):
                data = None
            if not data:
                self.send_response(HTTPStatus.NO_CONTENT)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "private, max-age=3600")
            self.end_headers()
            self.wfile.write(data)
            return
        if not self.authorised():
            return self.fail("not allowed", 403)
        if u.path == "/api/home":
            return self.send_json({"places": quick_places(), "recent": load_recent(), "memory": memory_stats(),
                                   "history": [summary(r) for r in core.history()[:12]]})
        if u.path == "/api/browse":
            return self.send_json(browse(q.get("path", "")))
        if u.path == "/api/status":
            out = dict(Job.state)
            if out.get("status") == "ready" and Job.plan:
                out["plan"] = public_plan(Job.plan)
            return self.send_json(out)
        self.fail("unknown endpoint", 404)

    def do_POST(self):
        if not self.authorised():
            return self.fail("not allowed", 403)
        try:
            data = self.body()
        except ValueError:
            return self.fail("bad request")
        path = urlparse(self.path).path
        if path == "/api/scan":
            root = os.path.abspath(str(data.get("root", "")).strip().strip('"'))
            if not os.path.isdir(root):
                return self.fail("That folder doesn't exist. Check the path or pick one with Browse.")
            with Job.lock:
                if Job.state.get("status") == "scanning":
                    return self.fail("A scan is already running.")
                Job.state = {"status": "scanning", "root": root, "stage": "Starting", "done": 0, "total": 0}
            threading.Thread(target=run_scan, args=(root, bool(data.get("ai", True))), daemon=True).start()
            return self.send_json({"ok": True})
        if path == "/api/apply":
            if Job.plan is None:
                return self.fail("Scan a folder first.")
            edits = {int(e["id"]): e for e in data.get("moves", [])}
            moves = []
            for m in Job.plan["moves"]:
                e = edits.get(m["id"], {})
                m2 = dict(m)
                if "dest" in e:
                    m2["dest"] = str(e["dest"])
                m2["skip"] = bool(e.get("skip", False))
                moves.append(m2)
            try:
                record = core.apply(Job.plan["root"], moves)
            except core.SortError as e:
                return self.fail(str(e), 409)
            learned = 0
            try:
                learned = core.learn_from(moves)
            except Exception:
                pass
            Job.plan, Job.state = None, {"status": "idle"}
            return self.send_json({"ok": True, "run": summary(record), "learned": learned})
        if path == "/api/undo":
            try:
                res = core.undo(str(data.get("id", "")))
            except core.SortError as e:
                return self.fail(str(e), 409)
            return self.send_json({"ok": True, **res})
        if path == "/api/open":
            target = os.path.abspath(str(data.get("path", "")))
            if not os.path.isdir(target):
                return self.fail("That folder no longer exists.")
            if os.name == "nt":
                os.startfile(target)
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", target])
            return self.send_json({"ok": True})
        if path == "/api/reset":
            Job.plan, Job.state = None, {"status": "idle"}
            return self.send_json({"ok": True})
        self.fail("unknown endpoint", 404)

    def static(self, path):
        name = "index.html" if path in ("/", "") else path.lstrip("/")
        full = os.path.abspath(os.path.join(WEB, name))
        if os.path.commonpath([WEB, full]) != WEB or not os.path.isfile(full):
            self.send_response(404)
            self.end_headers()
            return
        with open(full, "rb") as f:
            data = f.read()
        if name == "index.html":
            data = data.replace(b"__MISE_TOKEN__", TOKEN.encode())
        self.send_response(200)
        self.send_header("Content-Type", TYPES.get(os.path.splitext(full)[1], "application/octet-stream"))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(data)


def summary(r):
    folders = sorted({d["dest"].split("/")[0] for d in r["done"]})
    return {"id": r["id"], "root": r["root"], "when": r["when"], "files": len(r["done"]), "folders": folders,
            "undone": r.get("undone", False)}


def serve(port=8765, open_browser=True):
    for p in range(port, port + 20):
        try:
            httpd = ThreadingHTTPServer(("127.0.0.1", p), Handler)
            break
        except OSError:
            continue
    else:
        sys.exit("No free port found between 8765 and 8784.")
    url = f"http://127.0.0.1:{httpd.server_port}/"
    print(f"Mise is running at {url}  (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
