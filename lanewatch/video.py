"""Read clips and ordinary video files."""
import av, numpy as np


def frames(path, fps=6.0, limit=None):
    """Yield (seconds, RGB image) at about `fps`, using the file's own time stamps."""
    c = av.open(str(path))
    s = c.streams.video[0]; s.thread_type = "AUTO"
    nxt, n, t0, last, tl = 0.0, 0, None, None, 0
    try:
        for f in c.decode(s):
            if f.pts is None: continue
            t = float(f.pts * s.time_base)
            t0 = t if t0 is None else t0
            t -= t0
            if t + 1e-6 < nxt: continue
            im = f.to_ndarray(format="rgb24")
            # streams stall and repeat pictures: wait for a new one, so speeds use real time
            small = im[24:-20:3, ::3].astype(np.int16)
            if last is not None and np.abs(small - last).mean() < 0.12 and t - tl < 1.5: continue
            last, tl = small, t
            nxt = max(nxt + 1 / fps, t + 0.5 / fps)
            yield t, im
            n += 1
            if limit and n >= limit: return
    except av.error.InvalidDataError:
        return
    finally:
        c.close()
