"""Space: what's taking up room on this PC, and moving what you choose to the Recycle Bin.

One read-only walk of every fixed drive. It only lists names and sizes; it never opens a file. While it
walks, it also notes folders where someone keeps a mix of their own files (photos, documents, downloads)
so the home screen can offer to look after them too.

Deleting only ever goes to the Recycle Bin, never straight off the disk, and Windows, program and app
folders are refused: apps go through their own uninstaller instead (see apps.py).
"""
import heapq
import os
import string
import threading
import time

from . import core

REPARSE = 0x400                   # junctions and links: followed, they'd count things twice or loop forever
HIDDEN_OR_SYSTEM = 0x2 | 0x4
KEEP = 8 * 1024 * 1024            # smaller folders and files are summed into "Smaller items"
MAX_KIDS = 80
TOP_FILES = 150
CACHE = os.path.join(core.HOME, "space.json")
FRESH = 24 * 3600                 # look again after a day
USER_KINDS = {"Images", "Documents", "Books", "Videos", "Audio", "Spreadsheets", "Presentations", "Archives", "Installers",
              "Design/Photoshop", "Design/Illustrator", "Design/Premiere", "Design/After Effects", "Design/Figma & XD", "3D"}
APP_MARKS = {"steamapps", "steamlibrary", "binaries", "thirdparty", "common7", "epic games", "riot games", "origin games",
             "xboxgames", "windowsapps", "node_modules", "site-packages", "dist-packages", ".git"}
LIBS = (".dll", ".sys", ".so", ".dylib", ".pak", ".rpf", ".vpk")
NOT_MESS = {"node_modules", "site-packages", "__pycache__", ".venv", "venv", "env", "$recycle.bin",
            "system volume information", "windows", "program files", "program files (x86)", "programdata", "appdata"}


def fixed_drives():
    if os.name != "nt":
        return ["/"]
    import ctypes
    out = []
    for d in string.ascii_uppercase:
        root = f"{d}:\\"
        if os.path.exists(root) and ctypes.windll.kernel32.GetDriveTypeW(root) == 3:     # DRIVE_FIXED
            out.append(root)
    return out


def _real(p):
    return os.path.normcase(os.path.realpath(p))


def _under(p, top):
    p, top = os.path.normcase(p).rstrip("\\/"), os.path.normcase(top).rstrip("\\/")
    return p == top or p.startswith(top + os.sep)


def system_tops():
    tops = [os.environ.get(v) for v in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "ProgramData",
                                       "APPDATA", "LOCALAPPDATA")]
    return [t for t in tops if t]


# ---------------------------------------------------------------- the walk
class Scan:
    lock = threading.Lock()
    state = "idle"                 # idle, scanning, done
    files = 0
    bytes = 0
    current = ""
    started = finished = 0.0
    drives = {}                    # root -> tree
    top = []                       # largest files: (size, path)
    found = []                     # messy folders: {"path", "name", "loose", "kinds"}
    stop = False


def _walk(path, heap, found, sys_tops, depth=0, in_app=False):
    """(node, size, count) for path. node keeps the folders and files big enough to see.
    in_app: path is inside a program's own files (a folder above it has its libraries), so it's never offered"""
    size = count = 0
    kids, files, small = [], [], 0
    kinds, loose_all = {}, 0
    try:
        with os.scandir(path) as it:
            entries = list(it)
    except OSError:
        return {"name": os.path.basename(path.rstrip("\\/")) or path, "size": 0, "count": 0, "denied": True}, 0, 0
    def lib(e):
        try:
            return e.name.lower().endswith(LIBS) and not e.stat(follow_symlinks=False).st_file_attributes & HIDDEN_OR_SYSTEM
        except (OSError, AttributeError):
            return e.name.lower().endswith(LIBS)
    in_app = in_app or os.path.basename(path).lower() in APP_MARKS or (depth > 0 and any(lib(e) for e in entries))
    for e in entries:
        if Scan.stop:
            break
        try:
            st = e.stat(follow_symlinks=False)
        except OSError:
            continue
        attrs = getattr(st, "st_file_attributes", 0)
        if attrs & REPARSE:
            continue
        if e.is_dir(follow_symlinks=False):
            node, s, c = _walk(e.path, heap, found, sys_tops, depth + 1, in_app)
            size += s
            count += c
            if s >= KEEP:
                kids.append(node)
            else:
                small += s
            continue
        n = 0 if core.cloud_only(st) else st.st_size      # cloud-only files take no room on this PC
        size += n
        count += 1
        Scan.files += 1
        Scan.bytes += n
        if n >= KEEP:
            files.append({"name": e.name, "size": n, "file": True})
            if len(heap) < TOP_FILES:
                heapq.heappush(heap, (n, e.path))
            elif n > heap[0][0]:
                heapq.heapreplace(heap, (n, e.path))
        else:
            small += n
        if not attrs & HIDDEN_OR_SYSTEM and core.loose(e.name):
            loose_all += 1
            k = core.EXT.get(os.path.splitext(e.name)[1].lower())
            if k in USER_KINDS:
                k = k.split("/")[0]
                kinds[k] = kinds.get(k, 0) + 1
    if depth < 3:
        Scan.current = path
    mine = sum(kinds.values())
    if not in_app and mine >= 12 and mine >= 0.6 * loose_all and len(kinds) >= 2 and max(kinds.values()) <= 0.85 * mine:
        found.append({"path": path, "name": os.path.basename(path.rstrip("\\/")) or path, "loose": mine,
                      "kinds": sorted(kinds, key=kinds.get, reverse=True)[:3]})
    kids.sort(key=lambda k: -k["size"])
    files.sort(key=lambda f: -f["size"])
    rest = kids[MAX_KIDS:] + files[MAX_KIDS // 2:]
    small += sum(k["size"] for k in rest)
    node = {"name": os.path.basename(path.rstrip("\\/")) or path, "size": size, "count": count,
            "dirs": kids[:MAX_KIDS], "files": files[:MAX_KIDS // 2], "small": small}
    return node, size, count


def messy_ok(path, sys_tops):
    """a found folder worth offering: somewhere people keep their own things"""
    low = os.path.normcase(path)
    parts = {x.lower() for x in low.split(os.sep)}
    if parts & NOT_MESS or any(_under(low, t) for t in sys_tops):
        return False
    if any(x.startswith(".") for x in parts):
        return False
    return core.protected(path) is None


def scan(roots=None):
    """walk every fixed drive (or roots), read-only; safe to call again: a scan already running wins"""
    with Scan.lock:
        if Scan.state == "scanning":
            return False
        Scan.state, Scan.files, Scan.bytes, Scan.started, Scan.stop = "scanning", 0, 0, time.time(), False
    threading.Thread(target=_run, args=(roots or fixed_drives(),), daemon=True, name="diskmind-space").start()
    return True


def _run(roots):
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.kernel32.SetThreadPriority(ctypes.windll.kernel32.GetCurrentThread(), -2)   # stay out of the way
        except Exception:
            pass
    heap, found, trees = [], [], {}
    tops = system_tops()
    try:
        for r in roots:
            node, size, count = _walk(r, heap, found, tops)
            node["name"] = r.rstrip("\\/") or r
            trees[r] = node
        found = [f for f in found if messy_ok(f["path"], tops)]
        found.sort(key=lambda f: -f["loose"])
        with Scan.lock:
            Scan.drives, Scan.top, Scan.found = trees, sorted(heap, reverse=True), found[:40]
            Scan.finished, Scan.state = time.time(), "done"
        save()
    except Exception:
        with Scan.lock:
            Scan.state = "done" if Scan.drives else "idle"


def save():
    try:
        core.write_json(CACHE, {"finished": Scan.finished, "drives": Scan.drives, "top": Scan.top, "found": Scan.found})
    except OSError:
        pass


def load():
    """the last scan, if there is one; True when it's still fresh"""
    try:
        d = core.read_json(CACHE)
    except (OSError, ValueError):
        return False
    if not d or "drives" not in d:
        return False
    with Scan.lock:
        Scan.drives, Scan.top, Scan.found = d["drives"], [tuple(x) for x in d.get("top", [])], d.get("found", [])
        Scan.finished, Scan.state = d.get("finished", 0), "done"
    return time.time() - Scan.finished < FRESH


def status():
    out = {"state": Scan.state, "files": Scan.files, "bytes": Scan.bytes, "current": Scan.current,
           "started": Scan.started, "finished": Scan.finished, "drives": []}
    for r in fixed_drives():
        try:
            import shutil
            u = shutil.disk_usage(r)
            out["drives"].append({"path": r, "name": r.rstrip("\\/"), "total": u.total, "free": u.free,
                                  "seen": Scan.drives.get(r, {}).get("size")})
        except OSError:
            pass
    return out


# ---------------------------------------------------------------- looking around the tree
def _chain(path):
    """[drive node, ..., node for path], or None if the scan didn't keep it"""
    path = os.path.abspath(path)
    drive = next((r for r in Scan.drives if _under(path, r)), None)
    if not drive:
        return None
    chain = [Scan.drives[drive]]
    rest = os.path.relpath(path, drive)
    for part in ([] if rest == "." else rest.split(os.sep)):
        kid = next((k for k in chain[-1].get("dirs", []) if k["name"].lower() == part.lower()), None)
        if not kid:
            return None
        chain.append(kid)
    return drive, chain


def node(path):
    got = _chain(path)
    if not got:
        return None
    drive, chain = got
    n, base = chain[-1], os.path.abspath(path)
    kids = [{"name": k["name"], "path": os.path.join(base, k["name"]), "size": k["size"], "count": k.get("count", 0),
             "dir": True, "open": bool(k.get("dirs") or k.get("files"))} for k in n.get("dirs", [])]
    kids += [{"name": f["name"], "path": os.path.join(base, f["name"]), "size": f["size"], "dir": False} for f in n.get("files", [])]
    kids.sort(key=lambda k: -k["size"])
    crumbs, p = [], drive
    for i, c in enumerate(chain):
        if i:
            p = os.path.join(p, c["name"])
        crumbs.append({"name": c["name"], "path": p})
    return {"path": base, "name": n["name"], "size": n["size"], "count": n.get("count", 0), "small": n.get("small", 0),
            "kids": kids, "crumbs": crumbs}


def _forget(path, size):
    """take a deleted item out of the tree so the map is right without a new scan"""
    got = _chain(os.path.dirname(path))
    if not got:
        return
    _, chain = got
    name = os.path.basename(path).lower()
    last = chain[-1]
    last["dirs"] = [k for k in last.get("dirs", []) if k["name"].lower() != name]
    last["files"] = [f for f in last.get("files", []) if f["name"].lower() != name]
    gone = 1 if os.path.splitext(path)[1] and not any(k["name"].lower() == name for k in last.get("dirs", [])) else 0
    for c in chain:
        c["size"] = max(0, c["size"] - size)
        c["count"] = max(0, c.get("count", 0) - gone)
    Scan.top = [t for t in Scan.top if not _under(t[1], path)]


# ---------------------------------------------------------------- the Recycle Bin
def deletable(path):
    """why DiskMind won't move path to the Recycle Bin, or None"""
    if not path or not os.path.isabs(path):
        return "DiskMind couldn't find that."
    if not os.path.lexists(path):
        return "That isn't there any more."
    p = _real(path)
    if not os.path.splitdrive(p)[1].strip("\\/"):
        return "That's a whole drive."
    home = _real(os.path.expanduser("~"))
    if p == home:
        return "That's your whole user folder."
    if _under(home, p):
        return "Your own files are inside that folder."
    users = os.path.dirname(home)
    if users != os.path.dirname(users) and _under(p, users) and not _under(p, home):
        return "That belongs to someone else on this PC."
    for t in system_tops():
        if _under(p, _real(t)):
            return "Windows or one of your apps needs that. To free this space, uninstall the app from Apps instead."
    low = p.lower()
    if "$recycle.bin" in low or "system volume information" in low:
        return "Windows looks after that itself."
    diskmind_home, diskmind_app = _real(core.HOME), _real(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if _under(p, diskmind_home) or _under(diskmind_home, p) or _under(p, diskmind_app):
        return "DiskMind needs that to run."
    try:
        from . import server
        for place in server.known_places():
            if _under(_real(place), p):
                return "That's one of your everyday places, or holds one. Delete what's inside instead."
    except Exception:
        pass
    try:
        st = os.stat(path, follow_symlinks=False)
        if getattr(st, "st_file_attributes", 0) & 0x4:
            return "That's a Windows system file."
    except OSError:
        return "DiskMind can't reach that."
    why = core.protected(path) if os.path.isdir(path) else None
    if why and "code project" not in why:
        return "That looks like a program's own folder. Uninstall the app from Apps instead."
    if part_of_app(path) or holds_app(path):
        return "That's part of an installed app or game. Deleting it would break it, so uninstall it from Apps instead."
    return None


_places = {"at": 0.0, "dirs": []}


def holds_app(path):
    """True when an installed app lives in path, or path lives in an installed app's folder, going by where Windows
    says each app is: it catches a Games folder on another drive, and apps with no .dll files to go by"""
    from . import apps, server
    p = _real(path)
    mine = [_real(x) for x in (*server.known_places(), os.path.expanduser("~"))]
    if time.time() - _places["at"] > 60:                 # the list is slow to read, and the map asks about many files
        _places.update(at=time.time(), dirs=[a["location"] for a in apps.installed()])
    for loc in _places["dirs"]:
        if not loc or not os.path.isabs(loc) or not os.path.isdir(loc):
            continue
        loc = _real(loc)
        if any(_under(m, loc) for m in mine) or not os.path.splitdrive(loc)[1].strip("\\/"):
            continue                         # some apps give a whole drive or your own folder as their place
        if _under(p, loc) or _under(loc, p):
            return True
    return False


def part_of_app(path):
    """the folder above path that makes it part of an installed program or game, or None"""
    try:
        from . import server
        homes = {_real(p) for p in server.known_places()} | {_real(os.path.expanduser("~"))}
    except Exception:
        homes = {_real(os.path.expanduser("~"))}
    if path.lower().endswith(LIBS):
        return os.path.dirname(path)
    d = path if os.path.isdir(path) else os.path.dirname(path)
    while True:
        if _real(d) in homes:
            return None
        if os.path.basename(d).lower() in APP_MARKS:
            return d
        try:
            with os.scandir(d) as it:
                for e in it:
                    if e.name.lower().endswith(LIBS) and e.is_file() and not getattr(e.stat(), "st_file_attributes", 0) & HIDDEN_OR_SYSTEM:
                        return d
        except OSError:
            pass
        up = os.path.dirname(d)
        if up == d:
            return None
        d = up


def _recycle(path):
    """send to the Recycle Bin; Windows itself warns if something is too big for it and would be gone for good"""
    if os.name != "nt":
        raise OSError("The Recycle Bin is only on Windows.")
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]
    FO_DELETE, FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI, FOF_WANTNUKEWARNING = 3, 0x4, 0x10, 0x40, 0x400, 0x4000
    op = SHFILEOPSTRUCTW(None, FO_DELETE, os.path.abspath(path) + "\0", None,
                         FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI | FOF_WANTNUKEWARNING, False, None, None)
    rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if op.fAnyOperationsAborted:
        raise OSError("Nothing was deleted.")
    if rc:
        raise OSError("Windows couldn't move that to the Recycle Bin. It may be open in another program.")


def recycle(path):
    """move path to the Recycle Bin after the safety checks; returns the bytes freed (as the scan saw them)"""
    why = deletable(path)
    if why:
        raise core.SortError(why)
    got = _chain(path)
    size = 0
    if got:
        size = got[1][-1]["size"]
    else:
        parent = _chain(os.path.dirname(path))
        if parent:
            size = next((f["size"] for f in parent[1][-1].get("files", []) if f["name"].lower() == os.path.basename(path).lower()), 0)
        if not size and os.path.isfile(path):
            size = os.path.getsize(path)
    _recycle(path)
    if os.path.lexists(path):
        raise core.SortError("Windows didn't move it. It may be open in another program.")
    with Scan.lock:
        _forget(path, size)
    save()
    return size
