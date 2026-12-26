"""Find: type what you're looking for, in your own words.

DiskMind moves people's things, so it should be the easiest way to find them again. It searches every
place it looks after (drawers included) at once, using what it knows about each file:
- its name now, and the name it had before DiskMind tidied it ("download (3).png")
- what the AI saw in it ("Looks like a cat character"), and for documents, their title and opening lines
- the words inside screenshots, photos and scanned PDFs (see ocr.py)
- where it is, what kind of file it is, and roughly when it arrived ("last week", "March", "2023")

Matching is words plus meaning: the small text model that reads documents (MiniLM) compares what you
typed with what DiskMind knows about each file, and for pictures, CLIP compares your words with what's
actually in the image, so "red car at the beach" finds the photo even if nobody ever named it. Everything runs on this computer; nothing is uploaded.
"""
import calendar
import datetime as dt
import os
import re
import threading
import time

try:
    import numpy as np
except ImportError:          # no AI packages: search still works on names, places and dates
    np = None

from . import core

INDEX = os.path.join(core.HOME, "find")
MAX_DEPTH = 4
MAX_FILES = 60000
MAX_IMAGES = 4000                # images given a label in one go; the rest next time
MAX_DOCS = 2000
STOP = set("a an the my of for to in on at from with and or that this some any me i find where is was it its file files "
           "thing things which what one called named about something stuff anything got had have".split())
KIND_WORDS = {
    "Images": "photo photos picture pictures pic pics image images screenshot screenshots meme memes png jpg jpeg selfie wallpaper",
    "Videos": "video videos clip clips movie movies film mp4 recording",
    "Audio": "song songs music audio track tracks mp3 voice podcast",
    "Documents": "pdf pdfs document documents doc docx letter letters form forms essay report notes word",
    "Spreadsheets": "spreadsheet spreadsheets excel xlsx csv sheet",
    "Presentations": "presentation presentations slides powerpoint deck pptx",
    "Archives": "zip zips archive archives rar",
    "Books": "ebook ebooks epub mobi comic comics",
    "Fonts": "font fonts",
    "Installers": "installer installers setup exe msi",
}
GENERIC = set("photo photos picture pictures pic pics image images video videos clip clips movie movies song songs music "
              "audio track tracks document documents doc docs spreadsheet spreadsheets presentation presentations".split())
KINDS = {w: k for k, ws in KIND_WORDS.items() for w in ws.split()}
OPENS = {"Images", "Documents", "Books", "Spreadsheets", "Presentations", "Videos", "Audio", "Archives", "Design", "3D"}
MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m} | {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}


class Index:
    lock = threading.Lock()
    files = []                   # {"path", "name", "where", "size", "mtime", "kind", "label", "was", "moved"}
    emb = None                   # float16 [n, 384], or None without the AI
    labels = {}                  # path -> [size, mtime, label] for files the AI looked at
    words = {}                   # path -> [size, mtime, the words in the picture] for pictures and scans that were read
    pics = {}                    # path -> (size, mtime, CLIP embedding) for images, kept between runs
    img = None                   # float16 [n, 512] CLIP embedding per file (zeros for non-images), or None
    bank = None                  # CLIP embeddings of everyday descriptions, to judge a match against
    has_img = None               # bool [n]
    built = 0.0
    building = False
    seen = {}                    # what the AI was told about a file -> its place in emb, so nothing is read twice
    done = total = 0


def _history_names():
    """dest path -> what it was called before DiskMind moved it, when, and what the AI saw"""
    out = {}
    for r in reversed(core.history()):          # oldest first, so the latest move wins
        if r.get("undone"):
            continue
        when = r.get("finished_at") or _id_time(r.get("id", ""))
        for d in r.get("done", []):
            p = os.path.normcase(os.path.join(r["root"], d["dest"].replace("/", os.sep)))
            prev = out.get(os.path.normcase(os.path.join(r["root"], d["src"])))
            why = d.get("why") if (d.get("why") or "").startswith(("Looks like", "Reads like", "Name says")) else None
            out[p] = {"was": prev["was"] if prev else d["src"], "moved": when, "why": why}
    return out


def _id_time(rid):
    try:
        return time.mktime(time.strptime(rid[:15], "%Y%m%d-%H%M%S"))
    except ValueError:
        return None


def _walk(root, depth=0):
    try:
        with os.scandir(root) as it:
            entries = list(it)
    except OSError:
        return
    for e in entries:
        try:
            st = e.stat(follow_symlinks=False)
        except OSError:
            continue
        if getattr(st, "st_file_attributes", 0) & (0x2 | 0x4 | 0x400):      # hidden, system, links
            continue
        if e.is_dir(follow_symlinks=False):
            if depth < MAX_DEPTH and not e.name.startswith(".") and e.name.lower() not in ("node_modules", "__pycache__"):
                if not os.path.exists(os.path.join(e.path, ".git")):
                    yield from _walk(e.path, depth + 1)
        elif core.loose(e.name):
            yield e, st


def _fresh(got, f):
    """True when what was remembered about a file is still about this version of it"""
    return bool(got) and got[0] == f["size"] and abs(got[1] - f["mtime"]) < 1


def _plain(text):
    return re.sub(r"[\s_\-.()\[\],;|]+", " ", text).strip()


def _readable(f):
    """a file whose words only a reader can get at: a picture, or a PDF that turned out to hold no text"""
    if f["cloud"]:
        return False
    low = f["name"].lower()
    if f["kind"] == "Images":
        return not low.endswith((".gif", ".svg", ".ico", ".jxl", *core.RAW))
    got = Index.labels.get(f["path"])
    return low.endswith(".pdf") and _fresh(got, f) and not got[2]


def read_pictures(most=25):
    """read the words in the next few pictures and scans that haven't been read, newest first; returns how many are
    left. Called again and again in the background, so a big library fills in while the rest of Find works."""
    from . import ocr
    if not ocr.available():
        return 0
    with Index.lock:
        files = Index.files
    todo = sorted((f for f in files if _readable(f) and not _fresh(Index.words.get(f["path"]), f)), key=lambda f: -f["mtime"])
    for f in todo[:most]:
        text = ocr.read_file(f["path"])
        Index.words[f["path"]] = [f["size"], f["mtime"], text]        # nothing in it is remembered too, so it's read once
        f["words"] = _plain(text)
    if todo:
        _save_words(done=len(todo) <= most)
    return max(0, len(todo) - most)


_saved = 0.0


def _save_words(done):
    global _saved
    if done or time.time() - _saved > 60:         # the file can be large: not after every few pictures
        _save_cache()
        _saved = time.time()


def _text(f):
    words = re.sub(r"[_\-.()\[\]]+", " ", os.path.splitext(f["name"])[0])
    bits = [words, f["kind"] or ""]
    if f.get("was") and f["was"] != f["name"]:
        bits.append(re.sub(r"[_\-.()\[\]]+", " ", os.path.splitext(f["was"])[0]))
    if f.get("label"):
        bits.append(f["label"])
    bits.append(f["where"].replace(os.sep, " "))
    return ". ".join(b for b in bits if b)


def _load_cache():
    try:
        d = core.read_json(INDEX + ".json") or {}
    except (OSError, ValueError):
        d = {}
    Index.labels, Index.words = d.get("labels", {}), d.get("words", {})
    try:
        if np is None:
            raise OSError("numpy isn't installed")
        z = np.load(INDEX + "-pics.npz")
        Index.pics = {str(p): (float(s[0]), float(s[1]), e) for p, s, e in zip(z["paths"], z["sig"], z["emb"])}
    except (OSError, ValueError, KeyError):
        Index.pics = {}


def _save_cache():
    try:
        os.makedirs(core.HOME, exist_ok=True)
        core.write_json(INDEX + ".json", {"labels": Index.labels, "words": Index.words})
        if not Index.pics:                       # nothing left to remember: don't keep old pictures' details around
            if os.path.exists(INDEX + "-pics.npz"):
                os.remove(INDEX + "-pics.npz")
        else:
            paths = list(Index.pics)
            np.savez(INDEX + "-pics.tmp.npz", paths=np.array(paths), sig=np.array([Index.pics[p][:2] for p in paths], np.float64),
                     emb=np.stack([Index.pics[p][2] for p in paths]).astype(np.float16))
            os.replace(INDEX + "-pics.tmp.npz", INDEX + "-pics.npz")
    except OSError:
        pass


def build(places):
    """(re)index everything in places; quick when little has changed. Runs in the background."""
    with Index.lock:
        if Index.building:
            return
        Index.building = True
    try:
        if not Index.built:
            _load_cache()
        names = _history_names()
        files = []
        for root in places:
            base = os.path.basename(root.rstrip("\\/")) or root
            for e, st in _walk(root):
                rel = os.path.relpath(os.path.dirname(e.path), root)
                ext = os.path.splitext(e.name)[1].lower()
                h = names.get(os.path.normcase(e.path), {})
                files.append({"path": e.path, "name": e.name, "where": base if rel == "." else os.path.join(base, rel),
                              "size": st.st_size, "mtime": st.st_mtime, "kind": core.EXT.get(ext, "Other").split("/")[0],
                              "cloud": core.cloud_only(st), "was": h.get("was"), "moved": h.get("moved"), "label": h.get("why")})
                if len(files) >= MAX_FILES:
                    break
        for f in files:
            got = Index.words.get(f["path"])
            f["words"] = _plain(got[2]) if _fresh(got, f) else ""
        Index.total, Index.done = len(files), 0
        if not Index.files:                      # first time: names are searchable straight away
            with Index.lock:
                Index.files, Index.emb = files, None
        _label(files)
        emb, seen = _embed(files)
        img, has = None, None
        if Index.pics:
            img = np.zeros((len(files), 512), np.float16)
            has = np.zeros(len(files), bool)
            for i, f in enumerate(files):
                got = Index.pics.get(f["path"])
                if got and got[0] == f["size"] and abs(got[1] - f["mtime"]) < 1:
                    img[i], has[i] = got[2], True
        keep = {f["path"] for f in files}                 # forget files that are gone, and what they said
        Index.labels = {p: v for p, v in Index.labels.items() if p in keep}
        Index.words = {p: v for p, v in Index.words.items() if p in keep}
        Index.pics = {p: v for p, v in Index.pics.items() if p in keep}
        with Index.lock:
            Index.files, Index.emb, Index.img, Index.has_img, Index.built = files, emb, img, has, time.time()
            Index.seen = seen
        _save_cache()
    finally:
        Index.building = False


def _label(files):
    """what the AI sees in images and documents it hasn't looked at before (remembered between runs)"""
    try:
        from . import ai
        ai.models()
    except Exception:
        ai = None
    todo_img, todo_doc = [], []
    for f in files:
        if f["cloud"]:
            continue
        got = Index.labels.get(f["path"])
        if not f["label"] and got and got[0] == f["size"] and abs(got[1] - f["mtime"]) < 1:
            f["label"] = got[2]
        pic = Index.pics.get(f["path"])
        fresh_pic = pic and pic[0] == f["size"] and abs(pic[1] - f["mtime"]) < 1
        if ai and f["kind"] == "Images" and not f["name"].lower().endswith((".gif", ".svg", ".ico", ".jxl", *core.RAW)):
            if not fresh_pic:
                todo_img.append(f)                   # every picture gets an embedding, so words can find it
        elif ai and f["kind"] == "Documents" and not f["label"] and not _fresh(got, f):
            todo_doc.append(f)
    if not ai:
        return
    todo_img, todo_doc = todo_img[:MAX_IMAGES], todo_doc[:MAX_DOCS]
    for i in range(0, len(todo_img), 32):
        chunk = todo_img[i:i + 32]
        embs = ai.image_embeddings([f["path"] for f in chunk])
        for f, e, r in zip(chunk, embs, ai.classify_images(embs)):
            if not r:
                continue
            Index.pics[f["path"]] = (f["size"], f["mtime"], np.asarray(e, np.float16))
            if f["label"]:
                continue
            word = core.CAT_WORD.get(r["cat"].split("/")[-1], "picture")
            sub = r["subject"] if r["subject_conf"] >= core.SUBJECT_SURE and r["subject"] not in core.NOT_SUBJECTS else None
            f["label"] = "Looks like " + core.an(f"{sub} {word}" if sub and sub not in word else word)
            Index.labels[f["path"]] = [f["size"], f["mtime"], f["label"]]
        Index.done += len(chunk)
    m = ai.models()
    for f in todo_doc:
        meta, text = ai.extract_text(f["path"], limit=600)
        title = ai.title_of(meta, text)
        snippet = re.sub(r"\s+", " ", text).strip()[:300]
        f["label"] = (title + ". " if title else "") + snippet
        Index.labels[f["path"]] = [f["size"], f["mtime"], f["label"]]
        Index.done += 1
    del m


def _embed(files):
    try:
        from . import ai
        m = ai.models()
    except Exception:
        return None, {}
    out, seen = np.zeros((len(files), 384), np.float16), {}
    for i, f in enumerate(files):
        t = _text(f)[:400]
        old = Index.seen.get(t)
        out[i] = Index.emb[old] if old is not None and Index.emb is not None else m.text(t)
        seen[t] = i
    return out, seen


# ---------------------------------------------------------------- searching
def _when(q, now=None):
    """(start, end, words used) for a rough time in the query, or None"""
    now = now or dt.datetime.now()
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    ql = q.lower()
    spans = [("today", day, now), ("yesterday", day - dt.timedelta(days=1), day),
             ("this week", day - dt.timedelta(days=day.weekday()), now),
             ("last week", day - dt.timedelta(days=day.weekday() + 7), day - dt.timedelta(days=day.weekday())),
             ("this month", day.replace(day=1), now),
             ("last month", (day.replace(day=1) - dt.timedelta(days=1)).replace(day=1), day.replace(day=1)),
             ("this year", day.replace(month=1, day=1), now),
             ("last year", day.replace(year=day.year - 1, month=1, day=1), day.replace(month=1, day=1))]
    for words, a, b in spans:
        if words in ql:
            return a.timestamp(), b.timestamp(), set(words.split())
    year = re.search(r"\b(19|20)\d{2}\b", ql)
    toks = re.findall(r"[a-z]+", ql)
    month = next((MONTHS[w] for w in toks if w in MONTHS and len(w) >= 3 and (w != "may" or "in may" in ql)), None)
    if month or year:
        y = int(year.group(0)) if year else (day.year if month <= day.month else day.year - 1)
        if month:
            a = dt.datetime(y, month, 1)
            b = dt.datetime(y + (month == 12), month % 12 + 1, 1)
        else:
            a, b = dt.datetime(y, 1, 1), dt.datetime(y + 1, 1, 1)
        used = {w for w in re.findall(r"[a-z]+|\d+", ql) if w in MONTHS or (year and w == year.group(0))}
        return a.timestamp(), b.timestamp(), used
    return None


def search(q, limit=24):
    q = q.strip()
    if not q:
        return []
    with Index.lock:
        files, emb, img, has_img = Index.files, Index.emb, Index.img, Index.has_img
    if not files:
        return []
    when = _when(q)
    words = [w for w in re.findall(r"[a-z0-9]+", q.lower()) if w not in STOP and not (when and w in when[2])]
    kind = next((KINDS[w] for w in words if w in KINDS), None)
    terms = [w for w in words if w not in GENERIC]          # "screenshot" or "pdf" also match what a file is
    sem = None
    if emb is not None and terms:
        try:
            from . import ai
            qe = ai.models().text(" ".join(terms) + (f". {kind}" if kind else ""))
            sem = emb.astype(np.float32) @ qe
        except Exception:
            sem = None
    pic = None                                   # how well each picture shows what was typed, 0 to 1
    if img is not None and has_img.any() and terms:
        phrase = " ".join(w for w in re.findall(r"[a-z0-9']+", q.lower())
                          if not (when and w in when[2]) and w not in GENERIC and w not in ("find", "where", "is", "my"))
        try:
            from . import ai
            if len(phrase.replace(" ", "")) >= 3 and ai.can_search_images():      # "cv" means nothing to a picture model
                pic = _picture_match(img, has_img, phrase, ai)
        except Exception:
            pic = None
    out = []
    for i, f in enumerate(files):
        own = " " + re.sub(r"[_\-.()\[\],]+", " ", " ".join(x for x in (f["name"], f.get("was") or "", f.get("label") or "") if x).lower()) + " "
        inside = f" {f.get('words') or ''} ".lower()
        where = " " + re.sub(r"[_\-.()\[\]]+", " ", f["where"].lower()) + " "
        hit = lambda t, s: bool(re.search(rf"(?<![a-z0-9]){re.escape(t)}(s|es)?(?![a-z0-9])", s)) if len(t) <= 4 else t in s  # "car" isn't "cardano"
        kw = sum(1 if hit(t, own) or hit(t, inside) else 0.5 if hit(t, where) else 0 for t in terms) / len(terms) if terms else 0
        s = 0.6 * kw
        if sem is not None:
            s += 0.5 * max(0.0, (float(sem[i]) - 0.2) / 0.5)
        if pic is not None and pic[i] >= PIC_MIN:
            s += 0.35 + 0.8 * float(pic[i])       # a picture that shows it is a match on its own
        if kind:
            if f["kind"] != kind:
                continue                     # "video" means videos
            s += 0.2
        if when:
            if not when[0] <= f["mtime"] < when[1]:
                continue
            s += 0.25
        if not terms:
            s += 0.3 + min(0.1, max(0.0, f["mtime"] - time.time() + 3e7) / 3e8)    # just a kind or a time: newest first
        if s > 0.32:
            out.append((s, i, pic is not None and pic[i] >= PIC_MIN))
    out.sort(reverse=True)
    res = []
    for s, i, seen in out:
        if len(res) == limit:
            break
        f = files[i]
        if not os.path.lexists(f["path"]):       # deleted or moved since DiskMind last looked
            continue
        why = []
        if seen:
            why.append("The picture matches what you typed")
        if f.get("was") and f["was"] != f["name"]:
            why.append(f"Was called {f['was']}" + (f", tidied {_ago(f['moved'])}" if f.get("moved") else ""))
        said = _quote(f.get("words"), terms)
        if said:
            why.append(f"It says “{said}”")
        if f.get("label"):
            why.append(f["label"][:120])
        res.append({"path": f["path"], "name": f["name"], "where": f["where"].replace(os.sep, " › "), "size": f["size"],
                    "mtime": f["mtime"], "kind": f["kind"], "open": f["kind"] in OPENS, "why": ". ".join(why), "score": round(s, 3)})
    return res


def _quote(words, terms):
    """the few words around the first match inside a picture, to show why it was found"""
    at = [m.start() for m in (re.search(rf"(?<![a-z0-9]){re.escape(t)}", (words or "").lower()) for t in terms) if m]
    if not at:
        return ""
    a = max(0, min(at) - 30)
    a = words.find(" ", a) + 1 if a else 0
    b = a + 90
    return ("… " if a else "") + (words[a:b].rsplit(" ", 1)[0] + " …" if len(words) > b else words[a:])


PIC_MIN = 0.12
BANK = [f"a photo of a {s}" for s in
        ("cat dog bird horse car motorbike football game character cartoon logo text chart map phone laptop website "
         "shoes clothes food drink sky sunset beach mountain city street building room forest flower tree snow person "
         "woman man child group selfie face crowd stage guitar camera money receipt ticket document letter poster "
         "button icon pattern texture painting sketch robot weapon planet water boat plane train tattoo watch skull "
         "monster dragon trophy flag coin code calendar monkey bear lion fish insect baby wedding party desk kitchen").split()] + \
       ["a screenshot", "a page of text", "a meme", "a drawing", "a 3d render", "a plain background", "pixel art", "a diagram",
        "a screenshot of a website", "a screenshot of an app", "a screenshot of a chat", "a spreadsheet", "a table of numbers", "a form"]


def _picture_match(img, has, phrase, ai):
    """0 to 1 per file: how much better the words describe each picture than everyday descriptions do.
    Comparing with a bank of descriptions, rather than with the other pictures, means a search with
    no real match finds nothing, instead of whatever pictures are most average."""
    m = ai.models()
    if Index.bank is None:
        Index.bank = m.clip_text(BANK)
    q = m.clip_text([f"a photo of {phrase}"])[0]
    bank = Index.bank[(Index.bank @ q) < 0.9]           # leave out descriptions that say the same thing
    x = img.astype(np.float32)
    logits = 100 * np.concatenate([(x @ q)[:, None], x @ bank.T], 1)
    logits -= logits.max(1, keepdims=True)
    p = np.exp(logits[:, 0]) / np.exp(logits).sum(1)
    return np.where(has, p, 0)


def _ago(t):
    if not t:
        return ""
    d = dt.datetime.fromtimestamp(t)
    days = (dt.datetime.now() - d).days
    return "today" if days < 1 else "yesterday" if days < 2 else d.strftime("%d %b").lstrip("0")


def status():
    return {"files": len(Index.files), "building": Index.building, "done": Index.done, "total": Index.total,
            "built": Index.built, "ai": Index.emb is not None, "pictures": int(Index.has_img.sum()) if Index.has_img is not None else 0}
