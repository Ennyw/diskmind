"""DiskMind's content understanding: two small, free models that run on your own computer.

Images    -> CLIP ViT-B/32 (openai/clip-vit-base-patch32): category + a short subject for naming
Documents -> text from PDF/Word/txt, embedded with all-MiniLM-L6-v2: category + a title for naming
Memory    -> every file you correct becomes a training example; a small classifier on top of the
             embeddings then sorts the next files the way you do.

Two ways to run the same models:
  onnx   ONNX Runtime with the converted models in a `models` folder (what the Windows app ships:
         about 110 MB, runs on any processor, no download, no PyTorch)
  torch  PyTorch + transformers, downloading the original models once from Hugging Face (running from source)
Set DISKMIND_BACKEND=torch or onnx to choose; otherwise DiskMind uses onnx when it can.
"""
import hashlib
import json
import logging
import os
import re
import sys
import threading
import warnings

import numpy as np
from PIL import Image

warnings.filterwarnings("ignore")
logging.getLogger("pypdf").setLevel(logging.ERROR)
try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass
Image.MAX_IMAGE_PIXELS = 200_000_000


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


from .core import picture_formats, write_json  # noqa: E402
from .home import HOME as DISKMIND_HOME  # noqa: E402  (~/.diskmind, moved from ~/.mise if needed)
CLIP_ID, TEXT_ID = "openai/clip-vit-base-patch32", "sentence-transformers/all-MiniLM-L6-v2"

# ---------------------------------------------------------------- what DiskMind asks the models
IMAGE_CATS = {
    "Images/Memes": ["a meme with text on top of a picture", "a funny internet meme", "a reaction image",
                     "a two-panel meme with captions", "a photo of a famous person with a funny caption"],
    "Images/Artwork": ["digital art", "a drawing or illustration", "a graphic design poster", "an anime illustration",
                       "an AI generated digital painting", "a fantasy scene painting"],
    "Images/Characters & avatars": ["a cartoon character portrait", "a profile picture avatar", "an NFT profile picture",
                                    "a pixel art character", "a 3d render of a cartoon character"],
    "Images/Logos & icons": ["a logo", "an app icon", "a simple emblem on a plain background", "a company wordmark",
                             "a circular logo badge", "a stylised text logo on a black background"],
    "Images/Photos": ["a photo taken with a phone camera", "a photograph of people", "a photograph of a place",
                      "a photograph of objects on a table", "a photograph of a room"],
    "Images/Screenshots": ["a screenshot of a computer screen", "a screenshot of a phone app", "a screenshot of a video game",
                           "a screenshot of a website", "a screenshot of a tweet or social media post", "a screenshot of a chat"],
    "Images/Documents & receipts": ["a photo of a document", "a receipt", "a scanned page of text", "a ticket or booking confirmation"],
    "Images/Thumbnails & banners": ["a youtube thumbnail", "a social media banner", "an advert with big text",
                                    "a promotional graphic announcing an event", "a poster with a big title"],
    "Images/Products": ["a product photo on a white background", "an item for sale", "a product mockup"],
    "Images/Backgrounds & textures": ["a seamless pattern", "a background texture", "a plain gradient background",
                                      "a desktop wallpaper", "a sky full of clouds", "a repeating pattern of leaves or objects",
                                      "an old paper texture", "a marble texture"],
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


def prompts_hash():
    """fingerprint of the questions above: converted label embeddings must match them"""
    blob = json.dumps([IMAGE_CATS, SUBJECTS, DOC_CATS], sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()[:16]


# CLIP's own image preparation: shortest side to 224 (bicubic), centre crop, scale, normalise
CLIP_MEAN = np.array([0.48145466, 0.4578275, 0.40821073], np.float32)
CLIP_STD = np.array([0.26862954, 0.26130258, 0.27577711], np.float32)


def clip_pixels(im):
    w, h = im.size
    s = 224 / min(w, h)
    im = im.resize((max(224, int(w * s)), max(224, int(h * s))), Image.BICUBIC)   # int(), as transformers does
    w, h = im.size
    left, top = (w - 224) // 2, (h - 224) // 2
    a = np.asarray(im.crop((left, top, left + 224, top + 224)), np.float32) / 255.0
    return ((a - CLIP_MEAN) / CLIP_STD).transpose(2, 0, 1)


def softmax(x):
    e = np.exp(x - x.max())
    return e / e.sum()


def normalize(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-12)


# ---------------------------------------------------------------- where the converted models live
def models_dir():
    places = [os.environ.get("DISKMIND_MODELS")]
    if getattr(sys, "frozen", False):
        places.append(os.path.join(os.path.dirname(sys.executable), "models"))
    places.append(os.path.join(DISKMIND_HOME, "models"))
    for p in places:
        if p and os.path.isfile(os.path.join(p, "labels.npz")):
            return p
    return None


ONNX_FILES = ("clip_visual.onnx", "minilm.onnx", "minilm_tokenizer.json", "labels.npz")


def _onnx_possible():
    d = models_dir()
    if not d or not all(os.path.isfile(os.path.join(d, f)) for f in ONNX_FILES):
        return False
    try:
        import onnxruntime  # noqa: F401
        import tokenizers  # noqa: F401
    except ImportError:
        return False
    return True


BACKEND = os.environ.get("DISKMIND_BACKEND") or ("onnx" if _onnx_possible() else "torch")

if BACKEND == "torch":
    try:   # optional ~/.diskmind/config.json: {"hf_home": "D:/models"} to keep the ~700 MB of models off drive C:
        _cfg = read_json(os.path.join(DISKMIND_HOME, "config.json"))
        if _cfg.get("hf_home"):
            os.environ.setdefault("HF_HOME", _cfg["hf_home"])
    except (OSError, ValueError):
        pass
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
    _hub = os.path.join(os.environ.get("HF_HOME") or os.path.join(os.path.expanduser("~"), ".cache", "huggingface"), "hub")
    if all(os.path.isdir(os.path.join(_hub, d)) for d in
           ("models--openai--clip-vit-base-patch32", "models--sentence-transformers--all-MiniLM-L6-v2")):
        os.environ.setdefault("HF_HUB_OFFLINE", "1")      # models already downloaded: never touch the network
    MODELS_READY = os.environ.get("HF_HUB_OFFLINE") == "1"
    import torch      # ImportError here means "no AI": DiskMind then sorts by file type only
else:
    MODELS_READY = True


# ---------------------------------------------------------------- the two backends
def load_tokenizer(path, limit):
    """something with encode(text) that never gives more than limit tokens, from tokenizers 0.x or 1.x"""
    import tokenizers
    tok = tokenizers.Tokenizer.from_file(path)
    if hasattr(tok, "compile"):                 # 1.0 split the settings from the thing that reads text
        tok.truncation, tok.padding = tokenizers.Truncation(max_length=limit), None
        return tok.compile()
    tok.enable_truncation(limit)
    tok.no_padding()
    return tok


class OnnxModels:
    def __init__(self):
        import onnxruntime as ort
        d = models_dir()
        opts = ort.SessionOptions()
        opts.log_severity_level = 3
        cpu = ["CPUExecutionProvider"]
        self.vis = ort.InferenceSession(os.path.join(d, "clip_visual.onnx"), opts, providers=cpu)
        self.txt = ort.InferenceSession(os.path.join(d, "minilm.onnx"), opts, providers=cpu)
        self.tok = load_tokenizer(os.path.join(d, "minilm_tokenizer.json"), 256)
        lab = np.load(os.path.join(d, "labels.npz"))
        if str(lab["prompts"]) != prompts_hash():
            raise ImportError("the converted models were made for different categories: convert them again")
        self.image_cats, self.cat_emb = list(lab["image_cats"]), lab["cat_emb"]
        self.subj_emb = lab["subj_emb"]
        self.doc_cats, self.doc_emb = list(lab["doc_cats"]), lab["doc_emb"]
        self.ctxt = self.ctok = None            # CLIP's text encoder, for Find; optional, so older model folders still work
        if all(os.path.isfile(os.path.join(d, f)) for f in ("clip_text.onnx", "clip_tokenizer.json")):
            self.ctxt = ort.InferenceSession(os.path.join(d, "clip_text.onnx"), opts, providers=cpu)
            self.ctok = load_tokenizer(os.path.join(d, "clip_tokenizer.json"), 77)

    def clip_text(self, texts):
        """CLIP embeddings for short phrases: the same space as images, so words can find pictures"""
        if self.ctxt is None:
            raise ImportError("this copy of DiskMind has no CLIP text encoder")
        out = []
        for t in texts:
            enc = self.ctok.encode(t)
            e = self.ctxt.run(None, {"input_ids": np.array([enc.ids], np.int64),
                                     "attention_mask": np.array([enc.attention_mask], np.int64)})[0][0]
            out.append(e / np.linalg.norm(e))
        return np.stack(out)

    def images(self, pil_images):
        x = np.stack([clip_pixels(im) for im in pil_images])
        return self.vis.run(None, {"pixel_values": x})[0]

    def text(self, s):
        enc = self.tok.encode(s)
        feed = {"input_ids": np.array([enc.ids], np.int64), "attention_mask": np.array([enc.attention_mask], np.int64),
                "token_type_ids": np.array([enc.type_ids], np.int64)}
        return self.txt.run(None, feed)[0][0]


class TorchModels:
    def __init__(self):
        from transformers import AutoModel, AutoTokenizer, CLIPModel, CLIPProcessor
        self.dev = "cuda" if torch.cuda.is_available() else "cpu"
        self.clip = _load(CLIPModel, CLIP_ID).to(self.dev).eval()
        self.proc = _load(CLIPProcessor, CLIP_ID)
        self.tok = _load(AutoTokenizer, TEXT_ID)
        self.lm = _load(AutoModel, TEXT_ID).to(self.dev).eval()
        self.image_cats = list(IMAGE_CATS)
        self.cat_emb = normalize(np.stack([self.clip_text(IMAGE_CATS[c]).mean(0) for c in self.image_cats]))
        self.subj_emb = self.clip_text([f"a picture of a {s}" for s in SUBJECTS])
        self.doc_cats = list(DOC_CATS)
        self.doc_emb = np.stack([self.text(DOC_CATS[c]) for c in self.doc_cats])

    def clip_text(self, texts):
        with torch.no_grad():
            t = self.proc(text=texts, return_tensors="pt", padding=True).to(self.dev)
            e = self.clip.get_text_features(**t)
            e = getattr(e, "pooler_output", e)
            return torch.nn.functional.normalize(e, dim=-1).cpu().numpy()

    def images(self, pil_images):
        with torch.no_grad():
            e = self.clip.get_image_features(**self.proc(images=pil_images, return_tensors="pt").to(self.dev))
            return torch.nn.functional.normalize(getattr(e, "pooler_output", e), dim=-1).cpu().numpy()

    def text(self, s):
        with torch.no_grad():
            b = self.tok([s], padding=True, truncation=True, max_length=256, return_tensors="pt").to(self.dev)
            h = self.lm(**b).last_hidden_state
            mask = b["attention_mask"].unsqueeze(-1)
            e = (h * mask).sum(1) / mask.sum(1)
            return torch.nn.functional.normalize(e, dim=-1)[0].cpu().numpy()


def _load(cls, repo):
    """use the local copy if there is one; download once otherwise"""
    try:
        return cls.from_pretrained(repo, local_files_only=True)
    except OSError:
        return cls.from_pretrained(repo)


_models = None
_loading = threading.Lock()        # tidying and Find both ask at start-up: load one copy, not two


def models():
    global _models
    with _loading:
        if _models is None:
            try:
                _models = OnnxModels() if BACKEND == "onnx" else TorchModels()
            except ImportError:
                raise
            except Exception as e:       # damaged model files, no memory, no connection for the first download
                raise ImportError(f"the AI models couldn't be loaded: {e}") from e
    return _models


def clip():                 # kept for callers that load the models up front
    return models()


def text_model():
    return models()


# ---------------------------------------------------------------- images
def image_embeddings(paths, batch=16, progress=None):
    """CLIP embedding per path (None if the image can't be read)"""
    m = models()
    out = [None] * len(paths)
    for i in range(0, len(paths), batch):
        imgs, idx = [], []
        for j, path in enumerate(paths[i:i + batch]):
            try:
                with Image.open(path, formats=picture_formats()) as im:          # closed straight away, so files can be moved later
                    im.seek(0)
                    im.thumbnail((448, 448))
                    imgs.append(im.convert("RGB")); idx.append(i + j)
            except Exception:
                pass
        if imgs:
            e = m.images(imgs)
            for k, j in enumerate(idx):
                out[j] = e[k]
        if progress:
            progress(min(i + batch, len(paths)))
    return out


def can_search_images():
    """True when words can be matched against pictures (CLIP's text encoder is here)"""
    try:
        m = models()
    except Exception:
        return False
    return getattr(m, "ctxt", True) is not None


def nearest(queries, refs):
    """for each query embedding, (index of the most similar ref, cosine similarity)"""
    sims = np.stack(queries) @ np.stack(refs).T
    return [(int(row.argmax()), float(row.max())) for row in sims]


def classify_images(embs):
    m = models()
    res = []
    for e in embs:
        if e is None:
            res.append(None); continue
        probs = softmax(100 * (m.cat_emb @ e))
        top = int(probs.argmax())
        alts = [m.image_cats[int(i)] for i in np.argsort(-probs)[:4]]
        sp = softmax(100 * (m.subj_emb @ e))
        res.append({"cat": m.image_cats[top], "conf": float(probs[top]),
                    "subject": SUBJECTS[int(sp.argmax())], "subject_conf": float(sp.max()), "alts": alts})
    return res


# ---------------------------------------------------------------- documents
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
    m = models()
    res, embs = [], []
    for n, path in enumerate(paths):
        if progress:
            progress(n)
        meta, text = extract_text(path)
        if len(text.strip()) < 20:
            res.append(None); embs.append(None); continue
        e = m.text(text[:1500])
        probs = softmax(20 * (m.doc_emb @ e))
        top = int(probs.argmax())
        alts = [m.doc_cats[int(i)] for i in np.argsort(-probs)[:4]]
        res.append({"cat": m.doc_cats[top], "conf": float(probs[top]), "title": title_of(meta, text), "alts": alts})
        embs.append(e)
    return res, embs


def safe_name(s, n=40):
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", s).strip(" .")
    return s[:n].rstrip(" .")


# ---------------------------------------------------------------- memory: learn from where you put things
MEMORY = os.path.join(DISKMIND_HOME, "memory.json")


def load_memory():
    if os.path.exists(MEMORY):
        try:
            return {"image": [], "doc": [], **read_json(MEMORY)}
        except (ValueError, TypeError):          # damaged: sort without it, but keep the file to look at
            os.replace(MEMORY, MEMORY + ".damaged")
    return {"image": [], "doc": []}


def save_memory(mem):
    write_json(MEMORY, mem)


def memory_stats():
    mem = load_memory()
    return {"examples": len(mem["image"]) + len(mem["doc"]),
            "folders": len({x["label"] for k in mem for x in mem[k]})}


class SoftmaxClassifier:
    """multinomial logistic regression with L2, fitted by gradient descent: what DiskMind learns from your corrections.
    Small and dependency-free; same interface as scikit-learn's (classes_, predict_proba)."""

    def __init__(self, X, y, C=4.0, iters=1500, lr=4.0):
        self.classes_ = np.array(sorted(set(y)))
        index = {c: i for i, c in enumerate(self.classes_)}
        X = np.asarray(X, np.float64)
        Y = np.eye(len(self.classes_))[[index[v] for v in y]]
        n, d = X.shape
        lam = 1.0 / (C * n)
        W, b = np.zeros((d, len(self.classes_))), np.zeros(len(self.classes_))
        vW, vb = np.zeros_like(W), np.zeros_like(b)
        for _ in range(iters):
            Z = X @ W + b
            Z -= Z.max(1, keepdims=True)
            Pr = np.exp(Z)
            Pr /= Pr.sum(1, keepdims=True)
            G = (Pr - Y) / n
            vW = .9 * vW - lr * (X.T @ G + lam * W)
            vb = .9 * vb - lr * G.sum(0)
            W += vW
            b += vb
        self.W, self.b = W, b

    def predict_proba(self, X):
        Z = np.asarray(X, np.float64) @ self.W + self.b
        Z -= Z.max(1, keepdims=True)
        Pr = np.exp(Z)
        return Pr / Pr.sum(1, keepdims=True)


def learned_classifier(examples):
    """a classifier on your corrections, once there are at least 2 folders with 3+ examples each"""
    from collections import Counter
    labels = Counter(x["label"] for x in examples)
    keep = [x for x in examples if labels[x["label"]] >= 3]
    if len({x["label"] for x in keep}) < 2:
        return None
    return SoftmaxClassifier([x["emb"] for x in keep], [x["label"] for x in keep])
