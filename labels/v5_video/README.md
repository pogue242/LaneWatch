# Blockage test in California, labeled before the system saw it

Never train or tune on these. Score once.

Six street cameras of the California Department of Transportation in five towns that were not used before: Emeryville (two), Bakersfield, Solvang, Chico, Coronado. Recorded live on the evening of December 25, 2026, 7:42 to 8:00 PM local time, about 18 minutes each (111 minutes in all). An hour was planned; the server closed all six connections at the same second and took no new ones, so that is all there is. The streets were picked from single pictures, before anyone knew what happens in them. It is a holiday evening, so there is little traffic and probably little that blocks a lane.

How they are labeled (an AI agent, by eye; no person has checked them): one typical picture per minute, all looked at; `tools/find_stays.py` lists what stands still, from pixels alone; each of those is looked at one by one. Same format and rules as `labels/v3_video`.

`events/*.json`: `start` and `end` in seconds of the video; boxes and lanes in a picture 960 pixels wide.
