"""Clean lanes from the network's maps. The road is laid flat and straightened with the view that makes the found edges line up best;
then every lane is a band across it. Edges are finally pulled onto the paint, so tapers and small bends survive.
"""
import cv2, numpy as np
from .ground import Ground
from .lanenet import MAIN

DU = .1
HIGH = 9.0       # camera height in meters when nothing measured it
FOOT = 12
HEIGHTS = (12, 9, 6.7, 5, 3.7, 2.8, 2.1, 1.55, 1.15)
TILT = .006      # how far the view may lean from the measured ground
SIDE = .35        # how much better the lanes must fit sideways
PICK = .02        # how much the kinds of road count when camera heights are compared; more, and a high camera with many thin lanes always wins
USUAL = 50        # how much the usual height for this tilt counts
VIEWS = 4         # views to try when nothing measured the camera
SHARP = 15        # how much sharp borders count when these are compared
SEAM = 4.0        # how much the borders between kinds of road count for the view
WIDE = 34         # meters of road on either side, for a camera 9 m high
COST = dict(band=35.0, edge=40.0, turn=30.0, width=8.0, run=3, conf=.3, area=400)      # tuned on build cameras left out of the training
CLS = [("none", None), ("travel", "away"), ("travel", "toward"), ("bus", "away"), ("bus", "toward"), ("bike", "away"), ("bike", "toward"), ("parking", None), ("loading", None)]
WIDTH = {"travel": (3.2, .7), "bus": (3.4, .8), "bike": (1.7, .5), "parking": (2.2, .5), "loading": (2.5, .5)}      # usual width and spread, meters


class Flat:
    """Straightened view: u sideways in meters, rows from near to far, evenly spaced in the picture."""
    def __init__(s, q, W, H, ground=None, h=HIGH, foot=FOOT, side=False):
        """h: camera height when nothing measured it. foot: strip at the lower border without street (London's name plate), in 352nds of the width.
        side: the road crosses the picture from left to right, so u counts away from the camera and the rows run sideways."""
        a, b, c = q; f, h = (ground.f, ground.h) if ground else (420 * W / 352, h); s.g = Ground(f, a, h, W, H, ground.roll if ground else 0.0); s.b, s.c, s.k, s.W, s.H, s.foot, s.side, s.far = b, c, np.cos(np.arctan(b)), W, H, foot, side, (WIDE + .2) * (1 if ground else h / HIGH)
        k = W / 352; top = min(max(s.g.cy - f * np.tan(a) + 7 * k, 30 * k), H - 40 * k)
        if side:
            y = min(top + .45 * (H - top), H - 2.0); x = s.g.to_street(np.stack([np.linspace(2, W - 3, 64), np.full(64, y)], 1)); s.z = x[:, 0]; return
        y = np.linspace(H - 19 * k, top, 64) if foot == FOOT else np.linspace(H - (foot + 2) * k, top, 64); z = s.g.to_street(np.stack([np.full(64, W / 2), y], 1))[:, 1]; far = max(110, 1.8 * f / (9 * k)); s.z = z[(z < far) & (z > 0)]      # as far as a car is still about 9 pixels wide
    def pix(s, u, z):
        u, z = np.broadcast_arrays(np.asarray(u, float), np.asarray(z, float))
        if s.side: return s.g.to_picture(np.stack([z, np.maximum((u + s.far) / s.k + s.b * z + s.c * z**2, .05)], -1))
        return s.g.to_picture(np.stack([u / s.k + s.b * z + s.c * z**2, z], -1))
    def look(s, maps, U, every=1):
        """maps: list of pictures (any size, same view). Returns them flat, and which cells are inside the picture."""
        m = s.pix(U[None], s.z[::every, None]).astype("f4"); ok = (m[..., 0] > 1) & (m[..., 0] < s.W - 2) & (m[..., 1] < s.H - s.foot * s.W / 352) & (m[..., 1] > 1); h, w = maps[0].shape[:2]; m = m * np.float32([w / s.W, h / s.H]) - .5 * (1 - np.float32([w / s.W, h / s.H])); m = np.ascontiguousarray(np.clip(m, -5e3, 5e3))
        return [cv2.remap(x, m[..., 0], m[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) for x in maps], ok


def fit(edge, road, W, H, ground=None, seed=0, foot=FOOT, side=False, many=0):
    """View (tilt, heading, curve) under which the edges stack up into sharp lines."""
    U = np.arange(-32, 32, .2); rng = np.random.default_rng(seed); E = cv2.GaussianBlur(edge, (0, 0), 1.2).astype("f4"); a0 = ground.a if ground else None
    def score(q):
        F = Flat(q, W, H, ground, foot=foot, side=side)
        if len(F.z) < 24: return -1e9
        (e,), ok = F.look([E], U, 2); e = e * ok; n = max(1, e.shape[0]); p = e.sum(0) / (n if not side else np.maximum(ok.sum(0), .5 * n)); pen = 0 if a0 is None else .5 * ((q[0] - a0) / TILT) ** 2
        return float((p * p).sum() / (p.sum() + 2)) * 100 - pen - .3 * (q[2] / .004) ** 2
    A = [a0] if a0 is not None else np.arange(.08, .62, .04); best = sorted(((score((a, b, c)), (a, b, c)) for a in A for b in np.linspace(-1.1, 1.1, 34) for c in (-.004, 0, .004)), reverse=True); best = best[:6] if not many else best[:3 * many:1]; out = []
    for v, q in best:
        q = np.array(q); s = np.array([.04, .06, .002])
        for i in range(170):
            t = q + rng.normal(0, 1, 3) * s
            if not .03 < t[0] < .9: continue
            w = score(t)
            if w > v: v, q = w, t
            if i % 34 == 33: s = s * .5
        out.append((v, tuple(q)))
    if many:          # the best few that really differ
        keep = []
        for o in sorted(out, reverse=True):
            if all(abs(o[1][0] - k[1][0]) > .03 or abs(o[1][1] - k[1][1]) > .08 for k in keep): keep.append(o)
        return keep[:many]
    return max(out)


def cut(maps, W, H, q, ground, traffic, high, foot, side, trust=None):
    """The road laid flat under this view and cut into bands: the borders E, and how well it all fits. A lower camera sees fewer meters of road,
    so every meter counts for more; that keeps the scores of different heights comparable."""
    a, b, d = maps; b0 = b; e = b[3]; F = Flat(q, W, H, ground, high, foot, side); r = WIDE * (1 if ground is not None else high / HIGH); U = np.arange(-r, r, DU); w = d[1:] / (d[1:].sum(0) + 1e-6)
    P = [a[0]] + [a[MAIN.index(t)] * (w[0 if k == "away" else 1] if k else 1) for t, k in CLS[1:]]; X, ok = F.look([p.astype("f4") for p in P] + [b0[c].astype('f4') for c in range(3)] + [cv2.GaussianBlur(e, (0, 0), .7)], U); e2 = X.pop(); O = np.stack(X[-3:]); X = np.stack(X[:-3])
    if traffic is not None: X = X * traffic(F, U)[:, None]; X /= X.sum(0) + 1e-6
    lp = np.log(np.clip(X, .03, 1)); lp[:, ~ok] = 0; lp[0][~ok] = 0; e2 = e2 * ok
    even = 1 if ground is not None else HIGH / high * (trust or 1); n = len(F.z); K = 5; part = np.array_split(np.arange(n), K); C = np.stack([np.concatenate([np.zeros((len(CLS), 1)), np.cumsum(lp[:, r].sum(1), 1)], 1) for r in part], 1)      # class, part, u
    seen = np.stack([np.r_[0, np.cumsum(ok[r].sum(0))] for r in part]); line = e2.sum(0) / np.maximum(ok.sum(0), 12); nU = len(U); best = np.full(nU + 1, -1e18); best[0] = 0; prev = np.zeros(nU + 1, int)
    wd = np.arange(1, 56); pri = np.stack([np.zeros(len(wd))] + [-.5 * ((wd * DU - WIDTH[t][0]) / WIDTH[t][1]) ** 2 for t, _ in CLS[1:]]); lo = np.array([0] + [.9 if t == "bike" else 1.4 if t in ("parking", "loading") else 2.0 for t, _ in CLS[1:]]); pri[wd[None] * DU < lo[:, None]] = -40
    gain = np.r_[0, line, 0][:nU + 1]; gain = np.maximum(gain, np.r_[gain[1:], 0])
    for j in range(1, nU + 1):
        i = np.arange(max(0, j - 55), j); k = j - i - 1; S = C[:, :, [j]] - C[:, :, i]; area = np.maximum(seen[:, j] - seen[:, i].T, 0).T                     # class, part, i
        m = (S * .2 * even + COST['width'] * pri[:, None, k] * (area > 8)).max(0).sum(0) + COST['edge'] * gain[j] * (area.sum(0) > 0) - COST['band'] * (area.sum(0) > 0)
        t = best[i] + m; x = int(t.argmax()); best[j], prev[j] = t[x], i[x]
    E = [nU]
    while E[-1] > 0: E.append(int(prev[E[-1]]))
    E = E[::-1]; empty = 0          # bands without road cost nothing when heights are compared: their number only says how wide the picture is
    for i, j in zip(E, E[1:]):
        A = seen[:, j] - seen[:, i]; m = (C[:, :, j] - C[:, :, i]) * .2 * even + COST['width'] * pri[:, None, j - i - 1] * (A > 8)
        empty += A.sum() > 0 and (m.argmax(0)[A > 0] == 0).all()
    return dict(F=F, U=U, ok=ok, lp=lp, e2=e2, O=O, pri=pri, E=E, w=w, score=float(best[nU]) + COST['band'] * empty)


def find(maps, shape, ground=None, traffic=None, driven=None, foot=FOOT):
    """maps = (main, over, direction) from the network. Returns lanes (without bus stops and crossings) and the fitted view."""
    a, b, d = maps; H, W = shape; b0 = b; e = b[3]; road = 1 - a[0]
    if ground is not None and ground.info.get("scale_sd", 1) > .2: ground = None
    seam = e
    if ground is None and SEAM:          # the borders between kinds of road also show where the road is heading
        z = np.stack([cv2.GaussianBlur(x, (0, 0), 1.0) for x in a]); g = np.hypot(np.gradient(z, axis=1), np.gradient(z, axis=2)).max(0); seam = np.maximum(e, np.clip(SEAM * g, 0, 1)).astype("f4")
    v, q = fit(seam, road, W, H, ground, foot=foot); side = False
    if ground is not None:          # does the road cross the picture? Then the lanes fit much better that way. Without a measured camera this can't be told reliably.
        v2, q2 = fit(seam, road, W, H, ground, foot=foot, side=True); A, B = (cut(maps, W, H, z, ground, traffic, HIGH, foot, t)["score"] for z, t in ((q, False), (q2, True)))
        if B - A > SIDE * abs(A): v, q, side = v2, q2, True
    if ground is None:          # nobody measured the camera: take the height at which the lanes come out as wide as lanes are
        T = []
        for v, q in fit(seam, road, W, H, None, foot=foot, many=VIEWS):
            usual = 1.55 * np.exp(5 * max(q[0], 0))          # a camera that looks down steeply usually hangs high, a level one is held in the hand
            for h in HEIGHTS: z = (q[0], q[1], q[2] * HIGH / h); T.append((cut(maps, W, H, z, None, traffic, h, foot, side, PICK)["score"] - USUAL * np.log(h / usual) ** 2 + SHARP * v, h, v, z))
        _, high, v, q = max(T)
    else: high = HIGH
    G = cut(maps, W, H, q, ground, traffic, high, foot, side); F, U, ok, lp, e2, O, pri, E, w = (G[k] for k in ("F", "U", "ok", "lp", "e2", "O", "pri", "E", "w")); n = len(F.z); nU = len(U); b0 = b; pull = {}
    def bend(u):
        """Follow the edge from near to far, at most .7 m off the straight line."""
        if u in pull: return pull[u]
        o = np.arange(-7, 8); c = np.stack([e2[:, np.clip(u + x, 0, nU - 1)] for x in o], 1) - .012 * np.abs(o); D = np.zeros_like(c); B = np.zeros(c.shape, int); D[0] = c[0]; J = .22 * np.abs(o[:, None] - o[None])
        for z in range(1, n): t = D[z - 1][None] - J; B[z] = t.argmax(1); D[z] = c[z] + t.max(1)
        r = [int(D[-1].argmax())]
        for z in range(n - 1, 0, -1): r.append(int(B[z][r[-1]]))
        pull[u] = cv2.GaussianBlur(np.float32(o[np.array(r[::-1])])[:, None], (1, 7), 0)[:, 0] * DU + U[min(u, nU - 1)] - DU / 2; return pull[u]
    went = F.look([np.float32(driven >= 2)], U)[0][0] * ok if driven is not None else None      # where at least two vehicles drove
    lanes, over = [], []
    for i, j in zip(E, E[1:]):
        if (j - i) * DU < .9: continue
        s = slice(i + max(1, (j - i) // 8), j - max(1, (j - i) // 8)); in_ = ok[:, s].mean(1); r = lp[:, :, s].sum(2) / np.maximum(ok[:, s].sum(1), 1); r = r * np.minimum(in_ * 2, 1) + .15 * np.maximum(pri[:, min(j - i, 55) - 1], -6)[:, None]
        # type along the lane: it changes rarely
        D = np.zeros((n, len(CLS))); B = np.zeros((n, len(CLS)), int); D[0] = r[:, 0]
        for z in range(1, n): t = D[z - 1][None] - COST['turn'] * (1 - np.eye(len(CLS))); B[z] = t.argmax(1); D[z] = r[:, z] + t.max(1)
        c = [int(D[-1].argmax())]
        for z in range(n - 1, 0, -1): c.append(int(B[z][c[-1]]))
        c = np.array(c[::-1]); z0 = 0
        while z0 < n:
            z1 = z0
            while z1 + 1 < n and c[z1 + 1] == c[z0]: z1 += 1
            saw = z1          # where the network itself saw the lane; only that says how sure it is
            if went is not None and c[z0] in (1, 2, 3, 4) and z1 - z0 >= COST['run']:      # the network gives up in the distance; the lane goes on as far as vehicles do
                while z1 + 1 < n and c[z1 + 1] == 0 and in_[z1 + 1] > .3 and went[z1 + 1, s].sum() > .5 * ok[z1 + 1, s].sum(): z1 += 1
            if c[z0] and z1 - z0 >= COST['run'] and in_[z0:z1 + 1].max() > .3:
                k = np.arange(z0, min(z1 + 2, n)); k = k[in_[k] > .05]
                if len(k) >= 4:
                    L_, R_ = (F.pix(bend(x)[k], F.z[k]) for x in ((j, i) if side else (i, j))); t, way = CLS[c[z0]]; k5 = k[:: 1]
                    kn = k[k <= saw + 1]; p = float(np.exp(lp[c[z0], kn][:, s][ok[kn][:, s]].mean())) if ok[kn][:, s].any() else 0
                    if side and way: way = "both"          # the network only knows away and toward; traffic will tell
                    if way is None: way = "away" if w[0].mean() > 2 else "none"
                    lanes.append(dict(type=t, dir=way, left=thin(L_, W), right=thin(R_, W), conf=round(p, 2), by="found", width=round((j - i) * DU, 1)))
            z0 = z1 + 1
        # bus stops, crosswalks and keep-clear boxes: the stretch of this band where they are
        for c_, name in enumerate(("bus_stop", "crosswalk", "junction")):
            r = np.where(in_ > .2, (O[c_][:, s] * ok[:, s]).sum(1) / np.maximum(ok[:, s].sum(1), 1), 0); r = np.convolve(r, [.25, .5, .25], "same"); on = r > .5; z0 = 0
            while z0 < n:
                if not on[z0]: z0 += 1; continue
                z1 = z0
                while z1 + 1 < n and (on[z1 + 1] or on[min(z1 + 3, n - 1)] and r[z1 + 1] > .3): z1 += 1
                k = np.arange(z0, min(z1 + 2, n)); m_ = F.z[k[-1]] - F.z[k[0]]
                if len(k) >= 3 and (m_ > 6 if name == "bus_stop" else m_ > 2): over.append((name, i, j, k, float(r[z0:z1 + 1].mean())))
                z0 = z1 + 1
    for name in ("bus_stop", "crosswalk", "junction"):          # neighbors that belong together become one shape
        g = [o for o in over if o[0] == name]
        while g:
            q_ = [g.pop(0)]
            while True:
                x = next((o for o in g if any((o[1] == p[2] or o[2] == p[1]) and len(set(o[3]) & set(p[3])) > 1 for p in q_)), None) if name != "bus_stop" else None
                if x is None: break
                g = [o for o in g if o is not x]; q_.append(x)
            i, j = min(o[1] for o in q_), max(o[2] for o in q_); k = np.arange(min(o[3][0] for o in q_), max(o[3][-1] for o in q_) + 1)
            lanes.append(dict(type=name, dir="none", left=thin(F.pix(bend(i)[k], F.z[k]), W), right=thin(F.pix(bend(j)[k], F.z[k]), W), conf=round(float(np.mean([o[4] for o in q_])), 2), by="found"))
    return lanes, dict(view=[round(float(x), 4) for x in q], sharp=round(v, 2), high=high, side=side)


def thin(p, W):
    k = W / 352; p = np.clip(p, [-60 * k, -60 * k], [W + 60 * k, 9e3]).astype("f4"); q = cv2.approxPolyDP(p[:, None], .7 * k, False)[:, 0]; return [[round(float(x), 1), round(float(y), 1)] for x, y in q]
