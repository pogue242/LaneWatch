"""Lanes from hours of traffic. In a long video the vehicles show where the lanes are, even where one still picture doesn't:
where cars keep driving is a travel lane, where bicycles ride and hardly a car drives is a bike lane, and painted lines beside the paths give the edges.
The street is laid flat and straightened along the usual path. Nothing here says that standing somewhere is allowed.
"""
import json
from pathlib import Path
import cv2, numpy as np
from . import lanes as L
from .ground import SIZE, steady

ROOT = Path(__file__).resolve().parent.parent
DO = .05               # meters across per column of the flat picture
SIDE = 8.0             # meters looked at on either side of the usual path
CARS, BIKES = 25, 8    # so many must have driven there
MOTOR = ("car", "van", "truck", "bus")


def drives(records, g, warp=None):
    """Clear drives in long videos: (bicycle?, places on the street, middle of the footprint)."""
    out = []
    for r, H in records:
        for k in steady(r) + [k for k in r["tracks"] if k["type"] == "bicycle"]:
            if k["type"] not in SIZE or k["type"] == "motorcycle" or k["score"] < .45 or len(k["t"]) < 6 or k["move"] < 1.5 * k["size"]: continue
            B = np.array(k["box"], float); B = warp(B, H) if warp else B; X = g.to_street(np.stack([(B[:, 0] + B[:, 2]) / 2, B[:, 3]], 1)); n = max(1, len(X) // 6); m = np.median(X[-n:], 0) - np.median(X[:n], 0)
            if np.hypot(*m) >= 8: Y = g.place(B, np.full(len(B), np.arctan2(*m)), SIZE[k["type"]]); out.append((k["type"] == "bicycle", Y)) if np.isfinite(Y).all() else None
    return out


class Street:
    """s along the usual path, o across it, in meters. The path may bend a little."""
    def __init__(st, D):
        M = np.array([Y[-1] - Y[0] for b, Y in D if not b]); h = np.histogram(np.arctan2(M[:, 0], M[:, 1]) % np.pi, 36, (0, np.pi))[0]; h = h + np.roll(h, 1) + np.roll(h, -1); a = (h.argmax() + .5) * np.pi / 36
        for i in range(4):
            st.d = np.array([np.sin(a), np.cos(a)]); st.q = np.array([st.d[1], -st.d[0]]); K = [Y for b, Y in D if not b and st.along(Y)]; st.p = np.zeros(2)
            if len(K) < CARS: st.n = len(K); return
            A = np.concatenate([np.stack([s - s.mean(), s**2 - (s**2).mean()], 1) for s in (Y @ st.d for Y in K)]); b = np.concatenate([Y @ st.q - (Y @ st.q).mean() for Y in K]); w = np.ones(len(b))
            for _ in range(8): p = np.linalg.lstsq(A * w[:, None], b * w, rcond=None)[0]; w = (1 + ((b - A @ p) / .3) ** 2) ** -.5
            st.p, st.n = p, len(K)
            if i < 3 and abs(p[0]) > .002: a += np.arctan(p[0])
    def along(st, Y): m = Y[-1] - Y[0]; return abs(m @ st.d) > .93 * np.hypot(*m)
    def across(st, Y): s = Y @ st.d; return Y @ st.q - st.p[0] * s - st.p[1] * s**2
    def back(st, s, o): return s[..., None] * st.d + (o + st.p[0] * s + st.p[1] * s**2)[..., None] * st.q


def peaks(x, near, least):
    """Middle and number of drives of every lane that many of them share."""
    if not len(x): return []
    u = np.arange(x.min() - 1, x.max() + 1.05, .1); h = np.exp(-.5 * ((u[:, None] - x[None]) / .3) ** 2).sum(1); out = []
    for i in np.argsort(-h):
        n = int((np.abs(x - u[i]) < near / 2).sum())
        if n < least or h[i] < .12 * h.max(): break
        if all(abs(u[i] - m) > near for m, _ in out) and h[i] >= h[max(i - 1, 0):i + 2].max(): out.append((float(u[i]), n))
    return out


def paint(F, ok):
    """Painted lines that run along the street: their place across it at every step, and how much of each shows paint. F: flat gray picture, steps along x meters across.
    Smooth curves are tried everywhere; a line under a tree or a car is carried on, and a branch or a row of windows doesn't fit one."""
    n, w = F.shape; G = cv2.GaussianBlur(F, (0, 0), 1.0); f = int(.3 / DO); side = lambda x: cv2.blur(np.roll(G, x, 1), (5, 1)); T = (G - np.maximum(side(f), side(-f)) > 4) & ok; T[:, :2 * f] = T[:, -2 * f:] = False          # brighter than both sides
    r = np.arange(n); x = r / (n - 1) * 2 - 1; out = []
    shapes = [(u * x + v * (1.5 * x**2 - .5) + z * (2.5 * x**3 - 1.5 * x)) / DO for u in np.arange(-1.2, 1.21, .15) for v in np.arange(-.9, .91, .15) for z in (-.3, -.15, 0, .15, .3)]; shapes.sort(key=lambda c: np.abs(c).max()); I = np.stack([np.round(c) for c in shapes]).astype(int); bend = np.abs(np.stack(shapes)).max(1) * DO
    j = np.arange(w); near = np.clip(j[None, None] + I[:, :, None], 0, w - 1).astype(np.int32); flat = near + (r * w)[None, :, None]; seen = np.stack([ok.ravel()[q].sum(0) for q in flat])
    for _ in range(12):
        B = (cv2.dilate(T.astype("u1"), np.ones((1, 3), "u1")) > 0).ravel(); on = np.stack([B[q].sum(0) for q in flat]); part = on / np.maximum(seen, 1); part[seen < .35 * n] = 0
        q = part * np.sqrt(seen / n) - .06 * bend[:, None]; k, c0 = np.unravel_index(q.argmax(), q.shape)
        if part[k, c0] < .4: break
        beside = [part[k, min(max(c0 + d, 0), w - 1)] for d in (-2 * f, -f, f, 2 * f)]; c = c0 + shapes[k]; hit = np.array([(lambda z: z[np.abs(z - c[i]).argmin()] if len(z) else np.nan)(np.nonzero(T[i])[0]) for i in r]); keep = np.abs(hit - c) * DO < .15
        if keep.sum() > 20: fit = np.polyval(np.polyfit(x[keep], (hit - c)[keep], 1), x); c = c + fit * (np.abs(fit).max() * DO < .3)          # settle on the paint
        if part[k, c0] - np.median(beside) > .25: out.append((np.clip(c, 0, w - 1), float(part[k, c0])))
        for i in r: T[i, int(max(c[i] - f, 0)):int(max(c[i] + f + 1, 0))] = False
    return sorted(out, key=lambda x: np.median(x[0]))


def find(D, g, bg, W):
    """Lanes as the traffic and the paint show them. bg: the usual look of the road, W: width of the pictures the drives come from."""
    if sum(not b for b, _ in D) < CARS: return []
    st = Street(D)
    if st.n < CARS: return []
    car = [Y for b, Y in D if not b and st.along(Y)]; bike = [Y for b, Y in D if b and st.along(Y)]; mid = lambda K: np.array([np.median(st.across(Y)) for Y in K]); go = lambda K: np.array([(Y[-1] - Y[0]) @ st.d > 0 for Y in K], bool); xc, wc, xb, wb = mid(car), go(car), mid(bike), go(bike)
    s0, s1 = np.percentile([(Y @ st.d).min() for Y in car], 15), np.percentile([(Y @ st.d).max() for Y in car], 85); m = np.median(xc); H = bg.shape[0] * W / bg.shape[1]
    if s1 - s0 < 8: return []
    # steps along the street that are even in the picture, not in meters: the far end is small
    s = np.linspace(s0, s1, 400); p = g.to_picture(st.back(s, np.full(400, m))); far = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]; s = np.interp(np.linspace(0, far[-1], 160), far, s); o = np.arange(m - SIDE, m + SIDE, DO)
    uv = g.to_picture(st.back(*np.meshgrid(s, o, indexing="ij"))); ok = (uv[..., 0] > 2) & (uv[..., 0] < W - 3) & (uv[..., 1] > 2) & (uv[..., 1] < H - 3); k = bg.shape[1] / W; uvk = np.clip(uv * k, -1e4, 1e4).astype("f4")
    lines = paint(cv2.remap(cv2.cvtColor(bg, cv2.COLOR_RGB2GRAY).astype("f4"), uvk[..., 0], uvk[..., 1], cv2.INTER_LINEAR), ok); at = [(m - SIDE + np.median(c) * DO, m - SIDE + c * DO, q) for c, q in lines]; use = ok[:, np.abs(o - m) < 1].mean(1) > .5
    if use.sum() < 20: return []
    out = []
    def lane(ty, a, b, way, conf, why, n):
        e = [np.full(len(s), x) if np.isscalar(x) else cv2.GaussianBlur(np.float32(x)[:, None], (1, 15), 0)[:, 0] for x in (a, b)]; P = [g.to_picture(st.back(s, x))[use] * k for x in e]; i = np.linspace(0, use.sum() - 1, 14).round().astype(int); P = [p[i] for p in P]
        if np.mean([p[0, 1] for p in P]) < np.mean([p[-1, 1] for p in P]): P = [p[::-1] for p in P]; turned = True          # from near to far
        else: turned = False
        if not np.isfinite(P).all(): return
        out.append(dict(type=ty, dir="none" if way is None else "away" if way != turned else "toward", left=np.clip(P[0], -200, 5e3).round(1).tolist(), right=np.clip(P[1], -200, 5e3).round(1).tolist(), conf=conf, by="paths", why=why, drove=n))
    P = [(x, n, w) for w in (True, False) for x, n in peaks(xc[wc == w], 2.3, max(CARS * .6, .05 * len(xc)))]; keep = []
    for x, n, w in sorted(P, key=lambda q: -q[1]):
        if all(abs(x - y[0]) > 2.2 for y in keep): keep.append((x, n, w))
    ways = {}
    # bike lanes first: they are narrow, and what they take can't be travel lane
    used = []
    for w in (True, False):
        for x, n in peaks(xb[wb == w], 1.4, BIKES):
            pair = [(a, b) for i, a in enumerate(at) for b in at[i + 1:i + 3] if .8 < b[0] - a[0] < 2.5 and a[0] - .8 < x < b[0] + .8]; d = min((abs(x - y[0]) for y in keep), default=9)
            if pair: a, b = min(pair, key=lambda z: abs((z[0][0] + z[1][0]) / 2 - x)); mid_, e = (a[0] + b[0]) / 2, (a[1], b[1])
            elif d > 1.7: mid_, e = x, (x - .8, x + .8)
            else: continue                                                             # they ride in the travel lane
            half = max(.35, (pair and (b[0] - a[0]) / 2 or .8) - .35); cars = int((np.abs(xc - mid_) < half).sum())
            if cars > .5 * n or any(abs(mid_ - u) < 1 for u in used) or min((abs(mid_ - y[0]) for y in keep), default=9) < 1: continue
            used.append(mid_); ways[mid_] = e; lane("bike", *e, w, .8 if pair and n >= 2 * BIKES else .65, f"{n} bicycles and {cars} cars rode here", n)
    for x, n, w in keep:
        lo, hi = x - 1.65, x + 1.65
        for y, _, _ in keep:                                                             # half way to the neighbor
            if 0 < x - y < 4.2: lo = max(lo, (x + y) / 2)
            if 0 < y - x < 4.2: hi = min(hi, (x + y) / 2)
        a = [q for q in at if .9 < x - q[0] < 2.6]; b = [q for q in at if .9 < q[0] - x < 2.6]
        for mid_, e in ways.items():                                                     # a travel lane ends where the bike lane begins
            c = np.median(e[0]), np.median(e[1])
            if mid_ < x and x - c[1] < 3: a = [(c[1], e[1], 1)]
            if mid_ > x and c[0] - x < 3: b = [(c[0], e[0], 1)]
        lane("travel", max(a, key=lambda q: q[0])[1] if a else lo, min(b, key=lambda q: q[0])[1] if b else hi, w, .8 if n >= 2 * CARS else .6, f"{n} vehicles drove here", n)
    return out


def corridor(D, g, k=1.0):
    """The ways most cars take, each as one lane, for roads that bend too much to be straightened and have no lines. Only used where no other lane was found."""
    T = []; out = []
    for b, Y in D:
        s = np.r_[0, np.cumsum(np.hypot(*np.diff(Y, axis=0).T))]
        if not b and s[-1] > 8: T.append(np.stack([np.interp(np.linspace(0, s[-1], 30), s, Y[:, i]) for i in (0, 1)], 1))
    if len(T) < CARS: return []
    gap = lambda a, B: np.hypot(*(a[:, None] - B[None]).transpose(2, 0, 1)).min(1)          # from each place of a to the nearest one of B
    size = np.array([np.hypot(*np.diff(t, axis=0).T).sum() for t in T]); N = np.array([[np.median(gap(t, o)) < 2.5 for t in T] for o in T]); left = np.ones(len(T), bool)
    while len(out) < 3:
        n = (N & left).sum(1) * left; m = int((n * np.minimum(size, np.percentile(size, 80))).argmax())
        if n[m] < max(CARS, .15 * len(T)): break
        G = N[m] & left; left &= ~G; l = way(T[m], np.concatenate([T[i] for i in np.nonzero(G)[0]]), g, k)
        if l: out.append({**l, "why": f"{n[m]} vehicles took this way", "drove": int(n[m])})
    return out


def way(c, A, g, k):
    """One lane along the drive c, as wide as the places A of all drives like it."""
    mid, half = [], []
    for i in range(len(c)):
        u = c[min(i + 1, len(c) - 1)] - c[max(i - 1, 0)]; u = u / max(np.hypot(*u), 1e-6); near = A[np.abs((A - c[i]) @ u) < 2.0] - c[i]; o = near @ np.array([u[1], -u[0]]); o = o[np.abs(o) < 5]; a, b = np.percentile(o, [10, 90]) if len(o) >= 5 else (np.nan, np.nan); mid.append((a + b) / 2); half.append(min((b - a) / 2 + .9, 3.5))
    x = np.arange(len(c)); ok = np.isfinite(mid)
    if ok.sum() < 15: return None
    mid, half = (np.convolve(np.pad(np.interp(x, x[ok], np.array(z)[ok]), 2, "edge"), np.ones(5) / 5, "valid") for z in (mid, half)); U = np.gradient(c, axis=0); U /= np.maximum(np.hypot(*U.T), 1e-6)[:, None]; Q = np.stack([U[:, 1], -U[:, 0]], 1)
    e = [g.to_picture(c + (mid + s * half)[:, None] * Q) * k for s in (-1, 1)]
    if not np.isfinite(e).all(): return None
    if e[0][0, 1] < e[0][-1, 1]: e = [p[::-1] for p in e]          # from near to far
    if np.median(e[0][:, 0] - e[1][:, 0]) > 0: e = e[::-1]
    return dict(type="travel", dir="none", left=e[0].round(1).tolist(), right=e[1].round(1).tolist(), conf=.5, by="paths")


def add(cam, v, C, bg, g, ln):
    """Lanes the network missed, filled in from the traffic of a camera with long videos. What the network found stays, unless it is weak or the drives contradict it."""
    from .events import warp
    R = []
    for key, c in C.items():
        p = ROOT / f"data/tracks/{cam}/{key}.json"
        if str(c.get("view")) == str(v) and p.exists():
            r = json.loads(p.read_text())
            if r.get("long"): R.append((r, c.get("H")))
    if g is None or not R or sum(r["seconds"] for r, _ in R) < 900: return ln
    D = drives(R, g, warp); W = R[0][0]["size"][0]; new = find(D, g, bg, W)
    if not new and not any(l["type"] in ("travel", "bus", "bike") for l in ln): new = corridor(D, g, bg.shape[1] / W)
    shape = bg.shape[:2]; M = lambda l: L.raster([l], shape, 1) > 0; ln = list(ln)
    for q in sorted(new, key=lambda q: q["type"] != "bike"):
        a = M(q); have = [(l, M(l)) for l in ln if l["type"] in ("travel", "bus", "bike", "parking", "loading")]
        if not a.any(): continue
        if any((a & f).sum() > .45 * (a | f).sum() and (l["type"] == q["type"] or (l["type"], q["type"]) == ("bus", "travel")) for l, f in have): continue          # found already
        wide = [l for l, f in have if (a & f).sum() > .5 * f.sum() and l.get("by") != "paths" and (l.get("conf", 1) < .6 or l["type"] != q["type"])]; ln = [l for l in ln if l not in wide]
        if sum((a & f).sum() for l, f in have if l not in wide) > .45 * a.sum(): continue
        ln.append({**q, "id": max([l.get("id", 0) for l in ln] + [0]) + 1})
    return ln
