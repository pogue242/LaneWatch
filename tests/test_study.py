"""Street analysis from start to end, in a copy of the program in a temporary folder, with a drawn street, a detector that finds red boxes, and a small camera
server that repeats pictures, fails and turns away.  Run: .venv/Scripts/python tests/test_study.py [file | stills | redesign | rules]"""
import csv, io, json, os, shutil, subprocess, sys, tempfile, threading, time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
HERE = Path(__file__).resolve().parent.parent
if "inside" not in sys.argv:
    want = [a for a in sys.argv[1:]] or ["file", "stills", "redesign", "rules"]; P = []
    for w in want:
        t = Path(tempfile.mkdtemp(prefix="lanewatch_")); shutil.copytree(HERE / "lanewatch", t / "lanewatch", ignore=shutil.ignore_patterns("__pycache__")); (t / "tests").mkdir(); shutil.copy(__file__, t / "tests"); (t / "data").mkdir(); (t / "data/cameras.json").write_text("[]")
        P.append((w, t, subprocess.Popen([sys.executable, "-W", "ignore", str(t / "tests" / Path(__file__).name), w, "inside"], cwd=t, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env={**os.environ, "CUDA_VISIBLE_DEVICES": "-1"})))
    bad = 0
    for w, t, p in P: out = p.communicate()[0]; print(w, "ok" if not p.returncode else "FAILED\n" + out[-3000:] if "WHY" not in out else out[out.index("WHY"):][:900] + " ... " + out[-1500:], flush=True); bad += bool(p.returncode); shutil.rmtree(t, ignore_errors=True)
    sys.exit(bad)

sys.path.insert(0, str(HERE)); import cv2, numpy as np
from lanewatch import detect, long as V, results, store, study, video, view
study.FREE = 0
rng = np.random.default_rng(3); ROAD = cv2.GaussianBlur(rng.integers(0, 255, (396, 704), np.uint8), (0, 0), 2.5); ROAD = cv2.normalize(ROAD, None, 60, 170, cv2.NORM_MINMAX); ROAD = np.dstack([ROAD] * 3); OTHER = np.roll(ROAD[::-1, ::-1], 90, 1).copy()
LANES = [dict(id=1, type="travel", dir="away", left=[[200, 390], [200, 40]], right=[[340, 390], [340, 40]], by="user", conf=1.0), dict(id=2, type="bike", dir="away", left=[[340, 390], [340, 40]], right=[[460, 390], [460, 40]], by="user", conf=1.0)]
SPOT = [360, 180, 440, 260]          # in the bike lane


def scene(car=None, road=ROAD, n=0):
    im = road.copy(); im = np.clip(im.astype(int) + (n * 7 % 5) - 2, 0, 255).astype(np.uint8)
    q = 30 + n * 13 % 300; im[330:390, q:q + 60] = 255 - im[330:390, q:q + 60]          # something always moves, so no picture is a repeat of the one before
    if car: x1, y1, x2, y2 = map(int, car); im[y1:y2, x1:x2] = (220, 20, 20)
    return im


class Red:
    name = "test-detector"
    def __call__(s, F, thr=0):
        out = []
        for f in F:
            m = (f[..., 0].astype(int) - f[..., 1] > 90).astype(np.uint8); n, _, q, _ = cv2.connectedComponentsWithStats(m); r = [[x, y, x + w, y + h, .9, 0, .9, 0, 0, 0, 0, 0, 0] for x, y, w, h, a in q[1:] if a > 900]; out.append(np.array(r, float).reshape(-1, 13))
        return out
    def things(s, frames=None, thr=0, size=None): return [np.zeros((0, 6))]


detect.for_video = lambda: Red()


def film(path, seconds, car, fps=10, road=lambda t: ROAD):
    c = V.Copy(path, 704, 396)
    for i in range(int(seconds * fps)): t = i / fps; c.add(t, scene(car(t), road(t), i), [])
    c.close()


def lanes(cam): p = store.ROOT / f"data/lanes/fixed/{cam}_0.json"; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(dict(by="fixed", lanes=LANES)))


def begin(**b):
    keep = study.spawn; study.spawn = lambda *a: None
    try: return study.create(b)
    finally: study.spawn = keep


def go(n): r = study.Run(n); r.go(); r.end.set(); time.sleep(1.2); return study.listing(store.db(), n)[0]


def clips(cam): return sorted((study.ROOT / f"data/clips/{cam}").rglob("*.mp4"))


def drive_in(a, b):          # comes from below, stands at the spot from a to b, drives on
    def car(t):
        y = 130 * max(0, 1 - (t - a + 3) / 3) if t < a else -150 * min(1, (t - b) / 3) if t > b else 0
        return None if t < a - 3 or t > b + 3 else [SPOT[0], SPOT[1] + y, SPOT[2], SPOT[3] + y]
    return car


def test_file():
    f = study.ROOT / "film.mp4"; study.FIRST, study.PIECE = 20, 20; film(f, 75, drive_in(10, 55))
    n = begin(source=str(f), name="=Test St", start="2026-07-06T08:59:30", tz="America/New_York", saving="results"); cam = study.listing(store.db(), n)[0]["camera"]; lanes(cam); s = go(n)
    assert s["state"] == "done" and s["pieces"] == 4 and abs(s["watched"] - 75) < 1.5, s
    assert not clips(cam) and s["video_bytes"] == 0, "results only must leave no video behind"
    g = results.Log(cam); B = [e for e in g.events if e["result"] == "blocking"]; assert len(B) == 1 and B[0]["lanes"] == [2] and abs(B[0]["seen"] - 45) < 4, [(e["result"], e["lanes"], e["seen"], e["why"]) for e in g.events]          # one stand over three pieces is one blockage
    r = g.summary(); bike = next(l for l in r["lanes"] if l["type"] == "bike"); assert abs(bike["blocked"]["share"] - 45 / 75) < .07 and r["dark"] < 2 and next(l for l in r["lanes"] if l["type"] == "travel")["blocked"]["n"] == 0
    assert [h["hour"] for h in r["hours"]] == [8, 9] and abs(r["hours"][0]["watched"] - 30) < 2, r["hours"]
    for w in ("blockages", "lanes", "hours"): T = list(csv.reader(io.StringIO(results.table([g], w).lstrip("\ufeff")))); assert len(T) > 1 and len({len(x) for x in T}) == 1 and not any(v == "'" for x in T for v in x) and T[1][0] == "'=Test St", T
    h = results.report(cam); assert "=Test St" in h and "data:image/jpeg" in h and "1 blockage," in h
    before = [(e["result"], e["first"], e["seen"]) for e in g.events]; subprocess.run([sys.executable, "-W", "ignore", "-m", "lanewatch.store", cam], cwd=study.ROOT, check=True); assert before == [(e["result"], e["first"], e["seen"]) for e in results.Log(cam).events], "judging again without the video must give the same"
    # the same time twice is refused; video that is cut off after a while; then deleted
    try: begin(source=str(f), camera=cam, start="2026-07-06T09:00:00"); assert 0, "the same time twice"
    except ValueError: pass
    n = begin(source=str(f), camera=cam, start="2026-07-07T08:00:00", saving="video", cut_min=.4); s = go(n); assert s["state"] == "done" and s["saving"] == "results" and "as set" in s["note"], s
    assert 23 <= s["video_seconds"] <= 27 and abs(s["watched"] - 75) < 1.5 and s["video_bytes"] == sum(p.stat().st_size for p in clips(cam)) > 0, s
    assert study.space()["used"] == s["video_bytes"]; b = len(results.Log(cam).events); study.change(n, "drop"); s = study.listing(store.db(), n)[0]; assert not clips(cam) and not s["video_bytes"] and len(results.Log(cam).events) == b
    # stopped by the user, then resumed: every second once
    n = begin(source=str(f), camera=cam, start="2026-07-08T08:00:00"); R = study.Run(n); real = R.piece; k = []
    def piece(*a):
        k.append(1)
        if len(k) == 2: study.change(n, "stop"); time.sleep(1.3)
        return real(*a)
    R.piece = piece; R.go(); R.end.set(); time.sleep(1.2); s = study.listing(store.db(), n)[0]; assert s["state"] == "done" and s["watched"] < 45, s
    keep = study.spawn; study.spawn = lambda *a: None; study.change(n, "resume"); study.spawn = keep; s = go(n); assert s["state"] == "done" and abs(s["watched"] - 75) < 2, s
    # no space for video: the analysis goes on without it
    study.put(study.LIMIT, dict(gb=.0001)); n = begin(source=str(f), camera=cam, start="2026-07-09T08:00:00", saving="video"); s = go(n); assert "space" in s["note"] and abs(s["watched"] - 75) < 1.5 and s["state"] == "done", s


def test_stills():
    """A camera with a new picture every second, asked twice as often: repeats, an outage, then turned away and back."""
    t0 = time.time(); asked = []
    class Cam(BaseHTTPRequestHandler):
        def log_message(s, *a): pass
        def do_GET(s):
            t = time.time() - t0; asked.append(t)
            if 26 < t < 33: s.send_response(503); s.send_header("Content-Length", "0"); return s.end_headers()
            n = int(t); im = scene(SPOT if 5 <= n <= 60 else None, OTHER if t > 50 else ROAD, n); b = cv2.imencode(".jpg", im[:, :, ::-1])[1].tobytes(); s.send_response(200); s.send_header("Content-Length", str(len(b))); s.end_headers(); s.wfile.write(b)
    w = HTTPServer(("127.0.0.1", 0), Cam); threading.Thread(target=w.serve_forever, daemon=True).start()
    for bad in (dict(every=.5), dict(every="nan")):
        try: begin(source=f"http://127.0.0.1:{w.server_port}/a.jpg", name="x", **bad); assert 0, bad
        except ValueError: pass
    n = begin(source=f"http://127.0.0.1:{w.server_port}/a.jpg", name="Stills", end_min=1.35, every=2); d = store.db()
    with d: d.execute("update studies set every=.5 where id=?", (n,))
    cam = study.listing(d, n)[0]["camera"]; lanes(cam); study.SILENT = 5; real = study.Turned.__init__
    def quick(s, step): real(s, step); s.n = 3; s.now = study.collections.deque(maxlen=3)
    study.Turned.__init__ = quick; s = go(n); w.shutdown(); g = results.Log(cam); r = g.summary(); assert s["state"] == "done" and s["pieces"] >= 3, s
    assert s["now"]["repeats"] > 5 and .8 < s["now"]["step"] < 1.3, s["now"]                  # repeated pictures are dropped, and the real rate is measured
    assert r["dark"] > 5, r["dark"]                                                             # the outage is time without pictures, not free road
    q = [t for t in asked if 15 < t < 25]; assert len(q) <= 16, "a camera that is slower than asked must be asked less often"
    assert len([t for t in asked if 26 < t < 33]) <= 6, "it must ask less often while the camera fails"
    assert r["turned"] > 5 and all(e["last"] < t0 + 62 for e in g.events), r                    # the other view isn't judged
    B = [e for e in g.events if e["result"] == "blocking"]; assert B and all(e["lanes"] == [2] for e in B) and sum(e["seen"] for e in B) < 48, [(e["result"], e["seen"]) for e in g.events]


def put_piece(cam, t, seconds, stands, model="a", video_=0, step=.2, bg=ROAD):
    """A recorded piece without video: stands are (from, to, box)."""
    key = datetime.fromtimestamp(t, timezone.utc).strftime("%Y%m%d/%H%M%S"); K = [dict(id=i, type="car", p=[.9, 0, 0, 0, 0, 0], score=.9, n=9, cut=False, still=True, move=300.0, size=80.0, t0=max(0, a - 2), t1=b + 2, stops=[[a, b, list(q)]], t=[max(0, a - 2), max(0, a - 1), *np.linspace(a, b, max(3, int(b - a))).tolist(), b + 1, b + 2], box=[[q[0], q[1] + 120, q[2], q[3] + 120], [q[0], q[1] + 60, q[2], q[3] + 60], *[list(q)] * max(3, int(b - a)), [q[0], q[1] - 60, q[2], q[3] - 60], [q[0], q[1] - 120, q[2], q[3] - 120]]) for i, (a, b, q) in enumerate(stands)]
    V.keep(cam, key, dict(status="ok", size=[704, 396], seconds=seconds, frames=99, long=True, tracks=K, things=[], gaps=[], step=step, model=model), bg); d = store.db()
    if stands and stands[0][1] - stands[0][0] > .6 * seconds: im = bg.copy(); x1, y1, x2, y2 = map(int, stands[0][2]); im[y1:y2, x1:x2] = (220, 20, 20); cv2.imwrite(str(study.ROOT / f"data/tracks/{cam}/{key}.jpg"), im[:, :, ::-1])          # the kept picture shows the vehicle, as it does with real footage
    with d: d.execute("insert or replace into pieces values(?,?,?,?,?,?,?,?,?,?)", (cam, key, 1, t, seconds, "[]", step, model, video_, 0))
    d.close()


def test_redesign():
    """MADE-UP DATA: a street where the bike lane is blocked a third of the time before a redesign and hardly ever after it."""
    T = lambda s: datetime.fromisoformat(s + "-04:00").timestamp()
    # many short stops at one place may be a light, so they are "can't tell". When that differs between the sides, the comparison must not look like a finding
    cam = "own_s_made_up_2"; study.save_street(cam, name="Made-up test street 2", clock=True, drive="right", tz="America/New_York", about=""); lanes(cam)
    for day in (6, 7, 8, 13, 14, 15):
        for i in range(14): put_piece(cam, T(f"2026-07-{day:02d}T08:00:00") + 300 * i, 299.5, [(60, 160, SPOT)] if day < 10 else [(60, 85, SPOT)] if i % 12 == 0 else [])
    study.redesign(cam, "2026-07-10T00:00", ""); store.rebuild(cam); c = results.compare(cam); q = next(r for r in c["rows"] if r["type"] == "bike"); assert q["before"]["unsure"] > .3 and not q["clear"] and any("can't tell" in w for w in c["warn"]) and "can't" in c["say"], c
    cam = "own_s_made_up"; study.save_street(cam, name="Made-up test street", clock=True, drive="right", tz="America/New_York", about=""); lanes(cam)
    for day in (6, 7, 8, 13, 14, 15):
        for i in range(24): a = 40 + (i * 37 + day * 11) % 90; y = (i * 53 + day * 29) % 200 - 100; q = [SPOT[0], SPOT[1] + y, SPOT[2], SPOT[3] + y]; put_piece(cam, T(f"2026-07-{day:02d}T08:00:00") + 300 * i, 299.5, ([(20, 230, q)] if i % 2 else []) if day < 10 else [(a, a + 25, q)] if i % 12 == 0 else [])
    print(store.rebuild(cam)); one = results.Log(cam); print("WHY", {(e["result"], e["why"], round(e["seen"])) for e in one.events}); n = len(one.events); assert store.sides(cam)[0][0] is None and n
    for bad in ("soon", ""):
        try: study.redesign(cam, bad, ""); assert 0
        except ValueError: pass
    study.redesign(cam, "2026-07-10T00:00", "Protected bike lane"); print(store.rebuild(cam)); S = store.sides(cam); assert [x[0] for x in S] == ["before", "after"] and {l["id"] for l in S[1][4]} == {101, 102}
    c = results.compare(cam); q = next(r for r in c["rows"] if r["type"] == "bike"); assert c["ok"] and q["clear"] and q["change"] < -.25 and abs(q["before"]["share"] - .35) < .05 and q["after"]["share"] < .03, q
    assert 5 < q["before"]["hours"] < 6.2 and 5 < q["before"]["rate"] < 7 and any("copy" in w for w in c["warn"]) and "less" in c["say"] and "caus" not in c["say"], c
    assert len(results.Log(cam, "before").events) + len(results.Log(cam, "after").events) == n
    # lanes of its own: after, the bike lane is gone. The time before isn't touched
    b = [(e["first"], e["result"]) for e in results.Log(cam, "before").events]; study.put(store.after_file(cam), dict(by="user", view="0", lanes=[{**LANES[0], "id": 101}])); store.rebuild(cam); c = results.compare(cam); q = next(r for r in c["rows"] if r["type"] == "bike"); assert q["after"] is None and "change" not in q and b == [(e["first"], e["result"]) for e in results.Log(cam, "before").events]
    study.fresh_lanes(cam)
    # the date is moved: everything lands on one side, and that is said
    study.redesign(cam, "2026-07-14T00:00", ""); store.rebuild(cam); assert results.Log(cam, "before").summary()["days"] == 4 and any("day" in w for w in results.compare(cam)["warn"])
    study.redesign(cam, "2026-08-01T00:00", ""); store.rebuild(cam); c = results.compare(cam); assert "no footage from after" in c["say"]
    # too little, unlike times, another detector
    study.redesign(cam, "2026-07-10T00:00", ""); d = store.db()
    with d: d.execute("update pieces set model='b' where camera=? and t>?", (cam, T("2026-07-10T00:00:00")))
    store.rebuild(cam); c = results.compare(cam); assert any("different detectors" in w for w in c["warn"]) and c["redo"] is False
    for k in (6, 7, 8): put_piece(cam, T(f"2026-07-{k + 10:02d}T20:00:00"), 299, [])
    keep = {p["key"] for p in results.Log(cam, "after").pieces if p["t"] < T("2026-07-16T00:00:00")}
    for k in keep: (study.ROOT / f"data/tracks/{cam}/{k}.json").unlink()
    with d: [d.execute("delete from pieces where camera=? and key=?", (cam, k)) for k in keep]
    f = study.ROOT / f"data/views/{cam}/clips.json"; f.write_text(json.dumps({k: v for k, v in json.loads(f.read_text()).items() if k not in keep})); store.rebuild(cam); c = results.compare(cam); assert "Nothing to compare" in c["say"] and any("share no half hour" in w for w in c["warn"]), c["say"]
    assert "Before and after" in results.report(cam); study.redesign(cam, None, None); store.rebuild(cam); assert len(store.sides(cam)) == 1 and results.compare(cam)["ok"] is False
    # a new camera view after the redesign
    study.redesign(cam, "2026-07-10T00:00", ""); put_piece(cam, T("2026-07-20T08:00:00"), 299, [(50, 150, SPOT)], bg=OTHER); store.rebuild(cam); assert results.Log(cam, "after").summary()["turned"] > 290
    study.find_after = lambda c: study.put(store.after_file(c), dict(by="user", view="1", lanes=[{**l, "id": l["id"] + 100} for l in LANES])); study.adopt(cam); store.rebuild(cam); g = results.Log(cam, "after"); assert g.view == "1" and sum(e["result"] == "blocking" for e in g.events) == 1 and any("another view" in w for w in results.compare(cam)["warn"])


def test_rules():
    assert results.minus([[0, 10], [5, 20]], [[3, 4], [15, 30]]) == [[0, 3], [4, 15]] and V.holes([0, .2, .4, 9, 9.2], .2) == [[.4, 9]] and V.holes([0, 15, 30, 90], 15) == [[30, 90]]
    assert study.kind_of("https://x/y.jpg?a=1") == "stills" and study.kind_of("rtsp://x/y") == "stream" and study.kind_of("C:/a.mp4") == "file"
    for b in (dict(source=""), dict(source="C:/none.mp4", name="a"), dict(source="--help", name="a"), dict(source="ftp://a/b.jpg", kind="stills", name="a"), dict(source="http://a/b.jpg", name=""), dict(source="http://a/b.jpg", name="a", end_min=-1)):
        try: begin(**b); assert 0, b
        except ValueError: pass
    assert study.alive(os.getpid()) and not study.alive(999999); f = study.DIR / "x.lock"; study.DIR.mkdir(parents=True, exist_ok=True); f.write_text("999999"); t = time.time()
    with study.alone("x"): assert f.read_text() == str(os.getpid()) and time.time() - t < 1          # a dead one's lock is taken over
    assert not f.exists(); now = []; 
    def turn():
        with study.alone("x"): now.append(1); assert len(now) == 1; time.sleep(.2); now.pop()
    P = [threading.Thread(target=turn) for _ in range(3)]; [p.start() for p in P]; [p.join() for p in P]; assert not now and time.time() - t > .6
    assert study.memory() is None or 0 < study.memory() < 5000; study.memory = lambda: 3.0
    try: study.room([], "file"); assert 0
    except ValueError: study.memory = lambda: 20.0
    W = lambda *k: [dict(kind=x, state="running") for x in k] + [dict(kind="file", state="done")]; study.room(W("stills", "stills", "stills"), "stills"); study.room(W("file", "stills"), "stills"); study.room(W("stream"), "file")
    for L, k in ((W("file", "stream"), "stills"), (W(*["stills"] * 4), "stills"), (W("file", "stills"), "file")):
        try: study.room(L, k); assert 0, k
        except ValueError: pass
    f = study.ROOT / "a.mp4"; film(f, 12, lambda t: None); a = [t for t, _ in video.frames(f, 10)]; s = study.File(f, 1000.0, 6.0); b = []
    while x := s.get(): b.append(x[0] - 1000)
    assert abs(b[0] - 6) < .11 and abs(b[-1] - a[-1]) < .11 and len(b) == len([t for t in a if t >= 5.95]), (b[:3], b[-1], a[-3:], len(b), len(a))
    t = study.Turned(.1); assert not any(t(i, scene(SPOT if i % 9 < 4 else None, ROAD, i)) for i in range(60)) and any(t(60 + i, scene(None, OTHER, i)) for i in range(60))
    class Busy:
        name = "x"; n = 0
        class t:
            class cuda: empty_cache = staticmethod(lambda: None)
        def __call__(s, F, thr=0): s.n += 1; return [1] if s.n == 2 else exec("raise RuntimeError('busy')")
    said = []; assert study.Patient(Busy(), said.append)([0], thr=.1) == [1] and said[0].startswith("The graphics card is busy") and said[-1] == ""


globals()["test_" + sys.argv[1]]()
