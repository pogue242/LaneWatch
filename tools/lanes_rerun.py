"""Find the lanes of New York streets again and show old and new side by side.  python tools/lanes_rerun.py <folder with the old lanes> <picture> camera ..."""
import json, os, sys
from collections import Counter
from pathlib import Path
os.environ.setdefault("LANE_DEVICE", "cpu"); R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R))
import cv2, numpy as np
from lanewatch import background, store, study, work

COLOR = dict(bike=(110, 170, 40), bus=(40, 130, 240), travel=(200, 170, 150), parking=(230, 110, 70), loading=(200, 80, 180), bus_stop=(40, 210, 240), crosswalk=(255, 255, 255), other=(150, 150, 150))

def ring(l): return np.array(l["points"] if "points" in l else l["left"] + l["right"][::-1], float)


def show(img, L, head):
    a = cv2.resize(img, (704, 480)); k = np.array([704 / img.shape[1], 480 / img.shape[0]]); b = a.copy()
    for l in L: cv2.fillPoly(b, [np.int32(ring(l) * k)], COLOR.get(l["type"], (150, 150, 150)))
    a = cv2.addWeighted(b, .3, a, .7, 0)
    for l in L: cv2.polylines(a, [np.int32(ring(l) * k)], True, COLOR.get(l["type"], (150, 150, 150)), 2, cv2.LINE_AA)
    n = Counter(l["type"] for l in L); cv2.rectangle(a, (0, 430), (704, 480), (25, 25, 25), -1); cv2.putText(a, head + ": " + (", ".join(f"{v} {k}" for k, v in n.items()) or "none"), (8, 462), cv2.FONT_HERSHEY_SIMPLEX, .55, (255, 255, 255), 1, cv2.LINE_AA); return a

if __name__ == "__main__":
    was, out, C = Path(sys.argv[1]), sys.argv[2], sys.argv[3:]; rows = []
    for c in C:
        v = background.main_view(c)[0]; f = f"{c}_{v}.json"; old = json.loads((was / f).read_text())["lanes"] if (was / f).exists() else []
        with study.alone(f"judge_{c}"), study.alone("lanes"): work.setup(c)
        p = R / "data/lanes/auto" / f; new = json.loads(p.read_text())["lanes"] if p.exists() else []; store.rebuild(c); (study.DIR / f"lanes_{c}.failed").unlink(missing_ok=True)
        print(c, "| old", dict(Counter(l["type"] for l in old)), "| new", dict(Counter(l["type"] for l in new)), flush=True)
        img = cv2.imread(str(R / f"data/views/{c}/{v}.png")); rows.append(np.hstack([show(img, old, "Before"), show(img, new, "Now")]))
    cv2.imwrite(out, np.vstack(rows))
