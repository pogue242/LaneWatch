"""Empty-road picture for each camera view, from the clips themselves (no detector needed).

data/views/<camera>/views.json lists views; <n>.png is the reference picture. A turned camera makes a new view.
Every clip gets a line in clips.json: which view it shows and how to line it up.
"""
import json, os, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import cv2, numpy as np
from . import video, view

ROOT = Path(__file__).resolve().parent.parent
SAME, NEAR = 14.0, 60      # px corner shift still the same view; most clips kept in one background


def median_of(path):
    F = [f for _, f in video.frames(path, 1.5) if not view.broken(f)]
    if len(F) < 6: return None, "corrupt"
    st, q = view.quality(F)
    return (np.median(np.stack(F), 0).astype(np.uint8) if st in ("ok", "poor") else None), st


def build(cam, ready_only=False):
    """ready_only: leave clips the detector hasn't read yet for a later round."""
    d = ROOT / "data/views" / cam; d.mkdir(parents=True, exist_ok=True)
    C = json.loads((d / "clips.json").read_text()) if (d / "clips.json").exists() else {}
    V = json.loads((d / "views.json").read_text()) if (d / "views.json").exists() else []
    stack = {}
    for i, v in enumerate(V):
        z = d / f"{i}.npz"; q = d / f"{i}.png"; stack[i] = list(np.load(z)["a"]) if z.exists() else [cv2.imread(str(q))[:, :, ::-1].copy()] if q.exists() else []      # a fresh copy of the project has only the finished picture
    feats = {i: [view.features(x) for x in (s[0], s[len(s) // 2], s[-1])] for i, s in stack.items() if s}
    new = 0
    for p in sorted((ROOT / "data/clips" / cam).rglob("*.mp4")):
        key = p.parts[-2] + "/" + p.stem
        if key in C: continue
        t = ROOT / "data/tracks" / cam / (key + ".json"); j = t.with_suffix(".jpg")
        if ready_only and not t.exists(): continue
        new += 1
        if t.exists() and j.exists():                     # already read once by the detector
            st = json.loads(t.read_text()).get("status"); m = cv2.imread(str(j)); m = m[:, :, ::-1] if m is not None and st in ("ok", "poor") else None
        else: m, st = median_of(p)
        if m is None: C[key] = dict(status=st); continue
        f = view.features(m); best = None
        for i, fs in feats.items():
            for g in fs:
                r = view.align(f, g)
                if r and (best is None or r[1] > best[2]): best = (i, r[0], r[1], r[2])
        if best and best[3] < SAME:
            i, H = best[0], best[1]
            if best[3] < 0.7: H = np.eye(3)
        elif st == "poor" or len(f[0]) < 40: C[key] = dict(status="unsure"); continue
        else:
            i, H = len(V), np.eye(3); V.append(dict(first=key)); stack[i] = []; feats[i] = []
        a = cv2.warpPerspective(m, H, (m.shape[1], m.shape[0]), borderMode=cv2.BORDER_REPLICATE)
        C[key] = dict(status=st, view=i, H=[round(float(x), 5) for x in H[:2].ravel()], shift=round(best[3], 1) if best and best[3] < SAME else 0)
        s = stack[i]; s.append(a)
        if len(feats[i]) < 3 or best[2] < 45:          # light has changed: remember how it looks now
            feats[i] = (feats[i] + [view.features(a)])[-6:]
        if len(s) > NEAR: del s[len(s) // 3]
    if not new: return cam, 0, len(V)
    for i, s in stack.items():
        if not s: continue
        a = np.stack(s); L = a.mean((1, 2, 3))
        # brightest half of the looks gives the clearest markings; the median removes traffic
        k = np.argsort(-L)[: max(5, int(len(L) * .6))]
        cv2.imwrite(str(d / f"{i}.png"), np.median(a[k], 0).astype(np.uint8)[:, :, ::-1])
        np.savez_compressed(d / f"{i}.npz", a=a); V[i]["looks"] = sum(1 for c in C.values() if c.get("view") == i)
    for n, o in (("clips", C), ("views", V)):
        t = d / f"{n}.tmp"; t.write_text(json.dumps(o)); os.replace(t, d / f"{n}.json")
    settle(cam); return cam, new, len(V)


def settle(cam):
    """The view a camera shows most is its main view. Other views that can be lined up with it are carried over to it."""
    d = ROOT / "data/views" / cam; f = d / "clips.json"
    if not f.exists(): return None
    C = json.loads(f.read_text()); n = {}
    for c in C.values():
        if c.get("view") is not None: n[c["view"]] = n.get(c["view"], 0) + 1
    if not n: return None
    m = max(n, key=n.get); old = d / "main.json"
    if old.exists():               # once lanes are settled for a view, it stays the main one
        o = json.loads(old.read_text())["main"]; q = ROOT / f"data/state/setup/{cam}_{o}"
        if o in n and (q.exists() and int(q.read_text()) >= 20 or (ROOT / f"data/lanes/fixed/{cam}_{o}.json").exists()): m = o
    to = {str(m): [1, 0, 0, 0, 1, 0]}; ref = cv2.imread(str(d / f"{m}.png")); F = view.features(ref[:, :, ::-1])
    for k in n:
        p = cv2.imread(str(d / f"{k}.png"))
        if k == m or p is None or p.shape != ref.shape: continue
        r = view.align(view.features(p[:, :, ::-1]), F)
        if r and r[1] >= 35 and r[2] < .3 * ref.shape[1]: to[str(k)] = [round(float(x), 5) for x in r[0][:2].ravel()]
    (d / "main.json").write_text(json.dumps(dict(main=m, to=to, looks=n))); return m, len(to), n


def main_view(cam):
    """Number of the main view, and every clip with the step that lines it up with that view."""
    d = ROOT / "data/views" / cam; f = d / "clips.json"; C = json.loads(f.read_text()) if f.exists() else {}; q = d / "main.json"
    if not q.exists(): return "0", C
    q = json.loads(q.read_text()); m, out = q["main"], {}; up = lambda h: np.vstack([np.float64(h).reshape(2, 3), [0, 0, 1]])
    for k, c in C.items():
        t = q["to"].get(str(c.get("view")))
        if t and c.get("view") != m and c.get("H"): c = {**c, "H": (up(t) @ up(c["H"]))[:2].ravel().tolist(), "view": m}
        out[k] = c
    return str(m), out


if __name__ == "__main__":
    from .clip import chosen
    cams = chosen(sys.argv[1]) if len(sys.argv) > 1 else chosen("build")
    with ProcessPoolExecutor(2) as ex:
        for r in ex.map(build, cams): print(*r, flush=True)
