"""DiskMind core: plan where every loose file in a folder should go, apply it safely, undo it exactly.

Safety rules, enforced here and covered by tests/test_core.py:
- never deletes and never overwrites anything
- only moves files into subfolders of the folder being tidied
- leaves links, hidden and system files alone, and won't tidy Windows, program or app-data folders
- keeps every new path short enough for Windows (260 characters)
- refuses to apply if a file changed since it was planned, or if a destination is invalid or taken
- if anything fails part-way, every move already made is rolled back
- every applied run is logged in ~/.diskmind/history and can be undone
"""
import errno
import hashlib
import json
import os
import re
import struct
import sys
import tempfile
import threading
import time
from collections import defaultdict

from .home import HOME  # noqa: E402  (~/.diskmind, moved from ~/.mise if needed)
HISTORY = os.path.join(HOME, "history")

TYPES = {
    "Images": ".png .jpg .jpeg .jpg_small .jfif .webp .gif .heic .heif .avif .jxl .bmp .tif .tiff .svg .ico "
              ".cr2 .cr3 .nef .arw .dng .orf .rw2 .raf",
    "Design/Photoshop": ".psd .psb",
    "Design/After Effects": ".aep .aet",
    "Design/Premiere": ".prproj",
    "Design/Illustrator": ".ai .eps",
    "Design/Figma & XD": ".fig .xd",
    "Design/CAD": ".dwg .dxf",
    "3D": ".blend .fbx .obj .stl .glb .gltf .3mf .dae .ply .step .stp .3ds .max .c4d .skp .usdz",
    "Videos": ".mp4 .mov .mkv .avi .webm .m4v .wmv .flv .mpg .mpeg .3gp .m2ts .srt .vtt .ass",   # subtitles stay with their film
    "Audio": ".mp3 .wav .m4a .flac .ogg .aac .wma .opus .aiff .aif .mid .midi",
    "Books": ".epub .mobi .azw .azw3 .fb2 .cbz .cbr .djvu",
    "Documents": ".pdf .doc .docx .docm .txt .rtf .odt .md .pages .tex",
    "Spreadsheets": ".xlsx .xlsm .xlsb .xls .csv .tsv .ods .numbers",
    "Presentations": ".pptx .pptm .ppsx .pps .ppt .odp .key",
    "Emails": ".eml .msg",
    "Calendar & contacts": ".ics .vcf",
    "Fonts": ".ttf .otf .woff .woff2",
    "Archives": ".zip .rar .7z .tar .gz .tgz .bz2 .xz .zst",
    "Disk images": ".iso .img",
    "Torrents": ".torrent",
    "Installers": ".exe .msi .msix .appx .apk .dmg .pkg .deb .rpm .appimage",
    "Code": ".py .js .jsx .ts .tsx .html .css .json .ipynb .java .cpp .c .h .cs .go .rs .php .rb .sql .xml .yml .yaml .sh .ps1",
    "Shortcuts": ".lnk .url",
}
RAW = set(".cr2 .cr3 .nef .arw .dng .orf .rw2 .raf".split())       # straight from a camera, so always a photo
EXT = {e: cat for cat, es in TYPES.items() for e in es.split()}
SKIP = {"desktop.ini", "thumbs.db", ".ds_store"}
STAYS = (".lnk", ".url", ".appref-ms",        # shortcuts live on the Desktop on purpose
         ".pst", ".ost", ".kdbx", ".vdi", ".vmdk", ".vhd", ".vhdx", ".qcow2")    # Outlook, KeePass and virtual machines
                                              # open these by their full path, so moving one breaks it
PARTIAL = (".crdownload", ".part", ".partial", ".download", ".opdownload", ".tmp", ".!ut",
           ".aria2", ".ytdl", ".fdmdownload", ".xltd", ".bc!")   # downloads still arriving
SOURCES = {".psd", ".psb", ".aep", ".aet", ".prproj", ".ai", ".blend", ".fig", ".xd"}
DUPLICATES = "_Duplicates"
SCREEN_SIZES = {(1920, 1080), (2560, 1440), (3840, 2160), (1366, 768), (1280, 720), (1600, 900), (1440, 900),
                (1680, 1050), (1920, 1200), (2560, 1080), (3440, 1440), (1170, 2532), (1080, 2400), (1080, 1920),
                (1284, 2778), (1179, 2556), (750, 1334), (828, 1792)}
GENERIC = re.compile(r"^(download|untitled( design)?|image|img|unnamed|file|document|new|copy|copi|photo|picture|pic|"
                     r"new project)[ _\-()\d]*$", re.I)       # one flat set: a nested repeat took minutes on long numbers
CAMERA = re.compile(r"^(img|dsc|dscn|dscf|pxl|mvimg|vid|gopr)[_-]?\d{3,}", re.I)    # a camera's own name: leave it be
SIZE_TAG = re.compile(r"\s*\(\s*\d+\s*[x\u00d7]\s*\d+\s*(px)?\s*\)", re.I)          # Canva-style "(1200 × 1200px)"
SCREENCAPTURE = re.compile(r"^screencapture-(?:www-)?([a-z0-9]+)", re.I)               # Firefox/Chrome full-page captures
SUBJECT_SURE = 0.33     # below this the one-word subject is more often wrong than right, so names leave it out
NOT_SUBJECTS = {"logo", "text", "thumbnail", "banner", "poster", "flyer", "icon", "button", "pattern", "texture", "abstract",
                "art", "painting", "sketch", "3d", "render", "character", "cartoon", "document", "form"}
NAME_HINTS = [
    (r"screen[\s_-]?shot|capture|snip", "Images/Screenshots"),
    (r"\bpfp\b|avatar|profile[\s_-]?pic|_(400x400|200x200|128x128)\b", "Images/Characters & avatars"),   # X/Twitter avatar sizes
    (r"wallpaper|background|texture|\bpattern\b", "Images/Backgrounds & textures"),
    (r"logo|icon|emblem|favicon", "Images/Logos & icons"),
    (r"banner|header|thumbnail|thumb|cover|hero", "Images/Thumbnails & banners"),
    (r"meme", "Images/Memes"),
    (r"receipt|invoice|ticket|scan", "Images/Documents & receipts"),
    (r"dall[\W_]?e\b|midjourney|leonardo|stable[\s_-]?diffusion|design|artwork|art\b|poster|flyer|portfolio|mock|render|concept",
     "Images/Artwork"),
]
CAT_WORD = {"Memes": "meme", "Artwork": "artwork", "Logos & icons": "logo", "Photos": "photo", "Screenshots": "screenshot",
            "Documents & receipts": "document photo", "Thumbnails & banners": "thumbnail", "Products": "product",
            "Characters & avatars": "character", "Backgrounds & textures": "background"}
LOOKALIKE = 0.92        # cosine between two images' CLIP embeddings above which they're near-identical
RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, data, indent=None):
    """replace path in one step, and only once the new contents are safely on the disk: a crash, a power cut or a
    full disk leaves the old file whole, never half a new one"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}-{threading.get_ident()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=indent)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


class SortError(Exception):
    """a plan can't be applied or undone as asked; nothing was changed"""


# ---------------------------------------------------------------- small helpers
def png_size(path):
    with open(path, "rb") as f:
        h = f.read(24)
    return struct.unpack(">II", h[16:24]) if h[:8] == b"\x89PNG\r\n\x1a\n" else None


def screen_sized(path):
    try:
        wh = png_size(path) if path.lower().endswith(".png") else None
    except OSError:
        return False
    return bool(wh and (wh in SCREEN_SIZES or (wh[1], wh[0]) in SCREEN_SIZES))


def picture_formats():
    """the kinds of picture DiskMind reads. Pillow goes by what's inside a file, not its name, and knows dozens of rare
    formats (one hands the file to another program), so a download called .png can't pick any of those."""
    from PIL import Image
    Image.init()
    return [f for f in ("PNG", "JPEG", "MPO", "WEBP", "GIF", "BMP", "DIB", "TIFF", "PSD", "HEIF", "AVIF") if f in Image.OPEN]


def jpeg_has_camera_exif(path):
    """photos from a phone or camera record its make or model (EXIF tags 271/272)"""
    try:
        from PIL import Image
        with Image.open(path, formats=picture_formats()) as im:
            ex = im.getexif()
            return bool(ex.get(271) or ex.get(272))
    except ImportError:
        with open(path, "rb") as f:
            head = f.read(65536)
        return head[:2] == b"\xff\xd8" and b"Exif" in head[:2048] and any(t in head for t in (b"\x0f\x01", b"\x01\x0f"))
    except Exception:
        return False


def image_kind(path, ext):
    try:
        if re.match(r"^(screen[\s_-]?shot|capture|snip)", os.path.basename(path), re.I):
            return "Screenshots"
        if ext == ".ico":
            return "Logos & icons"
        if ext in (".heic", ".heif") or ext in RAW or (ext in (".jpg", ".jpeg") and jpeg_has_camera_exif(path)):
            return "Photos"
        if ext == ".gif":
            return "GIFs"
    except OSError:
        pass
    return "Other images"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def safe_part(name, fallback="Untitled", limit=120):
    """one Windows-safe path component: no reserved characters or names, no trailing spaces or dots"""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", str(name)).strip().rstrip(". ")
    if not name or name in (".", "..") or name.split(".")[0].lower() in RESERVED:
        return fallback
    return name[:limit].rstrip(". ")            # the cut itself can end on a space or dot


def bad_dest(dest):
    """why a planned destination is unacceptable, or None if it's fine"""
    if not isinstance(dest, str) or not dest:
        return "empty destination"
    parts = dest.split("/")
    if len(parts) < 2:
        return "destination must be inside a subfolder"
    if dest.startswith("/") or re.match(r"^[a-zA-Z]:", dest):
        return "destination must be relative"
    for i, p in enumerate(parts):
        if os.name != "nt" and i == len(parts) - 1:            # a file may already be called "Lunch 12:30?" on a Mac or Linux
            p = re.sub(r'[<>:"\\|?*]', "", p)
        if p in ("", ".", ".."):
            return "destination can't contain empty, '.' or '..' parts"
        if p != safe_part(p, fallback="\0", limit=255):        # 255: the longest name Windows allows
            return f"'{p}' isn't a valid file or folder name"
    return None


def date_of(mtime):
    return time.strftime("%Y-%m-%d", time.localtime(mtime))


def an(phrase):
    return ("an " if phrase[:1].lower() in "aeiou" else "a ") + phrase


def nice_date(mtime):
    t = time.localtime(mtime)
    return f"{t.tm_mday} {time.strftime('%b %Y', t)}"


def generic(stem):
    """a name that says nothing about the file: download (3), Untitled design, image0, copy"""
    stem = SIZE_TAG.sub("", stem).strip()
    return not stem or (bool(GENERIC.match(stem)) and not CAMERA.match(stem))


def labelled(label, mtime, ext):
    """'Website screenshot, 24 Aug 2022.jpg': what it is, then the day it arrived"""
    label = label[:1].upper() + label[1:]
    return f"{label}, {nice_date(mtime)}{ext}"


def image_label(r, cat):
    """a short plain name for an image: 'Zombie character', 'Trophy logo', 'Invoice photo', or just 'Screenshot'"""
    kind = cat.split("/")[-1]
    subject = r.get("subject") if r.get("subject_conf", 1) >= SUBJECT_SURE and r.get("subject") not in NOT_SUBJECTS else None
    if kind == "Documents & receipts":
        return f"{subject} photo" if subject in ("receipt", "ticket", "invoice", "letter", "money") else "Document photo"
    word = CAT_WORD.get(kind, "")
    if not word:
        return subject or ""
    return f"{subject} {word}" if subject and subject not in word else word


MAX_PATH = 259          # the longest full path most Windows programs (and Explorer) can open


def fits(root, dest):
    return len(os.path.join(os.path.abspath(root), *dest.split("/"))) <= MAX_PATH


def unique_dest(root, folder, name, taken):
    """a free destination for name in folder, shortening the name if the full path would be too long for
    Windows; None if even a short name won't fit"""
    top, _, rest = folder.partition("/")
    if os.path.isfile(os.path.join(root, top)):          # a file is already called "Documents": use "Documents (2)"
        n = 2
        while os.path.isfile(os.path.join(root, f"{top} ({n})")):
            n += 1
        folder = f"{top} ({n})" + (f"/{rest}" if rest else "")
    b, x = os.path.splitext(name)
    room = MAX_PATH - len(os.path.join(os.path.abspath(root), *folder.split("/"))) - 1 - len(x) - 5   # 5: " (99)"
    if room < 8:
        return None
    if len(b) > room:
        b = b[:room].rstrip(". ")
    dest, n = f"{folder}/{b}{x}", 2
    while dest.lower() in taken or os.path.exists(os.path.join(root, *dest.split("/"))):
        dest = f"{folder}/{b} ({n}){x}"
        n += 1
    return dest


def copyish(name):
    return bool(re.search(r"(\(\d+\)|\bcopy\b|\bcopi\b|-\s*kopie)", os.path.splitext(name)[0], re.I))


CLOUD_ONLY = 0x1000 | 0x40000 | 0x400000     # offline, recall-on-open, recall-on-data-access (OneDrive Files On-Demand)


def cloud_only(st):
    """True for a file whose contents live only in the cloud: reading it would download it, so DiskMind doesn't"""
    return bool(getattr(st, "st_file_attributes", 0) & CLOUD_ONLY or getattr(st, "st_flags", 0) & 0x40000000)   # macOS: dataless


HIDDEN_OR_SYSTEM = 0x2 | 0x4


def hidden(st):
    """Windows' hidden or system flag: boot files, swap files, NTUSER.DAT and the like are never DiskMind's to move"""
    return bool(getattr(st, "st_file_attributes", 0) & HIDDEN_OR_SYSTEM or getattr(st, "st_flags", 0) & 0x8000)   # macOS: hidden


def loose_entry(e):
    try:       # a link is somebody's shortcut to a file kept elsewhere, and moving it can break it
        return not e.is_symlink() and e.is_file() and loose(e.name) and not hidden(e.stat())
    except OSError:
        return False


def loose_files(root):
    """the files in root DiskMind may tidy, leaving out any that a browser or download manager is still filling in"""
    with os.scandir(root) as it:
        entries = list(it)
    names = {e.name.lower() for e in entries}
    arriving = any(n.endswith(PARTIAL) and not n.endswith(".tmp") for n in names)
    out = []
    for e in entries:
        if not loose_entry(e) or any(e.name.lower() + x in names for x in PARTIAL):      # film.mkv + film.mkv.aria2
            continue
        try:
            if arriving and e.stat().st_size == 0:       # Firefox keeps an empty file.pdf while xY3k.pdf.part arrives
                continue
        except OSError:
            continue
        out.append(e)
    return out


def _under(path, top):
    return path == top or path.startswith(top.rstrip("\\/") + os.sep)


SYSTEM_TOPS = ("/bin", "/boot", "/dev", "/etc", "/lib", "/lib32", "/lib64", "/nix", "/opt", "/proc", "/sbin", "/snap", "/sys",
               "/usr", "/var", "/private", "/System", "/Library", "/Applications", "/cores")
BUNDLES = (".app", ".bundle", ".framework", ".photoslibrary", ".musiclibrary", ".tvlibrary", ".imovielibrary", ".fcpbundle")


def _protected_unix(p, real):
    """protected() for macOS and Linux; p is a real path"""
    if p == "/":
        return "This is the top of your computer's drive. Pick a folder inside it, like Downloads."
    temp = real(tempfile.gettempdir())
    if _under(p, temp) and p != temp:                          # a scratch folder is fine
        return None
    home = real(os.path.expanduser("~"))
    library = os.path.join(home, "Library")
    synced = [os.path.join(library, d) for d in ("Mobile Documents", "CloudStorage")]     # iCloud Drive, Dropbox: your files
    if any(_under(p, t) for t in SYSTEM_TOPS) or _under(p, library) and not any(_under(p, s) and p != s for s in synced):
        return "Your computer and its apps keep their own files here. DiskMind won't move them."
    if _under(p, home) and any(x.startswith(".") for x in os.path.relpath(p, home).split(os.sep) if x != "."):
        return "An app keeps its settings here. DiskMind won't move them."
    if any(x.lower().endswith(BUNDLES) for x in p.split(os.sep)):
        return "This is the inside of an app or a library. Moving its files would break it."
    return None


def protected(root):
    """why DiskMind won't tidy root, or None. Moving files out of these would break Windows or a program."""
    real = lambda x: os.path.normcase(os.path.realpath(x))      # full long names: C:\\Users\\RUNNER~1 and friends
    p = real(root)
    if os.name != "nt":
        why = _protected_unix(p, real)
        if why:
            return why
    if os.name == "nt":
        drive = os.path.normcase((os.environ.get("SystemDrive") or "C:") + "\\")
        if p == drive:
            return "This is the top of your Windows drive. Pick a folder inside it, like Downloads."
        temp = real(tempfile.gettempdir())
        for var in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "ProgramData", "APPDATA", "LOCALAPPDATA"):
            top = os.environ.get(var)
            in_temp = var == "LOCALAPPDATA" and _under(p, temp) and p != temp     # a scratch folder in Temp is fine
            if top and _under(p, real(top)) and not in_temp:
                return "Windows and your programs keep their own files here. DiskMind won't move them."
    try:
        entries = list(os.scandir(root))
        names = [e.name.lower() for e in entries]
        visible = [e.name.lower() for e in entries if e.is_file() and not hidden(e.stat())]
    except OSError:
        return None
    if ".git" in names:
        return "This is a code project. Moving its files would break it."
    if any(n.endswith((".dll", ".sys", ".so", ".dylib")) for n in visible):   # hidden ones (swapfile.sys) are skipped anyway
        return "This looks like a program's own folder. Moving its files would stop it working."
    return None


def loose(name):
    """a file DiskMind should consider: not system, hidden, an Office lock file or a download still in progress"""
    low = name.lower()
    return low not in SKIP and not name.startswith(("~$", ".")) and not low.endswith(PARTIAL) and not low.endswith(STAYS)


def base_stem(name):
    return re.sub(r"\s*\(\d+\)$", "", os.path.splitext(name)[0]).strip()


# ---------------------------------------------------------------- planning
def expected_work(by_size, use_ai):
    """roughly how much each step of a scan will have to do, for the time-left estimate"""
    local = [e for g in by_size.values() for e in g]
    work = {"Checking for duplicates": sum(len(g) for size, g in by_size.items() if len(g) > 1 and size > 0)}
    if use_ai:
        exts = [os.path.splitext(e.name)[1].lower() for e in local]
        work["Looking at images"] = work["Sorting images"] = sum(EXT.get(x) == "Images" and x != ".gif" for x in exts)
        work["Reading documents"] = sum(EXT.get(x) == "Documents" for x in exts)
        ai = sys.modules.get(__package__ + ".ai")
        awake = ai is not None and getattr(ai, "_models", None) is not None
        if (work["Looking at images"] or work["Reading documents"]) and not awake:
            work["Waking up the AI"] = 1
    return {k: n for k, n in work.items() if n}


def make_plan(root, progress=None, use_ai=True, place_kind=None):
    """propose a destination for every loose file in root; changes nothing on disk.
    place_kind "Pictures", "Videos" or "Music" says root is that Windows folder: its own kind of file fits in
    (Pictures/Screenshots rather than Pictures/Images/Screenshots; a video in Videos stays put)."""
    root = os.path.abspath(root)
    if not os.path.isdir(root):
        raise SortError(f"{root} isn't a folder")
    why = protected(root)
    if why:
        raise SortError(why)
    say = progress or (lambda stage, done=0, total=0, **kw: None)
    files = sorted(loose_files(root), key=lambda e: e.name.lower())
    by_size = defaultdict(list)
    for e in files:
        if not cloud_only(e.stat()):
            by_size[e.stat().st_size].append(e)
    say("Reading files", 0, len(files), work=expected_work(by_size, use_ai))
    dup_of, hashed = {}, 0
    to_hash = sum(len(g) for size, g in by_size.items() if len(g) > 1 and size > 0)
    for size, group in by_size.items():
        if len(group) > 1 and size > 0:
            seen = {}
            # the original is the oldest copy; on a tie, the one without " (1)" / "copy" in its name
            for e in sorted(group, key=lambda e: (round(e.stat().st_mtime), copyish(e.name), len(e.name), e.name.lower())):
                hashed += 1
                say("Checking for duplicates", hashed, to_hash)
                try:
                    h = sha256(e.path)
                except OSError:              # open in another program or just gone: it can't be compared, so it isn't a copy
                    continue
                if h in seen:
                    dup_of[e.name] = seen[h]
                else:
                    seen[h] = e.name
    moves, taken = [], set()
    present = {e.name.lower() for e in files}
    for e in files:
        st = e.stat()
        ext = os.path.splitext(e.name)[1].lower()
        name = e.name
        stem = base_stem(name)
        cap = SCREENCAPTURE.match(stem)
        if cap:
            name = labelled(f"{cap.group(1).capitalize()} screenshot", st.st_mtime, ext)
        elif stem != os.path.splitext(name)[0] and (stem + ext).lower() not in present:
            name = stem + ext              # drop a " (1)" copy suffix, but never take the name of a file that's still here
        if bad_dest(f"x/{name}"):          # a name Windows couldn't hold, from another system: tidy it up as well
            b, x = os.path.splitext(name)
            name = safe_part(safe_part(b) + x)
        if e.name in dup_of:
            folder, why, kind = DUPLICATES, f"Exact copy of {dup_of[e.name]}", "duplicate"
        else:
            folder, kind = EXT.get(ext, "Other"), "type"
            why = f"{ext[1:].upper() or 'No extension'} file"
            if folder == "Images":
                k = "Other images" if cloud_only(st) else image_kind(e.path, ext)
                folder = f"Images/{k}"
                why = {"Screenshots": "Named like a screenshot", "Photos": "Camera photo (has camera data)",
                       "GIFs": "Animated GIF", "Logos & icons": "An icon file", "Other images": "Image"}[k]
        dest = unique_dest(root, folder, name, taken)
        if dest is None:                     # the folder is so deep that no new path would fit: leave it be
            continue
        taken.add(dest.lower())
        moves.append({"id": len(moves), "src": e.name, "dest": dest, "why": why, "kind": kind,
                      "size": st.st_size, "mtime": st.st_mtime, "unsure": False, "cloud": cloud_only(st),
                      "arrived": max(st.st_mtime, getattr(st, "st_birthtime", st.st_ctime))})   # when it landed here
    no_ai = None
    if use_ai:
        try:
            add_ai(root, moves, say)
        except ImportError as err:
            say(f"AI models unavailable ({err}); sorted by file type only", 0, 0)
            no_ai = str(err)
    group_projects(moves, root)
    if place_kind:
        moves = fit_place(root, moves, place_kind)
    for m in moves:
        m["proposed"] = m["dest"]
    say("Done", len(files), len(files))
    return {"root": root, "created": time.time(), "moves": moves, "no_ai": no_ai}


def add_ai(root, moves, say):
    """refine image and document folders by looking inside the files; better names for generic files"""
    from . import ai
    mem = ai.load_memory()
    local = [m for m in moves if not m.get("cloud")]          # never download a cloud-only file just to look at it
    imgs = [m for m in local if m["dest"].startswith("Images/") and "/GIFs/" not in m["dest"] and "/Photos/" not in m["dest"]]
    docs = [m for m in local if m["dest"].startswith("Documents/")]
    learned_img = ai.learned_classifier(mem["image"])
    learned_doc = ai.learned_classifier(mem["doc"])
    if imgs or docs:
        say("Waking up the AI" if ai.MODELS_READY else "Downloading the AI models (first run only, about 700 MB)", 0, 0)
        if imgs:
            ai.clip()
        if docs:
            ai.text_model()
    if imgs:
        say("Looking at images", 0, len(imgs))
        embs = ai.image_embeddings([os.path.join(root, m["src"]) for m in imgs],
                                   progress=lambda n: say("Looking at images", n, len(imgs)))
        say("Sorting images", 0, len(imgs))
        for k, (m, e, r) in enumerate(zip(imgs, embs, ai.classify_images(embs))):
            if k % 25 == 0:
                say("Sorting images", k, len(imgs))
            if r is None:
                continue
            cat, why = m["dest"].rsplit("/", 1)[0], m["why"]
            learned = False
            if learned_img is not None:
                pr = learned_img.predict_proba([e])[0]
                if pr.max() >= 0.6:
                    cat, why, learned = learned_img.classes_[pr.argmax()], f"Learned from your corrections ({pr.max():.0%})", True
            hint = None if generic(base_stem(m["src"])) else next((c for rx, c in NAME_HINTS if re.search(rx, m["src"], re.I)), None)
            word = CAT_WORD[r["cat"].split("/")[1]]
            seen = image_label(r, r["cat"]).lower() or word
            if learned:
                pass
            elif "/Screenshots/" in m["dest"]:
                why = "Named like a screenshot"
            elif hint:
                same = hint == r["cat"]
                cat, why = hint, f"Name says {hint.split('/')[1].lower()}" + (f", and it looks like {an(seen)}" if same else "")
            elif r["conf"] >= 0.45:
                cat, why = r["cat"], f"Looks like {an(seen)} ({r['conf']:.0%} sure)"
            elif screen_sized(os.path.join(root, m["src"])) and r["cat"].endswith("Screenshots"):
                cat, why = "Images/Screenshots", f"Screen-sized, probably a screenshot ({r['conf']:.0%} sure)"
            else:
                cat, why = "Images/Other images", f"Not sure: maybe {r['cat'].split('/')[1].lower()} ({r['conf']:.0%})"
                m["unsure"] = True
            retarget(root, moves, m, cat, ai.safe_name(image_label(r, cat)))
            m["why"], m["kind"], m["emb"] = why, "image", [round(float(x), 5) for x in e]
            m["alts"] = [c for c in r.get("alts", []) if c != m["dest"].rsplit("/", 1)[0]][:3]
        # an unsure image that is near-identical to one DiskMind is sure about (another size, a crop, a re-save) goes with it
        sure = [(m, e) for m, e in zip(imgs, embs) if e is not None and m.get("kind") == "image" and not m["unsure"]]
        unsure = [(m, e) for m, e in zip(imgs, embs) if e is not None and m["unsure"]]
        if sure and unsure:
            for (m, _), (j, sim) in zip(unsure, ai.nearest([e for _, e in unsure], [e for _, e in sure])):
                if sim >= LOOKALIKE:
                    twin = sure[j][0]
                    cat = twin["dest"].rsplit("/", 1)[0]
                    if cat.startswith("Images/"):
                        retarget(root, moves, m, cat, None)
                        m["why"], m["unsure"] = f"Looks just like {twin['src']}", False
    if docs:
        say("Reading documents", 0, len(docs))
        infos, embs = ai.doc_infos([os.path.join(root, m["src"]) for m in docs],
                                   progress=lambda n: say("Reading documents", n, len(docs)))
        for m, r, e in zip(docs, infos, embs):
            if r is None:
                m["why"] += " with no readable text"
                continue
            cat, why = "Documents", f"Not sure: maybe {r['cat'].split('/')[1].lower()} ({r['conf']:.0%})"
            if learned_doc is not None:
                pr = learned_doc.predict_proba([e])[0]
                if pr.max() >= 0.6:
                    cat, why = learned_doc.classes_[pr.argmax()], f"Learned from your corrections ({pr.max():.0%})"
            if cat == "Documents" and r["conf"] >= 0.35:
                cat, why = r["cat"], f"Reads like {r['cat'].split('/')[1].lower()} ({r['conf']:.0%} sure)"
            m["unsure"] = cat == "Documents"
            retarget(root, moves, m, cat, ai.safe_name(r["title"]))
            m["why"], m["kind"], m["emb"] = why, "doc", [round(float(x), 5) for x in e]
            m["alts"] = [c for c in r.get("alts", []) if c != m["dest"].rsplit("/", 1)[0]][:3]


def retarget(root, moves, m, folder, label):
    """send a planned file to another folder; generic names take the AI's label"""
    name = m["dest"].rsplit("/", 1)[1]
    stem, ext = base_stem(m["src"]), os.path.splitext(m["src"])[1]
    if label and generic(stem):
        name = labelled(label, m["mtime"], ext)
    taken = {x["dest"].lower() for x in moves if x is not m}
    m["dest"] = unique_dest(root, folder, name, taken) or m["dest"]


def group_projects(moves, root=None):
    """a design source and its exports (logo.psd + logo.png) stay together in one project folder"""
    def stem(name):
        b = re.sub(r"\.(jpe?g|png|webp)$", "", os.path.splitext(name)[0], flags=re.I)
        return re.sub(r"\s*\(\d+\)$", "", b).strip().lower()
    groups = defaultdict(list)
    for m in moves:
        if not m["dest"].startswith(DUPLICATES):
            groups[stem(m["src"])].append(m)
    for ms in groups.values():
        srcs = [m for m in ms if os.path.splitext(m["src"])[1].lower() in SOURCES]
        if len(ms) > 1 and srcs:
            folder = "Design projects/" + safe_part(os.path.splitext(srcs[0]["src"])[0], "Untitled project")
            new = [f"{folder}/{base_stem(m['src'])}{os.path.splitext(m['src'])[1]}" for m in ms]   # names stay matching
            if len({d.lower() for d in new}) < len(new):
                new = [f"{folder}/{m['src']}" for m in ms]
            others = {x["dest"].lower() for x in moves if x not in ms}
            if len({d.lower() for d in new}) < len(new) or any(d.lower() in others for d in new) or (root and any(
                    not fits(root, d) or os.path.exists(_abs(root, d)) for d in new)):
                continue                     # grouping would clash or not fit: leave them in their own folders
            for m, d in zip(ms, new):
                m["why"] = f"Design project: kept with its {len(ms) - 1} related file{'s' if len(ms) > 2 else ''}"
                m["dest"] = d
                m["unsure"] = False


def fit_place(root, moves, kind):
    """in Pictures, image drawers sit at the top (Pictures/Screenshots); in Videos and Music, files of that
    kind are already home and stay put"""
    home = {"Videos": "Videos", "Music": "Audio"}.get(kind)
    out = []
    for m in moves:
        top = m["dest"].split("/")[0]
        if home and top == home:
            continue
        if kind == "Pictures" and top == "Images":
            folder = m["dest"].rsplit("/", 1)[0].split("/", 1)[1] if m["dest"].count("/") >= 2 else "Other images"
            taken = {x["dest"].lower() for x in out}
            m["dest"] = unique_dest(root, folder, m["dest"].rsplit("/", 1)[1], taken) or m["dest"]
        out.append(m)
    for i, m in enumerate(out):
        m["id"] = i
    return out


# ---------------------------------------------------------------- applying and undoing
def _abs(root, rel):
    return os.path.join(root, *rel.split("/"))


def _check(root, m, seen):
    """raise SortError if move m is unsafe; seen holds the destinations already spoken for"""
    src = m["src"]
    if os.path.basename(src) != src or src in ("", ".", ".."):
        raise SortError(f"'{src}' isn't a file in this folder")
    p = os.path.join(root, src)
    if not os.path.isfile(p):
        raise SortError(f"'{src}' is no longer in the folder. Scan again.")
    if os.path.getsize(p) != m["size"] or abs(os.path.getmtime(p) - m["mtime"]) > 2:
        raise SortError(f"'{src}' changed since the scan. Scan again.")
    why = bad_dest(m["dest"])
    if why:
        raise SortError(f"Can't move '{src}': {why}.")
    full = os.path.abspath(_abs(root, m["dest"]))
    if not fits(root, m["dest"]):
        raise SortError(f"Can't move '{src}': the new path would be too long for Windows.")
    if os.path.commonpath([root, full]) != root:
        raise SortError(f"Can't move '{src}' outside the folder.")
    if m["dest"].lower() in seen:
        raise SortError(f"Two files would both become '{m['dest']}'. Rename one of them.")
    if os.path.lexists(full):
        raise SortError(f"'{m['dest']}' already exists. Rename the file or scan again.")
    d = os.path.dirname(full)
    while len(d) > len(root):
        if os.path.isfile(d):
            raise SortError(f"Can't move '{src}' into '{os.path.basename(d)}': a file has that name. Pick another drawer.")
        d = os.path.dirname(d)
    seen.add(m["dest"].lower())


def validate(root, moves, failed=None):
    """the moves that will actually happen. Raises SortError if any is unsafe or, given a list as failed, leaves
    the unsafe ones out and says why there."""
    root = os.path.abspath(root)
    why = protected(root)
    if why:
        raise SortError(why)
    active, seen = [], set()
    for m in moves:
        if m.get("skip"):
            continue
        try:
            _check(root, m, seen)
            active.append(m)
        except SortError as e:
            if failed is None:
                raise
            failed.append({"src": m["src"], "error": str(e)})
    return active


def move_file(src, dst):
    """rename src to dst, never replacing anything. Windows refuses to rename onto a file by itself; elsewhere a
    rename silently replaces it, so there the new name is claimed first with a link, which fails if it's taken."""
    if os.path.lexists(dst):
        raise FileExistsError(errno.EEXIST, "Something is already there", dst)
    if os.name != "nt":
        try:
            os.link(src, dst, follow_symlinks=False)
        except FileExistsError:
            raise
        except (OSError, NotImplementedError):
            pass                                  # this kind of drive has no links: the check above has to do
        else:
            try:
                os.unlink(src)
            except OSError:
                os.unlink(dst)                    # not allowed to take it from here: leave it as it was
                raise
            return
    os.rename(src, dst)


def apply(root, moves, auto=False, best_effort=False):
    """move files as planned. Normally all-or-nothing; with best_effort (Autopilot), files that can't be moved
    (open in another program, changed since the scan) are left where they are and listed in record["failed"].
    Returns the history record."""
    root = os.path.abspath(root)
    failed = []
    active = validate(root, moves, failed if best_effort else None)
    if not active:
        raise SortError(failed[0]["error"] if failed else "Nothing to move.")
    done, made = [], []
    # write the undo record before touching anything, so even a crash or power cut mid-way can be undone
    # (undo skips any planned move that never happened)
    record = {"id": time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}", "root": root,
              "when": time.time(), "done": [{"src": m["src"], "dest": m["dest"]} for m in active],
              "made": _new_folders(root, active), "undone": False, "auto": auto, "finished": False}
    path = os.path.join(HISTORY, record["id"] + ".json")
    try:
        write_json(path, record, indent=1)
    except OSError as e:
        raise SortError(f"DiskMind couldn't save its undo record ({e.strerror or e}), so nothing was moved.") from e
    try:
        for m in active:
            dst = _abs(root, m["dest"])
            d, new = os.path.dirname(dst), []
            while not os.path.isdir(d):
                new.append(d)
                d = os.path.dirname(d)
            try:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                move_file(os.path.join(root, m["src"]), dst)
            except OSError as e:
                if not best_effort:
                    made += reversed(new)
                    raise
                _remove_empty(new)                   # folders made just for this file go again
                failed.append({"src": m["src"], "error": e.strerror or str(e)})
                continue
            made += reversed(new)
            done.append({"src": m["src"], "dest": m["dest"], "why": m.get("why")})     # Find uses what the AI saw
        if not done:
            raise SortError(failed[0]["error"] if failed else "Nothing moved.")
    except Exception as e:
        _, skipped, stuck = _rollback(root, done, made)
        away = {*skipped, *stuck}
        if away:                                     # keep the record, so what couldn't go back now can be undone later
            record.update(done=[m for m in done if m["src"] in away], made=made, finished=True)
            _save_record(path, record)
            raise SortError(f"Stopped after {len(done)} moves ({e}). {len(away)} of them couldn't be put back yet: "
                            "close any program using those files, then use Undo in History.") from e
        os.remove(path)
        raise SortError(f"Stopped after {len(done)} moves ({e}). Everything was put back; nothing changed.") from e
    record.update(done=done, made=made, finished=True, failed=failed)
    _save_record(path, record)
    return record


def _new_folders(root, moves):
    """the folders these moves will need that aren't there yet, outermost first"""
    out = []
    for m in moves:
        d, new = os.path.dirname(_abs(root, m["dest"])), []
        while not os.path.isdir(d) and d not in out:
            new.append(d)
            d = os.path.dirname(d)
        out += reversed(new)
    return out


def _save_record(path, record):
    """update a run's history. If that fails (a full disk, say) the record written before the first move is still
    whole, and it can undo the run too"""
    try:
        write_json(path, record, indent=1)
    except OSError:
        pass


def _remove_empty(folders):
    for d in folders:
        try:
            if os.path.isdir(d) and not os.listdir(d):
                os.rmdir(d)
        except OSError:              # open in another window: an empty folder left behind hurts nobody
            pass


def _same_file(a, b):
    """two names for one file (hard links), so letting go of one loses nothing"""
    try:
        return os.name != "nt" and os.path.samestat(os.lstat(a), os.lstat(b)) and os.lstat(a).st_nlink > 1
    except OSError:
        return False


def _rollback(root, done, made):
    """put files back. Returns (how many went back, those with nothing to move or something in the way, those that
    couldn't be moved just now, e.g. open in another program)"""
    back, skipped, stuck = 0, [], []
    for m in reversed(done):
        src, dst = _abs(root, m["dest"]), os.path.join(root, m["src"])
        if os.path.lexists(dst) and _same_file(src, dst):      # a crash between claiming the name and letting go of the old one
            os.unlink(src)
            back += 1
            continue
        if os.path.lexists(dst) or not os.path.lexists(src):
            skipped.append(m["src"])
            continue
        try:
            move_file(src, dst)
        except FileExistsError:
            skipped.append(m["src"])
        except OSError:
            stuck.append(m["src"])
        else:
            back += 1
    _remove_empty(reversed(made))                # only folders DiskMind created, and only if empty
    return back, skipped, stuck


def history(root=None):
    if not os.path.isdir(HISTORY):
        return []
    out = []
    for f in sorted(os.listdir(HISTORY), reverse=True):
        if f.endswith(".json"):
            try:
                r = read_json(os.path.join(HISTORY, f))
            except (OSError, ValueError):
                continue
            if root is None or os.path.normcase(r["root"]) == os.path.normcase(os.path.abspath(root)):
                out.append(r)
    return out


def undo(run_id):
    path = os.path.join(HISTORY, f"{safe_part(run_id)}.json")
    if not os.path.isfile(path):
        raise SortError("That run isn't in the history.")
    r = read_json(path)
    if r.get("undone"):
        raise SortError("That run was already undone.")
    if not os.path.isdir(r["root"]):         # an unplugged drive: don't use up the undo on files it can't reach
        raise SortError(f"DiskMind can't find {r['root']}. If it's on another drive, plug it in and try again.")
    back, skipped, stuck = _rollback(r["root"], r["done"], r["made"])
    r["skipped"] = r.get("skipped", []) + skipped
    if stuck:                                # files open in another program: leave those undoable
        left = set(stuck)
        r["restored"] = r.get("restored", []) + [m["src"] for m in r["done"] if m["src"] not in left | set(skipped)]
        r["done"] = [m for m in r["done"] if m["src"] in left]
    else:
        r["undone"] = True
    r["undone_when"] = time.time()
    write_json(path, r, indent=1)
    return {"restored": back, "skipped": skipped, "stuck": stuck, "root": r["root"]}


def put_back(root):
    """{file name: when you last undid moving it}, so Keep it tidy doesn't move it straight off again"""
    out = {}
    for r in history(root):
        if r.get("undone_when"):
            names = r.get("restored", []) + ([m["src"] for m in r["done"]] if r.get("undone") else [])
            for n in names:
                out[n] = max(out.get(n, 0), r["undone_when"])
    return out


# ---------------------------------------------------------------- learning
def learn_from(moves):
    """files you moved to a different folder than proposed become training examples for next time"""
    fixes = [m for m in moves if not m.get("skip") and m.get("emb") and m["kind"] in ("image", "doc")
             and m["dest"].rsplit("/", 1)[0] != m["proposed"].rsplit("/", 1)[0]]
    if not fixes:
        return 0
    from . import ai
    mem = ai.load_memory()
    for m in fixes:
        label = m["dest"].rsplit("/", 1)[0]
        if m["kind"] == "image" and label in CAT_WORD:       # Pictures/Screenshots is Images/Screenshots elsewhere
            label = "Images/" + label
        if label.startswith(("Design projects/", DUPLICATES)):
            continue
        mem["image" if m["kind"] == "image" else "doc"].append(
            {"key": f"{m['size']}:{m['src']}", "label": label, "emb": m["emb"], "when": time.time()})
    ai.save_memory(mem)
    return len(fixes)


def learn_folder(root):
    """every image/document already sitting in root's subfolders becomes an example of that folder"""
    from . import ai
    root = os.path.abspath(root)
    mem = ai.load_memory()
    known = {x["key"] for k in mem for x in mem[k]}
    imgs, docs = [], []
    for dp, dn, fn in os.walk(root):
        rel = os.path.relpath(dp, root).replace("\\", "/")
        if rel == "." or rel.startswith((DUPLICATES, "Design projects")):
            continue
        for f in fn:
            p = os.path.join(dp, f)
            key, ext = f"{os.path.getsize(p)}:{f}", os.path.splitext(f)[1].lower()
            if key in known:
                continue
            if EXT.get(ext) == "Images":
                imgs.append((rel, key, p))
            elif ext in (".pdf", ".docx", ".txt", ".md"):
                docs.append((rel, key, p))
    for (rel, key, _), e in zip(imgs, ai.image_embeddings([x[2] for x in imgs])):
        if e is not None:
            mem["image"].append({"key": key, "label": rel, "emb": [round(float(v), 5) for v in e], "when": time.time()})
    _, embs = ai.doc_infos([x[2] for x in docs])
    for (rel, key, _), e in zip(docs, embs):
        if e is not None:
            mem["doc"].append({"key": key, "label": rel, "emb": [round(float(v), 5) for v in e], "when": time.time()})
    ai.save_memory(mem)
    return len(mem["image"]), len(mem["doc"])
