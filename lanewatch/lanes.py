"""Lane shapes. A lane is a left and a right edge, each a list of picture points from near to far (seen from the camera).
{"id": 1, "type": "bus", "dir": "away", "left": [[x, y], ...], "right": [[x, y], ...], "conf": 0.9, "why": "..."}
type: travel bus bike parking bus_stop loading crosswalk junction    dir: toward away both none (as seen by the camera)
"""
import json
from pathlib import Path
import cv2, numpy as np

ROOT = Path(__file__).resolve().parent.parent
TYPES = ["travel", "bus", "bike", "parking", "bus_stop", "loading", "crosswalk", "junction"]
COLOR = dict(travel=(150, 160, 175), bus=(232, 140, 40), bike=(38, 166, 120), parking=(88, 120, 220), bus_stop=(244, 208, 63),
             loading=(170, 90, 200), crosswalk=(245, 245, 245), junction=(210, 200, 60))      # RGB


def polygon(l):
    return np.float32(list(l["left"]) + list(l["right"])[::-1])


def raster(lanes, shape, scale=1.0):
    """Lane number (1..) per pixel, later lanes on top."""
    m = np.zeros((int(shape[0] * scale), int(shape[1] * scale)), np.uint8)
    for i, l in enumerate(lanes, 1): cv2.fillPoly(m, [np.int32(np.round(polygon(l) * scale))], i)
    return m


def draw(img, lanes, scale=1.0, alpha=0.32, names=True):
    im = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC) if scale != 1 else img.copy()
    o = im.copy()
    for l in lanes: cv2.fillPoly(o, [np.int32(polygon(l) * scale)], COLOR[l["type"]])
    im = cv2.addWeighted(o, alpha, im, 1 - alpha, 0)
    for l in lanes:
        for e in ("left", "right"): cv2.polylines(im, [np.int32(np.float32(l[e]) * scale)], False, COLOR[l["type"]], 2, cv2.LINE_AA)
        if names:
            c = (np.float32(l["left"][0]) + np.float32(l["right"][0])) / 2 * .6 + (np.float32(l["left"][-1]) + np.float32(l["right"][-1])) / 2 * .4
            t = f"{l.get('id','')} {l['type']} {l.get('dir','')}"
            cv2.putText(im, t, (int(c[0] * scale) - 30, int(c[1] * scale)), 0, .5, (0, 0, 0), 3, cv2.LINE_AA)
            cv2.putText(im, t, (int(c[0] * scale) - 30, int(c[1] * scale)), 0, .5, (255, 255, 255), 1, cv2.LINE_AA)
    return im
