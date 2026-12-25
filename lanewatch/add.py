"""Add a camera of your own.
  python -m lanewatch.add "Main St at 5th" C:/videos/monday.mp4 --right        a video file
  python -m lanewatch.add "Main St at 5th" rtsp://...  --right                 a live stream: keeps watching until stopped
--left / --right: the side of the road people drive on. --start "2026-12-20 08:00" and --tz give a file its clock time.
"""
import argparse, json, os, re, shutil, sys, time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import cv2

ROOT = Path(__file__).resolve().parent.parent
OWN = ROOT / "data/own.json"


def entry(name): 
    L = json.loads(OWN.read_text(encoding="utf8")) if OWN.exists() else []; i = "own_" + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40]
    return L, i, next((x for x in L if x["id"] == i), None)


def save(i, **kw):
    """Update one camera in the list."""
    L = json.loads(OWN.read_text(encoding="utf8")) if OWN.exists() else []; e = next((x for x in L if x["id"] == i), None)
    if e is None: e = dict(id=i); L.append(e)
    e.update(kw); OWN.parent.mkdir(exist_ok=True); t = OWN.with_suffix(".tmp"); t.write_text(json.dumps(L, indent=1), encoding="utf8"); os.replace(t, OWN); return e


def lanes(i, drive):
    """Find the lanes and the size of the street, then judge everything."""
    from . import store, work
    work.setup(i)
    print(*store.rebuild(i), flush=True)


def stream(url, seconds, fps):
    """Pictures of a live stream for some seconds, timed by the clock."""
    import av
    c = av.open(url, timeout=20); t0 = time.time(); nxt = 0
    try:
        for f in c.decode(c.streams.video[0]):
            t = time.time() - t0
            if t > seconds: return
            if t >= nxt: nxt = max(nxt + 1 / fps, t + .5 / fps); yield t, f.to_ndarray(format="rgb24")
    finally: c.close()


def main():
    a = argparse.ArgumentParser(); a.add_argument("name"); a.add_argument("source"); a.add_argument("--right", action="store_true"); a.add_argument("--left", action="store_true"); a.add_argument("--start"); a.add_argument("--tz", default="America/New_York"); a.add_argument("--minutes", type=float, default=5); a = a.parse_args()
    from . import long as V, video
    from .detect import for_video
    _, i, _ = entry(a.name); live = "://" in a.source; drive = "left" if a.left else "right"; tz = ZoneInfo(a.tz); save(i, name=a.name, place="Yours", tz=a.tz, clock=bool(live or a.start), drive=drive, about="Continuous video.", state="Reading the video"); det = None
    try:
        if not live:
            p = Path(a.source)
            if not p.is_file(): raise SystemExit("There is no such file.")
            det = for_video(); t = datetime.fromisoformat(a.start).replace(tzinfo=tz).astimezone(timezone.utc) if a.start else None; key = t.strftime("%Y%m%d/%H%M%S") if t else "long/" + (re.sub(r"[^A-Za-z0-9_\-]", "_", p.stem) or "video"); r, bg = V.analyse(video.frames(p, V.FPS), det, ROOT / f"data/clips/{i}/{key}.mp4")
            if r is None: raise SystemExit("No pictures could be read from this file.")
            V.keep(i, key, r, bg); del det; save(i, state="Finding the lanes"); lanes(i, drive); save(i, state=None); return
        n = 0; det = for_video()
        while not (ROOT / f"data/state/{i}.stop").exists():
            key = datetime.now(timezone.utc).strftime("%Y%m%d/%H%M%S")
            try: r, bg = V.analyse(stream(a.source, a.minutes * 60 if n else 60, V.FPS), det, ROOT / f"data/clips/{i}/{key}.mp4")
            except Exception as e: save(i, state="Can't reach the stream, trying again"); print(repr(e)[:200], flush=True); time.sleep(20); continue
            if r: V.keep(i, key, r, bg); lanes(i, drive); save(i, state=None); n += 1
    except SystemExit as e: save(i, state=str(e)); raise


if __name__ == "__main__": main()
