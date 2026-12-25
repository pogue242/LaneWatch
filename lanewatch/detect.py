"""Vehicle detector: D-FINE with Objects365 classes, on the graphics card through PyTorch.
(DirectML gives wrong numbers for this model, so it isn't used.)"""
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
        self.half = False      # half precision gives NaN on GTX 16-series cards
        lab = self.m.config.id2label
        self.cols = [[int(k) for k, v in lab.items() if KIND.get(v, v) == t] for t in TYPES]
        self.size = size

    def __call__(self, frames, thr=0.2):
        """frames: RGB images of one size. Per frame: [x1 y1 x2 y2 score type p(car)..p(person)] in pixels."""
        t = self.t
        x = np.stack([cv2.resize(f, (self.size, self.size), interpolation=cv2.INTER_LINEAR) for f in frames])
        with t.inference_mode(), t.autocast(self.dev, dtype=t.float16, enabled=self.half):
            r = self.m(t.from_numpy(x).to(self.dev).permute(0, 3, 1, 2).float() / 255)
        P = r.logits.float().sigmoid().cpu().numpy(); B = r.pred_boxes.float().cpu().numpy()
        out = []
        for f, p, b in zip(frames, P, B):
            q = np.stack([p[:, c].max(1) if c else np.zeros(len(p)) for c in self.cols], 1)
            k = q.argmax(1); s = q.max(1); keep = s > thr
            h, w = f.shape[:2]; b = b[keep] * [w, h, w, h]
            xy = np.concatenate([b[:, :2] - b[:, 2:] / 2, b[:, :2] + b[:, 2:] / 2], 1)
            out.append(nms(np.concatenate([xy, s[keep, None], k[keep, None], q[keep]], 1)))
        return out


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
