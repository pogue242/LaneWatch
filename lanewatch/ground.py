"""Picture <-> street meters. A level road seen by a camera with height h, downward tilt a and focal length f.
The three numbers are fitted so that the boxes of moving vehicles match the real size of cars, vans and buses.
Street axes: x to the right, z forward along the view, both in meters.
"""
import json, os
from pathlib import Path
import numpy as np
from scipy.optimize import least_squares

ROOT = Path(__file__).resolve().parent.parent
SIZE = dict(car=(4.4, 1.82, 1.55), van=(5.5, 2.0, 2.3), truck=(8.0, 2.5, 3.3), bus=(10.8, 2.52, 4.35), motorcycle=(2.0, .75, 1.6), bicycle=(1.8, .6, 1.7))
ROOF = {1.55: (.5, .75), 2.3: (.8, .85)}          # car and van, by height
TRUST = dict(car=1.0, bus=1.0, van=.4)


class Ground:
    def __init__(s, f, a, h, W=352, H=288, roll=0.0, **info):
        s.f, s.a, s.h, s.cx, s.cy, s.info = f, a, h, W / 2, H / 2, info
        s.sa, s.ca = np.sin(a), np.cos(a); s.roll, s.cr, s.sr = roll, np.cos(roll), np.sin(roll)          # roll: camera leaning to one side

    def to_street(s, p):
        p = np.asarray(p, float); u, v = (p[..., 0] - s.cx) / s.f, (p[..., 1] - s.cy) / s.f; u, v = s.cr * u + s.sr * v, s.cr * v - s.sr * u
        d = np.maximum(v * s.ca + s.sa, 1e-4)                  # downward part of the ray
        t = s.h / d
        return np.stack([u * t, (s.ca - v * s.sa) * t], -1)

    def to_picture(s, X, up=0.0):
        X = np.asarray(X, float); y = s.h - up
        Z = np.maximum(X[..., 1] * s.ca + y * s.sa, 0.3); Y = y * s.ca - X[..., 1] * s.sa
        u, v = X[..., 0] / Z, Y / Z; return np.stack([s.cx + s.f * (s.cr * u - s.sr * v), s.cy + s.f * (s.cr * v + s.sr * u)], -1)

    def corners(s, X, ang, dim):
        L, W, H = dim; c, n = np.cos(ang), np.sin(ang)          # ang: heading, 0 = away from the camera
        k = np.array([[-1, -1], [-1, 1], [1, 1], [1, -1]]) / 2 * [L, W]
        g = np.stack([X[..., 0, None] + k[:, 0] * n[..., None] + k[:, 1] * c[..., None],
                      X[..., 1, None] + k[:, 0] * c[..., None] - k[:, 1] * n[..., None]], -1)
        return g

    def box(s, X, ang, dim):
        """Picture box of a vehicle: rounded corners, and for cars and vans a roof that is shorter than the body."""
        L, W, H = dim; c, n = np.cos(ang), np.sin(ang); rl, rw = ROOF.get(round(H, 2), (1, 1)); P = []
        for up, kl, kw in ((0.0, 1, 1), (.5 * H, 1, 1), (H, rl, rw)):
            r = .5 * min(1.0, W * .3) / 1.0; a, b = L / 2 * kl, W / 2 * kw; k = np.array([[a, b - r], [a, r - b], [-a, b - r], [-a, r - b], [a - r, b], [a - r, -b], [r - a, b], [r - a, -b]])
            P.append(s.to_picture(np.stack([X[..., 0, None] + k[:, 0] * n[..., None] + k[:, 1] * c[..., None], X[..., 1, None] + k[:, 0] * c[..., None] - k[:, 1] * n[..., None]], -1), up))
        p = np.concatenate(P, -2); return np.concatenate([p.min(-2), p.max(-2)], -1)

    def place(s, box, ang, dim, it=6):
        """Street position of the middle of a vehicle's footprint, from its box and heading."""
        # seen from the side the lower border of the box is what counts; seen from high above, its middle
        box = np.asarray(box, float); foot = np.stack([(box[..., 0] + box[..., 2]) / 2, box[..., 3]], -1); aim = foot.copy(); k = float(np.clip((s.a - .35) / .3, 0, 1)) / 2
        mark = lambda b: np.stack([(b[..., 0] + b[..., 2]) / 2, (1 - k) * b[..., 3] + k * b[..., 1]], -1); want = mark(box)
        for _ in range(it): aim = aim + .9 * (want - mark(s.box(s.to_street(aim), ang, dim)))
        return s.to_street(aim)

    def speeds(s, london=False):
        """Are speeds from this fit good enough to show? On British streets the painted dashes must agree with it."""
        i = s.info
        if london: return i.get("marks", 0) >= 3 and abs(i.get("after", 9) - 1) <= .12 and i.get("marks_sd", 1) <= .15 and i.get("scale_sd", 1) < .12
        return i.get("scale_sd", 1) < .05 and i.get("err", 1) < .15

    def json(s): return dict(f=round(float(s.f), 2), a=round(float(s.a), 5), h=round(float(s.h), 3), roll=round(float(s.roll), 4), **s.info)


def _warp(B, M):
    from .events import warp
    return warp(B, M)


def steady(r):
    """Hours of video have more than enough vehicles, so only the well-followed ones measure the street: a clear type, more than 2 s, without gaps.
    Short pieces of half-hidden vehicles once made a street twice as wide as it is."""
    f = r.get("frames", 0) / max(r.get("seconds", 0), 1); return [k for k in r["tracks"] if k["score"] >= .6 and k["t"][-1] - k["t"][0] > 2 and len(k["t"]) >= .7 * f * (k["t"][-1] - k["t"][0])] if r.get("long") else r["tracks"]


def measure(S, W, H, lanes=None):
    """Fit for continuous video: once with everything, then again without the third of the boxes that fits worst."""
    g = fit(S, W, H, lanes=lanes)
    if g is None or len(S) < 300: return g
    if len(S) > 6000: S = S[np.random.default_rng(0).choice(len(S), 6000, False)]
    e = np.abs(_err([np.log(g.f), g.a, np.log(g.h), g.roll], S, W, H)).reshape(-1, 2).max(1); return fit(S[e <= np.percentile(e, 65)], W, H, lanes=lanes)


def samples(tracks, W=352, H=288, M=None):
    """Boxes of clearly moving vehicles, fully inside the picture, with the direction they move in the picture."""
    R = []
    for k in tracks:
        if k["type"] not in TRUST or k["still"] or k["move"] < 12 or max(k["p"]) < 0.5: continue
        B = np.array(k["box"]); T = np.array(k["t"])
        if len(T) < 6: continue
        B0 = B; B = _warp(B, M); F = np.stack([(B[:, 0] + B[:, 2]) / 2, B[:, 3]], 1)
        for i in range(2, len(T) - 2, 3):
            b, b0 = B[i], B0[i]
            if b0[0] < 4 or b0[2] > W - 4 or b0[3] > H - 20 or b0[1] < 16 or T[i + 2] - T[i - 2] > 1.5: continue
            d = F[i + 2] - F[i - 2]
            if np.hypot(*d) < 2.5: continue
            # heading from a longer stretch of the path: single steps of a box tremble
            j0, j1 = np.searchsorted(T, [T[i] - 1.5, T[i] + 1.5]); j1 = min(j1, len(T) - 1); j0 = max(j0, 0); m0, m1 = F[j0:max(j0 + 2, i)][:3].mean(0), F[min(i + 1, j1 - 1):j1 + 1][-3:].mean(0)
            if (m1 - m0) @ d <= 0: continue
            R.append((*b, *d, SIZE_ID[k["type"]], TRUST[k["type"]], *m0, *m1))
    return np.array(R) if R else np.zeros((0, 12))


SIZE_ID = {k: i for i, k in enumerate(SIZE)}
DIMS = np.array(list(SIZE.values()))


def _err(q, S, W=352, H=288):
    g = Ground(np.exp(q[0]), q[1], np.exp(q[2]), W, H, q[3]); b = S[:, :4]; ty = S[:, 6].astype(int)
    foot = np.stack([(b[:, 0] + b[:, 2]) / 2, b[:, 3]], 1)
    A, C = g.to_street(S[:, 8:10]), g.to_street(S[:, 10:12]); m = C - A; ang = np.arctan2(m[:, 0], m[:, 1])
    e = np.zeros((len(S), 2)); w, h = b[:, 2] - b[:, 0], b[:, 3] - b[:, 1]
    for t in np.unique(ty):
        i = ty == t; dim = tuple(DIMS[t]); X = g.place(b[i], ang[i], dim, 4); p = g.box(X, ang[i], dim)
        e[i, 0] = np.log(np.maximum(p[:, 2] - p[:, 0], 1) / w[i]); e[i, 1] = np.log(np.maximum(p[:, 3] - p[:, 1], 1) / h[i])
    return np.nan_to_num(e * S[:, 7:8], nan=3, posinf=3, neginf=-3).ravel()


USUAL = dict(travel=3.2, bus=3.3, bike=1.7, parking=2.2)


def _even(E, n):
    d = np.r_[0, np.cumsum(np.hypot(*np.diff(E, axis=0).T))]; q = np.linspace(.08 * d[-1], .92 * d[-1], n); return np.stack([np.interp(q, d, E[:, 0]), np.interp(q, d, E[:, 1])], 1)


def _edges(lanes, W, H):
    """Pairs of points across each lane, near to far, for the width check."""
    R = []
    for l in lanes or []:
        if l["type"] not in USUAL: continue
        A, B = (np.asarray(l[k], float) for k in ("left", "right")); y0, y1 = max(A[:, 1].min(), B[:, 1].min()), min(A[:, 1].max(), B[:, 1].max())
        ax = (A[-1] + B[-1] - A[0] - B[0]) / 2
        if abs(ax[1]) < .6 * abs(ax[0]):                        # the lane runs sideways through the picture: its width is measured across it, not along a row
            if abs(ax[0]) > .25 * W: R.append((_even(A, 6), _even(B, 14), USUAL[l["type"]]))
            continue
        if y1 - y0 < .12 * H: continue
        at = lambda E, y: np.interp(y, E[np.argsort(E[:, 1]), 1], E[np.argsort(E[:, 1]), 0]); y = np.linspace(y0 + .1 * (y1 - y0), y1 - .1 * (y1 - y0), 4); a, b = np.stack([at(A, y), y], 1), np.stack([at(B, y), y], 1)
        if ((a[:, 0] < 3) | (b[:, 0] > W - 3) | (np.abs(a[:, 0] - b[:, 0]) < 4)).any(): continue
        R.append((a, b, USUAL[l["type"]]))
    return R


def _widths(q, P, W, H):
    """Lanes keep their width from near to far, and it is a usual one."""
    g = Ground(np.exp(q[0]), q[1], np.exp(q[2]), W, H, q[3]); r = []
    for a, b, u in P:
        A, B = g.to_street(a), g.to_street(b)
        if len(a) != len(b):                                    # sideways: distance from points of one edge to the line of the other
            d = np.diff(B, axis=0); t = np.clip(((A[:, None] - B[None, :-1]) * d).sum(2) / ((d**2).sum(1) + 1e-9), 0, 1); w = np.log(np.hypot(*np.moveaxis(B[None, :-1] + t[..., None] * d - A[:, None], 2, 0)).min(1) + .05); r += [*(w - w.mean()), 1.5 * (w.mean() - np.log(u))]; continue
        d = A[-1] - A[0]; d = d / (np.hypot(*d) + 1e-6); w = np.log(np.abs((B - A) @ [d[1], -d[0]]) + .05); r += [*(w - w.mean()), .5 * (w.mean() - np.log(u))]
    return np.nan_to_num(np.array(r), nan=3, posinf=3, neginf=-3)


def dashes(bg, lanes, g, lo=3.5, hi=11.0):
    """Broken lines between lanes: picture positions of the middle of each mark, near to far, in chains of 4 or more evenly spaced marks."""
    import cv2
    H, W = bg.shape[:2]; k = W / 352; G = cv2.cvtColor(bg, cv2.COLOR_BGR2GRAY).astype("f4"); out = []; seen = []
    for l in lanes or []:
        if l["type"] not in ("travel", "bus", "bike"): continue
        for e in ("left", "right"):
            E = np.asarray(l[e], float); X = g.to_street(E); X = X[(X[:, 1] > 0) & (X[:, 1] < 90)]
            if len(X) < 2: continue
            d = np.r_[0, np.cumsum(np.hypot(*np.diff(X, axis=0).T))]
            if d[-1] < 14: continue
            u = np.arange(0, d[-1], .1); Q = np.stack([np.interp(u, d, X[:, 0]), np.interp(u, d, X[:, 1])], 1); side = np.gradient(Q, axis=0); side = np.stack([side[:, 1], -side[:, 0]], 1); side /= np.hypot(*side.T)[:, None] + 1e-6
            off = np.arange(-1.3, 1.31, .1); M = g.to_picture((Q[:, None] + side[:, None] * off[None, :, None]).reshape(-1, 2)).reshape(len(u), len(off), 2).astype("f4"); F = cv2.remap(G, M[..., 0], M[..., 1], cv2.INTER_LINEAR, borderValue=0); inn = (M[..., 1] < H - 20 * k) & (M[..., 0] > 2) & (M[..., 0] < W - 3) & (M[..., 1] > 24 * k)
            F = F - cv2.GaussianBlur(F, (0, 0), sigmaX=5, sigmaY=.01) if False else F - np.median(F, 1, keepdims=True); F = cv2.GaussianBlur(F, (0, 0), 1.2); best = None
            for c in range(3, len(off) - 3):                    # the line may lie a little beside the drawn edge
                a = F[:, c] * inn[:, c]
                if (a > 0).sum() < 80: continue
                t = .45 * np.percentile(a[inn[:, c]], 92) if inn[:, c].sum() > 80 else 1e9
                if t < 3: continue
                on = np.r_[0, (a > t).astype(int), 0]; b0, b1 = np.flatnonzero(np.diff(on) == 1), np.flatnonzero(np.diff(on) == -1); ok = (b1 - b0) * .1 > .7; m = [((x + y) / 2, y - x) for x, y in zip(b0[ok], b1[ok]) if y < len(u) and x > 0]
                run = []
                for q in m + [(1e9, 0)]:
                    if run and (not lo < (q[0] - run[-1][0]) * .1 < hi or len(run) > 1 and abs(np.log((q[0] - run[-1][0]) / (run[-1][0] - run[-2][0]))) > .3):
                        if len(run) >= 4 and (best is None or len(run) > len(best[0])): best = (run, c)
                        run = run[-1:]
                    run.append(q)
            if best:
                j = np.clip(np.round([q[0] for q in best[0]]).astype(int), 0, len(u) - 1); P = M[j, best[1]]
                if not any(np.hypot(*(P.mean(0) - z.mean(0))) < 6 * k for z in seen): seen.append(P); out.append(P.astype(float))
    return out


def _marks(q, D, W, H, period):
    g = Ground(np.exp(q[0]), q[1], np.exp(q[2]), W, H, q[3]); r = []
    for P in D: X = g.to_street(P); r += [*(np.log(np.hypot(*np.diff(X, axis=0).T) + .05) - np.log(period))]
    return np.nan_to_num(np.array(r), nan=3, posinf=3, neginf=-3)


def fit(S, W=352, H=288, seed=0, lanes=None, marks=None, period=6.0):
    """Returns Ground with info: err (typical size error), n, scale_sd (spread of the scale over resamples)."""
    if len(S) < 25: return None
    P = _edges(lanes, W, H)
    rng = np.random.default_rng(seed)
    if len(S) > 450: S = S[rng.choice(len(S), 450, False)]
    soft = lambda r, k=.1: np.sign(r) * k * np.sqrt(2 * (np.sqrt(1 + (r / k) ** 2) - 1))          # large errors count less; the leanings below count in full
    def solve(S, starts):
        # straight-away traffic says little about zoom, so lean on what street-pole cameras are usually like
        w = np.sqrt(min(1.0, 80 / len(S)))
        cost = lambda q, S: np.concatenate([soft(_err(q, S, W, H)) * w, 1.5 * soft(_widths(q, P, W, H)) if P else [], 1.0 * soft(_marks(q, marks, W, H, period), .15) if marks else [], [.3 * (q[0] - np.log(420 * W / 352)) / .45, .3 * (q[2] - np.log(9)) / .4, .3 * q[3] / .05]])
        best = None
        for f, a, h, r0 in starts:
            r = least_squares(cost, [np.log(f), a, np.log(h), r0], args=(S,), x_scale=[.3, .1, .3, .1],
                              bounds=([np.log(180 * W / 352), .02, np.log(2.5), -.6], [np.log(2500 * W / 352), 1.35, np.log(40), .6]), max_nfev=60)
            if best is None or r.cost < best.cost: best = r
        return best
    r = solve(S, [(f * W / 352, a, 9, 0) for f in (300, 500, 900) for a in (.15, .35, .7)] + [(500 * W / 352, .6, 12, r) for r in (-.25, .25)] + [(300 * W / 352, 1.0, 12, 0)])
    e = np.abs(_err(r.x, S, W, H)); g = Ground(np.exp(r.x[0]), r.x[1], np.exp(r.x[2]), W, H, r.x[3])
    # how much would lengths along the road change with other vehicles?
    lo, hi = np.percentile(S[:, 3], [25, 85]); q = np.array([[g.cx, lo], [g.cx, hi]]); L = []
    for _ in range(8):
        x = solve(S[rng.integers(0, len(S), len(S))], [(g.f, g.a, g.h, g.roll)]).x
        z = Ground(np.exp(x[0]), x[1], np.exp(x[2]), W, H, x[3]).to_street(q)[:, 1]; L.append(z[0] - z[1])
    g.info = dict(err=round(float(np.median(e)), 3), n=len(S), scale_sd=round(float(np.std(L) / np.mean(L)), 3))
    return g


def for_view(cam, v=None, save=True):
    """Fit from all processed clips of a view."""
    from .background import main_view
    m, C = main_view(cam); v = v or m; S = []; W, H = 352, 288; long = False
    for key, c in C.items():
        p = ROOT / f"data/tracks/{cam}/{key}.json"
        if str(c.get("view")) == str(v) and p.exists():
            r = json.loads(p.read_text())
            if "tracks" in r: W, H = r["size"]; long |= r.get("long", False); S.append(samples(steady(r), W, H, c.get("H")))
    S = np.concatenate(S) if S else np.zeros((0, 12)); L = None
    for d in ("fixed", "auto"):
        f = ROOT / f"data/lanes/{d}/{cam}_{v}.json"
        if L is None and f.exists(): L = json.loads(f.read_text())["lanes"]
    g = (measure if long else fit)(S, W, H, lanes=L); pic = ROOT / f"data/views/{cam}/{v}.png"
    if g and L and pic.exists() and cam[:2] == "00":                 # British broken lines repeat every 6 m on streets up to 40 mph
        import cv2
        bg = cv2.imread(str(pic)); D = dashes(bg, L, g)
        if D:
            q = [np.log(g.f), g.a, np.log(g.h), g.roll]; before = float(np.exp(np.median(_marks(q, D, W, H, 6.0)))); n = fit(S, W, H, lanes=L, marks=D); r = _marks([np.log(n.f), n.a, np.log(n.h), n.roll], D, W, H, 6.0)
            g = n; g.info.update(marks=int(len(r)), before=round(before, 2), after=round(float(np.exp(np.median(r))), 2), marks_sd=round(float(np.median(np.abs(r - np.median(r)))), 3))
    if g and save: (ROOT / f"data/views/{cam}/ground_{v}.json").write_text(json.dumps(g.json()))
    return g


if __name__ == "__main__":
    import sys
    from .clip import chosen
    for c in chosen(sys.argv[1]):
        g = for_view(c); print(c, g and g.json(), flush=True)
