"""Link detections into tracks inside one clip. Vehicles that stand still are kept while something hides them."""
import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment
from .detect import iou, TYPES


class Track:
    __slots__ = ("id", "t", "box", "score", "prob", "vel", "cur", "last", "grp", "look")

    def __init__(s, i, t, d):
        s.id, s.t, s.box, s.score = i, [t], [d[:4].copy()], [d[4]]
        s.prob = d[6:].copy(); s.vel = np.zeros(4); s.cur = d[:4].copy(); s.last = t; s.grp = group(d[5]); s.look = None

    def predict(s, t):
        return s.cur + s.vel * (t - s.last)

    def add(s, t, d):
        dt = max(t - s.last, 1e-3); v = (d[:4] - s.cur) / dt
        a = 0.6 if len(s.t) < 3 else 0.35
        s.vel = (1 - a) * s.vel + a * v
        s.cur = d[:4].copy(); s.last = t
        s.t.append(t); s.box.append(s.cur.copy()); s.score.append(d[4]); s.prob += d[6:]

    def still(s):
        c = s.cur; return np.abs(s.vel[:2] + s.vel[2:]).max() / 2 < 0.12 * max(12, min(c[2] - c[0], c[3] - c[1]))


def group(k):
    return 0 if k <= 3 else int(k)      # car, van, truck, bus may swap names; the others may not


def looks(img, D):
    """Small normalized color picture of each box, to tell whether the same vehicle is back after being hidden."""
    out = np.zeros((len(D), 10 * 10 * 3), "f4"); h, w = img.shape[:2]
    for i, d in enumerate(D):
        x1, y1, x2, y2 = int(max(d[0], 0)), int(max(d[1], 0)), int(min(d[2] + 1, w)), int(min(d[3] + 1, h))
        if x2 - x1 < 3 or y2 - y1 < 3: continue
        a = cv2.resize(img[y1:y2, x1:x2], (10, 10), interpolation=cv2.INTER_AREA).astype("f4"); a -= a.mean(); out[i] = (a / (np.linalg.norm(a) + 1e-6)).ravel()
    return out


def link(dets, hi=0.4, lost=1.6):
    """dets: list of (seconds, array from Detector, looks). Returns finished tracks."""
    live, done, n = [], [], 0
    for t, D, K in dets:
        men = D[:, 5] != 6; D, K = D[men], K[men]        # people are never tracked
        free = np.ones(len(D), bool)
        for stage in (0, 1):
            idx = np.where(free & ((D[:, 4] >= hi) if stage == 0 else (D[:, 4] < hi)))[0]
            tr = [k for k in live if k.last < t]
            if not len(idx) or not tr: continue
            P = np.stack([k.predict(t) for k in tr]); d = D[idx]
            I = iou(P, d)
            pc, dc = (P[:, :2] + P[:, 2:]) / 2, (d[:, :2] + d[:, 2:4]) / 2
            ps, ds = np.maximum(P[:, 2:] - P[:, :2], 3), d[:, 2:4] - d[:, :2]
            dist = (np.abs(pc[:, None] - dc[None]) / np.maximum(ps[:, None], ds[None])).max(2)
            size = np.abs(np.log(ps[:, None] / np.maximum(ds[None], 1))).max(2)
            young = np.array([len(k.t) < 3 for k in tr])[:, None]
            cost = 1 - I + 0.35 * dist + 0.3 * size
            ok = (I > (0.25 if stage else 0.1)) | ((dist < np.where(young, 1.1, 0.55)) & (size < 0.5) & (stage == 0))
            ok &= np.array([[a.grp == group(b[5]) for b in d] for a in tr])
            away = np.array([t - k.last > lost for k in tr])         # hidden for a while: same place, size and look, or it's another vehicle
            if away.any():
                same = np.stack([k.look for k in tr]) @ K[idx].T
                ok &= ~away[:, None] | ((I > .55) & (same > .6))
            r, c = linear_sum_assignment(np.where(ok, cost, 1e3))
            for i, j in zip(r, c):
                if ok[i, j]: tr[i].add(t, d[j]); tr[i].look = .8 * tr[i].look + .2 * K[idx[j]]; free[idx[j]] = False
        for j in np.where(free & (D[:, 4] >= hi))[0]:
            live.append(Track(n, t, D[j])); live[-1].look = K[j]; n += 1
        keep = []
        for k in live:
            (keep if (t - k.last <= lost or k.still() and len(k.t) >= 4) else done).append(k)
        live = keep
    return [k for k in done + live if len(k.t) >= 3]


def stops(T, B, least=2.0):
    """Times when the box stands still: [start, end] in seconds. Judged over about 2 seconds, relative to size."""
    if len(T) < 4: return []
    size = np.minimum(B[:, 2] - B[:, 0], B[:, 3] - B[:, 1]); lim = np.maximum(1.6, .06 * np.median(size)); on = np.zeros(len(T), bool)
    for i in range(len(T)):
        w = np.abs(T - T[i]) <= 1.0
        if w.sum() < 3: w = np.arange(max(0, i - 2), min(len(T), i + 3))
        P = np.stack([B[w][:, [0, 2]].mean(1), B[w][:, 3]], 1); half = max(1, len(P) // 3)
        on[i] = np.hypot(*(np.median(P[-half:], 0) - np.median(P[:half], 0))) < lim
    out = []; i = 0
    while i < len(T):
        if on[i]:
            j = i
            while j + 1 < len(T) and on[j + 1]: j += 1
            if out and T[i] - out[-1][1] < 1.5 and np.abs(np.median(B[i:j + 1], 0) - out[-1][2]).max() < 2 * lim: out[-1][1] = T[j]
            else: out.append([T[i], T[j], np.median(B[i:j + 1], 0)])
            i = j
        i += 1
    return [o for o in out if o[1] - o[0] >= least]


def summary(k, W, H, fps=6):
    """Plain record of a track for storage."""
    T = np.array(k.t); B = np.array(k.box); p = k.prob[:6] / max(k.prob[:6].sum(), 1e-6)
    s = np.minimum(B[:, 2] - B[:, 0], B[:, 3] - B[:, 1]); size = float(np.median(s))
    foot = np.stack([(B[:, 0] + B[:, 2]) / 2, B[:, 3]], 1); mid = (B[:, :2] + B[:, 2:]) / 2
    n = max(1, len(T) // 4); a, b = np.median(mid[:n], 0), np.median(mid[-n:], 0)
    move = float(np.hypot(*(b - a)))
    spread = float(np.hypot(*(np.percentile(mid, 90, 0) - np.percentile(mid, 10, 0))))
    span = float(T[-1] - T[0]); s_mean = float(np.mean(k.score))
    # share of the pictures in its span where it was really seen; a car that left and a stray mark later make a thin track
    gap = float(np.diff(T).max()); dense = len(T) / max(1.0, span * fps + 1)
    still = bool(span >= 2.0 and dense > 0.35 and s_mean > 0.33 and max(move, spread) < max(2.2, 0.10 * size))
    cut = bool(np.median(B[:, 0]) < 3 or np.median(B[:, 2]) > W - 3 or np.median(B[:, 3]) > H - 18)
    return dict(id=k.id, type=TYPES[int(p.argmax())], p=[round(float(x), 3) for x in p], score=round(float(np.mean(k.score)), 3),
                t0=round(float(T[0]), 2), t1=round(float(T[-1]), 2), n=len(T), still=still, stops=[[round(float(a), 2), round(float(b), 2), [round(float(v), 1) for v in q]] for a, b, q in stops(T, B)], move=round(move, 1), cut=cut, seen=round(dense, 2), gap=round(gap, 2),
                size=round(size, 1), t=[round(float(x), 2) for x in T], box=[[round(float(v), 1) for v in x] for x in B])
