import json,sys,time
from pathlib import Path
sys.path.insert(0,'.')
from lanewatch import store
C=sorted({f.stem.rsplit('_',1)[0] for f in Path('data/lanes/auto').glob('*.json') if any(l['type'] in('parking','loading') and l.get('by')=='found' for l in json.loads(f.read_text())['lanes'])})
H=json.load(open('labels/held_split.json'))['A']; C=[c for c in H if c in C]+[c for c in C if c not in H]
print(len(C),flush=True)
for c in C:
    try: print(*store.rebuild(c),flush=True)
    except Exception as e: print(c,'failed',e,flush=True)
print('REJUDGED')
