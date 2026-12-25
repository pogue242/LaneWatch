"""Find and follow the vehicles again in stored long videos, with another detector. Nothing in data/tracks changes. People are blurred in the stored videos, so bicycles are hardly seen here: take those from the first pass.
  python tools/redetect.py MODEL OUT CAMERA [part of a video name]
Raw detections go to data/state/OUT/CAMERA/long/*.npz, so a change to the tracker needs no graphics card, and the tracks to *.json beside them.
  python tools/redetect.py link OUT CAMERA           only follow again, from the stored detections"""
import json, os, sys, time
from pathlib import Path
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R))
import numpy as np
from lanewatch import long as V, video
from lanewatch.detect import nms
from lanewatch.track import link, looks, summary
KEYS = ("vt", "vd", "vk", "bt", "bd", "bk", "T")


def detect(f, det, out, limit=None):
    """Same steps as long.analyse, without making a new copy of the video."""
    buf, T = [], []; A = {k: [] for k in KEYS}; t0 = time.time()
    def flush():
        for (t, im), d in zip(buf, det([x[1] for x in buf], thr=.16)):
            v = d[(d[:, 5] < 5) & (d[:, 4] > .2)]; b = d[(d[:, 5] >= 5) & (d[:, 4] > .2)].copy(); b[:, 5] = 5; b[:, 6:] = 0; b[:, 11] = b[:, 4]; b = nms(b, .35); T.append(t)
            for n, q in (("v", v), ("b", b)): A[n + "t"].append(np.full(len(q), len(T) - 1, "i4")); A[n + "d"].append(q.astype("f4")); A[n + "k"].append(np.round(looks(im, q) * 127 / .5).clip(-127, 127).astype("i1"))
        buf.clear()
    for i, (t, im) in enumerate(video.frames(f, V.FPS)):
        if limit and t > limit: break
        H, W = im.shape[:2]
        if i % V.EVERY == 0: buf.append((t, im))
        if len(buf) == 8: flush()
    if buf: flush()
    out.parent.mkdir(parents=True, exist_ok=True); tmp = out.with_suffix(".part.npz")
    np.savez_compressed(tmp, T=np.array(T), size=[W, H], **{k: np.concatenate(v) for k, v in A.items() if k != "T"}); os.replace(tmp, out); print(f"{out.stem}: {T[-1]:.0f} s of video in {time.time() - t0:.0f} s", flush=True)


def follow(z, source=None):
    d = np.load(z); T = d["T"]; W, H = (int(v) for v in d["size"]); S = {}
    for n in "vb":
        c = np.searchsorted(d[n + "t"], np.arange(len(T) + 1)); D, K = d[n + "d"], d[n + "k"].astype("f4") * .5 / 127; S[n] = [(float(t), D[c[i]:c[i + 1]], K[c[i]:c[i + 1]]) for i, t in enumerate(T)]
    f = V.FPS / V.EVERY; r = dict(status="ok", size=[W, H], seconds=round(float(T[-1]), 2), frames=len(T), long=True, tracks=[summary(k, W, H, f) for k in link(S["v"])] + [{**summary(k, W, H, f), "id": 100000 + k.id, "stops": []} for k in V.cyclists(S["b"])])
    z.with_suffix(".json").write_text(json.dumps(r, separators=(",", ":"))); print(z.stem, len(r["tracks"]), "vehicles", flush=True)


def main(model, out, cam, part=""):
    O = R / "data/state" / out / cam / "long"
    if model != "link":
        from lanewatch.detect import Detector
        det = None
        for f in sorted((R / f"data/clips/{cam}/long").glob(f"*{part}*.mp4")):
            if (O / f"{f.stem}.npz").exists(): continue
            if det is None: det = Detector(model)
            detect(f, det, O / f"{f.stem}.npz", float(os.environ.get("LIMIT", 0)) or None); follow(O / f"{f.stem}.npz")
    else:
        for z in sorted(O.glob("*.npz")): follow(z)


if __name__ == "__main__": main(*sys.argv[1:])
