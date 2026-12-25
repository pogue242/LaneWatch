"""Network drafts and doubt for the labeling page (labels/v3).
  python tools/drafts.py [first=12] [redo]
For every picture in labels/v3/tasks.json:
  draft   the lanes the network finds, a start for whoever draws. A drawn picture gets the draft of the one network that never learned from it.
  doubt   0 to 1, how unsure: how little the networks trust their own answer on the road, how much they contradict each other, and, for a drawn picture, how much of the road the drawing and the draft see differently.
  first   the short set to check first: drawn pictures with the most doubt, mixed so that every kind of lane is in it.
Runs after tools/compare_lanes.py; needs models/lanenet2_more0 to more3."""
import json, os, sys
from pathlib import Path
import cv2, numpy as np
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R)); sys.path.insert(0, str(R / "tools"))
from lanewatch import label, lanes as L, lanenet as N, netlanes as nl
from compare_lanes import find

MAIN = ["travel", "bus", "bike", "parking", "loading"]


def area(lanes, sh):
    """Which kind of lane covers each spot, 0 for none."""
    m = np.zeros(sh, np.uint8)
    for t in ("travel", "bus", "parking", "loading", "bike"):
        for l in lanes:
            if l["type"] == t: m[L.raster([l], sh, 1) > 0] = MAIN.index(t) + 1
    return m


def main():
    want = int(next((a[6:] for a in sys.argv[1:] if a.startswith("first=")), 12)); f = label.V3 / "tasks.json"; T = json.loads(f.read_text(encoding="utf8")); nets = [N.get(f"more{i}") for i in range(4)]; out = {Path(p).stem: i for i in range(4) for p in N.left_out(f"more{i}")}; (label.V3 / "drafts").mkdir(exist_ok=True); kinds = {}
    for i, t in T.items():
        d = label.V3 / f"drafts/{i}.json"; q = label.V3 / f"lanes/{i}_0.json"; q = json.loads(q.read_text(encoding="utf8")) if q.exists() else None
        im = cv2.imread(str(label.picture(i)))[:, :, ::-1].copy(); sh = im.shape[:2]; g = R / f"data/views/{i}/0_street.npz"; hint = np.load(g)["bg"].astype("f4") if g.exists() else N.see(im); own = out.get(f"{i}_0"); use = [nets[own]] if own is not None else nets; drive = N.drive(i)
        P = [N.predict(n, im, drive=drive, hint=hint)[0] for n in use]; p = np.mean(P, 0); road = p[0] < .7
        if road.any():
            unsure = float(1 - p.max(0)[road].mean()); split = float(np.mean([(a.argmax(0) != p.argmax(0))[road].mean() for a in P])) if len(P) > 1 else 0
        else: unsure, split = 1.0, 0
        # the draft: with several networks, the one closest to their mean
        n = use[int(np.argmin([np.abs(a - p).mean() for a in P]))]; ln = find(n, i, "0", im, drive, hint); d.write_text(json.dumps(dict(lanes=[{**l, "id": k} for k, l in enumerate(ln, 1)], by=f"lanenet2_more{nets.index(n)}")), encoding="utf8"); v = [min(1, 2 * unsure), min(1, 2 * split)]
        if q and q.get("usable", True):
            a, b = area(q["lanes"], sh), area(ln, sh); ok = np.ones(sh, np.uint8); [cv2.fillPoly(ok, [np.int32(s)], 0) for s in q.get("skip", [])]; w = ((a > 0) | (b > 0)) & (ok > 0); v.append(float((a != b)[w].mean()) if w.any() else 0); kinds[i] = {l["type"] for l in q["lanes"]}
        t["doubt"] = round(float(np.mean(sorted(v)[-2:])), 3); t.pop("first", None); print(i, t["doubt"], [round(x, 2) for x in v], len(ln), "lanes in the draft", flush=True)
    todo = sorted((i for i in kinds if label._read(label.V3 / f"lanes/{i}_0.json").get("by") != "person"), key=lambda i: -T[i]["doubt"]); pick = []
    for t in ("bike", "bus", "parking", "loading", "bus_stop", "crosswalk", "travel"):          # every kind of lane twice, then the rest by doubt
        for i in [i for i in todo if t in kinds[i] and i not in pick][:max(0, 2 - sum(t in kinds[p] for p in pick))]: pick.append(i)
    for i in todo:
        if len(pick) < want and i not in pick: pick.append(i)
    for i in pick[:want]: T[i]["first"] = True
    t = f.with_suffix(".tmp"); t.write_text(json.dumps(T, indent=1, ensure_ascii=False), encoding="utf8"); os.replace(t, f); print("to check first:", *pick[:want])


if __name__ == "__main__": main()
