# LaneWatch

Build LaneWatch: point it at any street camera and it logs what blocks each lane.

The reason: to measure how a policy or a street redesign changes how road space is really used, lane by lane. Tickets only show what an officer or a passing camera caught. A camera that watches all day shows the rest.

## What it should do
- **Take a camera it has never seen** and work out where the lanes are and what each is for: travel, bus, bike, parking, bus stop, loading, crosswalk. It should do this by itself, and let me fix a lane by dragging it.
- **Log every blockage:** lane, type of vehicle, start and end. Also vehicles passed by type, speed where it can be trusted, and the share of time each lane is blocked.
- **Tell a blockage from ordinary traffic.** A car waiting at a red light or in a queue isn't blocking. A bus at its own stop isn't either. A double-parked van is.
- **Keep track when something is hidden** behind a truck, and through rain, night, glare, a dirty lens, a shaking camera, a camera that gets turned, and video that comes in short clips or a few frames a second.
- **Say when it isn't sure.** "Can't tell" is better than a wrong entry.
- **Show it well:** the live or recorded view with the lanes drawn on it, a timeline for each lane, a clip of each event to check, and an export.
- **Compare before and after,** with a similar street that didn't change, and honest ranges.
- **Protect people:** no plates, no faces, no following anyone. Keep video only as long as it's needed for checking.

It has to run on this computer (GTX 1650 with 4 GB, 16 GB of memory).

## Real footage first
Real street video matters most, and the system has to work on it. Get what you need from public sources that allow it. Rendered streets with exact answers are the second source, for rare and hard cases and for checking times to the second. They must look real: detailed vehicles and buildings, real materials and light, weather and night, not simple shapes.

Everything together stays under 100 GB.

`notes.md` has more ideas and the sources found so far. They're ideas, not rules. Change what you can improve.
