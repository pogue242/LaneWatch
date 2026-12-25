"""Video is kept 14 days, and 30 days when a blockage or an open question hangs on it. After that only the log and one still per clip stay.
Video that the user saves in an analysis (own_s_) stays until they delete it. Clips labeled by eye (the looks.json lists in labels) the footage in the repository and the public research video stay. The recorder runs this once an hour."""
import json, sqlite3, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DAYS, EVENT_DAYS = 14, 30
SHARED = {"20261223", "20261224"}        # days of footage that belong to the repository


def old_clips(now=None):
    now = now or time.time(); C = ROOT / "data/clips"; f = ROOT / "labels/event_looks.json"
    stay = {f"{c}/{k}" for c, v in (json.loads(f.read_text()) if f.exists() else {}).items() for k in v}; ev = set()
    for n in ("fresh/looks.json", "v2/fresh/looks.json", "v2/trial/looks.json"):
        g = ROOT / "labels" / n
        if g.exists(): stay |= {f"{c}/{k}" for c, v in json.loads(g.read_text()).items() for k in (v["looks"] if isinstance(v, dict) else v)}
    if (ROOT / "data/lanewatch.db").exists():
        d = sqlite3.connect(f"file:{(ROOT / 'data/lanewatch.db').as_posix()}?mode=ro", uri=True, timeout=30); ev = {f"{a}/{b}" for a, b in d.execute("select camera,key from stops where verdict in ('blocking','unsure')")}; d.close()
    for p in C.glob("*/*/*.mp4"):
        r = f"{p.parts[-3]}/{p.parts[-2]}/{p.stem}"; age = (now - p.stat().st_mtime) / 86400
        if r in stay or p.parts[-2] in SHARED or p.parts[-3].startswith(("own_astoria", "own_s_")) or p.parts[-3] == "street_scene": continue
        if age > (EVENT_DAYS if r in ev else DAYS): yield p


def tidy():
    n = 0
    for p in list(old_clips()): p.unlink(missing_ok=True); n += 1
    return n


if __name__ == "__main__": print(tidy(), "old clips removed")
