cd "$(dirname "$0")/.."
.venv/Scripts/python - <<'P' > data/street_scene/order.txt
import json
d=json.load(open('data/street_scene/split.json')); print('\n'.join(d['build']+d['heldout']))
P
tr -d '\r' < data/street_scene/order.txt | xargs -P 4 -I{} .venv/Scripts/python -W ignore tools/street_scene.py {}
