"""Found lanes against careful drawings of cameras kept apart from the start: python tools/score_lanes.py [picture.jpg]"""
import json, sys
from pathlib import Path
import cv2, numpy as np
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R))
from lanewatch import netlanes as nl, lanes as L; from lanewatch.background import main_view
rows, ims, skip = [], [], []; px = {}
for f in sorted((R / "labels/heldout").glob("*.json")):
    cam, v = f.stem.rsplit("_", 1); a = R / f"data/lanes/auto/{cam}_{v}.json"
    if main_view(cam)[0] != v or not a.exists(): skip.append(cam); continue
    T, F = json.loads(f.read_text())["lanes"], json.loads(a.read_text())["lanes"]; bg = cv2.imread(str(R / f"data/views/{cam}/{v}.png")); sh = bg.shape[:2]; rows.append(nl.match(F, T, sh))
    for t in L.TYPES:
        A, B = (np.any([L.raster([l], sh, 1.5) > 0 for l in q if l["type"] == t] or [np.zeros((1, 1), bool)], 0) for q in (F, T)); p = px.setdefault(t, [0, 0, 0]); p[0] += (A & B).sum(); p[1] += A.sum(); p[2] += B.sum()
    if len(sys.argv) > 1: ims.append(np.hstack([L.draw(bg, F, 1.5), L.draw(bg, T, 1.5)]))
t, a = nl.table(rows); print(len(rows), f"cameras; {a[0]} of {a[1]} drawn lanes found; direction right for {a[2]} of {a[3]}; not compared (camera turned): {len(skip)}")
for k, s in t.items(): p = px[k]; print("  ", k.ljust(10), s.ljust(38), f"road area found {100*p[0]/max(p[2],1):.0f}%, right {100*p[0]/max(p[1],1):.0f}%")
