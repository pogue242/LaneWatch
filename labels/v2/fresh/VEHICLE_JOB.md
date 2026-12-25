# Job of a vehicle labeler

Work in the LaneWatch folder. Read `labels/v2/fresh/README.md` and `labels/v2/VEHICLES.md`. Label what stands in the lanes, for every camera in your list and every look in `labels/v2/fresh/looks.json`, with the lanes in `labels/v2/fresh/lanes/`.
- Save the file of each camera as soon as it is done, in the folder you were given.
- Follow the rules literally. Look at several pictures of each clip to tell standing from creeping. Night looks: judge what can be seen, say `can't see` where that is true.
- Work economically: sheets with several pictures, no long notes.
- One small Python process at a time (`.venv/Scripts/python`). Before each run at least 1.2 GB of memory must be free, else wait. No graphics card, no detector, no downloads, nothing sent anywhere, no plates, faces or following people. Write only in the folder you were given and in a new folder of your own inside your scratch folder; don't touch the files of others there.
- At the end check that all files parse and that every lane (except crosswalk, junction, bus_stop) has an answer in every look.
- Report in under 80 words: totals only, nothing about single streets.
