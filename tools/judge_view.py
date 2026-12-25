"""Picture of what the engine decided for some clips: python tools/judge_view.py OUT.jpg camera:key [camera:key ...]"""
import json, sys
from pathlib import Path
import cv2, numpy as np
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R))
from lanewatch import lanes as L, events as E
from lanewatch.ground import Ground
C = dict(blocking=(230, 40, 40), waiting=(250, 200, 40), bus_stop=(60, 160, 255), allowed=(60, 200, 90), unsure=(230, 230, 230)); ims = []
for a in sys.argv[2:]:
    cam, key = a.split(":"); d = R / f"data/views/{cam}"; clip = json.loads((d / "clips.json").read_text())[key]
    f = R / f"data/lanes/fixed/{cam}_0.json"; ln = json.loads(f.read_text())["lanes"]; g = d / "ground_0.json"; G = None; t = R / f"data/tracks/{cam}/{key}.json"; sz = json.loads(t.read_text())["size"]
    if g.exists(): q = json.loads(g.read_text()); G = Ground(q.pop("f"), q.pop("a"), q.pop("h"), *sz, **q)
    r = E.one(t, clip, ln, G); im = L.draw(cv2.imread(str(t.with_suffix(".jpg")))[:, :, ::-1], ln, 2, .16, False); st = E.Street(ln, (sz[1], sz[0]), G)
    for s in r["stops"]:
        cv2.polylines(im, [np.int32(st.foot(s["box"], s["type"]) * 2)], True, C[s["verdict"]], 2, cv2.LINE_AA)
        cv2.putText(im, f"{s['type']} {s['verdict']} {s['a']:.0f}-{s['b']:.0f}", (int(s["box"][0] * 2), int(s["box"][1] * 2) + 8), 0, .42, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(im, f"{s['type']} {s['verdict']} {s['a']:.0f}-{s['b']:.0f}", (int(s["box"][0] * 2), int(s["box"][1] * 2) + 8), 0, .42, C[s["verdict"]], 1, cv2.LINE_AA)
    ims.append(im); print(a, "seen", r["seen"], "passes", len(r["passes"]), [p["kmh"] for p in r["passes"]])
    for s in r["stops"]: print("  ", s["type"], s["a"], s["b"], "lane", s["lane"], s["verdict"], "|", s["why"], s["cover"], {k: v for k, v in s["facts"].items() if v})
w = max(i.shape[1] for i in ims); n = 3 if len(ims) > 2 else len(ims); ims += [np.zeros_like(ims[0])] * (-len(ims) % n)
cv2.imwrite(sys.argv[1], np.vstack([np.hstack(ims[i:i + n]) for i in range(0, len(ims), n)])[:, :, ::-1])
