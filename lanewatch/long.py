"""Ordinary continuous video, from a file or a live stream: read it as it comes (never all in memory), follow the vehicles,
and keep a small copy with people blurred for checking.
  python -m lanewatch.long <camera id> <video> [<video> ...]
"""
import json, os, sys, time
from fractions import Fraction
from pathlib import Path
import av, cv2, numpy as np
from . import video, view
from .detect import nms
from .track import link, looks, summary
from . import things

ROOT = Path(__file__).resolve().parent.parent
WIDTH, FPS, EVERY = 704, 10, 2          # the copy has 10 pictures a second, every second one is analyzed


class Copy:
    """Small copy of the video. A person is blurred out using the detections before and after the picture."""
    def __init__(s, path, w, h):
        path.parent.mkdir(parents=True, exist_ok=True); s.path, s.tmp = path, path.with_suffix(".part.mp4"); s.c = av.open(str(s.tmp), "w", options=dict(movflags="+faststart")); s.v = s.c.add_stream("h264", rate=FPS); s.v.width, s.v.height, s.v.pix_fmt = w // 2 * 2, h // 2 * 2, "yuv420p"; s.v.options = dict(crf="25", preset="veryfast"); s.v.thread_count = 2; s.v.codec_context.time_base = Fraction(1, 1000); s.last = -1
    def add(s, t, im, people):
        im = im.copy(); h, w = im.shape[:2]
        for x1, y1, x2, y2 in people:
            px, py = .25 * (x2 - x1) + 2, .12 * (y2 - y1) + 2; a, b, c, d = int(max(x1 - px, 0)), int(max(y1 - py, 0)), int(min(x2 + px, w)), int(min(y2 + py, h))
            if c - a > 2 and d - b > 2: k = im[b:d, a:c]; im[b:d, a:c] = cv2.GaussianBlur(cv2.resize(cv2.resize(k, (max(1, (c - a) // 9), max(1, (d - b) // 9)), interpolation=cv2.INTER_AREA), (c - a, d - b), interpolation=cv2.INTER_LINEAR), (0, 0), 2)
        f = av.VideoFrame.from_ndarray(np.ascontiguousarray(im[: s.v.height, : s.v.width]), format="rgb24"); n = max(int(round(t * 1000)), s.last + 1); s.last = n; f.pts, f.time_base = n, Fraction(1, 1000)
        for p in s.v.encode(f): s.c.mux(p)
    def close(s):
        for p in s.v.encode(): s.c.mux(p)
        s.c.close(); os.replace(s.tmp, s.path)


def cyclists(P, lost=.9):
    """Bicycles, found through the person and the bike together. Only what moves faster than a walk is kept, so people on foot leave no record."""
    out = []
    for k in link(P, hi=.3, lost=lost):
        T, B = np.array(k.t), np.array(k.box); mid = (B[:, :2] + B[:, 2:]) / 2; size = np.median(np.maximum(B[:, 2] - B[:, 0], B[:, 3] - B[:, 1])); go = np.hypot(*(mid[-1] - mid[0])); span = T[-1] - T[0]
        if span >= .7 and go > 2.5 * size and go / span > 1.7 * size and go > .85 * np.hypot(*np.diff(mid, axis=0).T).sum(): out.append(k)
    return out


def holes(T, step):
    """Stretches without a new picture, as [from, to]. A camera that sends a picture every few seconds has none as long as it keeps to that."""
    return [[round(a, 1), round(b, 1)] for a, b in zip(T, T[1:]) if b - a > max(3.0, 3 * step)]


def analyse(frames, det, copy, fps=FPS, every=EVERY):
    """frames: (seconds, RGB) at about fps. Returns the record and the usual look of the road.
    fps below 1: a camera that sends single pictures. Then every picture counts, and a vehicle is still the same one if it is back in the next pictures."""
    step = every / fps; slow = fps < 1; lost = max(1.6, 2.6 * step)
    D, T, bg, buf, P, t0 = [], [], [], [], [], time.time(); dt = -9; out = None; H = W = 0; men0 = np.zeros((0, 4)); done = False
    seen, tl = [], -9
    def flush():
        nonlocal men0, tl
        a = [x for x in buf if x[2]]; R = det([x[1] for x in a], thr=.16) if a else []; men = {}
        if a and a[-1][0] - tl >= things.EVERY - .5: tl = a[-1][0]; seen.append((tl, det.things(size=(H, W))[-1]))          # cones, bins and the like: from the same look, so it costs nothing
        for (t, im, _), d in zip(a, R):
            m = d[(d[:, 5] == 6)][:, :4]; men[t] = m; v = d[(d[:, 5] < 5) & (d[:, 4] > .2)]; b = d[(d[:, 5] >= 5) & (d[:, 4] > .2)].copy(); b[:, 5] = 5; b[:, 6:] = 0; b[:, 11] = b[:, 4]; b = nms(b, .35); P.append((t, b, looks(im, b))); T.append(t); D.append((t, v, looks(im, v)))
        keys = sorted(men)
        for t, im, _ in buf:
            near = [men[k] for k in keys if abs(k - t) < .45]; out.add(t, im, np.concatenate([men0] * (not slow and t - (keys[0] if keys else t) < .45) + near) if near else men0)
        if keys: men0 = men[keys[-1]]
        buf.clear()
    for i, (t, f) in enumerate(frames):
        h, w = f.shape[:2]; im = cv2.resize(f, (WIDTH, round(h * WIDTH / w) // 2 * 2), interpolation=cv2.INTER_AREA) if w > WIDTH else f
        H, W = im.shape[:2]; out = out or Copy(copy, W, H); buf.append((t, im, i % every == 0))
        if t - dt >= 2: bg.append(im); dt = t
        if len(bg) > 160: bg = bg[::2]
        if len(buf) == 4 * every: flush()
    if out is None: return None, None
    if buf: flush()
    out.close()
    r = dict(status="ok", size=[W, H], seconds=round(T[-1], 2), frames=len(T), long=True, tracks=[summary(k, W, H, 1 / step) for k in link(D, lost=lost)] + ([] if slow else [{**summary(k, W, H, 1 / step), "id": 100000 + k.id, "stops": []} for k in cyclists(P)]), things=things.settle(seen, max(things.EVERY, step)))
    r.update(gaps=holes(T, step), step=round(step, 3), model=getattr(det, "name", ""))
    print(copy.name, f"{T[-1]:.0f}s of video in {time.time()-t0:.0f}s, {len(r['tracks'])} vehicles", flush=True)
    return r, np.median(np.stack(bg), 0).astype(np.uint8)


def place(cam, bg, C):
    """Which of the camera's known views is this, and how does it line up? Returns the entry for clips.json, the number of the view and its picture.
    The first view is number 0. More are added only when the user says that a new view is to be used (study.adopt)."""
    vd = ROOT / "data/views" / cam; F = view.features(bg); best = None; far = 60 * bg.shape[1] / 352
    for v in range(len(json.loads((vd / "views.json").read_text()))):
        p = cv2.imread(str(vd / f"{v}.png"))
        if p is None: continue
        ref = p[:, :, ::-1]; a = view.align(F, view.features(ref)); same = ref.shape == bg.shape and np.abs(ref.astype(int) - bg).mean() < 12; ok = a and a[2] < far; H = a[0] if ok else np.eye(3)
        if not ok and not same:          # by night the first picture may be too different, but the last ones that fitted may not be
            for q, c in [x for x in C.items() if x[1].get("view") == v][-3:]:
                p = cv2.imread(str(ROOT / f"data/tracks/{cam}/{q}.jpg")); b = view.align(F, view.features(p[:, :, ::-1])) if p is not None else None
                if b and b[2] < far: ok = a = b; H = np.vstack([np.float64(c["H"]).reshape(2, 3), [0, 0, 1]]) @ b[0]; break
        e = dict(status="ok", view=v if ok or same else None, H=[round(float(x), 5) for x in H[:2].ravel()], shift=round(float(a[2]), 1) if a else None)
        if best is None or e["view"] is not None and (best[0]["view"] is None or (a[1] if a else 0) > best[3]): best = (e, v, ref, a[1] if a else 0)
    return best[:3]


def keep(cam, key, r, bg):
    """Store the record and line the picture up with the camera's usual view."""
    vd = ROOT / "data/views" / cam; vd.mkdir(parents=True, exist_ok=True); f = vd / "clips.json"; C = json.loads(f.read_text()) if f.exists() else {}; o = ROOT / "data/tracks" / cam / (key + ".json"); o.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(o.with_suffix(".jpg")), bg[:, :, ::-1], [1, 95])
    if not (vd / "0.png").exists(): cv2.imwrite(str(vd / "0.png"), bg[:, :, ::-1]); (vd / "views.json").write_text(json.dumps([dict(first=key, looks=1)]))
    C[key], v, ref = place(cam, bg, C)
    S = [cv2.warpAffine(x, np.float32(c["H"]).reshape(2, 3), x.shape[1::-1], borderMode=cv2.BORDER_REPLICATE) for q, c in list(C.items())[-40:] if c.get("view") == v and (x := cv2.imread(str(ROOT / f"data/tracks/{cam}/{q}.jpg"))) is not None and x.shape == ref.shape]
    if len(S) >= 3 and C[key]["view"] is not None: cv2.imwrite(str(vd / f"{v}.png"), np.median(np.stack(S), 0).astype(np.uint8))          # the road without what stood there only once
    o.write_text(json.dumps(r, separators=(",", ":"))); f.write_text(json.dumps(C)); print(key, C[key], flush=True)


def main(cam, files, det=None):
    from .detect import for_video
    for f in files:
        f = Path(f); key = "long/" + "".join(c if c.isalnum() or c in "-_" else "_" for c in f.stem)
        if (ROOT / "data/tracks" / cam / (key + ".json")).exists(): continue
        det = det or for_video(); r, bg = analyse(video.frames(f, FPS), det, ROOT / f"data/clips/{cam}/{key}.mp4")
        if r: r["source"] = f.name; keep(cam, key, r, bg)
    return det


if __name__ == "__main__": main(sys.argv[1], sys.argv[2:])
