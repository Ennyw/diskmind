"""DiskMind's local web app: watches your folders, scans them by itself, and serves the desk UI on 127.0.0.1.

Only reachable from this computer. Every API call must carry the per-launch token embedded in the
page, so other websites open in your browser can't talk to it.

It looks after your everyday places by itself (Desktop, Downloads, Documents, Pictures, Videos, Music),
so there's nothing to set up. "Keep it tidy" (off by default) puts away new files DiskMind is sure about once
they've settled; files that were already there wait for "Tidy everything". Files it isn't sure about are
left for you. Every run is in History and can be undone.
"""
import io
import json
import os
import re
import secrets
import string
import subprocess
import sys
import threading
import time
import webbrowser
from collections import deque
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import apps, core, find, sky, space
from .core import read_json
from .eta import Eta, words

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
TOKEN = secrets.token_urlsafe(24)
CONFIG = os.path.join(core.HOME, "config.json")
WINDOWS = os.name == "nt"        # Space and Apps are about Windows' own folders, Recycle Bin and uninstallers
WATCH_EVERY = 10          # seconds between checks for new files
REINDEX = 30 * 60         # Find looks through the drawers again this often: files get saved straight into them too
SETTLE = 8                # a folder must be quiet this long before it's rescanned
AUTO_MIN_AGE = 45         # autopilot never moves a file younger than this (it may still be in use)
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".jpg_small", ".jfif", ".webp", ".gif", ".bmp", ".heic", ".heif", ".avif", ".tif", ".tiff", ".psd"}
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon"}


# ---------------------------------------------------------------- settings
config_lock = threading.RLock()       # held from reading the settings to saving them, so no two changes undo each other


def load_config():
    with config_lock:
        try:
            cfg = read_json(CONFIG)
        except FileNotFoundError:
            return {}
        except ValueError:                # damaged: start again, but keep the old file to look at
            try:
                os.replace(CONFIG, CONFIG + ".damaged")
            except OSError:
                pass
            return {}
        return cfg if isinstance(cfg, dict) else {}


def save_config(cfg):
    with config_lock:
        core.write_json(CONFIG, cfg, indent=1)


def norm(p):
    return os.path.normcase(os.path.abspath(p))


PLACES = ("Downloads", "Desktop", "Documents", "Pictures", "Videos", "Music")
FOLDER_IDS = {"Downloads": "374DE290-123F-4565-9164-39C4925E467B", "Desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",
              "Documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7", "Pictures": "33E28130-4E1E-4676-835A-98395C3BC3BB",
              "Videos": "18989B1D-99B5-455B-841C-AB7C74E4DDFC", "Music": "4BD8D571-6D19-48D3-BE97-422220080E43"}
MEDIA = ("Pictures", "Videos", "Music")      # places that are already one kind of file


def windows_folder(name):
    """where Windows really keeps a user folder: OneDrive backup and moved folders included"""
    if os.name != "nt":
        return None
    try:
        import ctypes
        import uuid
        from ctypes import wintypes
        guid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(FOLDER_IDS[name]).bytes_le)
        out = ctypes.c_wchar_p()
        shell32 = ctypes.windll.shell32
        shell32.SHGetKnownFolderPath.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(ctypes.c_wchar_p)]
        if shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out)) != 0:
            return None
        path = out.value
        ctypes.windll.ole32.CoTaskMemFree(out)
        return path if path and os.path.isdir(path) else None
    except Exception:
        return None


def legacy_place(name):
    """how DiskMind 1.0.0 found a folder: the home copy first, even when Windows uses the OneDrive one"""
    home = os.path.expanduser("~")
    for base in (home, os.path.join(home, "OneDrive")):
        p = os.path.join(base, name)
        if os.path.isdir(p):
            return p
    return None


def unix_folder(name):
    """macOS calls Videos "Movies"; Linux desktops keep the real places, often in another language, in a settings file"""
    home = os.path.expanduser("~")
    if sys.platform == "darwin":
        p = os.path.join(home, "Movies" if name == "Videos" else name)
        return p if os.path.isdir(p) else None
    if os.name == "nt":
        return None
    try:
        conf = os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")
        with open(os.path.join(conf, "user-dirs.dirs"), encoding="utf-8") as f:
            m = re.search(rf'^\s*XDG_{name.upper().rstrip("S") if name == "Downloads" else name.upper()}_DIR="(.*)"', f.read(), re.M)
    except (OSError, ValueError):
        return None
    p = os.path.normpath(m.group(1).replace("$HOME", home)) if m else ""
    return p if os.path.isdir(p) and norm(p) != norm(home) else None        # a place you turned off points at home


def place(name):
    return windows_folder(name) or unix_folder(name) or legacy_place(name)


def show(path, select=False):
    """open path in its usual app or, with select, show it in the file manager"""
    if os.name == "nt":
        subprocess.Popen(["explorer", "/select,", path]) if select else os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", *(["-R"] if select else []), path])
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path) if select else path])


def known_places():
    out = []
    for name in PLACES:
        p = place(name)
        if p and norm(p) not in {norm(x) for x in out}:
            out.append(p)
    return out


def place_kind(path):
    """'Pictures', 'Videos' or 'Music' when path is that Windows folder, else None"""
    for name in MEDIA:
        p = place(name)
        if p and norm(p) == norm(path):
            return name
    return None


def watched():
    with config_lock:
        return _watched()


def _watched():
    cfg = load_config()
    if "watch" not in cfg:              # first run: every everyday place, nothing to set up
        cfg.update(watch=[p for p in known_places() if not core.protected(p)], places=2)
        save_config(cfg)
    elif cfg.get("places") != 2:        # from 1.2 DiskMind looks after every everyday place you haven't turned off
        skipped = {norm(p) for p in cfg.get("skipped", [])}
        have = {norm(p) for p in cfg["watch"]}
        cfg["watch"] += [p for p in known_places() if norm(p) not in have and norm(p) not in skipped and not core.protected(p)]
        cfg.pop("autopilot", None)      # per-folder Autopilot became one "Keep it tidy" switch, which starts off:
        cfg["keep_tidy"] = {"on": False, "since": 0}    # it now reaches more places, so you turn it on yourself
        cfg["places"] = 2
        save_config(cfg)
    # 1.0.0 picked the empty home Desktop over the real OneDrive one: move it over
    fixed = {}
    for name in PLACES:
        old, real = legacy_place(name), place(name)
        if old and real and norm(old) != norm(real):
            fixed[norm(old)] = real
    if any(norm(p) in fixed for p in cfg["watch"] + cfg.get("autopilot", [])):
        swap = lambda ps: list(dict.fromkeys(fixed.get(norm(p), p) for p in ps))
        cfg["watch"] = swap(cfg["watch"])
        if "autopilot" in cfg:
            cfg["autopilot"] = swap(cfg["autopilot"])
        save_config(cfg)
    return [p for p in cfg["watch"] if os.path.isdir(p)]


def keep_tidy():
    """(on, since): new files that arrive after 'since' are put away by themselves"""
    k = load_config().get("keep_tidy") or {}
    return bool(k.get("on")), float(k.get("since") or 0)


def autopilot_on(path):
    return keep_tidy()[0]          # one switch for every place


# ---------------------------------------------------------------- the desk: one entry per watched folder
class Desk:
    lock = threading.RLock()
    apply_lock = threading.Lock()
    folders = {}            # norm(path) -> dict
    queue = deque()
    wake = threading.Condition()
    events = []             # autopilot runs, newest last
    thumbs = {}


def folder(path):
    k = norm(path)
    with Desk.lock:
        if k not in Desk.folders:
            Desk.folders[k] = {"path": os.path.abspath(path), "name": os.path.basename(os.path.abspath(path)) or path,
                               "status": "waiting", "plan": None, "sig": None, "scanned": None}
        return Desk.folders[k]


def signature(path):
    try:
        return frozenset((e.name, e.stat().st_size, int(e.stat().st_mtime)) for e in core.loose_files(path))
    except OSError:
        return frozenset()


def enqueue(path, front=False):
    with Desk.wake:
        k = norm(path)
        queued = [p for p in Desk.queue if norm(p) == k]
        if queued and front:
            Desk.queue.remove(queued[0])
            queued = []
        if not queued:
            (Desk.queue.appendleft if front else Desk.queue.append)(path)
        f = folder(path)
        if f["status"] != "scanning" and f["plan"] is None:
            f["status"] = "queued"
        Desk.wake.notify()


def worker():
    while True:
        with Desk.wake:
            while not Desk.queue:
                Desk.wake.wait()
            path = Desk.queue.popleft()
        if not os.path.isdir(path):
            continue
        f = folder(path)

        clock = Eta(load_config().get("speeds"))

        def progress(stage, done=0, total=0, work=None):
            clock.update(stage, done, total, work)
            f.update(stage=stage, done=done, total=total)
        f.update(status="scanning", stage="Starting", done=0, total=0, error=None, clock=clock)
        f["sig"] = signature(path)
        try:
            plan = core.make_plan(path, progress=progress, use_ai=True, place_kind=place_kind(path))
            clock.update("Done")
            try:
                with config_lock:
                    cfg = load_config()
                    cfg["speeds"] = clock.learned()
                    save_config(cfg)
            except OSError:
                pass                          # only the time estimate: never worth losing the scan over
            with Desk.lock:
                f.update(plan=plan, status="ready" if plan["moves"] else "clean", scanned=time.time())
            if autopilot_on(path) and plan["moves"]:
                auto_put_away(f)
        except Exception as e:            # keep watching other folders; say what happened
            f.update(status="error", error=str(e))


def auto_put_away(f):
    now = time.time()
    on, since = keep_tidy()
    since = since if on else 0                   # only files that arrived after "Keep it tidy" was switched on
    stuck = f.setdefault("stuck", set())          # files Autopilot couldn't move; tried again once they change
    undone = core.put_back(f["path"])            # you undid moving these, so they stay where you put them
    moves = [dict(m, skip=bool(m.get("unsure")) or m.get("arrived", now) <= undone.get(m["src"], 0) or now - m["mtime"] < AUTO_MIN_AGE or m.get("arrived", now) < since
                  or (m["src"], m["size"], m["mtime"]) in stuck)
             for m in f["plan"]["moves"]]
    young = [m["mtime"] for m in moves if not m.get("unsure") and m["skip"]]
    f["retry_at"] = min(young) + AUTO_MIN_AGE + 1 if young else None     # come back once they've settled
    if all(m["skip"] for m in moves):
        return
    try:
        with Desk.apply_lock:
            record = core.apply(f["path"], moves, auto=True, best_effort=True)
    except core.SortError as e:
        stuck.update((m["src"], m["size"], m["mtime"]) for m in moves if not m["skip"])
        f["error"] = f"Autopilot left files where they were: {e}"
        return
    bad = {x["src"] for x in record.get("failed", [])}
    stuck.update((m["src"], m["size"], m["mtime"]) for m in moves if m["src"] in bad)
    f["error"] = f"Autopilot left {len(bad)} file{'s' if len(bad) != 1 else ''} where {'they were' if len(bad) != 1 else 'it was'} (open in another program?)" if bad else None
    Desk.events.append({"id": record["id"], "auto": True, "root": f["path"], "name": f["name"],
                        "files": len(record["done"]), "when": time.time()})
    del Desk.events[:-20]
    with Desk.lock:
        f.update(plan=None, status="queued")
    enqueue(f["path"], front=True)        # show what's left


def watcher():
    while True:
        try:
            for path in watched():
                f = folder(path)
                if f["status"] in ("scanning", "queued"):
                    continue
                sig = signature(path)
                retry = f.get("retry_at") and time.time() >= f["retry_at"] and autopilot_on(path)
                if retry:
                    f["retry_at"] = None
                    enqueue(path)
                elif sig != f["sig"] or (f["plan"] is None and f["status"] not in ("clean", "error")):
                    newest = max((m for _, _, m in sig), default=0)
                    if time.time() - newest >= SETTLE:
                        enqueue(path)
        except Exception:
            pass
        time.sleep(WATCH_EVERY)


def summary(f):
    out = {k: f.get(k) for k in ("path", "name", "status", "stage", "done", "total", "error", "scanned")}
    out["autopilot"] = autopilot_on(f["path"])
    clock = f.get("clock")
    out["left"] = None
    if f.get("status") == "scanning" and clock and time.monotonic() - clock.began >= 2:
        out["left"] = words(clock.left())       # only once a scan has run a moment: quick ones never flash it
    plan = f["plan"]
    if plan:
        ms = plan["moves"]
        dups = [m for m in ms if m["dest"].startswith(core.DUPLICATES)]
        sure = [m for m in ms if not m.get("unsure")]
        pile = sorted(ms, key=lambda m: (os.path.splitext(m["src"])[1].lower() not in IMAGE_EXT, -m["mtime"]))[:9]
        out.update(loose=len(ms), sure=len(sure), unsure=len(ms) - len(sure), dups=len(dups),
                   dup_bytes=sum(m["size"] for m in dups),
                   drawers=len({m["dest"].split("/")[0] for m in ms}),
                   pile=[{"src": m["src"], "mtime": m["mtime"], "ext": os.path.splitext(m["src"])[1][1:].upper() or "FILE",
                          "img": os.path.splitext(m["src"])[1].lower() in IMAGE_EXT} for m in pile],
                   created=plan["created"])
    return out


def public_plan(plan):
    moves = [{**{k: v for k, v in m.items() if k != "emb"}, "learnable": bool(m.get("emb"))} for m in plan["moves"]]
    return {"root": plan["root"], "created": plan["created"], "moves": moves}


def run_summary(r):
    return {"id": r["id"], "root": r["root"], "name": os.path.basename(r["root"]), "when": r["when"],
            "files": len(r["done"]), "folders": sorted({d["dest"].split("/")[0] for d in r["done"]}),
            "undone": r.get("undone", False), "auto": r.get("auto", False)}


def memory_stats():
    try:
        mem = read_json(os.path.join(core.HOME, "memory.json"))
        return {"examples": len(mem["image"]) + len(mem["doc"]),
                "folders": len({x["label"] for k in mem for x in mem[k]})}
    except (OSError, ValueError, KeyError):
        return {"examples": 0, "folders": 0}


def found_folders(paths):
    """messy folders the last Space scan noticed, that DiskMind isn't already looking after"""
    cfg = load_config()
    mine = [norm(p) for p in paths]
    skipped = {norm(p) for p in cfg.get("skipped", [])}
    out = []
    for f in space.Scan.found:
        n = norm(f["path"])
        if n in skipped or any(n == m or n.startswith(m + os.sep) or m.startswith(n + os.sep) for m in mine):
            continue
        if os.path.isdir(f["path"]):
            out.append(f)
    return out[:8]


_find_due = threading.Event()


def find_soon():
    _find_due.set()


def finder():
    """keep Find's index current: after the first scans, then whenever something changes"""
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.kernel32.SetThreadPriority(ctypes.windll.kernel32.GetCurrentThread(), -2)
        except Exception:
            pass
    last = None
    while True:
        asked = _find_due.wait(90)
        _find_due.clear()
        try:
            paths = watched()
            if any(Desk.folders.get(norm(p), {}).get("status") in ("scanning", "queued", None) for p in paths) and last is None:
                time.sleep(5)
                _find_due.set()
                continue
            sig = [(p, signature(p)) for p in paths]
            if sig != last or asked or time.time() - find.Index.built > REINDEX:
                find.build(paths)
                last = sig
            while find.read_pictures() and not _find_due.is_set():      # a few at a time, giving way to new files
                time.sleep(0.2)
                if any(f["status"] == "scanning" for f in list(Desk.folders.values())):
                    time.sleep(5)
        except Exception:
            pass


def spacer():
    """look through every drive once a day, quietly, after the everyday places have had their turn"""
    fresh = space.load()
    while True:
        if not fresh:
            time.sleep(20)
            space.scan()
        time.sleep(3600)
        fresh = space.Scan.finished and time.time() - space.Scan.finished < space.FRESH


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
            if e.is_dir() and not e.name.startswith((".", "$")) and e.name.lower() != "system volume information":
                dirs.append({"name": e.name, "path": e.path})
    except OSError as err:
        return {"path": path, "parent": os.path.dirname(path), "dirs": [], "error": str(err)}
    parent = os.path.dirname(path)
    return {"path": path, "parent": parent if parent != path else "", "dirs": dirs, "loose": len(signature(path))}


def thumbnail(root, src):
    f = Desk.folders.get(norm(root))
    plan = f["plan"] if f else None
    m = next((m for m in plan["moves"] if m["src"] == src), None) if plan else None
    if not m or m.get("cloud"):               # don't download a cloud-only file for a thumbnail
        return None
    key = (norm(root), src, m["size"], m["mtime"])
    if key in Desk.thumbs:
        return Desk.thumbs[key]
    try:
        data = make_thumb(os.path.join(f["path"], src))
    except Exception:
        data = None
    if len(Desk.thumbs) > 2000:
        Desk.thumbs.clear()
    Desk.thumbs[key] = data
    return data


def make_thumb(path):
    from PIL import Image
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except ImportError:
        pass
    with Image.open(path, formats=core.picture_formats()) as src:
        src.seek(0)
        src.thumbnail((360, 360))
        im = src.copy()
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        im = bg
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "JPEG", quality=82)
    return buf.getvalue()


def found_file(path):
    """the Find entry for path: only files Find shows can be previewed or opened"""
    n = os.path.normcase(os.path.abspath(path)) if path else ""
    return next((f for f in find.Index.files if os.path.normcase(f["path"]) == n), None)


def sure_moves(plan):
    return [dict(m, skip=bool(m.get("unsure"))) for m in plan["moves"]]


def edited_moves(plan, edits):
    """(moves, left): the plan with what you chose on screen, matched by file. The folder may have been scanned again
    since the screen was drawn, so a file you didn't see, or one that changed since, stays where it is; left
    is how many files you did choose to move that were passed over for that."""
    seen = {str(e.get("src")): e for e in edits or []}
    out, matched = [], set()
    for m in plan["moves"]:
        e = seen.get(m["src"])
        same = e is not None and e.get("size") == m["size"] and e.get("mtime") == m["mtime"]
        m2 = dict(m, skip=not same or bool(e.get("skip")))
        if same:
            matched.add(m["src"])
            m2["dest"] = str(e.get("dest") or m["dest"])
        out.append(m2)
    return out, sum(1 for k, e in seen.items() if k not in matched and not e.get("skip"))


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "DiskMind"

    def log_message(self, *a):
        pass

    def send_json(self, obj, status=200):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def fail(self, msg, status=400):
        self.send_json({"error": msg}, status)

    def local(self):
        """asked for by this computer's own name for itself. A website can point its own name at 127.0.0.1 and
        have your browser fetch from here; it would then read the page, and the token in it, as its own."""
        return self.headers.get("Host", "").rsplit(":", 1)[0].lower() in ("127.0.0.1", "localhost")

    def authorised(self):
        return self.local() and secrets.compare_digest(self.headers.get("X-DiskMind-Token", "").encode(), TOKEN.encode())

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not 0 <= n <= 64 << 20:
            raise ValueError("too big")
        data = json.loads(self.rfile.read(n) or b"{}") if n else {}
        if not isinstance(data, dict):
            raise ValueError("not an object")
        return data

    def do_GET(self):
        self.answer(self.get)

    def do_POST(self):
        self.answer(self.post)

    def answer(self, handle):
        """whatever goes wrong, the window gets a reason rather than a dropped connection"""
        try:
            handle()
        except ConnectionError:              # the window closed or moved on
            pass
        except Exception as e:
            try:
                self.fail(f"Something went wrong: {e}", 500)
            except OSError:
                pass

    def get(self):
        if not self.local():
            return self.fail("not allowed", 403)
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if not u.path.startswith("/api/"):
            return self.static(u.path)
        if u.path == "/api/thumb":           # <img> tags can't send headers: the token goes in the query
            if q.get("t") != TOKEN:
                return self.fail("not allowed", 403)
            try:
                if "file" in q:
                    f = found_file(q["file"])
                    data = make_thumb(f["path"]) if f and f["kind"] == "Images" and not f["cloud"] else None
                else:
                    data = thumbnail(q.get("root", ""), q.get("src", ""))
            except Exception:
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
        if u.path == "/api/desk":
            paths = watched()
            since = float(q.get("since", 0) or 0)
            with Desk.lock:
                folders = [summary(folder(p)) for p in paths]
            mine = {norm(x) for x in paths}
            no_ai = next((f["plan"]["no_ai"] for f in Desk.folders.values() if f["plan"] and f["plan"].get("no_ai")), None)
            places = [{"name": os.path.basename(p), "path": p} for p in known_places() if norm(p) not in mine]
            return self.send_json({"folders": folders, "places": places, "memory": memory_stats(), "keep_tidy": keep_tidy()[0],
                                   "found": found_folders(paths), "no_ai": no_ai,
                                   "events": [e for e in Desk.events if e["when"] > since], "now": time.time(),
                                   "busy": any(f["status"] in ("scanning", "queued") for f in folders)})
        if u.path == "/api/plan":
            f = Desk.folders.get(norm(q.get("root", "")))
            if not f or not f["plan"]:
                return self.fail("DiskMind hasn't looked at that folder yet.", 404)
            return self.send_json(public_plan(f["plan"]))
        if u.path == "/api/history":
            return self.send_json({"runs": [run_summary(r) for r in core.history()[:30]]})
        if u.path == "/api/browse":
            return self.send_json(browse(q.get("path", "")))
        if not WINDOWS and u.path in ("/api/space", "/api/apps", "/api/deletable"):
            return self.fail("Space and Apps are only on Windows.", 404)
        if u.path == "/api/space":
            st = space.status()
            path = q.get("path") or (st["drives"][0]["path"] if st["drives"] else "")
            top = [{"path": p, "name": os.path.basename(p), "size": s, "why": space.deletable(p)}
                   for s, p in space.Scan.top[:25] if os.path.exists(p)]
            return self.send_json({**st, "node": space.node(path) if path else None, "top": top})
        if u.path == "/api/apps":
            out = []
            for a in apps.installed():
                a = {k: v for k, v in a.items() if k != "cmd"}
                if not a["size"] and a["location"]:
                    n = space.node(a["location"])
                    a["size"], a["measured"] = (n["size"], True) if n else (None, False)
                out.append(a)
            out.sort(key=lambda a: (-(a["size"] or 0), a["name"].lower()))
            return self.send_json({"apps": out})
        if u.path == "/api/deletable":
            p = q.get("path", "")
            return self.send_json({"why": space.deletable(os.path.abspath(p)) if p else "DiskMind couldn't find that."})
        if u.path == "/api/find":
            return self.send_json({"results": find.search(q.get("q", "")), **find.status()})
        if u.path == "/api/sky":
            return self.send_json(sky.state())
        self.fail("unknown endpoint", 404)

    def post(self):
        if not self.authorised():
            return self.fail("not allowed", 403)
        try:
            data = self.body()
        except ValueError:
            return self.fail("bad request")
        path = urlparse(self.path).path
        raw = str(data.get("root") or "").strip().strip('"')
        root = os.path.abspath(raw) if raw else ""

        if not WINDOWS and path in ("/api/space/scan", "/api/recycle", "/api/uninstall", "/api/store-apps"):
            return self.fail("Space and Apps are only on Windows.", 404)
        if path == "/api/watch":
            if not os.path.isdir(root):
                return self.fail("That folder doesn't exist. Check the path or pick one with Browse.")
            why = core.protected(root)
            if why and data.get("on", True):
                return self.fail(why)
            on = bool(data.get("on", True))
            with config_lock:
                watched()
                cfg = load_config()
                cur = [p for p in cfg.get("watch", []) if norm(p) != norm(root)]
                skipped = [p for p in cfg.get("skipped", []) if norm(p) != norm(root)]
                if on:
                    cur.append(root)
                elif norm(root) in {norm(p) for p in known_places()}:
                    skipped.append(root)             # an everyday place you turned off stays off
                cfg.update(watch=cur, skipped=skipped)
                save_config(cfg)
            if on:
                enqueue(root, front=True)
            else:
                Desk.folders.pop(norm(root), None)
                find_soon()                          # and Find forgets what was in it
            return self.send_json({"ok": True, "root": root})
        if path == "/api/autopilot":           # "Keep it tidy": one switch for every place, new files only
            with config_lock:
                cfg = load_config()
                cfg["keep_tidy"] = {"on": bool(data.get("on")), "since": time.time()}
                cfg.pop("autopilot", None)
                save_config(cfg)
            return self.send_json({"ok": True})
        if path == "/api/scan":
            if not os.path.isdir(root):
                return self.fail("That folder doesn't exist.")
            enqueue(root, front=True)
            return self.send_json({"ok": True})
        if path == "/api/apply":
            f = Desk.folders.get(norm(root))
            if not f or not f["plan"]:
                return self.fail("DiskMind hasn't looked at that folder yet.")
            moves, left = edited_moves(f["plan"], data.get("moves"))
            if left and all(m["skip"] for m in moves):
                enqueue(f["path"], front=True)
                return self.fail("Those files changed or moved since you opened this. Have another look.", 409)
            try:
                with Desk.apply_lock:
                    record = core.apply(f["path"], moves)
            except core.SortError as e:
                enqueue(f["path"], front=True)
                return self.fail(str(e), 409)
            learned = 0
            try:
                learned = core.learn_from(moves)
            except Exception:
                pass
            with Desk.lock:
                f.update(plan=None, status="queued")
            enqueue(f["path"], front=True)
            return self.send_json({"ok": True, "run": run_summary(record), "learned": learned, "left": left})
        if path == "/api/apply-all":
            runs, errors = [], []
            for p in watched():
                f = Desk.folders.get(norm(p))
                if not f or not f["plan"] or all(m.get("unsure") for m in f["plan"]["moves"]):
                    continue
                try:
                    with Desk.apply_lock:
                        record = core.apply(f["path"], sure_moves(f["plan"]))
                    runs.append(run_summary(record))
                    with Desk.lock:
                        f.update(plan=None, status="queued")
                except core.SortError as e:
                    errors.append(f"{f['name']}: {e}")
                enqueue(f["path"], front=True)
            return self.send_json({"ok": True, "runs": runs, "errors": errors})
        if path == "/api/undo":
            try:
                with Desk.apply_lock:
                    res = core.undo(str(data.get("id", "")))
            except core.SortError as e:
                return self.fail(str(e), 409)
            if norm(res["root"]) in Desk.folders:
                enqueue(res["root"], front=True)
            return self.send_json({"ok": True, **res})
        if path == "/api/space/scan":
            return self.send_json({"ok": True, "started": space.scan()})
        if path == "/api/recycle":
            try:
                freed = space.recycle(root)
            except (core.SortError, OSError) as e:
                return self.fail(str(e), 409)
            find_soon()
            return self.send_json({"ok": True, "freed": freed})
        if path == "/api/uninstall":
            try:
                app = apps.uninstall(str(data.get("id", "")))
            except (LookupError, OSError) as e:
                return self.fail(str(e), 409)
            return self.send_json({"ok": True, "name": app["name"]})
        if path == "/api/store-apps":
            apps.open_store_apps()
            return self.send_json({"ok": True})
        if path == "/api/open-file":                # open a file Find showed, in its usual app
            f = found_file(root)
            if not f or f["kind"] not in find.OPENS or not os.path.isfile(f["path"]):
                return self.fail("DiskMind only opens documents, pictures, videos and music. Use Show in folder instead.")
            show(f["path"])
            return self.send_json({"ok": True})
        if path == "/api/reveal":                   # show a file in Explorer, selected
            if not os.path.exists(root):
                return self.fail("That isn't there any more.")
            show(root, select=True)
            return self.send_json({"ok": True})
        if path == "/api/open":
            if not os.path.isdir(root):
                return self.fail("That folder no longer exists.")
            show(root)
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
            data = data.replace(b"__DISKMIND_TOKEN__", TOKEN.encode())
            data = data.replace(b"__DISKMIND_SYSTEM__", b"windows" if WINDOWS else b"other")
        self.send_response(200)
        self.send_header("Content-Type", TYPES.get(os.path.splitext(full)[1], "application/octet-stream"))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; "
                         "object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(data)


def serve(port=8765, open_browser=True, app=True):
    from . import window
    if open_browser:
        url = window.already_running()
        if url:                                   # one DiskMind at a time: show the one that's running
            window.open_window(url) if app else webbrowser.open(url)
            print(f"DiskMind is already running at {url}")
            return
    for p in range(port, port + 20):
        try:
            httpd = ThreadingHTTPServer(("127.0.0.1", p), Handler)
            break
        except OSError:
            continue
    else:
        sys.exit("No free port found between 8765 and 8784.")
    threading.Thread(target=worker, daemon=True, name="diskmind-worker").start()
    threading.Thread(target=watcher, daemon=True, name="diskmind-watcher").start()
    threading.Thread(target=finder, daemon=True, name="diskmind-find").start()
    if WINDOWS:
        threading.Thread(target=spacer, daemon=True, name="diskmind-space").start()
    find_soon()
    url = f"http://127.0.0.1:{httpd.server_port}/"
    window.mark_running(httpd.server_port)
    print(f"DiskMind is running at {url}  (close its window or press Ctrl+C to stop)")
    if open_browser and app:
        window.watch_window(window.open_window(url), lambda: threading.Thread(target=httpd.shutdown, daemon=True).start())
    elif open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        window.mark_stopped()
        httpd.server_close()
