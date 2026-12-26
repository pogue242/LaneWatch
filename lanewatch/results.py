"""What an analysis found, in numbers: per lane, by hour, by vehicle, as tables, as a report, and before against after a redesign.

Time counts only when there were pictures. Stretches without pictures are listed, and never count as free or blocked.
A stand that goes on across a gap counts for the seconds that were seen.
"""
import base64, csv, html, io, json, math
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo
import numpy as np
from . import stats, store, study, lanes as L

DRIVE = ("travel", "bus", "bike")
NAME = dict(travel="Travel lane", bus="Bus lane", bike="Bike lane", parking="Parking", bus_stop="Bus stop", loading="Loading bay", crosswalk="Crosswalk", junction="Keep-clear box")
KIND = dict(car="car", van="van", truck="truck", bus="bus", motorcycle="motorcycle", bicycle="bicycle", cone="traffic cone", barrel="barrel", bin="dumpster or bin", cart="cart", box="box")


def names(ln):
    n = defaultdict(list); [n["Strip, use unknown" if l.get("by") == "traffic" else NAME[l["type"]]].append(l) for l in ln]
    return {l["id"]: k if len(v) == 1 else f"{k} {i}" for k, v in n.items() for i, l in enumerate(v, 1)}


def merge(iv):
    out = []
    for a, b in sorted(iv):
        if out and a <= out[-1][1]: out[-1][1] = max(out[-1][1], b)
        elif b > a: out.append([a, b])
    return out


def minus(iv, holes):
    out = []
    for a, b in merge(iv):
        for x, y in holes:
            if y <= a or x >= b: continue
            if x > a: out.append([a, x])
            a = max(a, y)
        if b > a: out.append([a, b])
    return out


def total(iv): return sum(b - a for a, b in iv)


class Log:
    """The log of one street, or of one side of its redesign, or of one analysis."""
    def __init__(s, cam, side=None, study_=None):
        s.cam, s.side, s.e, s.d = cam, side, study.street(cam), store.db(); S = store.sides(cam); s.S = next((x for x in S if x[0] == side), S[0]); s.lanes = s.S[4] or []; s.view = s.S[3]; f = store.ROOT / f"data/lanes/fixed/{cam}_{s.view}.json"; s.source = "hand" if s.S[5] == "fixed" and f.exists() and json.loads(f.read_text()).get("by") == "hand" else s.S[5]; s.name = names(s.lanes)
        q = [r for r in s.d.execute("select p.*,k.status,k.view,k.seen from pieces p left join looks k on k.camera=p.camera and k.key=p.key where p.camera=?" + (" and p.study=?" if study_ else "") + " order by p.t", (cam, study_) if study_ else (cam,)) if s.S[1] <= r["t"] < s.S[2]]
        s.pieces = [dict(r, gaps=json.loads(r["gaps"] or "[]"), seen=json.loads(r["seen"] or "{}"), ok=r["status"] == "ok") for r in q]; s.keys = {p["key"]: p for p in s.pieces}
        s.holes = merge([[p["t"] + a, p["t"] + b] for p in s.pieces for a, b in p["gaps"]]); s.on = minus([[p["t"], p["t"] + p["seconds"]] for p in s.pieces if p["ok"]], s.holes); s.turned = total(minus([[p["t"], p["t"] + p["seconds"]] for p in s.pieces if p["status"] and not p["ok"]], s.holes)); s.pending = sum(p["status"] is None for p in s.pieces)
        by = defaultdict(list); [by[p["study"]].append(p) for p in s.pieces]; s.dark = total(s.holes) + sum(max(0, b["t"] - a["t"] - a["seconds"]) for v in by.values() for a, b in zip(v, v[1:]))
        C = {(round(x["first"]), x["lane"]): x["answer"] for x in s.d.execute("select * from checks where camera=? order by at", (cam,))}; s.events = []
        T = defaultdict(list); [T[x["event"]].append(x) for x in s.d.execute("select * from stops where camera=?", (cam,)) if x["key"] in s.keys]
        for e in s.d.execute("select * from events where camera=? order by first", (cam,)):
            if e["id"] not in T: continue
            a = C.get((round(e["first"]), e["lane"])); v = {"yes": "blocking", "no": "free"}.get(a, e["verdict"]); iv = minus([[s.keys[x["key"]]["t"] + x["a"], s.keys[x["key"]]["t"] + x["b"]] for x in T[e["id"]]], s.holes)
            if iv: s.events.append(dict(e, lanes=[i for i in json.loads(e["lanes"]) if i in s.name], result=v, checked=a, iv=iv, seen=total(iv), last=max(b for _, b in iv)))

    def size(s):
        for p in s.pieces:
            f = store.tracks(s.cam, p["key"])
            if f.exists(): return json.loads(f.read_text())["size"]
        return [704, 396]

    def watched(s, lane): return minus([[p["t"], p["t"] + p["seconds"]] for p in s.pieces if p["ok"] and p["seen"].get(str(lane), 0) >= .5], s.holes)

    def local(s, t): return datetime.fromtimestamp(t, ZoneInfo(s.e["tz"]))

    def when(s, t):
        if s.e["clock"]: return s.local(t).isoformat(timespec="seconds")
        x = max(0, round(t - s.pieces[0]["t"])); return f"{x // 3600}:{x // 60 % 60:02d}:{x % 60:02d}"

    def lane(s, l):
        W = s.watched(l["id"]); w = total(W); E = [e for e in s.events if l["id"] in e["lanes"]]; r = dict(id=l["id"], name=s.name[l["id"]], type=l["type"], watched=round(w), drives=l["type"] in DRIVE, left=l["left"], right=l["right"])
        for k, v in (("blocked", ("blocking",)), ("unsure", ("unsure",)), ("regular", ("regular",)), ("parked", ("allowed",))):
            q = [e for e in E if e["result"] in v]; D = sorted(e["seen"] for e in q); r[k] = dict(n=len(q), seconds=round(total(merge(x for e in q for x in e["iv"]))), share=round(min(1, total(merge(x for e in q for x in e["iv"])) / w), 4) if w else None, median=round(D[len(D) // 2]) if D else None, longest=round(D[-1]) if D else None)
        r["types"] = dict(sorted(((k, sum(e["type"] == k for e in E if e["result"] == "blocking")) for k in {e["type"] for e in E if e["result"] == "blocking"}), key=lambda x: -x[1]))
        x = stats.series(s.d, s.cam, l["id"], s.S[1] if s.S[1] > 0 else None, s.S[2] if s.S[2] < 1e12 else None) if w else []; q = stats.share(x[:, 2]) if len(x) >= 5 else None; r["range"] = [q["lo"], q["hi"]] if q else None
        return r

    def hours(s, l=None):
        """By hour of the day: seconds watched, and seconds in which something blocked the lane, or any driving lane."""
        I = [l] if l else [x["id"] for x in s.lanes if x["type"] in DRIVE]; g = {}
        def add(iv, k):
            for a, b in iv:
                while a < b:
                    q = s.local(a); z = min(b, a + 3600 - q.minute * 60 - q.second - q.microsecond / 1e6); g.setdefault(q.hour if s.e["clock"] else int((a - s.pieces[0]["t"]) // 3600), dict(watched=0, blocked=0, unsure=0, n=0))[k] += z - a; a = z
        add(s.on, "watched")
        for r, k in (("blocking", "blocked"), ("unsure", "unsure")): add(merge(x for e in s.events if e["result"] == r and set(I) & set(e["lanes"]) for x in e["iv"]), k)
        for e in s.events:
            if e["result"] == "blocking" and set(I) & set(e["lanes"]): k = s.local(e["first"]).hour if s.e["clock"] else int((e["first"] - s.pieces[0]["t"]) // 3600); g.setdefault(k, dict(watched=0, blocked=0, unsure=0, n=0))["n"] += 1
        return [dict(hour=h, **{k: round(x) for k, x in v.items()}) for h, v in sorted(g.items())]

    def summary(s):
        E = [e for e in s.events if any(l["id"] in e["lanes"] and l["type"] in DRIVE for l in s.lanes)]; B = [e for e in E if e["result"] == "blocking"]; w = total(s.on); ty = defaultdict(int); [ty.__setitem__(e["type"], ty[e["type"]] + 1) for e in B]
        return dict(camera=s.cam, side=s.side, name=s.e["name"], clock=s.e["clock"], tz=s.e["tz"], credit=s.e.get("credit", ""), source=s.source, first=s.pieces[0]["t"] if s.pieces else None, last=s.pieces[-1]["t"] + s.pieces[-1]["seconds"] if s.pieces else None, watched=round(w), dark=round(s.dark), turned=round(s.turned), days=len({s.local(p["t"]).date() for p in s.pieces}) if s.e["clock"] else None, blockages=len(B), unsure=sum(e["result"] == "unsure" for e in E),
                    seconds=round(total(merge(x for e in B for x in e["iv"]))), types=dict(sorted(ty.items(), key=lambda x: -x[1])), lanes=[s.lane(l) for l in s.lanes], hours=s.hours() if s.pieces else [], models=sorted({p["model"] for p in s.pieces}), steps=sorted({round(p["step"], 1) for p in s.pieces}), video=dict(n=sum(p["video"] for p in s.pieces), seconds=round(sum(p["seconds"] for p in s.pieces if p["video"])), bytes=sum(p["bytes"] for p in s.pieces)), pieces=len(s.pieces), pending=s.pending, size=s.size(),
                    list=[dict(id=e["id"], first=e["first"], at=s.when(e["first"]), seen=round(e["seen"]), type=e["type"], lanes=[s.name[i] for i in e["lanes"]], result=e["result"], why=e["why"], key=e["key"], box=json.loads(e["box"]), going=bool(s.pieces and e["last"] > s.pieces[-1]["t"] + s.pieces[-1]["seconds"] - 3)) for e in E if e["result"] in ("blocking", "unsure")])


def safe(x): return "'" + x if isinstance(x, str) and x and x[0] in "=+-@\t\r" else x          # a name must not turn into a formula in a spreadsheet


def table(logs, what):
    """CSV. logs: one, or both sides of a redesign."""
    f = io.StringIO(); w = csv.writer(f); row = lambda *a: w.writerow([safe(x) for x in a]); two = len(logs) > 1; S = lambda g: [g.side] if two else []
    if what == "blockages":
        row("street", *(["period"] if two else []), "lanes", "vehicle", "result", "reason", "confidence", "first_seen", "last_seen", "seconds_seen_standing", "checked_by_you")
        for g in logs:
            for e in g.events:
                if e["result"] in ("blocking", "unsure", "regular"): row(g.e["name"], *S(g), "; ".join(g.name[i] for i in e["lanes"]), KIND.get(e["type"], e["type"]), {"blocking": "blocked", "unsure": "can't tell", "regular": "regularly parked"}[e["result"]], e["why"], e["conf"], g.when(e["first"]), g.when(e["last"]), round(e["seen"]), e["checked"] or "")
    elif what == "lanes":
        row("street", *(["period"] if two else []), "lane", "lane_type", "hours_watched", "blockages", "blockages_per_hour", "seconds_blocked", "share_of_time_blocked", "likely_low", "likely_high", "median_seconds", "longest_seconds", "cant_tell", "seconds_cant_tell", "share_cant_tell", "regularly_parked", "seconds_regularly_parked", "vehicles", "hours_without_pictures", "hours_other_view_not_judged")
        for g in logs:
            for l in g.lanes: r = g.lane(l); h = r["watched"] / 3600; b, u = r["blocked"], r["unsure"]; row(g.e["name"], *S(g), r["name"], r["type"], round(h, 3), b["n"], round(b["n"] / h, 2) if h else "", b["seconds"], b["share"], *(r["range"] or ["", ""]), b["median"], b["longest"], u["n"], u["seconds"], u["share"], r["regular"]["n"], r["regular"]["seconds"], "; ".join(f"{KIND.get(k, k)} {n}" for k, n in r["types"].items()), round(g.dark / 3600, 3), round(g.turned / 3600, 3))
    elif what == "hours":
        row("street", *(["period"] if two else []), "lane", "hour_of_day" if logs[0].e["clock"] else "hour_of_recording", "seconds_watched", "blockages_begun", "seconds_blocked", "seconds_cant_tell")
        for g in logs:
            for l in g.lanes:
                if l["type"] in DRIVE: [row(g.e["name"], *S(g), g.name[l["id"]], h["hour"], h["watched"], h["n"], h["blocked"], h["unsure"]) for h in g.hours(l["id"])]
    else: raise KeyError(what)
    return "\ufeff" + f.getvalue()


# ---------- before and after a redesign
LEAST = 3 * 3600                    # matched time on each side that a comparison needs at the very least


def minutes(g, kind):
    """One row per watched minute: time, share of it in which a lane of this kind was blocked (mean over such lanes), can't tell."""
    A = defaultdict(list)
    for l in g.lanes:
        if l["type"] != kind: continue
        for r in stats.series(g.d, g.cam, l["id"], g.S[1] if g.S[1] > 0 else None, g.S[2] if g.S[2] < 1e12 else None):
            if total(minus([[r[0], r[0] + r[1]]], g.holes)) >= .5 * r[1] and r[1] > 10: A[round(r[0])].append((r[1], r[2], r[3] - r[2]))
    return np.array([(t, *np.mean(v, 0)) for t, v in sorted(A.items())]).reshape(-1, 4)


def period(M, slots, tz):
    """Mean over the matched half hours, each counting the same, with a range from how much there is."""
    S = [stats.slot(t, tz) for t in M[:, 0]]; k = np.array([s in slots for s in S], bool); g = defaultdict(list); [g[s].append(p) for s, p, o in zip(S, M[:, 2], k) if o]
    r = stats.share(M[k, 2]); return dict(share=float(np.mean([np.mean(v) for v in g.values()])), se=max((r["hi"] - r["lo"]) / (2 * stats.Z), 1e-4), unsure=float(M[k, 3].mean()), seconds=float(M[k, 1].sum()))


def begun(g, kind, M, slots):
    """Blockages that began in the matched time, for lanes of this kind."""
    I = {l["id"] for l in g.lanes if l["type"] == kind}; T = [(t, t + w) for t, w, *_ in M if stats.slot(t, g.e["tz"]) in slots]; E = [e for e in g.events if e["result"] == "blocking" and I & set(e["lanes"]) and any(a <= e["first"] < b for a, b in T)]; return E


def compare(cam):
    r = store.redesign(cam)
    if not r: return dict(ok=False, say="No redesign date is set for this street.")
    B, A = Log(cam, "before"), Log(cam, "after"); e = B.e; tz = e["tz"]; b, a = B.summary(), A.summary(); warn = []; rows = []
    for x in (b, a): x.pop("list")
    out = dict(ok=True, camera=cam, name=e["name"], at=r["at"], note=r["note"], tz=tz, before=b, after=a, rows=rows, warn=warn, redo=None)
    if not B.pieces or not A.pieces: out["say"] = f"There is no footage from {'before' if not B.pieces else 'after'} the redesign yet."; return out
    if not A.lanes: out["say"] = "Draw the lanes of the rebuilt street first."; return out
    slots = {stats.slot(t, tz) for x, y in B.on for t in np.arange(x, y, 60)} & {stats.slot(t, tz) for x, y in A.on for t in np.arange(x, y, 60)}; out["slots"] = sorted([int(w), h] for w, h in slots)
    for k in DRIVE:
        nb, na = [sum(l["type"] == k for l in g.lanes) for g in (B, A)]
        if not nb and not na: continue
        q = dict(type=k, name={"travel": "Travel lanes", "bus": "Bus lanes", "bike": "Bike lanes"}[k], lanes=[nb, na]); rows.append(q); P = {}
        for n, g in (("before", B), ("after", A)):
            M = minutes(g, k)
            if not any(l["type"] == k for l in g.lanes) or not len(M) or not any(stats.slot(t, tz) in slots for t in M[:, 0]): q[n] = None; continue
            p = period(M, slots, tz); E = begun(g, k, M, slots); h = p["seconds"] / 3600; D = sorted(x["seen"] for x in E); P[n] = p; q[n] = dict(share=round(p["share"], 4), unsure=round(p["unsure"], 4), hours=round(h, 2), n=len(E), rate=round(len(E) / h, 2), median=round(D[len(D) // 2]) if D else None, se=math.sqrt(max(len(E), 1)) / h)
        if len(P) == 2:
            x, y = P["before"], P["after"]; se = math.hypot(x["se"], y["se"]); d = y["share"] - x["share"]; u, v = q["before"], q["after"]; rs = math.hypot(u["se"], v["se"]); rd = v["rate"] - u["rate"]; ok = min(x["seconds"], y["seconds"]) >= LEAST
            q.update(change=round(d, 4), lo=round(max(-1, d - stats.Z * se), 4), hi=round(min(1, d + stats.Z * se), 4), rate=round(rd, 2), rate_lo=round(rd - stats.Z * rs, 2), rate_hi=round(rd + stats.Z * rs, 2), enough=ok, clear=bool(ok and (d - stats.Z * se > 0 and d - x["unsure"] > 0 or d + stats.Z * se < 0 and d + y["unsure"] < 0)))
            q["open"] = bool(ok and not q["clear"] and max(x["unsure"], y["unsure"]) > max(.02, abs(d)))          # the time in which it can't tell could turn the result around
    h = [x["watched"] / 3600 for x in (b, a)]; m = [max([q[n]["hours"] for q in rows if q.get(n)], default=0) for n in ("before", "after")]; out["matched"] = m
    if not slots: warn.append("The two sides share no half hour of the day, with weekdays and weekends kept apart. So nothing can be compared fairly yet.")
    elif min(m) * 3600 < LEAST: warn.append(f"Too little footage at matching times: {m[0]:.1f} hours before and {m[1]:.1f} after. At least 3 hours on each side are needed, and several days are better.")
    if min(b["days"], a["days"]) < 3: warn.append(f"The footage covers {b['days']} day{'s' * (b['days'] != 1)} before and {a['days']} after. A single day can be unusual, and the ranges below don't include that.")
    if min(h) and max(h) / min(h) > 3: warn.append(f"The two sides are very unequal: {h[0]:.1f} hours before and {h[1]:.1f} after.")
    if B.view != A.view: warn.append("The camera shows the street from another view after the redesign. Lanes that are farther away or partly hidden are judged differently.")
    if b["turned"] or a["turned"]: warn.append(f"{(b['turned'] + a['turned']) / 3600:.1f} hours show another view and were not judged.")
    if a["source"] == "copied": warn.append("The lanes after the redesign are still a copy of the lanes before. Check them first.")
    x, y = b["steps"], a["steps"]
    if x != y: warn.append("The time between pictures differs between the sides. With fewer pictures, short stops are missed more often.")
    if len(set(b["models"]) | set(a["models"])) > 1: can = b["video"]["n"] + a["video"]["n"] == b["pieces"] + a["pieces"]; out["redo"] = can; warn.append("Vehicles were found with different detectors: " + ", ".join(sorted(set(b["models"]) | set(a["models"]))) + (". The video is saved, so both sides can be run again with the same one." if can else ". Part of the video isn't saved, so this can't be evened out."))
    if [q for q in rows if q.get("before") and q.get("after") and max(q["before"]["unsure"], q["after"]["unsure"]) > .1]: warn.append("In more than a tenth of the time the system can't tell whether a lane is blocked. Look at those cases before you use the numbers.")
    if o := [q["name"].lower() for q in rows if q.get("open")]: warn.append(f"For {' and '.join(o)}, the time where the system can't tell is longer than the difference. If those cases were blockages, the result could be the opposite.")
    c = [q for q in rows if q.get("clear")]; f = lambda q: f"{q['name']} were blocked {'more' if q['change'] > 0 else 'less'} of the time after the redesign: {q['before']['share']:.1%} before, {q['after']['share']:.1%} after."
    out["say"] = " ".join(f(q) for q in c) if c else "Nothing to compare yet." if not slots else "Too little footage to tell." if not any(q.get("enough") for q in rows) else "The system can't tell yet. Too many cases are unclear." if any(q.get("open") for q in rows) else "No clear difference between before and after."
    return out


# ---------- the report
def picture(g):
    import cv2
    f = store.ROOT / f"data/views/{g.cam}/{g.side or g.view}.png"; im = cv2.imread(str(f if f.exists() else store.ROOT / f"data/views/{g.cam}/{g.view}.png"))
    if im is None: return ""
    im = np.ascontiguousarray(L.draw(im[:, :, ::-1], g.lanes, names=False)[:, :, ::-1])
    for l in g.lanes:
        if l["type"] in DRIVE: c = (np.float32(l["left"][0]) + np.float32(l["right"][0])) / 2 * .65 + (np.float32(l["left"][-1]) + np.float32(l["right"][-1])) / 2 * .35; [cv2.putText(im, g.name[l["id"]], (int(c[0]) - 30, int(c[1])), 0, .45, q, w, cv2.LINE_AA) for q, w in (((0, 0, 0), 3), ((255, 255, 255), 1))]
    return "data:image/jpeg;base64," + base64.b64encode(cv2.imencode(".jpg", im, [1, 88])[1]).decode()


H = html.escape
P = lambda p: "" if p is None else "0%" if p == 0 else "under 0.1%" if p < .001 else f"{p:.1%}"
def T(s): return "" if s is None else f"{s:.0f} s" if s < 90 else f"{s / 60:.0f} min" if s < 5400 else f"{s / 3600:.1f} h"


def part(g):
    s = g.summary(); t = lambda x: H(g.local(x).strftime("%A, %B %d, %Y, %H:%M")) if s["clock"] else ""
    if not g.pieces: return "<p>No footage.</p>"
    r = [f'<img src="{picture(g)}" alt="The street with its lanes">', f"<p>{('From ' + t(s['first']) + ' to ' + t(s['last']) + '. ') if s['clock'] else 'The footage has no dates. '}{T(s['watched'])} watched and judged, {T(s['dark'])} without pictures{', ' + T(s['turned']) + ' with another camera view that was not judged' if s['turned'] else ''}.</p>"]
    r.append(f"<p class=big>{s['blockages']} blockage{'s' * (s['blockages'] != 1)}, and {s['unsure']} that can't be told.</p>")
    r.append("<table><tr><th>Lane<th>Watched<th>Blockages<th>Per hour<th>Time blocked<th>Likely range<th>Typical length<th>Longest<th>Can't tell<th>Vehicles</tr>" + "".join(f"<tr><td>{H(l['name'])}<td>{T(l['watched'])}<td>{l['blocked']['n']}<td>{l['blocked']['n'] / l['watched'] * 3600:.1f}<td>{P(l['blocked']['share'])}<td>{P(l['range'][0]) + ' to ' + P(l['range'][1]) if l['range'] else 'too short'}<td>{T(l['blocked']['median'])}<td>{T(l['blocked']['longest'])}<td>{l['unsure']['n']}, {P(l['unsure']['share'])}<td>{H(', '.join(f'{n} {KIND.get(k, k)}' for k, n in l['types'].items()))}</tr>" for l in s["lanes"] if l["drives"] and l["watched"]) + "</table>")
    r.append(f"<h3>By {'hour of the day' if s['clock'] else 'hour of the recording'}</h3><table><tr><th>Hour<th>Watched<th>Blockages begun<th>A lane was blocked<th>Can't tell</tr>" + "".join(f"<tr><td>{x['hour']}:00<td>{T(x['watched'])}<td>{x['n']}<td>{T(x['blocked'])}, {P(x['blocked'] / x['watched'] if x['watched'] else None)}<td>{T(x['unsure'])}</tr>" for x in s["hours"]) + "</table>")
    Q = [e for e in s["list"] if e["result"] == "blocking"]; r.append("<h3>Every blockage</h3>" + ("<table><tr><th>Began<th>Seen for<th>Vehicle<th>Lanes<th>Why</tr>" + "".join(f"<tr><td>{H(e['at'].replace('T', ' ')[:19])}<td>{T(e['seen'])}{' or longer' if e['going'] else ''}<td>{H(KIND.get(e['type'], e['type']))}<td>{H(', '.join(e['lanes']))}<td>{H(e['why'])}</tr>" for e in Q) + "</table>" if Q else "<p>None.</p>"))
    return "\n".join(r)


def report(cam, study_=None):
    """One HTML file with everything in it, to read, print or send."""
    S = store.sides(cam); two = len(S) == 2 and not study_; G = [Log(cam, x[0], study_) for x in S]; G = G if two else [g for g in G if g.pieces] or G[:1]; e = G[0].e; body = []
    if two:
        c = compare(cam); d = datetime.fromtimestamp(c["at"], ZoneInfo(e["tz"])).strftime("%B %d, %Y, %H:%M"); q = lambda x, k: "no such lane" if x is None else k(x); body.append(f"<h2>Before and after the redesign of {H(d)}</h2>" + (f"<p>{H(c['note'])}</p>" if c["note"] else "") + f"<p class=big>{H(c['say'])}</p>" + "".join(f"<p class=warn>{H(w)}</p>" for w in c["warn"]))
        if c["rows"]: body.append("<table><tr><th>Lanes<th>Time blocked before<th>After<th>Change, likely range<th>Blockages per hour before<th>After<th>Change, likely range</tr>" + "".join(f"<tr><td>{r['name']}<td>{q(r.get('before'), lambda x: P(x['share']))}<td>{q(r.get('after'), lambda x: P(x['share']))}<td>" + (f"{100 * r['change']:+.1f} points, {100 * r['lo']:+.1f} to {100 * r['hi']:+.1f}" if "change" in r else "") + f"<td>{q(r.get('before'), lambda x: x['rate'])}<td>{q(r.get('after'), lambda x: x['rate'])}<td>" + (f"{r['rate']:+.1f}, {r['rate_lo']:+.1f} to {r['rate_hi']:+.1f}" if "change" in r else "") + "</tr>" for r in c["rows"]) + "</table><p>Only half hours of the day that were filmed on both sides are compared, weekdays and weekends apart. This shows what changed, not why. Weather, season, roadworks or anything else that changed in that time is in these numbers, too.</p>")
    for g in G: body.append((f"<h2>{g.side.capitalize()}</h2>" if two else "") + part(g))
    who = {"hand": "drawn by an AI agent", "fixed": "checked by the user", "user": "checked by the user", "auto": "found by the system and not checked", "found": "found by the system and not checked", "copied": "copied from before the redesign and not checked"}; g = G[-1]; s = {m for x in G for m in x.summary()["models"]}
    src = [who.get(json.loads((store.ROOT / f"data/lanes/fixed/{cam}_{x.view}.json").read_text()).get("by"), "drawn") if x.source in ("fixed", "hand") else who.get(x.source, "drawn") for x in G]
    body.append(f"<h2>How to read this</h2><p>Lanes: {H('; '.join(dict.fromkeys(src)))}. Vehicles found by {H(', '.join(s))}. A blockage is a judgment: a vehicle or thing stands where that lane should be free, and it isn't a queue, a red light or a bus at its stop. When the pictures don't settle it, it is listed under can't tell and not counted. The system makes mistakes, so look at the entries before you rely on them. The likely range covers chance in what was filmed, not mistakes.</p><p>No faces or license plates are read, and no vehicle is recognized from one street to another. {H(e.get('credit', ''))}</p>")
    return f"""<!DOCTYPE html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{H(e['name'])}, street analysis</title><style>body{{font:15px/1.5 "Segoe UI",system-ui,sans-serif;max-width:960px;margin:32px auto;padding:0 16px;color:#1d2123}}h1{{font-size:28px;margin:0}}h2{{margin:36px 0 8px;font-size:21px}}h3{{margin:24px 0 6px;font-size:16px}}img{{width:100%;max-width:704px;border-radius:6px}}table{{border-collapse:collapse;width:100%;margin:10px 0;font-size:13.5px;display:block;overflow-x:auto}}td,th{{text-align:left;padding:6px 12px 6px 0;border-bottom:1px solid #d9dedb;vertical-align:top}}th{{color:#5a6265;font-weight:500}}.big{{font-size:20px;font-weight:600;margin:12px 0}}.warn{{border-left:4px solid #d98a00;padding:4px 0 4px 12px;margin:8px 0}}@media print{{body{{margin:0}}tr{{break-inside:avoid}}}}</style><h1>{H(e['name'])}</h1><p>Street analysis by LaneWatch, made on {datetime.now().strftime('%B %d, %Y')}. Times are local to the street{', ' + H(e['tz']) if e['clock'] else ''}.</p>{''.join(body)}</html>"""
