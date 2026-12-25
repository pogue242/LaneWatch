"""Draw lanes by writing down lines. Neighbors share a line, so there are no gaps.
  python tools/draw_label.py grid OUT.jpg ID [ID ...]     the pictures with a ruler, to read off places
  python tools/draw_label.py put FILE.json                {ID: {"lines": {"a": [[x,y],...]}, "lanes": [[type, dir, left line, right line, type_from, [paint]]], "skip": [[[x,y],...]], "scale": 1, "notes": "", "usable": true}}
  python tools/draw_label.py show OUT.jpg ID [ID ...]     the pictures with the lanes that were drawn
skip: areas where nobody can tell (hidden by vehicles, too far); training ignores them, shown in pink. Points from near to far. Rules: labels/v2/LANES.md. Everything put this way is marked as drawn by an agent, and a label checked by a person is never replaced."""
import json, sys
from pathlib import Path
import cv2, numpy as np
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R))
from lanewatch import label, lanes as L


def grid(i):
    a = cv2.imread(str(label.picture(i))); h, w = a.shape[:2]; o = a.copy()
    for x in range(0, w, 40): cv2.line(o, (x, 0), (x, h), (0, 255, 255) if x % 200 == 0 else (255, 255, 255), 1)
    for y in range(0, h, 40): cv2.line(o, (0, y), (w, y), (0, 255, 255) if y % 200 == 0 else (255, 255, 255), 1)
    a = cv2.addWeighted(a, .72, o, .28, 0)
    for x in range(0, w, 80): text(a, str(x), (x + 2, 12)); text(a, str(x), (x + 2, h - 5))
    for y in range(80, h, 80): text(a, str(y), (1, y + 4)); text(a, str(y), (w - 32, y + 4))
    text(a, i, (w // 2 - 50, 28), .6); return a


def text(a, s, p, k=.42): cv2.putText(a, s, p, 0, k, (0, 0, 0), 3, cv2.LINE_AA); cv2.putText(a, s, p, 0, k, (0, 255, 255), 1, cv2.LINE_AA)


def show(i):
    a = cv2.imread(str(label.picture(i)))[:, :, ::-1].copy(); p = label.V3 / f"lanes/{i}_0.json"; j = json.loads(p.read_text(encoding="utf8")) if p.exists() else dict(lanes=[]); o = L.draw(a, j["lanes"], 1.0)[:, :, ::-1].copy(); [cv2.polylines(o, [np.int32(a)], True, (255, 0, 255), 2, cv2.LINE_AA) for a in j.get("skip", [])]; text(o, i + ("" if j.get("usable", True) else "  NOT USABLE"), (o.shape[1] // 2 - 50, 28), .6); return o


def sheet(F, out, wide):
    n = 1 if len(F) == 1 else 2; F = [cv2.resize(f, (wide, round(f.shape[0] * wide / f.shape[1])), interpolation=cv2.INTER_AREA) for f in F]; rows = []
    for k in range(0, len(F), n):
        r = F[k:k + n]; h = max(x.shape[0] for x in r); r = [np.vstack([x, np.zeros((h - x.shape[0], wide, 3), np.uint8)]) for x in r] + [np.zeros((h, wide, 3), np.uint8)] * (n - len(r)); rows.append(np.hstack(r))
    cv2.imwrite(out, np.vstack(rows), [1, 88])


def put(f):
    for i, x in json.loads(Path(f).read_text(encoding="utf8")).items():
        p = label.V3 / f"lanes/{i}_0.json"
        if p.exists() and json.loads(p.read_text(encoding="utf8")).get("by") == "person": print(i, "was checked by a person, left alone"); continue
        k = x.get("scale", 1); w, h = cv2.imread(str(label.picture(i))).shape[1::-1]; at = lambda A: [[min(w - 1, max(0, u * k)), min(h - 1, max(0, v * k))] for u, v in A]
        ln = []
        for ty, way, a, b, *more in x.get("lanes", []): ln.append(dict(type=ty, dir=way, left=at(x["lines"][a]), right=at(x["lines"][b]), type_from=more[0] if more else "guess", paint=more[1] if len(more) > 1 else []))
        try: label.save(i, dict(lanes=ln, usable=x.get("usable", True), skip=[at(a) for a in x.get("skip", [])], notes=x.get("notes", "")), by="agent"); print(i, len(ln), "lanes")
        except (ValueError, KeyError) as e: print(i, "NOT SAVED:", e)


if __name__ == "__main__":
    how, *a = sys.argv[1:]
    if how == "put": put(a[0])
    else: sheet([(grid if how == "grid" else show)(i) for i in a[1:]], a[0], 940)
