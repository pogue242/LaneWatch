"""The test on 13 street photos that no lane network was trained on (labels/v3_test). Written before any network saw them. Run once.
  python tools/photo_test.py            the lane network in use, and the one from before for comparison
A lane counts as found when it overlaps the one drawn by eye by half or more (what both cover, divided by what either covers). Parts of a photo where nobody can tell are left out."""
import hashlib, json, sys
from pathlib import Path
import cv2, numpy as np
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R)); F = R / "labels/v3_test"
from lanewatch import lanenet as N, lanes as L, netlanes as nl


def main():
    lock = json.loads((F / "LOCK.json").read_text())["sha256"]; files = sorted((F / "lanes").glob("*.json"))
    for name, h in lock.items(): assert hashlib.sha256((R / "data/views" / name if name.endswith(".png") else F / "lanes" / name).read_bytes()).hexdigest() == h, f"{name} was changed after it was locked"
    assert all(f.name in lock for f in files), "a label isn't locked"
    for fold in ("all", "moreall"):
        net = N.get(fold); rows = []; print(f"\nlanenet2_{fold}.pt")
        for f in files:
            q = json.loads(f.read_text(encoding="utf8")); cam = f.stem[:-2]; bg = cv2.imread(str(R / f"data/views/{cam}/0.png"))[:, :, ::-1].copy(); sh = bg.shape[:2]
            if not q["usable"]: continue
            ln, _ = nl.both(net, bg, None, "right", None, False, nl.saved(cam, 0)); ok = np.ones(sh, np.uint8); [cv2.fillPoly(ok, [np.int32(a)], 0) for a in q["skip"]]; ok = ok > 0
            ln = [l for l in ln if (m := L.raster([l], sh, 1) > 0).any() and (m & ok).sum() > .5 * m.sum()]; r = nl.match(ln, q["lanes"], sh); rows.append(r)
            print("  ", cam, "by eye:", ", ".join(l["type"] for l in q["lanes"]), "| system:", ", ".join(l["type"] for l in ln) or "nothing", "| right:", sum(int(v[0]) for v in r[0].values()))
        t, a = nl.table(rows); s = sum(r[0][k] for r in rows for k in r[0]); print(f"   {len(rows)} photos: right shape {a[0]} of {a[1]}; right shape and type {s[0]} of {s[2]} drawn, {s[1]} reported"); [print("     ", k, v) for k, v in t.items() if not v.startswith("0 right of 0 found, 0 drawn")]


if __name__ == "__main__": main()
