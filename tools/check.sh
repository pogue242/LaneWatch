# Judge the open half of the held-out cameras again, with drawn and with found lanes, and score both. sh tools/check.sh A
K=$(.venv/Scripts/python -c "import json;print(','.join(json.load(open('labels/held_split.json'))['$1']))")
(LANES_FROM=labels/heldout LANE_DB=data/state/test_drawn.db .venv/Scripts/python -W ignore -m lanewatch.store $K > data/state/c1.log 2>&1; LANE_DB=data/state/test_drawn.db .venv/Scripts/python tools/score_events.py london $1 show > data/state/drawn_$1.txt 2>&1) &
.venv/Scripts/python -W ignore -m lanewatch.store $K > data/state/c2.log 2>&1; .venv/Scripts/python tools/score_events.py london $1 show > data/state/found_$1.txt 2>&1; wait
echo DRAWN; sed -n 2,11p data/state/drawn_$1.txt; echo FOUND; sed -n 2,11p data/state/found_$1.txt
