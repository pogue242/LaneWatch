"""Vehicles that stand in a lane all day must never make the log say that this is fine.  Run: .venv/Scripts/python tests/test_parking_rule.py"""
import sys
from pathlib import Path
import cv2, numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lanewatch import store

LANE = dict(id=1, left=[[100, 280], [100, 100]], right=[[140, 280], [140, 100]])
T = [i * 300.0 for i in range(120)]                      # ten hours, one look every five minutes


def day(kind="travel", by="found", through=0, line=None, reach=(280, 100), verdict="blocking", short=False, **facts):
    """Twelve vehicles, one after another, take the same spot all day. Returns what the log says about them, or about one short stop between them."""
    ev = []; box = [105, 180, 135, 210]
    for i in range(12):
        s = dict(lane=1, type="car", box=box, key=f"k{i}", facts=dict(facts), verdict=verdict)
        ev.append(dict(first=i * 3000.0, last=i * 3000.0 + 2700, n=10, box=box, long=False, verdict=verdict, why="", conf=.8, best=s, lanes=[1], key=f"k{i}", stops=[s]))
    if short: s = dict(lane=1, type="van", box=box, key="s", facts={}, verdict=verdict); ev.append(dict(first=2800.0, last=2810.0, n=1, box=box, long=False, verdict=verdict, why="", conf=.8, best=s, lanes=[1], key="s", stops=[s]))
    over = np.zeros((288, 352), np.uint16); over[100:280, 100:140] = 50; over[195:212, 100:140] = through; bg = np.full((288, 352, 3), 90, np.uint8)
    if line: cv2.line(bg, (100, reach[0]), (100, reach[1]), line, 2)
    ln = [dict(LANE, type=kind, by=by)]; ag = store.spoken_for(ln, over, bg)
    store.rows(ev, {1: kind}, ag); store.habits(ev, {1: kind}, T, ln, ag); return {e["verdict"] for e in (ev[-1:] if short else ev)}


def film(hours=10, n=12, stay=2700, kind="travel", by="found", through=0, line=None, short=False):
    """The same in one long recording. Returns what it says about the vehicles, or about one short stop between them."""
    ev = []; box = [105, 180, 135, 210]
    for i in range(n + short):
        b = 60 if i == n else stay; s = dict(lane=1, type="car", box=box, key="k", a=i * 3000.0, b=i * 3000.0 + b, facts={}, verdict="blocking")
        ev.append(dict(first=s["a"], last=s["b"], n=1, box=box, long=True, verdict="blocking", why="", conf=.8, best=s, lanes=[1], key="k", stops=[s]))
    over = np.zeros((288, 352), np.uint16); over[100:280, 100:140] = 50; over[195:212, 100:140] = through; bg = np.full((288, 352, 3), 90, np.uint8)
    if line: cv2.line(bg, (100, 280), (100, 100), line, 2)
    ln = [dict(LANE, type=kind, by=by)]; store.habits(ev, {1: kind}, [0.0], ln, store.spoken_for(ln, over, bg), hours * 3600); return {e["verdict"] for e in (ev[-1:] if short else ev)}


def test():
    assert film() == {"regular"}                                               # long recordings follow the same rule
    assert film(hours=3) == {"blocking"}, "watched too short"
    assert film(n=2) == {"blocking"}, "two vehicles are no habit"
    assert film(hours=40, n=5) == {"blocking"}, "the spot is mostly free"
    assert film(short=True) == {"blocking"}, "a short stop isn't excused by others that parked there"
    assert film(through=30) == film(line=(60, 60, 200)) == film(kind="bike") == film(by="user") == {"blocking"}
    assert day() == {"regular"}                                                # nothing speaks for or against: its own kind, never "allowed"
    for k in ("bus", "bike"): assert day(k) == {"blocking"}, k                  # a bus or bike lane blocked all day stays blocked
    assert day(line=(60, 60, 200)) == {"blocking"}, "red line"
    assert day(line=(40, 200, 220)) == {"blocking"}, "yellow line"
    assert day(line=(60, 60, 200), reach=(280, 220)) == {"blocking"}, "the line can only be seen nearer to the camera"
    bg = np.full((288, 352, 3), 90, np.uint8); bg[:, :100] = (60, 130, 130); assert store.curb_line(bg, LANE) == {"left": False, "right": False}, "a yellowish sidewalk isn't a line"
    assert day(through=30) == {"blocking"}, "traffic drives through"
    assert day(in_bus_stop=.6) == {"blocking"} and day(no_stop=.6) == {"blocking"}, "bus stop, crosswalk, keep-clear box"
    assert day(by="user") == {"blocking"}, "the user has set what the lane is for"
    assert day(short=True) == {"blocking"}, "a short stop isn't excused by others that parked there"
    assert day("bike", doubt=True, maybe=True, verdict="unsure") == {"regular"}          # not sure it is a bike lane: kept apart, not lost in "can't tell"
    assert day("parking", doubt=True, verdict="allowed") == {"regular"}        # the system's own guess is no proof
    for k in ("parking", "loading"): assert day(k, verdict="allowed") == {"regular"} and day(k, by="user", verdict="allowed") == {"allowed"}, "even a guess it is sure of proves nothing, a lane the user has set does"
    for k in ("travel", "bus", "bike"):
        for t in (0, 30): assert "allowed" not in day(k, through=t)
    a = dict(LANE, type="travel"); assert store.same_lane(a, dict(a)) and not store.same_lane(dict(a, type="bike"), a) and not store.same_lane(dict(a, left=[[60, 280], [60, 100]]), a)


if __name__ == "__main__": test(); print("ok")
