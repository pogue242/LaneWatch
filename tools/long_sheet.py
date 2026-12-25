"""Pictures of what was logged as blocking in the New York video, to see by eye why an entry is right or wrong.
  python tools/long_sheet.py OUT_FOLDER       after tools/long_drawn.py
One row for each entry: 3 s before it began, a tenth of the way in, the middle, 3 s before the end, 3 s after. Red: the vehicle. Colors: the drawn lanes.
Green name: a labeled blockage lies there, too. White name: nothing labeled."""
import json, sqlite3, sys
from pathlib import Path
import av, cv2, numpy as np
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R))
from lanewatch.lanes import COLOR
O = R / "data/state/long_drawn"; CAM = dict(J="own_astoria_july", W="own_astoria_january"); K = 704 / 960; W, H = 300, 210


def labels(s):
    """(key, start, end, box) of every labeled stay, cut into the hours of the stored video."""
    for e in json.loads((R / f"labels/v2/long/events/{s}.json").read_text())["events"]:
        b = [v * K for v in e["box"]]
        if s == "J": yield "long/" + Path(e["file"]).stem.replace("-", "_"), e["start"], e["end"], b; continue
        for h in range(24):
            if e["start"] < h * 3600 + 3600 and e["end"] > h * 3600: yield f"long/20230114_{h:02d}00", e["start"] - h * 3600, e["end"] - h * 3600, b


def iou(a, b):
    i = max(min(a[2], b[2]) - max(a[0], b[0]), 0) * max(min(a[3], b[3]) - max(a[1], b[1]), 0); return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i + 1e-9)


def picture(c, v, t):
    t = min(max(t, 0), float(v.duration * v.time_base) - 1); t0 = v.start_time or 0; c.seek(int(t / v.time_base) + t0, stream=v)
    for x in c.decode(v):
        if (x.pts - t0) * v.time_base >= t - .06: return x.to_ndarray(format="bgr24")


def main(out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True); d = sqlite3.connect(O / "log.db"); d.row_factory = sqlite3.Row
    for s, cam in CAM.items():
        ln = json.loads((O / f"{cam}_0.json").read_text())["lanes"]; name = {l["id"]: l["type"] for l in ln}; T = list(labels(s)); rows = []
        for x in d.execute("select * from stops where camera=? and verdict='blocking' and b-a>=20 order by key, a", (cam,)):
            b = json.loads(x["raw"]); hit = any(k == x["key"] and p < x["b"] and q > x["a"] and iou(b, z) >= .4 for k, p, q, z in T); m = max(b[2] - b[0], (b[3] - b[1]) * W / H, 60) * 1.1; cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2; k = W / (2 * m); M = np.float32([[k, 0, W / 2 - k * cx], [0, k, H / 2 - k * cy]]); row = []
            with av.open(str(R / f"data/clips/{cam}/{x['key']}.mp4")) as c:
                v = c.streams.video[0]
                for t in (x["a"] - 3, x["a"] + .1 * (x["b"] - x["a"]), (x["a"] + x["b"]) / 2, x["b"] - 3, x["b"] + 3):
                    p = picture(c, v, t); p = np.zeros((H, W, 3), np.uint8) if p is None else cv2.warpAffine(p, M, (W, H), flags=cv2.INTER_CUBIC)
                    for l in ln:
                        for e in ("left", "right"): cv2.polylines(p, [np.int32(np.float32(l[e]) * k + M[:, 2])], False, COLOR[l["type"]][::-1], 1, cv2.LINE_AA)
                    if x["a"] <= t <= x["b"]: cv2.rectangle(p, tuple(int(q) for q in np.float32(b[:2]) * k + M[:, 2]), tuple(int(q) for q in np.float32(b[2:]) * k + M[:, 2]), (0, 0, 255), 1)
                    row.append(p)
            bar = np.zeros((20, 5 * W, 3), np.uint8); cv2.putText(bar, f"{s}{len(rows)} {x['key'][-9:]} {x['a']:.0f}-{x['b']:.0f}s {x['type']} main lane {name[x['lane']]} cover {x['cover']} conf {x['conf']}: {x['why']}", (4, 14), 0, .42, (90, 255, 90) if hit else (255, 255, 255), 1, cv2.LINE_AA); rows.append(np.vstack([bar, np.hstack(row)]))
        for i in range(0, len(rows), 6): cv2.imwrite(str(out / f"{s}_{i // 6}.jpg"), np.vstack(rows[i:i + 6]), [1, 88])
        print(s, len(rows), "entries", flush=True)


if __name__ == "__main__": main(sys.argv[1])
