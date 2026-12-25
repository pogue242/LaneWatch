# Plan

## What the footage is really like
TfL clips: 352 x 288, 25 fps, about 10 seconds, a new one every few minutes. So one camera gives many short looks, not a continuous film. That decides the method:
- Inside a clip there is real motion: who moves, who stands still, who goes round whom, and speeds.
- Between clips there is a gap. A stopped vehicle can be confirmed as the same one by its place and look. Its start and end are only known to the gap, so every time is a range (earliest, latest).
- The same code must also take ordinary continuous video, where times are exact.

## Method
1. **Ingest.** Clip + time. Reject frozen, corrupt, grey "in use" and too-dirty clips, and count them as time not seen. Line the clip up with the camera's reference view: small shifts are corrected, a turned camera starts a new view or pauses logging.
2. **Detect.** A small transformer detector (D-FINE, Apache licence, trained on Objects365, which has its own van class) at 640 px on the graphics card. Fine-tune on our own build-set frames if checks show a need.
3. **Track** inside a clip with motion prediction. Vehicles hidden by a truck or bus are kept, not ended.
4. **Lanes.** Background picture from many clips (vehicles removed) + traffic maps (where vehicles go, in what direction, where they stand). A segmentation network trained on lanes drawn by hand for the build cameras gives lane type per pixel; it is then turned into clean lane shapes. OpenStreetMap near the camera is an extra hint for type, never the only one. Every lane has a confidence and can be fixed by dragging.
5. **Ground scale.** Fit the camera height, tilt and zoom from the known size of cars and buses along their tracks. Give speeds only when that fit is good.
6. **Stops to events.** A stopped vehicle gets one of: blocking, waiting (queue or signal), bus at its stop, parked where parking is allowed, can't tell. Evidence: others passing it in the same direction, lane ahead empty or also stopped, seen again in the next clips, traffic moving in the lane while it stands, position against the lane and stop line, bus at a stop box. The reasons are stored with each entry.
7. **Store** in SQLite: passes, stops, looks (every clip, good or not), lane versions. Blocked share = blocked looks / good looks, with a range that respects how close in time the looks are.
8. **Pages.** Camera view with lanes, lane timelines, events to check with clip, lane editor, compare before/after with a control street, export.
9. **Privacy.** People aren't logged. Head and plate areas in shown clips are blurred; at this resolution neither can be read anyway. Vehicle looks are compared only at the same spot, and thrown away when the stop ends. Clips are deleted after a set time.

## Checking it
- 45 held-out cameras, drawn at random from cameras nobody had looked at. Never used for training or tuning.
- Labels made before the system's output is seen: lanes; and every stopped vehicle over runs of consecutive clips, with lane, type, class and first/last clip. Two labellers, differences settled.
- Report: lanes found and typed right; blockages found and false ones; type; count error; time error. Real and rendered apart, with ranges.
- Long continuous public video with a suitable licence for exact start and end times. Rendered streets for rare cases.

## Order
Recording now. Then detector and tracker on real clips; backgrounds; first lanes; first events and page (first version). Then hand-drawn lanes, training, labels, checks, rendered streets, before/after.

## Score log (Street Scene, continuous video)
- Dec 23, 9:00 am NY. First pass on 4 of 8 held-out videos (007, 010, 025, 031), before anything was tuned on them: 3 logged blockages, all wrong, all in Test010; no real blockage in these videos. Test010 is moved to the build set from here on. Test007, 020, 021, 025, 029, 031, 032 stay held out.
- 9:05 am. Found through Test010 (build): vehicles that stood for less than half of a long video were thrown out as "bare road", because the typical picture of the video doesn't show them. Now the picture at that moment is used. Same 4 videos after the fix: 24 of 28 waits logged, 0 blockages logged, start and end times 0.4 s off in the middle case.
- 9:25 am. 7 of 8 videos (021 to come), lanes drawn by hand, first pass on 020, 029, 032: blocking stands 2 of 3 found (the third, a 5-second stop, was called waiting), 1 wrong blockage (Test029, car at the lower border). Times 0.4 s off in the middle case, 90% within 1.1 s. Not looked into, because these videos are held out.
- Speeds: the scale from vehicle sizes was checked against British lane dashes (6 m apart) on 22 build cameras: typical difference 10%, worst 51%. Dashes are now part of the fit, and London speeds are only given where the dashes agree within 12%.
- 9:36 am. Vehicles passed, counted by eye on 5 minutes of 3 held-out videos. Before the fix: 31 motor vehicles by eye, 53 logged. Fixed on two build videos (one count per line crossed, doubles joined, bikes found with their rider). After: 27 of 31 found, 2 extra, 25 of 27 with the right type; bicycles 11 of 19, 0 extra.
- 9:50 am. London, 45 held-out cameras, 225 looks, fully automatic (lanes found by the system), first pass: blocking stands 5 of 26 found, 8 more left as can't tell; 5 of 32 logged blockages right. Lanes: 127 of 289 drawn lanes found by the strict measure (over half overlap and right type), direction right 114 of 115, travel road area 74% found and 86% right. Too weak. The held-out cameras are now split: set A for looking into errors, set B stays closed.
- 10:25 am. London held-out after fixes made on set A (rows of parked vehicles, room left beside a vehicle at the curb, buses that aren't red, lane types the network is unsure of, no "parking" guess before 4 hours of footage).
  - Set A, used for the fixes: found lanes 16 of 19 blocking stands, 16 of 19 entries right; drawn lanes 14 of 19 and 14 of 27.
  - Set B, scored once: found lanes 4 of 7 (57%, likely 25 to 84%), 4 of 8 entries right (50%, likely 22 to 78%); drawn lanes 6 of 7 and 6 of 11. Not fully blind: the first printout listed errors from both halves, and the rule for buses that aren't red came from a truck in B. A fresh set of cameras or looks is needed for a clean number.
  - The entries are looks of a few vehicles (B: 3 blocking vehicles), so the ranges are really wider than shown.
- 10:20 am. Critic round 2: first car at a light logged as blocked, an invented bike lane, claims in the README. Rules changed (critique/answers.md). Set A after that: found lanes 14 of 19 found and 14 of 14 right; drawn lanes 9 of 19 and 9 of 14, 3 of the other 5 unclear to the labeler too. Set B not scored again.
- Clean check to come: 40 new cameras ("fresh"), drawn at random at 10:20 am from all that lie over 250 m from any camera used so far. Recorded from now into the night, labeled first, processed after. Nobody looks at them while rules or lanes are being changed.
- 10:25 am. Bus stops learned from looks (buses in 3+ looks, other vehicles hardly ever). Checked first on build cameras, where every such spot was a drawn stop. Set A, buses at a stop recognized: drawn lanes 5 -> 12 of 25, found lanes 0 -> 3 of 25. Blockage scores unchanged.
- 10:35 am. Why vehicles are missed on found lanes (set A): 78 of about 120 stand outside every lane, mostly because lanes stop too early in the distance or a side street has none; few are at the curb. The lane fit leaned away from the measured ground, so it now has to stay close to it (.006). Set A: 63 -> 67 of 139 lanes; build cameras left out of training: no change (108 of 170). Lanes now also go on as far as vehicles do. Buses at a stop 3 -> 5 of 25, blockages 14 of 19 found and 14 of 15 right. The setting was picked on set A, so its score isn't blind. Side streets still get no lanes.
- 11:00 am. All 45 held-out cameras got new lanes: 123 of 267 (42 cameras; on 3 the camera's main view has changed). By type: travel 100 of 198, bus 8 of 16, bike 1 of 18 (was 3), crosswalk 0 of 11. More looks brought out two painted markings logged as cars (A41 Finchley Rd). The bare-road check now looks at three moments, and one doubtful sighting is no longer enough. Set A, found lanes: 14 of 19 found; 14 of 19 right, the other 5 one van the labeler couldn't judge. Street Scene 2 of 3 and 2 of 3.
- Next: night and dusk (from about 11:45 am NY), labels for the 40 fresh cameras before the system runs on them, critic round 3, side streets, bike lanes.
- 1:10 pm. Lane types: the network misses most bike lanes and crosswalks itself; only a few get lost afterward. A model trained on Mapillary Vistas (25,000 street pictures) sees most of them, so its view is now an extra input (lanewatch/street.py, lanenet.py; old version in data/state/lanenet_v1.py). Training fold 0 first (data/state/train2_0.log), compared with models/lanenet_0.pt on the same left-out streets (123 of 170 any type; bike 5 of 14, crosswalk 0 of 8, bus stop 8 of 19). Then "all".
- Parking places learned from looks: 3+ vehicles staying 10+ minutes at a spot taken half the time. Only on lanes the system found.
- Fresh streets: scorer tools/score_fresh.py written before any label or result was seen. First labels by 3 helpers, 14 streets labeled again by the critic. Looks in late daylight and after dark.
- 1:20 pm. The parking-place rule moves set A to 5 of 19 found and 5 of 10 right, because it calls the curb on Purley Way (00001.04562) a parking place: 9 labeled blocking looks. The red line ends where the cars stand, there and on Upper Richmond Rd (00001.06704). I didn't change the labels. The critic is to judge both curbs from the clips of the whole day, without being told which answer helps the score.
- Night, by eye on 8 building cameras: vehicles are found and 98 of 114 usable clips line up with the day view. Not measured yet.
- When train2_0 is done: compare with lanenet_0, then train "all", restart the clip worker (`lanewatch.work core,heldout`), critic as second labeler, then the Blender helper.
- 1:30 pm. The parking rule was wrong: it would have excused a lane blocked all day. Replaced by its own kind, "Regularly parked", which never becomes "allowed" unless the user says so. Two older rules had the same flaw (lane turned into parking by standing vehicles, bike lane turned into travel by standing cars) and are gone. Lane types and the main view are frozen after 20 looks. tests/test_parking_rule.py guards this. Set A: 5 of 19 blocking, 9 regular, 2 can't tell, 3 not seen; 5 of 7 logged blockages right.
- Fresh streets, part 1 (13 streets): no blocking vehicle at all. This set will measure false alarms and lanes, not how many blockages are found.
- data/state/chain.sh runs by itself: test training, comparison (data/state/compare2.log), full training, then the clip worker. Stop with data/state/chain.stop.
- 1:55 pm. Critic's parking findings fixed (critique/answers.md). Set A: 5 of 19 blocking found, 9 regular, 2 can't tell, 3 not seen; 5 of 5 logged blockages right. 6 queueing cars now under "blocked, if this is a bike lane" (one false bike lane at 00001.04630).
- Fresh labels: first (40 streets, 30 blocking entries) and second (14 streets) done. Same answer for 133 of 137 vehicles both saw, but 0 of 11 for those either called blocking, and only 13 of 128 lanes match. So a third, blind judge settles all 30 blocking entries (mixed with 45 others) and corrects the lanes: labels/fresh/judge. tools/score_fresh.py system uses the judge's answers. Written before the system ran on these streets.
- 2:15 pm. "Something stands in this lane" on set A (used streets, drawn lanes, old labels, 590 lane looks; tools/score_stands.py): found 102 of 136 occupied, 102 of 116 right, same answer 542 of 590. Share occupied: by eye 23.1%, system 19.7%, a lane is off by 7.5 points on average. Still to do: the same with found lanes, on fresh streets.
- Lane drawing agreement: v2 rules 40 matching lanes of 44 and 41 (6 streets), old rules 32 of 128 and 53 (14 streets).

## Dec 23, evening: the 40 fresh streets, labeled again with the second rules (before any run of the system)
- 302 lanes and areas, 273 looks (up to 4 by day, 3 after dark), 1,707 lane answers (266 yes, 1,423 no, 18 can't see), 365 standing vehicles. Locked: labels/v2/fresh/locked.json.
- Second labeler, 14 streets, apart (checked in their step logs): something stands here 640 of 657 same (0.89 beyond chance); lanes drawn by both 101 of 120 and 117, same type 101 of 101, same direction 98; same vehicle stays 110 of 110; past 0.83; ahead 0.79; allowed 0.96. Vehicles entered by both: 110, by one only 32.
- "free" has nearly one answer only (108 none/none), so its agreement says little.
- No look on the 40 streets holds a certain blockage: 38 vehicles stay in a lane where the picture can't tell whether that's allowed, the rest don't block. So these streets test lanes, "something stands here", "stays" and FALSE blockages. They can't test how many real blockages are found. That has to come from the used streets and the continuous videos.
- 7:20 pm. New network everywhere. A parking or loading lane the system found itself is never proof that parking is allowed ("regular" instead of "allowed"; tests/test_parking_rule.py). Set A, found lanes: 5 of 19 blocking found, 9 regular, 2 can't tell, 2 waiting, 1 not seen; 5 of 5 logged right. Lanes found 80 of 139, drew 138.
- Something stands here, set A, FOUND lanes (tools/score_stands_found.py): 50 of 89 occupied ones found on found lanes, 50 of 141 of all; 50 of 56 right; share occupied by eye 23.7%, system 14.9%. Much weaker than with drawn lanes (102 of 136). To look into before the fresh run.
- Long video (Astoria): labels/v2/long. Set J done (9 events, 28 queues in 5 h), set W 9:00-12:00 done (5 events). Labeler paused at the 5-hour limit.
- Dec 24, 0:30 am. Missed occupied lanes on set A: 10 of 37 stood only part of the clip (old label rule), 10 drawing doesn't fit, 6 lane edges, 11 not logged. Small vehicles now count as "stands, too far away to say why" (events.py `far`), only where the lane is at least 11 px wide.
- Overnight: data/state/night.sh (log night.log): checks that rule on set A and keeps it only if better, fixes the system (labels/v2/fresh/system.sha256), runs the 40 fresh streets, scores once (score_fresh.txt), then the New York video (tools/astoria.py, 14 h) and scores once (score_long.txt), then restarts the clip worker for core,heldout.
- New York labels: J 5 h 9 stays, W 9 h 8 stays, locked before any run. January file has no index; tools/astoria.py reads it by its key pictures and the clock in the picture.


## Scores read Dec 24, 12:50 pm
System unchanged since the freeze (checked by night.sh). Both sets are now spent: explain their errors, but do not tune to them and then report them again.
- 40 new streets (AI labels, no person checked): lanes found 169 of 302 (travel 144/230, bike 3/8, crosswalk 4/18); right 169 of 259 drawn. Occupied, on lanes found: 99 of 133 found, 99 of 134 right, same answer 896 of 965 (always saying "no" would give 832). Day 61/81, night 38/52. Counting lanes not found: 99 of 254. Share occupied 13.8% by eye, 13.9% system, a lane off by 6.3 points.
- New York video: blockages found 0 of 12, right 0 of 18. The bike lane was not found in either view; in July a parking lane was drawn as travel and most wrong entries sit in lane 1 for a whole hour.
- Recorder and clip worker stopped by their stop files; unworked clips stay queued. Restart: python -m lanewatch.record and python -m lanewatch.work core,heldout
- The rule for far-away vehicles failed its check on the used streets, so the old events.py was put back before the freeze.
- What to do next is in PROMPT.md.

## Dec 25, branch agent2: lane errors or rule errors on the New York video?
Both. Same vehicle tracks, only the lanes swapped for the ones drawn by eye (tools/long_drawn.py). The video is spent, so none of this is a clean test.

| Lanes | Rules | Blockages found | Logged ones right |
|---|---|---|---|
| found by the system | old | 0 of 12 | 0 of 18 |
| drawn by eye | old | 6 of 12 | 7 of 40 |
| drawn by eye | new | 6 of 12 | 7 of 20 |

- Control: judging again with the system's own lanes gives the published totals (two single entries differ, because the still pictures had to be made again: `tools/long_drawn.py stills`).
- The system's January lanes also point against the traffic: 1,326 vehicles drive left, 16 right.
- The 33 wrong entries with drawn lanes and old rules, looked at one by one (tools/long_sheet.py): 8 were different cars at the light joined into one long stop, 8 the open door of one parked van, 5 parked cars cut off by the lower border, 5 cars waiting at the light but placed in the bike lane, 4 bare road or a bad box, 2 parked properly, 1 probably a real blockage that the labels miss (July, 17:00 file, 3290 to 3379 s: a white car loading over the bike lane line). An AI agent looked, not a person.
- New rules in events.py, tests in tests/test_long_rules.py: a car that leaves and another that drives up to a slightly different spot are two stops; what turns up right beside a much larger standing vehicle, a vehicle cut off by the lower border that covers only part of a bike lane, and a short stop on the crosswalk at the end of a bike lane are "can't tell".
- First try without "a slightly different spot" was worse (5 of 12, 6 of 38): passing cars take over the track of a parked car, so it seems to leave and come back.
- Street Scene after the change: still 2 of 3 found and 2 of 3 right. London wasn't scored again: all four rules only apply to continuous video, not to the short London clips.
- The 6 blockages still missed with drawn lanes:
  - 3 are large trucks (July 18:11 garbage truck, January 9:54 and 14:09 box trucks). The detector sees them, but weakly (.33 to .49) and in short pieces, and nothing is left after the pieces are joined.
  - 3 are followed the whole time but logged as "in a parking space" (July 16:16 car, January 9:26 and 11:27 vans). The estimated footprint stays inside the parking lane, though by eye they reach over the bike lane line. The July one is borderline in the labels, too.
- Next: large trucks (a stronger detector, or joining weak pieces better), then the footprint of vans, then the lane finder.

### Later on Dec 25: from "the lanes are the problem" to lanes the system finds itself
All numbers here are from spent videos. They explain errors and are no test.

| New York, 14 hours | Blockages found | Logged ones right |
|---|---|---|
| system's lanes, at the start of the day | 0 of 12 | 0 of 18 |
| system's lanes, now | 4 of 12 | 6 of 9 |
| drawn lanes, at the start of the day | 6 of 12 | 7 of 40 |
| drawn lanes, now | 7 of 12 | 9 of 15 |

What changed, in this order:
- **Stronger detector for continuous video** (D-FINE large; the short London clips keep the small one). It follows large trucks better. People are blurred in the stored New York videos, so it sees no cyclists there; those come from the first pass.
- **Lanes from traffic** (`lanewatch/paths.py`, `tests/test_paths.py`). In hours of video the drives themselves show the lanes: a travel lane where cars keep driving, a bike lane where bicycles ride and hardly a car does. The street is laid flat, and painted lines beside the paths give the edges. Overlap with the lanes drawn by eye: bike lanes .82 (July) and .81 (January), where the network finds none or a wrong one. Street Scene .57 and .67. Without painted lines a bike lane found this way stays uncertain.
- **Outlines from the network's map** for bike and bus lanes that no straight band fits (`netlanes.clear`). 140 left-out streets: bike lanes right 16 -> 23 of 66, bus lanes 28 -> 33 of 63.
- **Street size** only from vehicles followed without gaps, worst third of the boxes dropped, then measured again. In July one row came out as 16 to 22 m or 10.5 m wide, depending on chance.
- **Stop lines** (`store.stop_line`): where eight or more vehicles made short stops at the very same place, one more short stop is "can't tell". Not for a vehicle that stands squarely in a bike lane.
- **Strips where vehicles keep standing** and nobody knows what for: judged like a parking lane beside a bike lane, never called blocked for standing there, and never "allowed" either.
- **Cones and the like** need a score of .5. Below that they are "can't tell".
- Tried and taken out: in the travel lane, ignore a car that covers less than half of the bike lane. New York didn't change, but Street Scene fell from 2 of 3 found to 0 of 3.

### The one-time video test (Dec 25) and what followed
The system was frozen (`labels/v3_video/SYSTEM.json`), then run and scored once on 17.2 hours: 0 of 7 blockages found, 84 false alarms, lanes 44 of 70. Raw result: `results/new_videos.txt`. These videos are spent now.

- **84 false alarms, all in Los Angeles:** the rules took "others went past while it stood" as proof. At a junction the lane beside has green while this one waits. In 71 of the 84, four or more others drove off within 12 s of the "blocking" car.
- **Fix, `store.green`:** a stay up to 300 s that ends within 12 s of two others that stood there with it is "can't tell". Where waves of three or more vehicles keep leaving together there is a light: then it is "waiting" up to 150 s, and any other short stay is "can't tell". Not for vehicles in a bike lane. False alarms 84 -> 0 in Los Angeles. New York (4 of 12 and 6 of 9, drawn lanes 7 of 12 and 9 of 15), Street Scene (2 of 3) and London set A (5 of 19, 5 of 5) didn't change.
- **Indiana, no lanes:** the road bends in an S and has no paint. Fix, `paths.corridor`: only where no travel, bus or bike lane was found, the way most cars take becomes a lane for both directions. Room to squeeze past on such a lane doesn't make a stay allowed. 0 -> 5 of 6 found, 1 false alarm (looked at: a real cone standing in the road before the work begins, which the labels miss; it still counts as wrong).
- **Still open there:** the pickup of the first staged work (106 to 1328 s) isn't logged, and the pickup with the plow in Montréal stays "can't tell", because the network calls its bike lanes bus lanes.
- The price: a real blockage shorter than about 150 s near a light is no longer called one.
- Next: a new clean test needs new streets. Label before running.
