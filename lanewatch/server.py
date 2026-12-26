"""LaneWatch page. Start: .venv/Scripts/python -m lanewatch.server [port]   then open http://localhost:8790"""
import csv, io, json, math, mimetypes, os, re, subprocess, sys, threading, time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse
from zoneinfo import ZoneInfo
from . import events, label, live, results, stats, store, stream, study, lanes as L
from .background import main_view

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
REDO = ROOT / "data/state/redo"; WAKE = threading.Event()


def redo(i):
    """An answer or a fixed lane is saved at once. The log is judged again in the background, in its own process so that the page stays quick."""
    REDO.mkdir(parents=True, exist_ok=True); (REDO / i).write_text(str(time.time())); WAKE.set()


def redoer():
    while True:
        WAKE.clear()
        for f in sorted(REDO.glob("*")) if REDO.exists() else []:
            was = f.read_text()
            r = subprocess.run([sys.executable, "-W", "ignore", "-m", "lanewatch.store", f.name], cwd=ROOT, capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.returncode: print("could not judge again:", f.name, r.stderr[-400:], flush=True)
            if f.exists() and f.read_text() == was: f.unlink()                  # changed meanwhile? then once more
            else: WAKE.set()
        WAKE.wait()
SAFE = re.compile(r"^[A-Za-z0-9_.\-]+$")
KEY = re.compile(r"^(\d{8}/\d{6}|long/[A-Za-z0-9_\-]+)$")
OPEN = ("blocking", "unsure")


def cams():
    c = {x["id"][8:]: dict(id=x["id"][8:], name=x["name"], tz="Europe/London", place="London", set=x.get("set"), core=bool(x.get("core")), lat=x.get("lat"), lon=x.get("lon"), credit="Powered by TfL Open Data") for x in json.loads((ROOT / "data/cameras.json").read_text(encoding="utf8"))}
    p = ROOT / "data/own.json"
    if p.exists():
        for x in json.loads(p.read_text(encoding="utf8")): c[x["id"]] = x
    for x in study.streets(): c[x["id"]] = {**x, "study": True}
    return c


def lane_name(l):
    t = dict(travel="Travel lane", bus="Bus lane", bike="Bike lane", parking="Parking", bus_stop="Bus stop", loading="Loading bay", crosswalk="Crosswalk", junction="Keep-clear box")[l["type"]]
    return "Strip, use unknown" if l.get("by") == "traffic" else t


def names(ln):
    n = {}
    for l in ln: n.setdefault(lane_name(l), []).append(l)
    for k, v in n.items():
        for i, l in enumerate(v, 1): l["name"] = k if len(v) == 1 else f"{k} {i}"
    return ln


def overview():
    d = store.db(); c = cams(); r = []
    S = {x["camera"]: x for x in d.execute("select camera,count(*) n,sum(status in ('ok','poor')) good,max(t) last,min(t) first from looks group by camera")}
    now = {}
    for e in d.execute("select e.camera,count(*) n from events e join (select camera,max(t) m from looks where status in ('ok','poor') group by camera) q on q.camera=e.camera where e.verdict='blocking' and e.last>=q.m group by e.camera"): now[e["camera"]] = e["n"]
    tot = {x["camera"]: x["n"] for x in d.execute("select camera,count(*) n from events where verdict='blocking' group by camera")}
    reg = {x["camera"]: x["n"] for x in d.execute("select camera,count(*) n from events where verdict='regular' and why not like 'this looks like a bike lane%' group by camera")}
    for i, x in c.items():
        s = S.get(i)
        if x.get("state") and (not s or not (ROOT / f"data/views/{i}/{main_view(i)[0]}.png").exists()): r.append({**x, "looks": 0, "first": 0, "last": 0, "now": 0, "blockages": 0, "lanes": [], "busy": True}); continue
        if not s or not (ROOT / f"data/views/{i}/{main_view(i)[0]}.png").exists(): continue
        ln, src = store.lanes_for(i); r.append({**x, "looks": s["good"], "first": s["first"], "last": s["last"], "now": now.get(i, 0), "blockages": tot.get(i, 0), "regular": reg.get(i, 0), "lanes": [l["type"] for l in ln or []], "source": src})
    r.sort(key=lambda x: (x.get("place") == "London", -x["now"], -x["blockages"], -x.get("regular", 0), x["name"])); return r


def side_of(i):
    """A street that was rebuilt is shown one side at a time: <camera>.before or <camera>.after. Returns the camera and that period, see store.sides."""
    i, s = store.base(i); S = store.sides(i)
    if len(S) == 1: return i, S[0]
    if s is None: d = store.db(); s = "after" if d.execute("select 1 from looks where camera=? and t>=? limit 1", (i, S[1][1])).fetchone() else "before"
    return i, next(x for x in S if x[0] == s)


def road_picture(i, s):
    f = ROOT / f"data/views/{i}/{s[0]}.png"; return f if s[0] and f.exists() else ROOT / f"data/views/{i}/{s[3]}.png"


def camera(i, start=None, end=None):
    d = store.db(); i, sd = side_of(i); c = cams()[i]; ln, src = [dict(l) for l in sd[4] or []], sd[5]; names(ln); import cv2; here = lambda t: sd[1] <= t < sd[2]
    a = cv2.imread(str(road_picture(i, sd))); E = []; C = {}
    for x in d.execute("select * from checks where camera=? order by at", (i,)): C[(round(x["first"]), x["lane"])] = x["answer"]
    for e in d.execute("select * from events where camera=? order by first desc", (i,)):
        if not here(e["first"]): continue
        x = dict(e); x["lanes"] = json.loads(x["lanes"]); x["box"] = json.loads(x["box"]); x.pop("facts"); x["check"] = C.get((round(x["first"]), x["lane"])); E.append(x)
    P = {}
    for p in d.execute("select lane,type,count(*) n,avg(kmh) v,count(kmh) nv from passes where camera=? group by lane,type", (i,)): P.setdefault(p["lane"], []).append(dict(type=p["type"], n=p["n"], kmh=round(p["v"]) if p["nv"] and p["nv"] >= 8 else None))
    for l in ln: l["blocked"] = stats.lane_numbers(d, i, l["id"], use=l["type"] in ("parking", "loading")); l["passed"] = P.get(l["id"], []); q = stats.stands(d, i, l["id"]); l["stood"] = {k: [[round(a, 1), round(b, 1), int(z)] for a, b, z in v] for k, v in q.items()}; l["doubt"] = l["type"] == "bike" and events.doubt(l)
    K = [dict(key=l["key"], t=l["t"], s=l["seconds"], status=l["status"], long=l["long"], seen=json.loads(l["seen"] or "{}")) for l in d.execute("select * from looks where camera=? order by t", (i,)) if here(l["t"])]
    ev = ROOT / f"data/lanes/fixed/{i}_{main_view(i)[0]}.json"; by = src if sd[0] == "after" else json.loads(ev.read_text()).get("by", "drawn") if src == "fixed" else "found"
    r = store.redesign(i) if sd[0] else None; c = {**c, "id": f"{i}.{sd[0]}" if sd[0] else i, "side": sd[0], "redesign": r}
    return dict(**c, width=a.shape[1], height=a.shape[0], lanes=ln, source=by, updating=(REDO / i).exists(), events=E, spots=json.loads((ROOT / f"data/spots/{i}.json").read_text()) if (ROOT / f"data/spots/{i}.json").exists() else [], looks=K, clips=sum(1 for _ in (ROOT / "data/clips" / i).rglob("*.mp4") if c.get("study") is None), can_undo=sd[0] != "after" and (ROOT / f"data/lanes/auto/{i}_{main_view(i)[0]}.json").exists())


def tracks(i, key):
    """Boxes to draw over a clip, with what the system decided about each vehicle."""
    i, sd = side_of(i); p = ROOT / f"data/tracks/{i}/{key}.json"; r = json.loads(p.read_text()); C = main_view(i)[1].get(key, {}); d = store.db()
    S = [dict(a=s["a"], b=s["b"], box=json.loads(s["box"]), verdict=s["verdict"], event=s["event"]) for s in d.execute("select * from stops where camera=? and key=?", (i, key))]
    T = live.boxes(r, sd[4] or [], C.get("H"))
    return dict(size=r.get("size"), H=C.get("H"), seconds=r.get("seconds"), tracks=T, stops=S)


def save_lanes(i, body):
    """Only a lane whose use the user has set counts as settled by them. The others stay what they were, with their doubts."""
    i, sd = side_of(i); ln = body["lanes"]; ok = []; was = {l["id"]: l for l in sd[4] or []}; sure = body.get("sure")
    for l in ln:
        if l.get("type") not in L.TYPES: raise ValueError("unknown lane type")
        q = {k: [[round(float(x), 1), round(float(y), 1)] for x, y in l[k]] for k in ("left", "right")}
        if not all(math.isfinite(v) for k in q.values() for p in k for v in p): raise ValueError("a lane edge needs numbers")
        if min(len(q["left"]), len(q["right"])) < 2 or max(len(q["left"]), len(q["right"])) > 60: raise ValueError("a lane edge needs 2 to 60 points")
        ok.append(dict(id=int(l["id"]), type=l["type"], dir=l.get("dir") if l.get("dir") in ("toward", "away", "both", "none") else "both", **q)); o = was.get(ok[-1]["id"])
        if o is None or o["type"] != l["type"] or sure == ok[-1]["id"]: ok[-1].update(conf=1.0, by="user")
        else: ok[-1].update({k: o[k] for k in ("conf", "by", "why", "seen") if k in o})
    if len({l["id"] for l in ok}) != len(ok): raise ValueError("two lanes share a number")
    if sd[0] == "after":
        for l in ok: l["id"] = l["id"] % store.AFTER + store.AFTER
        study.put(store.after_file(i), dict(by="user", view=sd[3], at=time.time(), lanes=ok)); return redo(i)
    p = ROOT / f"data/lanes/fixed/{i}_{main_view(i)[0]}.json"; p.parent.mkdir(parents=True, exist_ok=True); t = p.with_suffix(".tmp"); t.write_text(json.dumps(dict(by="fixed", at=time.time(), lanes=ok))); os.replace(t, p)
    redo(i)


def export(i, what):
    if what not in ("events", "passes", "hours"): raise KeyError(what)
    import numpy as np
    i = store.base(i)[0]; d = store.db(); c = cams()[i]; tz = ZoneInfo(c["tz"]); f = io.StringIO(); w = csv.writer(f); S = store.sides(i); L0 = [l for x in S for l in names([dict(l) for l in x[4] or []])]; src = S[0][5]; ln = {l["id"]: l["name"] for l in L0}
    T = lambda t: "" if t is None else datetime.fromtimestamp(t, tz).isoformat(timespec="seconds")
    if what == "events":
        w.writerow(["camera", "lane", "lanes_covered", "lane_type", "vehicle", "result", "reason", "confidence", "first_seen", "last_seen", "began_after", "ended_before", "looks", "same_vehicle", "checked"])
        ty = {l["id"]: l["type"] for l in L0}; C = {(round(x["first"]), x["lane"]): x["answer"] for x in d.execute("select * from checks where camera=? order by at", (i,))}
        for e in d.execute("select * from events where camera=? order by first", (i,)): w.writerow([c["name"], ln.get(e["lane"]), "; ".join(ln.get(j, "") for j in json.loads(e["lanes"])), ty.get(e["lane"]), e["type"], e["verdict"], e["why"], e["conf"], T(e["first"]), T(e["last"]), T(e["begin_lo"]), T(e["end_hi"]), e["looks"], e["same"] if e["looks"] > 1 else "", C.get((round(e["first"]), e["lane"]), "")])
    elif what == "passes":
        w.writerow(["camera", "time", "lane", "vehicle", "direction", "speed_kmh"])
        for p in d.execute("select * from passes where camera=? order by t", (i,)): w.writerow([c["name"], T(p["t"]), ln.get(p["lane"]), p["type"], "away" if p["dir"] > 0 else "toward", "" if p["kmh"] is None else p["kmh"]])
    else:
        w.writerow(["camera", "hour", "lane", "lane_type", "lanes_from", "looks", "seconds_watched", "share_something_stood", "share_a_vehicle_stayed", "share_blocked", "likely_low", "likely_high", "share_cant_tell", "share_regularly_parked"])
        ty = {l["id"]: l["type"] for l in L0}; src = "found by the system" if src == "auto" else "drawn"
        for j, n in ln.items():
            g = {}
            for t, s, b, u, q, z, y in stats.series(d, i, j): g.setdefault(datetime.fromtimestamp(t, tz).strftime("%Y-%m-%d %H:00"), []).append((s, b, u, q, z, y))
            for h, v in sorted(g.items()): r = stats.share(np.array([x[1] for x in v])); w.writerow([c["name"], h, n, ty[j], src, len(v), round(sum(x[0] for x in v)), round(sum(x[4] for x in v) / len(v), 3), round(sum(x[5] for x in v) / len(v), 3), round(r["p"], 3), round(r["lo"], 3), round(r["hi"], 3), round(sum(x[2] - x[1] for x in v) / len(v), 3), round(sum(x[3] for x in v) / len(v), 3)])
    return "\ufeff" + f.getvalue()


def studies():
    d = store.db(); c = {x["id"]: x for x in study.streets()}; out = []
    for i, x in c.items():
        w = d.execute("select count(*) n,coalesce(sum(seconds),0) s from pieces where camera=?", (i,)).fetchone(); out.append(dict(id=i, name=x["name"], tz=x["tz"], clock=x["clock"], drive=x["drive"], pieces=w["n"], watched=w["s"], redesign=store.redesign(i), redo=study.redoing(i), picture=(ROOT / f"data/views/{i}/0.png").exists()))
    return dict(list=study.listing(d), space=study.space(), streets=out, live=[dict(id=x["id"], name=x["name"], place=x.get("place", "Seattle")) for x in [*study.stills(), *stream.listed()]])


class Server(ThreadingHTTPServer): request_queue_size = 128          # a page asks for many pictures at once; with the usual 5, Windows refuses some of them


class Web(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(s, *a): pass

    def send(s, body, kind="application/json", code=200, extra=()):
        if not isinstance(body, (bytes, str)): body = json.dumps(body, separators=(",", ":"))
        b = body.encode() if isinstance(body, str) else body; s.send_response(code); s.send_header("Content-Type", kind); s.send_header("Content-Length", str(len(b))); s.send_header("Cache-Control", "no-store")
        for k, v in extra: s.send_header(k, v)
        s.end_headers()
        if s.command != "HEAD": s.wfile.write(b)

    def file(s, p):
        """A file, or the part of it the player asks for."""
        if not p.is_file(): return s.send(dict(error="This recording is no longer kept."), code=404)
        n = p.stat().st_size; a, b, code = 0, n - 1, 200; r = re.match(r"bytes=(\d*)-(\d*)$", s.headers.get("Range") or "")
        if r and (r[1] or r[2]):
            a, b, code = (int(r[1]), min(int(r[2] or n - 1), n - 1), 206) if r[1] else (max(0, n - int(r[2])), n - 1, 206)
            if a > b: s.send_response(416); s.send_header("Content-Range", f"bytes */{n}"); s.send_header("Content-Length", "0"); return s.end_headers()
        s.send_response(code); s.send_header("Content-Type", mimetypes.guess_type(p.name)[0] or "application/octet-stream"); s.send_header("Accept-Ranges", "bytes"); s.send_header("Content-Length", str(b - a + 1)); s.send_header("Cache-Control", "no-cache" if p.parent == WEB else "max-age=600")
        if code == 206: s.send_header("Content-Range", f"bytes {a}-{b}/{n}")
        s.end_headers()
        if s.command == "HEAD": return
        with open(p, "rb") as f:
            f.seek(a); left = b - a + 1
            while left > 0 and (x := f.read(min(left, 1 << 18))): s.wfile.write(x); left -= len(x)

    def do_HEAD(s): s.do_GET()

    def do_GET(s):
        u = urlparse(s.path); P = [unquote(x) for x in u.path.strip("/").split("/")]; q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if P[0] == "api": return s.api(P[1:], q)
            if P[0] == "media": return s.media(P[1:])
            p = WEB / (P[0] or "index.html"); return s.file(p if p.is_file() and SAFE.match(p.name) else WEB / "index.html")
        except (BrokenPipeError, ConnectionError): pass
        except KeyError: s.send(dict(error="There is no such camera."), code=404)
        except Exception as e: s.send(dict(error=f"{type(e).__name__}: {e}"), code=500)

    def media(s, P):
        if P[0] == "live":
            if len(P) != 3 or not SAFE.match(P[1]) or ".." in P[1] or not re.match(r"^\d+\.mp4$", P[2]): return s.send(dict(error="bad address"), code=400)
            return s.file(live.DIR / P[1] / P[2])
        if P[0] == "road":
            x = next((x for x in stream.listed() if x["id"] == P[1]), None); return s.file(stream.DIR / f"{x['file']}.png") if x else s.send(dict(error="bad address"), code=400)
        kind, full = P[0], P[1]; i = store.base(full)[0]; key = "/".join(P[2:]).rsplit(".", 1)[0]
        if not SAFE.match(i) or ".." in i or key and not KEY.match(key): return s.send(dict(error="bad address"), code=400)
        if kind == "label": return s.file(label.picture(i))
        if kind == "empty": return s.file(road_picture(i, side_of(full)[1]))
        if kind == "still": return s.file(ROOT / f"data/tracks/{i}/{key}.jpg")
        return s.file(ROOT / f"data/clips/{i}/{key}.mp4")

    def api(s, P, q):
        if P[0] == "cameras": return s.send(overview())
        if P[0] == "label": return s.send(label.one(P[1]) if len(P) > 1 else label.queue())
        if P[0] == "live" and len(P) == 1: return s.send(live.look([x for x in q.get("see", "").split(",") if SAFE.match(x)][:60]))
        if P[0] == "streams": return s.send([dict(id=x["id"], name=x["name"], place=x.get("place", "Seattle"), lat=x.get("lat"), lon=x.get("lon"), credit=x.get("credit", "Video: Seattle Department of Transportation")) for x in stream.listed()])
        if P[0] == "stream":
            if len(P) != 2 or not re.match(r"^[a-z0-9_]+:\d+(,[a-z0-9_]+:\d+)*$", P[1]): return s.send(dict(error="bad address"), code=400)
            return s.send(live.stream(P[1]))
        if P[0] == "studies": return s.send(studies())
        if P[0] == "study":
            n = int(P[1]); d = store.db(); x = next(iter(study.listing(d, n)), None)
            if not x: raise KeyError(n)
            return s.send(x)
        i = store.base(P[1])[0]; n = int(q["study"]) if q.get("study") else None
        if i not in cams(): raise KeyError(P[1])
        if P[0] in ("results", "report", "table"):
            if not study.street(i): raise KeyError(i)
            sd = [x[0] for x in store.sides(i)]
            if P[0] == "results":
                G = [results.Log(i, x, n) for x in sd]; return s.send(dict(camera=i, sides=[g.summary() for g in G], updating=(REDO / i).exists() or (study.DIR / f"judge_{i}.lock").exists(), failed=(study.DIR / f"lanes_{i}.failed").exists(), redesign=store.redesign(i)))
            if P[0] == "report": return s.send(results.report(i, n), "text/html; charset=utf-8", extra=[("Content-Disposition", f'{"attachment" if q.get("save") else "inline"}; filename="lanewatch-{i}-report.html"')])
            return s.send(results.table([results.Log(i, x, n) for x in sd], P[2]), "text/csv; charset=utf-8", extra=[("Content-Disposition", f'attachment; filename="lanewatch-{i}-{P[2]}.csv"')])
        if P[0] == "redesign": return s.send(results.compare(i))
        if P[0] == "camera": return s.send(camera(P[1]))
        if P[0] == "live":                           # what was found in the newest clip
            if len(P) != 3 or not re.match(r"^\d+$", P[2]): return s.send(dict(error="bad address"), code=400)
            r = live.read(live.DIR / P[1] / f"{P[2]}.json", None); return s.send(r) if r else s.send(dict(error="There is a newer clip."), code=404)
        if P[0] == "tracks":
            k = "/".join(P[2:])
            if not KEY.match(k): return s.send(dict(error="bad address"), code=400)
            return s.send(tracks(P[1], k))
        if P[0] == "export": return s.send(export(P[1], P[2]), "text/csv; charset=utf-8", extra=[("Content-Disposition", f'attachment; filename="lanewatch-{P[1]}-{P[2]}.csv"')])
        s.send(dict(error="not found"), code=404)

    def do_POST(s):
        try:
            # only this page may change things
            o = s.headers.get("Origin")
            if o and urlparse(o).netloc != s.headers.get("Host"): return s.send(dict(error="not allowed"), code=403)
            if "json" not in (s.headers.get("Content-Type") or ""): return s.send(dict(error="expected JSON"), code=415)
            n = int(s.headers.get("Content-Length") or 0)
            if n > 2_000_000: return s.send(dict(error="too large"), code=413)
            b = json.loads(s.rfile.read(n) or "{}"); P = urlparse(s.path).path.strip("/").split("/")[1:]; c = cams()
            if P[0] == "label": label.save(P[1], b); return s.send(label.one(P[1]))
            if P[0] == "compare":
                T = lambda x: [float(v) for v in x]; k = lambda v: [(str(a), int(l)) for a, l in v if a in c]; w = k(b["lanes"]); return s.send(stats.compare(store.db(), w, k(b.get("control", [])), T(b["before"]), T(b["after"]), c[w[0][0]]["tz"], b.get("what") if b.get("what") in stats.SAY else "stood"))
            if P[0] == "add":
                src, name = str(b["source"]).strip().strip('"'), str(b["name"]).strip()[:80]
                if not name or not src: raise ValueError("A camera needs a name and a video.")
                if not re.match(r"^(rtsp|rtsps|http|https)://", src) and not Path(src).is_file(): raise ValueError("There is no such file.")
                if src.startswith("-") or name.startswith("-"): raise ValueError("bad name")
                cmd = [sys.executable, "-W", "ignore", "-m", "lanewatch.add", name, src, "--left" if b.get("drive") == "left" else "--right"]
                if b.get("start"): datetime.fromisoformat(b["start"]); cmd += ["--start", b["start"], "--tz", ZoneInfo(b.get("tz") or "America/New_York").key]
                (ROOT / "data/state").mkdir(exist_ok=True); subprocess.Popen(cmd, cwd=ROOT, stdout=open(ROOT / "data/state/add.log", "a"), stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)); return s.send(dict(ok=True))
            if P[0] == "study":
                if len(P) == 1: n = study.create(b); return s.send(study.listing(store.db(), n)[0])
                study.change(int(P[1]), P[2], b); return s.send(study.listing(store.db(), int(P[1]))[0])
            if P[0] == "pick":                       # the page can't see paths, so the computer's own window asks for the file. Only this computer reaches the page
                r = subprocess.run([sys.executable, "-c", "import tkinter as t; from tkinter import filedialog as f; r=t.Tk(); r.withdraw(); r.attributes('-topmost',True); print(f.askopenfilename(title='Video to analyze',filetypes=[('Video','*.mp4 *.mov *.mkv *.avi *.m4v *.webm *.ts *.mpg'),('All files','*.*')]).encode('unicode_escape').decode())"], capture_output=True, text=True, timeout=600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if r.returncode: raise ValueError("The window for choosing a file didn't open. Type the path instead.")
                return s.send(dict(path=r.stdout.strip().encode().decode("unicode_escape")))
            if P[0] == "space":
                g = float(b["gb"])
                if not .1 <= g <= 500: raise ValueError("The limit must be between 0.1 and 500 GB.")
                study.put(study.LIMIT, dict(gb=g)); return s.send(study.space())
            i, full = store.base(P[1])[0], P[1]
            if i not in c: raise KeyError(i)
            if P[0] == "redesign":
                if P[2:] == ["view"]: study.adopt(i)
                elif P[2:] == ["find"]: study.find_after(i)
                elif P[2:] == ["again"]:
                    if not study.street(i) or any(x["camera"] == i and x["state"] in study.WORKING for x in study.listing(store.db())): raise ValueError("Stop the analysis of this street first.")
                    if study.redoing(i): raise ValueError("This is running already.")
                    study.spawn("redo", i); return s.send(dict(ok=True))
                else: study.redesign(i, b.get("at"), b.get("note"))
                redo(i); return s.send(dict(ok=True))
            if P[0] == "lanes":
                save_lanes(full, b); d = store.db()
                if any(l["id"] == b.get("sure") and l["type"] == "bike" for l in b["lanes"]):         # the user confirms a bike lane: what stood there blocked it, right away
                    with d: [d.execute(f"update {t} set verdict='blocking',why='a motor vehicle standing in the bike lane' where camera=? and lane=? and verdict='regular'", (i, b["sure"])) for t in ("events", "stops")]
                return s.send(camera(full))
            if P[0] == "found":                                # drop the fixes, go back to the lanes the system found
                if (ROOT / f"data/lanes/auto/{i}_{main_view(i)[0]}.json").exists(): (ROOT / f"data/lanes/fixed/{i}_{main_view(i)[0]}.json").unlink(missing_ok=True)
                redo(i)
                return s.send(camera(i))
            if P[0] == "spot":                       # is parking allowed where vehicles park regularly? One answer for the whole row
                if b["answer"] not in ("allowed", "blocked", "undo"): raise ValueError("answer allowed, blocked or undo")
                p = ROOT / f"data/spots/{i}.json"; p.parent.mkdir(exist_ok=True); q = json.loads(p.read_text()) if p.exists() else []; box = [float(x) for x in b["box"]]
                q = [x for x in q if not (x["lane"] == int(b["lane"]) and store.close(x["box"], box))]
                if b["answer"] != "undo": l = next(l for x in store.sides(i) for l in x[4] or [] if l["id"] == int(b["lane"])); q.append({"lane": l["id"], "box": box, "answer": b["answer"], "at": time.time(), "as": {k: l[k] for k in ("type", "left", "right")}})
                t = p.with_suffix(".tmp"); t.write_text(json.dumps(q)); os.replace(t, p)
                redo(i)
                return s.send(camera(full))
            if P[0] == "check":
                if b["answer"] not in ("yes", "no", "undo"): raise ValueError("answer yes, no or undo")
                d = store.db()
                with d: d.execute("insert into checks values(?,?,?,?,?,?,?)", (i, float(b["first"]), int(b["lane"]), json.dumps(b.get("box")), None if b["answer"] == "undo" else b["answer"], "", time.time()))
                return s.send(camera(full))
            s.send(dict(error="not found"), code=404)
        except KeyError as e: s.send(dict(error=f"missing: {e}"), code=404)
        except (ValueError, TypeError) as e: s.send(dict(error=str(e)), code=400)
        except (BrokenPipeError, ConnectionError): pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8790
    threading.Thread(target=redoer, daemon=True).start()
    print(f"LaneWatch: http://localhost:{port}", flush=True); Server(("127.0.0.1", port), Web).serve_forever()
