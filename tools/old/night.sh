cd /c/Users/pogue/Documents/Claude_Work/LaneWatch; P=".venv/Scripts/python -W ignore"
date; $P data/state/rejudgeA.py > data/state/rejudgeA.log 2>&1; $P tools/score_stands_found.py > data/state/far2.txt; $P tools/score_events.py auto london A > data/state/far2_events.txt; cat data/state/far2.txt data/state/far2_events.txt
OK=$($P -c "
import re;s=open('data/state/far2.txt').read()
r=re.search(r'says occupied (\d+) of (\d+).*same answer (\d+) of (\d+)',s);a,b,c,d=map(int,r.groups());print('keep' if c/d>330/375 and a>50 else 'back')")
echo "small vehicles rule: $OK"
if [ "$OK" = back ]; then cp data/state/events_before_far.py lanewatch/events.py; fi
$P tests/test_parking_rule.py || exit 1
sha256sum lanewatch/*.py models/lanenet2_all.pt > labels/v2/fresh/system.sha256
echo "FRESH START"; date
( $P -m lanewatch.work fresh > data/state/work_fresh.log 2>&1 ) &
W=$!
sleep 600
until $P -c "
import sys,json
from pathlib import Path
from lanewatch import clip
C=json.load(open('labels/v2/fresh/looks.json'))
n=sum(not clip.out_path(p).exists() for c in C for p in (Path('data/clips').resolve()/c).rglob('*.mp4'))
print(n,flush=True);sys.exit(n>40)"; do sleep 300; done
sleep 420; touch data/state/work.stop; wait $W; sleep 5
$P - <<'Q'
import json,sys
from lanewatch import background,work,store
for c in json.load(open('labels/v2/fresh/looks.json')):
    try: background.build(c,True); work.ready(c); print(*store.rebuild(c),flush=True)
    except Exception as e: print('failed',c,repr(e)[:200],flush=True)
Q
sha256sum -c labels/v2/fresh/system.sha256 --quiet && echo "system unchanged"
$P tools/score_fresh2.py > data/state/score_fresh.txt 2>&1; echo "FRESH DONE"; date; cat data/state/score_fresh.txt
$P tools/astoria.py W 9,10,11,12,13,14,15,16,18 2>&1 | grep -v Loading; $P tools/astoria.py J 2>&1 | grep -v Loading
$P tools/score_long.py show > data/state/score_long.txt 2>&1; echo "LONG DONE"; date; cat data/state/score_long.txt
( nohup $P -m lanewatch.work core,heldout > data/state/work.log 2>&1 & )
