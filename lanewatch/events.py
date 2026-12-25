"""From vehicles and lanes to a log: who passed, who stopped, what blocked a lane, and what we can't tell.

A vehicle that stands in a lane gets one of
  blocking   it stands where that lane should be free, and it isn't a queue, a red light or a bus at its stop
  waiting    queue or signal
  bus_stop   bus at its own stop
  allowed    parked or loading where that's what the space is for
  unsure     not enough to say
Every entry keeps the facts it was decided on.
"""
import json
from pathlib import Path
import cv2, numpy as np
from .ground import Ground, SIZE
from . import lanes as L, things

ROOT = Path(__file__).resolve().parent.parent
MOTOR = ("car", "van", "truck", "bus")
DEEP = dict(car=.34, van=.30, truck=.26, bus=.22, motorcycle=.3, bicycle=.3)       # part of the box height that is on the road


class Street:
    """Lanes of one view with fast lookups."""
    def __init__(s, lanes, shape, ground=None):
        s.lanes, s.shape, s.g = lanes, shape, ground; s.k = 2.0; s.least = 11 * shape[1] / 352
        s.flat = [l for l in lanes if l["type"] not in ("bus_stop", "crosswalk", "junction")]
        s.mask = {l["id"]: L.raster([l], shape, s.k) > 0 for l in lanes}
        s.axis = {}
        for l in lanes:
            n = 12; a, b = resample(l["left"], n), resample(l["right"], n); s.axis[l["id"]] = (a + b) / 2, np.hypot(*(b - a).T)

    def heading(s, p):
        """Direction of the nearest lane at a picture point, in street meters."""
        best = None
        for l in s.flat:
            ax, wd = s.axis[l["id"]]; d = np.hypot(*(ax - p).T) / (wd + 4); j = int(d.argmin())
            if best is None or d[j] < best[0]: best = (d[j], l["id"], j)
        if best is None: return 0.0
        ax = s.axis[best[1]][0]; j = min(best[2], len(ax) - 2); m = s.g.to_street(ax[j + 1]) - s.g.to_street(ax[j]); return float(np.arctan2(m[0], m[1]))

    def foot(s, box, kind, ang=None):
        """The piece of road a vehicle covers, as a picture polygon."""
        x1, y1, x2, y2 = box; w, h = x2 - x1, y2 - y1
        if s.g:
            f = np.array([(x1 + x2) / 2, y2]); L_, W_, H_ = SIZE.get(kind, SIZE["car"]); ang = s.heading(f) if ang is None else ang
            if kind == "truck":                     # trucks differ a lot in length: take the one that fits the box best
                e = []
                for q in (6, 8, 11, 15): b = s.g.box(s.g.place(np.array(box, float), ang, (q, W_, H_)), ang, (q, W_, H_)); e.append((abs(np.log((b[3] - b[1]) / h)) + abs(np.log((b[2] - b[0]) / w)), q))
                L_ = min(e)[1]
            X = s.g.place(np.array(box, float), ang, (L_, W_, H_)); P = s.g.to_picture(s.g.corners(X, np.float64(ang), (L_, W_, H_)))
            if np.isfinite(P).all() and P[:, 0].min() > x1 - .3 * w - 4 and P[:, 0].max() < x2 + .3 * w + 4 and P[:, 1].min() > y1 - 4 - .3 * h * (s.g.a > .45): return P
        return s.flat_foot(box, kind)

    def feet(s, boxes, kind):
        """Footprints for many boxes of one vehicle at once."""
        if not s.g or kind == "truck": return [s.foot(b, kind) for b in boxes]
        B = np.asarray(boxes, float); d = SIZE.get(kind, SIZE["car"]); w, h = B[:, 2] - B[:, 0], B[:, 3] - B[:, 1]; ang = np.array([s.heading(np.array([(b[0] + b[2]) / 2, b[3]])) for b in B]); X = s.g.place(B, ang, d, 4); P = s.g.to_picture(s.g.corners(X, ang, d))
        ok = np.isfinite(P).all((1, 2)) & (P[..., 0].min(1) > B[:, 0] - .3 * w - 4) & (P[..., 0].max(1) < B[:, 2] + .3 * w + 4) & (P[..., 1].min(1) > B[:, 1] - 4 - .3 * h * (s.g.a > .45))
        return [P[i] if ok[i] else s.flat_foot(B[i], kind) for i in range(len(B))]

    def visible(s, box, kind):
        """How high the box is against what a whole vehicle of that kind and width would have there. Well below 1: the picture's border cuts it off."""
        b = np.array(box, float); w, h = b[2] - b[0], b[3] - b[1]; ang = s.heading(np.array([(b[0] + b[2]) / 2, b[3]])); L_, W_, H_ = SIZE.get(kind, SIZE["car"]); r = []
        for d in [(x, W_, H_) for x in ((6, 8, 11, 15) if kind == "truck" else (L_,))]: p = s.g.box(s.g.place(b, ang, d), ang, d); r.append(h / w * (p[2] - p[0]) / max(p[3] - p[1], 1e-6))
        return float(max(r)) if np.isfinite(r).all() else 0.0

    def used(s, i, F, u, pos):
        """Did a passing vehicle drive in this lane shortly before or after the standing one? One that kept to the next lane didn't go around it."""
        m = s.mask[i]; q = np.clip((np.asarray(F) * s.k).astype(int), 0, np.array(m.shape[::-1]) - 1); d = np.abs(np.asarray(u) - pos); near = (d > .05) & (d < .35); return bool(near.sum() >= 2 and m[q[near][:, 1], q[near][:, 0]].mean() > .3)

    def room(s, i, p, cover):
        """Free width of the lane beside a standing vehicle, in meters."""
        if not s.g: return None
        l = next(l for l in s.lanes if l["id"] == i); e = []
        for k in ("left", "right"):
            q = resample(l[k], 40); e.append(s.g.to_street(q[np.abs(q[:, 1] - p[1]).argmin()]))
        ax = s.axis[i][0]; j = min(int(np.hypot(*(ax - p).T).argmin()), len(ax) - 2); d = s.g.to_street(ax[j + 1]) - s.g.to_street(ax[j]); d = d / (np.hypot(*d) + 1e-6); w = abs(float((e[1] - e[0]) @ [d[1], -d[0]])); r = w * (1 - min(cover, 1)); return round(r, 1) if np.isfinite(r) and w < 25 else None

    def flat_foot(s, box, kind):
        x1, y1, x2, y2 = box; w, h = x2 - x1, y2 - y1; d = max(3.0, min(DEEP.get(kind, .3) * h, .9 * w)); return np.array([[x1 + .08 * w, y2 - d], [x2 - .08 * w, y2 - d], [x2 - .08 * w, y2], [x1 + .08 * w, y2]])

    def share(s, box, kind, ang=None, P=None, cover=True):
        """For each lane: part of the vehicle's footprint inside it, and part of the lane's width it covers."""
        P = (s.foot(box, kind, ang) if P is None else P) * s.k; H, W = int(s.shape[0] * s.k), int(s.shape[1] * s.k); r = {}
        x0, y0 = np.floor(P.min(0)).astype(int); x9, y9 = np.ceil(P.max(0)).astype(int) + 1; X1, Y1, X2, Y2 = max(x0, 0), max(y0, 0), min(x9, W), min(y9, H)
        if X2 - X1 < 1 or Y2 - Y1 < 1: return r
        a = np.zeros((Y2 - Y1, X2 - X1), np.uint8); cv2.fillPoly(a, [np.int32(np.round(P - [X1, Y1]))], 1); area = max(cv2.contourArea(np.float32(P)), 1.0)
        for i, m in s.mask.items():
            n = int((m[Y1:Y2, X1:X2] & (a > 0)).sum()); f = n / max(area, float(a.sum()))
            if f < .04: continue
            r[i] = (f, s.cover(i, P / s.k) if cover else 0)
        return r

    def cover(s, i, P):
        """How much of the lane's width the footprint takes: measured across the lane where the vehicle stands."""
        ax, wd = s.axis[i]; l = next(l for l in s.lanes if l["id"] == i); c = P.mean(0); j = int(np.clip(round(s.along(i, c) * (len(ax) - 1)), 0, len(ax) - 1))
        A, B = resample(l["left"], len(ax))[j], resample(l["right"], len(ax))[j]; d = B - A; n = d @ d + 1e-6; t = ax[min(j + 1, len(ax) - 1)] - ax[max(j - 1, 0)]
        # slide along the lane direction onto the crossing line A-B
        M = np.stack([d, t], 1)
        try: u = np.linalg.solve(M, (P - A).T)[0]
        except np.linalg.LinAlgError: u = (P - A) @ d / n
        return float(np.clip(min(u.max(), 1) - max(u.min(), 0), 0, 1))

    def along(s, i, p):
        """Position along lane i, 0 near the camera to 1 far."""
        a, _ = s.axis[i]; seg = np.diff(a, axis=0); L2 = (seg**2).sum(1) + 1e-6
        t = np.clip(((p - a[:-1]) * seg).sum(1) / L2, 0, 1); d = np.hypot(*(a[:-1] + t[:, None] * seg - p).T); j = int(d.argmin())
        return (j + t[j]) / len(seg)

    def meters(s, p, q):
        return float(np.hypot(*(s.g.to_street(np.asarray(p, float)) - s.g.to_street(np.asarray(q, float))))) if s.g else None


def resample(e, n):
    e = np.asarray(e, float); d = np.r_[0, np.cumsum(np.hypot(*np.diff(e, axis=0).T))]; q = np.linspace(0, d[-1], n)
    return np.stack([np.interp(q, d, e[:, 0]), np.interp(q, d, e[:, 1])], 1)


def warp(box, H):
    if H is None or np.allclose(H, [1, 0, 0, 0, 1, 0], atol=1e-4): return np.asarray(box, float)
    b = np.asarray(box, float).reshape(-1, 4); A = np.asarray(H, float).reshape(2, 3); x = (b[:, 0] + b[:, 2]) / 2; y = b[:, 3]; k = np.hypot(A[0, 0], A[1, 0])
    X = A[0, 0] * x + A[0, 1] * y + A[0, 2]; Y = A[1, 0] * x + A[1, 1] * y + A[1, 2]; w, h = (b[:, 2] - b[:, 0]) * k, (b[:, 3] - b[:, 1]) * k
    return np.stack([X - w / 2, Y - h, X + w / 2, Y], 1).reshape(np.shape(box))


def unwarp(box, H):
    """Back from the camera's main view to the picture of one clip."""
    if H is None: return np.asarray(box, float)
    return warp(box, np.linalg.inv(np.vstack([np.float64(H).reshape(2, 3), [0, 0, 1]]))[:2].ravel())


class Car:
    def __init__(s, k, st, H=None):
        s.k = k; s.id, s.type, s.p = k["id"], k["type"], k["p"]
        s.t = np.array(k["t"]); s.box = warp(np.array(k["box"]), H)
        s.foot = np.stack([(s.box[:, 0] + s.box[:, 2]) / 2, s.box[:, 3]], 1); s.cut = k["cut"]; s.score = k["score"]
        s.stops = [(a, b, warp(np.array(q), H)) for a, b, q in k["stops"]]
        idx = np.unique(np.linspace(0, len(s.t) - 1, min(len(s.t), 12)).astype(int)); tot = {}
        for i, P in zip(idx, st.feet(s.box[idx], s.type)):
            for j, (f, _) in st.share(s.box[i], s.type, P=P, cover=False).items(): tot[j] = tot.get(j, 0) + f / len(idx)
        s.lane_t = {j: v for j, v in tot.items()}
        own = {j: v for j, v in tot.items() if any(l["id"] == j for l in st.flat)}
        s.lane = max(own, key=own.get) if own and max(own.values()) > .3 else None
        s.head = 0                               # +1 going away along its lane, -1 coming
        if s.lane is not None:
            a, b = st.along(s.lane, s.foot[0]), st.along(s.lane, s.foot[-1]); s.head = int(np.sign(b - a)) if abs(b - a) > .06 else 0

    def at(s, t): return np.array([np.interp(t, s.t, s.foot[:, 0]), np.interp(t, s.t, s.foot[:, 1])])
    def here(s, t): return s.t[0] - .3 <= t <= s.t[-1] + .3
    def standing(s, t): return any(a - .3 <= t <= b + .3 for a, b, _ in s.stops)


def judge(cars, st, seconds, long=False, london=False):
    """All stops of one clip or video, with facts and a verdict."""
    out = []; dirs = {l["id"]: {"away": 1, "toward": -1}.get(l.get("dir"), 0) for l in st.lanes}; kind = {l["id"]: l["type"] for l in st.lanes}
    for c in cars:
        for a, b, q in c.stops:
            sh = st.share(q, c.type)
            if not sh or c.type == "bicycle": continue
            mine = {i: v for i, v in sh.items() if kind[i] not in ("bus_stop", "crosswalk", "junction")}
            if not mine: continue
            main = max(mine, key=lambda i: mine[i][0]); foot = np.array([(q[0] + q[2]) / 2, q[3]]); size = min(q[2] - q[0], q[3] - q[1])
            if max(v[0] for v in mine.values()) < .22: continue                       # beside the road
            pos = st.along(main, foot); d = dirs[main] or c.head; mid = (a + b) / 2; dur = b - a
            if min(q[2] - q[0], q[3] - q[1]) < st.least or st.axis[main][1][min(11, int(pos * 11))] < st.least: continue      # too far away to judge
            go = lambda p: bool(np.hypot(*(np.median(p, 0) - foot)) > max(5, .3 * size))                      # really moved, not a trembling box
            f = dict(moved_before=bool(a > c.t[0] + .4) and go(c.foot[:2]), moved_after=bool(b < c.t[-1] - .4) and go(c.foot[-2:]))
            # who goes past while it stands, in the same direction? strongest when they leave its lane to do it
            passed = around = 0; queue = []; flow = beside = 0
            for o in cars:
                if o is c or o.lane is None or o.type == "bicycle" and c.type != "bicycle": continue
                m = (o.t >= a) & (o.t <= b)
                if m.sum() < 3: continue
                od = o.head or dirs.get(o.lane, 0); u = np.array([st.along(main, p) for p in o.foot[m][[0, -1]]])
                gone = (u[0] - pos) * (u[1] - pos) < 0 and abs(u[1] - u[0]) > .08
                if d and od == d and gone and (dirs.get(o.lane, 0) in (d, 0) or o.lane == main):
                    passed += 1; around += st.used(main, o.foot, [st.along(main, p) for p in o.foot], pos)
                if d and od == d and abs(u[1] - u[0]) > .12 and (o.lane == main or o.lane_t.get(main, 0) > .25): flow += 1
                if o.standing(mid) and o.lane != main and d and dirs.get(o.lane, 0) == d and kind[o.lane] in ("travel", "bus") and abs(st.along(main, o.at(mid)) - pos) < .13: beside += 1
                if o.standing(mid) and (o.lane == main): queue.append((st.along(main, o.at(mid)) - pos) * (d or 1))
            f.update(small=bool(size < 1.65 * st.least), px=round(float(size)), pos=round(float(pos), 3), beside=beside, passed=passed, around=around, flow=flow, ahead=sum(1 for v in queue if v > .02), behind=sum(1 for v in queue if v < -.02))
            # did everything in this direction stand still, too? then it's a signal or a jam
            same = [o for o in cars if o is not c and o.lane is not None and (dirs.get(o.lane) == d) and o.here(mid) and o.type != "bicycle"]
            f["still_share"] = round(float(np.mean([o.standing(mid) for o in same])), 2) if same else None
            stopbox = max([sh[i][0] for i in sh if kind[i] == "bus_stop"], default=0); f["in_bus_stop"] = round(stopbox, 2)
            cross = max([sh[i][0] for i in sh if kind[i] == "crosswalk"], default=0); f["no_stop"] = round(max([cross] + [sh[i][0] for i in sh if kind[i] == "junction"]), 2)
            wide = {i: round(v[1], 2) for i, v in mine.items() if v[1] >= .2 and v[0] >= .12}
            f["room"] = st.room(main, foot, mine[main][1]); L0 = next(l for l in st.lanes if l["id"] == main); f["doubt"] = doubt(L0)
            f["single"] = bool(london and not long); f["found"] = L0.get("by") in ("found", "paths"); f["strip"] = L0.get("by") == "traffic"; f["shared"] = L0.get("by") == "paths" and L0.get("dir") == "none"          # one lane for both directions: who passes drives toward the others
            # the system isn't sure that this is a bike lane; would the vehicle block it if it is one?
            f["maybe"] = bool(kind[main] == "bike" and f["doubt"] and c.type in MOTOR and c.type != "bus" and f["still_share"] != 1 and (dur >= 6 or f["passed"]) and (f["passed"] or f["flow"] or not f["beside"]))
            v, why, conf = verdict(c, kind, main, mine, wide, dur, f, stopbox, cross, long)
            f["roof"] = bool(c.type in ("van", "truck", "bus") and q[3] > .9 * st.shape[0] and q[2] - q[0] > .2 * st.shape[1])       # only its top shows at the lower border
            if f["roof"] and v == "blocking" and not long and kind[main] != "bike": v, why, conf = "unsure", "only its roof shows, so it could be a bus at a stop", .4
            if v == "blocking" and long:
                bike = max([x[1] for i, x in mine.items() if kind[i] == "bike"], default=0)
                if c.k.get("part"): v, why, conf = "unsure", "it turned up right beside a larger vehicle, so it may be an open door", .35
                elif q[3] > .99 * st.shape[0] and "bike lane" in why and (bike < .6 if st.g is None else st.visible(q, c.type) < .7): v, why, conf = "unsure", "the picture cuts it off, so its place across the street isn't certain", .4
                elif f["no_stop"] >= .3 and "bike lane" in why and dur < 150: v, why, conf = "unsure", "on the crosswalk at the end of the lane, perhaps waiting for the light", .4
            if long and c.score < .48 and kind[main] not in ("parking", "loading"):          # shadows and manholes: weak all the time they "stand"
                if c.score < .4 and dur > 20: continue
                if v == "blocking" or not f["moved_before"] and not f["moved_after"]: v, why, conf = "unsure", "too unclear to say that this is a vehicle", .3
            hit = [i for i in wide if i == main or kind[i] in ("bike", "bus", "travel")] if v in ("blocking", "unsure") else [main]
            if v == "blocking" and kind[main] in ("parking", "loading"): hit = [i for i in wide if kind[i] in ("bike", "bus", "travel")]
            out.append(dict(car=c.id, type=c.type, a=round(a, 1), b=round(b, 1), box=[round(float(x), 1) for x in q], lane=main, lanes=hit or [main], cover=wide, verdict=v, why=why,
                            conf=round(conf, 2), facts=f, cut=c.cut, score=c.score))
    return out


def doubt(l):
    """Is it uncertain what a lane is for? Only for lanes found by the system. A bike lane that cars keep driving in may be a travel lane."""
    if l.get("by") == "traffic": return True
    if l.get("by") == "paths": return l["type"] == "bike" and l["conf"] < .7          # bicycles ride there, but no painted lines were seen
    if l.get("by") != "found": return False
    return l.get("conf", 1) < {"bike": .6, "loading": .6, "parking": .6, "bus": .55}.get(l["type"], 0) or l["type"] == "bike" and l.get("seen", {}).get("drove", 0) >= 5


def verdict(c, kind, main, mine, wide, dur, f, stopbox, cross, long):
    k = kind[main]; motor = c.type in MOTOR
    if c.type == "bus" and (stopbox > .3 or k == "bus" and stopbox > .1): return "bus_stop", "bus at its stop", .85
    over = [i for i in wide if kind[i] in ("bike", "bus", "travel") and i != main and wide[i] >= .3]
    strip = long and f["strip"]          # vehicles keep standing here: judged like a parking lane, but never called allowed
    if k in ("parking", "loading") or strip:
        bike = [i for i in over if kind[i] == "bike"]
        if bike and dur > 8 and c.type in ("car", "van") and max(wide[i] for i in bike) < .5: return "unsure", "parked beside the bike lane, perhaps partly in it", .4          # where a car's side is can be off by a few decimeters
        if bike and dur > 8: return "blocking", "parked so that it covers the bike lane", .6
        if strip: return "unsure", "vehicles keep standing in this strip, and what it is for isn't known", .4
        return "allowed", "in a parking space" if k == "parking" else "in a loading bay", .8 if not over else .6
    bike = [i for i in wide if kind[i] == "bike" and mine[i][0] > .3]
    if c.type == "bus" and (k == "bike" or bike) and dur < 90 and not f["around"] and c.p[3] > .6: return "unsure", "a bus standing partly in the bike lane, perhaps at a stop or in a queue", .45
    if k == "bike" and f["found"] and (f["ahead"] or f["behind"] or f["beside"]) and (f["doubt"] or f["beside"] and not f["passed"] and not f["flow"]): return "unsure", "several vehicles stand in line, so this may not be a bike lane", .4
    if k in ("bike", "loading") and f["doubt"]: return "unsure", "not sure what this lane is for", .35
    if k == "travel" and not f["shared"] and f["room"] is not None and f["room"] >= 2.8 and not bike and not f["ahead"] and (f["passed"] or f["flow"]) and stopbox < .3 and not (f["moved_before"] and f["moved_after"]): return "allowed", "stands at the side and leaves room to pass", .5
    if (k == "bike" or bike) and motor and f["still_share"] != 1:
        if dur >= 6 or f["passed"]: return "blocking", "a motor vehicle standing in the bike lane", .8 if k == "bike" else .6
    if c.type == "bus" and k in ("travel", "bus") and dur < 90: return "unsure", "a bus standing, perhaps at a stop that isn't marked", .45
    if f["single"] and f["around"] and f["ahead"] == 0 and f["small"]: return "unsure", "others went past, but it is too far away to be sure", .45
    if f["around"] == 1 and f["ahead"] == 0 and (f["beside"] or f["behind"] or f["small"] or f["single"]) and not long: return "unsure", "one vehicle went past, but it may also be the front of a queue", .45
    if f["around"] >= 1 and f["ahead"] == 0: return "blocking", f"{f['around']} went around it", min(.95, .7 + .08 * f["around"])
    if stopbox > .3 and motor and c.type != "bus" and (f["passed"] or dur > 20) and not f["ahead"]: return ("unsure", "in the bus stop, perhaps only for a moment", .45) if f["single"] else ("blocking", "standing in the bus stop", .7)
    if f["passed"] >= 2 and f["ahead"] == 0 and (long and dur > 15): return "blocking", f"{f['passed']} went past in its direction while it stood", .7
    if long and dur > 100 and f["passed"] >= 1: return "blocking", f"stood {dur:.0f} s while others went past", .7
    if f["ahead"] >= 1 and f["passed"] == 0: return "waiting", "others stand ahead of it in the same lane", .75
    if not f["passed"] and not f["flow"] and (f["beside"] or f["behind"]) and dur < 150: return "waiting", "others stand beside or behind it and nobody passed, like at a light", .65
    if f["moved_before"] and f["moved_after"] and dur < 60 and not f["passed"]: return "waiting", "stopped and went on, nobody passed it", .7
    if f["still_share"] is not None and f["still_share"] >= .7 and not f["passed"]: return "waiting", "the others in its direction stood still, too", .7
    if (f["moved_after"] or f["moved_before"]) and dur < 45 and f["passed"] == 0: return "waiting", "a short stop, nobody passed it", .55
    return "unsure", "nothing shows whether it is waiting or parked", .4


def occupancy(cars, st, seconds, step=.5):
    """Seconds each lane could be seen: a tall vehicle in another lane may hide it."""
    seen = {}; big = [c for c in cars if c.type in ("bus", "truck", "van")]
    for l in st.lanes:
        m = st.mask[l["id"]]; A = max(m.sum(), 1); hid = []
        for t in np.arange(0, seconds, max(step, seconds / 60)):
            h = 0
            for c in big:
                if not c.here(t) or c.lane == l["id"]: continue
                i = int(np.abs(c.t - t).argmin()); x1, y1, x2, y2 = (c.box[i] * st.k).astype(int); h += m[max(y1, 0):max(y2, 0), max(x1, 0):max(x2, 0)].sum() / A
            hid.append(min(h, 1.0))
        seen[l["id"]] = round(1 - float(np.mean(hid)) if hid else 1.0, 2)
    return seen


def overlap(a, b):
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1]); i = max(w, 0) * max(h, 0); return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i + 1e-9)


def off(k, t, q, after):
    """How far a vehicle was from its standing place when it was first seen before time t, or last seen after it, in vehicle sizes."""
    B = [b for u, b in zip(k["t"], k["box"]) if (u > t + .1 if after else u < t - .1)]
    if not B: return 0.0
    b = B[-1 if after else 0]; return float(np.hypot((b[0] + b[2] - q[0] - q[2]) / 2, b[3] - q[3]) / max(min(q[2] - q[0], q[3] - q[1]), 1))


def another(g, k, a, q):
    """The one before drove off, this one drove up and stands a little differently: the next vehicle in a queue, not the same one still standing.
    A parked car can seem to do both when passing cars take over its track, but it is back at the very same place."""
    return a > g["b"] and overlap(q, g["q"]) < .9 and k is not g["end"] and off(g["end"], g["b"], g["q"], True) > .5 and off(k, a, q, False) > .5


def beside_big(g, G):
    """It turned up right against a much larger standing vehicle and never drove there: often an open door or a part of that vehicle."""
    q = g["q"]; A = (q[2] - q[0]) * (q[3] - q[1]); first = min(g["k"], key=lambda k: k["t"][0])
    for h in G:
        b = h["q"]; w, y = b[2] - b[0], b[3] - b[1]
        if h is g or w * y < 3 * A or h["a"] > g["a"] or min(g["b"], h["b"]) - g["a"] < .8 * (g["b"] - g["a"]): continue
        near = q[0] < b[2] + .05 * w and q[2] > b[0] - .05 * w and q[1] < b[3] + .05 * y and q[3] > b[1] - .05 * y
        if near and off(first, g["a"], q, False) * min(q[2] - q[0], q[3] - q[1]) < .5 * max(w, y): return True
    return False


def mend(K, gap=45.0):
    """In long video one standing vehicle can come out as several pieces: the detector loses it for a moment, or takes two
    neighbors for one. Pieces at the same place, with little time between them, are one stand."""
    P = sorted(((a, b, q, k) for k in K for a, b, q in k["stops"]), key=lambda x: x[0]); G = []
    for a, b, q, k in P:
        best = None
        for g in G:
            if a - g["b"] < gap and ((k["type"] in ("motorcycle", "bicycle")) == g["two"]) and not another(g, k, a, q):
                o = overlap(q, g["q"])
                if o > .55 and (best is None or o > best[0]): best = (o, g)
        if best: g = best[1]; n = b - a; g["end"] = k if b > g["b"] else g["end"]; g["b"] = max(g["b"], b); g["k"].append(k); g["s"].append((n, k["score"])); g["n"].append((n, q)); g["q"] = max(g["n"], key=lambda x: x[0])[1]
        else: G.append(dict(a=a, b=b, q=q, end=k, k=[k], n=[(b - a, q)], s=[(b - a, k["score"])], two=k["type"] in ("motorcycle", "bicycle")))
    for g in G: g["seen"] = sum(n for n, _ in g["n"]) / max(g["b"] - g["a"], 1)
    # a short piece inside a longer stand (two cars taken for one, or half a car) is not another vehicle
    G.sort(key=lambda g: g["a"] - g["b"]); keep = []
    for g in G:
        A = (g["q"][2] - g["q"][0]) * (g["q"][3] - g["q"][1]); bad = False
        for h in keep:
            t = min(g["b"], h["b"]) - max(g["a"], h["a"]); w, y = min(g["q"][2], h["q"][2]) - max(g["q"][0], h["q"][0]), min(g["q"][3], h["q"][3]) - max(g["q"][1], h["q"][1]); B = (h["q"][2] - h["q"][0]) * (h["q"][3] - h["q"][1])
            if t > .8 * (g["b"] - g["a"]) and max(w, 0) * max(y, 0) > .75 * min(A, B): bad = True
        if not bad and g["seen"] > .25: keep.append(g)
    ids = {id(k) for g in G for k in g["k"]}; out = []
    for g in keep:                                       # one vehicle again, with what came before and after it stood
        ks = sorted(g["k"], key=lambda k: k["t"][0]); a, b = ks[0], ks[-1]; i = [j for j, t in enumerate(a["t"]) if t < g["a"]]; e = [j for j, t in enumerate(b["t"]) if t > g["b"]]; n = max(2, int((g["b"] - g["a"]) / 2)); T = np.linspace(g["a"], g["b"], n).round(2).tolist()
        big = max(ks, key=lambda k: k["n"]); out.append({**big, "part": beside_big(g, keep), "score": sum(n * v for n, v in g["s"]) / max(sum(n for n, _ in g["s"]), 1e-6), "t": [a["t"][j] for j in i] + T + [b["t"][j] for j in e], "box": [a["box"][j] for j in i] + [list(g["q"])] * n + [b["box"][j] for j in e], "stops": [[g["a"], g["b"], list(g["q"])]]})
    return out + [k for k in K if id(k) not in ids]


def red_bus(k, pic):
    """London buses seen from above are taken for vans. A big red shape at the lower border is a bus."""
    b = np.median(np.array(k["box"]), 0); h, w = pic.shape[:2]
    if k["type"] not in ("van", "truck", "car") or b[2] - b[0] < .13 * w or b[3] < .8 * h: return False
    x1, y1, x2, y2 = (int(max(v, 0)) for v in b); p = pic[y1:min(y2, int(.93 * h)), x1:x2].astype(int)          # blue, green, red
    return p.size > 0 and ((p[..., 2] > 85) & (p[..., 2] > 1.6 * p[..., 1]) & (p[..., 2] > 1.6 * p[..., 0])).mean() > .14


def not_red(k, pic):
    """London's buses are red. In daylight, a 'bus' without red is a truck or a coach."""
    b = np.median(np.array(k["box"]), 0); x1, y1, x2, y2 = (int(max(v, 0)) for v in b); p = pic[y1:y2, x1:x2].astype(int)
    return min(p.shape[:2] or [0]) >= 14 and p.mean() > 60 and ((p[..., 2] > 70) & (p[..., 2] > 1.35 * p[..., 1]) & (p[..., 2] > 1.35 * p[..., 0])).mean() < .06


def crossings(cars, st, long, line=.45):
    """Every vehicle that drives over a line across its lane, once. Pieces and doubles of one vehicle count together."""
    P = []
    for c in cars:
        if c.lane is None or not c.head or c.score < (.25 if c.type == "bicycle" else .45 if long else .4): continue
        u = np.array([st.along(c.lane, p) for p in c.foot]); go = u[-1] - u[0]
        if abs(go) < (.2 if long else .15): continue
        w = (u - line) * np.sign(go); reach = .07 if long else .03
        if w[0] > reach or w[-1] < -reach: continue                       # never came to the line
        i = int(np.argmax(w >= 0)) if (w >= 0).any() else len(w) - 1; P.append((c, float(c.t[i]), c.box[i]))
    P.sort(key=lambda x: -x[0].score * min(len(x[0].t), 10)); out = []
    for c, t, b in P:
        same = False
        for o, t2, _ in out:
            if o.head != c.head or (o.type == "bicycle") != (c.type == "bicycle"): continue
            x, y = max(c.t[0], o.t[0]), min(c.t[-1], o.t[-1])
            if y > x:                                                    # seen at the same time: doubles overlap
                m = np.linspace(x, y, 5); A, B = (np.stack([np.interp(m, k.t, k.box[:, j]) for j in range(4)], 1) for k in (c, o)); w_, h_ = np.minimum(A[:, 2], B[:, 2]) - np.maximum(A[:, 0], B[:, 0]), np.minimum(A[:, 3], B[:, 3]) - np.maximum(A[:, 1], B[:, 1]); i_ = np.clip(w_, 0, None) * np.clip(h_, 0, None); small = np.minimum((A[:, 2] - A[:, 0]) * (A[:, 3] - A[:, 1]), (B[:, 2] - B[:, 0]) * (B[:, 3] - B[:, 1])); same |= bool(np.median(i_ / small) > .5)
            elif abs(t - t2) < 1.5 and x - y < 1.5:                       # one after the other: a piece goes on where the other stopped
                f, l = (c, o) if c.t[0] > o.t[-1] else (o, c); d = np.hypot(*(f.foot[0] - l.foot[-1])); same |= bool(d < 1.2 * max(l.box[-1][2] - l.box[-1][0], 12))
        if not same: out.append((c, t, b))
    return [(c, t) for c, t, _ in out]


def one(track_file, clip, lanes, ground=None, london=False):
    """Everything about one clip or video."""
    r = json.loads(Path(track_file).read_text())
    if london and any(k["stops"] for k in r.get("tracks", [])):
        pic = cv2.imread(str(Path(track_file).with_suffix(".jpg")))
        for k in r["tracks"]:
            if k["stops"] and pic is not None and red_bus(k, pic): k["type"] = "bus"
            elif k["type"] == "bus" and pic is not None and not_red(k, pic): k["type"] = "truck"
    if r["status"] not in ("ok", "poor") or "tracks" not in r: return dict(status=r["status"])
    st = Street(lanes, (r["size"][1], r["size"][0]), ground); K = [k for k in r["tracks"] if k["score"] > .3]; K = mend(K) if r.get("long") else K; cars = [Car(k, st, clip.get("H")) for k in K]
    ev = judge(cars, st, r["seconds"], r.get("long", False), london) + things.judge(r.get("things", []), st, cars); passes = []
    for c, when in crossings(cars, st, r.get("long", False)):
        v = None
        if ground and ground.speeds(london) and not c.stops:
            X = ground.to_street(c.foot); z = X[:, 1]; ok = (z < 60) & (c.box[:, 0] > 3) & (c.box[:, 2] < st.shape[1] - 3) & (c.box[:, 3] < st.shape[0] - 19)
            if ok.sum() >= 5 and np.ptp(c.t[ok]) > .7:
                A = np.stack([c.t[ok], np.ones(ok.sum())], 1); q, *_ = np.linalg.lstsq(A, X[ok], rcond=None); v = round(float(np.hypot(*q[0])) * 3.6, 0)
        passes.append(dict(type=c.type, lane=c.lane, dir=c.head, t=round(when, 1), kmh=v))
    return dict(status=r["status"], seconds=r["seconds"], long=r.get("long", False), stops=ev, passes=passes, seen=occupancy(cars, st, r["seconds"]))
