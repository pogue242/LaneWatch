"""Long videos, cut into parts that are small enough for Git. Each video is a folder in footage/, each part plays on its own.
  python tools/footage.py join        put every video back together in the place where LaneWatch looks for it
  python tools/footage.py split       cut the videos of this computer into parts
  python tools/footage.py check       compare the parts with the whole videos, picture by picture
Nothing is encoded again, so the joined video has exactly the same pictures and times."""
import hashlib, json, os, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import av
R = Path(__file__).resolve().parent.parent; F = R / "footage"; MAX = 45_000_000
SETS = {"new_york_july": "data/clips/own_astoria_july/long", "new_york_january": "data/clips/own_astoria_january/long", "street_scene": "data/street_scene"}


def packets(p):
    """(stream, packet, start, order time) of every picture, still packed. The file stays open as long as a stream of it is used."""
    c = av.open(str(p)); s = c.streams.video[0]
    for k in c.demux(s):
        if k.size: yield s, k, k.pts, k.dts


def write(out, src):
    """src gives (stream, packet, pts, dts) with times that start near zero."""
    out.parent.mkdir(parents=True, exist_ok=True); tmp = out.with_suffix(".tmp.mp4"); o = t = None
    for s, k, p, d in src:
        if o is None: o = av.open(str(tmp), "w", options={"movflags": "+faststart", "video_track_timescale": str(s.time_base.denominator)}); t = o.add_stream_from_template(s)
        b = k.time_base; k.stream = t; k.pts, k.dts, k.time_base = p, d, b; o.mux(k)
    o.close(); os.replace(tmp, out)


def split(job):
    name, f = job; d = F / name / f.stem; d.mkdir(parents=True, exist_ok=True); cur = []; size = 0; G = []; gop = []
    for x in packets(f):                                            # whole groups of pictures, so every part starts with a full one
        if x[1].is_keyframe and gop:
            n = sum(k.size for _, k, *_ in gop)
            if cur and size + n > MAX: G.append(cur); cur = []; size = 0
            cur += gop; size += n; gop = []
        gop.append(x)
    cur += gop; G.append(cur); starts = []
    for i, g in enumerate(G, 1):
        a = min(p for *_, p, _ in g); starts.append(a); write(d / f"part_{i:02d}.mp4", ((s, k, p - a, q - a) for s, k, p, q in g))
    (d / "parts.json").write_text(json.dumps(dict(video=f"{SETS[name]}/{f.name}", starts=starts, time_base=str(G[0][0][0].time_base)))); return f"{name}/{f.stem}: {len(G)} parts"


def whole(d):
    """All parts of a folder behind one another, with their first times."""
    J = json.loads((d / "parts.json").read_text())
    for i, a in enumerate(J["starts"], 1):
        for s, k, p, q in packets(d / f"part_{i:02d}.mp4"): yield s, k, p + a, q + a


def join(d):
    o = R / json.loads((d / "parts.json").read_text())["video"]
    if o.exists(): return f"{d.name}: already there"
    write(o, whole(d)); return f"{d.name}: joined"


def mark(src):
    h = hashlib.sha256(); n = 0; T = []; b = None
    for s, k, p, q in src: h.update(bytes(k)); T.append(p); n += 1; b = s.time_base
    a = min(T); h.update(repr([float((p - a) * b) for p in T]).encode()); return h.hexdigest(), n


def check(d):
    J = json.loads((d / "parts.json").read_text()); o = R / J["video"]
    if not o.exists(): return f"{d.name}: no whole video here"
    a, b = mark(whole(d)), mark(packets(o)); return f"{d.parent.name}/{d.name}: {'same' if a == b else 'DIFFERENT'} ({b[1]} pictures)"


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "join"; D = sorted(p.parent for p in F.glob("*/*/parts.json"))
    if what == "split":
        keep = set(json.loads((R / "data/street_scene/split.json").read_text())["heldout"]); D = [(n, f) for n, p in SETS.items() for f in sorted((R / p).glob("*.mp4")) if n != "street_scene" or f.stem in keep]
    with ProcessPoolExecutor(3) as x:
        for r in x.map(dict(split=split, join=join, check=check)[what], D): print(r, flush=True)
