"""The log. One SQLite file, data/lanewatch.db, rebuilt per camera from the track files and the current lanes.

looks   every clip or video: time, usable or not, seconds, how much of each lane could be seen
passes  vehicles that went through a lane
stops   what stood in a clip, with the verdict and the facts
studies an analysis that the user started, and what to keep of it (study.py). rebuild leaves this table and the next two alone
pieces  the parts of a recording: stretches without pictures, the detector used, and whether the video was kept
redesigns  when a street was rebuilt. From then on it has lanes of its own, numbered from 101
events  blockages and other stands as the reader sees them: stops of one vehicle joined over consecutive looks
Times: `first`..`last` is when it was seen standing. It began between `begin_lo` and `first`, and ended between `last` and `end_hi`.
"""
import functools, hashlib, json, math, os, sqlite3, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path
import av, cv2, numpy as np
from . import events as E, lanes as L
from .background import main_view
from .ground import Ground

ROOT = Path(__file__).resolve().parent.parent
DB = Path(os.environ.get("LANE_DB", ROOT / "data/lanewatch.db"))
SCHEMA = """
create table if not exists looks(camera text, key text, t real, seconds real, status text, view int, long int, seen text, primary key(camera, key));
create table if not exists passes(camera text, key text, t real, lane int, type text, dir int, kmh real);
create table if not exists stops(id integer primary key, camera text, key text, a real, b real, lane int, lanes text, type text, box text, verdict text, why text, conf real, facts text, cover text, event int, raw text);
create table if not exists events(id integer primary key, camera text, lane int, lanes text, type text, verdict text, why text, conf real, first real, last real, begin_lo real, end_hi real, looks int, same text, key text, box text, facts text);
create table if not exists checks(camera text, first real, lane int, box text, answer text, note text, at real);
create table if not exists studies(id integer primary key, camera text, name text, source text, kind text, every real, saving text, cut_min real, cut_mb real, end_min real, made real, started real, ended real, state text, note text, clock int);
create table if not exists pieces(camera text, key text, study int, t real, seconds real, gaps text, step real, model text, video int, bytes int, primary key(camera, key));
create table if not exists redesigns(camera text primary key, at real, note text, made real);
create index if not exists p1 on passes(camera, t); create index if not exists s1 on stops(camera, key); create index if not exists e1 on events(camera, first);
"""
def tracks(cam, key):
    """The vehicles of one clip. TRACKS_FROM names a folder with other ones to try, for example from another detector."""
    p = ROOT / os.environ.get("TRACKS_FROM", "-") / cam / f"{key}.json"; return p if p.exists() else ROOT / f"data/tracks/{cam}/{key}.json"


def ground_file(cam, v):
    """The size of the street. Lanes that are only being tried out (LANES_FROM) may bring their own, because lanes help to measure it."""
    p = ROOT / os.environ.get("LANES_FROM", "-") / f"ground_{cam}_{v}.json"; return p if p.exists() else ROOT / f"data/views/{cam}/ground_{v}.json"


CODE = "".join(hashlib.md5((Path(__file__).parent / f).read_bytes()).hexdigest() for f in ("events.py", "ground.py", "lanes.py", "things.py"))
GAP = 13 * 60             # two looks further apart than this are not joined


def db():
    c = sqlite3.connect(DB, timeout=30); c.row_factory = sqlite3.Row; c.executescript(SCHEMA); return c


def when(key, cam=None):
    """Start of a clip in seconds. London clips carry their time; plain video starts at a made-up day zero, one after another."""
    d, t = key.split("/")
    if d == "long":
        f = ROOT / f"data/tracks/{cam}/starts.json"; s = json.loads(f.read_text()) if f.exists() else {}
        if t not in s: s[t] = max([v[0] + v[1] for v in s.values()], default=0) + 3600 * bool(s); s[t] = [s[t], json.loads((tracks(cam, key)).read_text())["seconds"]]; f.write_text(json.dumps(s))
        return float(s[t][0])
    return datetime.strptime(d + t, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc).timestamp() - (0 if cam and cam.startswith("own_") else 10)


def lanes_for(cam, v=None):
    """Lanes in use for the main view: fixed by hand, else found by the system."""
    v = v or main_view(cam)[0]
    if os.environ.get("LANES_FROM"):                         # for tests: another folder of lane files
        p = ROOT / os.environ["LANES_FROM"] / f"{cam}_{v}.json"; return (json.loads(p.read_text())["lanes"], "test") if p.exists() else (None, None)
    for where in ("fixed", "auto"):
        p = ROOT / f"data/lanes/{where}/{cam}_{v}.json"
        if p.exists(): j = json.loads(p.read_text()); return j["lanes"], where
    return None, None


AFTER = 100               # lanes of a redesigned street have numbers above this


def redesign(cam):
    """When the street was rebuilt: dict(at, note), or None."""
    d = db(); r = d.execute("select at,note,made from redesigns where camera=?", (cam,)).fetchone(); d.close(); return dict(r) if r else None


def base(i):
    """A street that was rebuilt has two sides, asked for as <camera>.before and <camera>.after. Returns (camera, side or None)."""
    for s in ("before", "after"):
        if i.endswith("." + s): return i[:-len(s) - 1], s
    return i, None


def after_file(cam): return ROOT / f"data/lanes/after/{cam}.json"


def sides(cam):
    """The periods with lanes of their own: [(side, from, to, view, lanes, where the lanes come from)]. One period when the street wasn't rebuilt."""
    v = main_view(cam)[0]; ln, src = lanes_for(cam, v); r = None if os.environ.get("LANES_FROM") else redesign(cam)
    if not r: return [(None, -math.inf, math.inf, v, ln, src)]
    f = after_file(cam); j = json.loads(f.read_text()) if f.exists() else {}
    return [("before", -math.inf, r["at"], v, ln, src), ("after", r["at"], math.inf, str(j.get("view", v)), j.get("lanes"), j.get("by"))]


def still(cam, key):
    a = cv2.imread(str(ROOT / f"data/tracks/{cam}/{key}.jpg")); return None if a is None else a


def alike(A, a, Ha, B, b, Hb):
    """Is the same vehicle standing there in two looks? Compares place, size and picture. Returns 0..1."""
    x, y = np.array(a, float), np.array(b, float); s = min(x[2] - x[0], x[3] - x[1]); d = np.abs(x - y)
    if d.max() > max(3.5, .10 * s): return 0.0
    if A is None or B is None: return .4
    A = cv2.warpAffine(A, np.float32(Ha).reshape(2, 3), A.shape[1::-1]) if Ha else A; B = cv2.warpAffine(B, np.float32(Hb).reshape(2, 3), B.shape[1::-1]) if Hb else B
    q = np.clip(((x + y) / 2).round().astype(int), 0, None); p, r = A[q[1]:q[3], q[0]:q[2]].astype("f4"), B[max(q[1] - 3, 0):q[3] + 3, max(q[0] - 3, 0):q[2] + 3].astype("f4")
    if min(p.shape[:2]) < 6 or r.shape[0] < p.shape[0] or r.shape[1] < p.shape[1]: return .4
    m = cv2.matchTemplate(r, p, cv2.TM_CCOEFF_NORMED).max(); col = np.abs(p.mean((0, 1)) / (p.mean() + 1) - r.mean((0, 1)) / (r.mean() + 1)).max()
    return float(np.clip((m - .45) / .4, 0, 1) * np.clip(1.6 - col * 8, 0, 1))


def driven(cam, v, C, shape):
    """How many vehicles have driven over each spot of the road, all clips together."""
    n = np.zeros(shape, np.uint16)
    for key, c in C.items():
        p = tracks(cam, key)
        if str(c.get("view")) != str(v) or not p.exists(): continue
        for k in json.loads(p.read_text()).get("tracks", []):
            if k["move"] < 1.2 * k["size"] or k["type"] in ("bicycle", "motorcycle") or k["score"] < .4: continue
            B = E.warp(np.array(k["box"]), c.get("H")); w = B[:, 2] - B[:, 0]; x = (B[:, 0] + B[:, 2]) / 2; m = np.zeros(shape, np.uint8)
            a = np.stack([np.stack([x - .25 * w, B[:, 3] - 1], 1), np.stack([x + .25 * w, B[:, 3] - 1], 1)], 1)
            for i in range(len(a) - 1):
                if np.abs(a[i + 1] - a[i]).max() < 90: cv2.fillConvexPoly(m, cv2.convexHull(np.float32(np.r_[a[i], a[i + 1]])).astype(np.int32), 1)
            n += m
    return n


@functools.lru_cache(maxsize=2)
def pictures(f, step=.24):
    """A short clip as (time, picture), about four a second."""
    out = []
    try:
        with av.open(f) as c:
            s = c.streams.video[0]; s.thread_type = "AUTO"; t0 = float((s.start_time or 0) * s.time_base)
            for x in c.decode(s):
                if not out or x.time - t0 - out[-1][0] >= step: out.append((x.time - t0, x.to_ndarray(format="bgr24")))
    except Exception: pass
    return out


def moment(cam, key, t):
    """The picture at one moment of a video, for vehicles that stood too briefly to show in its typical picture."""
    f = ROOT / f"data/clips/{cam}/{key}.mp4"
    if not f.exists(): return None
    if cam[:2] == "00":                                     # a short clip is read once, not again for every moment
        P = pictures(str(f)); return min(P, key=lambda p: abs(p[0] - t))[1] if P else None
    try:
        with av.open(str(f)) as c:
            s = c.streams.video[0]; t0 = float((s.start_time or 0) * s.time_base); c.seek(int((t + t0) / s.time_base), stream=s)
            for x in c.decode(s):
                if x.time - t0 >= t - .06: return x.to_ndarray(format="bgr24")
    except Exception: pass
    return None


def paint(box, pic, H, bg, over, weak=False):
    """True if a 'standing vehicle' is really the bare road: it looks like the empty-road picture and others have driven right over it.
    weak: the detector was in doubt, and the empty-road picture comes from hours of footage, so no vehicle is in it."""
    return driven_there(box, over, weak) and bare(box, pic, H, bg)


def driven_there(box, over, weak=False):
    b = np.clip(np.round(box).astype(int), 0, None); f = over[max(b[3] - max(3, (b[3] - b[1]) // 4), 0):b[3], b[0] + (b[2] - b[0]) // 4:b[2] - (b[2] - b[0]) // 4]
    return bool(f.size) and bool(np.median(f) >= 2 or weak)


def bare(box, pic, H, bg):
    """Does this place look like the empty road?"""
    if pic is None: return False
    b = np.clip(np.round(box).astype(int), 0, None)
    A = cv2.warpAffine(pic, np.float32(H).reshape(2, 3), pic.shape[1::-1]) if H else pic; p = A[b[1]:b[3], b[0]:b[2]].astype("f4"); q = bg[max(b[1] - 2, 0):b[3] + 2, max(b[0] - 2, 0):b[2] + 2].astype("f4")
    if min(p.shape[:2]) < 4 or q.shape[0] < p.shape[0] or q.shape[1] < p.shape[1]: return False
    return float(cv2.matchTemplate(q, p, cv2.TM_CCOEFF_NORMED).max()) > .82 or float(np.abs(p - cv2.resize(q, p.shape[1::-1])).mean()) < 7


def side_picture(cam, side, v, C):
    """The empty road of one side of a redesign, from its own recordings: the markings may have changed."""
    f = ROOT / f"data/views/{cam}/{side}.png"; K = sorted(k for k, c in C.items() if str(c.get("view")) == str(v)); K = K[::max(1, len(K) // 30)]
    S = [cv2.warpAffine(x, np.float32(C[k]["H"]).reshape(2, 3), x.shape[1::-1], borderMode=cv2.BORDER_REPLICATE) if C[k].get("H") else x for k in K if (x := cv2.imread(str(tracks(cam, k).with_suffix(".jpg")))) is not None]
    if not S: return ROOT / f"data/views/{cam}/{v}.png"
    cv2.imwrite(str(f), np.median(np.stack([x for x in S if x.shape == S[0].shape]), 0).astype(np.uint8)); return f


class Road:
    """What a stand looked like in the video, so that the log stays the same once the video is gone. Kept only for analyses (study.py)."""
    def __init__(s, cam): s.f = ROOT / f"data/state/road/{cam}.json"; s.on = cam.startswith("own_s_"); s.d = json.loads(s.f.read_text()) if s.on and s.f.exists() else {}; s.new = False
    def look(s, key, box, a, b, see):
        """see(): is it the bare road, at up to three moments. Asked once, as long as the video exists."""
        if not s.on: return see()
        for q in s.d.get(key, []):
            if abs(q[0] - a) < 1 and abs(q[1] - b) < 1 and max(abs(x - y) for x, y in zip(q[2], box)) < 3: return q[3]
        r = see()
        if r is None: return [False]
        s.d.setdefault(key, []).append([a, b, [round(float(x), 1) for x in box], [bool(x) for x in r]]); s.new = True; return r
    def keep(s):
        if s.new: s.f.parent.mkdir(parents=True, exist_ok=True); t = s.f.with_suffix(f".{os.getpid()}.tmp"); t.write_text(json.dumps(s.d)); os.replace(t, s.f)


def rebuild(cam, v=None):
    """Judge every processed clip of a camera again with the lanes in use, and join stops into events. Each side of a redesign with its own lanes."""
    if v or os.environ.get("LANES_FROM"): return rebuild_side(cam, v or main_view(cam)[0], *lanes_for(cam, v))
    S = sides(cam)
    if len(S) == 1: return rebuild_side(cam, S[0][3], S[0][4], S[0][5])
    return cam, "; ".join(f"{s}: " + str(rebuild_side(cam, w, ln, src, s, a, b)[-1]) for s, a, b, w, ln, src in S)


def clear(d, cam, side, C):
    """Takes out what was logged before, for the whole camera or for the clips of one side. The caller writes the new log in the same step, so nobody ever reads an empty one."""
    for tb in ("looks", "passes", "stops", "events"):
        if side is None: d.execute(f"delete from {tb} where camera=?", (cam,))
        else: d.executemany(f"delete from {tb} where camera=? and key=?", [(cam, k) for k in C])


def rebuild_side(cam, v, ln, src, side=None, since=-math.inf, until=math.inf):
    t0 = time.time(); C = {k: c for k, c in main_view(cam)[1].items() if side is None or tracks(cam, k).exists() and since <= when(k, cam) < until}
    if not ln:
        if cam.startswith("own_s_"):          # what was filmed is listed all the same, so that the user can draw the lanes over it
            d = db(); clear(d, cam, side, C); R = [(k, c, json.loads(tracks(cam, k).read_text())["seconds"]) for k, c in C.items() if tracks(cam, k).exists()]
            with d: d.executemany("insert or replace into looks values(?,?,?,?,?,?,?,?)", [(cam, k, when(k, cam), n, "ok" if str(c.get("view")) == str(v) else "turned", c.get("view"), 1, "{}") for k, c, n in R])
            d.close()
        return cam, "no lanes"
    road = Road(cam); bg_file = side_picture(cam, side, v, C) if side else ROOT / f"data/views/{cam}/{v}.png"
    if not bg_file.exists(): return cam, "no picture of this view yet"
    vd = ROOT / f"data/views/{cam}"; gf = ground_file(cam, v); q = json.loads(gf.read_text()) if gf.exists() else None; looks = []; cf = ROOT / ("data/state/judged_test" if os.environ.get("LANES_FROM") else "data/state/judged") / f"{cam}{'.' + side if side else ''}.json"; sig = hashlib.md5((json.dumps([ln, q]) + CODE).encode()).hexdigest(); old = json.loads(cf.read_text()) if cf.exists() else {}; old = old["r"] if old.get("sig") == sig else {}; new = {}
    for key, c in C.items():
        p = tracks(cam, key)
        if not p.exists() and c.get("status") in ("ok", "poor"): continue                  # not processed yet
        t = when(key, cam); usable = p.exists() and str(c.get("view")) == str(v)
        r = dict(status=c.get("status") if c.get("view") is None and c.get("status") != "ok" else "turned") if not usable else None
        ck = f"{key} {c.get('H')} {p.stat().st_mtime if p.exists() else 0}"
        if usable and ck in old: r = new[ck] = old[ck]
        elif usable:
            sz = json.loads(p.read_text()).get("size"); G = Ground(q["f"], q["a"], q["h"], *sz, **{k: q[k] for k in ("roll", "err", "n", "scale_sd", "marks", "after", "marks_sd") if k in q}) if q and sz else None; r = E.one(p, c, ln, G, cam[:2] == "00"); r = new[ck] = json.loads(json.dumps(r, default=float))
        looks.append((t, key, c, r))
    cf.parent.mkdir(parents=True, exist_ok=True); cf.write_text(json.dumps(dict(sig=sig, r=new)))
    bg = cv2.imread(str(bg_file)); over = driven(cam, v, C, bg.shape[:2]); looks.sort(key=lambda x: x[0]); d = db(); kind = {l["id"]: l["type"] for l in ln}
    ts = [when(k, cam) for k, c in C.items() if str(c.get("view")) == str(v)]; hours = len(ts) >= 10 and max(ts) - min(ts) > 3 * 3600 or cam == "street_scene" and len(ts) >= 3
    with d:
        clear(d, cam, side, C)
        open_, done = [], []; prev = None
        for t, key, c, r in looks:
            ok = r["status"] in ("ok", "poor") and "stops" in r; long = r.get("long", False)
            d.execute("insert or replace into looks values(?,?,?,?,?,?,?,?)", (cam, key, t, r.get("seconds"), r["status"], c.get("view"), int(long), json.dumps(r.get("seen", {}))))
            if not ok: continue
            d.executemany("insert into passes values(?,?,?,?,?,?,?)", [(cam, key, t + p["t"], p["lane"], p["type"], p["dir"], p["kmh"]) for p in r["passes"]])
            pic = still(cam, key); used = set(); nxt = []
            for s in r["stops"]:
                short = s["b"] - s["a"] < .6 * (r.get("seconds") or 1)
                if s["verdict"] != "allowed" and not s["facts"].get("thing"):          # a passing car can hide the paint for a moment, so a short stand is looked at three times
                    bx = np.array(s["box"])
                    def see():
                        I = [moment(cam, key, s["a"] + q * (s["b"] - s["a"])) for q in (.2, .5, .8)] if short else [pic]
                        return [bare(bx, x, c.get("H"), bg) for x in I] if any(x is not None for x in I) else None
                    if driven_there(bx, over, hours and s["score"] < .6 and kind[s["lane"]] not in ("parking", "loading")) or road.on:
                        I = road.look(key, bx, s["a"], s["b"], see) or [False]
                        if sum(I) > len(I) / 2 and driven_there(bx, over, hours and s["score"] < .6 and kind[s["lane"]] not in ("parking", "loading")): continue
                best = (0, None); on = long and prev is not None and t - prev < 5 and s["a"] < 5          # recorded without a break: what stood at the end of one piece still stands at the start of the next
                for e in open_:
                    if on and id(e) not in used and e["long"] and prev - e["last"] < 5 and bool(s["facts"].get("thing")) == e["thing"]:
                        a = E.overlap(s["box"], e["box"])
                        if a > max(.5, best[0]): best = (a, e); continue
                    if id(e) in used or bool(s["facts"].get("thing")) != e["thing"] or s["type"] in ("motorcycle", "bus") or t - e["last"] > GAP or s["facts"]["moved_before"] or e["end_seen"]: continue
                    a = alike(e["pic"], e["box"], e["H"], pic, s["box"], c.get("H"))
                    if s["facts"]["roof"] and a < .8: a = 0
                    if a > best[0]: best = (a, e)
                a, e = best
                if e is not None and a > .35:
                    used.add(id(e)); e["n"] += 1; e["sure"] = min(e["sure"], a); e["last"] = t + s["b"]; e["end_seen"] = s["facts"]["moved_after"]
                    e.update(pic=pic, H=c.get("H"), box=s["box"]); e["stops"].append(s); nxt.append(e)
                else:
                    e = dict(first=t + s["a"], last=t + s["b"], begin=t + s["a"] if s["facts"]["moved_before"] else (prev if prev is not None and t - prev < GAP else None), end=None, end_seen=s["facts"]["moved_after"], n=1, sure=1.0,
                             pic=pic, H=c.get("H"), box=s["box"], stops=[s], key=key, long=long, thing=bool(s["facts"].get("thing"))); nxt.append(e)
                s["key"], s["ev"] = key, e
            for e in open_:
                if id(e) not in used: e["end"] = e["last"] if e["end_seen"] else t; done.append(e)
            open_ = nxt; prev = t + r["seconds"]
        for e in open_: e["end"] = e["last"] if e["end_seen"] else None; done.append(e)
        every, done = done, [e for e in done if not e["thing"]]
        for e in every:
            if e["thing"]: s = max(e["stops"], key=lambda s: (s["verdict"] == "blocking", s["conf"])); e.update(best=s, same="yes" if e["n"] == 1 or e["sure"] > .6 else "maybe", verdict=s["verdict"], why=s["why"], conf=s["conf"], lanes=s["lanes"])          # a cone says nothing about queues or parking
            else: join(e, kind)
        against = spoken_for(ln, over, bg); rows(done, kind, against)
        habits(done, kind, [t for t, _, _, r in looks if r["status"] in ("ok", "poor") and "stops" in r], ln, against, sum(r["seconds"] for *_, r in looks if r.get("long") and "stops" in r)); settled(cam, done, ln); done = every
        for n, e in enumerate(done):
            s = e["best"]
            cur = d.execute("insert into events(camera,lane,lanes,type,verdict,why,conf,first,last,begin_lo,end_hi,looks,same,key,box,facts) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (cam, s["lane"], json.dumps(e["lanes"]), s["type"], e["verdict"], e["why"], e["conf"], e["first"], e["last"], e["begin"], e["end"], e["n"], e["same"], s["key"], json.dumps(s["box"]), json.dumps(s["facts"])))
            d.executemany("insert into stops(camera,key,a,b,lane,lanes,type,box,verdict,why,conf,facts,cover,event,raw) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          [(cam, x["key"], x["a"], x["b"], x["lane"], json.dumps(e["lanes"]), s["type"], json.dumps(x["box"]), e["verdict"], x["why"] if x["verdict"] == e["verdict"] else e["why"], x["conf"], json.dumps(x["facts"]), json.dumps(x["cover"]), cur.lastrowid, json.dumps(np.round(E.unwarp(x["box"], C[x["key"]].get("H")), 1).tolist())) for x in e["stops"]])
    road.keep()
    return cam, src, f"{len(looks)} looks, {len(done)} stands, {sum(e['verdict'] == 'blocking' for e in done)} blockages, {time.time()-t0:.1f}s"


def rows(done, kind, against=lambda e: False):
    """Three or more vehicles that stay in line, one behind the other, are a row of parked vehicles: parking is probably allowed there."""
    P = [e for e in done if e["last"] - e["first"] > (45 if e["long"] else 200) and e["best"]["type"] != "bus" and kind[e["best"]["lane"]] not in ("parking", "loading")]; near = {}
    for e in P:
        near[id(e)] = [o for o in P if o is not e and min(e["last"], o["last"]) - max(e["first"], o["first"]) > (40 if e["long"] else 100) and close(e["box"], o["box"])]
    for e in P:
        g = {id(e)}; q = [e]
        while q:
            for o in near[id(q.pop())]:
                if id(o) not in g: g.add(id(o)); q.append(o)
        if len(g) >= 3 and e["verdict"] == "blocking" and kind[e["best"]["lane"]] == "travel" and not against(e): e.update(verdict="unsure", why="one of a row of standing vehicles, so parking may be allowed here", conf=.45)


def habits(done, kind, times=(), lanes=(), against=lambda e: False, watched=0):
    """What many looks teach about a spot. Where different vehicles keep stopping first in line there is probably a light, and a
    'bike lane' found by the system where cars keep stopping is probably something else."""
    cars = [e for e in done if e["best"]["type"] not in ("motorcycle", "bicycle")]
    # a spot where buses stand in three or more looks and other vehicles hardly ever do is a bus stop, marked or not
    P = [(e["best"]["type"] == "bus", x["key"], (x["box"][0] + x["box"][2]) / 2, x["box"][3]) for e in cars for x in e["stops"]]
    for e in cars:
        if e["best"]["type"] != "bus" or e["verdict"] not in ("unsure", "waiting") or e["long"]: continue
        b = e["best"]["box"]; near = [(q, k) for q, k, x, y in P if np.hypot(x - (b[0] + b[2]) / 2, y - b[3]) < .5 * (b[2] - b[0])]
        n, o = len({k for q, k in near if q}), len({k for q, k in near if not q})
        if n >= 3 and o <= .35 * n: e.update(verdict="bus_stop", why=f"buses stood here in {n} looks and other vehicles in {o}, so this is probably a bus stop", conf=.7)
    guess = {l["id"] for l in lanes if l.get("by") in ("found", "traffic", "paths")}
    for e in cars:          # the system's own guess that a strip is for parking is no proof that parking is allowed there
        if e["verdict"] == "allowed" and kind[e["best"]["lane"]] in ("parking", "loading") and (e["best"]["facts"].get("doubt") or e["best"]["lane"] in guess): e.update(verdict="regular", why="it stands in what looks like a parking strip. Whether parking is allowed there isn't certain", conf=.5)
    # a lane that is probably a bike lane, but not for certain: the log must say so, or a lane blocked all day would disappear in "can't tell"
    M = [e for e in cars if e["best"]["facts"].get("maybe") and e["verdict"] in ("blocking", "unsure") and not e["long"]]
    for e in M:
        if e["n"] > 1 or len({o["key"] for o in M if o["best"]["lane"] == e["best"]["lane"]} - {e["key"]}) >= 3: e.update(verdict="regular", why="this looks like a bike lane, but that isn't certain. If it is one, this vehicle blocks it", conf=.5, lanes=[e["best"]["lane"]])
    regular(cars, kind, times, lanes, against); regular_long(cars, kind, watched, lanes, against); stop_line(cars, kind, watched); green(cars, kind, watched)
    for e in cars:
        if e["verdict"] != "blocking" or e["long"]: continue
        s = e["best"]; l = s["lane"]; w = e["box"][2] - e["box"][0]; f = np.array([(e["box"][0] + e["box"][2]) / 2, e["box"][3]])
        if kind[l] not in ("travel", "bus") or e["last"] - e["first"] > 900: continue
        same = {o["key"] for o in cars if o is not e and o["key"] not in {x["key"] for x in e["stops"]} and o["last"] - o["first"] < 400 and np.hypot(*(np.array([(o["box"][0] + o["box"][2]) / 2, o["box"][3]]) - f)) < .5 * w}
        if len(same) >= 3: e.update(verdict="unsure", why=f"other vehicles stopped at this spot in {len(same)} other looks, so there may be a light", conf=.4)


def stop_line(cars, kind, watched):
    """In long video: where many different vehicles make short stops at the very same place, there is a light or a stop line, so one more short stop there is
    probably a wait. A stay much longer than theirs, and a vehicle that stands squarely in a bike lane, are not excused."""
    if watched < 900: return
    long_ = [e for e in cars if e["long"]]; T = np.array([e["last"] - e["first"] for e in long_]); B = np.array([e["box"] for e in long_], float).reshape(-1, 4)
    for i, e in enumerate(long_):
        l = e["best"]["lane"]
        if e["verdict"] != "blocking" or T[i] > 300 or kind[l] == "bike" and e["best"]["cover"].get(l, e["best"]["cover"].get(str(l), 1)) >= .7: continue
        w = np.minimum(B[:, 2], B[i, 2]) - np.maximum(B[:, 0], B[i, 0]); h = np.minimum(B[:, 3], B[i, 3]) - np.maximum(B[:, 1], B[i, 1]); o = w.clip(0) * h.clip(0); a = (B[:, 2] - B[:, 0]) * (B[:, 3] - B[:, 1]); N = T[(o > .4 * (a + a[i] - o)) & (T < 200) & (np.arange(len(T)) != i)]
        if len(N) >= max(8, watched / 3600) and T[i] < max(90, 2 * np.percentile(N, 90)): e.update(verdict="unsure", why=f"{len(N)} other vehicles made a short stop at this place, so there may be a light", conf=.4)


def green(cars, kind, watched):
    """In long video: vehicles that wait at a light drive off together. Whoever leaves within seconds of two others that stood there with it was probably waiting,
    also when the lane beside it had green and drove past. Where such waves keep coming there is a light, and a stay shorter than a round of the light can't be told
    from a wait. Vehicles in a bike lane are not excused: nobody waits for the light there."""
    long_ = [e for e in cars if e["long"] and e["last"] - e["first"] >= 5]; Z = np.array([e["last"] for e in long_]); A = np.array([e["first"] for e in long_]); K = np.array([e["key"] for e in long_])
    off = sorted((e["last"], n) for n, e in enumerate(long_) if e.get("end_seen") and 8 <= e["last"] - e["first"] <= 200); waves = 0; i = 0
    while i < len(off):          # three or more that drive off within 12 s
        j = i
        while j < len(off) and off[j][0] - off[i][0] <= 12: j += 1
        waves += j - i >= 3; i = j if j - i >= 3 else i + 1
    light = waves >= 4 and waves >= 6 * watched / 3600
    for i, e in enumerate(long_):
        T = e["last"] - e["first"]
        if e["verdict"] not in ("blocking", "unsure") or T > 300 or any(kind.get(l) == "bike" for l in e["lanes"]): continue
        n = int(((np.abs(Z - Z[i]) <= 12) & (K == K[i]) & (np.minimum(Z, Z[i]) - np.maximum(A, A[i]) >= 5)).sum()) - 1
        if n >= 2 and light and T <= 150 and e.get("end_seen") and e["best"]["type"] != "bus" and not e["best"]["facts"].get("strip"): e.update(verdict="waiting", why=f"there is a light here, and it left together with {n} others", conf=.7)
        elif e["verdict"] == "unsure": continue
        elif n >= 2: e.update(verdict="unsure", why=f"{n} others that stood there left at the same moment, like at a light that turns green", conf=.4)
        elif light and T <= 150: e.update(verdict="unsure", why="there is a light here, and it stood no longer than others wait for it", conf=.4)


def curb_line(bg, lane, least=8):
    """Edges of a lane (left, right) that have a red or yellow no-stopping line along at least a fifth of their length. The line is often too thin to see far away or
    is hidden behind the vehicles, so where it can be seen it counts for the whole curb. Not seeing one proves nothing.
    A line is thin: what lies right beside it on both sides must have less color, or grass, a warm sidewalk and the light of a street lamp would count, too."""
    out = {"left": False, "right": False}; m = L.raster([lane], bg.shape[:2], 1) > 0 if bg is not None else np.zeros(1)
    if not m.any(): return out
    lab = cv2.cvtColor(bg, cv2.COLOR_BGR2LAB).astype("f4"); r, y_ = np.median(lab[m][:, 1]), np.median(lab[m][:, 2]); H, W = lab.shape[:2]
    for s in out:
        run = gap = best = 0
        for x, y in E.resample(np.array(lane[s], float), 40).astype(int):
            row = lab[min(max(y, 0), H - 1)]; x0 = min(max(0, x - 7), W - 1); hit = False
            for ch, mid, far, thin in ((1, r, 7, 5), (2, y_, 14, 9)):
                i = x0 + int(row[x0:max(x + 8, x0 + 1), ch].argmax()); a, b = row[max(0, i - 9):max(0, i - 3), ch], row[i + 4:i + 10, ch]
                hit |= bool(row[i, ch] - mid > far and len(a) and len(b) and row[i, ch] - max(np.median(a), np.median(b)) > thin)
            if hit: run += 1; gap = 0
            else:
                gap += 1
                if gap > 2: run = 0
            best = max(best, run)
        out[s] = best >= least
    return out


def spoken_for(lanes, over, bg):
    """A test for one stand in a travel lane: does something at this spot speak against parking? A no-stopping line, a bus stop, a crosswalk, a
    keep-clear box, a bus or bike lane that is touched, or traffic that drives through when the spot is free."""
    K = {l["id"]: l for l in lanes}; line = {i: curb_line(bg, l) for i, l in K.items() if l["type"] == "travel"}; busy = {}
    def against(e):
        s = e["best"]; l = s["lane"]; f = s["facts"]; w = e["box"][2] - e["box"][0]; x, y = (e["box"][0] + e["box"][2]) / 2, e["box"][3]
        if f.get("in_bus_stop", 0) > .3 or f.get("no_stop", 0) > .3 or any(K[i]["type"] in ("bus", "bike") for i in e["lanes"] if i in K): return True
        if over is not None and l in K:
            if l not in busy: m = L.raster([K[l]], over.shape, 1) > 0; busy[l] = float(np.percentile(over[m], 95)) if m.any() else 0
            q = over[int(max(0, y - 6)):int(y), int(max(0, x - .2 * w)):int(x + .2 * w) + 1]
            if q.size and np.median(q) >= 5 and np.median(q) > .2 * busy[l]: return True
        if l not in line: return False
        near = min(("left", "right"), key=lambda k: np.hypot(*(E.resample(np.array(K[l][k], float), 40) - (x, y)).T).min())
        return line[l][near]
    return against


def regular(cars, kind, times, lanes, against):
    """Where different vehicles stay long, day in day out, parking may be allowed, or a lane may be blocked all day. Watching can't tell the two apart, so long
    stays never count as allowed. They become a kind of their own, and only where nothing speaks against parking. In a lane whose use the user has set they stay
    blockages. A vehicle must have stayed itself: a short stop isn't excused by others that parked there."""
    if len(times) < 15 or max(times) - min(times) < 4 * 3600: return
    at = lambda e: np.array([(e["box"][0] + e["box"][2]) / 2, e["box"][3]]); mine = {l["id"] for l in lanes if l.get("by") == "user"}
    stay = [e for e in cars if e["last"] - e["first"] >= 600 and e["best"]["type"] != "bus" and not e["long"]]
    for e in cars:
        l = e["best"]["lane"]
        if e["best"]["type"] == "bus" or e["long"] or e["n"] < 2 or e["verdict"] not in ("blocking", "unsure") or kind[l] != "travel" or l in mine: continue
        w = e["box"][2] - e["box"][0]; N = [o for o in stay if np.hypot(*(at(o) - at(e))) < w]
        if len(N) < 3 or sum(o["n"] for o in N) < .3 * len(times) or against(e): continue
        go = sum(x["facts"].get("around", 0) for x in e["stops"])
        e.update(verdict="regular", why=f"{len(N)} different vehicles stayed here for a long time. Parking may be allowed here, or the lane may be blocked most of the day" + (f". {go} went around this one" if go else ""), conf=.5)


def regular_long(cars, kind, watched, lanes, against):
    """The same for long recordings: at least four hours, and three or more different vehicles that each stayed ten minutes or more take up this spot for 30% of the time."""
    if watched < 4 * 3600: return
    at = lambda e: np.array([(e["box"][0] + e["box"][2]) / 2, e["box"][3]]); mine = {l["id"] for l in lanes if l.get("by") == "user"}; time_ = lambda e: sum(x["b"] - x["a"] for x in e["stops"])
    stay = [e for e in cars if e["long"] and time_(e) >= 600 and e["best"]["type"] != "bus"]
    for e in cars:
        l = e["best"]["lane"]
        if not e["long"] or e["best"]["type"] == "bus" or time_(e) < 300 or e["verdict"] not in ("blocking", "unsure") or kind[l] != "travel" or l in mine: continue
        w = e["box"][2] - e["box"][0]; N = [o for o in stay if np.hypot(*(at(o) - at(e))) < w]
        if len(N) < 3 or sum(map(time_, N)) < .3 * watched or against(e): continue
        e.update(verdict="regular", why=f"{len(N)} different vehicles stayed here for a long time. Parking may be allowed here, or the lane may be blocked most of the day", conf=.5)


def settled(cam, done, lanes):
    """The user's answer about a place where vehicles park regularly holds for the whole row there, in every look. It belongs to the lane as it was when
    the user answered: once the lane has another use or shape, the answer no longer counts."""
    f = ROOT / f"data/spots/{cam}.json"
    if not f.exists(): return
    K = {l["id"]: l for l in lanes}
    for q in json.loads(f.read_text()):
        l = K.get(q["lane"])
        if not l or not same_lane(l, q.get("as")): continue
        E_ = [e for e in done if e["best"]["type"] not in ("bus", "motorcycle", "bicycle") and e["verdict"] in ("regular", "blocking", "unsure") and e["best"]["lane"] == q["lane"]]; hit = [e for e in E_ if close(e["box"], q["box"])]; seen = {id(e) for e in hit}
        while hit:
            e = hit.pop()
            for o in E_:
                if id(o) not in seen and o["verdict"] == "regular" and close(e["box"], o["box"]): seen.add(id(o)); hit.append(o)
        for e in E_:                                        # a short stop in a travel lane at a place where parking is allowed is fine, too. Bus and bike lanes, stops and crosswalks stay as they are
            if id(e) not in seen or e["verdict"] != "regular" and (q["answer"] != "allowed" or l["type"] != "travel" or len(e["lanes"]) > 1 or max(e["best"]["facts"].get("in_bus_stop", 0), e["best"]["facts"].get("no_stop", 0)) > .3): continue
            e.update(verdict="allowed" if q["answer"] == "allowed" else "blocking", why="you said that parking is allowed here" if q["answer"] == "allowed" else "you said that parking isn't allowed here", conf=1.0)


def same_lane(a, b):
    if not b or a["type"] != b["type"]: return False
    return all(np.abs(E.resample(np.array(a[s], float), 12) - E.resample(np.array(b[s], float), 12)).max() < 12 for s in ("left", "right"))


def close(a, b):
    """Neighbors in one line at the curb: about a vehicle length apart along the street."""
    w, h = (a[2] - a[0] + b[2] - b[0]) / 2, (a[3] - a[1] + b[3] - b[1]) / 2; return abs(a[0] + a[2] - b[0] - b[2]) / 2 < 1.6 * w and abs(a[3] - b[3]) < 1.6 * h


def join(e, kind):
    """One verdict for a vehicle over all its looks. Standing at the same spot minutes later rules out a red light."""
    S = e["stops"]; vs = [s["verdict"] for s in S]; s = max(S, key=lambda s: (s["verdict"] == "blocking", s["conf"])); k = kind[s["lane"]]; e["best"] = s; e["same"] = "yes" if e["n"] == 1 or e["sure"] > .6 and s["type"] != "bus" else "maybe"
    if len(S) > 1:                                          # the looks vote on what it is
        w = {}
        for x in S: w[x["type"]] = w.get(x["type"], 0) + x["score"]
        s = e["best"] = {**s, "type": max(w, key=w.get)}
    v, why, conf = s["verdict"], s["why"], s["conf"]; stay = e["last"] - e["first"]
    if e["n"] > 1 and v in ("waiting", "unsure") and s["type"] != "bus":
        if k in ("travel", "bus", "bike") and stay > 200 and not s["facts"].get("doubt"):
            flow = sum(x["facts"]["flow"] for x in S); small = s["facts"].get("px", 99) < 18; enough = e["n"] >= 3 or stay > 600
            if small or not enough: v, why, conf = "unsure", f"in the same place in {e['n']} looks over {stay/60:.0f} minutes, but " + ("too far away to be sure" if small else "two looks aren't enough to rule out a queue"), .45
            elif flow or sum(x["facts"]["passed"] for x in S) >= 2: v, why, conf = "blocking", f"in the same place in {e['n']} looks over {stay/60:.0f} minutes while traffic moved", .8 if e["same"] == "yes" else .55
            else: v, why, conf = "unsure", f"in the same place in {e['n']} looks over {stay/60:.0f} minutes, but nothing was seen to pass", .45
    if e["n"] == 1 and v == "blocking" and s["score"] < .45 and s["facts"].get("single"): v, why, conf = "unsure", "hard to see, so it may not be a vehicle", .3
    if e["n"] > 1 and s["type"] == "bus" and v != "blocking": e["same"] = "maybe"
    c = sorted({i for x in S if x["verdict"] == s["verdict"] or v == "blocking" for i in x["lanes"]}); e.update(verdict=v, why=why, conf=round(conf, 2), lanes=c or s["lanes"])


if __name__ == "__main__":
    from .clip import chosen
    for c in (sys.argv[1].split(",") if not sys.argv[1].isalpha() else chosen(sys.argv[1])): print(*rebuild(c), flush=True)
