# What stands in the lanes, version 2

Two steps. First only what can be seen. Whether it is allowed comes after that and never changes the first step.
Use the given lane drawing and its numbers. Watch the whole clip (about 10 s), not single pictures.

## Step 1: what can be seen

**For every lane and every look, one answer: does something stand in this lane?** `yes`, `no` or `can't see`.
- *Stands*: a car, van, truck, bus or motorcycle that moves less than half its own width in the whole clip. A vehicle that creeps farther than that, arrives or leaves doesn't stand.
- *In this lane*: where it touches the road, it covers at least a quarter of the lane's width. So a vehicle can stand in two lanes. A motorcycle stands in the lane under its wheels.
- Only the drawn part of a lane counts: the row of the picture where the vehicle touches the road (its lower edge) must lie between the lane's start and end.
- `can't see`: more than half of the drawn lane is hidden, dark or smeared, and nothing is seen standing in the rest.

**For every standing vehicle whose box is at least 16 px wide and 14 px high:** box, type, lanes, and
- `free`: how much of its main lane is left beside it. Measure the free width at its wheels, in widths of an ordinary car: `none` less than 1, `part` 1 to 1.5, `most` more than 1.5.
- `next`: is the same vehicle at the same place in the look just before or just after in the list, if that is at most 15 minutes away? One of the two is enough. `yes`, `no`, `can't see`.
- `past`: do vehicles in its own direction go past it while it stands? `around` they touch or cross a lane line to get by, or squeeze past inside its lane, `beside` they pass wholly in another lane, `none` nobody passes.
- `ahead`: what is directly ahead in its lane, within three car lengths? `standing` vehicles, `signal` a stop line, light or junction, `free` road, `can't see`. The nearest thing counts, for the larger part of the clip.
The size is that of the part you can see. Smaller vehicles count for the lane answer but get no entry of their own. A vehicle in no lane (in a junction box, say) gets an entry with `lanes: []`. Bus stops and other areas aren't listed in `lanes`.
If the drawing is more than 5 px off in a look, move it in your mind by landmarks, and give boxes in the pixels of the drawing's picture.

## Step 2: is it allowed to stand there?
- `allowed`: `yes`, `no` or `can't tell from here`.
- `proof`: what shows it. `bay marks`, `no-stopping line`, `bus lane`, `bike lane`, `bus stop`, `crosswalk`, `keep-clear box`, `sign: ...`, `in traffic` (it waits its turn, so the question doesn't come up: answer `yes`), or `nothing seen`. The proof must be at the vehicle itself or run on beside it without a break.
- `yes` or `no` only with proof that can be seen in this camera's pictures. How long it stays, how many others stand there or what is usual proves nothing.

## File
`{"looks": {"KEY": {"usable": true, "lanes": {"1": "yes", "2": "no", "3": "can't see"}, "vehicles": [{"box": [x1,y1,x2,y2], "type": "car", "lanes": [1], "free": "none", "next": "yes", "past": "around", "ahead": "free", "allowed": "can't tell from here", "proof": "nothing seen"}]}}}`
Leave crosswalk, junction and bus_stop areas out of "lanes". They matter in step 2.

## What follows from the answers (worked out by a script, not by the labeler)
- *Something stands here*: the lane answer.
- *It stays*: `next` is yes, or others go past while the road ahead is free. The rest is traffic that waits.
- *It blocks the lane*: it stays, `free` is not `most`, and `allowed` isn't yes.
