"""After cloning: put the packed data back in its place and fetch the three public models.
  python tools/setup.py            everything
  python tools/setup.py data       only the data and videos
Files that are already there are left alone."""
import lzma, sys, tarfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
R = Path(__file__).resolve().parent.parent; B = R / "bundle"
MODELS = [("ustc-community/dfine-small-obj365", "2f6da2b7f591abc61a55beda9debd67aca3ef4d3"),
          ("ustc-community/dfine-large-obj365", "2dc2718932a27647f1fa8a287dbfdf67376fa636"),
          ("facebook/mask2former-swin-large-mapillary-vistas-semantic", "4772b6bf101d91f2534c106dc524d906aeb3c68a")]


def unpack(f):
    n = 0
    with tarfile.open(f) as t:
        for m in t:
            p = R / m.name
            if not m.isfile() or p.exists(): continue
            p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(t.extractfile(m).read()); n += 1
    return f"{f.name}: {n} files"


def data():
    (R / "data/state").mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(5) as x:
        for r in x.map(unpack, sorted(B.glob("*.tar*"))): print(r, flush=True)
    db = R / "data/lanewatch.db"
    if not db.exists(): db.write_bytes(lzma.decompress((B / "lanewatch.db.xz").read_bytes())); print("lanewatch.db")
    import cv2, numpy as np
    V = defaultdict(list)
    for p in sorted(R.glob("data/views/*/*_look_*.jpg")): V[p.parent / (p.name.split("_look_")[0] + ".npz")].append(p)
    for z, P in V.items():
        if not z.exists(): np.savez_compressed(z, a=np.stack([cv2.imread(str(p))[:, :, ::-1] for p in P]))
    print(len(V), "camera views ready for training")


def videos():
    import footage
    for d in sorted(p.parent for p in footage.F.glob("*/*/parts.json")): print(footage.join(d), flush=True)


def models():
    from huggingface_hub import snapshot_download
    for n, r in MODELS: print(snapshot_download(n, revision=r, cache_dir=str(R / "models/hf"), allow_patterns=["*.json", "*.safetensors"]))


    # the programs ask for the newest version by name, so point that name at the version used here
    for n, r in MODELS: f = R / "models/hf" / ("models--" + n.replace("/", "--")) / "refs/main"; f.parent.mkdir(exist_ok=True); f.write_text(r)


if __name__ == "__main__":
    data(); videos()
    if "data" not in sys.argv: models()
