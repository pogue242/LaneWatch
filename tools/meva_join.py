"""Join the 5-minute MEVA clips of camera G436 into two long recordings, without encoding them again.
  python tools/meva_join.py       reads data/continuous/meva/*.avi, writes data/continuous/meva/morning.mp4 and evening.mp4"""
from pathlib import Path
import av
D = Path(__file__).resolve().parent.parent / "data/continuous/meva"


def main():
    for name, hours in dict(morning=("11",), evening=("16", "17")).items():
        F = [f for f in sorted(D.glob("*.G436.r13.avi")) if f.name[11:13] in hours]; o = av.open(str(D / f"{name}.mp4"), "w"); s = None; n = 0
        for f in F:
            with av.open(str(f)) as c:
                v = c.streams.video[0]; k = n
                if s is None: s = o.add_stream_from_template(v); rate = v.average_rate; step = 1 / (rate * v.time_base)
                for p in c.demux(v):
                    if p.size == 0: continue
                    if n == k and not p.is_keyframe: raise SystemExit(f"{f.name} doesn't begin with a full picture")
                    p.pts = p.dts = int(n * step); p.stream = s; o.mux(p); n += 1
        o.close(); print(name, len(F), "clips,", n, "pictures,", round(float(n / rate), 1), "s")


if __name__ == "__main__": main()
