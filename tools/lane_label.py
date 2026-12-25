"""Help for drawing lanes by hand.
  python tools/lane_label.py show <camera> [view]      -> labels/work/<camera>_<view>_show.png  (4x, with a coordinate grid)
  python tools/lane_label.py draw <camera> [view]      -> labels/work/<camera>_<view>_draw.png  (your lanes on the picture)
Lanes go in labels/lanes/<camera>_<view>.json (held-out cameras: labels/heldout/). Coordinates are in the small picture (352 x 288), decimals allowed.
"""
import json, sys
from pathlib import Path
import cv2, numpy as np
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R))
from lanewatch import lanes as L
import os; WHO = os.environ.get("LABELER")      # first or second: the 40 fresh cameras, labeled twice apart from each other
cmd, cam = sys.argv[1:3]; v = sys.argv[3] if len(sys.argv) > 3 else "0"
img = cv2.imread(str(R / (f"labels/fresh/pictures/{cam}.png" if WHO else f"data/views/{cam}/{v}.png")))[:, :, ::-1]; S = 4
held = {c["id"][8:] for c in json.loads((R / "data/cameras.json").read_text(encoding="utf8")) if c["set"] == "heldout"}
D = R / "labels" / (f"fresh/{WHO}/lanes" if WHO else "heldout" if cam in held else "lanes"); W = R / "labels" / (f"fresh/{WHO}/work" if WHO else "work"); W.mkdir(exist_ok=True, parents=True); D.mkdir(exist_ok=True, parents=True)      # held-out drawings stay apart
(R / "labels/work").mkdir(exist_ok=True)
if cmd == "show":
    im = cv2.resize(img, None, fx=S, fy=S, interpolation=cv2.INTER_LANCZOS4); o = im.copy()
    for x in range(0, img.shape[1], 20):
        cv2.line(o, (x * S, 0), (x * S, im.shape[0]), (255, 255, 0) if x % 100 == 0 else (255, 255, 255), 1)
    for y in range(0, img.shape[0], 20):
        cv2.line(o, (0, y * S), (im.shape[1], y * S), (255, 255, 0) if y % 100 == 0 else (255, 255, 255), 1)
    im = cv2.addWeighted(o, .28, im, .72, 0)
    for x in range(0, img.shape[1], 20):
        for yy in (60, 700): cv2.putText(im, str(x), (x * S + 2, yy + 40), 0, .42, (255, 255, 0), 1, cv2.LINE_AA)
    for y in range(20, img.shape[0], 20):
        for xx in (0, 700): cv2.putText(im, str(y), (xx + 2, y * S - 2), 0, .42, (0, 255, 255), 1, cv2.LINE_AA)
else:
    j = json.loads((D / f"{cam}_{v}.json").read_text())
    for l in j["lanes"]: assert l["type"] in L.TYPES and l["dir"] in ("toward", "away", "both", "none") and len(l["left"]) > 1 and len(l["right"]) > 1, l
    im = L.draw(img, j["lanes"], S)
f = W / f"{cam}_{v}_{cmd}.png"; cv2.imwrite(str(f), im[:, :, ::-1]); print(f)
