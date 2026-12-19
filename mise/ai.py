"""Mise's content understanding: free, local models; runs on the GPU if there is one.

Images    -> CLIP (openai/clip-vit-base-patch32): category + a short subject for naming
Documents -> text from PDF/Word/txt, embedded with all-MiniLM-L6-v2: category + a title for naming
Memory    -> every file you leave in (or move into) a sorted folder becomes a training example;
             a small classifier on top of the embeddings then sorts the next files like you do.
"""
import json
import os
import re
import warnings

def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


MISE_HOME = os.environ.get("MISE_HOME") or os.path.join(os.path.expanduser("~"), ".mise")
try:   # optional ~/.mise/config.json: {"hf_home": "D:/models"} to keep the ~700 MB of models off drive C:
    _cfg = read_json(os.path.join(MISE_HOME, "config.json"))
    if _cfg.get("hf_home"):
        os.environ.setdefault("HF_HOME", _cfg["hf_home"])
except (OSError, ValueError):
    pass
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
_hub = os.path.join(os.environ.get("HF_HOME") or os.path.join(os.path.expanduser("~"), ".cache", "huggingface"), "hub")
if all(os.path.isdir(os.path.join(_hub, d)) for d in
       ("models--openai--clip-vit-base-patch32", "models--sentence-transformers--all-MiniLM-L6-v2")):
    os.environ.setdefault("HF_HUB_OFFLINE", "1")      # models already downloaded: never touch the network
MODELS_READY = os.environ.get("HF_HUB_OFFLINE") == "1"
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
warnings.filterwarnings("ignore")
import logging
logging.getLogger("pypdf").setLevel(logging.ERROR)

import numpy as np
import torch
from PIL import Image

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass
Image.MAX_IMAGE_PIXELS = 200_000_000
DEV = "cuda" if torch.cuda.is_available() else "cpu"
CLIP_ID, TEXT_ID = "openai/clip-vit-base-patch32", "sentence-transformers/all-MiniLM-L6-v2"


def _load(cls, repo):
    """use the local copy if there is one; download once otherwise"""
    try:
        return cls.from_pretrained(repo, local_files_only=True)
    except OSError:
        return cls.from_pretrained(repo)

IMAGE_CATS = {
    "Images/Memes": ["a meme with text on top of a picture", "a funny internet meme", "a reaction image"],
    "Images/Artwork": ["digital art", "a drawing or illustration", "a graphic design poster", "an anime illustration"],
    "Images/Logos & icons": ["a logo", "an app icon", "a simple emblem on a plain background"],
    "Images/Photos": ["a photo taken with a phone camera", "a photograph of people", "a photograph of a place"],
    "Images/Screenshots": ["a screenshot of a computer screen", "a screenshot of a phone app", "a screenshot of a video game",
                           "a screenshot of a website"],
    "Images/Documents & receipts": ["a photo of a document", "a receipt", "a scanned page of text", "a ticket or booking confirmation"],
    "Images/Thumbnails & banners": ["a youtube thumbnail", "a social media banner", "an advert with big text"],
    "Images/Products": ["a product photo on a white background", "an item for sale"],
}
SUBJECTS = ("cat dog bird horse car motorbike football basketball game controller character anime cartoon logo text "
            "chart map phone laptop website chat messages shoes clothes jacket food pizza burger drink sky sunset beach "
            "mountain city street building house room bedroom forest flower tree snow person woman man child group selfie "
            "face crowd stage concert guitar microphone camera money receipt ticket invoice document letter form poster "
            "flyer banner thumbnail button icon pattern texture abstract art painting sketch 3d render robot weapon "
            "spaceship planet moon star fire water ocean boat plane train bike skateboard tattoo sneakers watch jewellery "
            "makeup hair skull monster zombie dragon soldier police doctor school classroom gym trophy flag coin crypto "
            "stock chart code terminal calendar").split()
DOC_CATS = {
    "Documents/Invoices & receipts": "an invoice, receipt, order confirmation or bill with prices and totals",
    "Documents/School & college": "college or school coursework, an assignment, essay, lecture notes or exam",
    "Documents/CV & jobs": "a CV, resume, cover letter or job application",
    "Documents/Money & bank": "a bank statement, payslip, tax document or financial account",
    "Documents/Tickets & bookings": "a ticket, booking, reservation or travel itinerary",
    "Documents/Letters & forms": "an official letter, form, contract or agreement",
    "Documents/Guides & manuals": "a manual, guide, tutorial or instructions",
    "Documents/Notes": "personal notes, a to-do list, ideas or a short text",
    "Documents/Work & projects": "a business plan, whitepaper, litepaper, pitch deck, project proposal, crypto, token or startup document",
    "Documents/Writing & scripts": "a story, script, episode, screenplay, draft chapter or creative writing",
}

_clip = _text = None


def clip():
    global _clip
    if _clip is None:
        from transformers import CLIPModel, CLIPProcessor
        m = _load(CLIPModel, CLIP_ID).to(DEV).eval()
        p = _load(CLIPProcessor, CLIP_ID)
        with torch.no_grad():
            def emb(texts):
                t = p(text=texts, return_tensors="pt", padding=True).to(DEV)
                e = m.get_text_features(**t)
                e = getattr(e, "pooler_output", e)
                return torch.nn.functional.normalize(e, dim=-1)
            cats = list(IMAGE_CATS)
            cat_emb = torch.stack([emb(IMAGE_CATS[c]).mean(0) for c in cats])
            cat_emb = torch.nn.functional.normalize(cat_emb, dim=-1)
            subj_emb = emb([f"a picture of a {s}" for s in SUBJECTS])
        _clip = (m, p, cats, cat_emb, subj_emb)
    return _clip


def text_model():
    global _text
    if _text is None:
        from transformers import AutoModel, AutoTokenizer
        tok = _load(AutoTokenizer, TEXT_ID)
        m = _load(AutoModel, TEXT_ID).to(DEV).eval()
        _text = (tok, m)
        cats = list(DOC_CATS)
        _text = (tok, m, cats, embed_text([DOC_CATS[c] for c in cats]))
    return _text


def embed_text(texts):
    tok, m = _text[0], _text[1]
    with torch.no_grad():
        b = tok(texts, padding=True, truncation=True, max_length=256, return_tensors="pt").to(DEV)
        h = m(**b).last_hidden_state
        mask = b["attention_mask"].unsqueeze(-1)
        e = (h * mask).sum(1) / mask.sum(1)
        return torch.nn.functional.normalize(e, dim=-1)


def image_embeddings(paths, batch=16, progress=None):
    """CLIP embedding per path (None if the image can't be read)"""
    m, p, *_ = clip()
    out = [None] * len(paths)
    for i in range(0, len(paths), batch):
        imgs, idx = [], []
        for j, path in enumerate(paths[i:i + batch]):
            try:
                with Image.open(path) as im:          # closed straight away, so files can be moved later
                    im.seek(0)
                    im.thumbnail((448, 448))
                    imgs.append(im.convert("RGB")); idx.append(i + j)
            except Exception:
                pass
        if imgs:
            with torch.no_grad():
                e = m.get_image_features(**p(images=imgs, return_tensors="pt").to(DEV))
                e = torch.nn.functional.normalize(getattr(e, "pooler_output", e), dim=-1).cpu()
            for k, j in enumerate(idx):
                out[j] = e[k]
        if progress:
            progress(min(i + batch, len(paths)))
    return out


def classify_images(embs):
    _, _, cats, cat_emb, subj_emb = clip()
    res = []
    for e in embs:
        if e is None:
            res.append(None); continue
        e = e.to(DEV)
        probs = torch.softmax(100 * cat_emb @ e, 0)
        top = int(probs.argmax())
        subj = SUBJECTS[int((subj_emb @ e).argmax())]
        alts = [cats[int(i)] for i in probs.argsort(descending=True)[:4]]
        res.append({"cat": cats[top], "conf": float(probs[top]), "subject": subj, "alts": alts})
    return res


def extract_text(path, limit=3000):
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".pdf":
            from pypdf import PdfReader
            with open(path, "rb") as f:
                r = PdfReader(f)
                meta = (r.metadata.title or "") if r.metadata else ""
                text = "\n".join((pg.extract_text() or "") for pg in r.pages[:3])
            return meta, text[:limit]
        if ext == ".docx":
            import docx
            d = docx.Document(path)
            return d.core_properties.title or "", "\n".join(p.text for p in d.paragraphs)[:limit]
        if ext in (".txt", ".md", ".csv", ".log"):
            with open(path, encoding="utf-8", errors="ignore") as f:
                return "", f.read(limit)
    except Exception:
        pass
    return "", ""


def title_of(meta, text):
    if meta and len(meta.strip()) > 3 and not re.match(r"^(untitled|microsoft word|document)", meta.strip(), re.I):
        return meta.strip()
    for line in text.splitlines():
        line = re.sub(r"\s+", " ", line).strip()
        if 4 <= len(line) <= 70 and sum(c.isalpha() for c in line) > len(line) * 0.6:
            return line
    return ""


def doc_infos(paths, progress=None):
    tok, m, cats, cat_emb = text_model()
    res, embs = [], []
    for n, path in enumerate(paths):
        if progress:
            progress(n)
        meta, text = extract_text(path)
        if len(text.strip()) < 20:
            res.append(None); embs.append(None); continue
        e = embed_text([text[:1500]])[0]
        sims = cat_emb @ e
        probs = torch.softmax(sims * 20, 0)
        top = int(probs.argmax())
        alts = [cats[int(i)] for i in probs.argsort(descending=True)[:4]]
        res.append({"cat": cats[top], "conf": float(probs[top]), "title": title_of(meta, text), "alts": alts})
        embs.append(e.cpu())
    return res, embs


def safe_name(s, n=40):
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", s).strip(" .")
    return s[:n].rstrip(" .")


# ---------------- memory: learn from where you put things ----------------
MEMORY = os.path.join(MISE_HOME, "memory.json")


def load_memory():
    if os.path.exists(MEMORY):
        return read_json(MEMORY)
    return {"image": [], "doc": []}


def save_memory(mem):
    os.makedirs(MISE_HOME, exist_ok=True)
    tmp = MEMORY + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(mem, f)
    os.replace(tmp, MEMORY)


def memory_stats():
    mem = load_memory()
    return {"examples": len(mem["image"]) + len(mem["doc"]),
            "folders": len({x["label"] for k in mem for x in mem[k]})}


def learned_classifier(examples):
    """logistic regression on embeddings once there are at least 2 folders with 3+ examples each"""
    from collections import Counter
    labels = Counter(x["label"] for x in examples)
    keep = [x for x in examples if labels[x["label"]] >= 3]
    if len({x["label"] for x in keep}) < 2:
        return None
    from sklearn.linear_model import LogisticRegression
    clf = LogisticRegression(max_iter=2000, C=4.0)
    clf.fit(np.array([x["emb"] for x in keep]), [x["label"] for x in keep])
    return clf
