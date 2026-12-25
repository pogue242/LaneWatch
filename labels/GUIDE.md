# Drawing lanes

One file per camera view: `labels/lanes/<camera>_<view>.json`
`{"lanes": [ ... ], "notes": "...", "usable": true}`
Each lane: `{"id": 1, "type": "bus", "dir": "away", "left": [[x,y],...], "right": [[x,y],...], "sure": true, "paint": ["BUS LANE", "solid white line"]}`

- Points are in the small picture (352 x 288), from near the camera to far away. Left and right are as seen in the picture. 2 points if straight, 3 to 6 if curved. Start at the lowest place the lane is visible (above the name caption at about y=270; a lane leaving at the side starts there). Stop where the lane is about 5 px wide or can't be made out.
- London drives on the left. A lane going away from the camera is on the left half, one coming toward it is on the right half, unless the street is one way.
- Types: `travel` ordinary lane. `bus` a bus lane (BUS LANE words, thick solid white line beside the curb, or red surface). `bike` a cycle lane or track (blue or green surface, bike symbols, or a strip behind a curb). `parking` a strip where cars park as a rule, in marked bays or at the curb. `bus_stop` the yellow or white BUS STOP box; if it lies in a bus or travel lane draw both, the stop after the lane. `loading` a marked loading bay. `crosswalk` zebra or signal crossing, drawn as the band across the road, dir `none`. `junction` a yellow box or the open middle of a crossing, dir `none`.
- Edges sit on the painted lines or the curb. No gap and no overlap between neighbors, apart from bus_stop, crosswalk and junction, which lie on top.
- Hatched areas, islands and sidewalks aren't lanes. Leave them out.
- A wide road part without a center line but with two clear streams of vehicles is two lanes.
- `paint` lists the words, lines and surface colors visible in that lane. It can be empty.
- `sure: false` when the paint and the traffic don't settle the type.
- If the view can't be labeled at all, write `"usable": false` and one of: offline, too dark, dirty lens, no road.
- Look at the picture enlarged, and at two or three real clips, to see where vehicles drive and which way.
- After drawing, run `draw`, look at the result, and correct it until edges sit within about 2 small-picture pixels nearby.
