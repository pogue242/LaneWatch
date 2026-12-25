"""Does something stand in this lane, on the used streets (set A), with the lanes the system found by itself.  python tools/score_stands_found.py [A]"""
import json, sys
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R)); sys.path.insert(0, str(R / "tools"))
from score_events import wil
from lane_agree import pairs, AREA
from lanewatch import stats, store
d = store.db(); M = Counter(); per = defaultdict(lambda: [0, 0, 0]); n = [0, 0, 0]; TY = Counter()
for c in json.loads((R / "labels/held_split.json").read_text())["A"]:
    f = R / f"labels/events/{c}.json"
    if not f.exists(): continue
    A = json.loads((R / f"labels/heldout/{c}_0.json").read_text())["lanes"]; ln, _ = store.lanes_for(c); ln = ln or []; P = pairs(ln, A, (288, 352)); of = {A[j]["id"]: ln[i] for i, j in P}; n[0] += len(A); n[1] += len(ln); n[2] += len(P)
    for l in A: TY[(l["type"], "all")] += 1; TY[(l["type"], "found")] += l["id"] in of; TY[(l["type"], "type")] += l["id"] in of and of[l["id"]]["type"] == l["type"]
    by = {l["id"]: stats.stands(d, c, l["id"]) for l in ln}
    for k, x in json.loads(f.read_text())["looks"].items():
        r = d.execute("select seconds,status from looks where camera=? and key=?", (c, k)).fetchone()
        if not x.get("usable", True) or r is None or r["status"] not in ("ok", "poor"): continue
        for l in A:
            if l["type"] in AREA: continue
            eye = any(l["id"] in s["lanes"] for s in x["stands"]); g = of.get(l["id"])
            if g is None: M[(eye, None)] += 1; continue
            s = stats.union([(a, b) for a, b, _ in by[g["id"]][k]], 0, r["seconds"]) >= .5 * r["seconds"]; M[(eye, s)] += 1; q = per[(c, l["id"])]; q[0] += 1; q[1] += eye; q[2] += s
g = lambda a, b: M[(a, b)]
print("lanes found", wil(n[2], n[0]), "; right when it draws one", wil(n[2], n[1])); print("  ", {t: f"{TY[(t,'found')]}/{TY[(t,'type')]} of {TY[(t,'all')]}" for t, w in TY if w == "all"})
print("lane looks", sum(M.values()), "; lane not found", g(True, None) + g(False, None)); print("occupied ones found, on found lanes", wil(g(True, True), g(True, True) + g(True, False)), "; of all", wil(g(True, True), g(True, True) + g(True, False) + g(True, None)))
print("right when it says occupied", wil(g(True, True), g(True, True) + g(False, True)), "; same answer", wil(g(True, True) + g(False, False), sum(v for k, v in M.items() if k[1] is not None)))
Q = np.array(list(per.values()), float); print(f"share occupied: by eye {Q[:,1].sum()/Q[:,0].sum():.1%}, system {Q[:,2].sum()/Q[:,0].sum():.1%}; a lane is off by {np.abs(Q[:,1]-Q[:,2]).sum()/Q[:,0].sum():.1%} on average")
