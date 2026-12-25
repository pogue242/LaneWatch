# Prompt for the next agent

Paste everything below the line into a new Claude session opened in this folder.

---

Continue building LaneWatch. Point it at any street camera and it logs what blocks each lane: which lane, what kind of vehicle or object, when it started and when it ended. The purpose is to measure how a policy or a street redesign changes how road space is really used.

A lot works already, but it isn't good enough at its main job yet. Your task is to get it to **annotate a load of street footage properly (lanes, vehicles and other things in the road) and to detect reliably when something blocks a lane.** Keep labeling, building and reviewing until it does that on streets it has never seen.

## Read first
1. `goal.md`: what it should become.
2. `README.md`: how to start it, how accurate it is, what it gets wrong.
3. `plan.md`: the method and everything that was tried, with scores.
4. `labels/v2/LANES.md` and `labels/v2/VEHICLES.md`: the labeling rules.
5. `critique/`: problems found in earlier reviews. `answers.md` says what was fixed and what is still open.

## Set it up
Follow "Set up a new copy" in the README. Then run the test and open the page before you change anything.

Not in this repository, because it's too big: about 6 GB of London clips, 2 GB of Street Scene video and 9 GB of New York video. The clips that were labeled by eye are here, and so are the vehicle tracks of all clips. If you work on the original computer, the full set is still in its LaneWatch folder. Otherwise:
- **London:** `python -m lanewatch.record` records new clips. They can't be downloaded later, so start it early.
- **Street Scene:** `tools/street_scene.py` fetches it (CC BY-SA 4.0).
- **New York (Astoria webcam):** Internet Archive, https://archive.org/details/july-23-2022-24-hour-webcam-stream-astoria-queens-nyc (CC BY-NC-SA 4.0). Put the files in `data/continuous/astoria_ia/`. The January 14, 2023 file used here was an incomplete download. `tools/astoria.py` has the code that reads it.

## Where it stands
All labels were made by AI agents. No person has checked them.

| Check | Result |
|---|---|
| 40 new London streets: lanes found | 169 of 302 |
| of these, bike lanes | 3 of 8 |
| of these, crosswalks | 4 of 18 |
| "Something stands in this lane", on lanes it found | 99 of 133 found, 99 of 134 right |
| The same, counting lanes it missed | 99 of 254 found |
| New York video, 14 hours: blockages found | **0 of 12** |
| New York video: logged blockages that were right | **0 of 18** |

Full printouts are in `results/`.

**Why New York failed, as far as known:** the lane finder missed the curbside bike lane in both camera angles, so nothing could be logged there. In the July video it took a parking lane for a travel lane, and most wrong entries look like parked cars in that lane. The network learned lanes almost only from small London pictures. Confirm this before you build on it: draw the lanes by hand, run the video again, and see how much is left. That tells you which errors come from the lanes and which from the blocking rules.

## What to do, in this order
1. **Separate lane errors from rule errors** on the New York video, as above.
2. **Make labeling fast and trustworthy.** Build a labeling page into LaneWatch: a model makes the first draft of lanes, vehicles and stops, a person or a careful agent corrects it, and the result is saved in the format of `labels/v2`. Show the least certain cases first. Offer the user a short set to check, because no person has checked any label so far.
3. **Label more kinds of streets.** Most needed: curbside bike lanes, protected bike lanes, parking lanes with and without marks, crosswalks, bus stops, loading zones, US streets, wide and high camera angles, night and rain. Every blockage counts, since there are very few in the labels.
4. **Retrain the lane finder** (`lanewatch/lanenet.py`, `street.py`, `netlanes.py`) and compare it with the current one on streets left out of training.
5. **Improve the blocking decision** on continuous video, where start and end can be seen. Include things other than vehicles: dumpsters, cones, construction, trash bags, food carts, scooters. The detector's class list limits this today.
6. **Test once on streets nobody has used,** labeled before the system runs on them. Include real blockages this time: the 40 streets had no certain one.
7. **Update the README** with the new numbers, good or bad.

## Existing models worth using
In use now: D-FINE small (Objects365) for vehicles, Mask2Former Swin-L (Mapillary Vistas) for road markings and surfaces, and a small lane network trained here (`models/lanenet2_all.pt`).

Worth trying. Look up the current version, license and memory use of each before you pick one:
- **SAM 2 or SAM 3:** outlines, and following one object through a video. Good for drafting labels and for vehicles that get partly hidden. SAM 3 also takes a text prompt.
- **Grounding DINO or OWLv2:** finds things by name, such as "dumpster" or "traffic cone". Good for drafting labels of rare objects.
- **RF-DETR, a larger D-FINE, or YOLO:** a stronger detector, or one fine-tuned on the labels here. Ultralytics YOLO is AGPL.
- **Depth Anything:** helps with road shape and scale.
- **A vision language model such as Claude:** a second opinion on whether a stopped vehicle blocks, and on what a sign says. Ask before sending footage to any paid or outside service.
- **Public data:** Mapillary Vistas and BDD100K for lanes and markings, UA-DETRAC and MEVA for fixed cameras. Dashcam pictures look different from street cameras, so test whether they help.

Big models can draft labels slowly and offline. What runs all day has to fit a GTX 1650 with 4 GB and 16 GB of memory.

## Rules that keep the results honest
- **The build cameras are for training. Every other set is spent:** the 45 held-out cameras, the 40 fresh streets and the New York video have all been scored and looked into. Use them to understand errors or to train, but never again as a test of unseen streets.
- Label a test set before the system runs on it, lock it, and score it once.
- Report "something stands in this lane" first, then whether it blocks. Always compare with the score of answering "no" every time.
- "Can't tell" is better than a wrong entry, but don't hide behind it: report how often it says so.
- A long stay never proves that parking is allowed. `tests/test_parking_rule.py` guards this. Keep it passing.
- A queue, a red light and a bus at its own stop aren't blockages.
- Review your own work before you call something finished: open the page, watch the clips behind the log, and try cameras you haven't used. Fix serious problems first.

## Limits
- Record only from sources whose terms allow it. Keep the credits in the README.
- No plates, no faces, no following anyone from camera to camera.
- Some data and models here are for non-commercial use only. See "Licenses" in the README. Check them before making this repository public or selling anything.
- Keep everything under 100 GB and leave at least 1 GB of memory free.
- Pages and texts: short, plain words, clean design, no filler.

Start by setting it up, then tell me in a few sentences what you found and what you'll do first.
