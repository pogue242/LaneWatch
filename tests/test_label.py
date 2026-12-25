"""Saving a label: what goes in comes out, skipped areas survive, bad input is refused, and an older version is kept. Works on a copy."""
import json, os, sys, tempfile, shutil
from pathlib import Path
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R)); T = Path(tempfile.mkdtemp()); os.environ["LABEL_DIR"] = str(T)
from lanewatch import label
import cv2, numpy as np

I = "cc_test"; (T / "tasks.json").write_text(json.dumps({I: dict(doubt=.5), "cc_sure": dict(doubt=.1), "cc_unsure": dict(doubt=.9), "cc_start": dict(doubt=.2, first=True)}))
pic = R / f"data/views/{I}/0.png"; pic.parent.mkdir(parents=True, exist_ok=True); cv2.imwrite(str(pic), np.zeros((60, 100, 3), np.uint8))
L = [dict(type="bike", dir="away", left=[[10, 59], [20, 10]], right=[[30, 59], [25, 10]], type_from="paint", paint=["bike symbol"]), dict(type="crosswalk", dir="away", left=[[0, 5], [50, 5]], right=[[0, 9], [50, 9]])]


def refused(f, *a, **k):
    try: f(*a, **k)
    except (ValueError, KeyError): return True
    return False


try:
    assert [q["id"] for q in label.queue()] == ["cc_start", "cc_unsure", I, "cc_sure"]           # the short set to start with, then most doubt first
    label.save(I, dict(lanes=L, skip=[[[0, 0], [9, 0], [9, 9]]], notes="n"), by="agent"); q = label.one(I)
    assert q["state"] == "agent" and q["width"] == 100 and len(q["lanes"]) == 2 and q["lanes"][0]["paint"] == ["bike symbol"] and q["lanes"][1]["dir"] == "none"
    label.save(I, dict(lanes=L[:1])); q = label.one(I)                                         # the page doesn't send skipped areas: they stay
    assert q["state"] == "person" and q["skip"] == [[[0, 0], [9, 0], [9, 9]]] and len((T / "history.jsonl").read_text().splitlines()) == 1
    assert label.queue()[-1]["id"] == I                                                          # checked by a person: to the end
    assert refused(label.save, I, dict(lanes=[])) and refused(label.save, I, dict(lanes=[{**L[0], "type": "river"}])) and refused(label.save, I, dict(lanes=[{**L[0], "left": [[1, 1]]}]))
    assert refused(label.one, "../../x") and refused(label.save, "nobody", dict(lanes=L))
    label.save(I, dict(lanes=[], usable=False)); assert not label.one(I)["usable"]
    print("ok")
finally: shutil.rmtree(T); shutil.rmtree(pic.parent)
