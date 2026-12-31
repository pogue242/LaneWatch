"""Openly licensed street photos from Wikimedia Commons, for teaching the lane finder kinds of street that London doesn't have.
  python tools/photos.py add LIST.json 3 17 29      take these entries of a list (title, page, url, thumb, license, license_url, artist)
People and license plates are blurred before a picture is saved. Author, license and address go to labels/v3/tasks.json and from there onto the labeling page.
Only licenses that allow changed copies are taken: CC BY, CC BY-SA, CC0 and public domain."""
import hashlib, json, os, re, sys, time, urllib.request
from pathlib import Path
import cv2, numpy as np
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R)); V3 = R / os.environ.get("LABEL_DIR", "labels/v3")
OK = re.compile(r"^(CC0|CC BY(-SA)?[ -]\d|CC BY(-SA)?$|Public domain|No restrictions)")


def blur(im, x1, y1, x2, y2):
    h, w = im.shape[:2]; a, b, c, d = int(max(x1, 0)), int(max(y1, 0)), int(min(x2, w)), int(min(y2, h))
    if c - a > 2 and d - b > 2: k = im[b:d, a:c]; n = max(9, (c - a) // 7, (d - b) // 6); im[b:d, a:c] = cv2.GaussianBlur(cv2.resize(cv2.resize(k, (max(1, (c - a) // n), max(1, (d - b) // n)), interpolation=cv2.INTER_AREA), (c - a, d - b), interpolation=cv2.INTER_LINEAR), (0, 0), 2)


def find(im, det):
    """The whole picture and four enlarged parts of it, so that small vehicles and people are found, too"""
    h, w = im.shape[:2]; tw, th = int(w * .55), int(h * .55); B = []
    for x0, y0, x1, y1, z in [(0, 0, w, h, 1)] + [(x, y, x + tw, y + th, 1.6) for y in (0, h - th) for x in (0, w - tw)]:
        k = im[y0:y1, x0:x1].copy(); k = k if z == 1 else cv2.resize(k, None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC)
        B += [(a / z + x0, b / z + y0, c / z + x0, d / z + y0, s, t) for a, b, c, d, s, t, *_ in det([k], thr=.17)[0]]
    return B


def clean(im, det):
    """im: RGB. Blurs people whole, and vehicles from below the windows to the bottom: a plate can sit anywhere there.
    It can miss some and it can blur road. Look at every picture before it is published."""
    n = 0
    for x1, y1, x2, y2, s, k in find(im, det):
        w, h = x2 - x1, y2 - y1
        if k == 6 and s > .2 and h > 14: blur(im, x1 - .1 * w - 2, y1 - .06 * h - 2, x2 + .1 * w + 2, y2 + 2); n += 1
        elif k <= 4 and w > 22: blur(im, x1, y1 + (.3 if w > 40 and h < w * 1.1 else .35) * h, x2, y2 - .02 * h); n += 1
    return n


def main(src, pick):
    from lanewatch.detect import Detector
    L = json.loads(Path(src).read_text(encoding="utf8")); f = V3 / "tasks.json"; T = json.loads(f.read_text(encoding="utf8")) if f.exists() else {}; det = None; V3.mkdir(parents=True, exist_ok=True)
    for i in pick:
        x = L[int(i)]; cam = "cc_" + hashlib.md5(x["title"].encode()).hexdigest()[:8]
        if not OK.match(x["license"]): print("license not taken:", x["license"], x["title"]); continue
        if cam in T: continue
        u = re.sub(r"/\d+px-", "/960px-", x["thumb"]); det = det or Detector("ustc-community/dfine-large-obj365", device="cpu")
        try: b = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "street-lane-research/1.0 (generic script)"}), timeout=40).read()
        except Exception as e:
            print("could not load", i, e); time.sleep(15)
            if getattr(e, "code", 0) in (403, 429): print("the site asks to stop, so stopping"); break
            continue
        im = cv2.imdecode(np.frombuffer(b, np.uint8), 1)
        if im is None: continue
        if im.shape[1] > 960: im = cv2.resize(im, (960, round(im.shape[0] * 960 / im.shape[1])), interpolation=cv2.INTER_AREA)
        im = im[:, :, ::-1].copy(); n = clean(im, det); o = R / f"data/views/{cam}/0.png"; o.parent.mkdir(parents=True, exist_ok=True); cv2.imwrite(str(o), im[:, :, ::-1])
        T[cam] = dict(doubt=.5, credit=x["artist"] or "unknown author", title=x["title"].removeprefix("File:"), source=x["page"], license=x["license"], license_url=x["license_url"], changes="made smaller, people and plates blurred")
        f.write_text(json.dumps(T, indent=1, ensure_ascii=False), encoding="utf8"); print(i, cam, im.shape[1], "x", im.shape[0], n, "places blurred", flush=True); time.sleep(5)
    from photo_credits import write
    write(); print(len(T), "pictures")


if __name__ == "__main__": main(sys.argv[2], sys.argv[3:])
