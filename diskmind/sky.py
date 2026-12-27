"""Sky: every file as a star, placed so that files about the same thing sit together.

Find already knows what each file is about (a list of 384 numbers from the small text model). This squeezes
those into two dimensions with t-SNE, which cares about one thing: files that were close stay close. The
clusters it makes are then named after the words their files share. It's all numpy on this computer, takes a few
seconds, and is kept until the files change.
"""
import os
import re
import threading
from collections import Counter

try:
    import numpy as np
except ImportError:
    np = None

from . import find

LANDMARKS = 1400                 # files laid out exactly; any others are placed among the ones they're most like
MAX_STARS = 12000                # newest first; a browser stays smooth with this many
STEPS = 420
DULL = set("your you dear our this was were has have will page looks pack thing copy final new untitled document image file img dsc scan the and for with from looks like reads name says "
           "picture photo images documents videos audio archives installers other downloads desktop pictures music "
           "january february march april may june july august september october november december "
           "jan feb mar apr jun jul aug sep sept oct nov dec txt pdf png jpg jpeg docx".split())


class Sky:
    lock = threading.Lock()
    built = None                 # the Find index this was made from
    stars, groups, left_out = [], [], 0
    working = False


def _spread(x, steps=STEPS, seed=7):
    """t-SNE: x [n, d] of unit vectors to [n, 2], with files that are alike close together"""
    n = len(x)
    if n < 4:
        return np.array([[0, 0], [1, 0], [0, 1]], np.float32)[:n]
    d = np.maximum(0, 2 - 2 * (x @ x.T)).astype(np.float32)
    np.fill_diagonal(d, np.inf)
    # give every file the same number of neighbours it "feels", however crowded its part of the sky is
    want, lo, hi, beta = np.log(min(22.0, (n - 1) / 3)), np.zeros(n), np.full(n, np.inf), np.ones(n) * 8
    near = d.min(1, keepdims=True)
    for _ in range(40):
        p = np.exp(-(d - near) * beta[:, None])
        p[~np.isfinite(d)] = 0
        s = p.sum(1)
        ent = np.log(s) + beta * (np.where(np.isfinite(d), d - near, 0) * p).sum(1) / s
        up = ent > want
        lo, hi = np.where(up, beta, lo), np.where(up, hi, beta)
        beta = np.where(np.isinf(hi), beta * 2, (lo + hi) / 2)
    p = p / s[:, None]
    p = np.maximum((p + p.T) / (2 * n), 1e-12).astype(np.float32)
    # start from the two directions the files differ in most, so the same files always give the same sky
    c = x - x.mean(0)
    _, _, v = np.linalg.svd(c, full_matrices=False)
    y = (c @ v[:2].T).astype(np.float32)
    y = y / (y.std() + 1e-9) * 1e-2 + np.random.default_rng(seed).normal(0, 1e-4, (n, 2)).astype(np.float32)
    vel, gain, rate = np.zeros_like(y), np.ones_like(y), max(50.0, n / 6)
    for i in range(steps):
        sq = (y ** 2).sum(1)
        q = 1 / (1 + np.maximum(0, sq[:, None] + sq[None] - 2 * y @ y.T))
        np.fill_diagonal(q, 0)
        w = (p * (8 if i < 90 else 1) - q / q.sum()) * q
        grad = 4 * (w.sum(1)[:, None] * y - w @ y)
        gain = np.clip(np.where(np.sign(grad) != np.sign(vel), gain + .2, gain * .8), .01, None)
        vel = (.5 if i < 90 else .8) * vel - rate * gain * grad
        y = y + vel
        y -= y.mean(0)
    return y


def _place(x):
    """positions for every file, from -1 to 1"""
    n = len(x)
    if n <= LANDMARKS:
        y = _spread(x)
    else:
        pick = np.sort(np.random.default_rng(3).choice(n, LANDMARKS, replace=False))
        y0, y = _spread(x[pick]), np.zeros((n, 2), np.float32)
        for a in range(0, n, 2000):
            sim = x[a:a + 2000] @ x[pick].T
            top = np.argpartition(-sim, 5, axis=1)[:, :5]
            w = np.exp(12 * (np.take_along_axis(sim, top, 1) - 1))
            y[a:a + 2000] = (y0[top] * w[..., None]).sum(1) / w.sum(1, keepdims=True)
        rest = np.setdiff1d(np.arange(n), pick)
        y[rest] += np.random.default_rng(5).normal(0, .012 * np.abs(y0).max(), (len(rest), 2))
        y[pick] = y0
    y = y - (y.max(0) + y.min(0)) / 2
    return y / (np.abs(y).max() + 1e-9)


def _clusters(y):
    """a group number per star, by growing outwards through close neighbours; -1 for a star on its own"""
    n = len(y)
    who = np.full(n, -1)
    if n < 6:
        return who
    m = min(n, 4000)                             # judge closeness on a sample when there are thousands
    ref = y if n == m else y[np.random.default_rng(1).choice(n, m, replace=False)]
    kth = np.concatenate([np.partition(((y[a:a + 1000, None] - ref[None]) ** 2).sum(2), 4, axis=1)[:, 4] for a in range(0, n, 1000)])
    reach = np.median(kth) * 7
    cell = float(np.sqrt(reach)) or 1.0
    grid = {}
    for i, (a, b) in enumerate(np.floor(y / cell).astype(int)):
        grid.setdefault((a, b), []).append(i)
    g = 0
    for s in range(n):
        if who[s] >= 0 or kth[s] > reach:
            continue
        stack = [s]
        who[s] = g
        while stack:
            i = stack.pop()
            a, b = np.floor(y[i] / cell).astype(int)
            for j in (j for da in (-1, 0, 1) for db in (-1, 0, 1) for j in grid.get((a + da, b + db), ())):
                if who[j] < 0 and ((y[j] - y[i]) ** 2).sum() <= reach:
                    who[j] = g
                    if kth[j] <= reach:
                        stack.append(j)
        g += 1
    return who


def _plain(text):
    return {w for w in re.findall(r"[a-z]{3,}", re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower().replace("'", "")) if w not in DULL and w not in find.STOP}


def _words(f):
    """the plain words worth naming a group after, from what the file is called (2) and what the AI saw in it (1)"""
    called = _plain(os.path.splitext(f["name"])[0] + " " + os.path.splitext(f.get("was") or "")[0])
    return {**dict.fromkeys(_plain((f.get("label") or "")[:80]), 1), **dict.fromkeys(called, 2)}


def _name(groups, files):
    """name each group after the word its files share and the rest of the sky doesn't"""
    seen = [_words(f) for f in files]
    total, out, used = Counter(w for ws in seen for w in ws), [], set()
    for idx in sorted(groups, key=len, reverse=True):
        here, weight = Counter(w for i in idx for w in seen[i]), Counter()
        for i in idx:
            weight.update(seen[i])
        # common in this group, rare elsewhere, and better still if it's in the file names
        best = max(((c / len(idx) * c / total[w] * weight[w] / c, c, w) for w, c in here.items() if c >= 2 and c / len(idx) >= .25 and w not in used), default=None)
        if best:
            used.add(best[2])
            out.append((best[2].capitalize(), idx))
    return out


def _constellation(p, idx):
    """a figure for a group, as pairs of stars to join: a few well-spread ones, linked by the shortest lines that reach them all"""
    want = min(len(p), 4 + int(len(p) ** .5))
    far, some = ((p - p.mean(0)) ** 2).sum(1), []
    some.append(int(far.argmax()))
    d = ((p - p[some[0]]) ** 2).sum(1)
    while len(some) < min(want, 11):
        k = int(d.argmax())
        if d[k] <= 0:                               # the rest sit exactly on top of these
            break
        some.append(k)
        d = np.minimum(d, ((p - p[k]) ** 2).sum(1))
    lines, inside, out = [], some[:1], some[1:]
    while out:
        gap = ((p[inside][:, None] - p[out][None]) ** 2).sum(2)
        a, b = np.unravel_index(int(gap.argmin()), gap.shape)
        lines.append([int(idx[inside[a]]), int(idx[out[b]])])
        inside.append(out.pop(int(b)))
    return lines


def build():
    """lay out the files Find knows about; does nothing if that's already done"""
    with find.Index.lock:
        files, emb, built = find.Index.files, find.Index.emb, find.Index.built
    if np is None or emb is None or not files:
        return
    with Sky.lock:
        if Sky.working or Sky.built == built:
            return
        Sky.working = True
    try:
        order = sorted(range(len(files)), key=lambda i: -files[i]["mtime"])[:MAX_STARS]
        fs = [files[i] for i in order]
        x = emb[order].astype(np.float32)
        x /= np.linalg.norm(x, axis=1, keepdims=True) + 1e-9
        y = _place(x)
        who = _clusters(y)
        named = _name([np.flatnonzero(who == g) for g in range(who.max() + 1) if (who == g).sum() >= 4], fs)
        stars = [{"path": f["path"], "name": f["name"], "where": f["where"].replace(os.sep, " › "), "kind": f["kind"],
                  "size": f["size"], "mtime": f["mtime"], "x": round(float(a), 4), "y": round(float(b), 4)} for f, (a, b) in zip(fs, y)]
        groups = [{"name": w, "x": round(float(y[i][:, 0].mean()), 4), "y": round(float(y[i][:, 1].mean()), 4),
                   "top": round(float(y[i][:, 1].min()), 4), "n": len(i), "lines": _constellation(y[i], i)} for w, i in named]
        for n, (_, idx) in enumerate(named):
            for i in idx:
                stars[i]["g"] = n
        with Sky.lock:
            Sky.stars, Sky.groups, Sky.left_out, Sky.built = stars, groups, len(files) - len(fs), built
    finally:
        Sky.working = False


def state():
    """what the page needs: the stars, or why there aren't any yet"""
    st = find.status()
    with Sky.lock:
        ready = Sky.built is not None and Sky.built == st["built"]
        if not ready and st["ai"] and st["files"] and not Sky.working:
            threading.Thread(target=build, daemon=True).start()
        return {"ready": bool(Sky.stars) and (ready or Sky.working), "ai": st["ai"], "building": st["building"] or not ready,
                "files": st["files"], "left_out": Sky.left_out, "built": Sky.built, "stars": Sky.stars, "groups": Sky.groups}
