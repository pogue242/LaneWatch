"""The test on continuous video that nothing was trained or tuned on (labels/v3_video). Written before the system ran on any of it. Run once, score once.
  python tools/video_test.py run       follow the vehicles, find the lanes, judge the stops, all with the system as it is
  python tools/video_test.py score     compare with the labels; writes nothing
Another test of the same kind: VIDEO_TEST=labels/v5_video in front (California, December 2026).
It keeps its own log in data/state/video_test, so the results on the page aren't touched.

What counts
  a blockage     a stay of 20 s or more that covers at least a quarter of a travel or bike lane and isn't allowed there (label "allowed": "no")
  found          the system calls it blocking at some moment of the stay, with a box that overlaps the label's by 40% or more. For a group of cones, one of them is enough
  a false alarm  the system says "blocking" for 20 s or more and no label says so. Stays that can't be settled from the video are counted apart
  can't tell     how often the system says so, out of all stays of 20 s or more"""
import hashlib, json, os, sys
from collections import Counter
from pathlib import Path
R = Path(__file__).resolve().parent.parent; F = R / os.environ.get("VIDEO_TEST", "labels/v3_video"); O = R / ("data/state/video_test" if F.name == "v3_video" else "data/state/video_test_" + F.name)
os.environ["LANE_DB"] = str(O / "log.db"); sys.path.insert(0, str(R)); sys.path.insert(0, str(R / "tools"))
UN = "can't be settled"
CREDIT = dict(me="Video: MEVA data set, Kitware and IARPA, CC BY 4.0, joined, shown smaller and with people blurred.", SR="Video: SLICE data set, University of Duisburg-Essen, from Caltrans cameras, CC BY 4.0, shown smaller and with people blurred.", te="Video: Rue de Terrebonne and King-Edward, December 5, 2024, Internet Archive, CC BY 4.0, shown smaller and with people blurred.")


def locked():
    """Every label file is as it was when it was locked. No lock, no run."""
    L = sorted(F.glob("LOCK_*.json")); assert L, "the labels aren't locked yet"; done = set()
    for f in L:
        for p, h in json.loads(f.read_text())["files"].items(): assert hashlib.sha256((R / p).read_bytes()).hexdigest() == h, f"{p} was changed after it was locked"; done.add(p)
    for p in F.glob("events/*.json"): assert p.relative_to(R).as_posix() in done, f"{p.name} isn't locked"
    return [json.loads(p.read_text(encoding="utf8")) | dict(id=p.stem) for p in sorted(F.glob("events/*.json"))]


def zone(j): return "America/Los_Angeles" if j.get("view", "")[:3] == "ca_" else "America/New_York"


def camera(j):
    """The recordings of one camera belong together. One of them looks somewhere else (SR1_224_late), so it is a camera of its own."""
    i = j["id"]
    if j.get("view", "")[:3] == "ca_": return "own_test_" + j["view"] + "_" + i.rsplit("_", 1)[1]          # by night and by day: the lanes are found again each time
    return "own_test_" + (i if i.endswith("224_late") or i[:2] not in ("SR", "me") else i.rsplit("_", 1)[0]).lower()


def parts(j):
    """An hour at a time: (key, start, end)."""
    a, b = j["covered"]; n = 3600; return [(f"long/{j['id']}" + (f"_{k // n:02d}" if b - a > n else ""), k, min(k + n, b)) for k in range(int(a), int(b), n) if min(k + n, b) - k > 60]


def frames(path, a, b, fps):
    import av
    with av.open(str(path)) as c:
        s = c.streams.video[0]; s.codec_context.thread_type = "AUTO"; t0 = float((s.start_time or 0) * s.time_base); nxt = 0.0; c.seek(int((a + t0) / s.time_base), stream=s)
        for f in c.decode(s):
            if f.pts is None: continue
            t = float(f.pts * s.time_base) - t0 - a
            if t >= b - a: return
            if t < 0 or t + 1e-6 < nxt: continue
            nxt = max(nxt + 1 / fps, t + .5 / fps); yield t, f.to_ndarray(format="rgb24")


def run():
    from lanewatch import add, long as V
    J = locked(); O.mkdir(parents=True, exist_ok=True); det = None
    for j in J:
        cam = camera(j); add.save(cam, name="Test: " + j["id"].replace("_", " "), place="Test", tz=zone(j), clock=False, drive="right", about="Held-out test video.", credit="Video: California Department of Transportation (Caltrans), shown smaller and with people blurred." if j.get("view", "")[:3] == "ca_" else CREDIT[j["id"][:2]])
        for key, a, b in parts(j):
            if (R / f"data/tracks/{cam}/{key}.json").exists(): continue
            if det is None:
                from lanewatch.detect import for_video
                det = for_video()
            r, bg = V.analyse(frames(R / j["video"], a, b, V.FPS), det, R / f"data/clips/{cam}/{key}.mp4")
            if r: r["source"] = Path(j["video"]).name; V.keep(cam, key, r, bg)
    del det
    for cam in sorted({camera(j) for j in J}): print(cam, flush=True); add.lanes(cam, "right")


def score():
    import cv2, numpy as np
    from lanewatch import store
    from score_events import iou, wil
    from lane_agree import pairs
    J = locked(); d = store.db(); tot, wrong, said = Counter(), Counter(), Counter(); hours = 0; lanes = [0, 0, 0, 0]; n = got = 0; sort = dict(vehicles=[0, 0], things=[0, 0]); rows = []; err = []
    for f in sorted(F.glob("lanes/*_0.json")):                 # the lanes, for the views that are drawn
        v = f.stem[:-2]; cam = next((camera(j) for j in J if j.get("view", "la" + j["id"].split("_")[1] if j["id"].endswith("_day") else "") == v), None); ln = store.lanes_for(cam)[0] if cam else None
        if ln is None: print(v, "no lanes found"); ln = []
        h, w = cv2.imread(str(next((R / f"data/views/{cam}").glob("0.png")))).shape[:2]; k = w / 960; A = [{**l, "left": [[x * k, y * k] for x, y in l["left"]], "right": [[x * k, y * k] for x, y in l["right"]]} for l in json.loads(f.read_text(encoding="utf8"))["lanes"]]
        P = pairs(ln, A, (h, w)); r = sum(ln[i]["type"] == A[q]["type"] for i, q in P); lanes = [x + y for x, y in zip(lanes, (len(A), len(ln), len(P), r))]; print(f"{v}: {len(A)} lanes by eye, {len(ln)} by the system, {len(P)} the same shape, {r} of them also the same type")
    for j in J:
        cam = camera(j); a0, b0 = j["covered"]; hours += (b0 - a0) / 3600
        for key, a, b in parts(j):
            r = store.tracks(cam, key); W = json.loads(r.read_text())["size"][0] if r.exists() else 704; S = [dict(x, box=[v * 960 / W for v in json.loads(x["raw"])], hit=None) for x in d.execute("select * from stops where camera=? and key=?", (cam, key))]
            for e in j["events"]:
                s, z = max(e["start"], a) - a, min(e["end"], b) - a
                if z - s < 20: continue
                kind = {"no": "blocks", "yes": "allowed"}.get(e["allowed"], UN) if e.get("free") != "most" else "leaves room"; M = [x for x in S if min(x["b"], z) > max(x["a"], s) and max(iou(x["box"], b) for b in e.get("boxes", [e["box"]])) >= .4]; V = Counter()
                for x in M: V[x["verdict"]] += min(x["b"], z) - max(x["a"], s); x["hit"] = kind
                v = "blocking" if V["blocking"] else V.most_common(1)[0][0] if V else "not seen"; tot[(kind, v)] += 1; rows.append((j["id"], e["start"], e["end"], e["type"], kind, "->", v))
                if kind == "blocks": n += 1; got += v == "blocking"; sort["things" if "boxes" in e else "vehicles"][v == "blocking"] += 1
                if v == "blocking" and len(M) == 1: err += [abs(M[0]["a"] - s), abs(M[0]["b"] - z)]
            for x in S:
                if x["b"] - x["a"] < 20: continue
                said[x["verdict"]] += 1
                if x["verdict"] == "blocking": wrong[x["hit"] or "nothing labeled"] += 1; x["hit"] == "blocks" or rows.append((j["id"], a + x["a"], a + x["b"], x["type"], "SAID BLOCKING", x["why"], [round(v) for v in x["box"]]))
    m = sum(wrong.values()); print(f"\nlanes: {lanes[2]} of {lanes[0]} found with the right shape, {lanes[3]} of {lanes[0]} also with the right type; {lanes[1] - lanes[2]} of the {lanes[1]} it found aren't there"); print(f"{hours:.1f} hours of video, {len(J)} recordings")
    print("stays of 20 s or more (by eye, system):"); [print("  ", *k, v) for k, v in sorted(tot.items())]; print("blockages found:", wil(got, n), "| always answering no finds 0 |", {k: f"{v[1]} of {sum(v)}" for k, v in sort.items()}); print("said blocking for 20 s or more:", m, dict(wrong), "| right:", wil(wrong["blocks"], m - wrong[UN])); print(f"false alarms: {(m - wrong['blocks'] - wrong[UN]) / hours:.2f} an hour; always answering no gives 0")
    print("what the system said of all stays of 20 s or more it saw:", dict(said))
    if err: err.sort(); print(f"start and end off by {err[len(err) // 2]:.0f} s in the middle case, at most {err[-1]:.0f} s")
    [print("  ", *x) for x in rows]


if __name__ == "__main__": dict(run=run, score=score)[sys.argv[1]]()
