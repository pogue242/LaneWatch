# Continuous street video: what stands in the lanes, from start to end

Videos: `data/continuous/astoria_ia/` (Astoria, Queens, New York; one-way street, bike lane at a curb).
- Set J: the five hours `20220723_1400-1500.mp4` to `20220723_1800-1900.mp4`.
- Set W: `20230114.mp4` (a whole day). Find out from the clock in the picture or the brightness where daylight begins; label 9:00 to 17:00 local time (if that can't be told, the first 8 hours of full daylight) and one hour after dark. Write the seconds you covered in the file.

Lanes: `LANES.md` rules, one drawing per set on a typical picture (median of about 15 frames over the first hour), scaled to 960 x 540. If the camera moves by more than 5 px, say when and by how much.
- `labels/v2/long/pictures/J.png`, `W.png`; `labels/v2/long/lanes/J_0.json`, `W_0.json`. Draw parking lanes along the curbs as `parking` where parked cars or marks show them, with `type_from`.

Events: every stay of 20 s or more of a car, van, truck, bus or motorcycle that covers at least a quarter of the width of a travel or bike lane. Cars parked in a row at the curb inside a parking lane are not listed. Traffic waiting for a light or for the vehicle ahead is not listed one by one: give the times of such queues as `queues`.
`labels/v2/long/events/J.json` and `W.json`:
`{"covered": [["FILE", start_s, end_s]], "events": [{"file": "", "start": s, "end": s, "start_sure": true, "end_sure": true, "box": [x1,y1,x2,y2], "type": "van", "lanes": [2], "free": "none|part|most", "past": "around|beside|none", "ahead": "standing|signal|free", "allowed": "yes|no|can't tell from here", "proof": "", "note": ""}], "queues": [["FILE", start_s, end_s, [lanes]]], "moved": []}`
- `free`, `past`, `ahead`, `allowed`, `proof`: as in `VEHICLES.md`. Boxes in 960 x 540 pixels.
- Times to within 5 s for the start and end. `start_sure` false when it was already there at the beginning of the covered part.
- A vehicle that moves on by more than its own length and stops again is a new event.

How to work: sheets with one small picture every 15 to 20 s (cut to the road) find the stays; then look closer around the start and end. Go through the whole covered time: a missed stay makes the check wrong. Note parts you couldn't see.
