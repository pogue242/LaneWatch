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

The last one unpacks the log and the vehicle tracks, puts the long videos back together and downloads two public models, about 1 GB. Check that it works:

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

Where a car stands on the road depends on the size of the street in the picture. Five of the eight Seattle cameras learned it from 90 seconds of traffic at night. 2nd Ave & Clay St, 2nd Ave & Spring St and 7th Ave & Bell St had too few cars, so mistakes about which lane a car is in are more likely there. To improve all of them, run this by day and open the page again:

```powershell
.venv\Scripts\python.exe tools\stream_size.py 300
```

## Add a camera

Press "Add a camera" on the page and give it a video file or a stream address. Or use the command:

```powershell
.venv\Scripts\python.exe -m lanewatch.add "Main St at 5th Ave" C:\videos\monday.mp4 --right --start "2026-12-20 08:00"
```

Use `--left` where people drive on the left. LaneWatch finds the lanes by itself. Check them, and press "Fix lanes" to drag any that are wrong. Only use cameras you are allowed to record.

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

All labels were made by AI agents that looked at the footage without seeing the log. On the 40 streets and the New York video they were finished before the system ran. **No person has checked them.** Two agents working apart gave the same answer to "does something stand in this lane" 640 of 657 times.

**40 London streets it had never seen** (273 short looks, day and night, scored once)

| | Result |
|---|---|
| Lanes found | 169 of 302 |
| Lanes it drew that were right | 169 of 259 |
| Occupied lanes noticed, where it found the lane | 99 of 133 (day 61 of 81, night 38 of 52) |
| Occupied lanes noticed, counting lanes it missed | 99 of 254 |
| Right when it says a lane is occupied | 99 of 134 |
| Same answer as the labels | 896 of 965 (always saying "no" would give 832) |
| Share of looks a lane is occupied | 13.8% by eye, 13.9% by the system, a single lane off by 6.3 points on average |

| Lanes found on these streets | Found | With the right type |
|---|---|---|
| Travel | 144 of 230 | 135 |
| Bus | 3 of 5 | 2 |
| Bike | 3 of 8 | 2 |
| Bus stop | 6 of 13 | 6 |
| Crosswalk | 4 of 18 | 4 |
| Parking | 2 of 7 | 1 |
| Loading | 0 of 2 | 0 |

None of these streets had a vehicle that was certain to be blocking, so they can't show how many blockages it finds.

**14 hours of New York video** (one street with a curbside bike lane, two camera angles, scored once)

| | Result |
|---|---|
| Blockages of 20 seconds or more found | 0 of 12 |
| Logged blockages that were right | 0 of 18 |

It missed the bike lane in both angles, and in one it took a parking lane for a travel lane.

**45 minutes of US video, with the lanes drawn by an AI agent** (Street Scene)

| | Result |
|---|---|
| Blocking vehicles found | 2 of 3 |
| Logged blockages that were right | 2 of 3 |
| Waiting vehicles found | 44 of 54 |
| Start and end times | off by 0.4 s in the middle case |
| Cars, trucks and buses counted | 27 of 31, plus 2 false |
| Bicycles counted | 11 of 19 |

**22 London streets that were used to fix mistakes:** 5 of 19 blocking looks found and 5 of 5 logged ones right. Nine of the missed ones are logged as "Regularly parked". Expect less on a new street.

How much of a lane is left free isn't scored, because nearly every label had the same answer. There is no rendered footage. The printouts are in `results/`.

## What it still gets wrong

- **Lanes.** It misses many, mostly bike lanes, crosswalks and parking lanes, and draws some that aren't there. Nothing is logged in a lane it missed. Check the lanes of a new camera first.
- **Rows of parked cars.** It can take a parking lane for a travel lane and log every parked car as a blockage.
- **Side streets and the far end of the road.** Often no lane is found there. Vehicles smaller than about 11 pixels are skipped.
- **Things that aren't vehicles.** Dumpsters, cones and trash bags aren't detected.
- **Buses at stops.** Many are missed or logged as "can't tell".
- **Vans.** It often calls a van a car.
- **Bicycles in groups.** It misses some.
- **Speeds.** On London cameras they are shown only where the painted lines confirm the scale. They haven't been checked against a measured speed.

## Privacy

It doesn't read plates or faces and doesn't follow anyone from one street to another. People on foot leave no record. In continuous video, people are blurred in the copy that is kept. Clips are deleted after 14 days, or 30 days if a blockage or an open question depends on them. The footage in this repository is the exception: it is kept for training and checking. The Street Scene videos are as their makers published them, with people not blurred.

## Licenses

| What | Source | Terms |
|---|---|---|
| London clips and pictures | Transport for London | Powered by TfL Open Data. Contains OS data © Crown copyright and database rights |
| New York video and pictures | WSBJ.com 24 hour street webcam, Internet Archive | [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/), non-commercial. Made smaller, cut into parts, people blurred |
| Street Scene | Mitsubishi Electric Research Laboratories | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Turned into videos and cut into parts |
| Vehicle detector | D-FINE | Apache 2.0 |
| Road marking model | Mask2Former, trained on Mapillary Vistas | Weights are for research and non-commercial use |
| Lane network (`models/lanenet2_*.pt`) | Trained here with help from the model above | Treat it as non-commercial, too |
| Font | Overpass | OFL |

The code itself has no license yet.
