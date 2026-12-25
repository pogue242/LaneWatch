# The 40 fresh streets, second version of the rules

Rules: `labels/v2/LANES.md`, `labels/v2/VEHICLES.md`.
- Pictures `pictures/CAMERA.png`, looks `looks.json` (up to 4 by day, up to 3 after dark), clips `data/clips/CAMERA/LOOK.mp4`.
- Lanes go to `lanes/CAMERA_0.json`, vehicles to `vehicles/CAMERA.json`.
- `.venv/Scripts/python tools/event_look.py v2 CAMERA OUTDIR` draws the lanes on the picture and makes sheets of all looks with three pictures each, lined up with the lane picture.
- Never open: `data/tracks`, `data/lanes`, `data/lanewatch.db`, `data/state`, `critique/`, `labels/events`, `labels/heldout`, `labels/fresh/judge`, `labels/fresh/*/events`, the LaneWatch page. Never run the detector, `lanewatch.work` or `lanewatch.add`.
- Nobody tells the builder anything about single streets.
