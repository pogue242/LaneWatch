"""How well two lane drawings agree, with room at the edges.  python tools/lane_agree.py DIR_A DIR_B [show]
Two lanes are the same when, on the rows of the picture where both exist, their middles lie within 35% of the lane's width of each other, their widths differ by less than
half, and the shorter one is shared for at least 60% of its height. Where a lane ends far away is measured on its own. Areas (crosswalk, junction, bus stop): overlap of 30%."""
import json, sys
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R))
from lanewatch import lanes as L
AREA = ("crosswalk", "junction", "bus_stop")


def spans(l, sh):
    """Row by row (or column by column for lanes that cross the picture): middle and width."""
    m = L.raster([l], sh, 1) > 0; a = (np.array(l["left"][-1]) + l["right"][-1] - l["left"][0] - l["right"][0]); return m, abs(a[0]) > 2.5 * abs(a[1])


def rows(m, side):
    m = m.T if side else m; n = m.sum(1); i = np.arange(m.shape[1]); return n, (m * i).sum(1) / np.maximum(n, 1)


def same(a, b, sh):
    A, s = spans(a, sh); B, t = spans(b, sh)
    if (a["type"] in AREA) != (b["type"] in AREA) or not A.any() or not B.any(): return 0
    if a["type"] in AREA: v = (A & B).sum() / (A | B).sum(); return v if v >= .3 else 0
    na, ca = rows(A, s); nb, cb = rows(B, s); k = (na > 1) & (nb > 1); short = min((na > 1).sum(), (nb > 1).sum())
    if k.sum() < .6 * short: return 0
    w = np.maximum((na[k] + nb[k]) / 2, 3); off = np.median(np.abs(ca[k] - cb[k]) / w); r = np.median(na[k] / nb[k]); return 1 - off if off < .35 and .5 < r < 2 else 0


def pairs(A, B, sh):
    P = sorted(((same(a, b, sh), i, j) for i, a in enumerate(A) for j, b in enumerate(B)), reverse=True); I, J, o = set(), set(), []
    for v, i, j in P:
        if v and i not in I and j not in J: I.add(i); J.add(j); o.append((i, j))
    return o


if __name__ == "__main__":
    a, b = Path(sys.argv[1]), Path(sys.argv[2]); T = defaultdict(Counter); tot = Counter()
    for f in sorted(a.glob("*.json")):
        if not (b / f.name).exists(): continue
        A, B = (json.loads(x.read_text())["lanes"] for x in (f, b / f.name)); P = pairs(A, B, (288, 352)); t = sum(A[i]["type"] == B[j]["type"] for i, j in P); u = sum(A[i].get("dir") == B[j].get("dir") for i, j in P)
        tot.update(a=len(A), b=len(B), same=len(P), type=t, dir=u); [T[l["type"]].update(a=1) for l in A]; [T[l["type"]].update(b=1) for l in B]; [T[A[i]["type"]].update(same=1) for i, j in P if A[i]["type"] == B[j]["type"]]
        if "show" in sys.argv: print(f.stem, "a", len(A), "b", len(B), "same", len(P), "| only a:", [(A[i]["id"], A[i]["type"]) for i in range(len(A)) if i not in {p[0] for p in P}], "only b:", [(B[j]["id"], B[j]["type"]) for j in range(len(B)) if j not in {p[1] for p in P}])
    print(f"lanes: {tot['a']} and {tot['b']}; drawn by both {tot['same']} ({2*tot['same']/max(tot['a']+tot['b'],1):.0%}); same type {tot['type']}, same direction {tot['dir']} of {tot['same']}")
    for k, c in T.items(): print("  ", k.ljust(10), f"{c['a']} and {c['b']}, both {c['same']}")
