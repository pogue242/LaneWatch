"""Cones, barrels and dumpsters in the road.  Run: .venv/Scripts/python tests/test_things.py"""
import json, sys, tempfile
from pathlib import Path
import cv2, numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lanewatch import events as E, things as T


def lane(i, kind, x): return dict(id=i, type=kind, dir="away", left=[[x, 396], [x, 40]], right=[[x + 80, 396], [x + 80, 40]])
LANES = [lane(1, "parking", 100), lane(2, "bike", 180), lane(3, "travel", 260)]
CONE, BIN = T.KINDS.index("cone"), T.KINDS.index("bin")


def looks(box, a, b, end=600, kind=CONE, score=.7, hide=()):
    """One look every five seconds. The thing stands at box from a to b, hidden from view between the times in hide."""
    r = np.random.default_rng(0); return [(t, [[*(np.array(box) + r.normal(0, .6, 4)), score, kind]] if a <= t <= b and not any(x <= t <= y for x, y in hide) else []) for t in range(0, end, 5)]


def says(things, cars=()):
    st = E.Street(LANES, (396, 704)); return [(x["lane"], x["verdict"], x["type"]) for x in T.judge(things, st, [E.Car(k, st) for k in cars])]


def car(i, t, box, stops=()): return dict(id=i, type="car", p=[0] * 6, score=.7, n=len(t), cut=False, stops=[list(s) for s in stops], t=list(t), box=[list(b) for b in box])


def test():
    q = T.settle(looks([210, 250, 226, 280], 100, 400))
    assert len(q) == 1 and q[0]["kind"] == "cone" and (q[0]["a"], q[0]["b"], q[0]["whole"]) == (100, 400, False)
    assert says(q) == [(2, "blocking", "cone")]
    assert T.settle(looks([210, 250, 226, 280], 0, 600))[0]["whole"]
    assert len(T.settle(looks([210, 250, 226, 280], 100, 400, hide=[(200, 280)]))) == 1, "a bus in front of it for a while"
    assert not T.settle(looks([210, 250, 226, 280], 100, 115)), "only for a moment"
    assert not T.settle([(t, [[210 + t, 250, 226 + t, 280, .7, CONE]]) for t in range(0, 300, 5)]), "somebody carries it"
    # two names for one thing are one thing; two cones side by side are two
    assert len(T.settle([(t, [[210, 250, 226, 280, .7, CONE], [211, 250, 227, 281, .4, BIN]]) for t in range(0, 300, 5)])) == 1
    assert len(T.settle([(t, [[210, 250, 226, 280, .7, CONE], [234, 250, 250, 280, .7, CONE]]) for t in range(0, 300, 5)])) == 2
    # where it stands decides
    at = lambda x, w=16, **k: T.settle(looks([x, 250, x + w, 280], 100, 400, **k))
    assert says(at(130)) == [] and says(at(20)) == [], "in the parking lane and on the sidewalk it is in nobody's way"
    assert says(at(270, 50, kind=BIN)) == [(3, "blocking", "bin")]
    assert [v for _, v, _ in says(at(253, 15))] == ["unsure"], "on the line between two lanes, like a post that belongs to the street"
    assert [v for _, v, _ in says(at(210, score=.32))] == ["unsure"], "hard to see"
    lying = dict(kind=CONE if isinstance(CONE, str) else "cone", a=0, b=300, box=[270, 290, 282, 299], score=.8, seen=1, whole=True); st = E.Street(LANES, (396, 704), None); assert [x["verdict"] for x in T.judge([lying], st)] == ["unsure"], "a few pixels, wider than high: something orange, but not surely a cone in the way"
    # a part of a parked vehicle, and a lid that everybody drives over
    assert says(at(290), [car(1, [0, 300, 600], [[270, 200, 335, 285]] * 3, [(0, 600, [270, 200, 335, 285])])]) == []
    over = [car(i, [100 + 20 * i + j / 5 for j in range(30)], [[262, 330 - 10 * j, 336, 390 - 10 * j] for j in range(30)]) for i in range(6)]
    assert says(at(290), over) == [] and says(at(290), over[:1]) == [(3, "blocking", "cone")]


def test_height():
    # a cone eight meters high isn't one
    st = E.Street(LANES, (396, 704), E.Ground(494.12, .1299, 5.297, 704, 396)); f = lambda h: len(T.judge([dict(kind="cone", a=0, b=300, box=[210, 300 - h, 222, 300], score=.7, seen=1, whole=True)], st))
    X = st.g.to_street(np.array([[216., 300.], [217., 300.]])); px = 1 / np.hypot(*(X[1] - X[0])); assert f(.7 * px) == 1 and f(4 * px) == 0


def test_one():
    # from the record to the entry, next to an ordinary parked car
    r = dict(status="ok", size=[704, 396], seconds=600, frames=3000, long=True, tracks=[car(1, np.arange(0, 600, 5.), [[105, 200, 175, 260]] * 120, [(0, 595, [105, 200, 175, 260])])], things=T.settle(looks([210, 250, 226, 280], 100, 400)))
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "x.json"; f.write_text(json.dumps(r)); s = E.one(f, {}, LANES)["stops"]
        assert sorted((x["type"], x["verdict"]) for x in s) == [("car", "allowed"), ("cone", "blocking")], "one of each"
        r.pop("things"); f.write_text(json.dumps(r)); assert [x["type"] for x in E.one(f, {}, LANES)["stops"]] == ["car"], "older records have no things"


if __name__ == "__main__": test(); test_height(); test_one(); print("ok")
