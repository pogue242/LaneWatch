# Drawing lanes, version 2

Two people who work apart should draw the same lanes. Where the picture leaves a choice, these rules make it.

File: `{"lanes": [...], "notes": "...", "usable": true}`. Each lane: `{"id": 1, "type": "travel", "dir": "away", "left": [[x,y],...], "right": [[x,y],...], "type_from": "paint|sign|traffic|guess", "paint": [...]}`. Points in the 352x288 picture, from near to far, 3 to 6 per edge.

**How many lanes**
1. Count the painted dividers. Between two neighboring lines (or line and curb) is one lane. Never merge two lanes into one strip and never draw a whole road as one lane.
2. No lines: watch at least 5 clips. One lane for each stream of vehicles that drive side by side. If vehicles never drive side by side in one direction, that direction is one lane, however wide it is.
3. No center line, both directions: two lanes that meet in the middle between the curbs (or between the rows of parked cars).

**Edges**
4. On the middle of the painted line. Without a line: on the curb, on the side of the parked cars that faces the road, or halfway between two streams.
5. Neighbors share an edge. No gap.

**Where a lane starts and ends**
6. Start: the lowest visible point of the lane, or the caption bar (about y = 270), or the picture's side border.
7. End: where the lane is 12 px wide, measured straight across the picture. Don't draw what is farther away. If the road disappears before that (bend, bridge, tree), end there.
8. At a junction a lane ends at the stop line, or at the crosswalk if there is no stop line. The open middle of the junction is one `junction` area. The lanes on the other side are new lanes, if they are at least 12 px wide.
9. A lane that is 12 px wide or more for less than 25 px of height is left out.

**Side of the road**
10. A strip beside the travel lane is `parking` or `loading` only if bay marks, a sign or a different surface show it. Cars standing along an unmarked curb don't make a lane: the curb is the edge of the travel lane, and the cars stand in it.
11. Side streets are drawn when at least 12 px wide where they meet the main road, up to the point where they are too narrow. One lane, `both`, unless paint or traffic shows two.
12. Slip roads, ramps and roads on the other side of a barrier are drawn like any other road.

**Types**
13. `bus`: the words BUS LANE, a thick solid line that sets it apart, or a red or colored surface. `bike`: a bike symbol, a colored strip, or a strip set apart by a solid or dashed line and too narrow for a car. `bus_stop`: the marked box, or 20 m of curb at a stop sign or shelter. `crosswalk`: stripes, or the two rows of studs at a signal, drawn over the full width of the road as one area. `junction`: yellow boxes and the open middle.
14. Without such a sign the type is `travel`. Write `type_from`: what the type rests on.
15. `bus_stop`, `crosswalk`, `junction` lie on top of lanes. Hatched areas, islands and sidewalks are left out.

Direction: `toward` or `away` from the camera by how the picture's height changes along the driving direction. A road that crosses the picture sideways: `left` or `right`. `both` only for a single lane used both ways. `crosswalk`, `junction` and `bus_stop` always have `none`.
