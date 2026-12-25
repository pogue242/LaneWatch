"""Continuous cameras for the live page: city streams that never stop, checked while they play.

data/streams/streams.json lists them; <file>.png is the empty road and <file>.json the lanes. Runs inside the live process (live.py), and only for the
cameras on screen. Pictures stay in memory for a few seconds and are never written to disk. Everything works on pictures 704 wide.
"""
import base64, json, threading, time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "data/streams"; WIDE = 704
SHOW = 10               # pictures a second on the page
WATCH = 120             # seconds of traffic that a judgment looks back on
JUDGE = 4               # seconds between judgments
LIGHT = 110             # a stay shorter than this may be a wait for a light; less than WATCH, or nothing could ever count as longer


def listed():
    f = DIR / "streams.json"; return json.loads(f.read_text(encoding="utf8")) if f.exists() else []


DOOR = threading.Lock(); REST = dict(until=0.0, wait=15.0)          # one new connection at a time, and a longer and longer rest for all when the server doesn't answer


class Stream:
    def __init__(s, x):
        import cv2
        s.x = x; s.on = True; s.wait = deque(maxlen=80); s.out = deque(maxlen=8); s.n = 0; s.new = threading.Lock(); s.note = "Connecting"; s.base = None
        s.seen = deque(); s.stands = []; s.kept = []; s.last = 0; s.busy = False; s.tail = None; s.lined = None; s.size = None; s.pics = deque(maxlen=12); s.fitted = 0
        s.bg = cv2.imread(str(DIR / f"{x['file']}.png")); f = DIR / f"{x['file']}.json"; s.lanes = json.loads(f.read_text())["lanes"] if f.exists() else []; s.street = s.road = None
        if s.lanes and s.bg is not None: import numpy as np; s.place(np.eye(3)); s.lined = True              # until the first comparison says otherwise
        threading.Thread(target=s.read, daemon=True).start()

    def read(s):
        """Pictures from the camera, about SHOW a second. Connects again when the line drops."""
        import av, cv2
        while s.on:
            try:
                with DOOR:
                    while s.on and time.time() < REST["until"]: s.note = "This camera doesn't answer right now. Trying again soon"; time.sleep(.5)
                    if not s.on: return
                    s.note = "Connecting"
                    try: k = av.open(s.x["url"], timeout=12); REST["wait"] = 15.0
                    except av.error.FFmpegError as e:
                        if not isinstance(e, av.error.HTTPNotFoundError): REST.update(until=time.time() + REST["wait"], wait=min(REST["wait"] * 2, 300))
                        raise
                v = k.streams.video[0]; v.thread_type = "AUTO"; t0 = None; nxt = 0
                off = (s.base or 0) + 1 if s.base is not None else 0
                for f in k.decode(v):
                    if not s.on: break
                    if f.pts is None: continue
                    t = float(f.pts * v.time_base); t0 = t if t0 is None else t0; t += off - t0
                    if t < nxt: continue
                    nxt = max(nxt + 1 / SHOW, t + .5 / SHOW); a = f.reformat(width=WIDE, height=round(WIDE * f.height / f.width / 2) * 2, format="bgr24").to_ndarray()
                    s.base = t; s.size = a.shape[1::-1]; s.wait.append((t, a))
                k.close()
            except Exception as e:
                s.note = "This camera doesn't answer right now. Trying again soon"; print(s.x["id"], repr(e)[:160], flush=True); time.sleep(5)

    def close(s):
        s.on = False

    # ----- one step: about a second of video
    def step(s, det, stride):
        import cv2, numpy as np
        from .track import looks
        need = stride * max(1, round(SHOW / stride))
        if len(s.wait) < need + 1: return False
        F = [s.wait.popleft() for _ in range(need)]; s.note = ""; key = F[::stride]; D = []
        for i in range(0, len(key), 4): D += det([a[:, :, ::-1].copy() for _, a in key[i:i + 4]], .25)
        for (t, a), d in zip(key, D): s.seen.append((t, d, looks(a, d)))
        while s.seen and s.seen[0][0] < F[-1][0] - WATCH: s.seen.popleft()
        s.pics.append(key[0][1]); s.align(); now = [(t, s.shown(d)) for (t, _), d in zip(key, D)]; P = ([s.tail] if s.tail else []) + now; fr = []
        for t, a in ([(x, y) for x, y in s.held] if s.tail else []) + F:
            if t > now[-1][0]: continue
            j = cv2.imencode(".jpg", a, [1, 72])[1]; fr.append(dict(t=round(t, 3), j=base64.b64encode(j).decode(), b=between(P, t)))
        s.held = [x for x in F if x[0] > now[-1][0]]; s.tail = now[-1]
        if time.time() - s.last > JUDGE and not s.busy: s.last = time.time(); s.busy = True; threading.Thread(target=s.judge, args=(list(s.seen),), daemon=True).start()
        with s.new: s.n += 1; s.out.append(dict(n=s.n, frames=fr, stands=s.stands))
        return True

    def shown(s, d):
        """Vehicles on the road, for drawing."""
        import numpy as np
        out = []
        for q in d:
            if q[5] == 6 or q[4] < .42: continue
            if s.road is not None and s.lined:
                x = int(np.clip((q[0] + q[2]) / 2, 0, s.road.shape[1] - 1)); y = int(np.clip(q[3] - .15 * (q[3] - q[1]), 0, s.road.shape[0] - 1))
                if not s.road[y, x]: continue
            out.append([round(float(v), 1) for v in q[:4]])
        return out

    def align(s):
        """Every minute: does the camera still look the same way? These cameras can be turned."""
        if not s.lanes or s.bg is None or len(s.pics) < 6 or time.time() - s.fitted < 60: return
        import cv2, numpy as np
        from . import view
        s.fitted = time.time(); m = np.median(np.stack(s.pics), 0).astype("uint8")
        if m.shape != s.bg.shape: s.lined = False; return
        r = view.align(view.features(s.bg[:, :, ::-1]), view.features(m[:, :, ::-1])); was = s.lined
        if r is None: s.sure = False; return        # too different to compare, such as day and night
        else: H = r[0]; s.lined = r[2] < 60; s.sure = True
        if not s.lined: return
        if r[2] < 1.5: H = np.eye(3)
        if was is False or np.abs(H[:2] - s.H[:2]).max() > .8:
            s.place(H)

    def place(s, H):
        """Lanes for the way the camera looks now. For drawing, the road goes on to the lower border: vehicles there are past the lanes, on the crossing."""
        import cv2, numpy as np
        from . import events, lanes as L
        from .ground import Ground
        mv = lambda e: (np.c_[np.float64(e), np.ones(len(e))] @ H.T)[:, :2].tolist(); s.H = H; s.now = [{**l, "left": mv(l["left"]), "right": mv(l["right"])} for l in s.lanes]; h = s.bg.shape[0]
        def on(e):
            (x, y), (u, v) = e[0], e[1]; f = (h - y) / (y - v) if y - v > 1 else 0; return [[x + (x - u) * f, h], *e] if f > 0 else e
        f = DIR / f"{s.x['file']}.ground.json"; q = json.loads(f.read_text()) if f.exists() and np.abs(H - np.eye(3)).max() < 12 else None          # size of the street, from tools/stream_size.py
        g = Ground(q["f"], q["a"], q["h"], WIDE, h, q["roll"]) if q else None; s.street = events.Street(s.now, s.bg.shape[:2], g); far = [l if l["type"] == "crosswalk" else {**l, "left": on(l["left"]), "right": on(l["right"])} for l in s.now]; s.road = cv2.dilate((L.raster(far, s.bg.shape[:2]) > 0).astype("uint8"), np.ones((9, 9)))

    def judge(s, seen):
        """What stands in the road right now, by the rules for continuous video."""
        try:
            if s.street is None or not s.lined or len(seen) < 15: s.stands = []; return
            import numpy as np
            from . import events as E
            from .track import link, summary
            end = seen[-1][0]; t0 = seen[0][0]; W, H = s.size; fps = len(seen) / max(end - t0, 1); K = [summary(k, W, H, fps) for k in link([(t - t0, d, l) for t, d, l in seen])]; K = E.mend([k for k in K if k["score"] > .3])
            J = E.judge([E.Car(k, s.street) for k in K], s.street, end - t0, long=True); out = []; keep = []; wall = time.time()
            J = [q for q in J if q["b"] >= end - t0 - 3]; crowd(J, {l["id"]: l["type"] for l in s.now})                    # only what still stands there
            for q in J:
                old = next((k for k in s.kept if E.overlap(k["box"], q["box"]) > .5), None); since = min(old["since"] if old else 1e12, wall - (end - t0 - q["a"])); v, why = q["verdict"], q["why"]
                if old and old["verdict"] == "blocking" and v in ("unsure", "waiting"): v, why = old["verdict"], old["why"]      # those who went past are out of sight by now
                keep.append(dict(box=q["box"], since=since, verdict=v, why=why, at=wall)); out.append(dict(type=q["type"], lane=q["lane"], lanes=q["lanes"], verdict=v, why=why, box=q["box"], since=round(since)))
            s.kept = keep + [k for k in s.kept if wall - k["at"] < 25 and not any(E.overlap(k["box"], n["box"]) > .5 for n in keep)]; s.stands = out         # hidden for a moment? then it is still the same one
        except Exception as e: print("judge", s.x["id"], repr(e)[:300], flush=True)
        finally: s.busy = False

    def about(s):
        from . import server
        L = []
        if s.lined and s.street is not None: L = server.names([dict(l) for l in s.now]); L = [dict(id=l["id"], type=l["type"], name=l["name"], points=[[round(a, 1), round(b, 1)] for a, b in l["left"] + l["right"][::-1]]) for l in L]
        return dict(note=s.note, size=s.size, lined=bool(s.lined), has=bool(s.lanes), sure=getattr(s, "sure", True), lanes=L)

    def after(s, n):
        """The batches after number n."""
        with s.new: return dict(**s.about(), batches=[b for b in s.out if b["n"] > n] if n else list(s.out)[-3:])


def crowd(J, kind):
    """The log sees afterwards that vehicles drove off together at a light (store.green). Live nobody can know that yet. So a short stay in a travel lane with two or
    more others standing around it is "can't tell", also when the lane beside it drives on. J: what stands there now. Bike lanes are not excused."""
    for q in J:
        if q["verdict"] != "blocking" or q["b"] - q["a"] > LIGHT or any(kind.get(l) == "bike" for l in q["lanes"]): continue
        n = sum(o is not q and o["b"] - o["a"] >= 5 and min(o["b"], q["b"]) - max(o["a"], q["a"]) >= 5 for o in J)
        if n >= 2: q.update(verdict="unsure", why=f"{n} others stand here, too, so it may be waiting for a light")


def between(P, t):
    """Boxes at a moment between two detections: each one moves on a straight line to its nearest match."""
    import numpy as np
    from .detect import iou
    a = max((p for p in P if p[0] <= t + 1e-6), key=lambda p: p[0], default=P[0]); b = min((p for p in P if p[0] >= t - 1e-6), key=lambda p: p[0], default=P[-1])
    if a is b or not a[1] or not b[1]: return (a if t - a[0] <= b[0] - t else b)[1]
    A, B = np.array(a[1]), np.array(b[1]); m = iou(A, B); f = (t - a[0]) / (b[0] - a[0]); out = []; used = set()
    for i in range(len(A)):
        j = int(m[i].argmax())
        if m[i, j] > .15 and j not in used: used.add(j); out.append((A[i] * (1 - f) + B[j] * f).round(1).tolist())
        elif f < .5: out.append(a[1][i])
    return out + ([b[1][j] for j in range(len(B)) if j not in used] if f >= .5 else [])


class Hub:
    """All open streams, one worker that checks them in turn, and a small local server that hands them to the page's server."""
    MOST = 8
    def __init__(s, port_file):
        s.X = {x["id"]: x for x in listed()}; s.S = {}; s.det = None; s.end = False; hub = s
        class Out(BaseHTTPRequestHandler):
            def log_message(s, *a): pass
            def do_GET(s):
                try:
                    r = {}
                    for x in s.path.strip("/").split(","): i, n = x.split(":"); q = hub.S.get(i); r[i] = q.after(int(n)) if q else dict(note="Starting", batches=[], lanes=[])
                    b = json.dumps(r, separators=(",", ":")).encode()
                    s.send_response(200); s.send_header("Content-Length", str(len(b))); s.end_headers(); s.wfile.write(b)
                except (ConnectionError, ValueError): pass
        s.web = ThreadingHTTPServer(("127.0.0.1", 0), Out); s.web.daemon_threads = True; threading.Thread(target=s.web.serve_forever, daemon=True).start(); port_file.write_text(str(s.web.server_address[1])); threading.Thread(target=s.run, daemon=True).start()

    def want(s, see):
        see = [i for i in see if i in s.X][:s.MOST]; now = time.time()
        for i in see:
            if i not in s.S: s.S[i] = Stream(s.X[i])
            s.S[i].asked = now
        for i in [i for i, q in s.S.items() if now - q.asked > 15]: s.S.pop(i).close()

    def run(s):
        while not s.end:
            did = False; Q = list(s.S.values()); stride = 2 if len(Q) <= 2 else 3 if len(Q) <= 4 else 5
            if s.det:
                for q in Q:
                    try: did |= q.step(s.det, stride)
                    except Exception as e: print("stream", q.x["id"], repr(e)[:300], flush=True)
            if not did: time.sleep(.03)

    def close(s):
        s.end = True
        for q in s.S.values(): q.close()
        s.web.shutdown()
