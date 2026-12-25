"""Pack the data the log and the training need into a few files small enough for Git: python tools/pack.py
tools/setup.py puts it back. Video isn't packed, only the short clips that were labeled by eye (they are in Git as they are)."""
import io, json, lzma, sqlite3, sys, tarfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import cv2, numpy as np
R = Path(__file__).resolve().parent.parent; OUT = R / "bundle"


def add(t, name, data): i = tarfile.TarInfo(name); i.size = len(data); t.addfile(i, io.BytesIO(data))


def tracks(job):
    n, cams = job
    with lzma.open(OUT / f"tracks_{n}.tar.xz", "wb", preset=2) as z, tarfile.open(fileobj=z, mode="w") as t:
        for c in cams:
            for f in sorted((R / "data/tracks" / c).rglob("*.json")): add(t, f.relative_to(R).as_posix(), f.read_bytes())


def looks(_):
    """Eight empty-road looks for every camera view with hand-drawn lanes: what the lane network learns from."""
    with tarfile.open(OUT / "looks.tar", "w") as t:
        for f in sorted((R / "labels/lanes").glob("*.json")):
            cam, v = f.stem.rsplit("_", 1); z = R / f"data/views/{cam}/{v}.npz"
            if not z.exists(): continue
            a = np.load(z)["a"]
            for i in np.unique(np.linspace(0, len(a) - 1, min(len(a), 8)).astype(int)): add(t, f"data/views/{cam}/{v}_look_{i:03d}.jpg", cv2.imencode(".jpg", a[i][:, :, ::-1], [1, 95])[1].tobytes())


def log(_):
    d = sqlite3.connect(f"file:{(R / 'data/lanewatch.db').as_posix()}?mode=ro", uri=True); (OUT / "lanewatch.db.xz").write_bytes(lzma.compress(d.serialize(), preset=4))


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True); C = sorted(p.name for p in (R / "data/tracks").iterdir() if p.is_dir())
    with ProcessPoolExecutor(5) as x:
        J = [x.submit(tracks, (n, C[n::4])) for n in range(4)] + [x.submit(looks, 0), x.submit(log, 0)]
        for j in J: j.result()
    print([(p.name, round(p.stat().st_size / 1e6, 1)) for p in sorted(OUT.iterdir())])
