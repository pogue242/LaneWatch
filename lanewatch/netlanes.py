"""From the network's maps to lanes with a left and a right edge.
  python -m lanewatch.netlanes write [which]      finds lanes for the cameras and stores them in data/lanes/auto
  python -m lanewatch.netlanes score [fold]       compares with the hand drawings of the build cameras left out of that fold
"""
import json, sys
from pathlib import Path
import cv2, numpy as np
from . import lanes as L
from .background import main_view
from .lanenet import MAIN, OVER

ROOT = Path(__file__).resolve().parent.parent


def saved(cam, v):
    """What the street model saw in this picture, if that was kept and the picture is no newer. Running the model again takes minutes without a graphics card."""
    f, g = ROOT / f"data/views/{cam}/{v}_street.npz", ROOT / f"data/views/{cam}/{v}.png"
    return np.load(f)["bg"].astype("f4") if f.exists() and f.stat().st_mtime >= g.stat().st_mtime - 60 else None


def both(net, bg, ground=None, drive="left", driven=None, plate=True, hint=None):
    """Bands for the lanes, plain shapes for bus stops, crosswalks and keep-clear boxes."""
    from .lanenet import predict
    return from_maps(predict(net, bg, drive=drive, hint=hint), bg.shape[:2], ground, driven, plate)


def from_maps(m, shape, ground=None, driven=None, plate=True):
    """plate: the picture has London's name plate along its lower border, so there is no street there."""
    from . import bands
    ln, info = bands.find(m, shape, ground, driven=driven, foot=bands.FOOT if plate else 1); k = shape[1] / 352
    M = lambda l: L.raster([l], shape, 1) > 0; ln = [l for l in ln if M(l).sum() > bands.COST["area"] * k * k and l["conf"] > bands.COST["conf"]]
    x = lambda l: (l["type"] in OVER, np.mean([l["left"][0][0], l["right"][0][0]])); ln.sort(key=x)
    for i, l in enumerate(ln, 1): l["id"] = i; l.pop("area", None)
    return ln, info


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
        net = N.get(); o = ROOT / "data/lanes/auto"; o.mkdir(parents=True, exist_ok=True)
        for cam in chosen(sys.argv[2] if len(sys.argv) > 2 else "core"):
            v = main_view(cam)[0]; bg = cv2.imread(str(ROOT / f"data/views/{cam}/{v}.png"))[:, :, ::-1].copy(); ln, _ = both(net, bg, ground_of(cam, v, bg.shape)); refine(ln, cam, bg.shape[:2]); (o / f"{cam}_{v}.json").write_text(json.dumps(dict(lanes=ln)))
