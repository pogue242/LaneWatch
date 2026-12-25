# Test on continuous video, labeled before the system saw it

Never train on these. Score once.

**Los Angeles** (`la222` to `la226`, ten recordings of about 20 minutes: each of five street cameras once by day and once late): SLICE data set, University of Duisburg-Essen, CC BY 4.0, recorded from Caltrans cameras. The recordings were drawn by lot from those of 18 minutes or more. The five daytime views have their lanes drawn (`lanes/`).

How the stays were labeled (an agent, by eye; no person has checked them):
1. One picture per minute (the median, so only what stands still is left), all looked at.
2. `tools/find_stays.py` listed everything that stood still for about 20 s, from pixels alone, without any part of LaneWatch. What was not in a queue at the signal was looked at one by one.
3. Result: no blockage. Four stops of buses at bus stops, and many queues. So this part can only show false alarms.

**MEVA** (`me436`, 40 minutes in the morning and 50 in the late afternoon of March 7, 2018): one camera at a training site in Indiana with actors, so the stops are staged, but vehicles, cones and traffic are real. CC BY 4.0, https://mevadata.org. Unlike the others, these hours were picked because something blocks the road in them: twice a work pickup, about 17 minutes each, and four groups of cones. They can show whether blockages are found, not how common they are. Labeled the same way: one picture every 50 s, `tools/find_stays.py`, then close-ups every 5 or 10 s. Cars that stop in the strip behind the island are "can't tell".

**Montréal** (`te1205`, all 12.3 hours of December 5, 2024, 8 am to 8:20 pm): Rue de Terrebonne at King-Edward, Internet Archive, CC BY 4.0. An ordinary day on one street, picked for its bike lanes before anyone knew what happens in it. Snow hides the paint in the morning and it is dark from late afternoon on. Labeled the same way: one picture every 30 to 40 s, `tools/find_stays.py`, then close-ups. Result: one blockage, a pickup with a snow plow that stands across a bike lane for about two minutes. Five cars park in the strip between the bike lane and the traffic, for up to six hours. They block nothing. Cars parked along the side street are "can't tell".

`events/*.json`: `start` and `end` in seconds of the video, to within about 5 s; boxes in a picture of 960 x 540.
