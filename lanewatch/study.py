"""Analyze a street from start to end: read a video file, a live stream or a camera that sends single pictures, judge it as it comes, and keep what the user wants.

  python -m lanewatch.study run <number>       started by the page, in its own process
  python -m lanewatch.study judge <street>     judge what is there, then drop video that isn't to be kept
  python -m lanewatch.study redo <street>      find the vehicles again in the saved video, so that both sides of a comparison used the same detector

The recording is worked on in pieces of a few minutes. A piece ends early when the user stops, when saving video is switched on or off, when the camera is turned,
and when no picture came for a minute. So each piece is either saved or not, and shows one view.
Results only: the video of a piece exists until the piece is judged, then it is deleted. One picture of the road without traffic stays for each piece, to line the lanes up.
"""
import collections, contextlib, hashlib, json, os, re, shutil, subprocess, sys, threading, time, urllib.error, urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "data/state/study"; STREETS = ROOT / "data/streets.json"; LIMIT = ROOT / "data/state/video_limit.json"
FIRST, PIECE = 60, 300              # seconds: a short first piece, so that lanes and first results show up soon
SILENT = 60                         # no picture for this long ends a piece
FREE = 10 * 2**30                   # this much of the disk always stays free
MOST = 2                            # analyses at the same time: each one holds a detector on the graphics card. A camera that sends single pictures is half the work
STILLS = ROOT / "data/streams/stills.json"          # public cameras that send single pictures
WORKING = ("starting", "running", "stopping")


# ---------- streets of the user's own
def streets(): return json.loads(STREETS.read_text(encoding="utf8")) if STREETS.exists() else []


def memory():
    """Free memory in GB, or None when it can't be told."""
    if os.name != "nt": return None
    import ctypes
    class M(ctypes.Structure): _fields_ = [("n", ctypes.c_ulong), ("load", ctypes.c_ulong), *[(x, ctypes.c_ulonglong) for x in ("all", "free", "a", "b", "c", "d", "e")]]
    m = M(); m.n = ctypes.sizeof(m); return m.free / 2**30 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) else None


def room(L, kind):
    if (g := memory()) is not None and g < 6: raise ValueError(f"This computer has only {g:.0f} GB of memory free, and an analysis needs 6. Close a program or stop another analysis first.")
    if sum(.5 if x["kind"] == "stills" else 1 for x in L if x["state"] in WORKING) + (.5 if kind == "stills" else 1) > MOST: raise ValueError(f"Too much is running already. This computer manages {MOST} videos or {2 * MOST} picture cameras at a time. Stop one first.")


def stills(): return json.loads(STILLS.read_text(encoding="utf8")) if STILLS.exists() else []


def street(cam): return next((x for x in streets() if x["id"] == cam), None)


def put(p, x):
    p.parent.mkdir(parents=True, exist_ok=True); t = p.with_name(f"{p.name}.{os.getpid()}.{threading.get_ident()}.tmp"); t.write_text(json.dumps(x, indent=1), encoding="utf8")
    for _ in range(40):
        try: return os.replace(t, p)
        except PermissionError: time.sleep(.03)          # Windows: somebody is reading it right now
    t.unlink(missing_ok=True)


def save_street(cam, **kw):
    L = streets(); e = next((x for x in L if x["id"] == cam), None)
    if e is None: e = dict(id=cam); L.append(e)
    e.update(kw); put(STREETS, L); return e


# ---------- used by the server
def space():
    """Bytes of saved video, the limit the user set, and what is left before saving has to stop."""
    from . import store
    d = store.db(); used = d.execute("select coalesce(sum(bytes),0) from pieces where video=1").fetchone()[0]; d.close()
    lim = (json.loads(LIMIT.read_text())["gb"] if LIMIT.exists() else 5) * 2**30; return dict(used=used, limit=lim, left=max(0, min(lim - used, shutil.disk_usage(ROOT).free - FREE)))


def kind_of(src):
    if not re.match(r"^(rtsps?|https?)://", src): return "file"
    return "stills" if re.search(r"\.(jpe?g|png)($|\?)", src, re.I) else "stream"


def seconds_of(path):
    import av
    with av.open(str(path)) as c:
        if not c.streams.video: raise ValueError("There is no video in this file.")
        return float(c.duration or 0) / 1e6


def positive(x, name, most):
    if x in (None, ""): return None
    x = float(x)
    if not 0 < x <= most: raise ValueError(f"{name} must be between 0 and {most:g}.")
    return x


def create(b):
    """Check what the user asked for and start it. Returns the number of the analysis."""
    from . import store, stream
    d = store.db(); known = None; cam = b.get("camera") or None; src = str(b.get("source") or "").strip().strip('"'); extra = {}
    if b.get("stream"):
        known = next((x for x in [*stream.listed(), *stills()] if x["id"] == b["stream"]), None)
        if not known: raise ValueError("There is no such live camera.")
        src = known["url"]; extra = dict(lat=known["lat"], lon=known["lon"], tz=known.get("tz", "America/Los_Angeles"), credit=known.get("credit", "Video: Seattle Department of Transportation"), live=known["id"])
    if not src: raise ValueError("Pick a video file or give the address of a camera.")
    kind = known.get("kind", "stream") if known else b.get("kind") if b.get("kind") in ("file", "stream", "stills") else kind_of(src)
    if kind == "file" and not Path(src).is_file(): raise ValueError("There is no such file.")
    if kind != "file" and not re.match(r"^(rtsps?|https?)://", src): raise ValueError("A camera address starts with http, https or rtsp.")
    saving = "video" if b.get("saving") == "video" else "results"; every = positive(b.get("every"), "Seconds between pictures", 60) or 2.0 if kind == "stills" else None
    cut_min, cut_mb, end = positive(b.get("cut_min"), "Minutes of video", 1e5), positive(b.get("cut_mb"), "Megabytes of video", 1e6), positive(b.get("end_min"), "Minutes", 1e6)
    if every and every < 2: raise ValueError("Ask a camera for pictures no more often than every 2 seconds.")
    busy = [s for s in listing(d) if s["state"] in WORKING]
    room(busy, kind)
    tz = extra.get("tz") or ZoneInfo(b.get("tz") or "America/New_York").key; start = None; clock = kind != "file" or bool(b.get("start"))
    if cam:
        e = street(cam)
        if not e: raise ValueError("Pick a street that you added under Analyze.")
        if e["clock"] != clock: raise ValueError("This street's footage has dates, so say when the file starts." if e["clock"] else "This street's footage has no dates. Use a new street for footage with dates.")
        if any(s["camera"] == cam for s in busy): raise ValueError("This street is being analyzed right now.")
        tz = e["tz"]
    if kind == "file":
        long_ = seconds_of(src)
        if clock:
            start = datetime.fromisoformat(b["start"]); start = (start if start.tzinfo else start.replace(tzinfo=ZoneInfo(tz))).timestamp()
            if cam and d.execute("select 1 from pieces where camera=? and t<? and t+seconds>?", (cam, start + long_ - 1, start + 1)).fetchone(): raise ValueError("This street already has footage from that time.")
    if not cam:
        name = str(b.get("name") or (known or {}).get("name") or "").strip()[:80]
        if not name: raise ValueError("Give the street a name.")
        base = "own_s_" + (re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40] or "street"); have = {x["id"] for x in streets()}; cam = next(i for i in [base, *(f"{base}_{n}" for n in range(2, 999))] if i not in have and not (ROOT / "data/tracks" / i).exists() and not (ROOT / "data/views" / i).exists())
        save_street(cam, name=name, place=extra.pop("place", "Yours"), clock=clock, drive="left" if b.get("drive") == "left" else "right", about="Analyzed with LaneWatch.", **{"tz": tz, **extra})
        if known and kind == "stream": borrow(cam, known)
    with d: n = d.execute("insert into studies(camera,name,source,kind,every,saving,cut_min,cut_mb,end_min,made,started,state,note,clock) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (cam, street(cam)["name"], src, kind, every, saving, cut_min, cut_mb, end, time.time(), start, "starting", "", int(clock))).lastrowid
    d.close(); spawn("run", n); return n


def borrow(cam, x):
    """The lanes, the picture of the empty road and the street size of a live camera, to begin with."""
    from . import stream
    v = ROOT / "data/views" / cam; v.mkdir(parents=True, exist_ok=True); f = stream.DIR / f"{x['file']}.json"; g = stream.DIR / f"{x['file']}.ground.json"
    shutil.copy(stream.DIR / f"{x['file']}.png", v / "0.png"); put(v / "views.json", [dict(first="", looks=1)])
    if f.exists(): put(ROOT / f"data/lanes/fixed/{cam}_0.json", dict(by="hand", at=time.time(), lanes=json.loads(f.read_text())["lanes"]))
    if g.exists(): shutil.copy(g, v / "ground_0.json")


def spawn(what, n):
    DIR.mkdir(parents=True, exist_ok=True); log = open(DIR / f"{what}_{n}.log", "a")
    p = subprocess.Popen([sys.executable, "-W", "ignore", "-m", "lanewatch.study", what, str(n)], cwd=ROOT, stdout=log, stderr=log, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)); log.close(); return p


def beat(n):
    try: return json.loads((DIR / f"{n}.json").read_text(encoding="utf8"))
    except (OSError, ValueError): return {}


def listing(d, n=None):
    """All analyses, newest first, with what the running ones are doing."""
    out = []
    for r in d.execute("select * from studies" + (" where id=?" if n else "") + " order by id desc", (n,) if n else ()).fetchall():
        s = dict(r); now = beat(s["id"]); p = d.execute("select count(*) n,coalesce(sum(seconds),0) s,coalesce(sum(case when video=1 then seconds end),0) vs,coalesce(sum(case when video=1 then bytes end),0) b,min(t) a,max(t+seconds) z from pieces where study=?", (s["id"],)).fetchone()
        s.update(pieces=p["n"], watched=p["s"], video_seconds=p["vs"], video_bytes=p["b"], first=p["a"], last=p["z"], now={k: now.get(k) for k in ("phase", "note", "picture", "pos", "total", "step", "repeats", "missed", "bytes", "lag", "busy")})
        if s["state"] in WORKING and time.time() - max(now.get("beat", 0), s["made"], now.get("resumed", 0)) > 45: s["state"] = "interrupted"
        out.append(s)
    return out


def change(n, what, b=None):
    """The buttons: stop, resume, save video from here on or not, other limits."""
    from . import store
    b = b or {}; d = store.db(); s = next(iter(listing(d, n)), None)
    if not s: raise KeyError(n)
    if what == "stop":
        with d: d.execute("update studies set state=?, ended=? where id=?", ("done" if s["state"] == "interrupted" else "stopping", s["last"] if s["state"] == "interrupted" else None, n)) if s["state"] in (*WORKING, "interrupted") else None
    elif what == "saving":
        if b.get("to") not in ("video", "results"): raise ValueError("Save video or results only.")
        if s["state"] not in (*WORKING, "interrupted"): raise ValueError("This analysis has ended.")
        if b["to"] == "video" and space()["left"] < 100 * 2**20: raise ValueError("There is no space left for video.")
        with d: d.execute("update studies set saving=?, note='' where id=?", (b["to"], n)); d.execute("update studies set cut_min=null, cut_mb=null where id=? and ?='video'", (n, b["to"]))          # switched on again: the old limits have been used up
    elif what == "limits":
        with d: d.execute("update studies set cut_min=?, cut_mb=?, end_min=? where id=?", (positive(b.get("cut_min"), "Minutes of video", 1e5), positive(b.get("cut_mb"), "Megabytes of video", 1e6), positive(b.get("end_min"), "Minutes", 1e6), n))
    elif what == "resume":
        if s["state"] not in ("interrupted", "done", "failed"): raise ValueError("This analysis is still running.")
        if s["kind"] == "file" and s["state"] == "done" and not s["note"]: raise ValueError("The whole file has been analyzed.")
        room(listing(d), s["kind"])
        if any(x["camera"] == s["camera"] and x["state"] in WORKING for x in listing(d)): raise ValueError("This street is being analyzed right now.")
        with d: d.execute("update studies set state='starting', ended=null, note='' where id=?", (n,))
        DIR.mkdir(parents=True, exist_ok=True); put(DIR / f"{n}.json", dict(resumed=time.time())); spawn("run", n)
    elif what == "drop":                             # delete the saved video, keep the results
        if s["state"] in WORKING: raise ValueError("Stop the analysis first, or stop saving video.")
        drop(d, [r["key"] for r in d.execute("select key from pieces where study=? and video=1", (n,))], s["camera"])
    else: raise ValueError("unknown change")
    d.close()


def redesign(cam, at, note):
    """From this moment on the street counts as rebuilt. at: local time of the street, None takes the date back. The lanes drawn for the time after stay for another try."""
    from . import store
    e = street(cam)
    if not e: raise ValueError("Only a street that you added under Analyze can have a redesign date.")
    if not e["clock"]: raise ValueError("This street's footage has no dates, so it can't be split into before and after. Analyze the files again with the time when each one starts.")
    d = store.db()
    if at is None:
        with d: d.execute("delete from redesigns where camera=?", (cam,))
        return d.close()
    t = datetime.fromisoformat(at); t = (t if t.tzinfo else t.replace(tzinfo=ZoneInfo(e["tz"]))).timestamp(); f = store.after_file(cam)
    if not f.exists(): fresh_lanes(cam)
    with d: d.execute("insert or replace into redesigns values(?,?,?,?)", (cam, t, str(note or "").strip()[:300], time.time()))
    d.close()


def fresh_lanes(cam, view_=None):
    """Lanes for the time after a redesign, to begin with: those from before, marked as copied. They get numbers of their own, so that the two sides never mix in the log."""
    from . import store
    ln = [] if view_ else store.lanes_for(cam)[0] or []; put(store.after_file(cam), dict(by="copied" if not view_ else "none", view=view_ or store.main_view(cam)[0], at=time.time(), lanes=[{**l, "id": l["id"] % store.AFTER + store.AFTER} for l in ln]))


def adopt(cam):
    """The camera was moved with the redesign: use its new view for the time after. The lanes there have to be drawn or found anew."""
    import cv2
    from . import long as V, store
    r = store.redesign(cam)
    if not r: raise ValueError("Set the date of the redesign first.")
    vd = ROOT / "data/views" / cam; C = json.loads((vd / "clips.json").read_text()); K = [k for k, c in C.items() if c.get("view") is None and store.when(k, cam) >= r["at"]]
    if not K: raise ValueError("No recording after the redesign shows another view.")
    P = lambda k: cv2.imread(str(ROOT / f"data/tracks/{cam}/{k}.jpg")); L = json.loads((vd / "views.json").read_text()); n = len(L); cv2.imwrite(str(vd / f"{n}.png"), P(K[-1])); L.append(dict(first=K[-1], looks=1)); put(vd / "views.json", L)
    for k in K: C[k] = V.place(cam, P(k)[:, :, ::-1], {})[0]
    put(vd / "clips.json", C); fresh_lanes(cam, str(n)); find_after(cam)


def find_after(cam):
    """Let the system look for the lanes of the time after a redesign, in its own picture."""
    import cv2
    from . import ground, lanenet, netlanes, store
    os.environ.setdefault("LANE_DEVICE", "cpu"); f = store.after_file(cam); j = json.loads(f.read_text()); v = str(j["view"]); r = store.redesign(cam); C = {k: c for k, c in store.main_view(cam)[1].items() if store.when(k, cam) >= r["at"]}
    p = cv2.imread(str(store.side_picture(cam, "after", v, C)))[:, :, ::-1].copy()
    if v != "0": ground.for_view(cam, v)
    G = netlanes.ground_of(cam, v, p.shape); ln, _ = netlanes.both(lanenet.get(), p, G, street(cam)["drive"], store.driven(cam, v, C, p.shape[:2]), False); put(f, {**j, "by": "found", "at": time.time(), "lanes": [{**l, "id": l["id"] % store.AFTER + store.AFTER} for l in ln]})


def drop(d, keys, cam):
    """Delete video of pieces that this program recorded itself. The log and one still picture per piece stay."""
    for k in keys:
        try: (ROOT / f"data/clips/{cam}/{k}.mp4").unlink(missing_ok=True)
        except PermissionError: continue                                  # the page is playing it right now: it stays listed as saved
        with d: d.execute("update pieces set video=0, bytes=0 where camera=? and key=?", (cam, k))


# ---------- where the pictures come from: (time, RGB picture) with real times
def small(a):
    import cv2
    h, w = a.shape[:2]; return cv2.resize(a, (704, round(h * 704 / w) // 2 * 2), interpolation=cv2.INTER_AREA) if w > 704 else a


class File:
    """A video file. start: the time of its first picture. skip: seconds that are done already."""
    def __init__(s, path, start, skip=0.0):
        s.path, s.start, s.total, s.back, s.note, s.last = path, start, seconds_of(path), [], "", None; s.it = s.read(skip); s.step = .1; s.extra = {}
    def read(s, skip):
        from . import video
        for t, a in video.frames(s.path, 10, skip=skip): yield s.start + t, small(a)
    def get(s, wait=1.0):
        """The next picture, None when nothing came yet, False at the end."""
        x = s.back.pop() if s.back else next(s.it, False)
        if x: s.last = x[0]
        return x
    def put(s, x): s.back.append(x)
    def pos(s): return dict(pos=round((s.last or s.start) - s.start), total=round(s.total))
    def close(s): s.it.close()


class Camera:
    """A live camera, read in a thread of its own. When the detector can't keep up, the oldest pictures are dropped, and the gap is counted as not watched."""
    KEEP = 300
    def __init__(s, url, kind, every=2.0):
        s.url, s.kind, s.every, s.on = url, kind, every, True; s.q = collections.deque(); s.new = threading.Condition(); s.note = "Connecting"; s.last = None; s.extra = dict(repeats=0, missed=0); s.step = .1 if kind == "stream" else every; s.gaps = collections.deque(maxlen=60); s.newest = 0.0
        threading.Thread(target=s.stream if kind == "stream" else s.stills, daemon=True).start()
    def add(s, t, a):
        if t <= s.newest: return
        if s.newest and s.kind == "stills":
            s.gaps.append(t - s.newest)
            if len(s.gaps) >= 5: s.step = max(s.every, sorted(s.gaps)[len(s.gaps) // 2])          # how often a new picture really comes
        s.newest = t; s.note = ""
        with s.new:
            s.q.append((t, small(a)))
            while len(s.q) > s.KEEP: s.q.popleft(); s.extra["missed"] += 1
            s.new.notify()
    def rest(s, n):
        end = time.time() + n
        while s.on and time.time() < end: time.sleep(.2)
    def stream(s):
        import av
        wait = 5.0
        while s.on:
            try:
                k = av.open(s.url, timeout=15); v = k.streams.video[0]; v.thread_type = "AUTO"; t0 = None; nxt = 0
                for f in k.decode(v):
                    if not s.on: break
                    if f.pts is None: continue
                    t = float(f.pts * v.time_base)
                    if t0 is None or not -5 < t + t0 - time.time() + 0 < 5 and not -60 < t + t0 - time.time() < 5: t0 = time.time() - t; nxt = 0          # the first picture sets the clock. After a jump it is set again
                    t += t0
                    if t < nxt: continue
                    nxt = max(nxt + .1, t + .05); s.add(t, f.to_ndarray(format="rgb24")); wait = 5.0
                k.close(); s.note = "The camera stopped sending. Trying again"
            except Exception as e: s.note = "Can't reach the camera. Trying again"; print(repr(e)[:200], flush=True)
            s.rest(wait); wait = min(wait * 2, 120)
    def stills(s):
        import cv2, numpy as np
        tag = mod = seen = None; bad = 0
        while s.on:
            t0 = time.time(); ask = {"User-Agent": "street-camera-viewer/1.0 (python-urllib)", **({"If-None-Match": tag} if tag else {}), **({"If-Modified-Since": mod} if mod else {})}; pause = max(s.every, .75 * s.step if s.extra.get("repeats", 0) > 3 else 0)          # a camera that changes its picture less often is asked less often
            try:
                with urllib.request.urlopen(urllib.request.Request(s.url, headers=ask), timeout=15) as r: body = r.read(20_000_000); tag, mod = r.headers.get("ETag"), r.headers.get("Last-Modified")
                h = hashlib.md5(body).digest(); bad = 0
                if h == seen: s.extra["repeats"] += 1
                else:
                    seen = h; a = cv2.imdecode(np.frombuffer(body, np.uint8), 1)
                    if a is None: raise ValueError("not a picture")
                    t = t0
                    try: m = parsedate_to_datetime(mod).timestamp(); t = m if mod and s.newest < m <= t0 + 5 and t0 - m < 600 else t0          # the camera's own time, when it gives one that makes sense
                    except (TypeError, ValueError): pass
                    s.add(t, a[:, :, ::-1].copy())
            except urllib.error.HTTPError as e:
                if e.code == 304: s.extra["repeats"] += 1; bad = 0
                else:
                    bad += 1; s.note = f"The camera answers with an error ({e.code}). Trying again"; pause = min(300, s.every * 2**min(bad, 8))
                    try: pause = max(pause, min(3600, float(e.headers.get("Retry-After") or 0)))
                    except ValueError: pass
            except Exception as e: bad += 1; s.note = "Can't reach the camera. Trying again"; pause = min(300, s.every * 2**min(bad, 8)); print(repr(e)[:200], flush=True)
            if not bad and s.newest and time.time() - s.newest > max(60, 5 * s.step): s.note = "No new picture since " + time.strftime("%H:%M", time.localtime(s.newest))
            s.rest(max(.2, pause - (time.time() - t0)))
    def get(s, wait=1.0):
        with s.new:
            if not s.q: s.new.wait(wait)
            x = s.q.popleft() if s.q else None
        if x: s.last = x[0]
        return x
    def put(s, x):
        with s.new: s.q.appendleft(x)
    def pos(s): return dict(lag=round(time.time() - s.last, 1) if s.last else None)
    def close(s): s.on = False


class Turned:
    """Notices when the camera is turned or zoomed in the middle of a piece."""
    def __init__(s, step): s.gap = max(1.0, step); s.n = 5 if step < 1 else 3; s.first = []; s.now = collections.deque(maxlen=s.n); s.t = s.at = -1e9; s.ref = None
    def __call__(s, t, a):
        import numpy as np
        from . import view
        if t - s.t < s.gap: return False
        s.t = t
        if len(s.first) < s.n: s.first.append(a); s.at = t; return False
        s.now.append(a)
        if len(s.now) < s.n or t - s.at < max(20, s.n * s.gap): return False
        s.at = t; mid = lambda F: np.median(np.stack(F), 0).astype(np.uint8); m = mid(s.now)
        if m.shape != s.first[0].shape: return True
        s.ref = s.ref or (mid(s.first), view.features(mid(s.first))); r = view.align(view.features(m), s.ref[1])
        return r[2] > 10 if r else float(np.abs(m.astype(int) - s.ref[0]).mean()) > 30


class Patient:
    """The detector, for a graphics card that is shared with other programs: when they leave no room for a moment, it waits and tries again."""
    def __init__(s, det, say): s.det, s.name, s.say = det, det.name, say
    def things(s, *a, **k): return s.det.things(*a, **k)
    def __call__(s, F, **k):
        for n in range(12):
            try: r = s.det(F, **k); s.say(""); return r
            except RuntimeError as e:
                if n == 11: raise
                print("the graphics card refused:", str(e)[:120], flush=True); s.say("The graphics card is busy with another program. Trying again")
                try: s.det.t.cuda.empty_cache()
                except RuntimeError: pass
                time.sleep(min(30, 2 + 3 * n))


# ---------- the process
class Run:
    def __init__(s, n):
        from . import store
        s.n, s.store = n, store; s.d = store.db(); s.row = dict(s.d.execute("select * from studies where id=?", (n,)).fetchone()); s.cam = s.row["camera"]; s.e = street(s.cam); s.live = dict(phase="loading"); s.end = threading.Event(); s.src = None; s.part = None; s.base = dict(sec=0.0, bytes=0, all=0.0); s.t0 = s.t = 0.0; s.job = None; s.due = 0; s.room = space()["left"]
        threading.Thread(target=s.beat, daemon=True).start()

    def set(s, **kw):
        with s.d: s.d.execute(f"update studies set {','.join(k + '=?' for k in kw)} where id=?", (*kw.values(), s.n))
        s.row.update(kw)

    def size(s):
        if s.part:
            for p in (s.part.with_suffix(".part.mp4"), s.part):
                try: return p.stat().st_size
                except OSError: pass
        return 0

    def full(s, r, b):
        """Why no more video is saved, or None. Minutes are minutes of the street, not of the computer's work."""
        m = (s.base["sec"] + (s.t - s.t0 if s.part else 0)) / 60; mb = (s.base["bytes"] + b) / 2**20
        if r["cut_min"] and m >= r["cut_min"]: return f"Video saving ended after {r['cut_min']:g} minutes, as set. The analysis goes on."
        if r["cut_mb"] and mb >= r["cut_mb"] - 1: return f"Video saving ended at {r['cut_mb']:g} MB, as set. The analysis goes on."
        if s.room - b < 60 * 2**20: return "Video saving ended because the space for video is used up. The analysis goes on."

    def beat(s):
        """Every second: read what the user wants now, and tell what is going on."""
        d = s.store.db()
        while not s.end.is_set():
            r = dict(d.execute("select * from studies where id=?", (s.n,)).fetchone()); b = s.size()
            if r["saving"] == "video" and (why := s.full(r, b)):
                with d: d.execute("update studies set saving='results', note=? where id=?", (why, s.n))
                r.update(saving="results", note=why)
            s.row = r; q = s.src; put(DIR / f"{s.n}.json", dict(beat=time.time(), pid=os.getpid(), **s.live, bytes=s.base["bytes"] + (b if r["saving"] == "video" else 0), **(dict(note=q.note, picture=q.last, step=round(q.step, 2), **q.extra, **q.pos()) if q else {})))
            s.end.wait(1)

    def over(s): return s.row["state"] == "stopping" or bool(s.row["end_min"] and (s.base["all"] + s.t - s.t0) / 60 >= s.row["end_min"])

    def piece(s, first, length, saving):
        """The pictures of one piece, with times from its start."""
        t0 = s.t0 = first[0]; s.t = t0; turned = Turned(s.src.step); x = first; quiet = time.time(); seen = t0
        while True:
            if x:
                if x[0] - s.t > SILENT or x[0] - t0 >= length: return s.src.put(x)
                s.t = x[0]; quiet = time.time(); yield x[0] - t0, x[1]
                if turned(*x): print("the camera was turned", flush=True); return
            elif x is False or time.time() - quiet > SILENT: return
            if saving == "video" and s.row["saving"] == saving and s.t - seen >= 1:          # a file runs faster than the clock, so the limits are looked at here, too
                seen = s.t
                if why := s.full(s.row, s.size()): s.set(saving="results", note=why)
            if s.over() or s.row["saving"] != saving: return
            x = s.src.get()

    def key(s, t, k):
        return datetime.fromtimestamp(t, timezone.utc).strftime("%Y%m%d/%H%M%S") if s.row["clock"] else f"long/a{s.n}_{k:04d}"

    def judge(s, wait=False):
        """In a process of its own, so that no picture is missed meanwhile. A long recording is judged less and less often."""
        if s.job and s.job.poll() is None:
            if not wait: s.due = 1; return
            s.job.wait()
        s.live["phase"] = "judging" if wait else s.live["phase"]; s.job = spawn("judge", s.cam); s.due = 0
        if wait: s.job.wait()

    def go(s):
        from . import long as V
        from .detect import for_video
        P = s.d.execute("select count(*) n,coalesce(sum(seconds),0) s,coalesce(sum(case when video=1 then seconds end),0) vs,coalesce(sum(case when video=1 then bytes end),0) b,max(t+seconds) z,min(t) a from pieces where study=?", (s.n,)).fetchone(); s.base = dict(sec=P["vs"], bytes=P["b"], all=P["s"]); k = P["n"]; zero = s.row["started"] or 0.0
        for q in s.d.execute("select key from pieces where camera=? and video=0", (s.cam,)).fetchall(): (ROOT / f"data/clips/{s.cam}/{q['key']}.mp4").unlink(missing_ok=True) if (ROOT / f"data/state/road/{s.cam}.json").exists() else None
        if not s.row["clock"]: zero = s.d.execute("select coalesce(max(t+seconds)+3600,0) from pieces where camera=? and study!=?", (s.cam, s.n)).fetchone()[0]
        s.set(state="running" if s.row["state"] != "stopping" else "stopping", started=s.row["started"] or (time.time() if s.row["kind"] != "file" else None)); det = Patient(for_video(), lambda x: s.live.__setitem__("busy", x))
        s.src = File(s.row["source"], zero, max(0.0, (P["z"] or zero) - zero)) if s.row["kind"] == "file" else Camera(s.row["source"], s.row["kind"], s.row["every"] or 2.0); done = 0
        while True:
            s.live["phase"] = "watching"; x = None
            while x is None and not s.over(): x = s.src.get()
            if not x: break
            saving = s.row["saving"]; key = s.key(x[0], k); clip = ROOT / f"data/clips/{s.cam}/{key}.mp4"
            if (ROOT / f"data/tracks/{s.cam}/{key}.json").exists(): continue                        # a second piece within the same second
            s.room = space()["left"]; s.part = clip if saving == "video" else None; slow = s.row["kind"] == "stills"; r, bg = V.analyse(s.piece(x, FIRST if not k else PIECE, saving), det, clip, *((1 / s.src.step, 1) if slow else ()))
            s.part = None
            if not r or r["frames"] < 3: clip.unlink(missing_ok=True); s.t0 = s.t; continue
            t = s.t0; s.t0 = s.t
            if not s.row["clock"]: f = ROOT / f"data/tracks/{s.cam}/starts.json"; J = json.loads(f.read_text()) if f.exists() else {}; J[key.split("/")[1]] = [t, r["seconds"]]; put(f, J)
            b = clip.stat().st_size; V.keep(s.cam, key, r, bg)
            with s.d: s.d.execute("insert or replace into pieces values(?,?,?,?,?,?,?,?,?,?)", (s.cam, key, s.n, t, r["seconds"], json.dumps(r["gaps"]), r["step"], r["model"], int(saving == "video"), b if saving == "video" else 0))
            s.base["all"] += r["seconds"]; k += 1; done += 1
            if saving == "video": s.base["sec"] += r["seconds"]; s.base["bytes"] += b
            if done <= 12 or done % max(2, done // 12) == 0 or s.due: s.judge()
        s.src.close(); s.src.note = ""; s.live["phase"] = "judging"
        if done or k: s.judge(wait=True)
        n = s.d.execute("select count(*) from pieces where study=?", (s.n,)).fetchone()[0]; whole = s.row["kind"] == "file" and x is False
        s.set(state="done" if n else "failed", ended=time.time(), note=s.row["note"] if n and whole else (s.row["note"] or ("" if s.row["kind"] != "file" else "Stopped before the end of the file.")) if n else "Stopped before the first pictures were in." if s.row["state"] == "stopping" else "No pictures could be read.")


def run(n):
    r = Run(n)
    try: r.go()
    except Exception as e:
        import traceback
        traceback.print_exc(); r.set(state="failed", ended=time.time(), note=f"It stopped because of an error: {type(e).__name__}: {e}"[:300]); raise
    finally: r.end.set(); time.sleep(.1)


def alive(pid):
    if os.name != "nt":
        try: os.kill(pid, 0); return True
        except PermissionError: return True
        except OSError: return False
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True); k.OpenProcess.restype = ctypes.c_void_p; h = k.OpenProcess(0x1000, False, int(pid))
    if not h: return False
    c = ctypes.c_ulong(); k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(c)); k.CloseHandle(ctypes.c_void_p(h)); return c.value == 259


@contextlib.contextmanager
def alone(name):
    """One process at a time. The others wait. A lock whose process has died is taken over."""
    f = DIR / f"{name}.lock"; DIR.mkdir(parents=True, exist_ok=True)
    while True:
        try: h = os.open(f, os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.write(h, str(os.getpid()).encode()); os.close(h); break
        except (FileExistsError, PermissionError):
            try:
                p = f.read_text()
                if not alive(int(p)) if p else time.time() - f.stat().st_mtime > 30: f.unlink(missing_ok=True); continue
            except (OSError, ValueError): pass
            time.sleep(1)
    try: yield
    finally: f.unlink(missing_ok=True)


def judge(cam):
    from . import store, work, background
    with alone(f"judge_{cam}"):
        d = store.db(); K = [r["key"] for r in d.execute("select key from pieces where camera=? and video=0", (cam,))]; v = background.main_view(cam)[0]; n = len(list((ROOT / f"data/tracks/{cam}").rglob("*.jpg"))); f = ROOT / f"data/state/setup/{cam}_{v}"; had = int(f.read_text()) if f.exists() else 0
        if (n >= 2 * had or not had) and had < 20 and n: lanes_again(cam, v, n, f)
        print(*store.rebuild(cam), flush=True)
        for k in K: (ROOT / f"data/clips/{cam}/{k}.mp4").unlink(missing_ok=True)


def lanes_again(cam, v, n, f):
    """Lanes and the size of the street, again whenever there is twice as much traffic. When this fails, the footage is judged all the same, and the page says so."""
    os.environ.setdefault("LANE_DEVICE", "cpu"); f.parent.mkdir(parents=True, exist_ok=True); bad = DIR / f"lanes_{cam}.failed"
    try:
        from . import work
        if (ROOT / f"data/lanes/fixed/{cam}_{v}.json").exists():
            if n >= 4: from . import ground; ground.for_view(cam)
        else:
            with alone("lanes"): work.setup(cam)                    # the lane finder needs 4 GB of memory and every core, so streets take turns
        f.write_text(str(n)); bad.unlink(missing_ok=True)
    except Exception as e: import traceback; traceback.print_exc(); bad.write_text(f"{type(e).__name__}: {e}")


def redoing(cam):
    f = DIR / f"redo_{cam}.json"
    try: j = json.loads(f.read_text()); return dict(done=j["done"], of=j["of"]) if time.time() - f.stat().st_mtime < 900 else None
    except (OSError, ValueError): return None


def redo(cam):
    """Same detector for all saved video. The saved video itself isn't changed."""
    from . import long as V, store, video
    from .detect import for_video
    d = store.db(); det = for_video(); R = d.execute("select * from pieces where camera=? and video=1 order by t", (cam,)).fetchall(); st = DIR / f"redo_{cam}.json"
    try:
        for i, p in enumerate(R):
            put(st, dict(beat=time.time(), done=i, of=len(R))); clip = ROOT / f"data/clips/{cam}/{p['key']}.mp4"; tmp = DIR / f"redo_{cam}.mp4"
            if not clip.exists(): continue
            slow = p["step"] > 1; r, bg = V.analyse(video.frames(clip, 10), det, tmp, *((1 / p["step"], 1) if slow else ())); tmp.unlink(missing_ok=True); r["gaps"] = json.loads(p["gaps"]); V.keep(cam, p["key"], r, bg)
            with d: d.execute("update pieces set model=? where camera=? and key=?", (r["model"], cam, p["key"]))
        f = ROOT / f"data/state/road/{cam}.json"; q = json.loads(f.read_text()) if f.exists() else {}; [q.pop(p["key"], None) for p in R]; put(f, q); judge(cam)
    finally: st.unlink(missing_ok=True)


if __name__ == "__main__":
    from .light import keep; keep()
    dict(run=lambda a: run(int(a)), judge=judge, redo=redo)[sys.argv[1]](sys.argv[2])
