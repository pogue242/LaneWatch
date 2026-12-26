# Notes

## Ideas for the system
- Camera to detector to tracker to lane engine to database to dashboard. Each vehicle keeps one identity across frames.
- Ground mapping: turn pixels into street meters from known lengths (lane width, stripe length, a bus), so speeds and positions are real.
- Rules by lane and time: a bus lane may only count in the morning and evening, a loading zone only by day. The same behavior means different things at different times.
- Events: pass, stop, block, and rule broken. To rule out queues and red lights, check whether the lane ahead is also stopped.
- Bus at a stop: record whether the stop was clear and whether the bus could reach the curb.
- Per lane, per hour: vehicles, buses, bikes, speeds, share of time blocked, how long each stop lasted (a two-minute drop-off or a long park), and whether blockages just move to the next lane.
- Study tool: a long enough stretch before and after, a similar street as a control, day of week, hour and weather taken into account, markers for when things changed. Count per 1,000 vehicles too, since traffic changes.
- Check against a careful hand count for each lane and type.
- Later it could run on a small box in a window (Raspberry Pi 5 with an accelerator, or a Jetson), storing events and not video.

## Sources found so far (checked Dec 23, 2026)
- **London street cameras (Transport for London).** About 890 cameras, listed at https://api.tfl.gov.uk/Place/Type/JamCam with no key needed. Each has a still and a clip of about 10 seconds, replaced every few minutes, 352 x 288. Many are on ordinary high streets with bus lanes, bus stops, bike symbols and shops. Some have rain on the lens, some are offline, and some get turned. Their open data license is based on the UK Open Government Licence and asks for the credit "Powered by TfL Open Data". That comes from search results; their own terms page wouldn't load for a script, so read it in a browser. London drives on the left.
- **Other camera sites to look at:** opencctv.org, earthcam.com (and /mapsearch), camsphere.live, goodvisionlive.com/live-traffic-walkthrough. Read each one's terms before recording anything. If they don't allow it, don't.
- **Longer real video with labels** would help a lot, since 10-second clips can't show a whole blockage: UA-DETRAC, MEVA, Urban Tracker, Street Scene and similar sets. Check each license.
- **3D models:** Objaverse on Hugging Face has detailed cars, buses, trucks, bikes and scooters, most of them free to use with credit. Quality varies a lot, so look at each one. Poly Haven (free, no credit needed) has apartment fronts, street lamps, hydrants, shutters, trees and plenty of asphalt and brick, plus real skies.
- **Blender 5.3.1** is in `C:/Users/pogue/Blender`. Run it without a window for rendering, or `python C:/Users/pogue/Blender/start.py a` for a connected one.

## December 25, 2026, evening: other detectors, picture cameras, new test cities

- **Detectors.** Same number of boxes, differences to dfine-large-obj365: RF-DETR large +1.3 points on New York (-7.5 to +13.2), +1.1 on London (-1.1 to +3.5); on Street Scene it sees 97.2% of 93 standing vehicles, today's 89.5%. It has no van, cone or dumpster, so it runs next to today's (`DETECTOR=Roboflow/rf-detr-large+`). LW-DETR and the other D-FINE models: no clear gain.
- **RF-DETR end to end** (`tools/thin_test.py`, 14 labeled New York hours, 12 blockages; these labels were also used for choosing rules). One picture every 2 s: 6 of 12 found, 6 of 10 entries right; today's 5 of 12 and 6 of 9. Every 16 s: 4 of 12 and 6 of 6; today's 2 of 12 and 3 of 3. One more found, one more false alarm: not enough to switch. Full video wasn't tried with it.
- **Test cities.** Austin (public domain, 1080p, a new picture every 5 minutes) and Toronto (Open Government Licence, 320x240, a new picture every few minutes) can test lanes, not short stops. `labels/v4_test`: 26 streets, drawn by two AI agents, locked. On four streets both drew, 23 of 26 lanes match.
- **Too many programs on one card.** Four lane finders at once filled the card, and everything stood still for minutes. Streets now take turns, and nothing starts with less than 6 GB of memory free.
- **Lane search was broken from about 18:32 to 19:24** (a comment swallowed half a line in `street.py`). It crashed, it never gave wrong lanes, so test figures aren't affected. Of the five New York cameras: E 14 St had no lanes only because of it; 1 Ave and 9 Ave at 49 St kept their earlier lanes and weren't updated; 9 Ave at 23 St and 2 Ave were done before it. All five again with the fixed code on the same evening pictures (`tools/lanes_rerun.py`): 9 Ave at 23, 9 Ave at 49 and 2 Ave unchanged; 1 Ave calls the row of parked cars a travel lane instead of parking; E 14 St gets one bus lane, in the wrong place (on the curb). Still one good, four partly wrong or missing. Daylight run: `tools/nyc_day.py`.
- **New lane network with DINOv2** (ViT-B/14, Apache 2.0, last 4 blocks learn along; `dinoall`). On 269 drawn streets, each judged by a network that hadn't seen it: 754 of 1,440 lanes right, before 726; of the lanes it drew 64% right, before 58%. Bus 129 of 172 (109), travel 506 of 875 (492), bike and parking the same, bus stops 28 (31), crosswalks 8 of 70 (15). Better on 66 streets, worse on 55. Austin and Toronto, run once: 31 of 173, before 21; +5.8 points (-1.2 to +13.7). Rule set in advance was met, so it is the default. `labels/v4_test` is spent now.
- It takes about 3 s per picture on the processor (before 1 s). If training stops because the card is full, start it again: it goes on from its last saved point.
- **The five New York cameras with it, same evening pictures:** 2 Ave now has its bus lane, 1 Ave its row of parked cars, 9 Ave at 49 St cleaner lanes, 9 Ave at 23 St more travel lanes. E 14 St: the bus lanes are on the road now and not on the curb, but as one blob instead of separate lanes.
