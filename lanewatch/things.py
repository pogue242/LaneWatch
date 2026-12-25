"""Things in the road that aren't vehicles: cones, barrels, dumpsters and bins, carts, boxes. The vehicle detector knows them, too.
They don't drive, so one look every few seconds is enough. What stays in one place is kept, with when it was there.
  python -m lanewatch.things <camera id> [...]        looks through the stored long videos of a camera and adds the things to their records"""
import json, os, sys
from pathlib import Path
import cv2, numpy as np
from .detect import iou

ROOT = Path(__file__).resolve().parent.parent
KIND = {"Traffic cone": "cone", "Barrel/bucket": "barrel", "Trash bin Can": "bin", "Trolley": "cart", "Carriage": "cart", "Storage box": "box"}
KINDS = ["cone", "barrel", "bin", "cart", "box"]
NAME = dict(cone="a traffic cone", barrel="a barrel", bin="a dumpster or trash can", cart="a cart", box="a box")
HIGH = dict(cone=(.3, 1.5), barrel=(.4, 1.6), bin=(.5, 2.9), cart=(.5, 2.9), box=(.25, 2.9))          # meters
EVERY = 5                               # seconds between two looks
STAY, GAP = 30, 180                     # stood at least this long; hidden by traffic at most this long


def settle(looks, every=EVERY):
    """looks: (seconds, things x [x1 y1 x2 y2 score kind]) in order of time. Returns what stood still, as dicts with a, b, box, kind, score, seen."""
    open_, done = [], []; T = [t for t, _ in looks]
    for t, d in looks:
        d = np.asarray(d, float).reshape(-1, 6); d = d[np.argsort(-d[:, 4])]; used = set()
        for o in [o for o in open_ if t - o["t"][-1] > GAP]: open_.remove(o); done.append(o)
        M = iou(d, np.array([np.median(o["box"][-9:], 0) for o in open_])) if len(d) and open_ else np.zeros((len(d), 0)); taken = []
        for i, q in enumerate(d):
            if taken and iou(q[None], np.array(taken)).max() > .6: continue                          # the same thing under a second name
            taken.append(q); j = next((j for j in np.argsort(-M[i]) if M[i, j] > .45 and j not in used), None) if M.shape[1] else None
            if j is None: open_.append(dict(t=[t], box=[q[:4]], s=[q[4]], k=[int(q[5])]))
            else: used.add(j); o = open_[j]; o["t"].append(t); o["box"].append(q[:4]); o["s"].append(q[4]); o["k"].append(int(q[5]))
    out = []
    for o in done + open_:
        a, b = o["t"][0], o["t"][-1]; n = sum(a <= t <= b for t in T); w = np.bincount(o["k"], o["s"], len(KINDS))
        if b - a < STAY or len(o["t"]) < 4 or len(o["t"]) < .35 * n: continue
        out.append(dict(kind=KINDS[int(w.argmax())], a=round(a, 1), b=round(b, 1), box=[round(float(x), 1) for x in np.median(o["box"], 0)], score=round(float(np.mean(o["s"])), 3), seen=round(len(o["t"]) / n, 2),
                        whole=bool(T and a - T[0] < 2 * every and T[-1] - b < 2 * every)))
    return sorted(out, key=lambda x: x["a"])


def judge(things, st, cars=()):
    """An entry for every thing that stands in a lane where vehicles or bicycles drive. In a parking or loading space it is in nobody's way."""
    out = []; kind = {l["id"]: l["type"] for l in st.lanes}
    for q in things:
        x1, y1, x2, y2 = b = np.array(q["box"], float); w, h = x2 - x1, y2 - y1
        if any(inside(b, np.median(c.box, 0)) > .7 and min(c.t[-1], q["b"]) - max(c.t[0], q["a"]) > .5 * (q["b"] - q["a"]) for c in cars if len(c.t) and c.stops): continue       # a part of a standing vehicle
        if st.g:                                                                                     # as high as such a thing can be?
            p = st.g.to_street(np.array([[(x1 + x2) / 2, y2], [(x1 + x2) / 2 + 1, y2]])); m = h * float(np.hypot(*(p[1] - p[0]))); lo, hi = HIGH[q["kind"]]
            if not np.isfinite(m) or not .6 * lo < m < 1.5 * hi: continue
        if driven_over(q, cars, st) >= 3: continue                                                    # a mark or a lid in the road
        F = np.clip(np.array([[x1 + (i + .5) / 8 * w, y2 - (j + .5) / 3 * min(.3 * h, .5 * w)] for i in range(8) for j in range(3)]) * st.k, 0, np.array([st.shape[1], st.shape[0]]) * st.k - 1).astype(int)
        c = {i: float(m[F[:, 1], F[:, 0]].mean()) for i, m in st.mask.items() if kind[i] not in ("bus_stop", "crosswalk", "junction")}; c = {i: round(v, 2) for i, v in c.items() if v > .1}
        if not c: continue
        main = max(c, key=c.get); L_ = sorted(i for i in c if kind[i] in ("travel", "bus", "bike") and c[i] >= .3); N = NAME[q["kind"]]
        if kind[main] not in ("travel", "bus", "bike"): continue
        where = dict(travel="the travel lane", bus="the bus lane", bike="the bike lane")[kind[main]]; f = dict(thing=True, seen=q["seen"], whole=q["whole"], moved_before=False, moved_after=False, roof=False, room=None)
        if any(l["id"] == main and l.get("by") == "traffic" for l in st.lanes): v, why, conf = "unsure", f"{N} stands where vehicles keep standing, and what this strip is for isn't known", .4
        elif c[main] < .6: v, why, conf = "unsure", f"{N} at the edge of {where}. It may belong to the street", .4
        elif q["score"] < .5 or q["seen"] < .5 or min(w, h) < 10 or q["kind"] == "cone" and w > 1.15 * h: v, why, conf = "unsure", f"looks like {N} in {where}, but it is hard to see", .4
        else: v, why, conf = "blocking", f"{N} stands in {where}", round(min(.85, .45 + .5 * q["score"]), 2)
        out.append(dict(a=q["a"], b=q["b"], lane=main, lanes=L_ or [main], type=q["kind"], box=q["box"], verdict=v, why=why, conf=conf, score=q["score"], facts=f, cover=c))
    return out


def driven_over(q, cars, st):
    """How many vehicles drove right over the spot while the thing stood there."""
    x, y = (q["box"][0] + q["box"][2]) / 2, q["box"][3] - 1; n = 0
    for c in cars:
        if c.type in ("bicycle", "motorcycle") or c.stops or c.t[-1] < q["a"] or c.t[0] > q["b"]: continue
        B = np.asarray(c.box); k = np.nonzero((c.t > q["a"]) & (c.t < q["b"]) & (B[:, 0] < x) & (B[:, 2] > x) & (B[:, 1] < y) & (B[:, 3] > y))[0]
        if not len(k): continue
        i = k[np.abs(B[k, 3] - .15 * (B[k, 3] - B[k, 1]) - y).argmin()]                                # the moment when its wheels are nearest to the spot
        n += bool(cv2.pointPolygonTest(cv2.convexHull(np.float32(st.foot(B[i], c.type))), (float(x), float(y)), False) > 0)
    return n


def inside(a, b):
    """How much of box a lies in box b."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1]); return max(w, 0) * max(h, 0) / max((a[2] - a[0]) * (a[3] - a[1]), 1e-6)


def main(cams):
    from . import video
    from .detect import for_video
    det = None
    for cam in cams:
        for f in sorted((ROOT / f"data/clips/{cam}/long").glob("*.mp4")):
            o = ROOT / f"data/tracks/{cam}/long/{f.stem}.json"
            if not o.exists(): continue
            r = json.loads(o.read_text())
            if "things" in r: continue
            det = det or for_video(); looks, buf = [], []
            def flush(): looks.extend((t, d) for (t, _), d in zip(buf, det.things([x[1] for x in buf]))); buf.clear()
            for t, im in video.frames(f, 1 / EVERY):
                buf.append((t, im))
                if len(buf) == 4: flush()
            if buf: flush()
            r["things"] = settle(looks); tmp = o.with_suffix(".part"); tmp.write_text(json.dumps(r, separators=(",", ":"))); os.replace(tmp, o); print(cam, f.stem, len(looks), "looks,", len(r["things"]), "things that stay", flush=True)


if __name__ == "__main__": main(sys.argv[1:])
