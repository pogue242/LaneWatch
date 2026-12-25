# Labeling what stands in the road

You label by eye from pictures. Do not open anything in `data/tracks`, `data/lanewatch.db`, `data/lanes`, or the LaneWatch page: those hold the system's answers.
Work only on the names given to you. Put helper files in your own scratch folder, and change nothing else in the project.

A vehicle is worth an entry when it stands still in or partly in a drawn lane, is not a bicycle, and is big enough to judge (box at least 11 px wide and high in a 352 px wide picture, 22 px in a 704 px wide one).

Results:
- `blocking`: it stands where that lane should be free, and it is not a queue, a red light, or a bus at its stop. Double parking, a van unloading in a bus lane, a car parked in a bike lane, a car stopped at the curb in a travel lane while others drive around it.
- `waiting`: queue, red light, giving way, waiting to turn.
- `bus_stop`: a bus at a bus stop.
- `allowed`: parked or loading in a space meant for it.
- `unsure`: a careful person can't say from these pictures. Use it when it is true.

`lanes`: the numbers of all lanes it takes up by 20% of the lane's width or more. For a vehicle parked in its space, only that space.

## London cameras
`python tools/event_look.py london CAMERA OUTDIR` writes the empty road with numbered lanes and, for each of the 5 chosen looks (about 5 minutes apart, each about 9 s), three pictures at the start, middle and end. Lanes: `labels/heldout/CAMERA_0.json`.
Compare looks: the same vehicle at the same spot minutes later is not at a red light.
Save `labels/events/CAMERA.json`:
{"looks": {"KEY": {"usable": true, "stands": [{"box": [x1,y1,x2,y2], "lanes": [1], "type": "car|van|truck|bus|motorcycle", "result": "blocking"}]}}}
Boxes in pixels of the 352x288 picture. `stands` is empty when nothing stands there. Use "usable": false if the road can't be seen.
Same vehicle in several looks: give each entry the same `"same": 1` (2, 3 ... for others).

## Continuous street video
`python tools/event_look.py video RUN OUTDIR [START END STEP]` writes sheets with a picture every STEP seconds (default 5) and the drawn lanes. Look closer around each start and end with a smaller step.
Save `labels/events_us/RUN.json`:
{"seconds": 346, "stands": [{"box": [..], "lanes": [2], "type": "car", "start": 41.0, "end": 77.5, "result": "blocking"}]}
Times to about 1 second. `start` 0 if it stood there from the beginning, `end` the length of the video if it still stood there at the end. Boxes in pixels of the 704 px wide picture. List every stand of 3 seconds or more, parked cars included.
