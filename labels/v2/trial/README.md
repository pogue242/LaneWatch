# Trial of the label rules

Two labelers, a and b, work apart. Neither sees the other's folder or any other label of these streets.
1. Lanes: draw all six streets in `looks.json` by `labels/v2/LANES.md`, on `given/CAMERA.png`, before opening any `given/*.json`. Save `trial/<a|b>/lanes/CAMERA_0.json`. Draw your lanes on the enlarged picture and check them.
2. Vehicles: by `labels/v2/VEHICLES.md`, using the lanes in `given/CAMERA_0.json` (not your own), for every look in `looks.json`. Clips: `data/clips/CAMERA/LOOK.mp4`. `python tools/event_look.py london CAMERA OUTDIR` makes sheets, but look at more pictures than those to tell standing from creeping. Save `trial/<a|b>/vehicles/CAMERA.json`.
3. `trial/<a|b>/unclear.md`: every place where a rule left you a choice, which rule, and how you chose. This is as important as the labels.
Never open: `data/tracks`, `data/lanes`, `data/lanewatch.db`, `data/state`, `critique/`, `labels/events`, `labels/heldout`, `labels/fresh`, `labels/lanes`, the LaneWatch page. Don't run the detector.
