"""The clean check on 14 hours of continuous New York video, labeled by eye first (labels/v2/long). Written before the system ran on it.
  python tools/score_long.py [show]
A blockage is a stay of 20 s or more in the bike or travel lane that isn't allowed. Stays whose permission can't be seen are counted apart."""
import hashlib, json, sys
from collections import Counter, defaultdict
from pathlib import Path
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R)); sys.path.insert(0, str(R / "tools"))
from score_events import iou, wil
from lane_agree import pairs, AREA
from lanewatch import stats, store
F = R / "labels/v2/long"; K = 704 / 960; d = store.db(); CAM = dict(J="own_astoria_july", W="own_astoria_january")
if "lock" in sys.argv: (F / "locked.json").write_text(json.dumps({p.relative_to(F).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(F.glob("*/*.json"))}, indent=0)); print("locked"); sys.exit()
for p, h in json.loads((F / "locked.json").read_text()).items(): assert hashlib.sha256((F / p).read_bytes()).hexdigest() == h, f"{p} was changed"


def pieces(s, e):
    """A label as (key, start, end), one for each hour of video."""
    if s == "J": return [("long/" + Path(e[0]).stem.replace("-", "_"), e[1], e[2])]
    return [(f"long/20230114_{h:02d}00", max(e[1], h * 3600) - h * 3600, min(e[2], h * 3600 + 3600) - h * 3600) for h in range(24) if e[1] < h * 3600 + 3600 and e[2] > h * 3600]


tot = Counter(); wrong = Counter(); right = 0; err = []; show = []
for s, cam in CAM.items():
    J = json.loads((F / f"events/{s}.json").read_text()); A = json.loads((F / f"lanes/{s}_0.json").read_text())["lanes"]; A = [{**l, "left": [[x * K, y * K] for x, y in l["left"]], "right": [[x * K, y * K] for x, y in l["right"]]} for l in A]; ln, _ = store.lanes_for(cam); ln = ln or []; P = pairs(ln, A, (396, 704)); of = {A[j]["id"]: ln[i] for i, j in P}; type_ = {l["id"]: l["type"] for l in A}
    print(f"{s}: lanes drawn by eye {len(A)}, by the system {len(ln)}, matching {len(P)}:", ", ".join(f"{A[j]['type']} as {ln[i]['type']}" for i, j in P))
    S = [dict(x, box=[v for v in json.loads(x["raw"])], got=False) for x in d.execute("select * from stops where camera=?", (cam,))]; cov = [p for c in J["covered"] for p in pieces(s, c)]
    for e in J["events"]:
        if max(e["end"] - e["start"], 0) < 20: continue
        kind = {"no": "blocks", "yes": "allowed"}.get(e["allowed"], "can't tell") if e["free"] != "most" else "leaves room"; b = [v * K for v in e["box"]]; M = []
        for k, a, z in pieces(s, [e["file"], e["start"], e["end"]]):
            for x in S:
                if x["key"] == k and min(x["b"], z) - max(x["a"], a) > 0 and iou(x["box"], b) >= .4: M.append((min(x["b"], z) - max(x["a"], a), x, a, z)); x["got"] = kind
        V = Counter(); [V.update({x["verdict"]: o}) for o, x, *_ in M]; v = "blocking" if V["blocking"] else V.most_common(1)[0][0] if V else "not seen"; where = "bike" if any(type_.get(i) == "bike" for i in e["lanes"]) else "travel"; tot[(where, kind, v)] += 1; seen = sum(V.values()) / (e["end"] - e["start"]); show.append((s, e["file"], e["start"], e["end"], e["type"], where, kind, "->", v, f"{seen:.0%} of its time followed"))
        if v == "blocking" and len(M) == 1: _, x, a, z = M[0]; err += [abs(x["a"] - a)] * (a > 1) + [abs(x["b"] - z)] * (z < 3599)
    for x in S:
        if x["verdict"] != "blocking" or x["b"] - x["a"] < 20 or not any(k == x["key"] and x["a"] < z and x["b"] > a for k, a, z in cov): continue
        wrong[x["got"] or "nothing labeled"] += 1; x["got"] or show.append((s, x["key"], x["a"], x["b"], x["type"], "lane", x["lane"], "WRONG", x["why"]))
    # share of time each lane is occupied by labeled stays, against the system's stays (queues left out)
    for t in ("bike", "travel"):
        for l in [l for l in A if l["type"] == t]:
            g = of.get(l["id"]); T = eye = sy = 0; by = stats.stands(d, cam, g["id"]) if g else {}
            for k, a, z in cov:
                T += z - a; eye += stats.union([(p, q) for e in J["events"] if l["id"] in e["lanes"] for kk, p, q in pieces(s, [e["file"], e["start"], e["end"]]) if kk == k], a, z); sy += stats.union([(p, q) for p, q, stay in by.get(k, []) if stay or q - p >= 100], a, z)
            print(f"   {t} lane {l['id']}: a vehicle stays there {eye/T:.1%} of {T/3600:.0f} h by eye,", f"{sy/T:.1%} by the system" if g else "the system didn't find this lane")
print("\nstays of 20 s or more (lane, by eye, system):"); [print("  ", *k, n) for k, n in sorted(tot.items())]
n = sum(v for k, v in tot.items() if k[1] == "blocks"); f = sum(v for k, v in tot.items() if k[1] == "blocks" and k[2] == "blocking"); print("blockages found", wil(f, n)); m = sum(wrong.values()); print("logged as blocking for 20 s or more:", m, dict(wrong)); print("right", wil(wrong["blocks"], m - wrong["can't tell"]), "(entries nobody can settle left out)")
if err: err.sort(); print(f"start and end off by {err[len(err)//2]:.0f} s in the middle case, at most {err[-1]:.0f} s")
if "show" in sys.argv: [print("  ", *x) for x in show]
