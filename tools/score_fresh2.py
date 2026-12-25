"""The clean check on fresh streets with the second version of the label rules. Written before any of these labels existed.
  python tools/score_fresh2.py       once, after all rules and the lane network are fixed
Answers, plainest first: lanes found; does something stand in this lane; does the same vehicle stay; does it block the lane. Day and night apart.
A question on which two labelers agree too little (beyond chance under 0.6, tools/stand_agree.py) is not scored and the README says so."""
import json, sys
from collections import Counter, defaultdict
from pathlib import Path
import cv2, numpy as np
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R)); sys.path.insert(0, str(R / "tools"))
from score_events import wil
from lane_agree import pairs, AREA
from stand_agree import boxes, stays, blocks
from lanewatch import stats, store
F = R / "labels/v2/fresh"; night = lambda k: k[-6:] >= "163000"
d = store.db(); K = json.loads((F / "looks.json").read_text()); T = defaultdict(Counter); LN = defaultdict(Counter); V = defaultdict(Counter); per = []; looks = Counter(); lost = 0
for c in K:
    lf, vf = F / f"lanes/{c}_0.json", F / f"vehicles/{c}.json"
    if not lf.exists() or not vf.exists(): print("no labels:", c); continue
    A = json.loads(lf.read_text(encoding="utf8"))["lanes"]; J = json.loads(vf.read_text(encoding="utf8"))["looks"]; ln, _ = store.lanes_for(c); ln = ln or []; q = R / f"data/views/{c}/main.json"; to = json.loads(q.read_text()) if q.exists() else None; H = None
    if to and str(to["main"]) != str(K[c]["view"]): H = to["to"].get(str(K[c]["view"]))
    if H is not None:                                                             # the picture used for drawing is no longer the main view: carry the labels over
        m = np.float64(H).reshape(2, 3); A = [{**l, **{s: (np.c_[np.array(l[s], float), np.ones(len(l[s]))] @ m.T).tolist() for s in ("left", "right")}} for l in A]
    P = pairs(ln, A, (288, 352)); of = {A[j]["id"]: ln[i] for i, j in P}; LN["all"].update(t=len(A), s=len(ln), any=len(P), dir=sum(ln[i].get("dir") == A[j].get("dir") for i, j in P if A[j]["type"] not in AREA), roads=sum(A[j]["type"] not in AREA for i, j in P))
    for l in A: LN[l["type"]].update(t=1, any=l["id"] in of, ok=l["id"] in of and of[l["id"]]["type"] == l["type"])
    for l in ln: LN[l["type"]]["s"] += 1
    by = {l["id"]: stats.stands(d, c, l["id"]) for l in ln}; tot = defaultdict(lambda: [0, 0, 0])
    for k, x in J.items():
        if not x.get("usable", True): continue
        w = "night" if night(k) else "day"; looks[w] += 1; r = d.execute("select seconds,status from looks where camera=? and key=?", (c, k)).fetchone()
        if r is None or r["status"] not in ("ok", "poor"): lost += 1; continue
        for i, v in x["lanes"].items():
            l = of.get(int(i))
            if v not in ("yes", "no"): continue
            got = "lane not found" if l is None else "yes" if stats.union([(a, b) for a, b, _ in by[l["id"]][k]], 0, r["seconds"]) >= .5 * r["seconds"] else "no"; T[w][(v, got)] += 1
            if l is not None: q = tot[int(i)]; q[0] += 1; q[1] += v == "yes"; q[2] += got == "yes"
        S = [dict(box=json.loads(s["box"]), s=dict(s), stay=bool((s["n"] or 1) > 1 and (s["st"] or 0) > 200 or (json.loads(s["facts"]).get("around") or json.loads(s["facts"]).get("passed")) and not json.loads(s["facts"]).get("ahead"))) for s in d.execute("select s.*,e.looks n,e.last-e.first st from stops s left join events e on e.id=s.event where s.camera=? and s.key=? and s.type!='bicycle'", (c, k))]
        Y = [dict(v) for v in x["vehicles"]]
        if H is not None:
            for v in Y: p = m @ np.array([[v["box"][0], v["box"][2]], [v["box"][1], v["box"][3]], [1, 1]]); v["box"] = [min(p[0]), min(p[1]), max(p[0]), max(p[1])]
        both, a, b = boxes(Y, S); V[w].update(both=len(both), missed=len(a), type=sum(u["type"] == s["s"]["type"] for u, s in both))
        for u, s in both: V[w + " stays"][("yes" if stays(u) else "no", "yes" if s["stay"] else "no")] += 1; V[w + " blocks"][(blocks(u), s["s"]["verdict"])] += 1
        for u in a: V[w + " stays"][("yes" if stays(u) else "no", "not seen")] += 1; V[w + " blocks"][(blocks(u), "not seen")] += 1
        for s in b: V[w + " blocks"][("nothing", s["s"]["verdict"])] += 1
    per += list(tot.values())
x = LN.pop("all"); print("looks", dict(looks), "; set aside or missed by the system", lost); print("lanes found (place)", wil(x["any"], x["t"]), "; right when it draws one", wil(x["any"], x["s"]), "; direction", wil(x["dir"], x["roads"])); [print("  ", k.ljust(10), f"{v['any']} of {v['t']} found, {v['ok']} with the right type, the system drew {v['s']}") for k, v in LN.items()]
T["all"] = T["day"] + T["night"]
for w, M in T.items():
    n = sum(M.values()); f = {k: v for k, v in M.items() if k[1] != "lane not found"}; g = lambda a, b: M[(a, b)]
    print(f"\n{w}: something stands in this lane ({n} lane looks, in {n-sum(f.values())} the lane wasn't found)"); print("   same answer", wil(g("yes", "yes") + g("no", "no"), sum(f.values())), "; occupied ones found", wil(g("yes", "yes"), g("yes", "yes") + g("yes", "no")), "; with lanes not found", wil(g("yes", "yes"), sum(v for k, v in M.items() if k[0] == "yes")), "; right when it says occupied", wil(g("yes", "yes"), g("yes", "yes") + g("no", "yes")))
Q = np.array(per, float).reshape(-1, 3); print(f"\nshare occupied over {len(Q)} found lanes: labels {Q[:,1].sum()/max(Q[:,0].sum(),1):.1%}, system {Q[:,2].sum()/max(Q[:,0].sum(),1):.1%}, a lane is off by {np.abs(Q[:,1]-Q[:,2]).sum()/max(Q[:,0].sum(),1):.1%} on average")
for w in ("day", "night"): print("\n" + w, "vehicles seen", wil(V[w]["both"], V[w]["both"] + V[w]["missed"]), "; kind right", wil(V[w]["type"], V[w]["both"])); [print("  ", q, dict(sorted((f"{a}>{b}", v) for (a, b), v in V[f"{w} {q}"].items()))) for q in ("stays", "blocks")]
