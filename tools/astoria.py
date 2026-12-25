"""Run LaneWatch on the long New York videos (Astoria, CC BY-NC-SA 4.0, Internet Archive) that were labeled by eye in labels/v2/long.
  python tools/astoria.py J | W [hours]        J: five hours of July 2022. W: January 14, 2023, whole hours like 9,10,11
The January file is an incomplete download without an index, so its pictures are found by their own marks and timed by the clock in the picture."""
import re, struct, sys
from pathlib import Path
import av, numpy as np
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R))
from lanewatch import long as V, video, add
A = R / "data/continuous"
# number of the key picture and the clock seen in it
_kn=[0,1800,3600,5400,7200,9000,10800,12600,14400,16200,18000,19800,21600,23400,25200,27000,28800,30600,32400,34200,36000,37800]
_cl=["00:00:01","00:58:07","01:56:14","02:54:19","03:52:27","04:50:35","05:48:43","06:46:49","07:43:59","08:42:04","09:40:12","10:38:19","11:36:27","12:34:35","13:32:43","14:30:51","15:28:59","16:27:05","17:24:16","18:22:21","19:20:25","20:18:29"]
_sec = [sum(int(a) * b for a, b in zip(c.split(":"), (3600, 60, 1))) - 1 for c in _cl]


def january(a, b):
    """(seconds since a, RGB picture) from a to b, in seconds of the day."""
    kf = np.load(A / "20230114_keyframes.npy"); tk = np.interp(np.arange(len(kf)), _kn, _sec); f = open(A / "astoria_ia/20230114.mp4", "rb"); last = -1
    for i in np.flatnonzero((tk >= a) & (tk < b)):
        if i + 1 >= len(kf): break
        f.seek(int(kf[i])); B = f.read(int(kf[i + 1] - kf[i])); p = 0; N = []
        while p + 5 < len(B):                                      # parameter sets and the key picture lie one behind the other
            n = struct.unpack(">I", B[p:p + 4])[0]; t = B[p + 4] & 31
            if t not in (5, 6, 7, 8, 9) or n < 2 or p + 4 + n > len(B): break
            N.append(B[p + 4:p + 4 + n]); p += 4 + n
            if t == 5: break
        while p + 6 < len(B):                                      # then the pictures in between, with sound data here and there
            n = struct.unpack(">I", B[p:p + 4])[0]
            if 8 < n <= len(B) - p - 4 and B[p + 4] in (0x41, 0x61, 0x01) and B[p + 5] >= 0x80: N.append(B[p + 4:p + 4 + n]); p += 4 + n; continue
            m = re.compile(rb"\x00[\x00-\x07]..[\x41\x61\x01][\x80-\xff]", re.S).search(B, p + 1)
            if not m: break
            p = m.start()
        c = av.CodecContext.create("h264", "r"); F = []
        k = next((q for q, n in enumerate(N) if n[0] & 31 == 5), len(N) - 1) + 1; U = [N[:k]] + [[n] for n in N[k:]]
        for u in U + [None]:                                       # one packet for each picture
            try: F += c.decode(av.Packet(b"".join(b"\0\0\0\1" + n for n in u)) if u else None)
            except Exception: pass
        d = tk[i + 1] - tk[i]
        for j, x in enumerate(F):
            t = tk[i] - a + d * j / max(len(F), 30)
            if t >= last + .95 / V.FPS: last = t; yield float(t), x.to_ndarray(format="rgb24")


def main(which, hours):
    from lanewatch.detect import for_video
    cam, name = ("own_astoria_july", "One-way street with a bike lane, New York, July") if which == "J" else ("own_astoria_january", "One-way street with a bike lane, New York, January")
    add.save(cam, name=name, place="US", tz="America/New_York", clock=False, drive="right", about="Continuous video from a public street webcam.", credit="Video: WSBJ.com 24 hour street webcam, Internet Archive, CC BY-NC-SA 4.0, shown smaller and with people blurred.")
    P = [(p.stem, lambda p=p: video.frames(p, V.FPS)) for p in sorted((A / "astoria_ia").glob("20220723_*.mp4"))] if which == "J" else [(f"20230114_{h:02d}00", lambda h=h: january(h * 3600, h * 3600 + 3600)) for h in hours]; det = None
    for key, get in P:
        key = "long/" + key.replace("-", "_")
        if (R / f"data/tracks/{cam}/{key}.json").exists(): continue
        det = det or for_video(); r, bg = V.analyse(get(), det, R / f"data/clips/{cam}/{key}.mp4")
        if r: V.keep(cam, key, r, bg)
    del det; add.lanes(cam, "right")


if __name__ == "__main__": main(sys.argv[1], [int(h) for h in sys.argv[2].split(",")] if len(sys.argv) > 2 else [9, 10, 11])
