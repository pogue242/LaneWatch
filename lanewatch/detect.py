"""Vehicle detector: D-FINE with Objects365 classes, on the graphics card through PyTorch.
(DirectML gives wrong numbers for this model, so it isn't used.)
The small model looks at the short London clips. Continuous video gets the large one: it holds on to big trucks and dumpsters better (for_video)."""
import os
from pathlib import Path
import cv2, numpy as np

ROOT = Path(__file__).resolve().parent.parent
# Objects365 name -> our type. SUV, sports car and pickup count as cars.
KIND = {"Car": "car", "SUV": "car", "Sports Car": "car", "Pickup Truck": "van", "Van": "van", "Ambulance": "van",
        "Bus": "bus", "Truck": "truck", "Heavy Truck": "truck", "Fire Truck": "truck", "Machinery Vehicle": "truck",
        "Motorcycle": "motorcycle", "Scooter": "motorcycle", "Bicycle": "bicycle", "Person": "person"}
TYPES = ["car", "van", "truck", "bus", "motorcycle", "bicycle", "person"]


class Detector:
    def __init__(self, model="ustc-community/dfine-small-obj365", size=640, device=None):
        import torch
        from transformers import DFineForObjectDetection
        self.t = torch
        self.dev = device or ("cuda" if torch.cuda.is_available() else "cpu")
        local = ROOT / "models/detector"          # our own fine-tuned weights, once they exist
        src = str(local) if (local / "config.json").exists() and model is None else (model or "ustc-community/dfine-small-obj365")
        self.m = DFineForObjectDetection.from_pretrained(src, cache_dir=str(ROOT / "models/hf")).to(self.dev).eval()
        self.name = str(src).split("/")[-1]; self.half = False      # half precision gives NaN on GTX 16-series cards
        lab = self.m.config.id2label
        self.cols = [[int(k) for k, v in lab.items() if KIND.get(v, v) == t] for t in TYPES]
        self.size = size

    def raw(self, frames):
        """The scores of all classes and the boxes, as the model gives them."""
        t = self.t
        x = np.stack([cv2.resize(f, (self.size, self.size), interpolation=cv2.INTER_LINEAR) for f in frames])
        with t.inference_mode(), t.autocast(self.dev, dtype=t.float16, enabled=self.half):
            r = self.m(t.from_numpy(x).to(self.dev).permute(0, 3, 1, 2).float() / 255)
        self.last = r.logits.float().sigmoid().cpu().numpy(), r.pred_boxes.float().cpu().numpy(); return self.last

    def things(self, frames=None, thr=.3, size=None):
        """What stands in the road and isn't a vehicle (things.py), per frame: [x1 y1 x2 y2 score kind]. Without frames: from the pictures looked at last, which costs nothing."""
        from .things import KIND as K, KINDS
        P, B = self.raw(frames) if frames is not None else self.last; h, w = frames[0].shape[:2] if frames is not None else size; lab = self.m.config.id2label; out = []
        cols = [[int(k) for k, v in lab.items() if K.get(v) == t] for t in KINDS]; rest = [int(k) for k, v in lab.items() if v not in K]
        for p, b in zip(P, B):
            q = np.stack([p[:, c].sum(1) for c in cols], 1); s = np.minimum(q.sum(1), 1); keep = (s > thr) & (s > p[:, rest].max(1)); b = b[keep] * [w, h, w, h]          # an orange barrel looks a bit like a cone, a bin and a barrel: together they count
            out.append(np.concatenate([b[:, :2] - b[:, 2:] / 2, b[:, :2] + b[:, 2:] / 2, s[keep, None], q.argmax(1)[keep, None]], 1))
        return out

    def __call__(self, frames, thr=0.2):
        """frames: RGB images of one size. Per frame: [x1 y1 x2 y2 score type p(car)..p(person)] in pixels."""
        P, B = self.raw(frames)
        out = []
        for f, p, b in zip(frames, P, B):
            q = np.stack([p[:, c].max(1) if c else np.zeros(len(p)) for c in self.cols], 1)
            k = q.argmax(1); s = q.max(1); keep = s > thr
            h, w = f.shape[:2]; b = b[keep] * [w, h, w, h]
            xy = np.concatenate([b[:, :2] - b[:, 2:] / 2, b[:, :2] + b[:, 2:] / 2], 1)
            out.append(nms(np.concatenate([xy, s[keep, None], k[keep, None], q[keep]], 1)))
        return out


def for_video():
    """The detector for continuous video. DETECTOR names another one. Without a graphics card the large one is slower than the video plays, so the small one steps in."""
    import torch
    return Detector(os.environ.get("DETECTOR") or f"ustc-community/dfine-{'large' if torch.cuda.is_available() else 'small'}-obj365")


def iou(a, b):
    lt = np.maximum(a[:, None, :2], b[None, :, :2]); rb = np.minimum(a[:, None, 2:4], b[None, :, 2:4])
    i = np.clip(rb - lt, 0, None).prod(2)
    A = (a[:, 2:4] - a[:, :2]).prod(1); B = (b[:, 2:4] - b[:, :2]).prod(1)
    return i / (A[:, None] + B[None] - i + 1e-9)


def nms(d, t=0.6):
    """One object reported under two type names: keep the stronger. People and two-wheelers compete only with their own."""
    d = d[np.argsort(-d[:, 4])]
    if not len(d): return d
    grp = np.where(d[:, 5] <= 3, 0, d[:, 5]); m = iou(d, d); keep = []; A = (d[:, 2:4] - d[:, :2]).prod(1); inside = m * (A[:, None] + A[None]) / (1 + m) / A[:, None]
    for i in range(len(d)):
        # a weak box inside a stronger one is a part of the same vehicle
        if all((m[i, j] <= t and not (inside[i, j] > .85 and d[i, 4] < .7 * d[j, 4])) or grp[i] != grp[j] for j in keep): keep.append(i)
    return d[keep]
