"""Follow the vehicles again in stored videos after a change to the tracker: python tools/redo_long.py street_scene Test010 ..."""
import json, sys, time
from pathlib import Path
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R))
from lanewatch import long as V, video; from lanewatch.detect import for_video
det = for_video(); src = {p.stem: p for p in (R / "data/street_scene").glob("*.mp4")}
for n in sys.argv[2:]:
    o = R / f"data/tracks/{sys.argv[1]}/long/{n}.json"; r, bg = V.analyse(video.frames(src[n], V.FPS), det, R / f"data/clips/{sys.argv[1]}/long/{n}.mp4"); old = json.loads(o.read_text()); r["source"] = old["source"]; o.write_text(json.dumps(r, separators=(",", ":")))
