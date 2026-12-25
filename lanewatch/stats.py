"""Numbers from the log: share of time something stands in a lane, stays there, or blocks it, with a range, and before/after comparisons.

Three measures, from the plainest to the one that takes most judgment:
  stood    a vehicle stands in the lane, for whatever reason, also in a queue
  stayed   the same vehicle is still there in the next look, or others go past it while nothing stands ahead of it. So it isn't waiting in traffic
  blocked  the log's verdict, which also depends on what the lane is for and whether stopping is allowed there

London cameras are seen for about 10 seconds every 5 minutes, so the share is an estimate from many short looks.
Neighboring looks are alike (a parked van is in several), which makes the range wider: n looks count as fewer independent ones.
"""
import json, math
from collections import defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import numpy as np

Z = 1.96
PIECE = 60.0             # continuous video is cut into pieces of this many seconds


def union(iv, a, b):
    """Seconds covered by the intervals inside a..b."""
    n, end = 0.0, a
    for x, y in sorted(iv):
        x, y = max(x, end), min(y, b)
        if y > x: n += y - x; end = y
    return n


COL = dict(blocked=2, unsure=3, regular=4, stood=5, stayed=6)


def stands(d, cam, lane):
    """By look: every stand in the lane as (from, to, stayed). A vehicle counts for each lane of which it covers a quarter of the width."""
    by = defaultdict(list)
    for s in d.execute("select s.key,s.a,s.b,s.lane,s.cover,s.facts,s.type,e.looks,e.last-e.first stay from stops s left join events e on e.id=s.event where s.camera=? and s.type!='bicycle'", (cam,)):
        if s["lane"] != lane and json.loads(s["cover"] or "{}").get(str(lane), 0) < .25: continue
        f = json.loads(s["facts"]); by[s["key"]].append((s["a"], s["b"], bool((s["looks"] or 1) > 1 and (s["stay"] or 0) > 200 or f.get("thing") or (f.get("around") or f.get("passed")) and not f.get("ahead"))))
    return by


def series(d, cam, lane, start=None, end=None, use=False):
    """One row per look (or piece of video): time, watched seconds, blocked share, can't-tell share.
    use=True counts parked vehicles in a parking lane or loading bay instead of blockages.
    The fifth column is the share taken by vehicles that regularly park where it may not be allowed. It is in neither of the other two.
    Then the shares of time in which anything stood in the lane, and in which a vehicle stayed there."""
    q = "select * from looks where camera=? and status in ('ok','poor') and seconds>0" + (" and t>=?" if start else "") + (" and t<?" if end else "") + " order by t"
    L = d.execute(q, [cam] + [x for x in (start, end) if x]).fetchall(); by = defaultdict(list)
    for s in d.execute("select s.key,s.a,s.b,s.lanes,s.verdict,(select answer from checks c join events e on e.id=s.event where c.camera=s.camera and abs(c.first-e.first)<1 and c.lane=e.lane order by at desc limit 1) ans from stops s where s.camera=? and s.verdict in " + ("('allowed')" if use else "('blocking','unsure','regular')"), (cam,)):
        if lane in json.loads(s["lanes"]):
            v = {"yes": "blocking", "no": None}.get(s["ans"], s["verdict"]) if not use else "blocking"
            if v: by[s["key"]].append((v, s["a"], s["b"]))
    out = []; ST = stands(d, cam, lane); full = lambda x, l: min(1, x if x < .85 or l["long"] else 1.0)
    for l in L:
        seen = json.loads(l["seen"]).get(str(lane), 0)
        if seen < .5: continue
        T = l["seconds"]; n = max(1, round(T / PIECE)) if l["long"] else 1; w = T / n
        for i in range(n):
            a, b = i * w, (i + 1) * w; k = [(x, y) for v, x, y in by[l["key"]] if v == "blocking"]; u = k + [(x, y) for v, x, y in by[l["key"]] if v == "unsure"]
            p = union(k, a, b) / w
            # a stand that fills nearly all of a short clip fills it
            p = min(1, p if p < .85 or l["long"] else 1.0); g = [(x, y) for v, x, y in by[l["key"]] if v == "regular"]; r = union(k + g, a, b) / w; r = min(1, r if r < .85 or l["long"] else 1.0); out.append((l["t"] + a, w, p, max(p, min(1, union(u, a, b) / w)), max(0.0, r - p), *(full(union([(x, y) for x, y, z in ST[l["key"]] if z or not only], a, b) / w, l) for only in (False, True))))
    return np.array(out).reshape(-1, 7)


def likeness(x):
    """How alike neighboring looks are, 0..1. Assumed high until there is enough to measure it."""
    if len(x) < 40 or x.std() < 1e-6: return .6
    y = x - x.mean(); r = float((y[1:] * y[:-1]).mean() / (y * y).mean()); return float(np.clip((r * len(x) + .6 * 40) / (len(x) + 40), .1, .92))


def share(x):
    """Mean share with a 95% range that also holds when nothing was seen."""
    n = len(x)
    if not n: return None
    p = float(x.mean()); r = likeness(x); m = max(1.0, n * (1 - r) / (1 + r)); c = (p + Z * Z / (2 * m)) / (1 + Z * Z / m); h = Z / (1 + Z * Z / m) * math.sqrt(p * (1 - p) / m + Z * Z / (4 * m * m))
    return dict(p=round(p, 4), lo=round(max(0.0, c - h) if p > 0 else 0.0, 4), hi=round(min(1.0, c + h), 4), n=n, eff=round(m, 1))


def lane_numbers(d, cam, lane, start=None, end=None, use=False):
    s = series(d, cam, lane, start, end, use)
    if not len(s): return dict(n=0)
    r = share(s[:, 2]); r["watched"] = round(float(s[:, 1].sum())); r["unsure"] = round(float(s[:, 3].mean()) - r["p"], 4); g = share(s[:, 4]); r["regular"] = dict(p=g["p"], lo=g["lo"], hi=g["hi"]); r["stood"], r["stayed"] = share(s[:, 5]), share(s[:, 6]); r["span"] = float(s[-1, 0] - s[0, 0]); return r


def slot(t, tz):
    x = datetime.fromtimestamp(t, ZoneInfo(tz)); return (x.weekday() >= 5, (x.hour * 60 + x.minute) // 30)


def pooled(d, lanes, a, b):
    return [(cam, lane, series(d, cam, lane, a, b)) for cam, lane in lanes]


def side(d, lanes, before, after, tz, what=lambda x: x[:, 2]):
    """Mean change after minus before for some lanes, at the same times of day in both. Returns numbers and their spread."""
    rows = []
    for cam, lane in lanes:
        B, A = series(d, cam, lane, *before), series(d, cam, lane, *after)
        if not len(A) or not len(B): continue
        sb, sa = [slot(t, tz) for t in B[:, 0]], [slot(t, tz) for t in A[:, 0]]; both = set(sb) & set(sa)
        kb, ka = np.array([s in both for s in sb]), np.array([s in both for s in sa])
        if not both: continue
        # every half hour counts the same in both periods, however many looks it got
        def mean(x, s, k):
            g = defaultdict(list); [g[q].append(v) for q, v, o in zip(s, what(x), k) if o]; p = float(np.mean([np.mean(v) for v in g.values()])); r = share(what(x[k])); se = max((r["hi"] - r["lo"]) / (2 * Z), 1e-4); return p, se, int(k.sum())
        rows.append((cam, lane, mean(B, sb, kb), mean(A, sa, ka), len(both)))
    if not rows: return None
    n = len(rows); pb, pa = np.mean([r[2][0] for r in rows]), np.mean([r[3][0] for r in rows]); v = sum(r[2][1] ** 2 + r[3][1] ** 2 for r in rows) / n**2
    each = np.array([r[3][0] - r[2][0] for r in rows]); v = max(v, each.var(ddof=1) / n) if n > 2 else v
    return dict(before=round(float(pb), 4), after=round(float(pa), 4), change=round(float(pa - pb), 4), se=round(math.sqrt(v), 4), lanes=n, looks=[sum(r[2][2] for r in rows), sum(r[3][2] for r in rows)], hours=round(max(r[4] for r in rows) / 2, 1))


SAY = dict(stood="Something stood in the lane", stayed="Vehicles stayed in the lane", blocked="The lane was blocked")


def compare(d, lanes, control, before, after, tz="Europe/London", what="stood"):
    """Change on the street minus change on the control streets, for one measure. The other two come along as plain numbers."""
    def one(k):
        w = lambda x: x[:, COL[k]]; a = side(d, lanes, before, after, tz, w); c = side(d, control, before, after, tz, w) if control else None
        if a is None: return None
        eff = a["change"] - (c["change"] if c else 0); se = math.hypot(a["se"], c["se"] if c else 0); return a, c, eff, se, max(-1, eff - Z * se), min(1, eff + Z * se)
    r = one(what)
    if r is None: return dict(ok=False, say="There is no footage of this lane at the same times of day in both periods.")
    a, c, eff, se, lo, hi = r; least = 2.8 * se; pts = lambda v: f"{abs(v)*100:.0f}" if abs(v) >= .095 else f"{abs(v)*100:.1f}"
    enough = least <= .4 and min(a["looks"]) >= 12; span = max(before[1] - before[0], after[1] - after[0]) / 86400; need = math.ceil(max(span, 1 / 24) * (least / .05) ** 2)          # the spread shrinks with the root of the footage
    more = f"About {need} days of footage on each side should be enough to see a change of 5 points." if need <= 60 else "At this rate it would take more than two months on each side to see a change of 5 points. Comparing several streets at once needs less."
    if enough and (lo > 0 or hi < 0): say = f"{SAY[what]} {'more' if eff > 0 else 'less'} of the time after the change: {pts(eff)} points{', beyond what happened on the control street' if c else ''}."
    elif not enough: say = "Too little footage to tell."
    else: say = f"No clear change. A change smaller than about {pts(least)} points would not show up with this much footage."
    others = {}
    for k in ("stood", "stayed", "blocked", "regular"):
        q = one(k) if k != what else None
        if q and (k != "regular" or q[0]["before"] or q[0]["after"]): others[k] = dict(before=q[0]["before"], after=q[0]["after"], effect=round(q[2], 4), lo=round(q[4], 4), hi=round(q[5], 4))
    return dict(ok=True, what=what, street=a, control=c, others=others, effect=round(eff, 4), lo=round(lo, 4), hi=round(hi, 4), least=round(least, 4), clear=bool(enough and (lo > 0 or hi < 0)), enough=bool(enough), more="" if least <= .05 else more, say=say)
