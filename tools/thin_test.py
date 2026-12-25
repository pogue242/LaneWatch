"""Do the rules still hold when a camera sends only a picture every few seconds? The labeled New York hours, thinned to one picture every 2 and every 16 seconds.
  python tools/thin_test.py detect        looks at the hours again, about 25 minutes
  TAG=_rf DETECTOR=Roboflow/rf-detr-large+ python tools/thin_test.py detect        another detector, kept apart
  python tools/thin_test.py score         the same check as tools/score_long.py for full video and both thinned ones
The labels have been used before for choosing rules, so this tells what thinning costs, not how good the system is on a new street."""
import json, os, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R)); O = R / ("data/state/thin" + os.environ.get("TAG", "")); CAM = dict(J="own_astoria_july", W="own_astoria_january"); STEPS = (2, 16)


def hours():
    for s, cam in CAM.items():
        for f, a, z in json.loads((R / f"labels/v2/long/events/{s}.json").read_text())["covered"]: yield cam, Path(f).stem.replace("-", "_") if s == "J" else f"20230114_{a // 3600:02d}00"


class Once:
    """Remembers what the detector said, so that the second round needs no detector."""
    def __init__(s, det): s.det, s.name, s.all, s.i = det, det.name, [], None
    def __call__(s, F, thr):
        if s.i is None: r = s.det(F, thr=thr); s.all += [[x, t] for x, t in zip(r, s.det.things(size=F[0].shape[:2]))]; s.n = len(r); return r
        s.now = s.all[s.i * s.skip:(s.i + len(F)) * s.skip:s.skip]; s.i += len(F); return [x[0] for x in s.now]
    def things(s, size):
        return [x[1] for x in (s.all[-s.n:] if s.i is None else s.now)]


def detect():
    from lanewatch import long as V, video
    from lanewatch.detect import for_video
    det = for_video(); tmp = O / "tmp"; tmp.mkdir(parents=True, exist_ok=True)
    for cam, h in hours():
        if (O / f"{STEPS[-1]}/{cam}/long/{h}.json").exists(): continue
        once = Once(det); src = R / f"data/clips/{cam}/long/{h}.mp4"
        for step in STEPS:
            once.i = None if step == STEPS[0] else 0; once.skip = step // STEPS[0]
            r, _ = V.analyse(video.frames(src, 1 / STEPS[0]) if step == STEPS[0] else ((t, f) for i, (t, f) in enumerate(video.frames(tmp / f"{STEPS[0]}.mp4", 10)) if i % once.skip == 0), once, tmp / f"{step}.mp4", 1 / step, 1)
            o = O / f"{step}/{cam}/long/{h}.json"; o.parent.mkdir(parents=True, exist_ok=True); shutil.copy(R / f"data/tracks/{cam}/long/{h}.jpg", o.with_suffix(".jpg")); t = o.with_suffix(".part"); t.write_text(json.dumps(r, separators=(",", ":"))); os.replace(t, o)


def score(step):
    env = dict(os.environ, LANE_DB=str(O / f"{step}.db"), **({"TRACKS_FROM": f"{O.relative_to(R).as_posix()}/{step}"} if step else {})); (O / f"{step}.db").unlink(missing_ok=True); out = ""
    for a in (["-W", "ignore", "-m", "lanewatch.store", ",".join(CAM.values())], ["-W", "ignore", "tools/score_long.py"]): p = subprocess.run([sys.executable, *a], cwd=R, env=env, capture_output=True, text=True); out += p.stdout + ("" if not p.returncode else p.stderr[-800:])
    return f"\n===== {'one picture every ' + str(step) + ' s' if step else 'full video'}\n{out}"


if __name__ == "__main__":
    if sys.argv[1] == "detect": detect()
    else:
        with ThreadPoolExecutor(3) as ex: [print(x, flush=True) for x in ex.map(score, STEPS if os.environ.get("TAG") else (0, *STEPS))]
