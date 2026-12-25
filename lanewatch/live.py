"""The live page. Seattle cameras play continuously (stream.py). For London, the newest clip of every camera is checked as it comes out:
TfL publishes about 10 seconds of video per camera, about every 5 minutes. There is no continuous stream.
The page's server starts this in its own process when somebody opens the live page. It stops by itself when nobody has looked for a while.
Nothing here goes into the log. Only the newest clips are kept, in data/live, and they are deleted at the end.
"""
import json, os, subprocess, sys, threading, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "data/live"; WANT = DIR / "want.json"; STATE = DIR / "state.json"; ALIVE = DIR / "alive"; PORT = DIR / "port"
AWAY = 120              # stop when nobody has looked for this long
EVERY, SEEN = 60, 25    # seconds between checks for a new clip: every camera, and those on screen
MEMORY = 2200           # MB that must be free before the detector is loaded
job = None; door = threading.Lock()


def write(p, x):
    t = p.with_name(f"{p.name}.{os.getpid()}.{threading.get_ident()}.tmp"); t.write_text(json.dumps(x, separators=(",", ":")))
    for _ in range(20):
        try: return os.replace(t, p)
        except PermissionError: time.sleep(.02)          # Windows: somebody is reading it right now
    t.unlink(missing_ok=True)


def read(p, other):
    for _ in range(3):
        try: return json.loads(p.read_text())
        except FileNotFoundError: return other
        except (PermissionError, ValueError): time.sleep(.02)
    return other


def fresh(p, s):
    try: return time.time() - p.stat().st_mtime < s
    except OSError: return False


# ---------- used by the server
def look(see):
    """Somebody has the page open. see: the cameras on screen, they go first. Returns what is known so far."""
    global job
    with door:
        DIR.mkdir(parents=True, exist_ok=True); write(WANT, see)
        if not fresh(ALIVE, 20) and (job is None or job.poll() is not None):
            log = open(ROOT / "data/state/live.log", "w")
            job = subprocess.Popen([sys.executable, "-W", "ignore", "-m", "lanewatch.live"], cwd=ROOT, stdout=log, stderr=log, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)); log.close()
    return read(STATE, {}) if fresh(ALIVE, 20) else dict(note="Starting", cams={})


def stream(ask):
    """The newest pictures of the continuous cameras, from the live process. ask: camera:last number seen, ..."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{int(PORT.read_text())}/{ask}", timeout=12) as r: return r.read()
    except (OSError, ValueError): return "{}"


class Shared:
    """One detector for the streams and the clips. A clip gives way after every few pictures, so the streams don't stall."""
    def __init__(s, det): s.det = det; s.lock = threading.Lock()
    def __call__(s, frames, thr=.2):
        with s.lock: r = s.det(frames, thr)
        time.sleep(.002); return r


def boxes(r, lanes, H):
    """Vehicles on the road as (type, times, boxes) for drawing over the clip. Without lanes, every vehicle."""
    import cv2, numpy as np
    from . import lanes as L
    from .events import warp
    W, h = r.get("size", (352, 288)); T = []; road = cv2.dilate((L.raster(lanes, (h, W)) > 0).astype("uint8"), np.ones((5, 5))) if lanes else None
    for k in r.get("tracks", []):
        if k["score"] < .35: continue
        if road is not None:
            q = warp(np.array(k["box"]), H); x = np.clip((q[:, 0] + q[:, 2]) / 2, 0, W - 1).astype(int); y = np.clip(q[:, 3] - .15 * (q[:, 3] - q[:, 1]), 0, h - 1).astype(int)
            if road[y, x].mean() < .3: continue                       # not on the road
        n = max(1, len(k["t"]) // (900 if r.get("long") else 80)); T.append(dict(type=k["type"], t=k["t"][::n], box=k["box"][::n]))
    return T


# ---------- the process that fetches and checks
class Camera:
    """What is known about a camera's usual view: lanes, street size, empty road, and how to line up a new clip with it."""
    def __init__(s, cam):
        import cv2, numpy as np
        from . import store, view
        from .background import main_view
        from .ground import Ground
        s.cam = cam; s.v, C = main_view(cam); s.lanes, s.src = store.lanes_for(cam, s.v); d = ROOT / f"data/views/{cam}"; s.bg = cv2.imread(str(d / f"{s.v}.png")); s.h, s.w = s.bg.shape[:2]
        g = d / f"ground_{s.v}.json"; q = json.loads(g.read_text()) if g.exists() else None
        s.ground = Ground(q["f"], q["a"], q["h"], s.w, s.h, **{k: q[k] for k in ("roll", "err", "n", "scale_sd", "marks", "after", "marks_sd") if k in q}) if q else None
        to = json.loads((d / "main.json").read_text())["to"] if (d / "main.json").exists() else {}; to = {**to, s.v: [1, 0, 0, 0, 1, 0]}; s.refs = []
        for k, h in to.items():                       # the same view by day and by night
            p = cv2.imread(str(d / f"{k}.png")); z = d / f"{k}.npz"; I = [p[:, :, ::-1].copy()] if p is not None else []
            if z.exists(): a = np.load(z)["a"]; I += [a[i].copy() for i in sorted({0, len(a) // 2, len(a) - 1})]
            for i in I: p, f = view.features(i); s.refs.append((p, small(f), np.vstack([np.float64(h).reshape(2, 3), [0, 0, 1]])))
        s.hours = len(C) >= 10; f = DIR.parent / f"state/driven/{cam}_{s.v}.npz"
        if fresh(f, 7 * 86400): s.over = np.load(f)["a"]
        else: s.over = store.driven(cam, s.v, C, (s.h, s.w)); f.parent.mkdir(parents=True, exist_ok=True); np.savez_compressed(f, a=s.over)

    def fit(s, pic):
        """The step from this clip to the usual view, or None when the camera is turned or the picture is too dark to tell."""
        import numpy as np
        from . import view
        from .background import SAME
        p, f = view.features(pic); f = small(f); best = None
        for q, g, up in s.refs:
            r = view.align((p, f), (q, g))
            if r and r[2] < SAME and (best is None or r[1] > best[1]): best = (r[0], r[1], r[2], up)
            if best and best[1] > 150: break
        if not best: return None
        H = np.eye(3) if best[2] < .7 else best[0]; return [round(float(x), 5) for x in (best[3] @ H)[:2].ravel()]


def small(f):
    """Picture features as whole numbers: a quarter of the memory."""
    return None if f is None else f.round().clip(0, 255).astype("uint8")


def judged(k, H, track, med):
    """What stands in the road, by the rules of the log. One look can't show how long something stays, so the log's memory of the spot helps."""
    import numpy as np
    from . import events as E, store
    r = E.one(track, dict(H=H), k.lanes, k.ground, True); out = []
    if "stops" not in r: return out
    kind = {l["id"]: l["type"] for l in k.lanes}; guess = {l["id"] for l in k.lanes if l.get("by") in ("found", "traffic")}; d = store.db()
    old = [dict(e, box=json.loads(e["box"])) for e in d.execute("select lane,type,verdict,why,box,key from events where camera=?", (k.cam,))]; d.close(); foot = lambda b: np.array([(b[0] + b[2]) / 2, b[3]])
    for s in r["stops"]:
        v, why, f, w = s["verdict"], s["why"], s["facts"], s["box"][2] - s["box"][0]
        if v != "allowed" and store.paint(np.array(s["box"]), med, H, k.bg, k.over, k.hours and s["score"] < .6 and kind[s["lane"]] not in ("parking", "loading")): continue
        near = [e for e in old if e["lane"] == s["lane"] and np.hypot(*(foot(e["box"]) - foot(s["box"]))) < .5 * w]; same = [e for e in near if (e["type"] == "bus") == (s["type"] == "bus")]
        said = next((e for e in same if e["why"].startswith("you said")), None)
        if said: v, why = said["verdict"], said["why"]
        elif s["type"] == "bus" and v in ("unsure", "waiting") and any(e["verdict"] == "bus_stop" for e in same): v, why = "bus_stop", "buses often stop here"
        elif v == "allowed" and kind[s["lane"]] in ("parking", "loading") and (f["doubt"] or s["lane"] in guess): v, why = "regular", "it stands in what looks like a parking strip. Whether parking is allowed there isn't certain"
        elif v in ("blocking", "unsure") and any(e["verdict"] == "regular" for e in same): q = next(e for e in same if e["verdict"] == "regular"); v, why = "regular", "this looks like a bike lane, but that isn't certain" if q["why"].startswith("this looks like a bike") else "vehicles often stay at this spot. Parking may be allowed here"
        elif v == "blocking" and s["score"] < .45: v, why = "unsure", "hard to see, so it may not be a vehicle"
        elif v == "blocking" and kind[s["lane"]] in ("travel", "bus") and len({e["key"] for e in near}) >= 3: v, why = "unsure", "other vehicles stopped at this spot in other looks, so there may be a light"
        out.append(dict(a=s["a"], b=s["b"], type=s["type"], lane=s["lane"], lanes=s["lanes"], verdict=v, why=why, box=np.round(E.unwarp(s["box"], H), 1).tolist()))
    return out


def check(k, p, det):
    """One clip -> everything the page draws."""
    import cv2, numpy as np
    from . import clip, server
    r, med = clip.analyse(p, det); base = dict(status=r["status"], size=r.get("size", [k.w, k.h]), seconds=r.get("seconds", 0), tracks=[], stops=[], lanes=[], lined=False)
    if med is None: return base
    H = k.fit(med) if r["size"] == [k.w, k.h] else None
    if H is None: return {**base, "tracks": boxes(r, None, None)}
    t = p.with_suffix(".track.json"); med = med[:, :, ::-1].copy(); write(t, r); cv2.imwrite(str(p.with_suffix(".track.jpg")), med, [1, 92])
    try: S = judged(k, H, t, med)
    finally: t.unlink(missing_ok=True); p.with_suffix(".track.jpg").unlink(missing_ok=True)
    back = np.linalg.inv(np.vstack([np.float64(H).reshape(2, 3), [0, 0, 1]])); L = [dict(l) for l in k.lanes]; server.names(L); at = lambda e: (np.c_[np.float64(e), np.ones(len(e))] @ back.T)[:, :2].round(1).tolist()
    return {**base, "lined": True, "source": k.src, "stops": S, "tracks": boxes(r, k.lanes, H), "lanes": [dict(id=l["id"], type=l["type"], name=l["name"], points=at(l["left"]) + at(l["right"])[::-1]) for l in L]}


def fetch(cam, etag):
    """The newest clip if it is a new one: (etag, time it came out, video)."""
    from .record import BASE
    q = urllib.request.Request(BASE + cam + ".mp4", headers={"User-Agent": "clip-recorder/1.0", **({"If-None-Match": etag} if etag else {})})
    try:
        with urllib.request.urlopen(q, timeout=20) as r: return r.headers["ETag"], parsedate_to_datetime(r.headers["Last-Modified"]).timestamp(), r.read()
    except urllib.error.HTTPError as e: return None if e.code == 304 else e.code
    except Exception: return 0


def clean():
    """Only files that this module made."""
    for f in [*DIR.glob("0000*/*"), STATE, PORT, *DIR.glob("*.tmp")]:
        try: f.unlink(missing_ok=True)
        except OSError: pass
    for f in DIR.glob("0000*"):
        try: f.rmdir()
        except OSError: pass


def main():
    if fresh(ALIVE, 20): return print("already running")
    DIR.mkdir(parents=True, exist_ok=True); ALIVE.touch(); clean(); end = threading.Event()
    def beat():
        while not end.wait(4): ALIVE.touch()
    threading.Thread(target=beat, daemon=True).start()
    from . import light, store, stream as SV
    from .background import main_view
    from .clip import chosen
    d = store.db(); logged = {x[0] for x in d.execute("select distinct camera from looks")}; d.close()          # the same cameras as on the Streets page
    cams = [c for c in chosen("all") if c in logged and (ROOT / f"data/views/{c}/{main_view(c)[0]}.png").exists() and store.lanes_for(c)[0]]
    S = {}; tags = {}; asked = {}; busy = {}; todo = {}; old = []; known = {}; det = None; note = ""; said = None; light.keep()
    print(len(cams), "cameras", flush=True); hub = SV.Hub(PORT)
    def tell():
        nonlocal said
        x = dict(note=note, cams=S); y = json.dumps(x)
        if y != said: write(STATE, x); said = y
    try:
        with ThreadPoolExecutor(8) as ex:
            while fresh(WANT, AWAY):
                ask = read(WANT, []); hub.want(ask); see = [c for c in ask if c in cams]; now = time.time()
                for c in list(busy):                                  # downloads that are done
                    if not busy[c].done(): continue
                    r = busy.pop(c).result()
                    if not isinstance(r, tuple):
                        if r is not None and c not in S: S[c] = dict(status="missing")
                        continue
                    tag, t, body = r; tags[c] = tag; key = str(int(t)); p = DIR / c / f"{key}.mp4"; p.parent.mkdir(exist_ok=True); p.write_bytes(body)
                    if c in todo and todo[c][0] != key and S.get(c, {}).get("key") != todo[c][0]: todo[c][2].unlink(missing_ok=True)       # a newer clip came before this one was checked
                    elif c in todo and todo[c][0] != key: old.append((now, todo[c][2]))
                    todo[c] = (key, t, p)
                    if not S.get(c, {}).get("ready"): S[c] = dict(key=key, t=t, ready=False)              # nothing to show yet: play it before it is checked
                for c in see + cams:
                    if c not in busy and c not in todo and len(busy) < 16 and now - asked.get(c, 0) > (SEEN if c in see else EVERY): asked[c] = now; busy[c] = ex.submit(fetch, c, tags.get(c))
                for x in [x for x in old if now - x[0] > 90]:           # a page may still be playing the last one for a moment
                    try: x[1].unlink(missing_ok=True); x[1].with_suffix(".json").unlink(missing_ok=True); old.remove(x)
                    except OSError: pass
                if not todo and (det or not hub.S): tell(); time.sleep(.3); continue
                if det is None:
                    if light.free() < MEMORY: note = "Waiting for free memory"; tell(); time.sleep(5); continue
                    note = "Loading the detector"; tell()
                    from .detect import Detector
                    det = Detector(); note = ""; print("detector on", det.dev, flush=True); det = hub.det = Shared(det); continue
                c = next((c for c in see if c in todo), None) or min(todo, key=lambda c: (S.get(c, {}).get("ready", False), todo[c][1])); key, t, p = todo.pop(c); t0 = time.time()
                try:
                    if c not in known: known[c] = Camera(c)
                    r = check(known[c], p, det)
                except Exception as e: print("error", c, repr(e)[:300], flush=True); r = dict(status="corrupt", tracks=[], stops=[], lanes=[], lined=False)
                write(p.with_suffix(".json"), r); n = {}
                for s in r["stops"]: n[s["verdict"]] = n.get(s["verdict"], 0) + 1
                if S.get(c, {}).get("key", key) != key: old.append((time.time(), DIR / c / (S[c]["key"] + ".mp4")))
                S[c] = dict(key=key, t=t, ready=True, status=r["status"], lined=r["lined"], vehicles=len(r["tracks"]), stands=n); tell(); print(c, r["status"], r["lined"], n, f"{time.time() - t0:.1f}s, {time.time() - t:.0f}s after it came out, {len(todo)} waiting", flush=True)
    finally: hub.close(); end.set(); time.sleep(.1); clean(); ALIVE.unlink(missing_ok=True); print("nobody is looking, stopped", flush=True)


if __name__ == "__main__": main()
