"""From the network's maps to lanes with a left and a right edge.
  python -m lanewatch.netlanes write [which]      finds lanes for the cameras and stores them in data/lanes/auto
  python -m lanewatch.netlanes score [fold]       compares with the hand drawings of the build cameras left out of that fold
"""
import json, sys
from pathlib import Path
import cv2, numpy as np
from scipy import ndimage as nd
from . import lanes as L
from .background import main_view
from .lanenet import MAIN, OVER

ROOT = Path(__file__).resolve().parent.parent


def spans(m, rows):
    """Left and right border of a region along rows of the picture (its widest unbroken piece in each row)."""
    a, b, y = [], [], []
    for r in rows:
        x = np.flatnonzero(m[r])
        if not len(x): continue
        g = np.flatnonzero(np.diff(x) > 3); s = np.r_[x[0], x[g + 1]]; e = np.r_[x[g], x[-1]]; i = int((e - s).argmax())
        a.append(s[i] - .5); b.append(e[i] + .5); y.append(r)
    return np.array(a), np.array(b), np.array(y)


def smooth(v, y, tol=1.0):
    """Few straight pieces that stay within about `tol` of the border."""
    k = min(9, len(v) // 2 * 2 - 1); v = nd.median_filter(v, k, mode="nearest") if k >= 3 else v; v = nd.gaussian_filter1d(v, 1.2, mode="nearest")
    p = cv2.approxPolyDP(np.float32(np.stack([v, y], 1))[:, None], tol, False)[:, 0]; return p if len(p) >= 2 else np.float32([[v[0], y[0]], [v[-1], y[-1]]])


def edges_of(m):
    ys, xs = np.nonzero(m); h, w = np.ptp(ys) + 1, np.ptp(xs) + 1; H, W = m.shape
    if h < 6 and w < 6: return None
    flat = h < .42 * w; q = m.T if flat else m; r = np.flatnonzero(q.any(1)); a, b, y = spans(q, range(r[-1], r[0] - 1, -1))
    if len(y) < 5: return None
    A, B = smooth(a, y), smooth(b, y)
    if flat:
        A, B = A[:, ::-1], B[:, ::-1]                        # road runs sideways: start at the end that is nearer to the camera
        near = A[0, 1] + B[0, 1] >= A[-1, 1] + B[-1, 1]
        if not near: A, B = A[::-1], B[::-1]
        d = (A[-1] + B[-1]) - (A[0] + B[0]); s = (B[0] - A[0]); A, B = (A, B) if d[0] * s[1] - d[1] * s[0] > 0 else (B, A)
    return A, B


def lanes_from(maps, shape, least=60):
    """maps = (main, over, direction) from the network; shape = height, width of the picture."""
    a, b, d = maps; h, w = a.shape[1:]; sx, sy = shape[1] / w, shape[0] / h; S = np.array([sx, sy]); a = np.stack([cv2.GaussianBlur(x, (0, 0), .8) for x in a]); d = np.stack([cv2.GaussianBlur(x, (0, 0), 2) for x in d])
    top = a.argmax(0); road = top > 0; e = b[3]; out = []; way = d[1:].argmax(0)
    # pieces of road between edges; an edge also runs where the type or the driving direction changes
    key = np.where(road, top * 2 + np.where(np.isin(top, (1, 2)), way, 0), 0); turn = np.zeros((h, w), bool); turn[:, 1:] |= key[:, 1:] != key[:, :-1]; turn[1:] |= key[1:] != key[:-1]
    wall = np.maximum(e, turn * .8); core = road & (wall < .45); core = nd.binary_opening(core, iterations=1); mark, n = nd.label(core); size = np.bincount(mark.ravel()); small = size < 25; small[0] = False; mark[small[mark]] = 0
    if not mark.any(): return []
    ws = cv2.watershed(cv2.cvtColor((255 * np.clip(wall, 0, 1)).astype(np.uint8), cv2.COLOR_GRAY2BGR), np.where(road, mark, mark.max() + 1).astype(np.int32).copy()); ws[(ws > mark.max()) | (ws < 0)] = 0
    ids = [i for i in np.unique(ws) if i > 0]
    # join pieces that belong to one lane: same type and hardly an edge between them
    par = {i: i for i in ids}; find = lambda i: i if par[i] == i else find(par[i]); kind = {i: int(np.bincount(top[ws == i], minlength=6)[1:].argmax() + 1) for i in ids}; dr = {i: float((d[1] - d[2])[ws == i].mean()) for i in ids}
    big = {i: nd.binary_dilation(ws == i, iterations=2) for i in ids}
    for x, i in enumerate(ids):
        for j in ids[x + 1:]:
            t = big[i] & big[j] & road
            if t.sum() > 8 and kind[i] == kind[j] and np.median(nd.maximum_filter(e, 3)[t]) < .3 and dr[i] * dr[j] > -.02: par[find(j)] = find(i)
    for r in {find(i) for i in ids}:
        m = np.isin(ws, [i for i in ids if find(i) == r]); m = nd.binary_closing(np.pad(m, 4), iterations=3)[4:-4, 4:-4]; lab, k = nd.label(m)
        if k > 1: m = lab == 1 + np.bincount(lab.ravel())[1:].argmax()
        if m.sum() < least: continue
        t = int(np.array([a[c][m].mean() for c in range(1, 6)]).argmax() + 1); E = edges_of(m)
        if E is None: continue
        A, B = E; v = d[:, m].mean(1); q = float(a[t][m].mean())
        out.append(dict(type=MAIN[t], dir="none" if MAIN[t] == "parking" and v[0] > .6 else ("away" if v[1] > v[2] else "toward"), left=(np.round((A + .5) * S, 1)).tolist(), right=(np.round((B + .5) * S, 1)).tolist(), conf=round(q, 2), by="found", area=int(m.sum())))
    for c, name in enumerate(OVER[:3]):
        lab, k = nd.label(b[c] > .5)
        for i in range(1, k + 1):
            m = lab == i
            if m.sum() < least: continue
            E = edges_of(m)
            if E is None: continue
            out.append(dict(type=name, dir="none", left=np.round((E[0] + .5) * S, 1).tolist(), right=np.round((E[1] + .5) * S, 1).tolist(), conf=round(float(b[c][m].mean()), 2), by="found", area=int(m.sum())))
    x = lambda l: np.mean([l["left"][0][0], l["right"][0][0]]); out.sort(key=lambda l: (l["type"] in OVER, x(l)))
    for i, l in enumerate(out, 1): l["id"] = i
    return out


def both(net, bg, ground=None, drive="left", driven=None):
    """Bands for the lanes, plain shapes for bus stops, crosswalks and keep-clear boxes."""
    from .lanenet import predict
    return from_maps(predict(net, bg, drive=drive), bg.shape[:2], ground, driven)


def from_maps(m, shape, ground=None, driven=None):
    from . import bands
    ln, info = bands.find(m, shape, ground, driven=driven); k = shape[1] / 352
    M = lambda l: L.raster([l], shape, 1) > 0; ln = [l for l in ln if M(l).sum() > bands.COST["area"] * k * k and l["conf"] > bands.COST["conf"]]
    x = lambda l: (l["type"] in OVER, np.mean([l["left"][0][0], l["right"][0][0]])); ln.sort(key=x)
    for i, l in enumerate(ln, 1): l["id"] = i; l.pop("area", None)
    return ln, info


PLAIN = dict(area=170, cover=.35, conf=.5, over="plain")


def rest(m, ln, shape):
    """The bands follow the main road. Lanes the network sees elsewhere (side streets, separated bike lanes, bays) are added with their plain shape,
    and crossings and bus stops, which don't follow the bands, keep the shape the network gives them."""
    k = shape[1] / 352; M = lambda l: L.raster([l], shape, 1) > 0; got = np.any([M(l) for l in ln if l["type"] in MAIN] or [np.zeros(shape, bool)], 0); P = lanes_from(m, shape, least=40)
    if PLAIN["over"] == "plain": ln = [l for l in ln if l["type"] not in ("bus_stop", "crosswalk")]
    for l in P:
        a = M(l); n = a.sum()
        if l["type"] in OVER:
            if PLAIN["over"] == "plain" and l["type"] in ("bus_stop", "crosswalk") and n > 90 * k * k: ln.append(l)
        elif n > PLAIN["area"] * k * k and (a & got).sum() < PLAIN["cover"] * n and l["conf"] > PLAIN["conf"]: ln.append({**l, "aside": True}); got |= a
    return ln


def refine(ln, cam, shape):
    """What the traffic shows settles the driving direction, and which lanes at the side are really rows of parked vehicles."""
    from .events import warp
    from .store import when
    v, C = main_view(cam); H, W = shape; main = [l for l in ln if l["type"] in MAIN]; M = {l["id"]: L.raster([l], shape, 1) > 0 for l in main}; up = {i: 0 for i in M}; down, thru, held, places = dict(up), dict(up), dict(up), {i: [] for i in M}; looks = 0; T = []
    axis = {l["id"]: (np.array(l["left"][-1]) + l["right"][-1] - l["left"][0] - l["right"][0]) / 2 for l in main}
    for key, c in C.items():
        p = ROOT / f"data/tracks/{cam}/{key}.json"
        if str(c.get("view")) != str(v) or not p.exists(): continue
        r = json.loads(p.read_text()); looks += 1; full = set(); T.append(when(key, cam))
        for k in r.get("tracks", []):
            if k["score"] < .45 or k["type"] in ("bicycle", "motorcycle"): continue
            B = warp(np.array(k["box"]), c.get("H")); h = B[:, 3] - B[:, 1]; x = np.clip((B[:, 0] + B[:, 2]) / 2, 0, W - 1).astype(int); y = np.clip(B[:, 3] - .12 * h, 0, H - 1).astype(int); on = {i: float(m[y, x].mean()) for i, m in M.items()}
            if not on or max(on.values()) < .6: continue
            i = max(on, key=on.get); step = np.array([x[-1] - x[0], y[-1] - y[0]], float)
            if k["move"] > 1.0 * k["size"]:
                a = axis[i] / (np.linalg.norm(axis[i]) + 1e-6); g = step @ a; thru[i] += 1
                if abs(g) > .7 * np.linalg.norm(step): up[i] += g > 0; down[i] += g < 0
            elif k["stops"] and sum(b - a for a, b, _ in k["stops"]) > .8 * r.get("seconds", 10): full.add(i); q = np.median(B, 0); places[i].append(((q[0] + q[2]) / 2, q[3], q[2] - q[0]))
        for i in full: held[i] += 1
    for l in main:
        i = l["id"]; n = up[i] + down[i]
        if l["type"] in ("travel", "bus", "bike") and n >= 5 and max(up[i], down[i]) > .8 * n: l["dir"] = "away" if up[i] > down[i] else "toward"
        # Only driving can show that a "bike lane" is something else. Standing vehicles never change a lane's type: they may be what blocks it.
        if l["type"] == "bike" and l["conf"] < .7 and thru[i] >= 5 and thru[i] > .04 * sum(thru.values()): l["type"], l["why"] = "travel", "cars drive here all the time"
        l["seen"] = dict(looks=looks, drove=thru[i], stood=held[i])
    return ln


def curb(ln, cam, shape):
    """Add a lane beside an outer one where vehicles keep standing outside every lane that was found: usually the curb lane.
    What it is for isn't known, so nothing in it is called a blockage."""
    from .events import resample, warp
    v, C = main_view(cam); H, W = shape; ln = [l for l in ln if l.get("by") != "traffic"]; road = L.raster(ln, shape, 1) > 0; pts = []; looks = 0
    for key, c in C.items():
        p = ROOT / f"data/tracks/{cam}/{key}.json"
        if str(c.get("view")) != str(v) or not p.exists(): continue
        r = json.loads(p.read_text()); looks += 1
        for k in r.get("tracks", []):
            if k["score"] < .45 or k["type"] in ("bicycle", "motorcycle") or not k["stops"]: continue
            b = np.median(warp(np.array(k["box"]), c.get("H")), 0); x, y = (b[0] + b[2]) / 2, b[3] - .12 * (b[3] - b[1])
            if 0 <= x < W and 0 <= y < H and not road[int(y), int(x)]: pts.append((x, y, b[2] - b[0], key))
    if looks < 5: return ln
    new = []
    for l in ln:
        if l["type"] not in ("travel", "bus", "bike"): continue
        a, b = resample(np.array(l["left"], float), 12), resample(np.array(l["right"], float), 12)
        for A, B, side in ((b, b + (b - a), "right"), (a + (a - b), a, "left")):
            q = dict(l, left=A.round(1).tolist(), right=B.round(1).tolist()); m = L.raster([q], shape, 1) > 0
            if m.sum() < 60 or (m & road).sum() > .3 * m.sum(): continue
            mine = [t for t in pts if m[int(t[1]), int(t[0])]]; K = {t[3] for t in mine}; new.append((len(K), q, m, l["type"]))
    taken = road.copy()
    for n, q, m, ty in sorted(new, key=lambda x: -x[0]):
        if n < 3 or n < .15 * looks or (m & taken).sum() > .3 * m.sum(): continue
        taken |= m; ln.append({**{k: q[k] for k in ("dir", "left", "right")}, "type": "travel", "conf": .3, "by": "traffic", "id": max(x["id"] for x in ln) + 1, "why": "vehicles keep standing here"})
    return ln


def ground_of(cam, v, shape):
    from .ground import Ground
    p = ROOT / f"data/views/{cam}/ground_{v}.json"
    if not p.exists(): return None
    q = json.loads(p.read_text()); return Ground(q.pop("f"), q.pop("a"), q.pop("h"), shape[1], shape[0], **q)


def match(found, true, shape, loose=.5):
    """Pairs found lanes with drawn ones by overlap. Returns per type: right, found, drawn; and typical edge error in lane widths."""
    R = {}; M = lambda l: L.raster([l], shape, 1.5) > 0; F, T = [M(l) for l in found], [M(l) for l in true]; I = np.array([[(f & t).sum() / max((f | t).sum(), 1) for t in T] for f in F]).reshape(len(F), len(T))
    for ty in L.TYPES:
        f = [i for i, l in enumerate(found) if l["type"] == ty]; t = [i for i, l in enumerate(true) if l["type"] == ty]; ok = 0
        if f and t:
            from scipy.optimize import linear_sum_assignment as lsa
            s = I[np.ix_(f, t)]; r, c = lsa(-s); ok = int((s[r, c] > loose).sum())
        R[ty] = np.array([ok, len(f), len(t)])
    any_ = (I.max(0) > loose).sum() if len(F) and len(T) else 0
    way = [found[int(I[:, j].argmax())]["dir"] == t["dir"] for j, t in enumerate(true) if t["type"] in ("travel", "bus") and t["dir"] in ("away", "toward") and len(F) and I[:, j].max() > loose]
    return R, (int(any_), len(T), sum(way), len(way))


def table(rows):
    s = {t: sum(r[0][t] for r in rows) for t in L.TYPES}; o = {}
    for t, (k, f, n) in s.items(): o[t] = f"{k} right of {f} found, {n} drawn"
    return o, tuple(np.sum([r[1] for r in rows], 0))


if __name__ == "__main__":
    from . import lanenet as N
    if sys.argv[1] == "score":
        k = sys.argv[2]; net = N.get(k); files = N.folds([str(p) for p in (ROOT / "labels/lanes").glob("*.json")])[int(k)]; rows, ims = [], []
        for f in files:
            j = json.loads(Path(f).read_text()); cam, v = Path(f).stem.rsplit("_", 1); bg = cv2.imread(str(ROOT / f"data/views/{cam}/{v}.png"))[:, :, ::-1].copy()
            ln, _ = both(net, bg, ground_of(cam, v, bg.shape)); rows.append(match(ln, j["lanes"], bg.shape[:2])); ims.append(np.hstack([L.draw(bg, ln, 1.6), L.draw(bg, j["lanes"], 1.6)]))
        t, a = table(rows); print(len(files), f"cameras; {a[0]} of {a[1]} drawn lanes have a found shape that is over half right; direction right for {a[2]} of {a[3]}")
        for x in t.items(): print("  ", *x)
        if len(sys.argv) > 3:
            for p in range(0, min(len(ims), 24), 8): cv2.imwrite(sys.argv[3].replace(".jpg", f"_{p//8}.jpg"), np.vstack([np.hstack(ims[i:i + 2]) for i in range(p, min(p + 8, len(ims) - 1), 2)])[:, :, ::-1])
    else:
        from .clip import chosen
        net = N.get("all"); o = ROOT / "data/lanes/auto"; o.mkdir(parents=True, exist_ok=True)
        for cam in chosen(sys.argv[2] if len(sys.argv) > 2 else "core"):
            v = main_view(cam)[0]; bg = cv2.imread(str(ROOT / f"data/views/{cam}/{v}.png"))[:, :, ::-1].copy(); ln, _ = both(net, bg, ground_of(cam, v, bg.shape)); refine(ln, cam, bg.shape[:2]); (o / f"{cam}_{v}.json").write_text(json.dumps(dict(lanes=ln)))
