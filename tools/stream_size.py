"""Learns the size of the street for the continuous cameras from the traffic that passes, so that a car's place on the road is known.
  python tools/stream_size.py [seconds] [new]        more traffic gives a better result, so run it by day. Only a few numbers are saved, no pictures.
new: only cameras that have no result yet.
"""
import json, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import av, cv2, numpy as np
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from lanewatch import ground, stream
from lanewatch.detect import Detector
from lanewatch.track import link, looks, summary


def watch(x, seconds):
    """Small pictures, 5 a second, packed in memory."""
    out = []
    try: record(x, seconds, out)
    except av.error.FFmpegError as e: print(x["name"], "stopped after", len(out), "pictures:", repr(e)[:80], flush=True)
    return out


def record(x, seconds, out):
    nxt = 0; k = av.open(x["url"], timeout=15); v = k.streams.video[0]; t0 = None; end = time.time() + seconds + 10
    for f in k.decode(v):
        t = float(f.pts * v.time_base); t0 = t if t0 is None else t0; t -= t0
        if t > seconds or time.time() > end: break
        if t < nxt: continue
        nxt = max(nxt + .2, t + .1); out.append((t, cv2.imencode(".jpg", f.reformat(width=stream.WIDE, height=round(stream.WIDE * f.height / f.width / 2) * 2, format="bgr24").to_ndarray(), [1, 85])[1]))
    k.close()


if __name__ == "__main__":
    S = [x for x in stream.listed() if "new" not in sys.argv or not (stream.DIR / f"{x['file']}.ground.json").exists()]; seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 90
    with ThreadPoolExecutor(8) as ex: F = list(ex.map(lambda x: watch(x, seconds), S))
    print("watched", [len(f) for f in F], flush=True); det = Detector()
    for x, f in zip(S, F):
        if len(f) < 20: continue
        D = []
        for i in range(0, len(f), 4):
            I = [cv2.imdecode(j, 1) for _, j in f[i:i + 4]]
            for (t, _), a, d in zip(f[i:i + 4], I, det([a[:, :, ::-1].copy() for a in I], .25)): D.append((t, d, looks(a, d)))
        H, W = I[0].shape[:2]; K = [summary(k, W, H, 5) for k in link(D)]; q = ground.samples([k for k in K if k["score"] > .4], W, H); lanes = json.loads((stream.DIR / f"{x['file']}.json").read_text())["lanes"]
        old = stream.DIR / f"{x['file']}.traffic.json"; q = np.concatenate([np.array(json.loads(old.read_text())).reshape(-1, 12) if old.exists() else np.zeros((0, 12)), q])[-3000:]; old.write_text(json.dumps(np.round(q, 2).tolist()))      # box sizes from earlier runs count, too
        g = ground.fit(q, W, H, lanes=lanes)
        if g: (stream.DIR / f"{x['file']}.ground.json").write_text(json.dumps(g.json()))
        print(x["name"], len(q), "sizes", g.json() if g else "not enough traffic yet", flush=True)
