# Labeler a, step 2 (vehicles), streets 04562, 05900, 06704, 08950

1. **Lane drawing doesn't fit the clips (06704).** The camera points about 45 px further right in the clips than in the given picture. No rule covers this. I moved the drawing by matching fixed landmarks; boxes are in clip pixels. The other three streets fit.
2. **"In this lane": quarter of the width against the middle of the lower edge.** The middle can lie in only one lane, so read literally no vehicle stands in two. I used the quarter for which lane, and the middle only for whether it is within the drawn length. Decides 05900 lane 5 (truck in the bus stop, about 30% in lane 5) in all looks, and 04562 lane 3 at 125344.
3. **Motorcycles never cover a quarter of a lane.** 05900 at 111133 and 111615: I took the lane under the wheels (4). At 111615 it stands on the line of 4 and 5.
4. **`free`, `most` against `part` at the curb.** I took `most` if a car fits without squeezing. Close: 04562 white van, 06704 green van, queued cars set to one side.
5. **`next` "about 5 minutes away".** 04562 and 08950 looks are about 7 minutes apart. I used the neighbor in looks.json only; first and last look have one neighbor.
6. **`ahead`, three car lengths.** Hard to judge far away. And when both a standing vehicle and the signal are ahead I took the nearer one. Vehicles that stood ahead and left late in the clip (08950 at 101654) I counted as standing.
7. **`past`.** Traffic that already keeps to the next lane, or straddles the line: `around` or `beside`? I took `around` when it touched or crossed a line. For cars parked facing the wrong way I took the lane's direction.
8. **Creeping.** Half its own width: measured in the picture, sideways and downward together. 08950 at 101654, lane 2 (red van) is just under it.
9. **Partly hidden vehicles.** 16 x 14 px of the visible part or the whole? I took the visible part.
10. **Bus stop in a vehicle's `lanes`.** Left out of the lane answers; I did list it (7) for the truck. Main lane 5 comes first.
11. **Vehicles in no lane** (van standing in the junction, 08950 at 102429): no entry.
12. **`can't see`.** 05900 lane 6 is about half hidden by a pole; I answered `no`. 08950 lane 1: something red behind the lamp post at the left edge, taken as outside.
13. **Proof.** 04562: a red line reaches the front of the parked car but isn't visible beside it: `can't tell from here`. 08950 lane 4 is drawn as parking, but I saw no bay marks: `can't tell from here`.
