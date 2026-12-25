"""Record public TfL traffic-camera clips. Restart it any time: it carries on from what is on disk.

data/cameras.json lists the cameras ({"id": ..., "name": ...}); it is re-read every round,
so cameras can be added or dropped while this runs. Only new clips are downloaded (ETag check).
Powered by TfL Open Data.
"""
import json, os, sys, time, threading, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLIPS = ROOT / "data/clips"
STATE = ROOT / "data/state/etags.json"
LOG = ROOT / "data/state/record.log"
BASE = "https://s3-eu-west-1.amazonaws.com/jamcams.tfl.gov.uk/"
ROUND_S = 75            # look at each camera about this often (clips change every few minutes)
MAX_GB = 40             # stop recording above this
lock = threading.Lock()


def log(msg):
    with lock, open(LOG, "a", encoding="utf8") as f:
        f.write(f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ} {msg}\n")


def fetch(cam, etags):
    short = cam["id"].replace("JamCams_", "")
    req = urllib.request.Request(BASE + short + ".mp4", headers={"User-Agent": "clip-recorder/1.0"})
    if etags.get(short):
        req.add_header("If-None-Match", etags[short])
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body, etag, lm = r.read(), r.headers["ETag"], r.headers["Last-Modified"]
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return 0, 0
        return -1, 0
    except Exception:
        return -1, 0
    t = parsedate_to_datetime(lm)
    p = CLIPS / short / f"{t:%Y%m%d}" / f"{t:%H%M%S}.mp4"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".part")
        tmp.write_bytes(body)
        os.replace(tmp, p)
    with lock:
        etags[short] = etag
    return 1, len(body)


def main():
    pid = ROOT / "data/state/record.pid"
    # one recorder at a time: a fresh heartbeat means another is running
    if pid.exists() and time.time() - pid.stat().st_mtime < 200 and "--force" not in sys.argv:
        print("already running"); return
    etags = json.loads(STATE.read_text()) if STATE.exists() else {}
    used = sum(f.stat().st_size for f in CLIPS.rglob("*.mp4"))
    log(f"start pid={os.getpid()} used={used/1e9:.2f}GB")
    from .tidy import tidy
    swept = 0
    with ThreadPoolExecutor(8) as ex:
        while True:
            t0 = time.time()
            if t0 - swept > 3600:
                swept = t0
                try: log(f"old clips removed: {tidy()}")
                except Exception as e: log(f"tidy error {e!r}")
            pid.write_text(str(os.getpid()))
            if (ROOT / "data/state/record.stop").exists():
                log("stop file found"); pid.unlink(); return
            try:
                cams = json.loads((ROOT / "data/cameras.json").read_text(encoding="utf8"))
                res = list(ex.map(lambda c: fetch(c, etags), [c for c in cams if c.get("record", True)]))
                n = sum(1 for a, _ in res if a == 1); bad = sum(1 for a, _ in res if a < 0)
                used += sum(b for _, b in res)
                tmp = STATE.with_suffix(".tmp"); tmp.write_text(json.dumps(etags)); os.replace(tmp, STATE)
                log(f"round cams={len(res)} new={n} failed={bad} used={used/1e9:.2f}GB")
                if used > MAX_GB * 1e9:
                    log("space limit reached"); pid.unlink(); return
            except Exception as e:
                log(f"error {e!r}")
            time.sleep(max(5, ROUND_S - (time.time() - t0)))


if __name__ == "__main__":
    main()
