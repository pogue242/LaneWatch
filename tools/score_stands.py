"""Does something stand in this lane? The plainest question, asked for every lane and look of hand-labeled streets.
  python tools/score_stands.py DATABASE [A|B]      with the drawn lanes (the database must be judged with LANES_FROM=labels/heldout, see check.sh)
A stand counts when it lasts at least half of the look. Lanes in which only vehicles too small to label stand are left out."""
import json, sqlite3, sys
from collections import Counter, defaultdict
from pathlib import Path
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R)); sys.path.insert(0, str(R / "tools"))
from score_events import wil
from lanewatch import stats
d = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True); d.row_factory = sqlite3.Row; half = sys.argv[2] if len(sys.argv) > 2 else "A"; M = Counter(); T = defaultdict(Counter); S = []; per = defaultdict(lambda: [0, 0, 0])
for c in json.loads((R / "labels/held_split.json").read_text())[half]:
    f = R / f"labels/events/{c}.json"
    if not f.exists(): continue
    J = json.loads(f.read_text())["looks"]; ln = [l for l in json.loads((R / f"labels/heldout/{c}_0.json").read_text())["lanes"] if l["type"] not in ("crosswalk", "junction", "bus_stop")]
    for l in ln:
        by = stats.stands(d, c, l["id"])
        for k, x in J.items():
            if not x.get("usable", True) or d.execute("select 1 from looks where camera=? and key=? and status in ('ok','poor')", (c, k)).fetchone() is None: continue
            sec = d.execute("select seconds from looks where camera=? and key=?", (c, k)).fetchone()[0]; eye = any(l["id"] in s["lanes"] for s in x["stands"]); sys_ = stats.union([(a, b) for a, b, _ in by[k]], 0, sec) >= .5 * sec
            M[(eye, sys_)] += 1; T[l["type"]][(eye, sys_)] += 1; q = per[(c, l["id"])]; q[0] += 1; q[1] += eye; q[2] += sys_
            if eye != sys_: S.append((c, k, l["id"], l["type"], "by eye" if eye else "system"))
def line(n, m): a, b, c, e = m[(True, True)], m[(True, False)], m[(False, True)], m[(False, False)]; print(n.ljust(9), f"occupied by eye {a+b} of {a+b+c+e}; found", wil(a, a + b), "; right when it says occupied", wil(a, a + c), "; same answer", wil(a + e, a + b + c + e))
line("all", M); [line(k, m) for k, m in T.items()]
import numpy as np
Q = np.array(list(per.values()), float); print(f"share of looks occupied, over {len(Q)} lanes: by eye {Q[:,1].sum()/Q[:,0].sum():.1%}, system {Q[:,2].sum()/Q[:,0].sum():.1%}; a lane is off by {np.abs(Q[:,1]-Q[:,2]).sum()/Q[:,0].sum():.1%} on average")
if "show" in sys.argv: [print("  ", *x) for x in S]
