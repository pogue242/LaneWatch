"""Fetch Street Scene runs (MERL, CC BY-SA 4.0) and store each as one 15 fps video: data/street_scene/<run>.mp4"""
import io, os, re, sys, zipfile
from fractions import Fraction
from pathlib import Path
import av
sys.path.insert(0, str(Path(__file__).parent))
from zip_remote import Remote
OUT = Path(__file__).resolve().parent.parent / "data/street_scene"
URL = "https://zenodo.org/api/records/10870472/files/StreetScene.zip/content"
z = zipfile.ZipFile(io.BufferedReader(Remote(URL, 12 << 20), 1 << 20))
for run in sys.argv[1:]:
    o = OUT / f"{run}.mp4"
    if o.exists(): continue
    n = sorted((i for i in z.infolist() if re.search(rf"/{run}/\d+\.jpg$", i.filename)), key=lambda i: i.header_offset)
    tmp = o.with_suffix(".part.mp4"); c = av.open(str(tmp), "w"); s = c.add_stream("h264", rate=15); s.width, s.height, s.pix_fmt = 1280, 720, "yuv420p"
    s.options = dict(crf="21", preset="veryfast"); s.thread_count = 2
    first = int(n[0].filename[-9:-4])
    for i in n:
        im = av.open(io.BytesIO(z.read(i)), format="jpeg_pipe" if False else None); f = next(im.decode(video=0)).reformat(format="yuv420p")
        f.pts = int(i.filename[-9:-4]) - first; f.time_base = Fraction(1, 15); f.pict_type = 0
        for p in s.encode(f): c.mux(p)
    for p in s.encode(): c.mux(p)
    c.close(); os.replace(tmp, o); print(run, len(n), round(o.stat().st_size / 1e6), "MB", flush=True)
