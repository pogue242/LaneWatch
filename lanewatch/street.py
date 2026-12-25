"""What a model trained on 25,000 street pictures from around the world (Mapillary Vistas) sees on an empty road: bike lanes, crosswalks, parking, curbs, markings.
It gives the lane network hints for the kinds of lane that London examples are too few to teach.  python -m lanewatch.street   fills the store for every drawn camera."""
import json, sys
from pathlib import Path
import cv2, numpy as np, torch
ROOT = Path(__file__).resolve().parent.parent
NAME = "facebook/mask2former-swin-large-mapillary-vistas-semantic"
KEEP = ["Bike Lane", "Crosswalk - Plain", "Lane Marking - Crosswalk", "Parking", "Service Lane", "Road", "Sidewalk", "Curb", "Curb Cut", "Pedestrian Area", "Lane Marking - General", "Barrier", "Terrain", "Vegetation", "Building"]


class Street:
    def __init__(s, dev=None):
        from transformers import Mask2FormerForUniversalSegmentation as M
        s.dev = dev or ("cuda" if torch.cuda.is_available() else "cpu"); s.m = M.from_pretrained(NAME, cache_dir=str(ROOT / "models/hf"), local_files_only=True).eval().to(s.dev)
        n = {v: int(k) for k, v in s.m.config.id2label.items()}; s.ix = [n[k] for k in KEEP if k in n]; s.names = [k for k in KEEP if k in n]

    @torch.inference_mode()
    def __call__(s, img, width=1024):
        """RGB picture -> classes x 104 x 128 (float16), averaged over the picture and its mirror."""
        h, w = img.shape[:2]; H = int(round(h * width / w / 32)) * 32; x = cv2.resize(img, (width, H), interpolation=cv2.INTER_CUBIC).astype("f4") / 255; x = torch.from_numpy(((x - [.485, .456, .406]) / [.229, .224, .225]).astype("f4")).permute(2, 0, 1)[None].to(s.dev); out = 0
        for f in (False, True):
            r = s.m(pixel_values=x.flip(3) if f else x); c = r.class_queries_logits.float().softmax(-1)[0, :, :-1][:, s.ix]; m = r.masks_queries_logits.float().sigmoid()[0]; y = torch.einsum("qc,qhw->chw", c, m); out = out + (y.flip(2) if f else y)
        return cv2.resize((out / 2).cpu().numpy().transpose(1, 2, 0), (256, 208), interpolation=cv2.INTER_AREA).transpose(2, 0, 1).astype("f2")


def store(cam, v):
    return ROOT / f"data/views/{cam}/{v}_street.npz"


if __name__ == "__main__":
    # the empty road and three single looks of every drawn building camera
    from .lanenet import load
    s = None
    for f in sorted(p for d in sys.argv[1:] or ["labels/lanes"] for p in (ROOT / d).glob("*.json")):
        cam, v = f.stem.rsplit("_", 1); o = store(cam, v)
        if o.exists(): continue
        D = load([f])
        if not D: continue
        s = s or Street(); x = D[0]; L = x["looks"][np.unique(np.linspace(0, len(x["looks"]) - 1, 3).astype(int))]
        np.savez_compressed(o, bg=s(x["bg"]), looks=np.stack([s(i.copy()) for i in L]), pics=L); print(cam, flush=True)
