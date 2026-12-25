"""Kind of standing vehicle, log against labels (London, held out). python tools/score_types.py [A|B]"""
import json, sys
from collections import Counter
from pathlib import Path
sys.argv = sys.argv or [""]; sys.path.insert(0, str(Path(__file__).resolve().parent)); from score_events import iou, store, R, ONLY
d = store.db(); M = Counter()
for f in (R / "labels/events").glob("*.json"):
    if ONLY and f.stem not in ONLY: continue
    for key, x in json.loads(f.read_text())["looks"].items():
        S = d.execute("select raw,type from stops where camera=? and key=?", (f.stem, key)).fetchall()
        for t in x["stands"]:
            j = max(S, key=lambda s: iou(json.loads(s["raw"]), t["box"]), default=None)
            if j and iou(json.loads(j["raw"]), t["box"]) > .5: M[t["type"], j["type"]] += 1
print("right:", sum(v for (a, b), v in M.items() if a == b), "of", sum(M.values())); print(sorted(M.items(), key=lambda x: -x[1]))
