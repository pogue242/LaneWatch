"""Watch the five New York test cameras in daylight, each as a new street, so that the evening results stay.  python tools/nyc_day.py 09:00 [minutes per camera]
Waits for that time, then takes two cameras at a time. Only results are kept."""
import sys, time
from datetime import datetime, timedelta
from pathlib import Path
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R))
from lanewatch import store, study

C = ["1 Ave at 110 St", "9 Ave at 23 St", "9 Ave at 49 St", "2 Ave at E 14 St", "E 14 St at Irving Pl"]
h, m = map(int, sys.argv[1].split(":")); now = datetime.now(); at = now.replace(hour=h, minute=m, second=0); at += timedelta(days=at <= now); mins = float(sys.argv[2]) if len(sys.argv) > 2 else 12
S = study.stills(); K = [next(x for x in S if x["name"].startswith(c)) for c in C]; print("waiting for", at, [k["name"] for k in K], flush=True)
while datetime.now() < at: time.sleep(min(60, max(1, (at - datetime.now()).total_seconds())))
def state(n): return study.listing(store.db(), n)[0]
todo, run = list(K), []
while todo or run:
    run = [n for n in run if state(n)["state"] in study.WORKING or print(n, {k: state(n)[k] for k in ("camera", "state", "note", "watched")}, flush=True)]
    if todo and len(run) < 2:
        k = todo[0]
        try: run.append(study.create(dict(stream=k["id"], name=k["name"] + ", daylight", saving="results", end_min=mins))); todo.pop(0)
        except ValueError as e: print(k["name"], "waits:", e, flush=True); time.sleep(120)
    time.sleep(20)
print("done", flush=True)
