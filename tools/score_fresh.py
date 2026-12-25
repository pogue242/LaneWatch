"""The clean check on 40 streets drawn at random. Written before any of the labels or results were seen.
  python tools/score_fresh.py agree      how often two labelers who worked apart agree (14 streets)
  python tools/score_fresh.py system     the log against the labels, once, after all rules are fixed
The labels are the first labeler's. Every vehicle that either labeler called blocking was looked at again by a third one who didn't know who had said what
(labels/fresh/judge/list.json, events.json), and that answer counts. The third one also corrected the lanes (judge/lanes). Added after the two labelers agreed
on 97% of what vehicles do but on none of the blocking ones, and on few lanes; the system had not run on these streets then.
"""
import json, sys
from collections import Counter, defaultdict
from pathlib import Path
import cv2, numpy as np
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R)); sys.path.insert(0, str(R / "tools"))
from score_events import iou, wil
from lanewatch import netlanes as nl, lanes as L, store
F = R / "labels/fresh"; V = ["blocking", "waiting", "bus_stop", "allowed", "regular", "unsure", "not seen"]
night = lambda key: key[-6:] >= "163000"          # sunset in London was 15:53
read = lambda who, kind, c: json.loads((F / who / kind / (f"{c}_0.json" if kind == "lanes" else f"{c}.json")).read_text())
def pair(A, B, box=lambda s: s["box"]):
    """Best one-to-one pairs of boxes that overlap by 40% or more."""
    P = sorted(((iou(a["box"], box(b)), i, j) for i, a in enumerate(A) for j, b in enumerate(B)), reverse=True); I, J, o = set(), set(), []
    for v, i, j in P:
        if v >= .4 and i not in I and j not in J: I.add(i); J.add(j); o.append((i, j))
    return o, I, J
def final(c):
    """Events of the first labeler with the third one's answers, which may also add a vehicle or take one away."""
    J = read("first", "events", c)["looks"]; Q = {x["n"]: x for x in json.loads((F / "judge/events.json").read_text())}
    for q in json.loads((F / "judge/list.json").read_text()):
        if q["camera"] != c or q["n"] not in Q: continue
        S = J.setdefault(q["look"], {}).setdefault("stands", []); r = Q[q["n"]]["answer"]; m = [s for s in S if iou(s["box"], q["box"]) >= .4]
        for s in m: s["result"] = r
        if not m and r != "none": S.append(dict(type=q["type"], box=q["box"], result=r))
        J[q["look"]]["stands"] = [s for s in S if s["result"] != "none"]
    return J
def grid(M, rows, name):
    print(name.ljust(22), *(v.rjust(9) for v in V))
    for t in rows: print(t.ljust(22), *(str(M[(t, v)]).rjust(9) for v in V))


def agree():
    cams = [c for c in json.loads((F / "second_sample.json").read_text()) if (F / f"second/events/{c}.json").exists() and (F / f"first/events/{c}.json").exists()]; M = Counter(); rows = []; bad = 0; n = 0
    for c in cams:
        sh = cv2.imread(str(F / f"pictures/{c}.png")).shape[:2]; rows.append(nl.match(read("second", "lanes", c)["lanes"], read("first", "lanes", c)["lanes"], sh)); a, b = read("first", "events", c)["looks"], read("second", "events", c)["looks"]
        for k in a:
            if k not in b: continue
            n += 1; ua, ub = a[k].get("usable", True), b[k].get("usable", True)
            if ua != ub: bad += 1
            if not (ua and ub): continue
            A, B = a[k]["stands"], b[k]["stands"]; P, I, J = pair(A, B)
            for i, j in P: M[(A[i]["result"], B[j]["result"])] += 1
            for i in range(len(A)): M[(A[i]["result"], "not seen")] += i not in I
            for j in range(len(B)): M[("not seen", B[j]["result"])] += j not in J
    t, a = nl.table(rows); print(f"{len(cams)} streets, {n} looks; one of the two called the picture unusable in {bad}"); print(f"Lanes: {a[0]} of {a[1]} lanes of the first labeler are drawn by the second too (over half the same shape)")
    for x in t.items(): print("  ", x[0].ljust(10), x[1].replace("right of", "with the same type of").replace("found,", "second,").replace("drawn", "first"))
    grid(M, V, "first \\ second"); both = {k: v for k, v in M.items() if "not seen" not in k}; s = sum(both.values()); same = sum(v for k, v in both.items() if k[0] == k[1])
    print("vehicles seen by both:", s, "; same answer:", wil(same, s)); x = M[("blocking", "blocking")]; print("of the vehicles either called blocking, both did:", wil(x, sum(v for k, v in M.items() if "blocking" in k)))


def system():
    d = store.db(); L_ = json.loads((F / "looks.json").read_text()); T = {"day": Counter(), "night": Counter()}; rows = []; veh = defaultdict(set); looks = Counter(); lost = 0; show = []; types = Counter()
    for c in L_:
        J = final(c); q = R / f"data/views/{c}/main.json"; to = json.loads(q.read_text()) if q.exists() else None; H = None; ln, _ = store.lanes_for(c)
        if to and str(to["main"]) != L_[c]["view"]: H = to["to"].get(L_[c]["view"])                      # the picture used for drawing is no longer the main view
        if ln and H is None: rows.append(nl.match(ln, read("judge", "lanes", c)["lanes"], cv2.imread(str(F / f"pictures/{c}.png")).shape[:2]))
        for k, x in J.items():
            if not x.get("usable", True): continue
            w = "night" if night(k) else "day"; ok = d.execute("select status from looks where camera=? and key=?", (c, k)).fetchone(); looks[w] += 1
            if ok is None or ok["status"] not in ("ok", "poor"): lost += 1
            S = [dict(s) for s in d.execute("select * from stops where camera=? and key=?", (c, k))]; A = [dict(s) for s in x["stands"]]
            if H is not None:
                m = np.float64(H).reshape(2, 3)
                for a in A: p = m @ np.array([[a["box"][0], a["box"][2]], [a["box"][1], a["box"][3]], [1, 1]]); a["box"] = [min(p[0]), min(p[1]), max(p[0]), max(p[1])]
            P, I, K = pair(A, S, lambda s: json.loads(s["box"])); got = dict(P)
            for i, a in enumerate(A):
                v = S[got[i]]["verdict"] if i in got else "not seen"; T[w][(a["result"], v)] += 1
                if i in got: types[(a["type"], S[got[i]]["type"])] += 1
                if a["result"] == "blocking": veh[(c, a.get("same", f"{k}{i}"))].add(v)
                if (a["result"] == "blocking") != (v == "blocking"): show.append((c, k, a["type"], a["result"], v))
            for j, s in enumerate(S):
                if j not in K: T[w][("nothing", s["verdict"])] += 1; show.append((c, k, s["type"], "nothing", s["verdict"])) if s["verdict"] == "blocking" else None
    t, a = nl.table(rows); print(f"{len(L_)} streets, looks: {dict(looks)}, of these the system set aside or missed {lost}"); print(f"Lanes ({len(rows)} streets): {a[0]} of {a[1]} found; direction right {a[2]} of {a[3]}")
    for x in t.items(): print("  ", x[0].ljust(10), x[1])
    for w, M in [*T.items(), ("all", T["day"] + T["night"])]:
        print(); grid(M, V[:6] + ["nothing"], w); n = sum(v for k, v in M.items() if k[0] == "blocking"); s = sum(v for k, v in M.items() if k[1] == "blocking"); x = M[("blocking", "blocking")]; print("blocking looks found:", wil(x, n)); print("logged blocking looks that were right:", wil(x, s), f"; {M[('unsure', 'blocking')]} of the rest the labeler couldn't judge")
    print("\ndifferent blocking vehicles:", len(veh), "; found in at least one look:", wil(sum("blocking" in v for v in veh.values()), len(veh))); r = sum(v for k, v in types.items() if k[0] == k[1]); print("kind of vehicle right:", wil(r, sum(types.values())), "; vans:", wil(types[("van", "van")], sum(v for k, v in types.items() if k[0] == "van")))
    if "show" in sys.argv: [print("  ", *x) for x in show]


if __name__ == "__main__": dict(agree=agree, system=system)[sys.argv[1]]()
