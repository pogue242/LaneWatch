"""The lane test on streets of two cities LaneWatch had never seen: Austin at dusk and Toronto at night (labels/v4_test). Written before any network saw them.
  python tools/city_test.py lock                  once, when the drawings are done: from then on nothing may change
  python tools/city_test.py moreall dinoall       run and compare the networks, first one = today's
One picture per street, so this is harder than a camera the system has watched for a while. A lane counts as right when it has the right type and overlaps the one drawn by eye by half
or more. Areas where nobody can tell are left out.
Rule for a new default, set in advance: more lanes right than today's network, summed over both cities, and no larger share of wrong lanes among those it draws."""
import hashlib, json, sys
from pathlib import Path
import cv2, numpy as np
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R)); F = R / "labels/v4_test"
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()


def lock():
    assert not (F / "LOCK.json").exists(), "already locked"; T = json.loads((F / "tasks.json").read_text()); S = {}
    for i in T: S[f"labels/v4_test/lanes/{i}_0.json"] = sha(F / f"lanes/{i}_0.json"); S[f"data/views/{i}/0.png"] = sha(R / f"data/views/{i}/0.png")
    (F / "LOCK.json").write_text(json.dumps(dict(note="Drawn on 2026-12-25 by two AI agents who saw no output of the system. Never train on them.", sha256=S), indent=1)); print(len(T), "streets locked")


def main(nets):
    from lanewatch import lanenet as N, lanes as L, netlanes as nl
    for p, h in json.loads((F / "LOCK.json").read_text())["sha256"].items(): assert sha(R / p) == h, f"{p} was changed after it was locked"
    T = json.loads((F / "tasks.json").read_text()); out = {}
    for name in nets:
        net = N.get(name); out[name] = {}
        for i in T:
            q = json.loads((F / f"lanes/{i}_0.json").read_text(encoding="utf8"))
            if not q["usable"] or not q["lanes"]: continue
            bg = cv2.imread(str(R / f"data/views/{i}/0.png"))[:, :, ::-1].copy(); sh = bg.shape[:2]; ln, _ = nl.both(net, bg, None, "right", None, False, nl.saved(i, 0))
            ok = np.ones(sh, np.uint8); [cv2.fillPoly(ok, [np.int32(a)], 0) for a in q["skip"]]; ok = ok > 0
            ln = [l for l in ln if (m := L.raster([l], sh, 1) > 0).any() and (m & ok).sum() > .5 * m.sum()]; out[name][i] = nl.match(ln, q["lanes"], sh)
            d = R / f"data/state/city_test/{name}"; d.mkdir(parents=True, exist_ok=True); cv2.imwrite(str(d / f"{i}.jpg"), np.hstack([L.draw(bg, q["lanes"], 1.4), L.draw(bg, ln, 1.4)])[:, :, ::-1])
        for c in ("Austin", "Toronto", ""):
            rows = [r for i, r in out[name].items() if c in T[i]["city"]]; t, a = nl.table(rows); s = [sum(r[0][k][j] for r in rows for k in r[0]) for j in range(3)]
            print(f"\n{name}, {c or 'both'}: {len(rows)} streets; right shape {a[0]} of {a[1]}; right shape and type {s[0]} of {s[2]} drawn by eye ({s[0]/max(s[2],1):.0%}), {s[0]} of {s[1]} it drew ({s[0]/max(s[1],1):.0%})")
            if not c: [print("   ", k.ljust(10), v) for k, v in t.items() if not v.startswith("0 right of 0 found, 0 drawn")]
    if len(nets) == 2:                                                                    # the same streets drawn again and again at random: how sure is the difference
        a, b = (np.array([[sum(r[0][k][j] for k in r[0]) for j in range(3)] for r in out[n].values()], float) for n in nets); g = np.random.default_rng(0); k = g.integers(0, len(a), (4000, len(a)))
        d = b[k][:, :, 0].sum(1) / b[k][:, :, 2].sum(1) - a[k][:, :, 0].sum(1) / a[k][:, :, 2].sum(1); print(f"\n{nets[1]} finds {100*(b[:,0].sum()/b[:,2].sum()-a[:,0].sum()/a[:,2].sum()):+.1f} points more ({100*np.quantile(d,.025):+.1f} to {100*np.quantile(d,.975):+.1f})")


if __name__ == "__main__": lock() if sys.argv[1:] == ["lock"] else main(sys.argv[1:])
