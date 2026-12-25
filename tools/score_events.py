"""Compare the log with careful labels made by eye: python tools/score_events.py [auto|drawn] [london|street_scene]
A blockage counts as right when the same vehicle (boxes overlap by 40% or more) is blocking in both."""
import json, math, sys
from collections import Counter
from pathlib import Path
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R)); from lanewatch import store


SP = json.loads((R / "labels/held_split.json").read_text()); ONLY = SP["A"] if "A" in sys.argv else SP["B"] if "B" in sys.argv else None


def iou(a, b):
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1]); i = max(w, 0) * max(h, 0); return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i + 1e-9)


def wil(k, n):
    if not n: return "none"
    p, z = k / n, 1.96; c = (p + z * z / 2 / n) / (1 + z * z / n); h = z / (1 + z * z / n) * math.sqrt(p * (1 - p) / n + z * z / 4 / n / n); return f"{k} of {n} ({100*p:.0f}%, likely {100*max(0,c-h):.0f} to {100*min(1,c+h):.0f}%)"


def london(d, show=False):
    M = Counter(); miss, false = [], []; looks = 0; LB = SB = 0; cams = 0
    for f in sorted((R / "labels/events").glob("*.json")):
        cam = f.stem
        if ONLY and cam not in ONLY: continue
        J = json.loads(f.read_text())["looks"]; cams += 1
        for key, x in J.items():
            q = d.execute("select status from looks where camera=? and key=?", (cam, key)).fetchone()
            if q is None: continue
            looks += 1; S = [dict(s) for s in d.execute("select * from stops where camera=? and key=?", (cam, key))]; T = x["stands"] if x.get("usable", True) else []; used = set()
            for t in T:
                j = max((k for k in range(len(S)) if k not in used), key=lambda k: iou(json.loads(S[k]["raw"]), t["box"]), default=None); ok = j is not None and iou(json.loads(S[j]["raw"]), t["box"]) >= .4
                v = S[j]["verdict"] if ok else "not seen"; used.add(j) if ok else None; M[(t["result"], v)] += 1
                if t["result"] == "blocking" and v != "blocking": miss.append((cam, key, t["type"], t["box"], v, S[j]["why"] if ok else ""))
                if v == "blocking" and t["result"] != "blocking": false.append((cam, key, t["type"], t["box"], t["result"], S[j]["why"]))
            for k, s in enumerate(S):
                if k not in used: M[("nothing", s["verdict"])] += 1; false.append((cam, key, s["type"], json.loads(s["raw"]), "nothing there", s["why"])) if s["verdict"] == "blocking" else None
    return M, miss, false, looks, cams


def report(M, miss, false, looks, cams):
    a = sum(v for (t, _), v in M.items() if t == "blocking"); ok = M[("blocking", "blocking")]; s = sum(v for (_, q), v in M.items() if q == "blocking"); u = M[("unsure", "blocking")]
    print(f"{cams} cameras, {looks} looks"); print("blocking vehicles found:", wil(ok, a)); print("logged as blocking and right:", wil(ok, s), f"; {u} of the rest a person could not judge either" if u else ""); print("blocking ones the system left open (can't tell):", M[("blocking", "unsure")])
    V = ["blocking", "waiting", "bus_stop", "allowed", "regular", "unsure", "not seen"]; print("by eye \\ system".ljust(16), *(v.rjust(9) for v in V))
    for t in V[:5] + ["nothing"]: print(t.ljust(16), *(str(M[(t, v)]).rjust(9) for v in V))


def long_(d, cam="street_scene"):
    """Continuous video: start and end times too."""
    tot = Counter(); err = []; miss, false = [], []; sec = Counter(); n = 0
    for f in sorted((R / "labels/events_us").glob("*.json")):
        key = "long/" + f.stem; J = json.loads(f.read_text())
        if d.execute("select 1 from looks where camera=? and key=?", (cam, key)).fetchone() is None: continue
        n += 1; S = [dict(s) for s in d.execute("select * from stops where camera=? and key=?", (cam, key))]; used = set()
        for t in J["stands"]:
            def m(s): o = min(s["b"], t["end"]) - max(s["a"], t["start"]); return iou(json.loads(s["raw"]), t["box"]) if o > 0 else 0
            c = [k for k in range(len(S)) if m(S[k]) >= .4]; b = [k for k in c if S[k]["verdict"] == t["result"]] or c; used |= set(c); v = S[max(b, key=lambda k: S[k]["b"] - S[k]["a"])]["verdict"] if b else "not seen"; tot[(t["result"], v)] += 1
            if b:
                a0, b0 = min(S[k]["a"] for k in b), max(S[k]["b"] for k in b)
                if t["start"] > 1: err.append(abs(a0 - t["start"]))
                if t["end"] < J["seconds"] - 1: err.append(abs(b0 - t["end"]))
            if t["result"] == "blocking" and v != "blocking": miss.append((f.stem, t, v))
        for k, s in enumerate(S):
            if k not in used: tot[("nothing", s["verdict"])] += 1; false.append((f.stem, s["type"], s["a"], s["b"], s["box"], s["why"])) if s["verdict"] == "blocking" else None
    err.sort(); report(tot, miss, false, n, 1); print("start and end times off by", f"{err[len(err)//2]:.1f} s in the middle case, 90% within {err[int(len(err)*.9)]:.1f} s ({len(err)} times)" if err else "-"); return miss, false


if __name__ == "__main__":
    d = store.db(); a = sys.argv[1:]
    if "street_scene" in a: miss, false = long_(d)
    else: x = london(d); report(*x); miss, false = x[1:3]
    if "show" in a:
        print("MISSED"); [print("  ", *m) for m in miss]; print("WRONG"); [print("  ", *m) for m in false]
