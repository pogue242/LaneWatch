"""Which detector sees the labeled standing vehicles best? New York video (labels/v2/long), 12 moments of every stay.
  python tools/compare_detectors.py MODEL [MODEL ...]
seen: share of the moments with a box that overlaps the label by 40% or more. steady: middle overlap between the boxes of neighboring moments."""
import sys, time
from pathlib import Path
import av, numpy as np
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R)); sys.path.insert(0, str(R / "tools"))
from long_sheet import CAM, labels, picture
from lanewatch.detect import Detector, iou
N = 12


def moments():
    J = [(s, k, a, z, b, "stay") for s in CAM for k, a, z, b in labels(s)]; out = []
    for s, k, a, z, b, what in J:
        a, z = max(a, 0), min(z, 3599); P = []
        with av.open(str(R / f"data/clips/{CAM[s]}/{k}.mp4")) as c:
            for t in np.linspace(a + .05 * (z - a), z - .05 * (z - a), N): P.append(picture(c, c.streams.video[0], t)[:, :, ::-1].copy())
        out.append((f"{s} {k[5:]} {a:.0f}-{z:.0f}", what, np.float32([b]), P))
    return out


def main(models):
    import torch
    M = moments(); T = {}
    for m in models:
        d = Detector(m); torch.cuda.reset_peak_memory_stats(); d(M[0][3][:8]); t0 = time.time(); n = 0; row = {}
        for name, what, b, P in M:
            S, B = [], []
            for i in range(0, len(P), 8):
                for q in d(P[i:i + 8], thr=.2):
                    q = q[q[:, 5] < 4]; o = iou(b, q[:, :4])[0] if len(q) else np.zeros(0); j = int(o.argmax()) if len(o) else -1; ok = j >= 0 and o[j] >= .4; S.append(q[j, 4] if ok else 0); B.append(q[j, :4] if ok else None); n += 1
            st = [float(iou(x[None], y[None])[0, 0]) for x, y in zip(B, B[1:]) if x is not None and y is not None]; row[name] = (np.mean(np.array(S) > 0), np.mean([s for s in S if s] or [0]), np.median(st) if st else 0, what)
        T[m] = row; print(f"{m}: {n / (time.time() - t0):.0f} pictures a second here, {torch.cuda.max_memory_allocated() / 2**20:.0f} MB on the card", flush=True); del d; torch.cuda.empty_cache()
    print("\nseen / mean score / steady".ljust(40), *(m.split("/")[-1].rjust(24) for m in models))
    for name, what, *_ in M: print(name.ljust(40), *(f"{T[m][name][0]:.0%} / {T[m][name][1]:.2f} / {T[m][name][2]:.2f}".rjust(24) for m in models))
    print("all stays".ljust(40), *(f"{np.mean([r[0] for r in T[m].values() if r[3] == 'stay']):.0%} / {np.mean([r[1] for r in T[m].values() if r[3] == 'stay']):.2f} / {np.mean([r[2] for r in T[m].values() if r[3] == 'stay']):.2f}".rjust(24) for m in models))


if __name__ == "__main__": main(sys.argv[1:])
