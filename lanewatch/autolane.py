"""Find lanes without any training: vehicle paths give the road's shape and directions, paint and surface color give the edges.

The road is flattened to meters and straightened, so every lane becomes a band across one axis (u, meters sideways).
"""
import json, sys
from pathlib import Path
import cv2, numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.optimize import least_squares
from .ground import Ground, SIZE

ROOT = Path(__file__).resolve().parent.parent
DU = 0.1                                   # meters per step across the road


def load(cam, v="0"):
    d = ROOT / f"data/views/{cam}"
    bg = cv2.imread(str(d / f"{v}.png"))[:, :, ::-1]; C = json.loads((d / "clips.json").read_text())
    g = json.loads((d / f"ground_{v}.json").read_text()); T = []
    for key, c in sorted(C.items()):
        p = ROOT / f"data/tracks/{cam}/{key}.json"
        if str(c.get("view")) != str(v) or not p.exists(): continue
        for k in json.loads(p.read_text()).get("tracks", []): k["clip"] = key; T.append(k)
    return bg, Ground(g.pop("f"), g.pop("a"), g.pop("h"), bg.shape[1], bg.shape[0], **g), T


def paths(G, T, W, H):
    """Street path of each vehicle: middle of its footprint, only where the box is whole."""
    out = []
    for k in T:
        if k["type"] in ("motorcycle",) or k["score"] < .35: continue
        B = np.array(k["box"]); ok = (B[:, 0] > 3) & (B[:, 2] < W - 3) & (B[:, 3] < H - 19)
        if ok.sum() < 4: continue
        B = B[ok]; foot = np.stack([(B[:, 0] + B[:, 2]) / 2, B[:, 3]], 1); X = G.to_street(foot)
        near = X[:, 1] < 75
        if near.sum() < 4: continue
        X, B = X[near], B[near]; d = X[-1] - X[0]; n = np.hypot(*d)
        if not k["still"] and n < 4: continue
        ang = 0.0 if k["still"] else np.arctan2(d[0], d[1]); X = G.place(B, np.full(len(B), ang), SIZE[k["type"]])
        out.append(dict(type=k["type"], still=k["still"], dir=0 if k["still"] else (1 if d[1] > 0 else -1), X=X, clip=k["clip"], p=k["p"]))
    return out


def shape(P):
    """Shared curve of the road: x = offset + b z + c z^2, one offset per vehicle."""
    M = [p for p in P if not p["still"] and abs(p["X"][-1, 1] - p["X"][0, 1]) > 8 and p["type"] != "bicycle"]
    if len(M) < 6: return None
    A, y = [], []
    for i, p in enumerate(M):
        z = p["X"][:, 1]; w = 1 / np.sqrt(len(z)) / (1 + z / 40)
        A.append(np.stack([(z - z.mean()) * w, (z**2 - (z**2).mean()) * w / 100], 1)); y.append((p["X"][:, 0] - p["X"][:, 0].mean()) * w)
    A, y = np.concatenate(A), np.concatenate(y)
    r = least_squares(lambda q: np.append(A @ q - y, q[1] * .3), [0, 0], loss="soft_l1", f_scale=.1)
    return r.x[0], r.x[1] / 100, len(M)


class Road:
    def __init__(s, G, b, c): s.G, s.b, s.c, s.k = G, b, c, np.cos(np.arctan(b))
    def u(s, X): return (X[..., 0] - s.b * X[..., 1] - s.c * X[..., 1] ** 2) * s.k
    def pix(s, u, z): u, z = np.broadcast_arrays(np.asarray(u, float), np.asarray(z, float)); return s.G.to_picture(np.stack([u / s.k + s.b * z + s.c * z**2, z], -1))


def flat(bg, R, U, Z):
    m = R.pix(U[None, :], Z[:, None]).astype("f4"); f = cv2.remap(bg, m[..., 0], m[..., 1], cv2.INTER_CUBIC)
    h, w = bg.shape[:2]; ok = (m[..., 0] > 1) & (m[..., 0] < w - 2) & (m[..., 1] > 16) & (m[..., 1] < h - 19)
    return f, ok


def find(bg, G, T):
    H, W = bg.shape[:2]; P = paths(G, T, W, H); s = shape(P)
    if s is None: return None, "not enough moving traffic yet"
    R = Road(G, s[0], s[1]); mv = [p for p in P if not p["still"]]
    for p in P: p["u"] = float(np.median(R.u(p["X"])))
    um = np.array([p["u"] for p in mv]); lo, hi = np.percentile(um, [3, 97]); U = np.arange(lo - 8, hi + 8, DU)
    near = G.to_street(np.array([W / 2, H - 22.0]))[1]; Z = np.geomspace(max(near, 3), min(near * 5, 70), 220)
    F, ok = flat(bg, R, U, Z); F = F.astype("f4"); L = F.max(2)
    lab = cv2.cvtColor(np.clip(F, 0, 255).astype(np.uint8), cv2.COLOR_RGB2LAB).astype("f4")
    def prof(a, q=None):                         # typical value along the road for each sideways step
        a = np.where(ok, a, np.nan)
        with np.errstate(all="ignore"): return np.nan_to_num(np.nanmean(a, 0) if q is None else np.nanpercentile(a, q, 0))
    wide = cv2.blur(L, (int(1.2 / DU), 1)); thin = cv2.GaussianBlur(L, (3, 1), 0) - wide
    paint = prof(np.clip(thin - 6, 0, 40)); yel = prof(np.clip(lab[..., 2] - cv2.blur(lab[..., 2], (15, 1)) - 4, 0, 30))
    red, blue = prof(lab[..., 1], 50) - 128, 128 - prof(lab[..., 2], 50)
    base = np.median(prof(L, 50)[(U > lo) & (U < hi)])
    dens = {d: sum((gaussian_filter1d((np.abs(U - p["u"]) <= DU / 2).astype(float), .45 / DU) for p in mv if p["dir"] == d and p["type"] != "bicycle"), np.zeros(len(U))) for d in (1, -1)}
    paint = gaussian_filter1d(paint + .8 * yel, 1.2); paint /= np.percentile(paint, 97) + 1e-6
    tot = dens[1] + dens[-1]; tot = tot / (tot.max() + 1e-6)
    side = (dens[1] - dens[-1]) / (dens[1] + dens[-1] + .02)
    # best set of edges by dynamic programming: edges like paint and dislike lane middles; bands like usual widths and one direction
    n = len(U); gain = 1.1 * np.clip(paint, 0, 1.2) - 1.3 * tot; cs, cd = np.cumsum(side), np.cumsum(tot)
    best = gain - .4 * np.abs(U - np.clip(U, lo - 2.2, hi + 2.2)); prev = np.full(n, -1)
    for j in range(n):
        for i in range(max(0, j - int(4.6 / DU)), j - int(2.4 / DU) + 1):
            w = (j - i) * DU; t = (cd[j] - cd[i]) * DU
            if t < .05: continue
            v = best[i] + gain[j] + .75 - .8 * ((w - 3.2) / .8) ** 2 * .5 + .5 * abs(cs[j] - cs[i]) / (j - i) + min(t, 1.0) * .9
            if v > best[j]: best[j], prev[j] = v, i
    j = int(best.argmax()); E = [j]
    while prev[j] >= 0: j = int(prev[j]); E.append(j)
    E = E[::-1]
    if len(E) < 2: return None, "no lanes stood out"
    lanes = []; zs = np.geomspace(max(near * .9, 2.5), min(near * 7, 85), 9)
    clips = len({p["clip"] for p in P})
    for i, (a, b) in enumerate(zip(E, E[1:]), 1):
        ua, ub = U[a], U[b]; I = [p for p in P if ua <= p["u"] < ub]; M = [p for p in I if not p["still"]]
        n_b = sum(p["type"] == "bus" for p in M); d = sum(p["dir"] for p in M); st = [p for p in I if p["still"] and p["type"] != "bicycle"]
        sl = slice(a + 5, b - 5); col = dict(red=float(np.median(red[sl]) - np.median(red)), blue=float(np.median(blue[sl]) - np.median(blue)))
        ty, why, conf = "travel", f"{len(M)} vehicles passed", min(.9, .4 + len(M) * .05)
        solo = i in (1, len(E) - 1)
        if solo and len(M) >= 2 and n_b / len(M) >= .6: ty, why, conf = "bus", f"{n_b} of {len(M)} vehicles were buses", .55
        if solo and col["red"] > 6: ty, why, conf = "bus", "red surface", .6
        if len({p["clip"] for p in st}) > .6 * clips and len(M) <= 1: ty, why, conf = "parking", "standing vehicles in most clips", .5
        def edge(u):
            q = R.pix(np.full(len(zs), u), zs); keep = (q[:, 0] > -40) & (q[:, 0] < W + 40) & (q[:, 1] < H - 15); return [[round(float(x), 1), round(float(y), 1)] for x, y in q[keep]]
        l, r = edge(ua), edge(ub)
        if len(l) < 2 or len(r) < 2: continue
        lanes.append(dict(id=i, type=ty, dir="away" if d > 0 else "toward" if d < 0 else "both", left=l, right=r, conf=round(conf, 2), why=why, width=round(float(ub - ua), 1), by="auto"))
    return lanes, dict(vehicles=len(mv), clips=clips, curve=[round(float(x), 4) for x in s[:2]])


if __name__ == "__main__":
    from .clip import chosen
    from . import lanes as L
    ims = []; out = ROOT / "data/lanes"; out.mkdir(exist_ok=True)
    for cam in (chosen(sys.argv[1]) if sys.argv[1][0].isalpha() else sys.argv[1].split(",")):
        try: bg, G, T = load(cam)
        except FileNotFoundError: continue
        ln, info = find(bg, G, T); print(cam, info, [(l["type"], l["dir"], l["width"]) for l in ln or []], flush=True)
        if ln: (out / f"{cam}_0.json").write_text(json.dumps(dict(lanes=ln, info=info)))
        ims.append(L.draw(bg, ln or [], 2))
    if len(sys.argv) > 2 and ims:
        ims = (ims + [np.zeros_like(ims[0])] * (-len(ims) % 4)); cv2.imwrite(sys.argv[2], np.vstack([np.hstack(ims[i:i + 4]) for i in range(0, len(ims), 4)])[:, :, ::-1])
