"""Lanes from hours of traffic, on a made-up street.  Run: .venv/Scripts/python tests/test_paths.py"""
import sys
from pathlib import Path
import cv2, numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lanewatch import lanes as L, paths
from lanewatch.ground import Ground

W, H = 960, 540; G = Ground(800, .35, 8.0, W, H); Z = np.linspace(12, 60, 60)          # a street that runs straight away from the camera
LINES = (.9, 2.6)                                                                          # paint on both sides of the bike lane


def picture(paint=True, cover=None):
    im = np.full((H, W, 3), 95, np.uint8)
    for x in LINES if paint else (): p = [G.to_picture(np.stack([np.full(60, x + d), Z], 1)) for d in (-.08, .08)]; cv2.fillPoly(im, [np.r_[p[0], p[1][::-1]].round().astype(np.int32)], (225, 225, 225))
    if cover: a, b = cover; q = G.to_picture(np.array([[-1, a], [5, a], [5, b], [-1, b]], float)); cv2.fillPoly(im, [q.round().astype(np.int32)], (60, 90, 50))
    return im


def drives(n, x, bike=False, back=False, seed=0):
    r = np.random.default_rng(seed); out = []
    for _ in range(n): z = np.linspace(r.uniform(12, 18), r.uniform(45, 58), 25); out.append((bike, np.stack([x + r.normal(0, .25) + r.normal(0, .05, 25), z[::-1] if back else z], 1)))
    return out


def off(l, want):
    """Middle of the lane at half its length, in meters away from where it should be."""
    k = len(l["left"]) // 2; return abs(G.to_street(np.array([l["left"][k], l["right"][k]], float))[:, 0].mean() - want)


def test():
    cars, bikes = drives(120, -1.0), drives(20, 1.75, True, seed=1); find = lambda D, im: paths.find(D, G, im, W)
    q = find(cars + bikes, picture()); by = {l["type"]: l for l in q}
    assert sorted(l["type"] for l in q) == ["bike", "travel"] and by["bike"]["conf"] == .8 and off(by["bike"], 1.75) < .2 and off(by["travel"], -1.0) < .7 and {l["dir"] for l in q} == {"away"}, q
    q = {l["type"]: l for l in find(cars + bikes, picture(cover=(20, 26)))}; assert q["bike"]["conf"] == .8 and off(q["bike"], 1.75) < .25          # a tree hides part of the paint
    assert [l["conf"] for l in find(cars + bikes, picture(False)) if l["type"] == "bike"] == [.65]                    # no paint: less certain
    assert [l["type"] for l in find(cars + drives(20, -1.0, True, seed=1), picture())] == ["travel"]                      # bicycles in the travel lane don't make a bike lane
    assert "bike" not in [l["type"] for l in find(cars + drives(60, 1.75, seed=2) + bikes, picture())]                   # cars drive there all the time
    assert "bike" not in [l["type"] for l in find(cars + bikes[:4], picture())]                                             # four bicycles are too few
    assert find(cars[:10] + bikes, picture()) == []                                                                            # too little traffic to say anything
    two = [l for l in find(cars + drives(120, -4.4, back=True, seed=3), picture()) if l["type"] == "travel"]; assert sorted(l["dir"] for l in two) == ["away", "toward"]


def test_corridor():
    """A road that bends in an S and has no lines: the way the cars take is the lane."""
    from lanewatch.paths import corridor
    s = np.linspace(0, 60, 40); R = np.random.default_rng(0); road = lambda o: np.stack([12 * np.sin(s / 10) + o, 12 + s], 1)
    D = [(False, road(o)[::1 if i % 2 else -1]) for i, o in enumerate(R.normal(0, .5, 60))]; l = corridor(D, G); assert len(l) == 1 and l[0]["type"] == "travel" and l[0]["dir"] == "none"
    a, b = (G.to_street(np.array(l[0][e])) for e in ("left", "right")); w = np.hypot(*(a - b).T); assert 2 < np.median(w) < 5
    m = (a + b) / 2; assert np.median(np.abs(m[:, 0] - 12 * np.sin((m[:, 1] - 12) / 10))) < 1
    assert corridor(D[:20], G) == []                                                          # too few cars


if __name__ == "__main__": test(); test_corridor(); print("ok")
