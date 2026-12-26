"""Lane finder against lane finder, on drawn streets that neither has learned from.
  python tools/compare_lanes.py NEW [NEW ...]      for example more0 more1 more2 more3: every street is judged by the network that left it out
The current network (lanenet2_all) learned from labels/lanes, so those streets are never compared. Same steps as the running system (work.setup), nothing is written.
Against the network of the same part instead: python tools/compare_lanes.py dino0 dino1 base=more        (also the streets of labels/lanes, as neither has seen them)
Only the old streets or only the photos of December 2026: only=streets or only=photos
More pictures: python tools/compare_lanes.py more0 out=folder    drawn by eye | current | new"""
import json, sys
from pathlib import Path
import cv2, numpy as np
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R))
from lanewatch import lanenet as N, netlanes as nl, lanes as L, store
from lanewatch.background import main_view


def find(net, cam, v, bg, drive, hint):
    N.see = lambda img: hint
    try: over = store.driven(cam, v, main_view(cam)[1], bg.shape[:2])
    except Exception: over = None
    g = nl.ground_of(cam, v, bg.shape); m = N.predict(net, bg, drive=drive, hint=hint); ln, _ = nl.from_maps(m, bg.shape[:2], g, over, cam[:2] == "00")
    try: ln = nl.curb(nl.refine(ln, cam, bg.shape[:2]), cam, bg.shape[:2])
    except Exception: pass
    return ln


def report(name, rows, px):
    t, a = nl.table(rows); f = sum(int(s.split(" of ")[1].split()[0]) for s in t.values()); k = sum(int(s.split()[0]) for s in t.values()); n = sum(int(s.split(", ")[1].split()[0]) for s in t.values())
    print(f"\n{name}: {len(rows)} streets; shape found {a[0]} of {a[1]} ({a[0]/a[1]:.0%}); shape and type right {k} of {n} drawn ({k/n:.0%}), {k} of {f} found ({k/max(f,1):.0%}); direction right {a[2]} of {a[3]}")
    for ty, s in t.items(): p = px[ty]; print("  ", ty.ljust(10), s.ljust(38), f"road area found {100*p[0]/max(p[2],1):.0f}%, right {100*p[0]/max(p[1],1):.0f}%")


def main(folds, out=None, base=None, only=None):
    old = None if base else N.get("all"); res = {k: ([], {t: [0, 0, 0] for t in L.TYPES}) for k in ("current", "new")}; done = 0
    for fo in folds:
        new = N.get(fo); ims = []; old = N.get(base + fo[4:]) if base else old
        for f in N.left_out(fo):
            if not base and Path(f).parent == R / "labels/lanes": continue
            if only and (Path(f).parent == R / "labels/v5/lanes") != (only == "photos"): continue
            j = json.loads(Path(f).read_text(encoding="utf8")); cam, v = Path(f).stem.rsplit("_", 1); bg = cv2.imread(str(R / f"data/views/{cam}/{v}.png"))[:, :, ::-1].copy(); h = R / f"data/views/{cam}/{v}_street.npz"
            if not j.get("usable", True) or not j["lanes"]: continue
            hint = np.load(h)["bg"].astype("f4"); drive = N.drive(cam); sh = bg.shape[:2]; ok = np.ones(sh, np.uint8); [cv2.fillPoly(ok, [np.int32(a)], 0) for a in j.get("skip", [])]; ok = ok > 0; row = [L.draw(bg, j["lanes"], 1.4)]
            for k, net in (("current", old), ("new", new)):
                ln = [l for l in find(net, cam, v, bg, drive, hint) if (q := L.raster([l], sh, 1) > 0).any() and (q & ok).sum() > .5 * q.sum()]; res[k][0].append(nl.match(ln, j["lanes"], sh)); row.append(L.draw(bg, ln, 1.4))
                for t in L.TYPES:
                    A, B = (np.any([L.raster([l], sh, 1) > 0 for l in q if l["type"] == t] or [np.zeros((1, 1), bool)], 0) for q in (ln, j["lanes"])); p = res[k][1][t]; A, B = A & ok, B & ok; p[0] += (A & B).sum(); p[1] += A.sum(); p[2] += B.sum()
            if len({x.shape for x in row}) == 1: ims.append(np.hstack(row))
        if out:
            Path(out).mkdir(parents=True, exist_ok=True)
            for p in range(0, len(ims), 5):
                s = [x for x in ims[p:p + 5] if x.shape == ims[p].shape]; cv2.imwrite(f"{out}/{fo}_{p // 5}.jpg", np.vstack(s)[:, :, ::-1])
    for k in res: report(k, *res[k])
    a, b = ([r[1][0] / max(r[1][1], 1) for r in res[k][0]] for k in ("current", "new")); print(f"\nstreet by street: new better on {sum(y > x + 1e-9 for x, y in zip(a, b))}, worse on {sum(y < x - 1e-9 for x, y in zip(a, b))}, same on {sum(abs(x - y) < 1e-9 for x, y in zip(a, b))}")


if __name__ == "__main__": main([a for a in sys.argv[1:] if "=" not in a], next((a[4:] for a in sys.argv[1:] if a.startswith("out=")), None), next((a[5:] for a in sys.argv[1:] if a.startswith("base=")), None), next((a[5:] for a in sys.argv[1:] if a.startswith("only=")), None))
