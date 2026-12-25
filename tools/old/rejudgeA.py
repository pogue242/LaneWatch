import json,sys
sys.path.insert(0,'.')
from lanewatch import store
for c in json.load(open('labels/held_split.json'))['A']: print(*store.rebuild(c),flush=True)
