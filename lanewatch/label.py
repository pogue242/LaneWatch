"""Pictures that need their lanes drawn or checked, for the labeling page (web/label.html).
labels/v3/tasks.json      what to label: {id: {"doubt": 0 to 1, "credit": ..., "source": ..., "license": ...}}; the picture is data/views/<id>/0.png
labels/v3/drafts/<id>.json     lanes the network found, a start for whoever draws
labels/v3/lanes/<id>_0.json    the label, in the form of labels/v2 (LANES.md), with who made it: "agent" or "person"
"skip" in a label: areas where nobody can tell from the picture; training ignores them.
Older versions of a label are kept in labels/v3/history.jsonl."""
import json, os, re, threading, time
from pathlib import Path
from . import lanes as L

ROOT = Path(__file__).resolve().parent.parent
V3 = Path(os.environ.get("LABEL_DIR", ROOT / "labels/v3"))                     # another folder for trying things out
ID = re.compile(r"^[A-Za-z0-9_.\-]+$")
DIRS = ("toward", "away", "left", "right", "both", "none")
LOCK = threading.Lock()


def _read(p): return json.loads(p.read_text(encoding="utf8")) if p.exists() else None


def tasks(): return _read(V3 / "tasks.json") or {}


def picture(i):
    if not ID.match(i) or i not in tasks(): raise KeyError(i)
    return ROOT / f"data/views/{i}/0.png"


def queue():
    """Everything there is to label: what no person has checked comes first, and of that the short set to start with, then what the network doubts most."""
    r = []
    for i, t in tasks().items():
        q = _read(V3 / f"lanes/{i}_0.json"); r.append(dict(id=i, state=q.get("by", "agent") if q else "draft", doubt=t.get("doubt", .5), usable=q.get("usable", True) if q else True, first=bool(t.get("first"))))
    return sorted(r, key=lambda x: (x["state"] == "person", not x["first"], -x["doubt"], x["id"]))


def one(i):
    import cv2
    t = tasks()[i]; h, w = cv2.imread(str(picture(i))).shape[:2]; q = _read(V3 / f"lanes/{i}_0.json"); d = _read(V3 / f"drafts/{i}.json") or dict(lanes=[])
    return dict(id=i, width=w, height=h, state=q.get("by", "agent") if q else "draft", lanes=(q or d)["lanes"], usable=q.get("usable", True) if q else True, notes=(q or {}).get("notes", ""), skip=(q or {}).get("skip", []), draft=d["lanes"], credit=t.get("credit", ""), source=t.get("source", ""), license=t.get("license", ""))


def save(i, b, by="person"):
    picture(i); usable = bool(b.get("usable", True)); out = []
    for n, l in enumerate(b["lanes"], 1):
        if l.get("type") not in L.TYPES: raise ValueError("unknown lane type")
        if l.get("dir") not in DIRS: raise ValueError("unknown direction")
        q = {k: [[round(float(x), 1), round(float(y), 1)] for x, y in l[k]] for k in ("left", "right")}
        if min(len(q["left"]), len(q["right"])) < 2 or max(len(q["left"]), len(q["right"])) > 60: raise ValueError("a lane edge needs 2 to 60 points")
        out.append(dict(id=n, type=l["type"], dir="none" if l["type"] in ("crosswalk", "junction", "bus_stop") else l["dir"], **q, **{k: l[k] for k in ("type_from", "paint") if k in l}))
    if usable and not out: raise ValueError("Draw at least one lane, or mark the picture as not usable.")
    p = V3 / f"lanes/{i}_0.json"; p.parent.mkdir(parents=True, exist_ok=True)
    with LOCK:
        old = _read(p); skip = [[[round(float(x), 1), round(float(y), 1)] for x, y in a] for a in b.get("skip", (old or {}).get("skip", []))]
        if old:
            with open(V3 / "history.jsonl", "a", encoding="utf8") as f: f.write(json.dumps(dict(id=i, **old)) + "\n")
        t = p.with_suffix(".tmp"); t.write_text(json.dumps(dict(lanes=out, notes=str(b.get("notes", ""))[:500], usable=usable, skip=skip, by=by, at=time.strftime("%Y-%m-%d %H:%M")), indent=None), encoding="utf8"); os.replace(t, p)
