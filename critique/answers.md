# Answers to the critic

## Round 1 (Dec 23)
1. **Only 2-3% of the time is seen.** Agreed. On TfL clips the main number is the share of time each lane is blocked, with how much was watched beside it. Stop counts and lengths are corrected for the chance of being seen and given as ranges. A calculation of how many days a before/after needs goes on the compare page.
2. **Joining different vehicles across a gap.** Agreed. Two looks join only if the vehicle stands still in both and its box matches to a few pixels and its look matches. Buses and black cabs never join on that alone: the lane counts as blocked in both looks, but the entry says "may be different vehicles". Error to be measured on continuous video cut into 10 s pieces.
3. **Checking.** Labels are drawn by separate agents who don't see the system's output or code. The README will say so. Continuous real video is moved up.
4. **Frame checks.** Agreed: repeated and broken frames are dropped one by one, speeds use real time between new pictures, captions are masked.
5. **Hidden lanes.** Agreed: each lane gets a seen share per clip; mostly hidden means "not seen", never "clear".
6. **Lanes: simple first.** Agreed, simple method first, then a trained network only if it beats it on cameras held out from training. Lanes are saved per view.
7. **Smaller points.** Hazard lights, stop lines, night: agreed. 640 px: the detector was trained at that size, so small vehicles need the enlargement; checked by comparison. Clips are kept 14 days, then only the ones attached to events under review.

# Answers to round 2 (Dec 23, 10:20 am NY)

1. **First car at a light.** Partly fixed. A vehicle now counts as going around only if it used the standing vehicle's own lane just before or after it. A spot where three or more other looks also show a vehicle stopping briefly is treated as a likely light and becomes "can't tell". Two looks a few minutes apart no longer make a blockage: it takes three looks or 10 minutes, and vehicles under 18 pixels never get there this way (you suggested 25). Stop lines as a lane feature: not done.
2. **Invented bike lane.** Fixed in the rules: a bike lane the system found, where cars keep stopping, gives "can't tell". The page says "found by the system, not checked".
3. **README claims.** Corrected. The labels are by AI agents, 3 distinct vehicles is stated, lanes are shown by type and vans on their own. Still to add: bus stops, parked vehicles and missed standing vehicles. Set A stays in the table, marked as the streets used for fixes. A person hasn't checked the labels.
4. **Backlog.** Clips are now processed spread over the day, newest first, and judging runs beside the detector. "Processed N of M" on the page: not done.
5. **Before and after.** Only lanes of the same type can be compared. Bars stay hidden until there is enough footage. The page says how many days are needed and that the range leaves out the system's own mistakes. The measured error isn't shown there. It still opens with two streets filled in.
6. **Reasons.** A look whose own verdict differs from the event's now carries the event's reason.
7. **Exports.** Can't-tell can't go below zero. Hours have a range, lane type and where the lanes came from. An unknown export is refused. `same_vehicle` is empty for one look. The missing `began_after` wasn't looked into.
8. **Page.** Not done yet: looks before and after an event side by side, a file picker.

A clean check is being prepared: 40 new cameras drawn at random, labeled before the system runs on them.

Later the same morning: "N of M recordings checked", the looks before and after an event, and an empty start on Before and after are done. Bus stops are now learned from where buses keep standing. The README has the rows you asked for, and says the 23 streets are no longer unseen, because the A12 fix came from one of them. Still open: stop lines, file picker, the measured error on the comparison page, `began_after`, and a person checking the labels.

# The parking rule (critique/2026-12-23-parking.md)

| Finding | Answer |
|---|---|
| 1. Red route on Leman St excused | Fixed. A red or yellow line seen along a fifth of a curb counts for the whole curb. The 12 "regular" events there are now 4 logged blockages, the rest "can't tell". |
| 1b. Never "regular" in the only lane of a direction | Not done. Upper Richmond Rd, where you see a marked bay, is such a lane too: the rule would log that bay as blocked all day. The entry now says how many went around the vehicle. |
| 2. Bike lane blocked all day shows 0% | Fixed. Where the lane is certain, a row of cars blocks it. Where it isn't, the hours are shown as "blocked, if this is a bike lane", and one click settles the lane. A found bike lane that cars drive in counts as uncertain. |
| 3. Bus stop test never fired | Fixed. Crosswalks and keep-clear boxes are covered, too. |
| 4. Short stops excused by others | Fixed. The vehicle must have been there in two or more looks. |
| 5. Old answers reach too far | Fixed. An answer belongs to the lane's use and shape at that time. It never changes anything in a bus or bike lane, a stop or a crosswalk, except "regular" entries. Also new: fixing one lane no longer counts as confirming all the others. |
| 6a. Advisory bike lane retyped because cars drive over it | Partly. Needs a confidence under .7 and five cars. Open. |
| 6b. Paint hidden by vehicles that stand all day | Open. To be tested with the new lane network. |

tests/test_parking_rule.py has a case for each fix.
