"""Lane errors or rule errors? Judge the New York video again with the lanes drawn by eye (labels/v2/long) instead of the ones the system found.
  python tools/long_drawn.py stills   once, after cloning: make the typical picture of each hour again, they aren't in the repository
  python tools/long_drawn.py          judge both cameras again with the drawn lanes, then score with tools/score_long.py
  python tools/long_drawn.py system   the same with the lanes the system found, as a control: should give results/new_york_video.txt
The vehicle tracks and the rules stay as they were. The size of the street is measured again with the drawn lanes. TRACKS_FROM=folder tries other vehicle tracks (tools/redetect.py).
It uses its own lane files and its own database in data/state/long_drawn (or long_system). The log and the results on the page aren't touched.
The New York video is spent: this explains errors, it is not a test on unseen streets."""
import json, os, subprocess, sys
from pathlib import Path
R = Path(__file__).resolve().parent.parent; HOW = "system" if "system" in sys.argv else "drawn"; O = R / f"data/state/long_{HOW}"; F = R / "labels/v2/long"
CAM = dict(J="own_astoria_july", W="own_astoria_january"); K = 704 / 960          # labels are drawn at 960 wide, the stored video is 704

# lanewatch reads both of these when it is imported
os.environ["LANES_FROM"] = O.relative_to(R).as_posix(); os.environ["LANE_DB"] = str(O / "log.db")
sys.path.insert(0, str(R))


def still(job):
    """The usual look of the road in one video: the middle value of up to 160 pictures spread over it, as in lanewatch/long.py."""
    import av, cv2, numpy as np
    cam, f = job; o = R / f"data/tracks/{cam}/long/{f.stem}.jpg"
    if o.exists(): return f"{o.name}: already there"
    P = []
    with av.open(str(f)) as c:
        v = c.streams.video[0]; t0 = v.start_time or 0; n = float(v.duration * v.time_base)
        for t in np.linspace(0, n - 2, 160):
            c.seek(int(t / v.time_base) + t0, stream=v); x = next(c.decode(v), None)
            if x is not None: P.append(x.to_ndarray(format="bgr24"))
    cv2.imwrite(str(o), np.median(np.stack(P), 0).astype(np.uint8), [1, 95]); return f"{o.name}: {len(P)} pictures"


def stills():
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(5) as x:
        for r in x.map(still, [(c, f) for c in CAM.values() for f in sorted((R / f"data/clips/{c}/long").glob("*.mp4"))]): print(r, flush=True)


def measure(job):
    """Fit the size of the street again with these lanes: it was fitted with the ones the system found, so wrong lanes also gave wrong sizes."""
    import numpy as np
    from lanewatch import ground as G
    cam, v = job; S = []
    for f in sorted((R / f"data/tracks/{cam}/long").glob("*.json")): r = json.loads(f.read_text()); S.append(G.samples(G.steady(r), *r["size"], None))
    g = G.measure(np.concatenate(S), *r["size"], lanes=json.loads((O / f"{cam}_{v}.json").read_text())["lanes"]); (O / f"ground_{cam}_{v}.json").write_text(json.dumps(g.json())); return cam, g.json()


def main():
    from concurrent.futures import ProcessPoolExecutor
    from lanewatch import store
    from lanewatch.background import main_view
    O.mkdir(parents=True, exist_ok=True)
    for s, cam in CAM.items():
        v = main_view(cam)[0]; L = json.loads((F / f"lanes/{s}_0.json" if HOW == "drawn" else R / f"data/lanes/auto/{cam}_{v}.json").read_text())["lanes"]
        for l in L if HOW == "drawn" else []:
            for e in ("left", "right"): l[e] = [[round(x * K, 1), round(y * K, 1)] for x, y in l[e]]
            if l["dir"] in ("left", "right"):          # labels say left or right on a sideways street, the rules only know away (near to far) and toward
                dx = sum(l[e][-1][0] - l[e][0][0] for e in ("left", "right")); assert abs(dx) > 100, f"{s} lane {l['id']} doesn't run sideways"
                l["dir"] = "away" if (dx < 0) == (l["dir"] == "left") else "toward"
            assert l["dir"] in ("away", "toward", "both", "none"), l["dir"]
        (O / f"{cam}_{v}.json").write_text(json.dumps(dict(by=HOW, lanes=L)))
    if HOW == "drawn":
        with ProcessPoolExecutor(2) as x: print(*x.map(measure, [(c, main_view(c)[0]) for c in CAM.values()]), sep="\n", flush=True)
    # both cameras at the same time, each with its own database, then put together
    P = [(cam, subprocess.Popen([sys.executable, "-W", "ignore", "-m", "lanewatch.store", cam], cwd=R, env={**os.environ, "LANE_DB": str(O / f"{cam}.db")})) for cam in CAM.values()]
    assert not any(p.wait() for _, p in P), "judging failed"
    d = store.db()
    for cam, _ in P:
        d.execute("attach ? as x", (str(O / f"{cam}.db"),))
        with d:
            for t in ("looks", "passes", "stops", "events"):
                c = ",".join(r["name"] for r in d.execute(f"pragma table_info({t})") if r["name"] != "id"); d.execute(f"delete from {t} where camera=?", (cam,)); d.execute("select 1 from x.sqlite_master where name=?", (t,)).fetchone() and d.execute(f"insert into {t}({c}) select {c} from x.{t} where camera=?", (cam,))          # no lanes, no log
        d.execute("detach x")
    d.close(); subprocess.run([sys.executable, str(R / "tools/score_long.py"), "show"], check=True, env=os.environ)


if __name__ == "__main__": stills() if "stills" in sys.argv else main()
