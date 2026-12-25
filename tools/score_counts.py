"""Vehicles passed: the log against a count made by eye (labels/counts_us.json). python tools/score_counts.py [show]"""
import json, sqlite3, sys
from collections import Counter
from pathlib import Path
import numpy as np
from scipy.optimize import linear_sum_assignment as lsa
R = Path(__file__).resolve().parent.parent; J = json.loads((R / "labels" / (sys.argv[1] if len(sys.argv) > 1 else "counts_us.json")).read_text()); d = sqlite3.connect(R / "data/lanewatch.db"); tot = Counter()
for v, x in J.items():
    key = "long/" + v; P = []; K = json.loads((R / f"data/tracks/street_scene/{key}.json").read_text())["tracks"]; t0 = d.execute("select t from looks where key=? and camera='street_scene'", (key,)).fetchone()[0]
    S = [(t - t0, ty, di) for t, ty, di in d.execute("select t,type,dir from passes where camera='street_scene' and key=?", (key,))]; S = [s for s in S if x["from"] - 1 <= s[0] <= x["to"] + 1]
    two = lambda t: t == "bicycle"; T = x["vehicles"]
    for name, b in (("motor vehicles", False), ("bicycles", True)):
        a, s = [t for t in T if two(t["type"]) == b], [q for q in S if two(q[1]) == b]
        C = np.array([[abs(t["t"] - q[0]) + 50 * ((t["dir"] == "down") != (q[2] < 0)) for q in s] for t in a]).reshape(len(a), len(s)); r, c = lsa(np.minimum(C, 100)) if len(a) and len(s) else ([], []); ok = [(i, j) for i, j in zip(r, c) if C[i, j] < (40 if not b else 4)]
        print(v, name, "by eye", len(a), "log", len(s), "matched", len(ok), "same type", sum(a[i]["type"] == s[j][1] for i, j in ok)); tot[name, "eye"] += len(a); tot[name, "log"] += len(s); tot[name, "ok"] += len(ok); tot[name, "type"] += sum(a[i]["type"] == s[j][1] for i, j in ok)
        if "show" in sys.argv: print("  missed", [(t["t"], t["type"], t["dir"]) for i, t in enumerate(a) if i not in [q[0] for q in ok]]); print("  extra", [(round(q[0], 1), q[1], q[2]) for j, q in enumerate(s) if j not in [z[1] for z in ok]])
for n in ("motor vehicles", "bicycles"): print(n, {k: tot[n, k] for k in ("eye", "log", "ok", "type")})
