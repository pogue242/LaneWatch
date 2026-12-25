"""Pictures of logged events, one row each, first and last look: python tools/event_sheet.py OUT.jpg "where ..." [max]"""
import json, sqlite3, sys
from pathlib import Path
import cv2, numpy as np
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R)); from lanewatch import lanes as L, video, store
d = store.db(); rows = []
for e in d.execute("select * from events where " + sys.argv[2] + " limit " + (sys.argv[3] if len(sys.argv) > 3 else "6")).fetchall():
    S = d.execute("select * from stops where event=? order by key", (e["id"],)).fetchall(); ln, _ = store.lanes_for(e["camera"]); ims = []
    for s in (S[0], S[-1]):
        p = R / f"data/clips/{e['camera']}/{s['key']}.mp4"
        if s["key"].startswith("long/"): im = cv2.imread(str(R / f"data/tracks/{e['camera']}/{s['key']}.jpg"))[:, :, ::-1]
        else: im = min(video.frames(p, 4), key=lambda x: abs(x[0] - (s["a"] + s["b"]) / 2))[1]
        im = L.draw(im, [l for l in ln if l["id"] in json.loads(e["lanes"])], 2, .15, False); b = [int(v * 2) for v in json.loads(s["raw"])]
        cv2.rectangle(im, (b[0] - 2, b[1] - 2), (b[2] + 2, b[3] + 2), (255, 40, 40), 1); cv2.putText(im, f"{s['type']} {e['verdict']}: {e['why'][:62]}", (6, 48), 0, .5, (0, 0, 0), 4); cv2.putText(im, f"{s['type']} {e['verdict']}: {e['why'][:62]}", (6, 48), 0, .5, (255, 255, 90), 1); ims.append(im)
    rows.append(np.hstack(ims))
n = (len(rows) + 1) // 2; rows += [np.zeros_like(rows[0])] * (2 * n - len(rows)); cv2.imwrite(sys.argv[1], np.hstack([np.vstack(rows[:n]), np.vstack(rows[n:])])[:, :, ::-1])
