# LaneWatch

LaneWatch watches a street camera and logs what blocks each lane: which lane, what kind of vehicle, when it started and when it ended. It also counts vehicles and compares a street before and after a change.

## Set up a new copy

You need Python 3.14, Git and about 30 GB of free space, because the repository holds all the footage. An NVIDIA card with 4 GB is enough. On the original computer this is already done.

```powershell
python -m venv .venv
```

```powershell
.venv\Scripts\python.exe -m pip install torch==2.14.1 torchvision==0.29.1 --index-url https://download.pytorch.org/whl/cu126
```

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

```powershell
.venv\Scripts\python.exe tools\setup.py
```

The last one unpacks the log and the vehicle tracks, puts the long videos back together and downloads three public models, about 1.2 GB. Check that it works:

```powershell
.venv\Scripts\python.exe tests\test_parking_rule.py
```

It should print `ok`. What footage is included, and what else to download, is in [footage/README.md](footage/README.md).

To continue the project with a Claude agent, use [PROMPT.md](PROMPT.md).

## Start it

```powershell
.venv\Scripts\python.exe -m lanewatch.server 8790
```

Then open http://localhost:8790.

To keep recording the London cameras and add new footage to the log, run these two in their own windows:

```powershell
.venv\Scripts\python.exe -m lanewatch.record
```

```powershell
.venv\Scripts\python.exe -m lanewatch.work core
```

## Watch live

"Live" on the page has two parts:

- **Seattle, continuous**: 8 city street cameras with live video. Vehicles are found 2 to 5 times a second, and what stands in a lane is judged every few seconds. The picture runs some seconds late, because it is checked on the way. The cameras are listed in `data/streams/streams.json`. An AI agent drew their lanes from pictures taken at night, and nobody has checked them. These cameras can be turned. The page then leaves the lanes out.
- **London, newest clips**: the 116 London cameras in the log. Each sends only about 10 seconds roughly every 5 minutes. The cameras on screen are checked first. A full round takes 5 to 10 minutes.

Checking starts when you open the page and stops about 2 minutes after you close it. It uses the graphics card meanwhile. Nothing is saved or added to the log: Seattle pictures stay in memory, and London clips are deleted when it stops. How accurate it is on the Seattle cameras hasn't been measured.

Where a car stands on the road depends on the size of the street in the picture. All eight Seattle cameras learned it from a few minutes of traffic at night. 7th Ave & Bell St fits less well. To learn it again by day:

```powershell
.venv\Scripts\python.exe tools\stream_size.py 300
```

## Analyze a street

"Analyze" on the page does everything from the start to the report:

1. **Pick what to watch**: a video file, a New York or Seattle camera, your own stream, or your own camera that sends single pictures. Say when a file starts, or time of day and before and after don't work.
2. **Pick what to keep**: results only, or results and video. Saving video ends when you press the button, after the minutes or megabytes you set, or when the space for video is used up (5 GB, changeable). The analysis goes on. Saved video can be deleted later, the results stay.
3. **Check the lanes.** LaneWatch looks for them by itself and is often wrong, most of all at night. Press "Check lanes" and drag, add or delete them. The numbers are only as good as the lanes.
4. **Export** a report, or CSV files with the lanes, every blockage, or the hours.

Two videos or four picture cameras can run at the same time, if 6 GB of memory are free. Everything goes on when you close the page, but not when you close the program. Only use cameras you are allowed to record.

**New York**: the public pictures of webcams.nyctmc.org (NYC DOT). In December 2026 three of five cameras sent a new picture every 2 seconds, two about every 4. In a test on labeled hours from another New York street, one picture every 2 seconds found 5 of 12 blockages, full video 4 of 12, and one every 16 seconds 2 of 12. With 2 seconds, start and end are off by 13 seconds in the middle case. When a camera is turned, its pictures aren't judged until it shows the known view again. Lanes found on December 25 in the dark fit on one of the five cameras and were partly wrong or missing on four, so check them first.

**Before and after a redesign**: set the date on the street's page. Each side then has lanes of its own. Only half hours of the day filmed on both sides are compared, weekdays and weekends apart. The page warns when there is too little footage, when the view, the detector or the time between pictures differs, and when "can't tell" could turn the result around. It shows what changed, not why.

## How to read the log

- **Blocked**: a vehicle stood in a lane where it doesn't belong, and there was a sign that it wasn't just waiting.
- **Can't tell**: it stood there, but it could have been a queue, a light or a bus at its stop.
- **Waiting**: a queue or a red light.
- **In its place**: parked in a parking lane, loading in a loading bay, or a bus at its stop.

London's cameras show about 10 seconds every 5 minutes. A blockage there has a time range, and a short one can be missed. With continuous video, start and end times are exact.

## Places where vehicles park all day

Watching can't tell a parking place from a lane that is illegally blocked all day. So long stays never count as allowed. In a travel lane they are logged as "Regularly parked", with their hours in the timeline, the export and the before and after comparison. Open one on the page and say whether parking is allowed there. Your answer holds for the whole row.

In a bus or bike lane, at a bus stop, on a crosswalk, along a curb with a no-stopping line the camera can see, or where traffic drives through, a long stay is never excused this way. In small pictures the lines often can't be seen.

Sometimes the system finds what looks like a bike lane but isn't certain. The page then shows how long it was blocked "if this is a bike lane". Click "It is one" and the log counts it.

The type of a lane is worked out from the first 20 or more looks of a view and then stays the same, so a change in how a street is used doesn't turn into a change of lanes.

## How accurate it is

It isn't ready to measure a real street by itself. With the lanes fixed by hand it does better, but check the log before you rely on it.

All labels were made by AI agents that looked at the footage without seeing the log. **No person has checked them.** Two agents working apart gave the same answer to "does something stand in this lane" 640 of 657 times.

### Tests on streets it had never seen

The videos of the first tests (Los Angeles, Indiana, Montréal) and a demo of the app are on the [Releases page](https://github.com/pogue242/LaneWatch/releases/tag/test-videos-2026-12-31). Mistakes found on them have since been used for fixes, so they are no longer a fair test.

Labeled first, scored once.

**17 hours of video from three places** (13 recordings, 7 blockages of 20 seconds or more, December 25). It failed this test: it found none of the blockages, and every blockage it reported was wrong. Always answering "no" would have done better.

| | Los Angeles | Indiana (MEVA) | Montréal | All |
|---|---|---|---|---|
| Hours | 3.4 | 1.5 | 12.3 | 17.2 |
| Blockages found | there were none | 0 of 6 | 0 of 1 | 0 of 7 (likely between 0 and 35%) |
| False alarms | 84 | 0 | 0 | 84 |
| Lanes with the right place and type | 42 of 58 | 0 of 5 | 2 of 7 | 44 of 70 |

- **Los Angeles:** nearly all false alarms are cars waiting at a red light while the lane next to them drives on.
- **Indiana:** it found none of the lanes, so it logged nothing at all. That is also why it has no false alarms there. The blockages at this site are staged with actors.
- **Montréal:** it noticed the pickup with the snow plow across the bike lane, but said "can't tell".
- It said "can't tell" for 393 of the 609 stays of 20 seconds or more that it logged.

The full list is in `results/new_videos.txt`. The mistakes were fixed afterwards, see the next section. A new clean test hasn't been done since.

**Austin and Toronto** (lanes only, 26 streets, one picture each, at dusk and at night, December 25). Two cities it had never seen. Most lanes are still missed or wrong.

| | Lane network before | Now |
|---|---|---|
| Lanes with the right place and type | 21 of 173 (12%) | 31 of 173 (18%) |
| Lanes it drew that aren't right | 59 of 80 | 56 of 87 |
| Austin, at dusk | 18 of 107 | 22 of 107 |
| Toronto, at night | 3 of 66 | 9 of 66 |
| Travel lanes | 12 of 79 | 17 of 79 |
| Bus lanes | 2 of 4 | 3 of 4 |
| Bike lanes | 0 of 15 | 2 of 15 |
| Parking lanes | 0 of 13 | 0 of 13 |
| Crosswalks | 5 of 43 | 5 of 43 |

With this few streets the gain isn't certain: 6 points more, likely between 1 fewer and 14 more. The other tests below were done with older lane networks.

**13 US street photos** (lanes only, December 25)

| | First lane network | Second |
|---|---|---|
| Lanes with the right place and type | 5 of 40 | 18 of 40 |
| Lanes it drew that aren't right | 19 of 24 | 9 of 27 |
| Bike lanes | 0 of 10 | 5 of 10 |
| Bus lanes | 0 of 6 | 3 of 6 |
| Travel lanes | 4 of 17 | 7 of 17 |
| Parking lanes | 1 of 7 | 3 of 7 |

**40 London streets** (273 short looks, day and night). This was measured with the older version, on December 24.

| | Result |
|---|---|
| Lanes found | 169 of 302 |
| Lanes it drew that were right | 169 of 259 |
| Occupied lanes noticed, where it found the lane | 99 of 133 (day 61 of 81, night 38 of 52) |
| Occupied lanes noticed, counting lanes it missed | 99 of 254 |
| Right when it says a lane is occupied | 99 of 134 |
| Same answer as the labels | 896 of 965 (always saying "no" would give 832) |
| Share of looks a lane is occupied | 13.8% by eye, 13.9% by the system, a single lane off by 6.3 points on average |

None of these streets had a vehicle that was certain to be blocking, so they can't show how many blockages it finds.

### Streets it was improved on

These numbers show what changed. Expect less on a new street.

**The 17 hours of video from the failed test, after fixing what went wrong there**

| | In the test | After the fixes |
|---|---|---|
| Blockages found | 0 of 7 | 5 of 7 (4 of them cones, all 5 at the staged site in Indiana) |
| False alarms | 84 | 1 |
| "Can't tell", of the logged stays of 20 seconds or more | 393 of 609 | 117 of 633 |
| Lanes with the right place and type | 44 of 70 | 45 of 70 |

Vehicles that drive off together at a light now count as waiting. Roads without lines get one lane along the way most cars take. The other videos on this page gave the same results as before.

**14 hours of New York video** (one street with a curbside bike lane, two camera angles, 12 blockages of 20 seconds or more)

| | Blockages found | Logged blockages that were right |
|---|---|---|
| First and only clean test, older version | 0 of 12 | 0 of 18 |
| Now, with the lanes it finds itself | 4 of 12 | 6 of 9 |
| Now, with the lanes drawn by an AI agent | 7 of 12 | 9 of 15 |

**45 minutes of US video, with the lanes drawn by an AI agent** (Street Scene): 2 of 3 blocking vehicles found. Of the 4 it logged, 2 were right, 1 was wrong and 1 can't be settled from the video. Start and end times were off by 0.4 s in the middle case.

**22 London streets:** 5 of 19 blocking looks found and 5 of 5 logged ones right. Nine of the missed ones are logged as "Regularly parked".

How much of a lane is left free isn't scored, because nearly every label had the same answer. There is no rendered footage. The printouts are in `results/`.

## What it still gets wrong

- **Lanes.** It misses many, mostly crosswalks, parking lanes, loading bays and bike lanes, and draws some that aren't there. Nothing is logged in a lane it missed. Check the lanes of a new camera first. Hours of continuous video help: then it also learns the lanes from where cars and bicycles drive.
- **Rows of parked cars.** It can take a parking lane for a travel lane and log every parked car as a blockage.
- **Side streets and the far end of the road.** Often no lane is found there. Vehicles smaller than about 11 pixels are skipped.
- **Things that aren't vehicles.** Cones, barrels, dumpsters, trash cans, carts and boxes are detected in continuous video only. Trash bags aren't. Small or blurred things often stay "can't tell".
- **Buses at stops.** Many are missed or logged as "can't tell".
- **Vehicles that reach only partly into a bike lane.** Where their side is can be off by a few decimeters, so many of these stay "can't tell".
- **Short stops near a light.** A vehicle that blocks a lane near a light for less than about two and a half minutes is logged as "can't tell" or as waiting.
- **Vans.** It often calls a van a car.
- **Bicycles in groups.** It misses some.
- **Speeds.** On London cameras they are shown only where the painted lines confirm the scale. They haven't been checked against a measured speed.

## Privacy

It doesn't read plates or faces and doesn't follow anyone from one street to another. People on foot leave no record. In continuous video, people are blurred in the copy that is kept. Clips are deleted after 14 days, or 30 days if a blockage or an open question depends on them. The footage in this repository is the exception: it is kept for training and checking. The Street Scene videos are as their makers published them, with people not blurred.

## Licenses

The [videos on the Releases page](https://github.com/pogue242/LaneWatch/releases/tag/test-videos-2026-12-31) keep the licenses of their sources, listed there. The camera pictures in the demo are not covered by the terms of this project: New York City reserves all rights to its own.

| What | Source | Terms |
|---|---|---|
| London clips and pictures | Transport for London | Powered by TfL Open Data. Contains OS data © Crown copyright and database rights |
| New York video and pictures | WSBJ.com 24 hour street webcam, Internet Archive | [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/), non-commercial. Made smaller, cut into parts, people blurred |
| Street Scene | Mitsubishi Electric Research Laboratories | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Turned into videos and cut into parts |
| Los Angeles video, for the test only | SLICE data set, University of Duisburg-Essen, from Caltrans cameras | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Shown smaller, people blurred |
| Indiana video, for the test only | MEVA data set, Kitware and IARPA | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Joined, shown smaller, people blurred |
| Montréal video, for the test only | Internet Archive, Rue de Terrebonne at King-Edward | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Shown smaller, people blurred |
| Street photos | Wikimedia Commons | A license for each photo, all listed in [footage/PHOTOS.md](footage/PHOTOS.md). Made smaller, people and plates blurred. On December 31, 2026 they were blurred again and more thoroughly; the networks saw the earlier versions |
| Austin pictures (`data/views/at_*`) | City of Austin, Texas - data.austintexas.gov | Public domain. People and plates blurred |
| Toronto pictures (`data/views/to_*`) | City of Toronto traffic cameras | Contains information licensed under the [Open Government Licence – Toronto](https://open.toronto.ca/open-data-license/) |
| Seattle pictures (`data/streams`) | Seattle Department of Transportation cameras | Theirs. Not covered by the terms of this project |
| California recordings | California Department of Transportation (Caltrans) | Not in this repository, only the labels (`labels/v5_video`) |
| New York City camera pictures | New York City Department of Transportation | Not in this repository. The city reserves all rights |
| Vehicle detector | D-FINE | Apache 2.0 |
| Road marking model | Mask2Former, trained on Mapillary Vistas | Weights are for research and non-commercial use |
| Picture model inside the lane network | DINOv2, Meta | Apache 2.0 |
| Lane network (`models/lanenet2_*.pt`) | Trained here with help from the model above | Treat it as non-commercial, too |
| Font | Overpass | OFL |

Where to get the videos that are too large for this repository: [footage/README.md](footage/README.md).

The code itself has no license yet.
