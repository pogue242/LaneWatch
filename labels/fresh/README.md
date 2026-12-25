# Labels for the 40 fresh streets

Read `labels/GUIDE.md` (lanes) and `labels/EVENTS.md` (what stands in the road) first. They hold, with these changes:

- Set `LABELER=first` (or `second`) in the environment for `tools/lane_label.py`. Lanes go in `labels/fresh/<first|second>/lanes/<camera>_0.json`. The picture is `labels/fresh/pictures/<camera>.png`.
- `LABELER=first python tools/lane_label.py show CAMERA`, then write the file, then `draw` to check it.
- `python tools/event_look.py first CAMERA OUTDIR` writes sheets for that camera's looks (up to 5 in late daylight and 5 after dark, each about 9 s, three pictures per look). The looks are already lined up with the lane picture: give boxes in its 352x288 pixels.
- Save `labels/fresh/<first|second>/events/<camera>.json` in the form EVENTS.md gives, with every look in `labels/fresh/looks.json` listed. Night looks where you can't tell: say `unsure`, or `"usable": false` if the road can't be seen.
- Never open: `data/tracks`, `data/lanes`, `data/lanewatch.db`, the LaneWatch page, the other labeler's folder. Never run the detector, `lanewatch.work` or `lanewatch.add` on these cameras.
- Draw every lane, crossing, side street, bus stop, bike lane, parking strip and loading bay you can make out, also far away, down to about 5 px wide. Look at real clips (`data/clips/CAMERA/...mp4`, frames saved as pictures) to see where vehicles drive, where cars are parked as a rule, and where buses stop.
