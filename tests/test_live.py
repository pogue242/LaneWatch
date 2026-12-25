"""The live page: a queue at a light isn't a blockage, a long stay and a car in a bike lane are, and turning the pictures of a stream into boxes works."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lanewatch import stream as S

kind = {1: "travel", 2: "travel", 3: "bike"}
stay = lambda a, b, lanes=(1,), v="blocking": dict(a=a, b=b, lanes=list(lanes), verdict=v, why="3 went past in its direction while it stood")


def verdicts(J): S.crowd(J, kind); return [q["verdict"] for q in J]


# three wait side by side while the turning lane drives on
assert verdicts([stay(60, 118), stay(62, 118, [2], "waiting"), stay(70, 118, [2], "waiting")]) == ["unsure", "waiting", "waiting"]
# alone, or with one other: stays a blockage
assert verdicts([stay(60, 118), stay(62, 118, [2], "waiting")])[0] == "blocking"
# longer than a round of the light
assert verdicts([stay(2, 118), stay(62, 118, [2], "waiting"), stay(70, 118, [2], "waiting")])[0] == "blocking"
# nobody waits for the light in a bike lane
assert verdicts([stay(60, 118, [1, 3]), stay(62, 118, [2], "waiting"), stay(70, 118, [2], "waiting")])[0] == "blocking"
# others that came only just now don't count
assert verdicts([stay(60, 118), stay(115, 118, [2], "waiting"), stay(116, 118, [2], "waiting")])[0] == "blocking"
# a box between two detections lies between them
assert S.between([(0, [[0, 0, 10, 10]]), (1, [[4, 0, 14, 10]])], .5) == [[2, 0, 12, 10]]
for x in S.listed(): assert (S.DIR / f"{x['file']}.png").exists() and x["url"].startswith("https://"), x["id"]
print("ok")
