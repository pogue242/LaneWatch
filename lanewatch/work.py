"""Keeps the log up to date: takes new clips as the recorder saves them, finds the vehicles, lines the picture up and judges the camera again.
  python -m lanewatch.work setup <cameras>        find lanes and street size again
  python -m lanewatch.work [core | heldout | build | all | camera,camera,...]
Newest clips come first, so the page stays current even when there is a backlog. Stop with Ctrl+C or by creating data/state/work.stop
"""
import json, os, subprocess, sys, time
from pathlib import Path
import cv2
from . import background, clip, ground, store

ROOT = Path(__file__).resolve().parent.parent


def setup(cam, net=None):
    """From the traffic seen so far: size of the street, then its lanes, then the size again with the lanes' help. Lanes fixed by hand stay."""
    from . import lanenet, netlanes, paths
    v, C = background.main_view(cam); n = sum((ROOT / f"data/tracks/{cam}/{k}.json").exists() for k in C); pic = ROOT / f"data/views/{cam}/{v}.png"
    if not pic.exists(): return
    ground.for_view(cam); f = ROOT / "data/own.json"; own = next((x for x in json.loads(f.read_text(encoding="utf8")) if x["id"] == cam), None) if f.exists() else None; bg = cv2.imread(str(pic))[:, :, ::-1].copy(); net = net or lanenet.get(); ln, _ = netlanes.both(net, bg, netlanes.ground_of(cam, v, bg.shape), own["drive"] if own else "left", store.driven(cam, v, C, bg.shape[:2]), cam[:2] == "00", netlanes.saved(cam, v)); ln = netlanes.refine(ln, cam, bg.shape[:2]); ln = netlanes.curb(paths.add(cam, v, C, bg, netlanes.ground_of(cam, v, bg.shape), ln), cam, bg.shape[:2])
    o = ROOT / "data/lanes/auto"; o.mkdir(parents=True, exist_ok=True); (o / f"{cam}_{v}.json").write_text(json.dumps(dict(lanes=ln, clips=n))); ground.for_view(cam)


def ready(cam):
    """Set up a camera once there is some traffic, and again when there is much more."""
    v, C = background.main_view(cam); f = ROOT / f"data/state/setup/{cam}_{v}"; n = sum((ROOT / f"data/tracks/{cam}/{k}.json").exists() for k in C); had = int(f.read_text()) if f.exists() else 0
    if n < max(4, 2.5 * had): return
    if had >= 20: return            # lanes stay as they are from here on: a change in how a street is used must not turn into a change of its lanes
    if (ROOT / f"data/lanes/fixed/{cam}_{v}.json").exists(): ground.for_view(cam)
    else: os.environ.setdefault("LANE_DEVICE", "cpu"); setup(cam)
    f.parent.mkdir(parents=True, exist_ok=True); f.write_text(str(n))


def judge(cams):
    """Line up the new clips of these cameras and judge them again."""
    for c in cams:
        try: background.build(c, True); ready(c); print(*store.rebuild(c), flush=True)
        except Exception as e: print("error", c, repr(e)[:200], flush=True)


def order(todo):
    """The newest clip of every camera first, then clips spread evenly over the day, so every hour is covered early."""
    per = {}; out = []
    for p in sorted(todo, key=lambda p: (p.parts[-2], p.stem), reverse=True): per.setdefault(p.parts[-3], []).append(p)
    for q in per.values():
        n = len(q); rank = [(0, 0)] + sorted((int(f"{i:012b}"[::-1], 2), i) for i in range(1, n))
        out += [(k, q[i]) for k, (_, i) in enumerate(rank)]
    return [p for _, p in sorted(out, key=lambda x: x[0])]


def main(which="core"):
    cams = sorted({c for w in which.split(",") for c in (clip.chosen(w) if w.isalpha() else [w])}); det = None; stop = ROOT / "data/state/work.stop"; touched, job, last, n = set(), None, time.time(), 0; log = open(ROOT / "data/state/judge.log", "a")
    while not stop.exists():
        todo = order([p for c in cams for p in (ROOT / "data/clips" / c).rglob("*.mp4") if not clip.out_path(p).exists()])
        for p in todo[:120]:
            if stop.exists(): break
            if det is None:
                from .detect import Detector
                det = Detector()
            o = clip.out_path(p); o.parent.mkdir(parents=True, exist_ok=True)
            try: r, med = clip.analyse(p, det)
            except Exception as e: r, med = dict(status="corrupt", why=repr(e)[:200]), None
            if med is not None: cv2.imwrite(str(o.with_suffix(".jpg")), med[:, :, ::-1], [1, 92])
            t = o.with_suffix(".tmp"); t.write_text(json.dumps(r, separators=(",", ":"))); os.replace(t, o); touched.add(p.parts[-3]); n += 1
        if todo: print(time.strftime("%H:%M:%S"), f"{len(todo)} were waiting, {n} done", flush=True)
        # judging runs beside the detector, one job at a time, a few cameras per job
        if touched and (job is None or job.poll() is not None) and (time.time() - last > 240 or not todo):
            c = sorted(touched); touched = set(); last = time.time(); job = subprocess.Popen([sys.executable, "-W", "ignore", "-m", "lanewatch.work", "judge", ",".join(c)], cwd=ROOT, stdout=log, stderr=log)
        if not todo: time.sleep(15)
    stop.unlink()


if __name__ == "__main__":
    from .light import keep; keep()
    if sys.argv[1:2] == ["setup"]:
        from . import lanenet
        net = lanenet.get()
        for c in clip.chosen(sys.argv[2]) if sys.argv[2].isalpha() else sys.argv[2].split(","): setup(c, net); print(*store.rebuild(c), flush=True)
    elif sys.argv[1:2] == ["judge"]: judge(sys.argv[2].split(","))
    else: main(*sys.argv[1:2])
