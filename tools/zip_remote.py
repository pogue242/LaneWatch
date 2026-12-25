"""List or fetch single files from a large zip on a server that allows range requests.
python tools/zip_remote.py list URL            python tools/zip_remote.py get URL OUTDIR PREFIX [PREFIX ...]"""
import io, sys, time, urllib.request, zipfile
from pathlib import Path


class Remote(io.RawIOBase):
    def __init__(s, url, block=4 << 20):
        s.url, s.pos, s.block, s.cache = url, 0, block, {}
        r = s._open(0, 0); s.size = int(r.headers["Content-Range"].split("/")[1]); r.close()
    def _open(s, a, b):
        for k in range(6):
            try: return urllib.request.urlopen(urllib.request.Request(s.url, headers={"Range": f"bytes={a}-{b}", "User-Agent": "zip-reader/1.0"}), timeout=60)
            except Exception:
                if k == 5: raise
                time.sleep(3 * (k + 1))
    def seekable(s): return True
    def readable(s): return True
    def tell(s): return s.pos
    def seek(s, o, w=0): s.pos = o if w == 0 else s.pos + o if w == 1 else s.size + o; return s.pos
    def readinto(s, buf):
        n = min(len(buf), s.size - s.pos)
        if n <= 0: return 0
        i = s.pos // s.block
        if i not in s.cache:
            if len(s.cache) > 3: s.cache.pop(next(iter(s.cache)))
            for k in range(6):
                try: s.cache[i] = s._open(i * s.block, min((i + 1) * s.block, s.size) - 1).read(); break
                except OSError:
                    if k == 5: raise
        o = s.pos - i * s.block; d = s.cache[i][o:o + n]; buf[: len(d)] = d; s.pos += len(d); return len(d)


if __name__ == "__main__":
    z = zipfile.ZipFile(io.BufferedReader(Remote(sys.argv[2]), 1 << 20))
    if sys.argv[1] == "list":
        import collections; g = collections.defaultdict(lambda: [0, 0])
        for i in z.infolist():
            k = "/".join(i.filename.split("/")[:3]); g[k][0] += 1; g[k][1] += i.compress_size
        for k, (n, b) in sorted(g.items()): print(k, n, round(b / 1e6))
    else:
        out = Path(sys.argv[3]).resolve()
        for i in z.infolist():
            if i.is_dir() or not any(i.filename.startswith(p) for p in sys.argv[4:]): continue
            p = (out / i.filename).resolve()
            if not p.is_relative_to(out) or p.suffix.lower() not in (".jpg", ".png", ".txt", ".md", ".json", ".csv"): continue
            if p.exists() and p.stat().st_size == i.file_size: continue
            p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(z.read(i))
