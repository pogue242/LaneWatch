# Footage

Everything LaneWatch was scored on is in this repository. Four more Street Scene videos that were used to build it, and the sets it never used, can be downloaded, see below. GitHub recommends staying under 10 GB, and this is close to that.

## In the repository

| Folder | What | Length |
|---|---|---|
| `data/clips/<camera>/<date>/` | London street cameras, one folder per camera, one 10-second clip about every 5 minutes. File names are the time in UTC. Camera names are in `data/cameras.json`. December 23 and 24, 2026, day and night | 214 cameras |
| `footage/new_york_july/` | One-way street with a curbside bike lane, Astoria, New York, July 23, 2022, 2 pm to 7 pm | 5 videos, 5 hours |
| `footage/new_york_january/` | The same street from another angle, January 14, 2023, 9 am to 5 pm and 6 pm to 7 pm | 9 videos, 9 hours |
| `footage/street_scene/` | Two-way street with bike lanes, US | 8 videos, 45 minutes |

Each long video is a folder of parts (`part_01.mp4`, `part_02.mp4`, and so on). Every part plays on its own. To put the videos back together where LaneWatch looks for them:

```powershell
.venv\Scripts\python.exe tools\footage.py join
```

`tools\setup.py` does this too. The joined videos have exactly the same pictures and times as the ones that were cut.

The New York videos are the copies LaneWatch keeps: 704 pixels wide, 10 pictures a second, people blurred. The originals are sharper, see below.

**The labels that go with them**

| Footage | Labels |
|---|---|
| London, cameras for training | `labels/lanes` |
| London, 45 held-out cameras | `labels/heldout` (lanes), `labels/events` |
| London, 40 later streets | `labels/v2/fresh` |
| New York | `labels/v2/long` |
| Street Scene | `labels/lanes_us`, `labels/events_us` |
| Street photos from Wikimedia Commons, for training | `labels/v3` (credits in `footage/PHOTOS.md`) |
| Street photos from Wikimedia Commons, for the test only | `labels/v3_test` |
| Los Angeles video, for the test only | `labels/v3_video` |

All of this footage has been used, so it can't serve as a test on unseen streets anymore. Record or download something new for that.

## To download

The smaller copies of the test videos (3, 4 and 5 below), as the app plays them, are ready on the [Releases page](https://github.com/pogue242/LaneWatch/releases/tag/test-videos-2026-12-31).

Put these in `data/continuous/`, which Git leaves alone.

**1. New York in full quality.** Best next source for blocked bike lanes. 1920 x 1080, CC BY-NC-SA 4.0.
- July 23, 2022, whole day, 13.6 GB: https://archive.org/details/july-23-2022-24-hour-webcam-stream-astoria-queens-nyc. The file is `20220723.mp4`. The labels use 2 pm to 7 pm by the clock in the picture, cut into hours named `astoria_ia/20220723_1400-1500.mp4` and so on.
- January 14, 2023, whole day, 8.2 GB: https://archive.org/details/astoria-queens-nyc-january-14-2023-24-hours-live-webcam-stream. Save it as `astoria_ia/20230114.mp4`. The labels were made on an incomplete copy of this file. `tools/astoria.py` was written for that copy, so a full one should be opened like any other video.
- Hours of these days that weren't labeled are still unseen by LaneWatch, but it's the same street, so they don't show how it does on a new one.

**2. The rest of Street Scene.** CC BY-SA 4.0, https://zenodo.org/records/10870472. This fetches single videos without the whole archive:

```powershell
.venv\Scripts\python.exe tools\street_scene.py Train005 Test009 Test028 Train013
```

**3. SLICE: Los Angeles street cameras.** CC BY 4.0, https://www.nes.uni-due.de/wp-content/data/slice/. Used as a test: ten recordings of about 20 minutes from SR-107 222 and 223 and SR-1 224, 225 and 226, one by day and one late from each. The labels are in `labels/v3_video`, made before LaneWatch ran on them. Each file in `labels/v3_video/events` names its recording. Save them in `data/continuous/slice/` under the name of the label file. Never train on them.

**4. A day on a Montréal street.** CC BY 4.0, https://archive.org/details/terrebonne-king-edward-2024-12-05-full-day. Rue de Terrebonne at King-Edward, December 5, 2024, 8 am to 8:20 pm, 9.1 GB, 1920 x 1080: bike lanes, a parking lane, snow, and dark from the afternoon on. Save it as `data/continuous/montreal/20241205.mp4`. Kept aside as a test. Never train on it.

**5. MEVA.** CC BY 4.0, https://mevadata.org/. Fixed cameras at a training site with actors, 5 minutes each. The picked files are cameras G436 and G341, for example `https://mevadata-public-01.s3.amazonaws.com/drops-123-r13/2018-03-07/11/2018-03-07.11-00-00.11-05-00.hospital.G436.r13.avi`. The other addresses follow the same pattern: day, then hour, then file name. The 18 files of G436 from March 7, 2018, 11:00 to 11:40 and 16:50 to 17:40, are a test (`labels/v3_video`, joined by `tools/meva_join.py`). Never train on them.

**6. ComplexVAD.** CC BY-SA 4.0, https://zenodo.org/records/15707073. A campus street in Tampa. Picked: 4201, 4251, 4285 and 4414 from `TestAndAnnotations.zip`.

`other_videos.json` lists every picked file, with length, light, weather and, for some, rough times of what happens in it. Those notes were made from sampled pictures and aren't labels.

**New London clips:** `python -m lanewatch.record`. Older London clips than the ones here can't be downloaded.

## What footage is still needed

- Curbside bike lanes, double parking and loading, filmed without breaks for hours
- Streets with marked parking lanes
- Marked crosswalks and bus stops
- Rain, snow, night and glare
- Things other than vehicles in a lane: dumpsters, cones, trash bags, construction

Read the terms of a source before recording from it.

## Credits

London: Powered by TfL Open Data. Contains OS data © Crown copyright and database rights. New York: WSBJ.com 24 hour street webcam, Internet Archive, CC BY-NC-SA 4.0, non-commercial, shown smaller and with people blurred. Street Scene: Mitsubishi Electric Research Laboratories, CC BY-SA 4.0. Los Angeles: SLICE data set, University of Duisburg-Essen, from Caltrans cameras, CC BY 4.0. Montréal: Internet Archive item terrebonne-king-edward-2024-12-05-full-day, CC BY 4.0. Street photos: `footage/PHOTOS.md`.
