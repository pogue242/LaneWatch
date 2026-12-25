"""Pictures for labeling events by eye. Uses only the video and the hand-drawn lanes, never the system's output. See labels/EVENTS.md"""
import json, sys
from pathlib import Path
import cv2, numpy as np
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R))
from lanewatch import lanes as L, video
kind, name, out = sys.argv[1:4]; out = Path(out); out.mkdir(parents=True, exist_ok=True)
def put(im, t, p=(8, 26), s=.7): cv2.putText(im, t, p, 0, s, (0, 0, 0), 5, cv2.LINE_AA); cv2.putText(im, t, p, 0, s, (255, 255, 80), 2, cv2.LINE_AA); return im
def save(n, im): cv2.imwrite(str(out / n), im[:, :, ::-1], [1, 88]); print(out / n)
if kind in ("first", "second", "v2"):          # the fresh cameras, with that labeler's own lanes; the clips are lined up with the lane picture, and boxes go in that picture
    v2 = R / "labels/v2/fresh"; ln = json.loads((v2 / f"lanes/{name}_0.json" if kind == "v2" else R / f"labels/fresh/{kind}/lanes/{name}_0.json").read_text(encoding="utf8"))["lanes"]; keys = json.loads(((v2 if kind == "v2" else R / "labels/fresh") / "looks.json").read_text())[name]["looks"]; C = json.loads((R / f"data/views/{name}/clips.json").read_text())
    bg = cv2.imread(str(R / f"labels/fresh/pictures/{name}.png"))[:, :, ::-1].copy(); save(f"{name}_lanes.jpg", L.draw(bg, ln, 3))
    for n in range(0, len(keys), 3):
        rows = []
        for k in keys[n:n + 3]:
            F = list(video.frames(R / f"data/clips/{name}/{k}.mp4", 4)); H = C[k].get("H"); I = [F[i] for i in np.linspace(0, len(F) - 1, 3).astype(int)]; q = lambda im: cv2.warpAffine(im, np.float32(H).reshape(2, 3), im.shape[1::-1]) if H else im
            rows.append(np.hstack([put(L.draw(q(im), ln, 2.2, 0, False), f"{k}  {t:.0f}s", (8, 70)) for t, im in I]))
        save(f"{name}_{n//3}.jpg", np.vstack(rows))
elif kind == "london":
    f = R / f"labels/heldout/{name}_0.json"; ln = json.loads((f if f.exists() else R / f"labels/lanes/{name}_0.json").read_text())["lanes"]; keys = json.loads((R / "labels/event_looks.json").read_text())[name]
    bg = cv2.imread(str(R / f"data/views/{name}/0.png"))[:, :, ::-1].copy(); save(f"{name}_lanes.jpg", L.draw(bg, ln, 3)); rows = []
    for k in keys:
        F = list(video.frames(R / f"data/clips/{name}/{k}.mp4", 4)); I = [F[i] for i in np.linspace(0, len(F) - 1, 3).astype(int)]
        rows.append(np.hstack([put(L.draw(im, ln, 2.2, 0, False), f"{k}  {t:.0f}s", (8, 70)) for t, im in I]))
    save(f"{name}_a.jpg", np.vstack(rows[:3])); save(f"{name}_b.jpg", np.vstack(rows[3:])) if rows[3:] else None
else:
    ln = json.loads((R / "labels/lanes_us/street_scene_0.json").read_text())["lanes"]; a, b, st = (float(x) for x in sys.argv[4:7]) if len(sys.argv) > 6 else (0, 1e9, 5.0); I = []; nxt = a; last = 0
    for t, im in video.frames(R / f"data/street_scene/{name}.mp4", 3 if st >= .5 else 10):
        last = t
        if t > b: break
        if t + 1e-6 >= nxt: nxt = t + st; I.append(put(L.draw(cv2.resize(im, (704, 396), interpolation=cv2.INTER_AREA), ln, 1, 0, not I), f"{t:.1f}s"))
    print("last picture at", round(last, 1), "s")
    for p in range(0, len(I), 9): g = I[p:p + 9]; g += [np.zeros_like(I[0])] * (-len(g) % 3); save(f"{name}_{a:.0f}_{p//9:02d}.jpg", np.vstack([np.hstack(g[i:i + 3]) for i in range(0, len(g), 3)]))
