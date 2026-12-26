"""The whole way from a street picture to lanes, with the real models, on the processor. It once broke without any other test noticing.  python tests/test_lane_finder.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["CUDA_VISIBLE_DEVICES"] = ""; os.environ["LANE_DEVICE"] = "cpu"
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R))
import cv2
from lanewatch import lanenet, netlanes, study, work

bg = cv2.imread(str(R / "data/views/at_132/0.png"))[:, :, ::-1].copy()
ln, _ = netlanes.both(lanenet.get(), bg, None, "right", None, False, None)          # no saved hint, so the street model has to run
assert len(ln) >= 3 and any(l["type"] == "travel" for l in ln), [l["type"] for l in ln]
study.DIR = Path(tempfile.mkdtemp()); was = work.setup
def broken(cam): raise RuntimeError("made up")
work.setup = broken; f = study.DIR / "setup"; study.lanes_again("no_such_camera", 0, 5, f); assert (study.DIR / "lanes_no_such_camera.failed").exists() and not f.exists()          # a failure is noted and doesn't stop the judging
work.setup = lambda cam: None; study.lanes_again("no_such_camera", 0, 5, f); assert f.read_text() == "5" and not (study.DIR / "lanes_no_such_camera.failed").exists()
print("ok", [l["type"] for l in ln])
