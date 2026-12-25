"""How well two labelers agree on what stands in the lanes (rules: labels/v2/VEHICLES.md), both using the same lane drawing.
  python tools/stand_agree.py DIR_A DIR_B [show]"""
import json, sys
from collections import Counter
from pathlib import Path
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R)); sys.path.insert(0, str(R / "tools"))
from score_events import iou, wil


def stays(v): return v["next"] == "yes" or v["past"] in ("around", "beside") and v["ahead"] == "free"


def blocks(v):
    """Worked out from the answers, never asked: yes, no, or open when it isn't known whether stopping is allowed."""
    if not stays(v) or v["free"] == "most": return "no"
    return {"yes": "no", "no": "yes"}.get(v["allowed"], "open")


def kappa(M):
    """Agreement beyond chance."""
    n = sum(M.values()); a, b = Counter(), Counter(); [a.update({k[0]: v}) or b.update({k[1]: v}) for k, v in M.items()]; p = sum(v for k, v in M.items() if k[0] == k[1]) / n; e = sum(a[k] * b[k] for k in a) / n**2; return (p - e) / (1 - e) if e < 1 else 1.0


def boxes(A, B):
    P = sorted(((iou(a["box"], b["box"]), i, j) for i, a in enumerate(A) for j, b in enumerate(B)), reverse=True); I, J, o = set(), set(), []
    for v, i, j in P:
        if v >= .4 and i not in I and j not in J: I.add(i); J.add(j); o.append((A[i], B[j]))
    return o, [a for i, a in enumerate(A) if i not in I], [b for j, b in enumerate(B) if j not in J]


if __name__ == "__main__":
    a, b = Path(sys.argv[1]), Path(sys.argv[2]); S = Counter(); Q = {k: Counter() for k in ("free", "next", "past", "ahead", "allowed", "stays", "blocks")}; n = [0, 0, 0]; show = []
    for f in sorted(a.glob("*.json")):
        if not (b / f.name).exists(): continue
        A, B = (json.loads(x.read_text(encoding="utf8"))["looks"] for x in (f, b / f.name))
        for k in A:
            if k not in B or not A[k].get("usable", True) or not B[k].get("usable", True): continue
            for l, v in A[k]["lanes"].items():
                if l in B[k]["lanes"]:
                    S[(v, B[k]["lanes"][l])] += 1
                    if v != B[k]["lanes"][l]: show.append((f.stem, k, "lane", l, v, B[k]["lanes"][l]))
            P, x, y = boxes(A[k]["vehicles"], B[k]["vehicles"]); n[0] += len(P); n[1] += len(x); n[2] += len(y)
            for u, v in P:
                for q in ("free", "next", "past", "ahead", "allowed"): Q[q][(u[q], v[q])] += 1
                Q["stays"][(stays(u), stays(v))] += 1; Q["blocks"][(blocks(u), blocks(v))] += 1
    line = lambda name, M: print(name.ljust(22), wil(sum(v for k, v in M.items() if k[0] == k[1]), sum(M.values())), f"; beyond chance {kappa(M):.2f}", "|", ", ".join(f"{x}/{y} {v}" for (x, y), v in M.most_common(7))) if M else None
    line("something stands here", S); print(f"vehicles: both {n[0]}, only the first {n[1]}, only the second {n[2]}"); [line(k, M) for k, M in Q.items()]
    if "show" in sys.argv: [print("  ", *x) for x in show]
