"""Turn clips into track files: data/tracks/<camera>/<date>/<time>.json and one median still per clip."""
import json, os, sys, time
from pathlib import Path
import cv2, numpy as np
from . import video, view
from .track import link, looks, summary

ROOT = Path(__file__).resolve().parent.parent
FPS = 6


def analyse(path, det):
    F = list(video.frames(path, FPS))
    if len(F) < 12: return dict(status="corrupt", why="too short"), None
    bad = [view.broken(f) for _, f in F]; F = [x for x, b in zip(F, bad) if not b]
    if len(F) < 12: return dict(status="corrupt", why="broken pictures"), None
    T, I = [t for t, _ in F], [f for _, f in F]
    st, q = view.quality(I); h, w = I[0].shape[:2]
    r = dict(status=st, quality=q, size=[w, h], seconds=round(T[-1], 2), frames=len(F), broken=sum(bad))
    if st in ("offline", "corrupt", "frozen"): return r, None
    S = view.shake(I); r["shake"] = round(float(np.abs(S).max()), 1)
    D = []
    for i in range(0, len(I), 4): D += det(I[i:i + 4])
    for d, s in zip(D, S):
        if len(d): d[:, :4] -= np.tile(s, 2)
    r["tracks"] = [summary(k, w, h) for k in link(list(zip(T, D, [looks(f, d) for f, d in zip(I, D)])))]
    r["people"] = round(float(np.mean([(d[:, 5] == 6).sum() if len(d) else 0 for d in D])), 1)
    med = np.median(np.stack(I[:: max(1, len(I) // 15)]), 0).astype(np.uint8)
    return r, med


def out_path(p):
    p = Path(p); return ROOT / "data/tracks" / p.parts[-3] / p.parts[-2] / (p.stem + ".json")


def chosen(which):
    c = json.loads((ROOT / "data/cameras.json").read_text(encoding="utf8"))
    return [x["id"][8:] for x in c if which == "all" or x.get(which) or x.get("set") == which]


def main(cams=None, follow=False, limit=None, only=None):
    from .detect import Detector
    det = None; n = 0
    while True:
        todo = [p for p in (ROOT / "data/clips").rglob("*.mp4") if (not cams or p.parts[-3] in cams) and not out_path(p).exists() and (not only or f"{p.parts[-3]}/{p.parts[-2]}/{p.stem}" in only)]
        todo.sort(key=lambda p: (p.parts[-2], p.stem))
        if isinstance(only, list): rank = {k: i for i, k in enumerate(only)}; todo.sort(key=lambda p: rank[f"{p.parts[-3]}/{p.parts[-2]}/{p.stem}"])
        for p in todo[: limit or None]:
            det = det or Detector(); t = time.time(); o = out_path(p); o.parent.mkdir(parents=True, exist_ok=True)
            try: r, med = analyse(p, det)
            except Exception as e: r, med = dict(status="corrupt", why=repr(e)[:200]), None
            if med is not None: cv2.imwrite(str(o.with_suffix(".jpg")), med[:, :, ::-1], [1, 92])
            tmp = o.with_suffix(".tmp"); tmp.write_text(json.dumps(r, separators=(",", ":"))); os.replace(tmp, o); n += 1
            if n % 25 == 1: print(f"{len(todo)} waiting, {n} done, {time.time()-t:.2f}s for {p.parts[-3]} {p.stem} {r['status']} {len(r.get('tracks', []))}", flush=True)
        if not follow: return
        time.sleep(20)


if __name__ == "__main__":
    if sys.argv[1] == "list": main(only=Path(sys.argv[2]).read_text().split()); sys.exit()
    a = [x for x in sys.argv[1:] if not x.startswith("-")]
    main((chosen(a[0]) if a[0][0].isalpha() else a[0].split(",")) if a else None, "--follow" in sys.argv)
