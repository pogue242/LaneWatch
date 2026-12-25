"""Mistakes seen in the New York video that must not come back.  Run: .venv/Scripts/python tests/test_long_rules.py"""
import sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lanewatch import events as E

SPOT = [300, 200, 360, 250]


def car(i, a, b, q=SPOT, come=None, go=None, kind="car"):
    """A track that stands at q from a to b. come and go: how many pixels away it was first and last seen, None if it never moved."""
    t, B = [], []
    if come is not None: t += [a - 2, a - 1]; B += [[v + (come if j % 2 == 0 else 0) for j, v in enumerate(q)], [v + (come / 2 if j % 2 == 0 else 0) for j, v in enumerate(q)]]
    n = max(3, int(b - a)); t += np.linspace(a, b, n).tolist(); B += [list(q)] * n
    if go is not None: t += [b + 1, b + 2]; B += [[v - (go / 2 if j % 2 == 0 else 0) for j, v in enumerate(q)], [v - (go if j % 2 == 0 else 0) for j, v in enumerate(q)]]
    return dict(id=i, type=kind, p=[0, 0, 0, 0, 0, 0], score=.7, n=len(t), cut=False, stops=[[a, b, list(q)]], t=t, box=B)


def stands(K): return sorted((k["stops"][0][0], k["stops"][0][1], bool(k.get("part"))) for k in E.mend(K) if k["stops"])


# three lanes that go up the picture: parking, bike, travel; a crosswalk over their far end
def lane(i, kind, x): return dict(id=i, type=kind, dir="away" if kind != "crosswalk" else "none", left=[[x, 396], [x, 40]], right=[[x + 80, 396], [x + 80, 40]])
LANES = [lane(1, "parking", 100), lane(2, "bike", 180), lane(3, "travel", 260), dict(id=4, type="crosswalk", dir="none", left=[[90, 100], [350, 100]], right=[[90, 60], [350, 60]])]


def says(K):
    st = E.Street(LANES, (396, 704)); return [(x["a"], x["verdict"]) for x in E.judge([E.Car(k, st) for k in E.mend(K)], st, 600, long=True)]


def test():
    # two cars, one after the other, at a light: two stops. Before, they were one long blockage
    assert stands([car(1, 100, 120, come=200, go=90), car(2, 150, 170, [306, 203, 368, 254], come=200, go=90)]) == [(100, 120, False), (150, 170, False)]
    # a parked car whose track is taken over by passing cars at both ends: still one stop
    assert stands([car(1, 100, 120, go=200), car(2, 130, 300, come=200)]) == [(100, 300, False)]
    # a parked car that the detector loses for a moment is still one stop, also when a passing car takes over its track at one end
    assert stands([car(1, 100, 120), car(2, 130, 300)]) == [(100, 300, False)]
    assert stands([car(1, 100, 120, go=200), car(2, 130, 300)]) == [(100, 300, False)]
    assert stands([car(1, 100, 120), car(2, 130, 300, come=200)]) == [(100, 300, False)]
    # an open door beside a parked van, against a car that really drives up behind it
    van, door = car(1, 0, 600, [100, 200, 250, 330], kind="van"), [245, 260, 280, 330]
    assert (100, 200, True) in stands([van, car(2, 100, 200, door)])
    assert (100, 200, False) in stands([van, car(2, 100, 200, door, come=300)])
    # a van that stands in the middle of the bike lane is still a blockage
    assert says([car(1, 100, 200, [185, 220, 255, 290], come=200, go=200, kind="van")]) == [(100, "blocking")]
    # also at the lower border, when it takes the whole lane; not when only a part of it seems to reach in
    assert says([car(1, 100, 200, [182, 300, 258, 396], come=200, go=200, kind="van")]) == [(100, "blocking")]
    assert says([car(1, 100, 200, [130, 300, 215, 396], come=200, go=200)]) == [(100, "unsure")]
    # on the crosswalk at the end of the bike lane for a short time
    assert says([car(1, 100, 125, [190, 50, 250, 95], come=200, go=200)]) == [(100, "unsure")]


def test_cut_off():
    # a car that the lower border cuts in half, against a whole truck that also touches it (both from the New York video, January)
    L = [lane(1, "parking", 100), lane(2, "bike", 180), dict(id=3, type="travel", dir="away", left=[[704, 330], [0, 200]], right=[[704, 270], [0, 170]])]
    st = E.Street(L, (396, 704), E.Ground(494.12, .1299, 5.297, 704, 396, -.0855))
    assert st.visible([293, 328, 546, 396], "car") < .7 < st.visible([244, 211, 583, 393], "truck")


def test_stop_line():
    from lanewatch.store import stop_line
    def stay(a, dur, box=(60, 220, 100, 255), lane=3, cover=.6): return dict(first=a, last=a + dur, box=list(box), long=True, verdict="blocking", best=dict(lane=lane, type="car", cover={str(lane): cover}))
    def says(e, n=12): Q = [stay(100 * i, 30 + i, (60 + i % 3, 220, 100 + i % 3, 255)) for i in range(n)]; stop_line(Q + [e], {2: "bike", 3: "travel"}, 4 * 3600); return e["verdict"]
    assert says(stay(5000, 60)) == "unsure"                                         # one more car at the light
    assert says(stay(5000, 60), n=4) == "blocking"                                  # hardly anyone else stopped there
    assert says(stay(5000, 250)) == "blocking"                                      # much longer than the others
    assert says(stay(5000, 60, (160, 220, 200, 255))) == "blocking"                 # somewhere else
    assert says(stay(5000, 60, lane=2, cover=.9)) == "blocking"                     # squarely in the bike lane, however many do it
    assert says(stay(5000, 60, lane=2, cover=.5)) == "unsure"


def test_shared():
    """A narrow road that both directions share: room to squeeze past a parked pickup doesn't make it allowed."""
    f = lambda **k: E.verdict(type("C", (), dict(type="car", p=[0] * 6))(), {1: "travel"}, 1, {1: (.6, .5)}, {1: .5}, 400, dict(dict(strip=False, found=True, doubt=False, ahead=0, behind=0, beside=0, passed=5, flow=5, around=0, single=False, small=False, room=3.2, still_share=0, moved_before=True, moved_after=False), **k), 0, 0, True)[0]
    assert f(shared=False) == "allowed" and f(shared=True) == "blocking"


def test_strip():
    """A strip where vehicles keep standing, of unknown use, beside a bike lane."""
    L = [dict(lane(1, "travel", 100), by="traffic", conf=.3), lane(2, "bike", 180), lane(3, "travel", 260)]; st = E.Street(L, (396, 704)); f = lambda box, kind: [x["verdict"] for x in E.judge([E.Car(k, st) for k in [car(1, 100, 700, box, come=200, go=200, kind=kind)]], st, 900, True)]
    assert f([102, 200, 172, 260], "car") == ["unsure"] and f([110, 200, 250, 330], "truck") == ["blocking"]


def test_green():
    """Cars that wait at a light while the lane beside them drives (Los Angeles), against a car that really blocks the lane."""
    from lanewatch.store import green
    kind = {2: "bike", 3: "travel"}
    def stay(a, b, lane=3, key="x", verdict="waiting", end=True): return dict(first=a, last=b, key=key, long=True, verdict=verdict, lanes=[lane], end_seen=end, best=dict(type="car", facts={}))
    def says(e, others, watched=3600): green(others + [e], kind, watched); return e["verdict"]
    queue = lambda b: [stay(b - 60, b - 3), stay(b - 50, b + 4), stay(b - 40, b + 6)]
    assert says(stay(100, 180, verdict="blocking"), queue(180)) == "unsure"                     # left with the others
    assert says(stay(100, 180, verdict="blocking"), queue(140)) == "blocking"                   # the others left, it stood on
    assert says(stay(100, 180, verdict="blocking"), queue(180)[:1]) == "blocking"               # one other can be chance
    assert says(stay(100, 180, 2, verdict="blocking"), queue(180)) == "blocking"                # in the bike lane
    assert says(stay(100, 600, verdict="blocking"), queue(600)) == "blocking"                   # far longer than any light
    assert says(stay(100, 180, key="y", verdict="blocking"), queue(180)) == "blocking"          # another recording
    rounds = [s for t in range(200, 1200, 120) for s in queue(t)]
    assert says(stay(100, 160, verdict="blocking"), rounds, 1200) == "unsure"                   # a light every two minutes
    assert says(stay(100, 420, verdict="blocking"), rounds, 1200) == "blocking"
    assert says(stay(100, 200, verdict="unsure"), rounds, 1200) == "waiting"                    # left at green with the others
    assert says(stay(100, 200, end=False, verdict="unsure"), rounds, 1200) == "unsure"          # nobody saw it leave
    assert says(stay(100, 160, verdict="blocking"), rounds[:6], 1200) == "blocking"             # two waves don't make a light


if __name__ == "__main__": test(); test_cut_off(); test_stop_line(); test_strip(); test_green(); test_shared(); print("ok")
