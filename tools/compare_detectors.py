"""Which detector sees the labeled standing vehicles best? Build footage only, never a locked test.
  python tools/compare_detectors.py MODEL [MODEL ...] [only=NewYork] [only=StreetScene] [only=London]
New York: 12 moments of every labeled stay (labels/v2/long). Street Scene: 8 moments of every stand (labels/events_us, drawn in a picture 704 wide). London: 2 pictures of every labeled look
(labels/events), small vehicles in a small picture. Models: Hugging Face names of the D-FINE, LW-DETR, RF-DETR or DEIMv2 kind, with Objects365 or COCO classes.
seen: share of the moments with a box that overlaps the label by 40% or more, at the score where the model draws as many vehicle boxes per picture as the first model does
at .35, so a model can't win by drawing more boxes. score .35: the same at a fixed score. steady: middle overlap between the boxes of neighboring moments of a stay.
type: share of the seen ones with the right type. Bootstrap over streets (London) and stays gives the range of the difference to the first model."""
import json, sys, time
from pathlib import Path
import av, cv2, numpy as np
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R)); sys.path.insert(0, str(R / "tools"))
from long_sheet import CAM, labels, picture
from lanewatch import detect
from lanewatch.detect import Detector, iou
COCO = {"car": "car", "truck": "truck", "bus": "bus", "motorcycle": "motorcycle", "motorbike": "motorcycle", "bicycle": "bicycle", "person": "person"}


class Any(Detector):
    """Another kind of model behind the same door."""
    def __init__(s, name):
        import torch
        from transformers import AutoConfig, AutoModelForObjectDetection
        s.t = torch; s.dev = "cuda" if torch.cuda.is_available() else "cpu"; s.m = AutoModelForObjectDetection.from_pretrained(name, cache_dir=str(R / "models/hf")).to(s.dev).eval(); s.half = False
        from huggingface_hub import hf_hub_download
        p = json.load(open(hf_hub_download(name, "preprocessor_config.json", cache_dir=str(R / "models/hf")))); z = p["size"]; s.size = z.get("height") or z.get("shortest_edge"); lab = {int(k): v for k, v in s.m.config.id2label.items()}
        if len(lab) == 366 and lab[0] == "Person": lab = {k + 1: v for k, v in lab.items()}          # these files name every class one place too early: class 0 is unused, and cars came out as lamps
        s.norm = (np.float32(p["image_mean"]), np.float32(p["image_std"])) if p.get("do_normalize") else None
        n = lambda v: detect.KIND.get(v) or COCO.get(v.lower()); s.cols = [[int(k) for k, v in lab.items() if n(v) == t] for t in detect.TYPES]; assert all(s.cols[:4]) or not s.cols[1], lab

    def raw(s, frames):
        t = s.t; x = np.stack([cv2.resize(f, (s.size, s.size), interpolation=cv2.INTER_LINEAR) for f in frames]).astype("f4") / 255
        if s.norm: x = (x - s.norm[0]) / s.norm[1]
        with t.inference_mode(): r = s.m(pixel_values=t.from_numpy(x).to(s.dev).permute(0, 3, 1, 2))
        s.last = r.logits.float().sigmoid().cpu().numpy(), r.pred_boxes.float().cpu().numpy(); return s.last


def frames(p, T):
    with av.open(str(p)) as c: return [picture(c, c.streams.video[0], t) for t in T]


def moments():
    """(set, group, name, [(box, type)], pictures)"""
    out = []; N = 12
    for s, k, a, z, b in ((s, *x) for s in CAM for x in labels(s)):
        a, z = max(a, 0), min(z, 3599); out.append(("New York", f"{s}{k}{a:.0f}", [(b, None)], (R / f"data/clips/{CAM[s]}/{k}.mp4", np.linspace(a + .05 * (z - a), z - .05 * (z - a), N))))
    for f in sorted((R / "labels/events_us").glob("*.json")):
        v = R / f"data/street_scene/{f.stem}.mp4"
        with av.open(str(v)) as c: W = c.streams.video[0].width
        for i, e in enumerate(json.loads(f.read_text())["stands"]):
            a, z = e["start"], e["end"]
            if e["type"] in ("car", "van", "truck", "bus") and z - a > 4: out.append(("Street Scene", f"{f.stem}_{i}", [([q * W / 704 for q in e["box"]], e["type"])], (v, np.linspace(a + .1 * (z - a), z - .1 * (z - a), 8))))
    from lanewatch.background import main_view
    from lanewatch.events import unwarp
    for f in sorted((R / "labels/events").glob("*.json")):
        C = main_view(f.stem)[1]
        for k, l in json.loads(f.read_text(encoding="utf8"))["looks"].items():
            S = [(np.ravel(unwarp(np.float64(e["box"]), C.get(k, {}).get("H"))).tolist(), e["type"]) for e in l.get("stands", []) if e["type"] in ("car", "van", "truck", "bus")]
            if S and l.get("usable", True): out.append(("London", f.stem, S, (R / f"data/clips/{f.stem}/{k}.mp4", (2, 6))))
    out = [x for x in out if x[0].replace(" ", "") in ONLY] if ONLY else out
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(6) as ex: Q = list(ex.map(lambda x: frames(*x[3]), out))
    return [(w, g, S, [p[:, :, ::-1].copy() for p in P if p is not None]) for (w, g, S, _), P in zip(out, Q) if any(p is not None for p in P)]


def run(m, M):
    import torch
    d = Any(m); torch.cuda.reset_peak_memory_stats(); d([M[0][3][0]] * 4); D = []; n = 0; t0 = time.time()
    for w, g, S, P in M:
        q = []
        for i in range(0, len(P), 4): q += d(P[i:i + 4], thr=.05)
        n += len(P); D.append([x[x[:, 5] < 4] for x in q])
    r = n / (time.time() - t0), torch.cuda.max_memory_allocated() / 2**20; del d; torch.cuda.empty_cache(); return D, r


def score(M, D, cut):
    """Per set: rows of (group, seen, type right, steady)."""
    out = {}
    for (w, g, S, P), Q in zip(M, D):
        for b, k in S:
            B = []; ty = []
            for q in Q:
                q = q[q[:, 4] >= cut[w]]; o = iou(np.float32([b]), q[:, :4])[0] if len(q) else np.zeros(0); j = int(o.argmax()) if len(o) else -1; ok = j >= 0 and o[j] >= .4; B.append(q[j, :4] if ok else None)
                if ok and k: ty.append(detect.TYPES[int(q[j, 5])] == k or {detect.TYPES[int(q[j, 5])], k} == {"car", "van"})
            st = [float(iou(x[None], y[None])[0, 0]) for x, y in zip(B, B[1:]) if x is not None and y is not None]; out.setdefault(w, []).append((g, np.mean([x is not None for x in B]), np.mean(ty) if ty else np.nan, np.median(st) if st else np.nan))
    return out


def main(models):
    t0 = time.time(); M = moments(); W = list(dict.fromkeys(m[0] for m in M)); print({w: (sum(len(x[2]) for x in M if x[0] == w), sum(len(x[3]) for x in M if x[0] == w)) for w in W}, "vehicles, pictures", f"{time.time() - t0:.0f}s", flush=True); first = base = None; rng = np.random.default_rng(0)
    for m in models:
        D, (fps, mb) = run(m, M); all_ = {w: np.sort(np.concatenate([q[:, 4] for x, d in zip(M, D) if x[0] == w for q in d]))[::-1] for w in W}
        if first is None: first = {w: int((all_[w] >= .35).sum()) for w in W}
        cut = {w: float(all_[w][min(first[w], len(all_[w])) - 1]) for w in W}; A = score(M, D, cut); F = score(M, D, dict.fromkeys(W, .35)); print(f"\n{m}: {fps:.0f} pictures a second here, {mb:.0f} MB on the card", flush=True)
        for w in W:
            x = np.array([r[1] for r in A[w]]); G = [r[0] for r in A[w]]; line = f"  {w:13s} seen {x.mean():.1%}  at .35 {np.mean([r[1] for r in F[w]]):.1%}  type {np.nanmean([r[2] for r in A[w]] or [np.nan]) if w != 'New York' else float('nan'):.0%}  steady {np.nanmean([r[3] for r in A[w]]):.3f}  cut {cut[w]:.2f}"
            if base:
                u = sorted(set(G)); I = [np.flatnonzero(np.array(G) == g) for g in u]; e = x - base[w]; B = [e[np.concatenate([I[j] for j in rng.integers(len(u), size=len(u))])].mean() for _ in range(1000)]; line += f"  difference {e.mean():+.1%} ({np.percentile(B, 2.5):+.1%} to {np.percentile(B, 97.5):+.1%})"
            print(line, flush=True)
        base = base or {w: np.array([r[1] for r in A[w]]) for w in W}


if __name__ == "__main__": ONLY = [a[5:] for a in sys.argv if a.startswith("only=")]; main([a for a in sys.argv[1:] if "=" not in a])
