# Test on continuous video, labeled before the system saw it

Never train on these. Score once.

**Los Angeles** (`la222` to `la226`, ten recordings of about 20 minutes: each of five street cameras once by day and once late): SLICE data set, University of Duisburg-Essen, CC BY 4.0, recorded from Caltrans cameras. The recordings were drawn by lot from those of 18 minutes or more. The five daytime views have their lanes drawn (`lanes/`).

How the stays were labeled (an agent, by eye; no person has checked them):
1. One picture per minute (the median, so only what stands still is left), all looked at.
2. `tools/find_stays.py` listed everything that stood still for about 20 s, from pixels alone, without any part of LaneWatch. What was not in a queue at the signal was looked at one by one.
3. Result: no blockage. Four stops of buses at bus stops, and many queues. So this part can only show false alarms.

`events/*.json`: `start` and `end` in seconds of the video, to within about 5 s; boxes in a picture of 960 x 540.
