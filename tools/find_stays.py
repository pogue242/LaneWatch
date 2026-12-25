"""Helps label a street by eye: lists everything that stands still for a while, from pixels alone. It uses no part of the system (no detector, no lanes, no rules), so labels made with it stay a fair test.
  python tools/find_stays.py VIDEO OUT [step=10] [start=0] [end=0] [min=20] [window=1800] [size=14]
One picture every `step` seconds. A spot counts as taken while it differs from the usual road (the median of the pictures around that time) and stays the same from picture to picture; it must also change suddenly at the start or the end, and be `size` wide (in a picture of 640). OUT/stays.json has the list, OUT/sheets/*.jpg shows each one before, during and after.
It can miss things: something that never leaves becomes "the usual road", and dark cars at night hardly differ from it. So also look at the pictures of each minute."""
import json, sys
from pathlib import Path
import av, cv2, numpy as np
K = dict(a.split("=") for a in sys.argv[3:]); W, H = 640, 360; step, t0, t1, least, win, size = (float(K.get(k, v)) for k, v in (("step", 10), ("start", 0), ("end", 0), ("min", 20), ("window", 1800), ("size", 14)))


def pictures(path):
    """One picture every `step` seconds; only whole pictures (keyframes) are decoded when they are frequent enough."""
    c = av.open(path); s = c.streams.video[0]; s.codec_context.thread_type = "AUTO"; key = []
    s.codec_context.skip_frame = "NONKEY"
    for f in c.decode(s):
        key.append(f.time)
        if len(key) > 5: break
    if len(key) < 3 or np.median(np.diff(key)) > step * 1.01: s.codec_context.skip_frame = "DEFAULT"
    c.close(); c = av.open(path); s = c.streams.video[0]; s.codec_context.thread_type = "AUTO"; s.codec_context.skip_frame = "NONKEY" if len(key) >= 3 and np.median(np.diff(key)) <= step * 1.01 else "DEFAULT"
    if t0: c.seek(int(t0 / s.time_base), stream=s)
    nxt = t0
    try:
        for f in c.decode(s):
            if f.time is None or f.time < nxt - .01: continue
            if t1 and f.time > t1: break
            nxt = f.time + step - .05; yield f.time, cv2.resize(f.to_ndarray(format="bgr24"), (W, H), interpolation=cv2.INTER_AREA)
    except av.error.FFmpegError as e: print("stopped reading:", e)


def main():
    out = Path(sys.argv[2]); (out / "sheets").mkdir(parents=True, exist_ok=True); T, P = [], []
    for t, im in pictures(sys.argv[1]): T.append(t); P.append(im)
    P = np.stack(P); n = len(T); half = max(3, int(win / step / 2)); print(n, "pictures", flush=True); G = [cv2.GaussianBlur(p, (5, 5), 0).astype("i2") for p in P]
    bg = {}; live = []; done = []
    for i in range(n):
        b = i // max(1, half // 3)
        if b not in bg: j = b * max(1, half // 3); a = P[max(0, j - half): j + half + 1]; bg = {b: cv2.GaussianBlur(np.median(a[:: max(1, len(a) // 60)], 0).astype("u1"), (5, 5), 0).astype("i2")}
        off = np.abs(G[i] - bg[b]).max(2) > 26; same = np.zeros((H, W), bool)
        for j in (i - 1, i + 1):
            if 0 <= j < n: same |= np.abs(G[i] - G[j]).max(2) < 16
        m = cv2.morphologyEx((off & same).astype("u1"), cv2.MORPH_CLOSE, np.ones((7, 7), "u1")); m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), "u1")); k, L, st, _ = cv2.connectedComponentsWithStats(m)
        B = [(x, y, x + w, y + h) for x, y, w, h, a in st[1:] if a >= 60 and w >= 8 and h >= 6]; used = set()
        for s in live:
            best = max(((iou(s["box"], q), j) for j, q in enumerate(B) if j not in used), default=(0, -1))
            if best[0] >= .45: used.add(best[1]); s["last"] = i; s["boxes"].append(B[best[1]]); s["box"] = tuple(np.median(s["boxes"][-9:], 0).tolist())
        keep = []
        for s in live: (keep if i - s["last"] <= 2 else done).append(s)
        live = keep + [dict(first=i, last=i, box=q, boxes=[q]) for j, q in enumerate(B) if j not in used]
    def sudden(s):
        """How much the spot changes when the thing arrives and when it leaves. Melting snow and moving shadows change slowly; a vehicle comes and goes at once."""
        x1, y1, x2, y2 = (int(round(v)) for v in np.median(s["boxes"], 0)); a, b = s["first"], s["last"]; d = lambda i, j: float(np.abs(G[i][y1:y2, x1:x2] - G[j][y1:y2, x1:x2]).max(2).mean()) if 0 <= i < n and 0 <= j < n else None
        return max((v for v in (d(a - 1, a + 1), d(a - 2, a + 1), d(b - 1, b + 1), d(b - 1, b + 2)) if v is not None), default=0)
    big = lambda s: (lambda b: b[2] - b[0] >= size and b[3] - b[1] >= size * .4)(np.median(s["boxes"], 0))
    done = sorted((s for s in done + live if T[s["last"]] - T[s["first"]] >= least - step - .1 and s["last"] > s["first"] and big(s) and sudden(s) >= 22), key=lambda s: s["first"]); R = []; rows = []
    for q, s in enumerate(done):
        x1, y1, x2, y2 = np.median(s["boxes"], 0); R.append(dict(n=q, start=round(T[s["first"]], 1), end=round(T[s["last"]], 1), box=[round(float(v) * 1.5) for v in (x1, y1, x2, y2)])); cx, cy = (x1 + x2) / 2, (y1 + y2) / 2; w = max(150, (x2 - x1) * 1.7); h = w * .6; a, b = int(np.clip(cx - w / 2, 0, max(0, W - w))), int(np.clip(cy - h / 2, 0, max(0, H - h))); row = []
        for i in (s["first"] - 1, s["first"], (s["first"] + s["last"]) // 2, s["last"], s["last"] + 1):
            z = P[int(np.clip(i, 0, n - 1))].copy(); cv2.rectangle(z, (int(x1), int(y1)), (int(x2), int(y2)), (0, 255, 255), 1); z = cv2.resize(z[b:b + int(h), a:a + int(w)], (250, 150)); t = T[int(np.clip(i, 0, n - 1))]; cv2.putText(z, f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{int(t % 60):02d}", (4, 145), 0, .45, (0, 255, 0), 1); row.append(z)
        cv2.putText(row[0], f"#{q} {R[-1]['end'] - R[-1]['start']:.0f}s", (4, 15), 0, .5, (0, 255, 255), 1); rows.append(np.hstack(row))
    for i in range(0, len(rows), 20):
        a = rows[i:i + 20]; a += [np.zeros_like(a[0])] * (len(a) % 2); cv2.imwrite(str(out / f"sheets/{i // 20:03d}.jpg"), np.vstack([np.hstack(a[j:j + 2]) for j in range(0, len(a), 2)]), [1, 85])
    (out / "stays.json").write_text(json.dumps(dict(video=sys.argv[1], step=step, seconds=[T[0], T[-1]], picture=[960, 540], stays=R), indent=0)); print(len(R), "stays, longest", sorted((round(r["end"] - r["start"]) for r in R), reverse=True)[:12])


def iou(a, b):
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1]); i = max(0, w) * max(0, h); return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i + 1e-9)


main()
