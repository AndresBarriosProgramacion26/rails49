# What the car detector could be used for in control

Research note of 2026-12-10, for
[#1598](https://github.com/rails49/control/issues/1598), "Research: train
position and length from the detector". Nothing here is decided and nothing was
built.

The questions, from the maintainer:

1. The car detector sees every car on visible track. Could that fuller picture
   of occupied track make running safer?
2. Could it find a train placed on a track too short for it, whose tail stands
   on other track, and lock that track?
3. Could it stop a train in the middle of a station block, as a real passenger
   train stops, instead of at the block's end?
4. What else could it be used for?
5. Before any of this: control's safety rules are divided between `layout` and
   the dispatcher. Is that division still right?

Words. "The car detector" is the network in rails49/detector. "L0" is the list
of boxes it gives for one frame, one box per car. A "sensor reading" is what
arrives on `tc49/layout/sensor` for a `<block>.<end>` today. It comes from the
classifier, which scores one point per sensor on every frame. GLOSSARY.md's
Detector is whatever reports on sensors, and this note does not use the bare
word for the new source.

How the note was made. Six studies, each by its own agent, all on 2026-12-10:

- section 1: the facts about the car detector, and what stands between it and
  control;
- section 2: L0 against the lock table, and placements;
- section 3: the stop in the middle of a station block;
- section 4: further uses;
- section 5: the division of the safety rules between `layout` and the
  dispatcher;
- appendix A: prior art from the web, written by a smaller model. The sources
  it could not reach are listed at its end.

Sections 2 to 4 were written after sections 1 and 5 and the appendix, and build
on them. Each claim is tagged [fact], read off the source named, or
[inference], the study's own reading or arithmetic. The sibling repositories
were pulled before the studies began. They were read at occupancy-service
`addeaef`, occupancy `53d95fe`, detector `9bded73`, r49 `d02b96f`, classifier
`64e29d4` and .github `72567f4`. control was at `9009e208` for sections 1 and 5
and at `c6441f4a` for sections 2 to 4; the commits between touch the stock
editor only.

Sections cite each other as "section N" or "part N". Appendix A keeps its own
numbering and is cited as "the prior-art section".

Checks made while assembling the note. These were read again against their
sources and hold: that no block event is left in `src/` or `ui/src`; the states
of #1164, #1167 to #1173, #960, #1041, #1068, #1419, #1425, #1440, #1529 and
#1597; the quotations from .github `docs/OPERATING.md`, `docs/GOALS.md`,
ADR-0043 and ADR-0096; the table of rails49/occupancy-service#13; the table of
rails49/occupancy-service#133; the recorder's subscription; the placement
comment in `dispatcher/dispatch.py`; and the classifier's cost per sensor. Two
counts in section 5 were corrected: `tests/layout` has 35 files and 16,106
lines, and `tests/dispatcher` has 33 files. One reading was taken from the
box's broker on 2026-12-10 with track power off: each sensor arrived once a
second, and no L0 message arrived in 50 s. That is what section 1 says a pause
gives.

The maintainer's review. He read the studies' conclusions on 2026-12-10 and
rejected three of them. The summary below takes his points. Sections 1 to 5
stand as the studies wrote them, and the summary says where it departs from
them. What the summary adds of its own is [inference] and untested.

- The mid-block stop. A sensor at each stopping place does not serve trains of
  every length, and choosing a place by the roster's length rests on the figure
  that is often wrong. The stop should not depend on the recorded length. If it
  fails, the train stops at the far sensor as it does now, so it can be tried
  and dropped.
- Stock on transits. Nothing records or checks stock standing on a transit.
  Covering transits with sensor points needs them closer together than the
  shortest car. Stock on points stands still, so the car detector's rate
  matters little. The hold need not be fail-safe; covering most cases is
  enough.
- rails49/detector#107. Scoring the car detector at sensor points was a
  mistake. The car detector is too slow and not accurate enough for what
  sensors do, and is not to be mixed into sensor readings.

## Summary

### A fuller picture of occupied track inside blocks: little, and not yet

- With today's archive a box maps to a block only between that block's two
  sensors on one traced track. In the one archive measured that is 12 of 15
  blocks and 30 % of the traced track (section 1.3).
- Inside blocks L0 reaches three cases the lock table does not know of: cars
  left between a block's sensors, something standing in mid-block, and a train
  moved to a place with no sensor. None of the three has a recorded incident
  (section 2.1).
- At one run in 11 s a block is disputed 12 to 23 s after stock appears. For
  cars a train has just left behind, that is after the next train's grant. At
  one run in 2.2 s it is 3.3 to 5.5 s (section 2.2).
- A set of rules that keeps the house rules exists (section 2.2, R1 to R6). A
  box may add a dispute and nothing else. Two runs in a row raise it and two
  runs without stock end it. A box that is not seen means nothing for anything
  a train or a sensor holds. L0 is never weighed against a sensor reading. A
  car detector that stops reporting takes nothing out of use.
- One case does not clear by itself: a phantom in every run. Its rate is not
  measured. Neither are errors on the same scene seen twice, or under a hand.
- Worth doing now: record L0 beside the bus record and count, offline, how
  often boxes stand on track no train occupies (section 2.5). It costs one
  topic filter and a script, and it says whether the rules are usable.

### Stock on transits, the over-long placed train included: worth building as a hold

This departs from sections 2.3 and 4.13, which prefer a classifier point at
each block's end and rank stock on points low.

- The gap is real. Since #1597 a placement is not refused for length, and a
  placed train holds only its block. A tail over the points is held by nothing:
  the transits there are granted to other trains and their points are set. The
  same holds for a car standing alone on the points (section 2.1, cases 2
  and 3).
- A point at a block's end sees only a tail that reaches out of the block. It
  does not see a car standing alone on the points.
- The bar. The car detector may only withhold: a transit it sees occupied is
  not granted. It releases nothing. A miss leaves the railroad as it is today,
  so a source that misses 2 % of cars covers most cases and harms none.
- The rate. Stock on points stands still, so one run in 11 s shows it before
  the next grant in most cases. One condition: a report is judged against who
  held the transit when its frame was taken, not when the report arrives.
  Otherwise the train that has just crossed shows on the transit and holds it
  for up to one period, which is section 4.13's objection.
- What is missing is geometry. The archive does not trace turnouts and does not
  say where a block ends (section 1.3). The maintainer's block definition
  supplies it: a block is the track between its sensors plus a braking section
  at each end, and the layout document already holds each end's `stopping`
  distance. What lies between the braking sections of two joined block ends is
  the transit. A publisher that reads the archive (sensor points, traces,
  scale) and the layout document (which ends a transit joins, the stopping
  distances) can lay an area over each transit and report "stock on transit T".
- The dispatcher. A dispute names a block only (#1164). A transit seen occupied
  would be new state: no grant over it or over a transit that conflicts with
  it, in the form of #1504, and no lock, since a box has no train. Two runs
  that show no stock end it (section 2.2, R4 and R5).
- Open. A phantom that repeats on a transit holds it until a person switches
  the hold off, so it needs a switch. Most placements are made with track power
  off, when the service gives the car detector no frame; the first run comes
  about 1 s after power is on, and the first grants could wait for it. A hand
  over the points for 5 s is in one run at most at 11 s, so two runs in a row
  keep it out.

### The mid-block stop: timing from the entry sensor, with the car detector for the train's length

This departs from section 3.5, which recommends a sensor at each stopping
place, chosen by the roster's length. Section 3 weighed the car detector only
as a position fix while the train moves.

- The stop needs two things: the train's length, and where the train is now.
- A length does not go stale. A frame 12 s old gives the same length as a new
  one. So the car detector can supply it at the rate the box runs today, from
  any run that shows the whole train standing on visible track. For trains
  found whole it is off by a median of 2 % (section 1.3).
- Where the train is now comes from the entry sensor, which reports `occupied`
  as the head arrives and `clear` as the tail leaves. At `clear` the tail's
  place is known to about one frame, 5 mm at `caution`.
- To stand a train of length L in the middle of a block of length B, the train
  runs (B − L) ÷ 2 further after its tail has cleared the entry sensor.
- The error, with a car detector length that is off by a share e: e × B ÷ 2.
  At the median 2 %, a 1000 mm block gives 10 mm. The length and the time the
  sensor read `occupied` also give the train's true speed, so the speed curve's
  error drops out.
- The error with no car detector: the length is then the speed asked times the
  time occupied, and the stop is off by the speed's error times B ÷ 2. At the
  3 to 15 % of rails49/occupancy-service#133 that is 15 to 75 mm for the same
  block. So the car detector's length is what makes the stop good.
- The working. T is the time the entry sensor read `occupied`, v the true
  speed, v′ the speed believed, and L = vT. Without the car detector the length
  believed is v′T and the run-on lasts (B − v′T) ÷ 2v′. The train then runs
  (v ÷ v′) × B ÷ 2 − L ÷ 2 where B ÷ 2 − L ÷ 2 was wanted: off by
  (v ÷ v′ − 1) × B ÷ 2. With a length L′ = L(1 + e) from the car detector, the
  speed believed is L′ ÷ T and the train runs (L ÷ L′) × (B − L′) ÷ 2, which is
  about (B − L) ÷ 2 − e × B ÷ 2. The sensor's reach at the head (21 mm) and at
  the tail (not measured) adds a fixed offset.
- A missed car at the train's end makes the length short by that car. For a
  100 mm car on a 600 mm train in a 1000 mm block the train stands 100 mm past
  the middle. The two lengths, from the car detector and from speed times
  time, check each other: where they differ by more than a set share, the train
  runs to the far sensor.
- What goes wrong ends at the far sensor, whose first `occupied` report brakes
  the train as today. A train too long to stand clear of the entry sensor runs
  to the far sensor as well.
- The rules change less than for a sensor at a stopping place. The tail has
  always cleared the entry sensor before the train stands, so the dispatcher
  ends the move and releases the transit as it does today (section 3.4).
  `layout` needs the stop to count as an arrival. No sensor is added, the
  layout document gains only a mark for the blocks that stop trains this way,
  and the roster's length is not used.
- The car detector also scores the feature. At one run in 11 s it sees where
  each stopped train stands, so the error of every stop is counted from normal
  running. That is the evidence for keeping it or dropping it.
- Section 3's measurement stays useful as the bound on what a point sensor can
  do: stops within 4 to 8 mm of each other at a sensor in mid-block
  (rails49/occupancy-service#133).

### Other uses, with the two above, ranked

| Use | Verdict | What does the work | Effect | Rate that suffices | Section |
| :--- | :--- | :--- | :--- | :--- | :--- |
| The mid-block stop | Worth trying; the far sensor stays behind it | The entry sensor's two edges for where the train is; L0 for the train's length and to score each stop | The train is braked to stand in the middle | 11 s | 3, and above |
| Stock on a transit holds it, the over-long placed train included | Worth building, as a hold that only withholds | L0, with an area per transit from the archive and the layout document | No grant over the transit or one that conflicts | 11 s | 2.3, 4.13, and above |
| A train's length, as a check on the roster | Worth doing | L0, with the train standing | Display, then a warning | 11 s | 4.1 |
| L0 kept in the bus record | Worth doing | L0 | None while trains run | 11 s | 4.14, 2.5 |
| Stock drawn on the panel | Worth doing once L0 is on the bus | L0 | Display | 11 s | 4.9 |
| Stock inside a block where no train is recorded disputes it | Measure first; build only if the counts allow | L0 | A dispute | About 2 s, to act before the next grant | 2.2 |
| A train that has lost cars | Later | L0: the length at two stands | Display, then a warning | 11 s | 4.3 |
| A train recorded where no stock is seen | Later, as display | L0 | Display | 11 s | 4.8 |
| A stalled train | Later | L0 | A warning | About 2 s | 4.4 |
| A sensor at a block's end | An alternative for a tail that reaches out of a block, and nothing else | The classifier | Other trains are refused the transits at that end | The classifier's | 2.3 |
| A count per sensor of where the classifier and the car detector disagree | Worth doing, outside control, as a setup page only | Both models, in the service | Display | 11 s | 4.7 |
| Replacing the roster's lengths in the dispatcher; a train's identity by length or by following boxes; free sidings for the scheduler; derailed stock; speed from boxes; the cancel of a train that has started; telling an obstruction from an arrival | Not worth doing | | | | 4.1 to 4.16 |

The car detector fits where stock stands still: a train's length, stock on
points, a picture, a record. It does not fit where something must act within a
second or two. Both things asked for first can be built on the first kind. The
stop takes the train's length from it, and the transit hold reads stock that
stands.

Nearly every use needs the same piece first: a publisher, with whoever holds
the archive, that turns boxes into railroad terms. Per run it reports the
stretches of stock in each block, in millimetres from a sensor, and the
transits with stock on them.

### The division between `layout` and the dispatcher: keep it

- The principle, as the docs have it: the dispatcher owns authority and
  identity. It holds the lock table, says what a reading means, and reads no
  clock. `layout` owns time, speeds and hardware (section 5.2).
- Of the 40 rules the two apps hold, 39 sit where that principle puts them. The
  exception, `layout` following a move through its sensors so that it can brake
  on a first report with no trip over the bus, is argued in ADR-0098
  (section 5.2).
- The occupancy rules of #1165 have landed in full, and the block events are
  gone from the code (section 5.3).
- Five bugs from real running in three months trace to the boundary. Four were
  fixed inside the division and #1529 was closed by decision. The cases left
  unguarded end with a train standing (section 5.3).
- The cost that recurs is breadth: a change to what a reading means touches
  `lib`, both apps and the bus. Spec #1492 took ten tickets (section 5.3).
- A separate occupancy app would make three holders of one fact in place of
  two, and one more process whose silence must stop trains. ADR-0096 already
  puts off a safety check on the running railroad (section 5.5).
- Where the new work would sit: the transit hold in the dispatcher; the
  mid-block stop in `layout`; display in the UI; the step from pixels to
  railroad terms outside control, with whoever holds the archive. A rule both
  apps need is written once in `tc49.lib`, as `following.py` and `power.py` are
  (sections 5.4, 5.5).
- One doc is out of step: ADR-0043's body still describes the block fold
  (section 5.2).

### What limits every use

| What | Figure | Section |
| :--- | :--- | :--- |
| Rate today | One L0 about every 11 s. Its frame is about 1.1 s old when sent and about 12 s old before the next. In N at `caution` (52 mm/s) a train moves about 60 mm to 0.6 m in that time | 1.1 |
| Fastest setting measured | One run in 2.2 s, for 3 minutes with cars standing. The classifier's frame rate fell from 9.5 to 8.6 a second, the spread of its delay rose from 51 to 124 ms, and the mean temperature from 91 to 97 °C on a processor that reaches 100 °C | 1.1 |
| A run about every 1.5 s | Not measured. A period of 1.5 s is heavier than the setting above. One run takes about 1 s, so about one run a second is the ceiling on this hardware | 1.1 |
| Misses | 6 of 296 cars on held-out images; 2 to 4 % of car length with no box over it. The classifier: 0.06 % false clear per occupied position | 1.2 |
| Phantoms | 23 of 310 boxes. 19 are a second box on a car that is there, 4 are on no car | 1.2 |
| The same scene seen twice, hands, another day, moving cars | Not measured | 1.2 |
| Position of a box end | Median 2 mm, 95th percentile 10 mm, rare cases to 68 mm. The scale holds to about 1 % on the reference plane and up to 6 % on another level | 1.2, 1.3 |
| A train's length from its boxes | 39 of 46 trains found whole. For those, off by a median of 2 % and at most 25 % | 1.3 |
| Mapping to a block | Only between a block's two sensors on one traced track. Nothing maps a transit today | 1.3 |
| Identity | None: no train, no locomotive, no direction, nothing that follows a box from run to run | 1.1 |
| Delivery | On the service's own topic, in pixels, sent once, with no repeat and no last will. Silent while track power is off. Still sent, with wrong positions and no sign of it, while the camera has drifted | 1.1, 1.4 |
| Hidden track | No boxes | 1.2, 4.11 |

### To decide before anything is built

1. What a car detection may cause. It may withhold: hold a transit, dispute a
   block. It releases nothing, never confirms, doubts or ends a sensor reading,
   and a box not seen means nothing. It need not be fail-safe. With that
   reading, .github `docs/OPERATING.md`'s "No plausibility check, no second
   detector" stands as written (sections 2.2, 5.5).
2. The block (#1598, comment of 2026-12-09): the track between its sensors plus
   a braking section at each end, with the transit as what lies between. And
   whether each end's `stopping` distance is that section's length as it
   stands.
3. `combine_l0` in the occupancy service folds the car detector into sensor
   readings. It is off on the box. Whether the option is deleted.
4. The row that carries L0 to control: stretches per block and stock per
   transit; repeating, so that silence is seen; withheld while the camera has
   drifted; published by whoever holds the archive; defined by control in
   `docs/BUS.md` (sections 2.2 R1, 4.18).
5. rails49/detector#107 rescoped: errors per car and per stretch of track, away
   from sensors, on the same scene over many runs, and with hands
   (sections 2.4, 4.18).
6. Which blocks stop a train in the middle, and for which trains. A train with
   a further grant is carried through today and must not stop there
   (section 3.4).
7. The first run after track power comes on: whether the first grants wait for
   it, or the service runs the car detector while paused (section 2.3).
8. The rate. Everything ranked "worth" above works at 11 s. About 2 s is needed
   only for a dispute inside a block that comes before the next grant, and for
   the stalled train.

### A possible order

1. Measure, with no decision and no contract:
   - L0 recorded beside the bus record, and the offline counts of section 2.5;
   - a few trains' lengths three ways: from the car detector, from the time the
     entry sensor reads `occupied`, and with a ruler;
   - how far behind a tail a sensor still reads `occupied`.
2. Decide items 1, 2 and 6 above.
3. The publisher and the row. With them: L0 in the record, stock on the panel,
   the length check.
4. The mid-block stop in `layout`, scored by the car detector.
5. The transit hold in the dispatcher, behind a setting.
6. Disputes inside blocks (R2 to R6), lost cars and the note on a train with no
   stock seen, if the counts of step 1 allow.

### Not established

- The arithmetic of the mid-block stop above is untested. So is the area per
  transit: how well an area laid between braking sections matches the points
  on a real layout.
- The car detector's errors on the same scene across runs, under hands, on
  another day and on moving cars.
- Whether a run about every 1.5 s is affordable. Nothing was measured between a
  1 s and a 10 s wait, with trains running, or for longer than 5 minutes.
- Whether the box runs `model-2026-12-10b`, and what its own archive holds. The
  corpus copy was read.
- How far behind a train's tail a sensor still reads `occupied`.
- The tolerance for a platform stop. Section 3's 30 mm is a judgement.
- How often the unguarded cases happen. The tracker was searched by keyword and
  holds only what was filed.
- Appendix A did not reach the iTrain or TrainController manuals, the current
  German rule book, or the UK rule book.
- The figures in section 1 marked "computed for this note" came from scripts
  that are not kept in any repository.

## 1. The car detector: what it gives, and what control would need to use it

Read on 2026-12-10 from the sibling repositories at these commits: `detector` 9bded73,
`occupancy-service` addeaef, `occupancy` 53d95fe, `r49` d02b96f, `classifier` 64e29d4,
`.github` 72567f4, `control` 9009e208. Issues and releases were read through `gh`.

Two things carry the word "detector". In this note:

- "the car detector" or "L0" is `rails49/detector`: the network that finds every car in a
  camera frame, and the list of boxes it gives per frame.
- "sensor reading" is what control's glossary calls a Detector's report: `occupied`, `clear`
  or `unknown` for one sensor, a point near a block end (`control/GLOSSARY.md:670-682`).

Each claim is tagged **[fact]** (read off the source named) or **[inference]** (my reading,
or a figure computed for this note). Figures marked "computed for this note" come from two
read-only scripts over r49's corpus and the released model's own predictions file. The
method is in [Computed figures](#computed-figures) at the end.

### 1.1 What L0 holds and when

#### Fields

- **[fact]** L0 is one list per frame: one detection per box the model scores above the
  confidence threshold, after duplicate boxes are dropped (`detector/SPEC.md:73`).
- **[fact]** Each detection has `centre {x, y}`, `length`, `width`, `angle`, `class` and
  `confidence`. `length` is the long axis. `width` is the model's own prediction, not the
  car width. `angle` is the long axis's direction in radians. `confidence` is 0 to 1
  (`detector/SPEC.md:75-79`, `occupancy-service/LIVE.md` § L0).
- **[fact]** The only class is `stock` (`detector/SPEC.md:127`; the release notes of
  `model-2026-12-10b` train one class). LIVE.md's example shows `"class": "passenger"`, which
  no released model gives.
- **[fact]** A centre may lie outside the frame (`occupancy-service/LIVE.md` § L0).
- **[fact]** An empty list means the car detector ran and found nothing. An absent `l0`
  means there is no L0: no detector, no archive, or no run since the archive was loaded or
  the camera came back (`occupancy-service/LIVE.md` § L0).
- **[fact]** The MQTT message is the `l0` object of `latest` without `frame_id`:
  `captured_at` and `detections` (`occupancy-service/README.md` § Profile files;
  `occupancy-service/src/occupancy_service/l0.py:209-214`). `captured_at` is when the frame
  reached the service, so the camera's own delay is not in it (`occupancy-service/LIVE.md`
  § The JSON part).

#### Coordinate frame

- **[fact]** Positions and sizes are in reference pixels: the pixels of the archive's
  `images[0]`. The car detector finds a car in frame pixels. The service then moves the
  centre through the inverse of the newest alignment and the angle through its local linear
  part. Length and width are kept. With no alignment, frame pixels are taken as reference
  pixels (`occupancy-service/LIVE.md` § L0; `occupancy-service/README.md` § L0;
  `l0.py:141-143`).
- **[fact]** Sensors and tracks of the archive are in the same pixels, so a detection and a
  sensor compare directly (`occupancy-service/LIVE.md` § L0; `r49/FORMAT.md` § The manifest).

#### What is absent

- **[fact]** No identity. A detection has no id, and nothing links a box in one run to a box
  in the next (`detector/SPEC.md:73-79`; `l0.py:29-48`). No code in `detector`,
  `occupancy-service` or `occupancy` tracks boxes between frames or groups boxes into trains.
- **[fact]** No locomotive or car type. The vocabulary has `stock.loco.*`, `stock.passenger`
  and `stock.freight`, but no subtype is labeled and `detector.classes` is `["stock"]`
  (`r49/FORMAT.md` § The vocabulary; `occupancy/SPEC.md:437`; `detector/SPEC.md:127`).
- **[fact]** No direction of travel and no front. `angle` is an axis, not a heading with a
  sign: occupancy's matcher compares angles undirected because "a car has no front"
  (`occupancy/ui/src/diagnostics.ts:162`).
- **[inference]** No speed. Speed would need two runs and a match of boxes between them,
  which nothing does.
- **[fact]** No track, block or millimetre field. "No millimetre field is stored"
  (`occupancy/SPEC.md` § Output encoding).

#### How often and how late

- **[fact]** The car detector runs on its own thread: it takes the newest frame, runs, and
  waits `detect_every` seconds, 10 by default (`occupancy-service/README.md` § L0;
  `l1.py:114`; `capture.py:78-91`). The wait starts after the run ends, so the period is
  `detect_every` plus one run time.
- **[fact]** `timings` in `GET /live/latest` reports `detect_ms` (the newest run),
  `l0_rate_fps` (runs per second) and `l0_age_ms` (age of the newest L0)
  (`occupancy-service/LIVE.md` § Timings).
- **[inference]** At the default interval `l0_rate_fps` reads 0. The rate is counted over a
  10 s window and needs two runs in it (`l0.py:21`, `capture.py:106-109`), and runs are
  about 11 s apart.
- **[fact]** `l0_limit` (5 s) applies only to folding L0 into sensor readings
  (`combine_l0`). `latest` serves the newest L0 however old (`occupancy-service/README.md`
  § L0).
- **[fact]** MQTT: a profile with an `l0_topic` publishes one message per run, not
  retained, QoS 0. L0 does not repeat and does not go out on a connect. Only the `occupancy`
  profile has an `l0_topic`, `occupancy/<archive id>/l0`; the `control` profile has none
  (`occupancy-service/README.md` § Profile files and § The shipped profiles;
  `src/occupancy_service/profiles/*.toml`; `tests/test_profile.py:60`;
  `tests/test_sender.py:125`). An L0 that arrives while the broker connection is down is
  never sent (`publisher.py:220-234`).
- **[fact]** The box's compose file runs both profiles and passes
  `--detect-every=${OCCUPANCY_DETECT_EVERY:-10}` (`occupancy-service/compose.yaml`).
  rails49/control#1598 says "the detector's boxes do not reach the bus"; the service's README
  and code say they do, on the service's own topic.

#### Measured run time on the box's hardware

All figures are from one machine: a 2018 Mac mini, Intel i7-8700B, UHD 630, camera at
3840 × 2160, 30 sensors.

- **[fact]** rails49/occupancy-service#13, comment of 2026-12-07. Model `n16-seed1`
  (YOLO26n-OBB, DPT 16, two 2048 tiles per frame), 3 minutes per setting, cars standing,
  track power on:

  | Setting | Frame rate | Service delay: mean, spread, longest | One run | Mean temperature |
  | :--- | ---: | :--- | ---: | ---: |
  | Off | 9.5 fps | 131, 51, 185 ms | | 91 °C |
  | FP32, OpenVINO CPU, wait 10 s | 9.7 fps | 129, 67, 248 ms | ~970 ms | 91 °C |
  | FP32, OpenVINO CPU, wait 1 s | 8.6 fps | 140, 124, 255 ms | ~1000 ms | 97 °C |
  | FP32, OpenVINO GPU, wait 10 s | 9.2 fps | 135, 53, 601 ms | ~1040 ms | 91 °C |
  | INT8, OpenVINO CPU, wait 10 s | 9.5 fps | 131, 61, 250 ms | ~740 ms | 92 °C |

- **[fact]** With a 1 s wait the car detector ran about 0.45 times a second, one run about
  every 2.2 s. One run over the whole view takes about 1 s on the CPU, so about 1 run a
  second is the ceiling there (rails49/occupancy-service#13; rails49/detector#57, comment of
  2026-12-09).
- **[fact]** The package reached 100 °C in every setting, the car detector off included, and
  the clock dropped to about 1.7 GHz at times (rails49/occupancy-service#13).
- **[fact]** INT8 found no cars on live frames at the 0.25 threshold, where FP32 found 26 to
  27. On the GPU a run is no faster and the classifier waits behind it
  (rails49/occupancy-service#13).
- **[fact]** A second run at a 10 s wait on 2026-12-09, 5 minutes: 9.3 fps, mean service
  delay 132 ms, longest 546 ms (rails49/detector#57, comment of 2026-12-09).
- **[fact]** The camera's own delay on this machine, measured 2026-12-02: mean 112 ms,
  longest 188 ms
  (`occupancy-service/docs/hardware/obsbot-meet-2-…-i7-8700b-….md` § Camera delay).
- **[fact]** Not measured: intervals between 1 s and 10 s, a run only at start, cropped
  areas, fewer CPU threads, 15-minute runs (rails49/occupancy-service#13 § Not run;
  rails49/detector#57). The research notes `detector/docs/research/compute-hardware.md` and
  `static-scene-compute.md` state that nothing in them was measured on a device.
- **[inference]** The released models are the same network at the same DPT and canvas as
  `n16-seed1` (release notes of `model-2026-12-10b`: "YOLO26n-OBB at DPT 16 … canvas 2048"),
  so the run time above should hold for them. `detect_ms` on the box gives the current figure.

#### A run about every 1.5 s: what the sources say

The maintainer's statement: the car detector runs every 10 s today; earlier tests suggested
one run about every 1.5 s would not change the box's performance much; not verified.

- **[fact]** The nearest measured setting is a 1 s wait, which gave one run about every
  2.2 s. Against the car detector off, over 3 minutes with cars standing: mean service delay
  140 ms against 131 ms; frame rate 8.6 fps against 9.5 fps; spread of the service delay
  124 ms against 51 ms; longest 255 ms against 185 ms; mean temperature 97 °C against 91 °C
  (rails49/occupancy-service#13).
- **[fact]** The longest service delay with a 10 s wait was about 250 ms in one run and
  546 ms in another. The issue's own reading: "the interval sets how often the classifier
  slows, not how much" (rails49/occupancy-service#13; rails49/detector#57).
- **[inference]** The sources support the statement for the mean delay of sensor readings:
  it moved by 9 ms. They also show costs: about a tenth fewer frames scored, a spread more
  than twice as wide, and 6 °C more on a processor that already reaches 100 °C and slows its
  clock. Each classifier frame that overlaps a run is late by up to the longest figure, and
  at a short interval that is a larger share of frames.
- **[inference]** "About every 1.5 s" can mean two settings. `--detect-every 1.5` gives one
  run about every 2.5 s, a lighter load than the measured 1 s wait. A period of 1.5 s needs
  a wait of about 0.5 s, a heavier load than anything measured: the car detector would be
  running about two thirds of the time. No source measures either. Nothing was measured with
  trains running, or for longer than 5 minutes.
- **[fact]** What limits a shorter interval: one run takes about 1 s on this CPU, the GPU is
  no help, and INT8 does not find cars at its threshold (rails49/occupancy-service#13;
  rails49/detector#58 is referenced there).
- **[fact]** The car detector runs on the CPU, the classifier on the iGPU, and frame decoding
  on the CPU (rails49/occupancy-service#13 § Why). **[inference]** That shared CPU is the
  path by which a run delays sensor readings; each run also decodes its own 4K frame
  (`l0.py:131`).

#### When L0 stops or goes stale

- **[fact]** With no DPT, or a frame not at `camera.resolution`, there is no run
  (`occupancy-service/README.md` § L0; `l0.py:128-133`).
- **[fact]** A reload of the archive and a camera loss drop the newest L0, and a run in
  progress then keeps none (`occupancy-service/README.md` § L0; `l1.py:611-612`,
  `l1.py:910-914`). A reload happens on each save of the manifest and each time the loaded
  railroad's name or stamp changes (`occupancy-service/README.md` § Run and § HTTP).
- **[fact]** A car detector that raises or hangs after a good load stays `ok` in `latest`.
  Its L0 goes stale, `l0_age_ms` grows, and the log says why (`occupancy-service/README.md`
  § L0). On MQTT nothing arrives, with no message that says so.
- **[fact]** A model that does not load: `latest` says `detector: failed`, and sensor
  readings go on from the classifier (`occupancy-service/README.md` § Run).
- **[fact]** The connection has no last will. A service that dies or hangs stops sending
  (`occupancy-service/README.md` § When the service dies or hangs).
- **[inference]** Camera drift does not stop L0. While the drift check refuses, every sensor
  reads `unknown` with the reason `drift`, but the L0 loop still runs and each new L0 is
  still published; nothing in `_send_l0` or `_view` looks at drift (`publisher.py:220-234`,
  `l1.py:907-955`). With a failed fit there is no alignment, so frame pixels are passed on
  as reference pixels (`l1.py:366-370`, `l1.py:762-765`); with a fit past the tolerance its
  alignment is still used (`drift.py:371-379`). An L0 message carries no field that says the camera has moved.
  A consumer learns it from the sensor readings' `reason`, or from `drift` in `latest`.

#### Across a pause and a resume

- **[fact]** With `--power-topic`, the service pauses while the newest message on
  `tc49/layout/state/power` reads `off`. `on`, `draining`, an unreadable message and a lost
  connection resume it. While paused, no frame is decoded, scored, given to the car detector
  or checked for drift. The box's compose file sets the flag
  (`occupancy-service/README.md` § Track power and § Box; `compose.yaml`;
  `tests/test_power.py:67`).
- **[fact]** While paused, the profiles keep repeating, and each sensor reads `unknown` with
  the reason `track power off` (`occupancy-service/README.md` § Track power).
- **[inference]** What an L0 consumer sees, from the code:
  - No message on the `l0` topic for the whole pause. L0 does not repeat, so the topic gives
    no sign of whether the service is paused, stopped or broken.
  - A run in progress when the pause starts finishes, and its L0 is published, up to about
    1 s into the pause. Its frame is from before the pause (`l0.py:125-148`: a pause does not
    count as a clear).
  - The pause does not drop the newest L0 (`l1.py:570-583` clears the scored result only). So
    `latest` keeps serving the L0 from before the pause, with `l0_age_ms` growing. A train
    moved by hand while the power is off is not in it.
  - After a resume the first run starts on the first frame the loop sees once its wait since
    the last run has ended (`capture.py:78-91`). The first message comes about one run time
    after that: about 1 s after the resume if the pause outlasted the wait, and up to
    `detect_every` plus about 1 s if it did not.
- **[inference]** This is the likely reason a read of the box's broker shows sensor readings
  once a second and nothing on `occupancy/+/l0`: with track power off both hold. The sensor
  readings of such a read would say `unknown`, `track power off`. Other states that give the
  same silence on the topic: an image with no car detector model, a model that did not load,
  no DPT, a frame of the wrong size, a `detect_every` longer than the read, and an archive id
  the topic cannot carry (`occupancy-service/README.md` § L0, § Profile files).

### 1.2 How wrong it is, and in which way

#### Miss and phantom counts

- **[fact]** `model-2026-12-10b`, the newest model tag, on the 9 held-out images, 296 cars,
  FP32 (release notes; `gh release view model-2026-12-10b -R rails49/detector`):

  | Threshold | Missed | Phantoms |
  | ---: | ---: | ---: |
  | 0.25 (the model's) | 6 | 23 |
  | 0.10 | 4 | 36 |

  A car is missed when no box contains the midpoint of its span. A phantom is a box that
  contains no car's midpoint; the count includes fragments on cars already found.
- **[fact]** Per archive at 0.25: 1 of 39, 1 of 69, 2 of 69 and 2 of 119 cars missed; 5, 8, 3
  and 7 phantoms. The last archive is 3840 × 2160, the size of the box's camera, and its
  images are captures from the box (release notes; `r49` commits 08b4031 and d02b96f).
- **[fact]** The previous tag, `model-2026-12-10`, missed 13 and gave 23 phantoms on the same
  images (release notes).
- **[fact]** The held-out images come from the same capture sessions as the training images:
  one layout, two cameras. "These figures do not predict accuracy on another day or layout"
  (release notes). The threshold 0.25 is a placeholder (`detector/SPEC.md:126`).
- **[fact]** `detector/SPEC.md` § Accuracy states the aim (above 99.9 %) and that no held-out
  evaluation supports it yet. `detector/docs/research/yolo-detection-accuracy.md` holds no
  measurement of this model; its figures are from the literature and from an early tracer
  model. `occupancy/docs/findings/*.json` are format examples (`example-a`, `IMG_0001.jpg`),
  not measurements.
- **[fact]** Accuracy per sensor on the box's frames, across settings, is not measured:
  rails49/detector#107 is open and blocked.

#### What kinds of miss and phantom

Computed for this note from the released model's predictions on the 9 held-out images. The
counts reproduce the release's: 296 cars, 6 missed, 23 phantoms.

- **[inference]** Misses. 4 of the 6 missed cars are long (117 to 141 mm, 13 to 16 gauges)
  and 2 are short (18 and 39 mm). For 4 of the 6 a box below the threshold (0.06 to 0.19)
  sits on the midpoint. None is at the frame edge; the nearest is 201 px in. 3 of the 6 have no box over
  any part of them; the other 3 are partly covered by a box that does not reach the midpoint.
- **[inference]** Phantoms. 19 of the 23 have their centre on a labeled car: a second,
  shorter box on a car (18 to 67 mm long on cars of 63 to 159 mm), many at confidence above
  0.8. 4 are on no labeled car; one of those is a 121 mm box beside a missed 121 mm car in
  the same image, which is one car found in the wrong place and counted as a miss and a
  phantom. 2 of the 4 lie within one gauge of a traced track.
- **[inference]** Coverage by length. Drawn at car width, the boxes leave 3.8 % of the
  labeled car length uncovered (1059 of 28 153 mm). With the service's 2-gauge margin at each
  box end it is 2.0 %. 2.6 % of all box length lies on no labeled car.
- **[inference]** 3 boxes hold the midpoints of two cars each: two cars reported as one box.
- **[fact]** No source measures hands or arms over the layout, tools, or scenery changes.
  `yolo-detection-accuracy.md` § 6 names hands as a likely phantom source and asks for
  negative frames; that is argued, not measured. occupancy's SPEC keeps off-track boxes in L0
  because one "may be a false positive, a derailment, a hand over the layout, or a car on
  unlabeled track" (`occupancy/SPEC.md` § Output encoding).
- **[fact]** A car on track the camera cannot see has no label and no detection: tunnels,
  under bridges (`r49/FORMAT.md` § Car label; `occupancy/SPEC.md:61`). A car seen in two
  pieces is two labels, so two boxes.
- **[fact]** A car cut by the frame edge is trained on as a clipped box, not dropped
  (`detector/SPEC.md:158`). No figure for misses at the edge exists.

#### Errors across consecutive frames

- **[fact]** No measurement exists. Each held-out image is a placement of its own (computed:
  `r49.placements` puts the 9 held-out images in 9 placements), so the held-out figures say
  nothing about the same scene seen twice.
- **[fact]** The research notes argue that a miss on a standing car repeats on every frame
  ("hysteresis does nothing against correlated misses", `yolo-detection-accuracy.md` § 6.4,
  tagged as inference there; "misses on parked stock repeat frame to frame",
  `static-scene-compute.md:30`, with no source given). occupancy's SPEC says the same of a
  total miss: "No single-model scheme makes it detectable" (`occupancy/SPEC.md` § Confidence).
- **[inference]** A consumer should assume a miss or a phantom on a standing car can last
  for as long as the car stands, and that errors on a moving car change from run to run.
  Neither is measured.

#### Position error of a box

Computed for this note, over the 290 held-out cars a box was matched to, against the
hand-drawn spans. The spans carry their own drawing error. Millimetres are through each
archive's DPT (0.45 or 0.51 mm per pixel).

| Quantity | Median | 90th pct | 95th pct | Largest |
| :--- | ---: | ---: | ---: | ---: |
| Centre, along the car | 1.5 mm (3 px) | 5.1 mm | 10.8 mm | 35 mm |
| Centre, across the car | 1.0 mm (2 px) | 3.5 mm | 5.3 mm | 8.9 mm |
| Each end, along the car | 2.0 mm (4 px) | 6.2 mm | 9.6 mm | 68 mm |
| Length | 2.7 mm (6 px) | 10.7 mm | 24.5 mm | 78 mm |
| Angle | 0.8° | 2.3° | 2.7° | 8.4° |

- **[inference]** Most boxes place a car's ends within a few millimetres. A few are far off:
  11 of 290 matched boxes have a length wrong by more than 30 % of the car. The tail is the
  fragment case above.
- **[inference]** The predicted width is the trained car width (median ratio 1.01), so it
  carries no information about the car.
- **[fact]** occupancy's editor calls a matched box whose shape disagrees with its label a
  pose-off. Its thresholds are for showing findings to a person: "no published figure
  depends on it" (`occupancy/ui/src/diagnostics.ts:113-139`). No pose-off count is published
  for any model.

#### The classifier's figures, for comparison

- **[fact]** `model-2026-12-10` of rails49/classifier on the same 9 held-out images, counted
  per position along labeled track: false clear 0.06 % (2 of 3236 occupied positions), false
  occupied 1.32 % (184 of 13 889). At a car's end: false clear 0.17 % (1 of 602), false
  occupied 45.65 % (21 of 46). Its notes say the corpus has too few train ends to confirm
  0.1 % false clear (release notes; `gh release view model-2026-12-10 -R rails49/classifier`).
- **[inference]** The two sets of figures use different units: the classifier per position
  on a track, the car detector per car. The nearest like-for-like figure is the coverage
  above: 3.8 % of car length uncovered by a box at car width, 2.0 % with the margin, against
  the classifier's 0.06 % false clear per occupied position. That fits the maintainer's
  description: more misses than the classifier.
- **[fact]** The classifier runs about 9 to 12 times a second on the box
  (rails49/occupancy-service#13; the hardware sheet § Running service), against one car
  detector run per 11 s.
- **[fact]** The classifier reads `occupied` once a car is within about 2 gauges of a point,
  18 mm in N (rails49/.github#90 § Problem Statement). Measured: its figure for a train's
  head is 20.8 mm beyond a ruler's, and that difference varied by at most 1.2 mm over 16
  stops (rails49/occupancy-service#132, closing comment).

### 1.3 From pixels to the railroad

#### Which track a detection lies on

- **[fact]** `rails49-r49` ships `nearest_on_track(tracks, at)`. It gives the index of the
  nearest track, the point on it, the track's heading there and the distance in pixels
  (`r49/packages/r49-py/src/r49/curve.py:29-38`, `:76`; `r49/FORMAT.md` § Node). It also
  ships `segment`, `point_at`, `heading_at`, `wrap_angle` and `calibration_fit`
  (`r49/packages/r49-py/src/r49/__init__.py`). The TypeScript package has the same set.
- **[fact]** The package has no function for the distance along a track. The service's
  `row.py` computes it privately, for `POST /live/row` (`occupancy-service/src/occupancy_service/row.py:98-128`).
- **[fact]** A track is a line along the middle of the rails. It has no id and no name;
  "Nothing refers to a single track." Tracks do not branch: "a turnout or a crossing is not
  traced" (`r49/FORMAT.md` § Track).
- **[inference]** A box can be put on a track by distance and by angle: its centre near the
  line and its long axis along the heading there. Car width is 2.09 gauges
  (`detector/SPEC.md:69`), and the centre's error across the car is about 1 mm, so parallel
  tracks can be told apart where they are traced. Nothing does this today; occupancy's SPEC
  mentions a spline association it rejected for L1 (`occupancy/SPEC.md` § Output encoding).
- **[fact]** The archive holds the data: `layout.tracks` and `layout.sensors`
  (`r49/FORMAT.md` § The manifest). The service holds the archive. control does nothing with
  archives, though on a box the archive's folder is inside control's store
  (`occupancy-service/docs/adr/0001-…md` decisions 2 and 3; `occupancy-service/README.md`
  § Box).

#### Which block that is

- **[fact]** For control each sensor id is `<block>.<end>` (`occupancy-service/README.md`
  § The shipped profiles; `control/docs/SENSORS.md` § Naming). A person gives the sensor that
  id in the archive (`occupancy/SPEC.md` § Output encoding). A sensor farther than 0.3 gauge
  from every track reads `no track` (`occupancy-service/README.md` § L1).
- **[fact]** A block's length is the distance between its two sensor points, and each sensor
  sits at least the end's stopping distance, plus a margin, in from where the block ends
  (`control/GLOSSARY.md:13-16`; `control/docs/store/DRAWING.md:458-462`). So a block is
  longer than the stretch between its sensors, and the archive does not say where it ends.
- **[inference]** Computed for this note on the corpus's archive of the box's layout (id
  `0S14Woq2FJw`, 3840 × 2160, 16 tracks, 30 sensors, 15 blocks). It is the corpus copy; the
  box's own archive was not read.
  - Every sensor is within 2 px of a traced track.
  - For 12 of the 15 blocks both sensors lie on one traced track with no other sensor
    between them. There, "between `X.A` and `X.B` on that track" names block X.
  - For 3 blocks the two sensors lie on two different traced tracks. The rule does not work
    for them without a join the archive does not hold.
  - A traced track often carries several blocks one after the other (up to 5 sensors on one
    track), so a trace runs through the track between blocks as well.
  - Of 21.4 m of traced track, 6.4 m (30 %) lies between the two sensors of one block on one
    track. The other 70 % is track between a sensor and its block's end, track between
    blocks, the three blocks above, and 4 short tracks (249 to 315 mm) with no sensor.
- **[inference]** What is left over, for any archive:
  - Track between a block's sensor and the block's end. It belongs to the block, but the
    archive does not mark the end.
  - Turnouts and crossings. The format does not trace them. A trace that runs on through a
    turnout covers one leg only.
  - Track between blocks: control's transits. control holds no length for one and no shape
    ("Connection length is likewise absent", `control/docs/store/LAYOUT.md:149`).
  - Traced track with no sensor, and track nobody traced. A box there is "a car on unlabeled
    track" in occupancy's words.
  - Track the camera cannot see.
- **[fact]** control's drawing holds no positions on the real layout. A symbol's `at`, `rot`
  and `flip` place it on a schematic, "Derivation ignores them", and "Geometry never
  determines topology" (`control/docs/adr/0018-the-drawing-carries-its-own-geometry.md`).
  The layout document holds each block's `length` and `stopping`, and no turnout shape or
  position (`control/docs/store/LAYOUT.md:129-150`).

#### How far along the block, in millimetres

- **[fact]** DPT is image pixels per track gauge on the reference plane. It is one number
  per archive, not stored, computed from the reference points by one fit: a scale, weighted
  towards long baselines. Pixels per millimetre are DPT ÷ the gauge (8.97 mm in N)
  (`r49/FORMAT.md` § The calibration fit and § Scales and gauge; LIVE.md § `POST <base>/row`).
- **[fact]** A length at height `z` under a camera at height `h` looks `h / (h − z)` larger.
  The fit removes that for reference points when the camera height is given, and reports DPT
  on the reference plane only (`r49/FORMAT.md` § DPT).
- **[fact]** The residual is a cross-check in pixels, null with fewer than two pairs. With
  all points at one height it cannot see a wrong camera height (`r49/FORMAT.md` § Residual).
  The fit is not a homography: it models no tilt and no lens distortion.
- **[inference]** Computed for this note on archive `0S14Woq2FJw`: DPT 17.45, 0.514 mm per
  pixel, two pairs of reference points, residual 19.9 px on baselines of 3370 and 3733 px
  (about 0.6 %). The two pairs' scales, brought to layout zero, differ by 1.2 %. Its
  reference points sit at heights 0 and 80 mm under a camera at 1400 mm, and the raw scale
  at 80 mm is 6 % larger than at 0. So one DPT holds to about 1 % on the reference plane, and
  is up to 6 % off for track on the other level. Over a 1000 mm block that is 10 to 60 mm.
- **[inference]** A box is drawn around what the camera sees of the car, roof included. Away
  from the point under the camera the roof is shifted outwards by its height over the camera
  height: about 2 % of the distance from that point for a 29 mm tall N car under a camera at
  1400 mm, so up to about 20 mm at 1 m. The research note names the same effect
  (`yolo-detection-accuracy.md` § 4, Option 3).
- **[fact]** One check of DPT against a ruler exists, at one spot and over short distances:
  the row figure and a steel ruler agreed within 1.2 mm on 16 stops of 29 to 105 mm
  (rails49/occupancy-service#132 and #133).
- **[fact]** What control holds: each block's `length` in mm between its two sensor points,
  "measured with care" because the speed curves use it, and a `stopping` distance of 0 to
  1000 mm per block end (`control/docs/store/DRAWING.md` § Stopping distance;
  rails49/.github#90, user stories 16 to 18). The person measures them with the ruler of
  occupancy's editor, through the same DPT, and copies them to control by hand
  (`occupancy/SPEC.md` § The ruler).
- **[inference]** So a position "x mm from sensor `X.A` towards `X.B`" can be computed from
  a box end, the track through both sensors and DPT, and it is in the same scale as control's
  block length. Its error is the sum of the box's end error (median 2 mm, 95th percentile
  10 mm, rare cases to 68 mm), the scale error above, the roof shift, and how far the train
  moved since the frame.
- **[fact]** control holds each locomotive's speed curve in scale km/h, and `layout` works
  in mm/s (`control/docs/adr/0099-the-speed-table-lives-in-control.md`). The railroad's
  `clear` and `caution` default to 60 and 30 km/h (rails49/.github#90, user story 14).
  **[inference]** In N those are 104 and 52 mm/s.

#### Which cars are one train, and its length

- **[fact]** A train is not stored in an archive. In labels, cars whose span ends coincide
  exactly form one (`r49/FORMAT.md` § Car label). occupancy's SPEC says coupling is
  "derivable from L0 as two box endpoints coinciding" and builds nothing for it
  (`occupancy/SPEC.md:439`).
- **[inference]** Computed for this note on the held-out images:
  - For 219 coupled pairs with a box each, the gap between the two boxes' facing ends has a
    median of −0.7 mm; 200 are within 5 mm and 212 within 10 mm. The extremes are a 30 mm
    overlap and a 51 mm gap.
  - End distance alone does not separate trains: 21 of 296 cars have an end within 10 mm of a
    car of another train, for example on the next track. Grouping needs the track as well.
  - Of 46 labeled trains of two or more cars, 39 have every car found by a box of its own.
    For those, the summed box lengths differ from the labeled length by a median of 2 % and
    at most 25 % (−60 to +65 mm).
  - A missed car in the middle splits a train in two. A fragment adds a box. Both change a
    count of cars.
- **[fact]** control derives a train's length from its roster: the sum of its cars, never
  authored on the train (`control/docs/store/LAYOUT.md:481-492`). rails49/control#1598 says
  these lengths "are hard to keep right and are often wrong".
- **[fact]** Nothing says which roster train a group of boxes is (rails49/control#1598
  § Open). L0 has no identity and no locomotive class.

#### The link between an archive and a control railroad

- **[fact]** What exists:
  - The archive's name. The service is started with `--archive=/archives/{railroad}.r49`
    and fills `{railroad}` from `name` on `tc49/layout/state/railroad`, which the `control`
    profile names. A new name or stamp opens that railroad's archive
    (`occupancy-service/README.md` § Run, § The shipped profiles;
    `occupancy-service/docs/adr/0001-…md` decision 4).
  - Sensor ids, `<block>.<end>`, typed by a person. Nothing checks them against the drawing
    on the service's side. On control's side a reading for a block end not on the drawing is
    settled and never listed, and a drawing's block end with no reading is listed as
    `no report since start` (`control/docs/SENSORS.md` § Naming).
  - Lengths copied by hand from the editor's ruler to the drawing.
- **[inference]** What is missing:
  - Any id on a track, and any statement of which block, transit or turnout a stretch of
    track is.
  - Where a block ends beyond its sensor, and where a turnout's clearance point lies.
  - The join between two traces that are one piece of railroad.
  - A map from pixels to layout millimetres other than one scale.
  - Any reader of the archive in control, and any row on the bus that carries geometry.

### 1.4 What sits between the service and control today

- **[fact]** The `control` profile publishes each sensor on `tc49/layout/sensor` as
  `{"addr": "<sensor id>", "occupancy": "occupied" | "clear" | "unknown", "reason": …}`,
  every sensor on each connect, each change at once, and every sensor again every 0.9 s. It
  has no `l0_topic` (`occupancy-service/README.md` § The shipped profiles and § MQTT;
  `profiles/control.toml`). Its contract is rails49/control#1147.
- **[fact]** control's row: `tc49/layout/sensor`, an event, not retained, from any publisher,
  "what one sensor reads, from whatever watches it, at least once a second"
  (`control/docs/BUS.md:344`, `:638-661`; rails49/control#1147).
- **[fact]** What control asks of a publisher (`control/docs/BUS.md:638-661`;
  `control/docs/SENSORS.md` § Which detectors fit):
  - each sensor at least once a second, changed or not, and at once on a change;
  - each change as soon as it is seen, with no filter in time;
  - from a train's nose reaching the point until its tail has left it, no `clear` that lasts
    as long as the clear hold;
  - `unknown` when it cannot say, with an optional `reason` nothing acts on;
  - one publisher per sensor. Nothing enforces it, and `layout` does not know the sender.
- **[fact]** How `layout` settles a reading (`control/docs/layout/README.md` § Sensors;
  `control/docs/adr/0098-…md`):
  - Slowing or stopping a train acts on the first report.
  - Ending a move, disputing a block and listing a sensor wait until `occupied` or `unknown`
    has stood for the confirm time, 0.3 s unless changed.
  - Releasing track, and giving a stopped train its speed back, wait until `clear` has stood
    for the clear hold, 1 s unless changed.
  - A sensor with no report for the sensor silence, 3 s unless changed, is listed on
    `tc49/layout/state/unknown_sensors`, and the dispatcher grants nothing into, out of or
    through its block (`control/docs/BUS.md:662-680`, `:1186-1200`).
  - The settled level goes out on `tc49/layout/state/settled/sensor/<block>.<end>`
    (`control/docs/BUS.md:728-740`).
- **[fact]** There is no row for L0. `control/docs/BUS.md` lists 87 topic rows, all under
  `tc49/`. Neither `docs/BUS.md` nor `src/tc49/lib/inventory.py` names `occupancy/…` or a
  detection. A search of control's source and docs for L0 and "car detector" finds nothing.
  control consumes no car detections.
- **[fact]** The service can fold L0 into sensor readings itself with `--combine-l0`, off by
  default and off on the box. A box counts for a sensor when the sensor's point lies inside
  it, at car width and 2 gauges longer at both ends, and only while the L0 is at most
  `l0_limit` (5 s) old (`occupancy-service/README.md` § L0; rails49/occupancy-service#143).
- **[inference]** With the box's 10 s wait, folding would break control's rule on `clear`. An
  `occupied` that only the car detector gives lasts until its L0 is 5 s old, then reads
  `clear` until the next run, about 6 s later. That `clear` outlasts the clear hold with the
  car still there. LIVE.md states the timing: such an `occupied` "comes at the detector's
  rate" (`occupancy-service/LIVE.md` § Timings).
- **[fact]** A position measurement exists today: `POST /live/row`. It scores a row of points
  along the track past one sensor, away from another sensor on the same track, on the newest
  frame, with the classifier. `step_mm` is 0.5 to 100 and `length_mm` up to 1000. L0 is not
  combined. It answers 409 while the sensor is `unknown` or the service is paused. It
  publishes nothing (`occupancy-service/LIVE.md` § `POST <base>/row`;
  `occupancy-service/README.md` § Scoring a row).
- **[fact]** Its one caller is control's stop test, `control/src/tc49/stop_test`: a program a
  maintainer runs, not an app. After each stop it asks for a row at 2 mm steps over 150 mm
  and takes the furthest point that reads `occupied` (`stop_test/__init__.py`;
  `stop_test/occupancy.py:11-16`; `control/docs/ARCHITECTURE.md:79-80`). The trigger is the
  program, once per stop, over HTTP; nothing asks for a row while trains run.
- **[fact]** Its measured error: the figure less 21 mm is the head's position, within 1.2 mm
  of a ruler on 16 stops (rails49/occupancy-service#132). **[inference]** That is finer than
  a box's end (median 2 mm, rare cases to 68 mm), on one named track, on demand, and it
  inherits the classifier's false-occupied rate at car ends.
- **[fact]** `layout` also times each pass of a one-locomotive train between a block's two
  sensors and publishes it on `tc49/layout/pass_timed`; both readings come through the same
  publisher, so its delay cancels (`control/docs/layout/README.md` § A pass timed).

### 1.5 Rules of the house that bind any use of L0 in control

- **[fact]** control speaks the bus language only. "No command station, station protocol or
  translator is named in its code, docs or ADRs" (`control/CLAUDE.md` § Apps;
  rails49/.github#83). Apps import `tc49.lib` and themselves, never each other.
- **[fact]** The bus is the interface. `docs/BUS.md` is a public contract that strangers
  implement, so a change to it is a change to an interface. "Any detector meets the same
  door through a republisher." control does not check the half it cannot see
  (`control/docs/adr/0058-…md`).
- **[fact]** The layout interface is `layout`, a core app that depends on no hardware. "Time
  and the detector watch are control's own" (`control/docs/adr/0043-…md`).
- **[fact]** control filters by what a reading would cause. A publisher filters nothing in
  time. A reading that only slows or stops a train is acted on at once; one that changes the
  lock table must stand. "No millimetre or millisecond target goes in code, a contract or an
  ADR"; those are figures of the publisher's hardware
  (`control/docs/adr/0098-…md`, decisions 1, 2 and 6).
- **[fact]** Broken hardware is reported, never worked around: no stand-in for an answer a
  device did not give, no queue, "no silence a reader mistakes for success"
  (`control/docs/adr/0050-…md`).
- **[fact]** The physical railroad decides. Simulation stays in the `simulator` app, "never
  a field, a topic or a branch in any other app" (`control/docs/adr/0030-…md`;
  `control/CLAUDE.md`). **[inference]** The simulator has no camera, so it would publish no
  L0, as it publishes no `pass_timed`.
- **[fact]** The occupancy rules of rails49/control#1165:
  - rule 1: a train enters and leaves the lock table only by a placement or a removal. "No
    sensor reading does either. Cars left behind are not a train";
  - rule 2: a sensor watches a point. `clear` says nothing about the block;
  - rules 4 and 5: the dispatcher's lock table is the one record of where trains are;
    `layout` keeps no record of block occupancy;
  - rule 13: a block's length is the distance between its sensors, and a train fits when it
    is no longer than that. The software cannot check where the sensors sit;
  - rules 14 and 15: a `clear` never contradicts a train; an `occupied` no train explains
    disputes the block;
  - rules 18 to 21: a route through, or a placement on, a block shorter than the train is
    refused. Exceptions are intended and not designed.
  Its list of limits names what is not guarded: a train lifted off or pushed without the UI
  being told, cars left between sensors.
- **[fact]** The organisation's operating rules: "Every report is believed. No plausibility
  check, no second detector, no retry." "Silence is observable. Every input the railroad
  depends on repeats at a known rate or carries a last will. The consumer times it." A
  failure takes out of use only what it names (`.github/docs/OPERATING.md` § Rules;
  `.github/docs/adr/0026-…md`). **[inference]** L0 on MQTT today does neither: it does not
  repeat, has no last will, and stops without a word during a pause.
- **[fact]** occupancy owes its consumers an output specification of its own; "SPEC.md fixes
  what L0 and L1 mean and says nothing about how either is served"
  (`.github/docs/adr/0006-…md:114-116`). MQTT is not in the service's live contract
  (`occupancy-service/LIVE.md` § Rules for every part).
- **[fact]** control does nothing with archives (`occupancy-service/docs/adr/0001-…md`
  decision 3).
- **[fact]** Nothing here is a safety interlock:
  - "The detector sometimes misses rolling stock and sometimes reports trains where there
    are none. It is not a safety interlock" (`detector/README.md:9-11`);
  - "nothing here may be presented as a safety interlock" (`detector/SPEC.md:113`);
  - "Nothing here is a safety interlock" (`occupancy-service/LIVE.md:7`);
  - "It reports what the models see, which is sometimes wrong"
    (`occupancy-service/README.md:3`);
  - "A total miss stays invisible" (`occupancy/SPEC.md` § Confidence).
- **[fact]** The existing issue for this question is rails49/control#1598, "Research: train
  position and length from the detector", open and blocked by rails49/detector#107.
  rails49/detector#57 says the rate "is looked at again when something reads positions or
  counts".

### What a consumer in control can and cannot count on

Rate and delay, on the box's hardware (a 2018 Mac mini, i7-8700B):

- At the 10 s wait the box runs today: one L0 about every 11 s. The frame behind a message
  is about 1.1 s old when the message goes out (one run of about 1 s plus a camera delay of
  about 0.11 s), and about 12 s old just before the next. In N at 30 km/h a train moves
  about 60 mm in 1.1 s and about 0.6 m in 12 s; at 60 km/h twice that
  (rails49/occupancy-service#13; the hardware sheet; arithmetic here).
- At one run about every 1.5 s, unverified: frames 1.1 to about 2.7 s old, so about 60 to
  140 mm of travel at 30 km/h. The nearest measurement is one run every 2.2 s, which cost
  about a tenth of the classifier's frame rate, doubled the spread of its delay and added
  6 °C. A 1.5 s period is beyond what was measured, and about 1 run a second is the ceiling
  (rails49/occupancy-service#13; rails49/detector#57).
- Either way a run can delay a sensor reading: longest service delay 250 to 546 ms with the
  car detector on, against 185 ms off (rails49/occupancy-service#13; rails49/detector#57).
- No L0 while track power is off, during a camera loss, after an archive reload until the
  next run, or with no DPT. The topic gives no sign of which. The L0 in `latest` from before
  a pause stays and ages (`occupancy-service/README.md` § L0 and § Track power; code as cited
  in section 1).
- A message is sent once, not retained, with no last will and no repeat
  (`occupancy-service/README.md` § Profile files).

Miss and phantom:

- About 2 % of cars missed and about 7 % of boxes that are not a car's main box, on held-out
  images from the training sessions: 6 of 296 cars, 23 phantoms among 310 boxes. Most
  phantoms are a second box on a car that is there; 4 of 23 are on no car. By length, 2 to
  4 % of car length has no box over it (release notes of `model-2026-12-10b`; computed here).
- No figure for another day, other stock, hands over the layout, or the same scene seen
  twice. Assume a miss on a standing car can repeat on every run (release notes;
  `detector/SPEC.md` § Accuracy; section 2).
- The classifier misses far less where it looks: 0.06 % false clear per occupied position
  (rails49/classifier release `model-2026-12-10`).

Position:

- A matched box's ends: median 2 mm, 95th percentile 10 mm, rare cases to 68 mm. Centre
  across the track: about 1 mm. Angle: under 3° for 95 % (computed here).
- Pixels to millimetres through one DPT: about 1 % on the reference plane, up to 6 % for
  track on another level, plus a roof shift of up to about 2 % of the distance from the point
  under the camera (computed here from the corpus archive; `r49/FORMAT.md` § DPT).
- For one named track on demand, `POST /live/row` gives a train's head within about 1 mm
  after a fixed 21 mm offset (rails49/occupancy-service#132).

Coverage and mapping:

- L0 has no identity, no train, no locomotive, no direction and no speed
  (`detector/SPEC.md:73-79`).
- A box maps to a block only between that block's two sensors on one traced track: 12 of 15
  blocks and 30 % of the traced track in the corpus archive of the box's layout. Track
  beyond a sensor, turnouts, crossings, track between blocks, untraced track and hidden
  track have no mapping today (`r49/FORMAT.md` § Track; computed here).
- control holds block lengths and stopping distances in millimetres and no positions; it
  reads no archive and has no bus row for L0 (`control/docs/store/LAYOUT.md:129-150`;
  `control/docs/BUS.md`).

### Computed figures

Three read-only scripts produced the figures marked "computed for this note". They are not
committed anywhere.

- Inputs: r49's `archives/` at d02b96f, read with `rails49-r49`; and
  `detector/detector/runs/n16-seed1-d02b96f/predictions.json`, the released model's boxes on
  the 9 held-out images. That file is on the training machine only (`detector/runs/` is
  ignored by git). Its boxes come from the trained weights in Torch at full precision, not
  from the service's ONNX runtime, so the box's own output may differ slightly.
- A box is matched to a car as the release does: the box contains the midpoint of the car's
  span. Where several do, the one with the highest confidence is taken. Threshold 0.25.
- End error is the distance, along the labeled span, between a box end and the span's end.
- Coverage samples each span every 2 px and tests each sample against every box, at the car
  width `DPT × 3000 / 1435`.
- Sensors are put on tracks with `nearest_on_track`; distance along a track is summed over
  the curve of `r49/FORMAT.md` § Node.
- Millimetres are pixels × gauge ÷ DPT, with DPT from `calibration_fit`.

## 2. What the car detector could add to the record of occupied track

The question: the car detector sees every car on visible track. What could that add to
control's record of which track is occupied, and what could it do when a person places a
train, including a train too long for its block?

Words. "The car detector" or "L0" is the network in `rails49/detector` and its list of boxes
per frame. "Sensor reading" is what arrives on `tc49/layout/sensor` for a `<block>.<end>`
today. GLOSSARY.md's entry Detector is whatever reports on sensors and is not used here for
the new source. A "run" is one pass of the car detector over one frame. A "stretch" is the
part of a block's track that the boxes of one run cover, in mm from the block's A sensor.
A "phantom" is a box on no car, as in the detector's release notes.

Read on 2026-12-10 from local checkouts, not pulled: `control` c6441f4a, `occupancy-service`
addeaef, `detector` 9bded73, `r49` d02b96f, `.github` 72567f4. Paths are relative to
`control/` unless a repository is named. Facts about L0 come from part 1 of this note and
the rule rows D1–D20 and L1–L20 from part 5; neither is derived again here. Each claim is
tagged **[fact]** (read in the source named) or **[inference]**.

### 2.1 What control cannot see today

- **[fact]** The lock table is the one record of where trains are. A train enters and
  leaves it only by a placement or a removal. A sensor watches a point near a block end,
  and `clear` says nothing about the block (#1165 rules 1, 2 and 4; docs/GOALS.md:183–185;
  GLOSSARY.md, Sensor).
- **[fact]** A block has two sensors and a connection has none (GLOSSARY.md, Sensor;
  #1165 § Wanted: "No sensor is at a connection").
- **[fact]** What is not observed is not guarded, and the consequences are accepted:
  "collisions, stranded trains, and deadlocks among the trains a failure strands"
  (.github docs/OPERATING.md:15–21, kind 4 at :44–47). docs/GOALS.md:485–545 lists the
  cases.

The cases where stock stands or moves on track and the lock table does not know:

| # | Case | On a real layout today | Seen in running |
| :--- | :--- | :--- | :--- |
| 1 | Cars left between a block's two sensors | A collision in the block | No issue found |
| 2 | Stock on points or on track between blocks | A collision or a derailment on the points | No issue found; derailments happen |
| 3 | A placed train longer than its block | A sideswipe or a collision on the points behind it | No overhang found; one wrong roster length (#1529) |
| 4 | A train lifted off | A standing railroad around a train that is not there | No issue found |
| 5 | A train pushed or driven to another place | A collision, unless it stands on a sensor | #1441, 2026-11-30 |
| 6 | A train whose position was lost | A standing train | #1529, 2026-12-03, in a test |
| 7 | A cancel of a train that has just started | The train runs to the next block | #1440, 2026-11-30 |
| 8 | Something in the block ahead, between its sensors | The train runs into it | #1490, 2026-12-02, on a sensor, in a test |
| 9 | Stock on track with no sensors | Nothing, or the person's word | Not applicable |

#### 1. Cars left between a block's two sensors

- **[fact]** Listed as not guarded (docs/GOALS.md:493). "Cars left behind are not a train"
  (#1165 rule 1; docs/GOALS.md:93–95).
- **[fact]** A block is released when its exit sensor has read `occupied` and then `clear`
  and the nose is in the next block (docs/GOALS.md:192–197). Both sensors of the block then
  read `clear`, whatever stands between them.
- **[inference]** On the layout: the block is free, the next train is granted into it at
  `caution` or `clear`, and runs into the cars. `layout` stops an arriving train only where
  the block's far sensor already reads `occupied` (L13, `layout/interface.py:3588–3609`).
- **[fact]** No issue records it. Cars that stand on a sensor are handled: the maintainer
  wrote that the railroad "already routes around cars that are in a block or under a
  sensor, but not officially placed there" (#1155, comment of 2026-12-09).

#### 2. Stock on points or on track between blocks

- **[inference]** A derailed car, a car that rolled, or stock set down on a connection is
  on no sensor. No train holds the transit, so the dispatcher grants it, and sets its
  points under the stock (D3, D16).
- **[fact]** Derailments happen: the maintainer leans over the layout "whenever a train
  derails or so" (#1155, comment of 2026-12-07). In #1490 a locomotive pushed an
  obstruction "two tracks over into a standing train" and derailed.
- **[fact]** The command station's journal has overload lines on 2026-12-02, 12-03, 12-07
  and 12-08. Nobody read the recorder's file in time, so their cause is not known (#1426,
  comment of 2026-12-09). No issue records a train sent into stock that stood on points.

#### 3. A placed train longer than its block

- **[fact]** A placement is judged on two things: the block exists and is free of every
  claim. "Its length is no part of it" (`dispatcher/dispatch.py:1348–1358`, #1597). It is
  accepted at any power (`dispatch.py:1251–1330`).
- **[fact]** A placed train occupies its block and nothing else (`placing`,
  `dispatcher/table.py:931–969`). #1287 kept the length check for this reason: "a placed
  train holds only its block, so a tail over points would be unprotected". #1597 removed
  the check and added nothing for the tail. A restart keeps a train in its block whatever
  its length (#1597).
- **[fact]** A placed train explains both sensors of its block (docs/GOALS.md:448–450).
- **[inference]** What the sensors show of an overhang, from `Table.obstacle`
  (`table.py:295–336`) and D8:
  - Stock past the block's end and short of the next block's sensor: nothing. The transits
    at that end are held by no train, so they are granted to other trains and their points
    are set.
  - Stock that reaches the next block's sensor: an unexplained reading. That block is
    disputed and nothing is granted into it. Transits over the same points to other blocks
    are still granted.
- **[inference]** On the layout: a train granted over those points meets the tail, or the
  points move under the tail and the train derails on its next move.
- **[fact]** What the route check still covers: a request is refused `no_fit` where its
  arrival block is shorter than the roster's length (`dispatch.py:1006–1010`), and no route
  passes through a shorter block (`dispatcher/routing.py:41`), unless the railroad's
  `short_blocks` is on (#1287). **[inference]** The block the train starts from is not
  compared (`routing.py:41` tests the block across each transit), so an over-long placed
  train is sent out. Both checks use the roster's length, which is "often wrong" (#1598).
- **[inference]** A train that arrives by a move does not have this gap. If it is longer
  than the distance between the block's sensors, its tail stays on the entry sensor, the
  transit stays occupied (#1165 rules 9 and 12; #1287), and it is refused a conflicting
  transit while that sensor reads `occupied` (#1504). So the unprotected overhang comes
  from a placement or a restart, not from a move.
- **[fact]** A block is longer than its `length`: each sensor sits at least its end's
  stopping distance, plus a margin, in from where the block ends
  (docs/store/DRAWING.md:458–462). **[inference]** A train longer than `length` can still
  stand inside the block.
- **[fact]** The one recorded case was a wrong roster length, not an overhang: a
  locomotive stood wholly in a block of 102 mm while the roster gave it 243 mm with a car
  it did not pull (#1529).

#### 4. A train lifted off

- **[fact]** It stays in the table and is granted its moves. "The first sign is a train
  that does not arrive, or an `occupied` reading somewhere else" (docs/GOALS.md:487–489).
- **[fact]** A train `layout` drives that does not arrive within the arrival allowance, 60 s
  unless changed, is listed as overdue and keeps its route and locks (L17; #1157). A train a
  throttle holds is not covered (#1441, triage rule 9).
- **[inference]** On the layout: track stays locked for a train that is not there until a
  person removes it. No collision.
- **[fact]** A restored train that is no longer in its block is not flagged, and there is no
  confirm step after a restart (#1586).

#### 5. A train pushed or driven to another place

- **[fact]** In #1441 a train on a throttle ran over a point that did not move and entered
  a block where another train stood. Nothing was raised, and a person stopped it. Since
  #1492 such a reading is unexplained where the standing train could not have made it.
- **[inference]** A train moved to a place with no sensor, between a block's sensors or on
  points, raises nothing. Its recorded block stays locked and its real place is free.

#### 6. A train whose position was lost (#1529)

- **[fact]** The dispatcher was restarted on purpose while a train crossed (#1175 check 9).
  `layout` finished the move. The dispatcher followed nothing: the train stayed recorded on
  the transit, and the block it stood in was locked by nobody. Its reading counted as
  explained (docs/GOALS.md:452–454).
- **[fact]** Closed as not planned on 2026-12-09: one placement records the train, and
  placements are kept across a restart since #1586.
- **[inference]** On the layout: a standing train. Nothing is granted into its block while
  its sensor reads `occupied` (D4).

#### 7. A cancel of a train that has just started (#1440)

- **[fact]** A move is not taken back once the train has been driven, so a cancel acts at
  the next block's sensor. Decided on 2026-12-09: a placement on the train's own block stops
  it and frees the route. "A cancel that stops a started train by itself needs the nose's
  position."
- **[inference]** On the layout: the train runs one block further than the person wanted.
  No collision.

#### 8. Something in the block ahead, between its sensors

- **[fact]** In #1490 an obstruction on the entry sensor of the next block read as the
  train's arrival, and the locomotive ran into it. Since #1492 the move is taken back where
  the train's nose is known to be short of its exit sensor (D11).
- **[fact]** The maintainer on #1490 (2026-12-02): the fix covers an obstruction that
  "happens to be under a sensor. Blocks are typically much longer. The middle section of the
  block may well be obstructed."
- **[fact]** No issue records an obstruction between sensors.

#### 9. Stock on track with no sensors

- **[fact]** A railroad set to run without sensors takes the person's word, and "a wrong
  word is not guarded" (docs/GOALS.md:394–401).
- **[inference]** Traced track that carries no sensor is not a block, and control sends no
  train there. The corpus archive of the box's layout has four such tracks, 249 to 315 mm
  (part 1, section 3).

#### How often

- **[inference]** Three cases were seen on a layout: 5 (#1441), 6 (#1529) and 8 (#1490).
  Cases 6 and 8 were made on purpose in a test. Case 5 came from a point that did not move.
  The two cases a whole-layout view would reach best, 1 and 8 between sensors, have no
  recorded incident. The tracker was searched by keyword, not read in full, and a person at
  the layout does not file every collision.

### 2.2 What a car detection may cause

#### What binds the rules

- **[fact]** ADR-0098 sorts a reading by what acting on it would cause. Slowing or stopping
  a train acts on the first report. Disputing a block or ending a move waits until the
  reading has stood. Releasing track waits until `clear` has stood.
- **[fact]** "Every report is believed. No plausibility check, no second detector, no
  retry." What the rule rejects is a source that "overrules a report with a guess: which
  reading is wrong, or which train a reading belongs to" (.github docs/OPERATING.md:51;
  .github docs/adr/0026-…md:81–84). **[inference]** So L0 may add a report about track no
  sensor watches. It may not confirm, doubt or end a sensor reading, and nothing may guess
  which train a box is.
- **[fact]** "Silence is observable. Every input the railroad depends on repeats at a known
  rate or carries a last will" (OPERATING.md:53–55). L0 on MQTT does neither (part 1).
- **[fact]** The maintainer: the car detector must not replace the classifier. A rule that
  acts on an `occupied` reading must clear by itself and stop no more than it has to
  (#1441, triage notes: "The owner's condition").
- **[fact]** A lock is a claim by one train (GLOSSARY.md, Lock). A box has no identity,
  and cars left behind are not a train (part 1; #1165 rule 1). **[inference]** Stock that
  no train explains can be disputed. It cannot be locked.
- **[fact]** L0's figures (part 1): one run per 11 s on the box today; one per 2.2 s at the
  shortest wait measured; a frame is about 1.1 s old when its message goes out; 6 of 296
  cars missed and 4 of 310 boxes on no car, on held-out images from the training sessions;
  no figure for the same scene seen twice or for hands.

#### The rules

R1. The report. Whoever holds the archive sends one report per run, also when the run
found nothing. For each block it can map, the report lists the stretches that boxes
cover, in mm from the block's A sensor. A block it cannot map is left out. A box on no
mapped track is left out. No report is sent while the camera's alignment is missing or
refused. Holder: the publisher, outside control.

- **[inference]** Reasons. control holds no camera geometry (part 5, 5.4). A list per block
  lets "found nothing in B" differ from "cannot say about B". A second box on a car and two
  cars in one box fall inside one stretch and change nothing. During drift L0 is still
  published with wrong positions and carries no sign of it (part 1, section 1), so the
  publisher has to withhold the report.

R2. Explained. A stretch in block B is explained when, as its report arrives, a train
occupies B, B is residue of a removal, or B is at an end of a restored crossing. A lock
held ahead explains nothing. A report is judged once, as it arrives. Holder: dispatcher.

- **[inference]** This is the sensor rule's wider form (`_accounted`, `table.py:855–866`)
  without "a move into B is outstanding". A train's nose passes B's entry sensor before it
  shows between B's sensors, and the frame is at least 1.1 s old against a confirm time of
  0.3 s, so B is on the train's `occupied` list before the report arrives. Stock between
  the sensors of a block that is only held ahead is therefore not that train. That is the
  obstruction of case 8.
- **[inference]** The frame's age does not make a followed train unexplained. A block is
  released at the earliest one clear hold, 1 s, after the tail has left the exit sensor.
  A tail that shows between the sensors has not reached that sensor at the frame's time.
  Where the two come close, R3's second run settles it.
- **[inference]** The dispatcher judges, because the answer needs the lock table (#1165
  § Considered; part 5, D8). It needs no clock for it.

R3. Disputed. B is disputed when two consecutive reports each show a stretch in B that is
not explained. The consequences are those of a dispute today: B is named for a person,
nothing is granted into it, and a move into it is taken back where the train's nose is
known to be short of its exit sensor (D8, D11, L15). Holder: dispatcher.

- **[inference]** A dispute, not a lock: a lock needs a train. Not display only: a dispute
  is the one existing act that keeps a train out of a block, it is named for a person, and
  it ends by itself.
- **[inference]** Two runs, not one. ADR-0098 lets a first report stop a train because a
  sensor's false report costs a short stand. Here the phantom rate is not known: in the 9
  held-out images, 2 boxes lie on no car and within one gauge of traced track (part 1,
  section 2), which is too few to give a rate. Until it is measured, acting on one run would take moves
  back for single-frame errors. The count is a setting, as the confirm time is.
- **[inference]** Two runs also keep a hand out at the rate the box runs today (table
  below).

R4. What ends it. A dispute raised under R3 ends when two consecutive reports list B and
show no stretch in it, when a train is placed in B, or under R6. Holder: dispatcher.

R5. Not seen means nothing. A report that shows no stock releases no lock, ends no move,
ends no dispute a sensor raised, contradicts no train and refuses no placement. Holder:
dispatcher, `layout` and the UI alike.

- **[inference]** R4 and R5 together are "absence of a box ends only what a box raised".
  The other choice, "absence ends nothing", leaves a phantom's dispute standing until a
  person acts, which breaks the maintainer's condition. Ending on absence is no worse than
  today: where a miss ends a dispute over stock that is still there, the block is as
  unguarded as it is now, and two later runs that see the stock dispute it again.
- **[inference]** A miss on a standing car can repeat on every run (part 1, section 2).
  Under these rules such a car is never disputed. That is today's behaviour, not a new
  hazard. It is why R5 gives absence no meaning for anything a train or a sensor holds: a
  `clear` never contradicts a train (#1165 rule 14), and a missing box contradicts less.

R6. Silence. `layout` times the reports. While power is `on` and no report has come for a
set time, `layout` lists the car detector as not reporting on a retained row, the band
names it, and the disputes raised under R3 end. Nothing is out of use. While power is
`off` no report is expected, the disputes stay, and nothing is timed. Holders: `layout`
times and lists, as it does for sensors (L16); the dispatcher drops the disputes; the UI
shows the line.

- **[inference]** A silent sensor takes its block out of use because the railroad depends
  on sensors (ADR-0100). The railroad must run without the car detector, so its silence
  takes nothing out of use. A dispute whose source has stopped cannot end by itself, so it
  ends with the source. `layout` holds the timer because it owns time and the dispatcher
  reads no clock (part 5, 5.2).
- **[inference]** With power `off` the dispatcher grants nothing (D14), so a kept dispute
  costs nothing, and it still stands when power comes back.

R7. Stock past a block's end. Section 2.3.

R8. A railroad that runs without sensors takes no report: no block is disputed there
(GLOSSARY.md, Without sensors). The simulator sends none (ADR-0030); every rule above
does nothing where no report arrives. Tests publish the report as they publish device rows
(ADR-0096).

R9. Display. The page marks a block where stock is seen and no train is recorded, and a
train's block where no stock is seen. The second is a note for a person and changes
nothing (R5). Holder: UI.

In OPERATING.md's form:

| Failure | Out of use | Use resumes when |
| :--- | :--- | :--- |
| Stock seen in a block where no train explains it, in two runs | Its block: no grant in. A move into it whose train has not reached its exit sensor is taken back | Two runs show none there, a placement explains it, or the car detector stops reporting |
| The car detector not reporting | Nothing | Not applicable |

#### What each error does

A dispute is raised between one and two periods after the stock appears, plus the frame's
age: 12 to 23 s at the 10 s wait, 3.3 to 5.5 s at one run per 2.2 s. It ends as late after
the stock has gone. **[inference]**, from the periods in part 1.

| What happens | Result | At a 10 s wait | At one run per 2.2 s |
| :--- | :--- | :--- | :--- |
| A miss on a car of a train in its block | Nothing | | |
| A miss, in every run, on stock no train explains | Never disputed, as today | | |
| A miss in one run on such stock | The count starts again | Raised 11 s later | Raised 2.2 s later |
| A miss in two runs on stock already disputed | The dispute ends with the stock there, and is raised again after two runs that see it | Block open for 22 s or more | 4.4 s or more |
| A phantom in one run | Nothing | | |
| A phantom in two runs, on mapped track of a block no train occupies | Disputed until two runs without it | Ends 12 to 23 s after | Ends 3.3 to 5.5 s after |
| A phantom in every run | Disputed for as long as it lasts | | |
| A second box on a car, or two cars in one box | Nothing: inside one stretch | | |
| A hand for 5 s over a block no train occupies | Disputed only if the model boxes it in two runs | In one run at most: nothing | In two or three runs: can dispute, ends 3.3 to 5.5 s after it leaves |
| A hand over a block a train occupies | Nothing: explained | | |
| A hand that hides stock | A miss | | |

- **[inference]** The one case that does not clear by itself is a phantom in every run:
  something on or beside the track that the model takes for a car in each frame. Only a
  setting that turns the rule off ends it. Its rate is not known.
- **[fact]** Whether the model boxes a hand or an arm is not measured (part 1, section 2).
- **[inference]** A hand today disputes the blocks whose sensors it covers and the disputes
  end when it leaves (docs/GOALS.md:473–476). Under R3 at the 10 s wait a hand adds
  nothing to that. At a short wait it adds disputes of the same kind on blocks whose
  sensors it did not cover.

#### While L0 is silent

- **[fact]** Track power off: the service pauses and sends no L0 (part 1, section 1).
  **[inference]** Under R6 nothing changes and nothing is timed. Stock placed or moved
  during the pause is first seen about 1 s after power comes back, and disputed one period
  later.
- **[fact]** Camera drift: every sensor reads `unknown`, so every block is out of use by
  the sensor rule (D4, L16). **[inference]** Under R1 no report is sent, and under R6 the
  disputes end after the set time. The sensors already hold the railroad.
- **[inference]** A service that has stopped: sensors go silent and their blocks are out
  of use after the sensor silence (L16). A car detector that hangs while the classifier
  runs: the railroad runs as today, the band names the car detector, and R3's disputes
  end.

#### Track the camera cannot see, and track the archive cannot map

- **[inference]** Hidden track gives no boxes. Under R5 that means nothing, so a tunnel is
  as it is today.
- **[fact]** A box maps to a block only between that block's two sensors on one traced
  track: 12 of 15 blocks and 30 % of traced track in the one archive measured (part 1,
  section 3).
- **[inference]** A second mapping needs no new data: track between the adjacent sensors of
  two blocks on one trace. Stock there is explained by a train that occupies either block
  or the transit that joins those two ends. Unexplained, it would stop grants over the
  transits at those two ends. Turnout legs that are not traced stay unmapped. How much of
  the other 70 % this covers was not computed.
- **[inference]** So with today's archive the rules reach case 1, case 8, and case 5 where
  the train ends between a block's sensors. They do not reach stock on points or an
  overhang.

#### What the rules do for the cases of 2.1

| Case | Under R1–R6 |
| :--- | :--- |
| 1. Cars left between sensors | Disputed 12 to 23 s after the block is released, on mapped track. A train granted into the block in that time is not stopped: at `caution` it has run up to 1.2 m by then |
| 2. Stock on points | Not reached, except on a traced stretch between two blocks' sensors |
| 3. Over-long placed train | Not reached without R7 |
| 4. Train lifted off | Nothing: not seen means nothing. The page can note it (R9) |
| 5. Train moved elsewhere | Disputed where it stands between the sensors of a block no train occupies |
| 6. Position lost | Nothing new: the restored crossing explains the stock (R2). The page shows where stock stands |
| 7. Cancel after the start | Nothing: at `caution` a train is past a 50 mm stopping distance in 1 s, and a frame is older than that |
| 8. Something between sensors ahead | Disputed after two runs if the model boxes it, and the move is taken back where the nose is short of the exit sensor. The model is trained on stock only |
| 9. No sensors | Nothing |

- **[inference]** For case 1 the grant can come before the dispute, because the dispatcher
  grants on the release. Closing that would mean holding a released block until a run shows
  it empty. That makes the railroad wait on the car detector, and gives a missing box a
  meaning, against R5 and R6.

#### Prior art

- **[fact]** (pointers from the prior-art file, not checked here) Rocrail marks an occupied
  block with no assigned locomotive "Ghost" and cuts power or holds the block. Swiss rules
  treat an occupied reading with no known train as a disturbance that a person checks on
  site before it is reset.
- **[inference]** Both match R3: stock with no train holds its block and a person is told.
  Neither lets a second source clear the first one's reading, and neither does R5.

### 2.3 Placement and the over-long train

#### Today

- **[fact]** A person places a train in a block that exists and is free. The dispatcher
  cancels the train's requests, records it in the block, and takes the block's sensors off
  the unexplained list (D6; `dispatch.py:1251–1330`; `table.py:931–969`). Nothing checks
  that stock is there, how long it is, or where in the block it stands.
- **[fact]** After a restart trains come back where they were placed, with no confirm step.
  "A person checks the panel before turning track power on" (#1586).
- **[fact]** "A person is never refused" (OPERATING.md:70–71), and a placement is not
  refused for length (#1597).

#### What L0 could add at that moment

Four questions, each with what the facts allow.

Is stock there at all?

- **[inference]** A report that lists the block and shows no stretch in it, after a train
  was placed there, is a note on the page and nothing else (R5, R9). It is fair evidence
  for a train of several cars, since each car is missed about 2 % of the time on held-out
  images. It is weak for one locomotive, for hidden track, and for a short train that
  stands past its far sensor, which lies partly outside the stretch between the sensors.

How long is it?

- **[fact]** Where every car had a box, summed box lengths differed from the labelled train
  by a median of 2 % and at most 25 %; 39 of 46 trains had every car found (part 1,
  section 3).
- **[inference]** The page can show the seen length beside the roster's. Nothing acts on
  it. Whether it replaces the roster's length is the length question of #1598, not this
  section's.

Does it reach past the block's end?

- **[fact]** The archive does not mark where a block ends or where a turnout's clearance
  point lies, turnouts are not traced, and control holds no such position (part 1,
  section 3). control holds each end's stopping distance, and the sensor sits at least that
  far, plus a margin, in from the block's end (docs/store/DRAWING.md:440–462).
- **[inference]** Three things are needed. The publisher measures a stretch on past the
  sensor along the traced track, as `POST /live/row` walks it for the classifier. Something
  says how far past each sensor the block ends: the stopping distance is a lower bound, and
  the block definition the maintainer raised on #1598 (the track between the sensors plus a
  braking section at each end) would give the figure itself. And the trace has to run on
  past the sensor on the leg the tail stands on, which was not counted.
- **[inference]** Accuracy. A box end is off by a median of 2 mm and 10 mm at the 95th
  percentile, with rare cases to 68 mm. The roof of a car shifts a box by up to about 20 mm
  at 1 m from the point under the camera (part 1). So L0 can tell an overhang of a car's
  length. It cannot tell one of a few centimetres, and a missed last car hides the overhang.

What follows?

R7. While two consecutive reports show stock past block B's end at end `e`, the dispatcher
grants no other train a transit that has an end at `B.e`, and none that conflicts with one
that has. It ends when two reports show none there, or with the train's next move or a
placement. The placement stands. The page names the block and the end. Holder: dispatcher,
in the form of #1504's refusal in `Table.obstacle`, with no lock added.

- **[inference]** The stock counts as the train's own where it is one stretch with stock
  inside B: the facing ends of two coupled cars' boxes lie within 10 mm in 212 of 219 pairs
  (part 1). The lock table says which train stands in B, so no identity is needed.
- **[inference]** The train is outside the deadlock argument while it hangs over points,
  as #1165 rule 20 says of any train longer than its block. Trains whose routes need those
  transits wait.
- **[inference]** A throttle and a hand throw are not refused: a hand throw is dropped only
  on a locked transit (D18), and R7 adds no lock.
- **[inference]** Where the stock reaches the next block's sensor, that block is disputed
  by the sensor today, sooner than any run.

#### Track power off

- **[fact]** The service gives the car detector no frame while track power is off, and the
  railroad comes up `off`. Sessions start with placements, and a restart is checked "before
  turning track power on" (part 1; docs/GOALS.md:277–282; #1586).
- **[inference]** So at the time most placements are made there is no L0. Two ways remain.
  - Check when power comes on. The first report comes about 1 s after and R3 and R7 act
    one period later: about 12 s at the 10 s wait, 3.3 s at one run per 2.2 s. The first
    grants go out once the sensors have reported, about 1 s after power on. So the check
    lands after the first grants. Holding grants for it would make the railroad wait on the
    car detector (R6).
  - Run the car detector while paused, at a low rate or once on request. That is a change
    to occupancy-service. The pause exists because scoring kept one core busy and the
    processor at 98 to 100 °C around the clock (rails49/occupancy-service#72). One run per
    10 s with the classifier paused is not measured. Drift is not checked while paused, so
    such a run uses the last alignment.

#### What sensors alone catch, and a cheaper alternative

- **[inference]** Sensors alone catch the over-long train only when it reaches the next
  block's sensor, which lies a stopping distance and a margin inside that block. The
  dangerous range is shorter: from the block's end to the far side of the points. Nothing
  watches it.
- **[inference]** A sensor at the block's end, read by the classifier. A train that stands
  in a block and hangs out past its end covers the end point, whatever leg its tail is on.
  So one more sensor per block end, placed where the block ends, reads `occupied` for every
  such overhang, and the dispatcher refuses the transits at that end while it does, in the
  form of #1504.

| | L0 past the block's end (R7) | A sensor at the block's end |
| :--- | :--- | :--- |
| Rate | One run per 11 s; 2.2 s at the shortest wait measured | About 9 to 12 a second |
| Misses | 2 % of cars; 2 to 4 % of car length | 0.06 % of occupied positions |
| False `occupied` | Phantoms; not measured across runs | 1.32 % of clear positions; reads `occupied` within about 2 gauges of a car's end |
| Contract | None yet | `tc49/layout/sensor` as it is: the repeat, `unknown`, the silence timer, the confirm time and the clear hold |
| At power on | Lands after the first grants | Its block is out of use until it has reported (docs/BUS.md:662–680) |
| Untraced turnout legs | Not seen | Not needed |
| Cost | A publisher, a bus row, mapping past the sensors, R1–R7 | The drawing names the sensor, one dispatcher rule, a person adds it in the archive, about 1.4 ms per sensor per frame |
| Also covers | Cases 1, 5 and 8 on mapped track | A train that runs past its stopping distance; a tail left over the points after a move (docs/GOALS.md:516–520) |

- **[fact]** The classifier's cost is 54.3 ms plus 1.396 ms per sensor per frame on the
  box's hardware (occupancy-service docs/hardware sheet, § Bench). **[inference]** Thirty
  more sensors add about 42 ms to a frame of about 96 ms. The frame rate with 60 sensors is
  not measured.
- **[inference]** The end sensor fits the block definition the maintainer raised on #1598:
  the block's end becomes a point the drawing names. It needs that decision first.
- **[fact]** `POST /live/row` already measures how far past a sensor stock reaches, with
  the classifier, within about 1 mm after a fixed offset. It is asked over HTTP by a test
  program, publishes nothing, and answers 409 while the service is paused (part 1,
  section 4). **[inference]** It could answer the overhang question once, at a placement,
  with power on. It is no bus row, and no app of control calls it.

#### Start-up

- **[inference]** Comparing every placement with what the camera sees is R2 to R5 applied
  to the first two reports after power comes on. It comes before the first grant only if
  the car detector runs with power off.
- **[inference]** A train recorded where no stock is seen gets a note (R9). Stock that
  stands where no train is recorded disputes its block (R3), and the page can offer the
  placement on that block. The person names the train: the software makes "no guess which
  train a reading belongs to" (OPERATING.md:66–69).
- **[fact]** Two trains swapped between two occupied blocks cannot be told apart (#1586).
  **[inference]** L0 does not change that: a box has no identity.

### 2.4 What must exist first

Cheap, with no contract and no change to what trains do:

1. A record of L0 beside the bus (2.5).
2. A script that maps a box to a block stretch offline. `rails49-r49` ships
   `nearest_on_track`; distance along a track exists only inside the service
   (`occupancy-service/src/occupancy_service/row.py:98–128`).
3. `combine_l0` stays off where the `control` profile runs. It is off on the box. With it
   on, a box would arrive as a sensor reading and break the contract's rule on `clear`
   (part 1, section 4).

Decisions, with no code:

4. That a car detection is one more report about track no sensor watches, and is never
   weighed against a sensor reading (OPERATING.md:51).
5. Whether a block gets named ends past its sensors (#1598, comment of 2026-12-09). R7 and
   the end sensor both wait on it.

Projects:

6. The publisher. It turns boxes into stretches per block and sends R1's report. It sits
   with the archive, in occupancy-service or a republisher beside it: control does nothing
   with archives (occupancy-service ADR-0001 decision 3). It has to settle the three blocks
   whose sensors lie on two traces, and withhold the report while the alignment is
   refused.
7. The bus rows. control owns docs/BUS.md, so control defines them: one event per run under
   `tc49/layout/`, where hardware meets the bus (ADR-0043, ADR-0058), and one retained row
   for "not reporting". With them come the payload reader and invariants in `lib`, the
   dispatcher's rules, `layout`'s timer, the page, and tests that publish the rows.
8. Measured errors for this use. rails49/detector#107 scores per sensor and says "Errors
   away from a sensor cost nothing". For this use those are the errors that count. Needed,
   on the box's camera: boxes on empty mapped track per run, the same scene across
   consecutive runs, frames with hands and arms, and misses on standing stock across runs.
   None exists (part 1, section 2).
9. The rate. One run per 11 s is free; one per 2.2 s cost about a tenth of the classifier's
   frame rate and 6 °C in a 3-minute test with standing cars
   (rails49/occupancy-service#13). At 11 s, cases 1 and 8 are disputed too late to stop the
   next train.
10. L0 while track power is off, for anything at placement time (2.3).
11. For R7 only: mapping past the sensors, and turnout legs the format does not trace.

### 2.5 A first step and a measurement

#### What the recorder records today

- **[fact]** control's `recorder` app subscribes `tc49/#` and nothing else
  (`src/tc49/recorder/__main__.py:41`). The L0 topic is `occupancy/<archive id>/l0`
  (`occupancy-service/src/occupancy_service/profiles/occupancy.toml:5`). It is not in the
  record.
- **[fact]** The record is one JSON line per message with the arrival time in UTC to the
  millisecond. Past 50 MB the oldest lines go, down to 40 MB
  (`src/tc49/recorder/journal.py:1–23`). On 2026-12-09 the file reached back 2 h 36 min
  (#1426).
- **[fact]** The recorder stays for now and is to be removed later (#1426, decision of
  2026-12-09).
- **[fact]** The box's compose file runs the `occupancy` profile, which has the L0 topic
  (`occupancy-service/compose.yaml:39–45`). **[inference]** So L0 is on the box's broker
  whenever track power is on, with no change to any service. This was not checked on the
  box.

#### The measurement

Record `occupancy/<archive id>/l0` beside `tc49/#` during ordinary sessions, either by a
second topic filter in the recorder or by a separate subscriber. Then, offline, with the
box's archive:

- map each box to a block stretch;
- replay `tc49/dispatch/state/allocation`, which names what each train occupies, and
  `tc49/layout/state/power`;
- count, per hour of running:
  1. runs with a box on mapped track of a block no train occupies, and how many of those
     repeat in the next run. The repeats are the disputes R3 would have raised;
  2. blocks a standing train occupies with no box, and for how many runs in a row;
  3. the share of boxes on no mapped track;
  4. gaps between reports while power is `on`.

- **[inference]** Count 1 decides whether R3 is usable. Each repeat is real stock that
  control did not know of, a hand, or a phantom. Telling them apart needs the frame, so a
  frame is kept for each, from `GET /live/latest`, or a person notes what was on the layout.
- **[inference]** Count 2 says how often a note under R9 would be wrong. Count 3 says how
  much the 30 % mapping leaves out in practice.
- **[inference]** Size. A message with about 27 boxes is about 4 KB, so 0.4 KB a second at
  the 10 s wait, against the 6 KB a second the record grows with power off (#1426).
- **[inference]** The record's time and L0's `captured_at` are both the box's clock.
- **[inference]** This needs no labelled frames and no bus contract. It measures L0
  against the lock table, so a mismatch can also be the lock table's error; that is what
  the kept frames show.

#### After the measurement

- **[inference]** The smallest thing to build is R9 alone: the publisher, the row, and a
  mark on the page, with no rule in the dispatcher. It changes no grant and shows a person
  the errors on their own layout.
- **[inference]** R2 to R6 follow only if count 1 shows few repeats with nothing there.

### Verdict

- Little, and not yet, for anything that changes what trains may do. Worth measuring now,
  because the measurement costs a topic filter and a script.
- The gain is narrower than "a picture of the whole layout". With today's archive L0 maps
  30 % of traced track. The rules reach cars left between sensors, something standing
  mid-block, and a train moved to a place with no sensor. None of the three has a recorded
  incident. At one run per 11 s the dispute comes too late to stop the next train.
- The over-long placed train is real since #1597: its tail over the points is held by
  nothing. A sensor at the block's end, read by the classifier, covers it at the
  classifier's rate and error, inside the existing sensor contract. L0 is the weaker tool
  there.
- Order: (1) record L0 beside the bus and count offline; (2) decide the block's ends
  (#1598) and, with them, the end sensor; (3) the publisher, the row and the display;
  (4) R2 to R6 behind a setting, if the counts allow; (5) R7 last, if the end sensor leaves
  a gap.
- It waits on: errors on the box's camera across consecutive runs and with hands
  (rails49/detector#107, widened to track away from sensors), the publisher and the bus
  row, a decision on the rate, and L0 with track power off.

### Not established

- Whether L0 reaches the box's broker today. No machine was read.
- The phantom rate on empty track, errors across consecutive runs, and what the model does
  with a hand. No source measures them.
- How much traced track lies between the adjacent sensors of two blocks, and for how many
  block ends the trace runs on past the sensor.
- The frame rate of the classifier with a sensor at every block end.
- The cost of one car detector run per 10 s while the classifier is paused.
- How often cases 1, 2 and 3 happen. The tracker was searched by keyword and holds only
  what was filed.
- Whether a restored crossing should explain stock under R2 as it explains a sensor
  reading. It is carried over unchanged.

## 3. Stopping a train in the middle of a station block

The question: how a train could stop in the middle of a station block, as real
passenger trains do, and what part the car detector can take in that.

Read on 2026-12-10 at control `c6441f4a` and occupancy-service `addeaef`, as
checked out, not pulled. Paths are relative to `control/` unless a repository
is named. Figures on the car detector come from section 1 of this note, the
rules of the two apps from section 5, and the practice of real railways and of
other programs from the prior-art section. The prior-art section was written
from the web by a smaller model. Where this section leans on it, it says so,
and I did not read its sources again.

Each claim is tagged **[fact]** (read in code, a doc or an issue) or
**[inference]** (my reading, or a figure computed here).

Words. "The car detector" or "L0" is the network in `rails49/detector` and its
list of boxes per frame. A "sensor reading" is what arrives on
`tc49/layout/sensor`, today from the classifier. "Head" is the foremost part of
a train as it moves, as `docs/layout/README.md` uses it. "Far sensor" is the
block's sensor at the end the train leaves by. A "stopping place" is where a
train's head comes to rest when it stops short of the far sensor.

Speeds. In N, 1 scale km/h is 1.736 mm/s (`src/tc49/lib/settings.py:122–125`).
The railroad's `caution`, 30 km/h, is 52 mm/s. Its `clear`, 60 km/h, is
104 mm/s.

### 3.1 How a train stops today

#### From the entry sensor to standstill

- **[fact]** A train with no further grant runs through the block it enters
  and is stopped at the block's far sensor (`docs/GOALS.md:303–309`;
  rails49/control#1165, rule 11 as amended on 2026-11-05).
- **[fact]** The entry sensor's first `occupied` report stops nothing. It
  counts the head as in, starts the timing of a pass, and lowers a train at
  `clear` to `caution` where the signal at the far end shows `stop`
  (`docs/layout/README.md:280–301`, `:551–552`, `:568–570`).
- **[fact]** Between the two sensors nothing reports where the train is. A
  train standing between them reads `clear` on both (`docs/GOALS.md:16–18`).
- **[fact]** The far sensor's first `occupied` report brakes the train. The
  speed falls evenly from the speed last written to 0 over the stopping
  distance of that end. The braking lasts 2 × distance ÷ speed, in steps
  0.1 s apart, and ends with `0.0`. An end with no stopping distance stops the
  train at once (`docs/layout/README.md:394–420`;
  `src/tc49/layout/interface.py:2127–2156`).
- **[fact]** The arrival is when that `occupied` has stood for the confirm
  time, 0.3 s unless changed. If the sensor reads `clear` for the clear hold
  first, a train `layout` drives gets its speed back
  (`docs/layout/README.md:572–598`; ADR-0098, decisions 2 and 3).
- **[fact]** Other arrivals exist only for a far sensor that is `unknown`: the
  entry sensor reading `occupied` then `clear`. With both `unknown` the train
  is stopped. A train that does not arrive within the arrival allowance, 60 s
  unless changed, is stopped and listed as overdue
  (`docs/layout/README.md:534–538`, `:692–727`; `src/tc49/lib/settings.py:96`).

#### Speed and momentum

- **[fact]** A speed is scale km/h. `layout` turns it into each locomotive's
  fraction through that locomotive's speed curve. The `curves` app fits the
  curve from passes: a train with one locomotive, at one steady speed, timed
  between the first reports of a block's two sensors, over the block's length.
  The report delay cancels. Above the highest speed measured the curve is
  assumed fast, so the locomotive runs slower than asked there (ADR-0099,
  decisions 2 to 4; `docs/layout/README.md:652–690`;
  `docs/store/LAYOUT.md:350–358`).
- **[fact]** A pass records how many cars the train had. The fit does not use
  it. Grade and load are not modelled (rails49/.github#90, Out of Scope).
- **[fact]** Momentum is `layout`'s. A train gains speed at its locomotives'
  acceleration and loses it at their deceleration, 30 and 45 km/h per second
  where the roster gives none (`docs/layout/README.md:334–380`;
  `src/tc49/lib/roster.py:38–50`). The braking at the far sensor does not use
  the deceleration: its rate comes from the stopping distance.
- **[inference]** At 45 km/h per second, 78 mm/s² in N, a train comes to rest
  from `caution` in 52² ÷ (2 × 78) = 17 mm and from `clear` in
  104² ÷ (2 × 78) = 69 mm.

#### What the layout document holds per block

- **[fact]** A `length` in mm, the distance between the block's two sensor
  points; a signal address per signalled end; and a `stopping` distance per
  end, a whole number of mm from 0 to 1000
  (`docs/store/LAYOUT.md:94–95`, `:129–131`, `:172–182`;
  `src/tc49/lib/layout.py:61–71`).
- **[fact]** Each sensor sits at least its end's stopping distance, plus a
  margin, in from where the block ends. The software cannot check that
  (`docs/store/DRAWING.md:458–463`; rails49/control#1165, rule 13).
- **[fact]** No position inside a block, no length of a transit, and no shape
  (`docs/store/LAYOUT.md:129–150`).
- **[fact]** A block's role (`station`, `siding`, `through`) is in GOALS.md
  and ADR-0046, and is not built: "Nothing here is built"
  (`docs/adr/0046-…md:10`). `src/tc49/lib/layout.py` reads no `role`, and
  `docs/store/DRAWING.md` and `LAYOUT.md` describe none.
- **[inference]** The stopping distance has two meanings today. It is the
  distance a train is braked over, and it is the track past the sensor that
  still belongs to the block.

#### Where a train's length is known

- **[fact]** A train's length is the sum of its cars' lengths, derived and
  never typed on the train (`src/tc49/lib/roster.py:264–268`;
  `docs/store/LAYOUT.md:481–492`). The dispatcher reads it for the fit check
  (`src/tc49/dispatcher/routing.py:41`).
- **[fact]** `layout` holds the same `Roster` object
  (`src/tc49/layout/interface.py:860`). It reads the cars' addresses, kinds
  and momentum fields from it. The only `length` it reads today is the
  block's (`interface.py:3717`).
- **[inference]** So `layout` can read a train's length with no new input:
  `self._roster.trains[train].length`. This settles the point section 5 left
  open.
- **[fact]** Two limits. A change to a train the apps already have waits for
  the next build (`docs/adr/0092-…md:56–59`). And the roster's lengths "are
  hard to keep right and are often wrong" (rails49/control#1598).
- **[fact]** `layout` also knows which end of the train leads, from the facing
  row (`docs/layout/README.md:422–448`).

#### How accurately a train stops today

- **[fact]** One measurement exists: 26 stops of four trains on 2026-12-09, at
  a stopping distance of 50 mm, asked for 20, 30 and 50 km/h
  (rails49/occupancy-service#133, closing comment). The block's far sensor
  for that test was "a sensor placed in mid-block". Head past the sensor's
  point, in mm:

  | Train (decoder) | Asked 20 | Asked 30 | Asked 50 |
  | :--- | :--- | :--- | :--- |
  | Locomotive, 5 coaches (12) | 33, 37, 35 at 18.9 km/h | 47, 41, 41 at 27.9 | 55, 59, 51 at 47.9 |
  | Wagon leading, locomotive, about 11 wagons (10) | 33, 31, 35 at 17.1 | 37, 37, 39 at 29.2 | 57, 53, 51 at 48.1 |
  | Trainset (13) | 29 at 19.0 | 43 at 27.2 | 59 at 47.7 |
  | Locomotive, 2 wagons (11) | 49, 49, 51 at 17.5 | 65 at 28.8 | 105 at 48.4 |

- **[fact]** Stops of one train at one speed lie within 4 to 8 mm of each
  other. Decoder 11 runs on about 0.5 s longer than the others; its own
  momentum is not set up (rails49/occupancy-service#133).
- **[inference]** Read off the table for decoders 10, 12 and 13:
  - at one speed the three trains stop within 8 to 10 mm of each other
    (29 to 37, 37 to 47, 51 to 59 mm);
  - the mean moves with speed, about 33, 41 and 55 mm, so 22 mm between 18
    and 48 km/h;
  - decoder 11 stops 17, 24 and 50 mm further than their mean.
- **[fact]** The cause of the speed term, from the same comment: the sensor
  reports a train about 21 mm before its head reaches the point, and about
  0.3 s pass from the report to the braking taking hold. The two cancel up to
  about 40 km/h.
- **[fact]** The true speeds were below the speeds asked: 17.1 to 19.0 for
  20, 27.2 to 29.2 for 30, and 47.7 to 48.4 for 50 km/h. **[inference]** That
  is 5 to 15 %, 3 to 9 % and 3 to 5 % low. It is the only measurement of how
  far a speed asked is from the speed run.
- **[fact]** The measuring method is the service's row: the furthest point
  past the sensor that scores `occupied`, less 21 mm, agreed with a steel
  ruler within 1.2 mm on 16 stops (rails49/occupancy-service#132).
- **[fact]** Not run: 30 stops per speed, stops at a stopping distance of 0
  (rails49/occupancy-service#127), and the write-up in `docs/research/`.
- **[fact]** The report delay on the box, a 2018 Mac mini with a USB camera
  at 3840 × 2160: mean 223 ms, longest 370 ms, at 11.8 frames a second
  (`occupancy-service/docs/hardware/obsbot-meet-2-…md:48–51`).
  **[inference]** One frame interval is 85 ms, which is 4.4 mm at `caution`
  and 8.8 mm at `clear`. That is the size of the spread measured.

### 3.2 What stopping like the prototype means on a model

This part rests on the prior-art section.

- **[fact, prior art]** Switzerland. A signal at stop is the latest stopping
  place for every train (FDV R 300.6, 5.2.1). A train with a prescribed stop
  stops at the normal stopping place, "the place suited for passengers to
  board and alight". It can be marked by a board for all passenger trains, or
  by train-length boards in steps of 50 m. The length includes the
  locomotive. A train whose length matches no board shifts its stopping place
  to suit (R 300.6, 5.2.3; R 300.2, 5.5.7).
- **[fact, prior art]** Germany. The board Ne 5 marks where the head of a
  train stops at a scheduled stop. Plates with lengths are reported by a
  secondary source only.
- **[fact, prior art]** United Kingdom. Car stop markers mark the stopping
  place per number of cars. A stop with doors off the platform is a recorded
  incident, a "stop short" or a "station overrun".
- **[fact, prior art]** A freight train has no platform place. It stops
  before the signal (FDV R 300.6, 5.2.1).
- **[inference]** In all three a mark says where the head stops, the train's
  length picks the mark, and the signal stays the latest stopping place.

The rule a model would copy, **[inference]**: a passenger train that calls at a
station block stops with its head at the stopping place marked for its length:
the first one, in its direction of travel, that serves a train at least as
long. Every other train runs on to the far sensor as now: a freight train, a
train longer than every marked length, and a train passing through.

What that needs:

- Per block and direction: a short list of stopping places, each with its
  position in the block and the longest train it serves.
- Per train: its length and its kind. Both are in the roster. A train's kind
  (`passenger`, `freight`, `mixed`, `light engine`) is derived from its cars
  (`docs/store/LAYOUT.md:481–490`).

**[inference]** A second rule needs no data per block: stand the train in the
middle between the two sensors, head at (block length + train length) ÷ 2.
Win-Digipet offers platform start, middle and end (prior art). This rule needs
a stop at any distance, not at one of a few places, so it limits the choice of
mechanism. An error in the train's length moves the stop by half that error.

**[inference]** Sizes in N. The 50 m step between two length boards is 312 mm.
A 26.4 m coach is 165 mm.

### 3.3 Mechanisms, compared on a real layout

#### What a platform stop needs

- **[inference]** To look right: the head within about 30 mm of its place in
  N. That is 4.8 m on the prototype, under a fifth of a coach and a tenth of
  the step between two length boards. A viewer judges the stop against the
  platform ends and the station building, and the prototype's own marks are
  50 m apart, so a stop a tenth of that off reads as the same place. No source
  read gives the tolerance a real driver is held to.
- **[inference]** To keep the rules working, which is a separate need: the
  train's tail must stand clear of the entry sensor, by the sensor's reach
  plus the stop's error, or the transit behind stays occupied (3.4). The reach
  is about 21 mm for a head (rails49/occupancy-service#132). It is not
  measured for a tail.

#### The comparison

Errors are for the head's rest position. "Speed error" is the 3 to 15 % of
3.1. Distances in the examples are 350 mm, a short train centred in a block of
500 mm, and 900 mm, a place near the far end of a block of 1000 mm.

| Mechanism | How it works | What it needs | Error at `caution` (52 mm/s) and `clear` (104 mm/s) | What a wrong input does | Cost to build |
| :--- | :--- | :--- | :--- | :--- | :--- |
| (a) Distance from the entry sensor, by speed curve and time | `layout` adds up the speed it wrote from the entry sensor's first report and brakes so the head rests at the place | The speed curve; the place in mm from the entry sensor | Speed error × distance: 10 to 52 mm short over 350 mm, 27 to 135 mm short over 900 mm, at either speed. Computed, not measured | A new locomotive runs slower than asked and stops far short. Load, grade and a cold motor move the stop. A wrong block length moves it by that much. The far sensor still stops a train that runs long | `layout` and one field per block. The dispatcher cannot see the stop, so it needs a new statement on the bus (3.4) |
| (b1) A fixed sensor at the stopping place | The classifier scores the point on every frame. Its first `occupied` report brakes the train over a stopping distance, as the far sensor does | One sensor point per stopping place in the archive and in the layout document; a rule that picks the place for a train | Measured, #133: one train within 4 to 8 mm; three decoders within 8 to 10 mm at one speed; 22 mm between 18 and 48 km/h; 17 to 50 mm more for a decoder with momentum of its own | A misplaced point misplaces the stop, and a person sees it. A hand over the point stops the train there until the sensor has read `clear` for the clear hold. A missed report lets the train run on to the far sensor | Layout document, editor, `layout`, the dispatcher's reading rules, the sensor's name on the bus. No change to the service. About 1.4 ms per frame per added point |
| (b2) A point the publisher is asked to watch for one train | `layout` asks for a point so many mm past a sensor. The publisher scores it on every frame until the train has stopped | A request on the bus; the service placing a point along a track, as its row does | As (b1), plus the placing through DPT: about 1 % of the distance on the reference plane, up to 6 % on another level. 5 to 30 mm at 500 mm, fixed per place | A lost request means no report, and the train runs on to the far sensor. A publisher that is not a camera cannot serve it | A request and its answer in BUS.md, the service, `layout`, the dispatcher |
| (c) The car detector while the train moves, one run every 11 s | A box end gives the head's position at the frame's time | Boxes tied to a track, a block and a train; L0 on the bus in railroad terms | The train moves 573 mm between runs at `caution` and 1146 mm at `clear`. A block of 500 mm is crossed in 9.6 s, so often no run falls between the entry sensor and the place. The error is that of (a) | As below | As below |
| (c) The same, one run about every 2.2 s, correcting (a) | Each fix replaces the position (a) holds | The same, and the classifier's loss at that rate | About 10 to 40 mm at `caution`, and up to about 70 mm at `clear`. Computed, not measured. Alone, without (a), the error is the travel between fixes: 115 and 229 mm | A missed leading car puts the head a car length back, 100 to 165 mm, and the train runs on by that. A box on the next track or a hand puts it ahead, and the train stops early | The largest: everything section 1 lists as missing between a box and a block, a new bus row, and both apps |
| (d) Measure after the stop, correct the next one | Once the train stands, something says where its head is. control keeps the difference per decoder and starts the next braking earlier or later | The measurement on the bus. The row gives it within 1.2 mm (#132); a box end within 2 mm at the median and 10 mm at the 95th percentile | Takes out the 22 mm speed term and the 17 to 50 mm of a decoder, and leaves the 4 to 8 mm of repeat. On (a) it takes out a mean and leaves the change from load | One wrong measurement moves the next stop, so several are kept and the middle one used. With no measurement the stop is as before | One bus row, the publisher, a fit beside the speed curve's |
| (e) The car detector for the train's length | Sum the boxes of one train | Boxes grouped into trains and tied to a roster train. Nothing does either | 39 of 46 trains found whole; for those, median 2 %, largest 25 % (−60 to +65 mm). 7 of 46 have a missed or merged car | A missed car in the middle splits the train. A fragment adds length | As (c) for the mapping, less the rate |

#### Notes and arithmetic

##### (a) Distance from speed and time

- **[inference]** The error grows with the distance run since the last
  position known. Over 350 mm: 3 % is 10 mm, 15 % is 52 mm. Over 900 mm: 27
  and 135 mm. The stop is short, since the true speed was below the speed
  asked in every cell of #133.
- **[inference]** The entry sensor's report adds what the far sensor's adds
  today: about one frame, 4 mm at `caution`.
- **[fact, prior art]** The programs that stop this way need more from the
  user than control asks. Win-Digipet and TrainController have each
  locomotive measured on a measuring track and a brake correction found by
  trial, and TrainController repeats the measuring when a decoder value
  changes. Rocrail's brake timer learns over several stops in each block.
  JMRI's help says "Stopping using a Stop Sensor is the most precise way".
- **[fact]** The maintainer's principle is that the speed curve adapts from
  normal running and needs nothing from the user. A measuring run and a
  correction set by hand are both outside it.

##### (b1) A sensor at the stopping place

- **[fact]** This is what #133 measured: its far sensor was a sensor placed
  in mid-block.
- **[inference]** The speed error enters only over the stopping distance.
  Over 50 mm, 3 to 15 % is 1.5 to 7.5 mm. That is why (b1) is better than
  (a): the last position known is 50 mm before the stop, not hundreds.
- **[inference]** A train with no further grant normally arrives at `caution`
  (rails49/control#1165, amendment to rule 11). At one arrival speed the
  22 mm speed term is a fixed offset, and the owner places the point to suit.
  What is left is 8 to 10 mm between decoders that are set up.
- **[fact]** The service's `control` profile already publishes every sensor
  of the archive under the id the archive gives it (section 1, part 4), and
  `layout` settles and passes on a report for a sensor that is not on the
  drawing (`docs/layout/README.md:1079–1080`; `docs/SENSORS.md:38–40`).
- **[inference]** The dispatcher would dispute the block on such a reading
  today. For a train that came into the block by a move, `_explained` accepts
  only that move's entry and far sensors
  (`src/tc49/dispatcher/table.py:780–839`). So (b1) needs the dispatcher
  changed before a third sensor of a block is published.
- **[fact]** On the box the classifier's time per frame is 54.3 ms plus
  1.396 ms per sensor
  (`occupancy-service/docs/hardware/obsbot-meet-2-…md:40`). **[inference]**
  Six more points take 30 sensors to 36: 96 ms to 105 ms a frame, 10.4 to 9.6
  frames a second.
- **[inference]** A fixed sensor works with any detector that can watch a
  point (`docs/SENSORS.md` § Which detectors fit). With a camera a point
  costs nothing but the frame time. With other detectors it is hardware.

##### (b2) A point watched on request

- **[fact]** The service can place points along a track at a distance in mm
  from a sensor. That is its row, `POST /live/row`
  (`occupancy-service/LIVE.md:328–356`). The function is private to the row,
  and both sensors must lie on one traced track.
- **[inference]** In the corpus copy of one layout's archive, 12 of 15 blocks
  have both sensors on one traced track (section 1, part 3).
- **[inference]** It gives a stop at any distance, which the middle-of-the-
  block rule needs. It assumes a publisher that can watch a point it was not
  set up for, which only a camera can.

##### (c) The car detector while the train moves

- **[fact]** One run takes about 1 s. At the 10 s wait the box runs, runs are
  about 11 s apart. The nearest setting measured to "about every 1.5 s" is a
  1 s wait, one run every 2.2 s (section 1, part 1).
- **[inference]** The frame behind a message is about 1.1 s old when it
  arrives: 57 mm of travel at `caution`, 115 mm at `clear`. At 2.2 s between
  runs the newest frame is 1.1 to 3.3 s old when `layout` has to decide: 57
  to 172 mm of travel at `caution`.
- **[inference]** The error of a stop corrected by fixes, at `caution`:
  - the box end: 2 mm at the median, 10 mm at the 95th percentile, 68 mm at
    worst, measured on stills of standing cars (section 1, part 2);
  - the frame's time: the camera's delay of 112 ms is not in `captured_at`,
    6 mm;
  - the speed error over the travel since the frame: 3 to 15 % of 57 to
    172 mm, 2 to 26 mm;
  - together about 10 to 40 mm. At `clear` the two travel terms double.
- **[fact]** Running every 2.2 s cost the classifier about a tenth of its
  frame rate, widened the spread of the service delay from 51 to 124 ms and
  added 6 °C on a processor that already reaches 100 °C (section 1, part 1).
  **[inference]** 124 ms is 6.5 mm at `caution` where 51 ms is 2.7 mm. That
  spread goes into every stop at every sensor on the railroad, the far-sensor
  stop included.
- **[fact]** The car detector missed 6 of 296 cars, and a miss on a standing
  car can repeat on every run. No figure exists for boxes on moving cars, for
  hands, or for another day (section 1, part 2).
- **[fact]** Nothing ties a box to a block or a train, a box maps to a block
  only between that block's sensors on one traced track, and no bus row
  carries L0 (section 1, parts 3 and 4).

##### (d) Measuring after the stop

- **[inference]** #133's own finding is a per-decoder quantity: the time from
  the sensor's report to the braking taking hold, about 0.3 s for three
  decoders and about 0.8 s for the fourth. Learned per decoder from measured
  stops, it removes both the speed term and the decoder's own.
- **[inference]** The train stands, so the rate does not matter. One run in
  11 s is enough.
- **[inference]** The row is the better instrument for one train: within
  1.2 mm, on a named track, with the train known from the request. L0 covers
  every standing train in one run, but needs the mapping from a box to a
  block that does not exist.
- **[fact]** The row is an HTTP call with one caller, control's stop test,
  which is not an app (section 1, part 4). **[inference]** For an app to use
  it, the measurement must be on the bus in railroad terms: the head so many
  mm past a named sensor.
- **[inference]** It fits the maintainer's principle: it adapts from normal
  running, as the speed curve does from passes. The decoder's record is where
  passes are kept and is a natural home (`docs/store/LAYOUT.md:300–358`).
- **[inference]** The simulator would publish none, as it publishes no pass.

##### (e) The train's length

- **[inference]** How much the stop depends on the length. With a few marked
  places, the length only picks the place, so an error matters near the
  boundary between two places. With the middle-of-the-block rule, half the
  error.
- **[inference]** What a length that is too short does: the tail stands over
  the entry sensor. The sensor shows it, since it still reads `occupied` when
  the train stands. A length that is too long sends the train to a later
  place or to the far sensor, which harms nothing.
- **[inference]** A train's length can be measured from sensor readings
  alone, which `layout` already has. During a pass the speed is the block's
  length ÷ the pass's time, with the report delay cancelled. The entry sensor
  reads `occupied` from head to tail. So the length is block length × time
  occupied ÷ time of the pass, less the sensor's reach at both ends. For a
  train of 600 mm at `caution` the sensor is occupied for 11.5 s. Four edges
  each good to one frame of 85 ms give 1 to 1.5 %, 6 to 9 mm. The train is
  the move's, so no identity is needed. Not tested, and it needs the tail's
  reach measured.
- **[inference]** A row over a standing train, from tail to head, would give
  the same from one frame. 500 points, 1000 mm at 2 mm, take about 0.75 s of
  classifier time by the box's figures (54.3 + 500 × 1.396 ms).
- **[inference]** Both need less than the car detector does, and both exist
  in part. So the car detector is the third choice for length, and useful as
  a check on the other two.

### 3.4 What a stop short of the far sensor does to the present rules

A train moves out of block X over transit T into block Y. It enters Y past
Y's entry sensor and stops with its head short of Y's far sensor.

#### When the move ends, and when X and T are released

- **[fact]** X is released when X's exit sensor has read `occupied` then
  `clear` and the head is in Y. T is released when Y's entry sensor has read
  `occupied` then `clear`: the whole train is in Y. Neither uses the far
  sensor (`docs/GOALS.md:192–197`; `src/tc49/lib/following.py:61–105`).
- **[fact]** The dispatcher ends the move at the first of two readings: the
  whole train is in, or the far sensor reads `occupied`
  (`src/tc49/dispatcher/table.py:1369–1404`).

Where the tail clears the entry sensor, **[inference]**:

- The dispatcher needs no change. The move ends and T is released when the
  entry sensor reads `clear`, before the train stands, as happens today for
  any train shorter than its block.
- `layout` does need one. Its arrival is the far sensor settling `occupied`
  (`docs/layout/README.md:534–538`). With no reading there the move stays
  outstanding, the arrival allowance runs out, and the train is listed as
  overdue (`:692–727`). The stop at the stopping place must be an arrival.

Where the tail still stands over the entry sensor, **[inference]**. This happens
with a long train, a roster length that is too short, or a stopping place too
near the entry sensor.

- Neither reading comes. The move never ends, the request does not complete,
  and the train counts as moving, so a drain does not end
  (`src/tc49/dispatcher/table.py:416–454`).
- Today the far sensor ends that move, and T stays occupied until the train's
  next move (rails49/control#1165, rule 12).
- So something must say that the train stands at its stopping place. There
  are two ways.
  - A sensor at the stopping place, read by both apps as the move's far
    sensor. The order rule keeps its form: exit, entry, then the sensor the
    train stops at. Rule 11 becomes "stops at the sensor of its stopping
    place", with the block's far sensor after it.
  - `layout` says so on the bus, as it says `move_withdrawn`. This is the
    only way under (a) and (c), where only `layout` knows the train has
    stopped. The dispatcher would then follow a train partly on `layout`'s
    word. GOALS.md has it follow by sensors
    (`docs/GOALS.md:186–188`), and section 5 counts each such statement as
    one more thing the two apps must agree on.

#### The next departure

- **[inference]** Onward, out through the far end. X's exit sensor in rule 7
  is then Y's far sensor. It reads `clear` at the grant, then `occupied` and
  `clear` as the train leaves. Rule 7 covers that as written.
- **[inference]** The train stands short of its signal. The aspect reaches a
  train `layout` drives with the grant, so nothing changes for it.
- **[fact]** Today a train that has reached its block's far sensor is not
  known to be short of it, so a reading at the next block's entry sensor
  counts as that train (`docs/GOALS.md:204–209`). That is the case of
  rails49/control#1490. **[inference]** A train at a stopping place is short
  of the far sensor until that sensor reads `occupied`. If the rule is
  extended to it, a departure from a station stop gets the protection of
  rails49/control#1492, and its move can be taken back before the far sensor.
  `layout` deletes its record of the move at the arrival today
  (`docs/layout/README.md:536`), and would have to keep what says the head is
  short.
- **[fact]** Back out through the entry end. The move waits until the whole
  train is in, "or the far sensor has read occupied if the train stopped there
  first", and `layout` holds it until the train's `0.0`
  (rails49/control#1165, rule 8 as amended). **[inference]** "Stopped there"
  must then read "stopped at its stopping place".
- **[inference]** Passes. A train that brakes before the far sensor gives no
  pass, since its speed changed. Today every arrival can give one, because
  the braking starts after the far sensor's report. Station blocks would stop
  feeding the speed curves for calling trains, unless a pass is timed to the
  sensor at the stopping place, which needs its distance from the entry
  sensor.

#### A reading at the far sensor while the train stands short of it

- **[inference]** While the train runs in, the far sensor's first `occupied`
  report must still brake it. That is a train that missed or overran its
  stopping place. The far sensor stays the last stopping place for every
  train, as the signal is on the prototype.
- **[fact]** Once a train stands, a reading at its move's far sensor is
  explained today: "where the train stands or will stand"
  (`docs/GOALS.md:444–445`).
- **[inference]** After the change that sensor is not where the train
  stands. Two answers are possible.
  - Explained by any train that occupies the block, as for a placed train.
    Nothing is disputed. Something set down between the train's head and the
    far sensor is not named. It is in that train's own block, and no other
    train is sent there.
  - Unexplained. The block is disputed until the sensor reads `clear`, and
    the train is granted no move out. A hand over a station block's far end
    then holds a departure. Hands over the layout are frequent.
- **[inference]** A reading at a stopping place's sensor with no train in the
  block makes the block read occupied, and nothing is granted into it. The
  dispatcher's check takes the block from the sensor's name
  (`src/tc49/dispatcher/table.py:398–414`). That is the right result, and it
  watches a point in mid-block that nothing watches today.

#### What `fits` should mean

- **[fact]** Today a train fits a block when it is no longer than the
  distance between the sensors (rule 13; `src/tc49/dispatcher/routing.py:41`).
- **[inference]** For a stopping place a second test is needed: the place
  serves a train when the train's length, plus the sensor's reach and a
  margin for the stop's error, is at most the distance from the entry sensor
  to the place. Otherwise the tail stands over the entry sensor.
- **[inference]** For the middle-of-the-block rule the tail is
  (block length − train length) ÷ 2 past the entry sensor. With a reach of
  21 mm and an error of 30 mm the block must be about 100 mm longer than the
  train. A longer train goes to the far sensor.
- **[inference]** A train at the far sensor stands with its head up to a
  stopping distance past it. So the dispatcher can see a train whole in the
  block up to about block length + stopping distance − reach − error. Today's
  test is tighter than what the sensors can show, by about that stopping
  distance.

#### The proposed block definition

The maintainer's proposal (rails49/control#1598, comment of 2026-12-09): a
block is the track between sensors A and B plus a braking section at each end.
A train is completely within the block when it is within all three. The inside
is divided by use.

- **[fact]** The layout document already holds the three lengths: `length`
  between the sensors and a `stopping` distance per end. What is new is that
  `fits` counts the braking sections, and that the inside gets parts with
  uses.
- **[inference]** The limit is what a sensor can show. "The whole train is in"
  is read when the tail passes the entry sensor. A train that uses the
  entry-side braking section leaves that sensor `occupied`, and no reading
  ever releases the transit. The entry-side section can count towards `fits`
  only if something else says the tail is clear of the points. Three things
  could:
  - a sensor at the block's end;
  - the train's length and its stop position. The roster's lengths are often
    wrong, and this would release track on arithmetic;
  - the car detector's boxes. That releases a lock because no box was seen
    there. Boxes leave 2 to 4 % of car length uncovered (section 1, part 2),
    and section 5 assumes a car detection releases no lock.
- **[inference]** One sensor per end does three jobs today. It says the head
  is in and the tail is in. It starts the braking, so it must sit a stopping
  distance before the block's end. And it is one end of the length a pass is
  timed over. The first job belongs at the block's end and the second before
  it, which is why the stopping distance exists. The proposal amounts to
  giving a block an extent and several watched points inside, each with its
  use: an end of the block, the start of the braking for an end, a stopping
  place, a timing point.

What it would change:

- **[inference]** The layout document. `length` is read for the fit check and
  for passes (`src/tc49/layout/interface.py:3717`), and the speed curves
  depend on it being the distance between two watched points (ADR-0099,
  Consequences). A block would hold its points, each with a distance along
  the block and a use. A sensor's address is `<block>.<end>` in BUS.md and
  SENSORS.md, with `A` or `B`, and that form would grow.
- **[inference]** The dispatcher. A move's three sensors become: the end of X
  the train leaves by, the end of Y it enters by, and the sensor it stops at.
  The explained-reading lines 3 and 4 are written for two sensors per block.
  `fits`, `no_fit` and rule 13 are restated. The deadlock argument assumes a
  waiting train holds no transit another train could need
  (rails49/control#1165, rule 20), so the
  test that the tail is clear stays the condition.
- **[inference]** `layout`. Which sensor brakes a train; the arrival; the
  case of a head that comes in while the sensor it would stop at already
  reads `occupied` (`interface.py:3588–3609`), where a second sensor further
  on now exists; which two points a pass is timed between.
- **[inference]** The simulator reports each point between its two fixed
  delays, and still has no train lengths. The editor draws and sets the
  points.

To decide before any of it is built:

1. Whether a block's end is watched by a sensor, or stays a rule for the
   layout owner that the software cannot check.
2. Whether a stopping place is a sensor both apps read, or a distance only
   `layout` knows. The second needs a new statement from `layout` to the
   dispatcher.
3. What `length` is, and what `fits` compares, for each direction of entry.
4. Who picks the stopping place for a move. Either both apps work it out from
   the layout document and the roster through one function in `lib`, or one
   app says it with the grant. The two apps can hold different lengths for a
   train between builds (ADR-0092).
5. What an `occupied` reading means at a sensor beyond the stopping place of
   a train that stands in the block: explained, or a dispute.
6. Which trains use a stopping place: by the train's kind, by the block, or
   by the request. A train with a further grant is carried through today
   (`docs/layout/README.md:624–632`) and must not stop there.
7. Whether the stopping distance stays one number per end with two meanings.

### 3.5 Recommendation

**[inference]** A sensor at the stopping place should do the stopping, (b1).
The car detector takes no part in stopping the train.

Why (b1):

1. It is the one mechanism already measured on a layout, and it meets the
   need. A sensor in mid-block stopped one train within 4 to 8 mm and three
   decoders within 8 to 10 mm at one speed (#133), against about 30 mm
   needed.
2. It keeps the form of the present rules. The sensor the train stops at is
   the move's far sensor for both apps, and the dispatcher goes on following
   trains by sensor readings alone.
3. It needs nothing from the user beyond placing a point: no measuring run
   and no correction set by hand.
4. It works with any detector that can watch a point, and needs no change in
   the service.
5. The speed curve's error reaches it over 50 mm only. In (a) the same error
   acts over the whole run from the entry sensor: 10 to 135 mm.

With it:

- A few fixed stopping places per station block and direction, each for
  trains up to a length, as the prototype's boards are. Not the middle-of-
  the-block rule, which needs a stop at any distance.
- The far sensor stays the last stopping place for every train.
- Second, (d): the head's rest position after each stop, on the bus, and the
  time from report to braking kept per decoder. It takes out the 22 mm speed
  term and the 17 to 50 mm of a decoder, and comes from normal running. It
  can be left out: at one arrival speed (b1) alone is within about 10 mm for
  decoders that are set up.

The car detector's part:

- None in the stopping. At one run in 11 s a train crosses a block between
  two runs. At one run in 2.2 s, used to correct (a), the stop is within 10
  to 40 mm at `caution` at best. That is worse than (b1), needs the whole
  mapping from a box to a train, and slows the classifier that every other
  stop depends on.
- Beside it, two uses that can wait. A check of a train's length, to name a
  roster entry that is off by a car. And later a source for (d) that covers
  every standing train in one run. For length, sensor timing comes first: it
  needs no mapping and no new input.

Order:

1. The decisions listed in 3.4. The block definition comes first, since it
   changes the same document and both apps.
2. The measurements below.
3. Stopping places in the layout document and the editor.
4. The rule that picks a place, the dispatcher's reading rules, and
   `layout`'s braking, arrival and pass.
5. The rest position on the bus, and the correction per decoder.
6. A train's length from sensor timing, compared with the roster. The car
   detector as a check after that.

What waits on what:

- **[fact]** rails49/detector#107 is about the car detector's settings and
  its errors per sensor, and is blocked on labelled frames from the box's
  camera. **[inference]** Steps 1 to 5 use no car detector and do not wait on
  it. Only the car detector's part of step 6 does, and it also waits on a way
  to tie a traced track to a block (section 1, part 3).
- **[inference]** Step 4 waits on the decisions of step 1.
- **[inference]** Step 5 waits on a bus row for the measurement, which is a
  change to BUS.md and to the publisher.
- **[fact]** Setting up each locomotive's decoder, its own momentum off, is
  separate work (rails49/.github#116; `docs/GOALS.md:354–361`).
  **[inference]** It removes the largest single error in #133 without
  anything here.

What to measure first on the real layout. Each needs a person watching, and
the first two use the stop test and the row as they are:

1. Stops at a sensor in mid-block, 30 at `caution`, with trains of at least
   two lengths, at stopping distances of 50 mm and one longer. #133 has three
   stops per cell.
2. The sensor's reach behind a tail: how far past the tail the entry sensor
   still reads `occupied`. Only the head's 21 mm is measured. It sets the
   margin for the tail standing clear.
3. The speed run against the speed asked, per train and load, from the passes
   already published. It says how wrong (a) would be.
4. A train's length from sensor timing, against a ruler, for three or four
   trains.
5. The classifier's frame rate on the box with six to ten more sensor points.

What would change the recommendation:

- Speeds within about 2 % of the speed asked across loads. Then (a) is within
  7 mm over 350 mm, needs no added sensors and can stand a train in the
  middle of any block. It still needs `layout`'s statement to the dispatcher.
- A railroad whose detector is not a camera. Each stopping place is then
  hardware, and (a) from the entry sensor may be accepted with its error.
- A wish to stand every train in the middle whatever its length. Then (b2).
- A car detector measured at several runs a second on the box, with box ends
  as good on moving cars as on stills. It is then a sensor publisher, as
  section 5 says. The sources put its ceiling on the box at about one run a
  second.
- The 30 stops showing a spread at a mid-block sensor much wider than 8 mm.

Not established:

- The tolerance a real driver is held to at a stopping place. The 30 mm is my
  judgement from the size of a coach and the spacing of the boards.
- The sensor's reach behind a tail.
- Whether the speeds below the speed asked in #133 are the curve's error, or
  a speed not yet steady on a block of 414 mm.
- The errors of (a), (b2) and (c). They are computed from #133, the hardware
  sheet and section 1, not measured.
- Boxes on moving cars, and how large the roster's length errors are.
  rails49/control#1598 gives no figure.
- Whether a row request holds up the sensor readings while it is scored.
- The prior-art sources were not read again here.

## 4. Further uses of the car detector

The question: beyond the two uses studied elsewhere in this note, what else could `control`
do with the car detector, and which of it is worth doing?

Words. "The car detector" or "L0" is the network in `rails49/detector` and its list of
boxes per frame. "Sensor reading" is what arrives on `tc49/layout/sensor` for a
`<block>.<end>` today. GLOSSARY.md's Detector is whatever reports on sensors and is not
used here for the new source.

Out of scope here, and named only where an idea depends on them:

- stock standing where no train is recorded, placements longer than their block, and
  comparing placements with the camera at start-up (L0 against the lock table);
- stopping a train in the middle of a station block.

Read on 2026-12-10 from the local checkouts as they stood, not pulled: `control` 9009e208,
`occupancy-service` addeaef, `occupancy` 53d95fe, `detector` 9bded73, `r49` d02b96f,
`.github` 72567f4. Issues were read through `gh`. Paths are relative to `control/` unless a
repository is named. Each claim is tagged **[fact]** (read off the source named) or
**[inference]** (my reading, or arithmetic done here). Figures for the car detector are
those of section 1 of this note and are cited as "section 1".

### 4.0 What every idea meets

#### What L0 can deliver

- **[fact]** Rate. One L0 about every 11 s on the box today. The frame behind it is about
  1.1 s old when it goes out and about 12 s old before the next. The fastest setting
  measured is one run every 2.2 s; it cost about a tenth of the classifier's frames, doubled
  the spread of its delay and added 6 °C (section 1; rails49/occupancy-service#13).
  **[inference]** In N a train at 30 scale km/h runs 52 mm/s: about 0.6 m between two runs
  at 11 s, about 115 mm at 2.2 s.
- **[fact]** Errors. On 9 held-out images: 6 of 296 cars missed, and 23 of 310 boxes that are
  not a car's main box. 19 of the 23 are a second box on a car that is there, 4 are on no
  car. No figure exists for the same scene seen twice, for hands over the layout, or for
  another day (section 1; release notes of `model-2026-12-10b`). **[inference]** A miss on a
  standing car may repeat on every run for as long as the car stands.
- **[fact]** One class, `stock` (`detector/SPEC.md:127`). **[inference]** A hand, a tool or
  the styrofoam block of #1490 is nothing the car detector is trained to report. No idea
  below can claim to see an obstruction that is not stock.
- **[fact]** No identity, no front, no locomotive, no speed (`detector/SPEC.md:73-79`).
- **[fact]** Position. A matched box's ends are within 2 mm at the median and 10 mm at the
  95th percentile, with rare cases to 68 mm. One scale per archive holds to about 1 % on the
  reference plane and is up to 6 % off on another level (section 1).
- **[fact]** Mapping. The archive holds sensors as named points and tracks as lines with no
  name. A turnout or a crossing is not traced (`r49/FORMAT.md` § Track). A box maps to a
  block only between that block's two sensors on one traced track: 12 of 15 blocks in the
  corpus copy of one layout (section 1). **[inference]** Where a trace carries a sensor, a
  box on that trace also has a position "x mm from `<block>.<end>` along the track". That
  covers track beyond a sensor, without saying where the block ends.
- **[fact]** Delivery. `control` has no bus row for L0. The service publishes each L0 once on
  its own topic, not retained, with no repeat, and nothing while track power is off
  (section 1). **[inference]** A consumer cannot tell "no cars" from "no run" until a row
  for it meets OPERATING.md's rule that silence is observable
  (`.github/docs/OPERATING.md:53-55`).
- **[fact]** rails49/detector#107, which blocks #1598, scores "false clear and false
  occupied per sensor" and states "Errors away from a sensor cost nothing".
  **[inference]** So the figures most ideas below need (errors away from sensors, on the
  same scene twice, with hands) are on no list today.

#### What an idea may cause

**[fact]** ADR-0098 sorts a reading by what acting on it would cause. A train slowed or
stopped "stands for a while and runs on". A move ended, a block disputed or track released
changes the lock table, "and track released under a train is not given back by the next
reading" (`docs/adr/0098-…md`). **[fact]** OPERATING.md adds: "Every report is believed. No
plausibility check, no second detector, no retry", and "A person is never refused"
(`.github/docs/OPERATING.md:51-52`, `:70`).

Each idea below names the weakest of these that still gives its benefit:

- display only: a page draws it, and no app keeps or acts on it;
- a warning to a person: a retained row that a page shows, with nothing out of use;
- a dispute: no train is sent into the block until it ends;
- a stop: a train is slowed, stopped or made to wait.

**[inference]** No idea below releases track, ends a move, places a train or removes one.
##1165 rule 1 gives the last two to a person only, and ADR-0098 puts the first two beyond
what a source with these errors can carry.

#### The cases GOALS.md lists as not guarded

**[fact]** GOALS.md:485–545 lists thirteen cases. **[inference]** What L0 could add to each:

| Case (GOALS.md) | What L0 could add | Where |
| :--- | :--- | :--- |
| A train lifted off or pushed off its sensor (:487) | A train recorded in a visible block with no stock seen there | 4.8 |
| A train reversed on a throttle with its tail still out (:490) | Stock on a transit no train holds. Transits have no mapping. | out of scope; 4.13 |
| Cars left between sensors (:493) | Stock where no train is recorded; a train shorter than it was | out of scope; 4.3 |
| Entry and far sensor `unknown` in turn (:494) | Nothing in time. The overdue stop stays the guard. | 4.4 |
| A `clear` between two cars for the clear hold (:499) | A count of such frames per sensor, after the fact | 4.7 |
| A train driven from a throttle the app does not know (:503) | Stock seen moving with no move granted; needs boxes matched between runs | 4.2 |
| Something on the entry sensor of the block granted into (:504) | Nothing: not stock, too slow, and it would weigh L0 against a reading | 4.16 |
| Something on the far sensor (:510) | The same | 4.16 |
| A train stopped by a false reading with its tail on the turnout (:516) | Stock on the points before they are thrown | 4.13 |
| An entry or exit report shorter than the confirm time (:521, :527) | Nothing: the two apps read one sensor differently | none |
| A sensor that gives no report as a train passes (:533) | A count per sensor, after the fact | 4.7 |
| A dispatcher restart after a take-back (:541) | Nothing | none |

### 4.1 A train's length, measured

What it does. When a train stands with all of it on visible track of one block, the
boxes on that block's track give its length, from the first box end to the last. The page
shows that figure beside the roster's length and marks a train whose two lengths differ by
more than about one car. The person who keeps the roster benefits, and through a corrected
roster the dispatcher's length rule does.

- **[fact]** A train's length is the sum of its cars and is never authored
  (`docs/store/LAYOUT.md:481-492`). The dispatcher refuses a route through or into a block
  shorter than that (`src/tc49/dispatcher/routing.py:41`).
- **[fact]** #1598: the roster's lengths "are hard to keep right and are often wrong". In
  #1529 the roster listed a car the locomotive did not pull: 243 mm more than the 103 mm
  locomotive.
- **[fact]** On the held-out images, 39 of 46 labeled trains have every car found by a box
  of its own. For those the summed box lengths differ from the labeled length by a median of
  2 % and at most 25 % (section 1).

What it needs from L0.

- Rate: 11 s does. The train stands.
- A miss: a missed car in the middle changes nothing if the length is taken from the first
  box end to the last. A missed car at either end makes the train short by that car.
  **[inference]** At 2 % per car that is about one stand in 25. A miss on a standing car may
  repeat, so more runs at one stand do not correct it. A stand in another block may.
- A phantom on no car: it lengthens the train only if it lies on the same track at the
  train's end. 2 of the 4 seen lie within one gauge of a track (section 1).
- A second box on a car: no effect on a length taken end to end. It changes a count of cars.
- A hand: it hides cars for some seconds. **[inference]** Taking a length only when two
  runs in a row agree covers a hand at either rate.
- Accuracy: enough to see a car too many or too few, not to settle a millimetre.
  **[inference]** With 2 % from the boxes and 1 % to 6 % from the scale, a 500 mm train
  measures within 10 to 40 mm. #1529's other figure, a 103 mm locomotive against a 102 mm
  block, is beyond it.
- Coverage: blocks whose two sensors lie on one trace, and trains with no end at a tunnel
  mouth. A train with one end hidden measures short.

What it may cause. Display: the measured length beside the roster's. At most a warning.
**[inference]** It should not replace the roster's length. #1529's decision is that "the
roster's length is what the dispatcher plans with", and a measured length that differs from
stand to stand would refuse and accept the same request on different days.

Which app, and what first. The page can do it with no app: it reads the allocation, the
roster and the new row. As a retained warning it is the dispatcher's, which holds the lock
table and the lengths (section 5, D1). First: L0 on the bus in railroad terms (P1), boxes
grouped along a track (P2), and a group tied to the train recorded in its block (P3). No
change to the archive is needed for blocks whose sensors share a trace.

A cheaper way. For one car, the ruler of occupancy's editor measures through the same
scale by hand (`occupancy/SPEC.md` § The ruler). Nothing checks a roster's make-up today
except a person looking.

Verdict: worth doing, as a check. It answers the problem #1598 names, the train stands
so 11 s is enough, and a wrong figure costs a mark on a page. Replacing the roster's length
is not worth doing.

### 4.2 Which roster train a group of boxes is

What it does. It gives a group of boxes a train's name, so that 4.1, 4.3, 4.4, 4.8 and
4.9 can speak of trains.

- **[fact]** L0 has no identity and no locomotive class. #1598 lists the question as open.
- **[fact]** The lock table is the one record of where trains are (GOALS.md:183–185).

Three ways, judged.

- By the lock table. The boxes on the track of block B are the train recorded in B, while
  one train is recorded there and it stands. **[inference]** This is the only way that
  holds. It needs no figure from L0 beyond the mapping to a block.
- By length. **[inference]** Not usable. The roster's lengths are the figures in doubt
  (4.1), and a length good to a few percent does not separate two trains of similar length.
- By following boxes from a known placement. **[inference]** Not at 11 s: a train runs
  about 0.6 m between runs. At 2.2 s a locomotive at 30 km/h moves about 115 mm, about its
  own length in N, so its boxes in two runs barely overlap or do not. A match would rest on
  order along a trace, which breaks at every turnout (not traced) and at hidden track.

What it may cause. Nothing by itself. Stock in a block with no train recorded stays
stock with no name: "Cars left behind are not a train" (#1165 rule 1). **[inference]** For
"place a train whose position was lost" (#1598) L0 can show which blocks hold stock. Which
train it is stays the person's word, given by a placement.

Verdict. The lock-table rule is worth doing, as a prerequisite (P3). The other two are
not worth doing.

### 4.3 A train that has lost cars

What it does. A train that parts leaves cars behind. Two signs are within reach: cars
standing in a block the train has left, and a train that measures shorter at one stand than
at its last. The second also holds when the cars were lost on hidden track. The person
running trains benefits.

- **[fact]** "Cars left between sensors" is a listed limit (GOALS.md:493; #1165).
- **[fact]** Real railways check that a train is complete by its tail signal or by detection
  along the whole train. No model-railroad program in the sources read checks that a train
  has all its cars (prior-art section, 3.1 and 3.2).
- **[fact]** For 219 coupled pairs the gap between the two boxes' facing ends is within
  10 mm for 212, with extremes of a 30 mm overlap and a 51 mm gap (section 1).

What it needs from L0.

- Rate: 11 s does for both signs. The stock stands. Watching a gap grow while the train runs
  needs boxes matched between runs (4.2), and is not needed: after one run the gap is
  longer than any coupling.
- A miss: a missed end car reads as a lost car. **[inference]** About one stand in 25
  (4.1). That is too often for a warning on one stand. Two stands in a row that agree are
  rarer, and delay the warning by one move.
- A phantom, a second box: as 4.1.
- A hand: as 4.1.
- Coverage: the first sign needs the left block visible. The second needs both stands
  visible.

What it may cause. Display at first: the page shows the length at each stand. A warning
once the miss rate on the box is known. The first sign belongs to the use studied elsewhere
(stock where no train is recorded).

Which app, and what first. As 4.1, plus a kept figure of each train's last measured
length. **[inference]** That is the dispatcher's if kept, since it follows a train from
block to block.

A cheaper way. None found. The sensors see a point at each block end and nothing
between.

Verdict: worth doing later. It follows from 4.1 at little further cost, and the miss
rate decides whether it can warn.

### 4.4 A train that has stalled

What it does. A train that `layout` is driving, whose boxes lie in the same place on two
runs in a row, is named for a person before its arrival allowance ends. The person running
trains benefits, and so does a motor that would otherwise push against something.

- **[fact]** A train that does not arrive within its allowance is stopped and listed as
  overdue (section 5, L17). The allowance is one figure for the installation, 60 s by
  default and 5 to 600 s (`src/tc49/lib/settings.py:96`; `src/tc49/lib/inventory.py:201`).
- **[fact]** In #1490 the allowance was 600 s. The locomotive reached the obstruction and
  "was driven at 30 km/h until power was cut", pushed the obstruction into a standing train
  and derailed (#1490, comments of 2026-12-02). **[inference]** From the times given there
  it pushed for two to three minutes.
- **[fact]** Locomotives stall in ordinary running: #1555 records passes of 33 s and about
  90 s, where the same locomotives' other passes at those settings ran two to four times as
  fast.

What it needs from L0.

- Rate: at 11 s the answer comes after 11 to 22 s, against a default allowance of 60 s. At
  about 2 s it comes after 4 to 5 s. **[inference]** At 11 s it adds little unless the
  allowance has to be long.
- A miss: no boxes, so no statement. The rule speaks only when it sees the same boxes in
  the same place twice.
- A phantom, a second box: no effect, unless one stays where the train stood after the
  train has gone. That is not measured.
- A hand: it hides the train, so no statement.
- Accuracy: 10 mm is enough. **[inference]** A train crawling at 18 mm/s, the speed of a
  stalled pass in #1555, still moves 40 mm in 2.2 s and reads as moving.
- Coverage: only while the train is on visible, mapped track. On a turnout or on hidden
  track there is no statement, and the overdue stop stays the guard.

What it may cause. A warning. A stop is allowed by ADR-0098, but an overdue stop does
not clear by itself: use resumes when "a person drives it to its sensor, places it or
removes it" (`.github/docs/OPERATING.md:82`). **[inference]** So a false one costs a
person's act, and the warning should come first.

Which app, and what first. `layout`: it owns the clock, the speeds and the overdue stop,
and knows from `_position` which block the train left (section 5, 5.2). First: P1 and P3.

A cheaper way. A shorter arrival allowance is a setting today. **[inference]** An
allowance per move, from the block's length and the speed asked, would need no camera.
`layout` reads block lengths (section 5, 5.4), and no length is held for a transit
(`docs/store/LAYOUT.md:130`). Neither sees a stall before the expected run time has passed.

Verdict: worth doing later. The gain depends on the rate. At one run in 11 s a shorter
allowance gives most of it.

### 4.5 Stock lying across the track or away from it

What it does. A box whose centre is away from every traced track, or whose long axis is
turned against the track's direction, is drawn in another colour for a person: a car that
has derailed and lies askew.

- **[fact]** occupancy keeps off-track boxes in L0 because one "may be a false positive, a
  derailment, a hand over the layout, or a car on unlabeled track" (`occupancy/SPEC.md`
  § Output encoding).
- **[fact]** A box's angle is within 2.7° for 95 % and 8.4° at most; its centre across the
  car is within 1 mm at the median and 8.9 mm at most (section 1).

What it needs from L0.

- Rate: 11 s does.
- A miss: nothing is drawn.
- A phantom on no car: each is drawn as off-track stock. 4 of 310 boxes on the held-out
  images are on no car.
- A hand: not measured.
- Accuracy: **[inference]** a car with one truck off the rails sits a few millimetres and a
  few degrees out, inside the error above. Only a car lying well across is seen.
- Coverage: turnouts are not traced, so a car on the leg the trace does not follow reads as
  off the track on every pass.

What it may cause. Display only. **[inference]** The false sources (turnouts, phantoms,
hands) are several and not measured, so it cannot warn.

Which app, and what first. The page. First: P1, with boxes that match no track passed on
and not dropped.

A cheaper way. The service's own page shows the live picture with L1 and L0 over it
(`occupancy/SPEC.md:102`). A person sees a car lying across the track in that picture.

Verdict: not worth doing in `control`. The live picture shows it today, and the cases
L0 could tell apart are the ones a person sees at a glance.

### 4.6 A cancel that stops a train which has just started

What it does. A person cancels a request just after its train has started from its
block's far sensor. The idea in #1598: L0 says whether the train has left its block, so the
cancel can stop it and release the route.

- **[fact]** `withdraw_wanted` takes a move back where "nothing has driven it since the move
  was acted on, or it runs short of its own block's far sensor" (`docs/BUS.md:353`). A train
  that stood at its far sensor and has started is neither, so "a cancel acts only at the
  next block's sensor" (#1440).
- **[fact]** #1440's decision: a placement on the train's own block stops it and frees the
  route, and "the person judges whether the nose stands on a point". "A cancel that stops a
  started train by itself needs the nose's position."
- **[fact]** A train's speed rises at 10 km/h per second unless its locomotive says
  otherwise (#1472, #1564).

What it needs from L0, and why L0 cannot give it.

- Rate: neither 11 s nor 2 s does. **[inference]** The nose of such a train stands at or
  past the far sensor, with the end's stopping distance left before the block ends. In N,
  10 km/h per second is about 17 mm/s², so a 50 mm stopping distance is used up about 2.4 s
  after the start. The newest L0 frame is at least 1.1 s old and a run comes every 2.2 s at
  best.
- Coverage: the archive does not say where a block ends (section 1).
- **[inference]** L0 could say where the train stands after `layout` has stopped it. The
  route would then be released on the car detector's word. A missed front car, or a box end
  that is 68 mm off, releases a route with the nose on the points, and the next train is
  sent over them. ADR-0098 names a release as the act that is not given back.

A cheaper way. Two exist. #1440's placement is built: one gesture, and the person
judges. **[inference]** And `layout` wrote every speed since the start and works in mm/s
through the speed curve (ADR-0099), so it can compute how far the train has run since it
started, against the end's stopping distance, with no camera.

Verdict: not worth doing with L0. It is too slow for the first seconds, and afterwards
it would release track on a source that misses 2 % of cars.

### 4.7 Sensor and classifier health

What it does. For each L0 run, each sensor's classifier result on that same frame is
compared with whether a box covers the sensor's point. A count per sensor (both say stock,
neither does, the classifier alone, the car detector alone) shows a person which sensors
disagree often. The frames where they disagree are kept for labeling. The person setting up
a railroad benefits, and so do both models.

- **[fact]** The service holds both results in the same pixels, and already has the test of
  a box over a sensor's point, for `combine_l0` (`occupancy-service/README.md:111-123`).
  L0 in `latest` carries the id of its own frame (`occupancy-service/LIVE.md:130`).
- **[fact]** The classifier's false occupied rate at a car's end is 45.65 %, 21 of 46
  (section 1). rails49/detector#107 wants false clear and false occupied per sensor on
  frames from the box's camera, and is blocked on labeled frames.
- **[fact]** occupancy's page can put the frame on screen into the archive
  (`occupancy/SPEC.md:118`).

What it needs from L0.

- Rate: 11 s does. The comparison is on one frame, so a moving train does not matter.
  **[inference]** It gives about 330 comparisons per sensor per hour.
- A miss, a phantom, a second box: each is a disagreement. The count does not say which of
  the two is wrong. A person labeling the frame does.
- A hand: the classifier reads `occupied` and no box is there. **[inference]** These are
  frames of hands, which the car detector's research note asks for as negatives
  (`detector/docs/research/yolo-detection-accuracy.md` § 6).
- Coverage: sensor points only, which is where rails49/detector#107 scores.

What it may cause. Display only, on a setup page. **[fact]** OPERATING.md:51: "Every
report is believed. No plausibility check, no second detector, no retry."
**[inference]** A count on a setup page leaves every reading as it is: it goes out, it is
believed, nothing is out of use. Listing a sensor on the band for a disagreement, or turning
it `unknown`, would be the plausibility check the rule excludes. With 2 % of cars missed and
a classifier that often reads `occupied` beside a car's end, it would also list sensors in
ordinary running. Whether a count is inside the rule is for the rule's owner to say
(section 5, "To decide" 2).

Which app, and what first. rails49/occupancy-service and occupancy's page. Nothing in
`control`: it "does not ask which one sent a report" (GLOSSARY.md, Detector). Nothing
has to exist first.

A cheaper way. None found. The per-sensor figures on the box are not measured.

Verdict: worth doing, outside `control`. It needs no mapping and no bus row, and it
produces candidate frames for the measurement the other ideas wait on.

### 4.8 A train recorded where no stock is seen

What it does. A train stands recorded in a block whose whole track the camera sees, and
no box lies on that track. The page marks the train as not seen. After track power comes
back, the first run is compared with the last one before the pause, and the blocks whose
stock changed are marked. The person running trains benefits: a train lifted off, pushed
along or moved while the power was off shows before it is sent.

- **[fact]** A train lifted off or pushed off its sensor "stays in the table and is granted
  its moves. The first sign is a train that does not arrive, or an `occupied` reading
  somewhere else" (GOALS.md:487–489).
- **[fact]** After a power loss "a person checks them against the layout before turning
  track power on … Nothing flags a restored train that is no longer in its block"
  (`docs/SYSTEM.md:698-706`).
- **[fact]** The service makes no run while track power is off, keeps the L0 from before the
  pause, and makes its first run about 1 s after power is on again if the pause outlasted
  the wait (section 1).

What it needs from L0.

- Rate: 11 s does.
- A miss: this idea gives "not seen" a meaning, so a miss counts. **[inference]** A train of
  one locomotive is missed in about one stand in 50, and the mark may then stay for the
  whole stand. A train of several cars is marked only if every car is missed.
- A phantom, a second box: they hide an absence only at that place.
- A hand: it marks trains under it until the next run.
- Coverage: the visible stretch of each block must be known (P4). A block with hidden track
  can never be marked.

What it may cause. Display, or a warning. **[inference]** Not a dispute: a dispute is an
`occupied` reading no train explains (GLOSSARY.md, Disputed). Not a removal (#1165
rule 1). Not a refusal to start the train: that would hold a train for as long as a miss
repeats.

Which app, and what first. The page as display. The dispatcher if it is a retained
warning. First: P1, P3 and P4. The comparison is the one studied elsewhere, read in the
other direction, and should be built with it.

A cheaper way. A person looking at the layout, which SYSTEM.md asks for today.

Verdict: worth doing later, as part of the display (4.9). As a warning it waits for a
figure on how often a miss repeats.

### 4.9 Stock drawn on the panel

What it does. Along each block on the panel, a bar is drawn for each group of boxes,
placed by its distance from the block's sensors as a share of the block's length. A bar
under a train's marker is that train. A bar in a block with no train is parked stock, or
cars that are no train. A person sees where in its block a train stands, which sidings hold
cars, a train with no stock under it (4.8), and where an overdue train stopped. The person
running trains benefits, most of all one who is not beside the layout.

- **[fact]** The drawing is a schematic and holds no positions on the real layout
  (ADR-0018). The panel draws a train as a marker, an arrow and a dot, and "a person
  compares the dot with the train on the track" (`docs/ui/PANEL.md:686`).
- **[fact]** "Cars left behind are not a train" (#1165 rule 1), so nothing draws them today.

What it needs from L0.

- Rate: 11 s does for stock that stands. A moving train's bar is up to 12 s behind, about
  0.6 m at 30 km/h. **[inference]** The page should draw only bars that two runs in a row
  agree on, and leave a moving train to its marker.
- A miss: a gap in a bar, or no bar. A phantom: a bar where nothing is. A second box: none,
  bars merge. A hand: bars come and go for one run. **[inference]** All are tolerable where
  a person reads the picture and nothing acts on it.
- Accuracy: a share of a block's length on a schematic. The scale error does not show.
- Coverage: stock on a turnout has no place to be drawn (P4). A block with hidden track must
  be drawn as not seen, or an empty picture of it reads as free.

What it may cause. Display only.

Which app, and what first. The page. First: P1 and P2, and a row that says when the last
run was, so a stale picture is drawn as stale.

A cheaper way. The service's page shows the live picture with boxes
(`occupancy/SPEC.md:102`). It exists today. It names no block and no train.

Verdict: worth doing, once P1 exists. It has the weakest effect, tolerates every error,
and carries 4.1, 4.8 and 4.10 for a person without a rule in any app.

### 4.10 Which sidings and blocks are free of parked stock

What it does. The scheduler's generator, or a person planning, learns which blocks hold
no stock.

- **[fact]** A block's role and what it admits are advice to the generator (ADR-0046). The
  generator "does not know which blocks are out of use. Its requests wait in the list"
  (`.github/docs/OPERATING.md:96-97`).
- **[fact]** The dispatcher grants no move into a disputed block (section 5, D4, D8).

Judgement. **[inference]** If stock that no train explains disputes its block (the use
studied elsewhere), the dispatcher already withholds the grant and the generator's request
waits. A second feed to the generator would save only that wait. "Free" is also a statement
about what is not seen: it rests on no miss and on knowing what the camera sees (P4). For a
person planning, 4.9 shows it.

Verdict: not worth doing on its own.

### 4.11 Hidden track

What it means for the other ideas.

- **[fact]** A car the camera cannot see has no box. A car half inside a tunnel has a box
  from its visible end to the tunnel mouth. A car under a bridge is two boxes
  (`r49/FORMAT.md:231-234`; `occupancy/SPEC.md:318`).
- **[fact]** A sensor on hidden track "reads clear whatever is there", and occupancy plans
  no field for it (`occupancy/SPEC.md:61`). `control` lets a railroad take sensor readings
  from another source there (`docs/SENSORS.md:48`).
- **[inference]** Every statement that no stock is somewhere (4.8, 4.10, and "free" in the
  uses studied elsewhere) needs the visible stretch of each block. The archive holds no mark
  for it. Whether traces are drawn only on visible track is not stated in the format.
- **[inference]** A length taken with one end at a tunnel mouth is short (4.1). Two boxes on
  one car under a bridge do not change a length taken end to end.

A train that went in and has not come out. **[inference]** L0 says nothing while the
train is hidden. The lock table still holds the train, and the overdue stop is the guard, as
today. When stock appears at the far tunnel mouth, the lock table says which train is due
there; L0 does not follow it. The one thing L0 adds is the comparison of 4.3: the length
that went in against the length that came out.

Verdict. Nothing to build of its own. It is a prerequisite (P4) for every use that
reads meaning into an empty picture.

### 4.12 Speed from a box's travel between two runs

What it does. A train's speed is taken from how far its boxes moved between two runs,
beside `layout`'s `pass_timed`.

- **[fact]** `pass_timed` times a one-locomotive train between a block's two sensors at one
  steady speed. Both readings come through the same publisher, so its delay cancels
  (`docs/layout/README.md` § A pass timed). The classifier reads 9 to 12 times a second
  (section 1).
- **[fact]** L0's `captured_at` is when the frame reached the service. The camera's own
  delay, 112 ms at the mean and up to 188 ms, is not in it (section 1).

Judgement. **[inference]** At 11 s a train has run 0.6 m, often out of its block, so no
speed can be taken. At 2.2 s and 30 km/h the travel is about 115 mm. Two box ends, each
within 2 mm at the median and 10 mm at the 95th percentile, give an error of a few percent
to over 10 %, and the camera's delay adds about 2 %. A pass over a block of some hundred
millimetres, timed by a classifier at 10 readings a second, is at least as good, needs no
match of boxes between runs, and exists. Where a train stopped is measured by
`POST /live/row` to about 1 mm (rails49/occupancy-service#132).

Verdict: not worth doing.

### 4.13 Stock standing on points when they are thrown

What it does. Before a point moves, the newest L0 is checked for a box on that point.
If one is there the point is not thrown and the train that needs it waits, as for a point
that reports wrong. The person running trains benefits: no car is derailed by points moving
under it.

- **[fact]** The dispatcher grants a train no transit that conflicts with one its tail may
  be on, judged by the sensor behind it (#1504). Not covered: a train "stopped by a false
  reading of its block's far sensor, with its tail past the sensor of the block it left and
  still on the turnout" (GOALS.md:516–520), and a train reversed on a throttle with its tail
  on a transit the table then releases (GOALS.md:490–492).
- **[fact]** A hand throw on a locked transit is dropped, and is otherwise not guarded
  (section 5, D18; ADR-0068).
- **[fact]** #1504 was found by the exhaustive search, "with no bus", not on a layout.
- **[fact]** Real railways mark the point up to which a vehicle may stand near a turnout
  (prior-art section, 3.1).

What it needs from L0.

- Rate: 11 s does not do. **[inference]** The newest L0 is up to 12 s old, so the train that
  has just crossed still shows on the points, and each move after it would wait up to 11 s.
  At about 2 s the wait is one run at most.
- A miss: the point is thrown, as today.
- A phantom or a hand over the points: the point waits until a run shows it clear. That
  ends by itself.
- Accuracy: a box end within 10 mm for 95 %, against the distance from the point blades to
  where a car stands clear.
- Coverage: turnouts are not traced and `control` holds no position for one (section 1). The
  area of each point would be a new kind of label in the archive.

What it may cause. A train waits: nothing that moves is stopped. A weaker form is
display: the page shows stock on a point a person is about to throw.

Which app, and what first. **[inference]** `layout`: it writes the points and lists a
transit as set (section 5, L8), and it owns the clock that says how old an L0 is. First: P1,
the point areas of P4, a rate of about 2 s, and a measured rate of phantoms and hands.

A cheaper way. #1504's rule covers a tail that is on the sensor. For the rest none was
found without a camera.

Verdict: worth doing later, and low on the list. It has three prerequisites that nothing
else here needs together, and no incident on a layout is traced to it.

### 4.14 L0 kept in the bus record, for finding a cause afterwards

What it does. Each L0 is written to the recorder's file with every other message. After
an incident a person reads where every car stood at the last run before it. The person
looking for a cause benefits.

- **[fact]** The recorder subscribes `tc49/#` and writes one line per message
  (`src/tc49/recorder/__main__.py:41`). Its script prints the points and the trains that led
  up to a district trip, from sensor readings (#1426).
- **[fact]** The station's journal has overload lines on 2026-12-02, 12-03, 12-07 and 12-08.
  "Nobody read the recorder's file for them in time, so whether any was a train on a point
  set the wrong way is not known" (#1426, comment of 2026-12-09).
- **[fact]** In #1441 a train ran over a point that had not moved into a block where another
  stood. The only sign named a neighbouring block.
- **[fact]** L0 goes out on the service's own topic, outside `tc49/#` (section 1).

What it needs from L0.

- Rate: 11 s places each car within about 0.6 m of where it was. A faster rate is better
  and not needed.
- A miss, a phantom, a second box, a hand: a person reads the boxes beside the sensor
  readings and the lock table of the same seconds.
- Accuracy and coverage: whatever the camera saw. Boxes in pixels can be drawn over the
  archive's reference image, so no mapping is needed.

What it may cause. Nothing while trains run.

Which app, and what first. The recorder. First: L0 on a topic the recorder takes.
**[inference]** Since `control` speaks only its own bus language, that is a row in
`docs/BUS.md` (P1). In railroad terms the script can print stock per block. The cost in
file size is small: one list every 11 s, of 26 to 27 boxes on the frames of
rails49/occupancy-service#13, against a file that grows about 6 KB a second with the power
off (#1426).

A cheaper way. **[inference]** The frame itself would say more than its boxes. No part
of the service's README says it keeps frames, and keeping some would be a change outside
`control`.

Verdict: worth doing. It costs the least of any idea here and comes with P1.

### 4.15 Whether a train stopped at its far sensor stands inside its block

What it does. For each block end, the distance from the sensor to where the block ends
is compared with the end's stopping distance, and after a stop the place of the train's
nose is compared with the block's end. The person setting up a railroad learns which
sensors sit too near a turnout.

- **[fact]** #1165 rule 13: each sensor "sits at least a stopping distance in from the end
  of its block. The software checks the first and cannot check the second."
- **[fact]** #1175 check 3 asked for a list of blocks where that does not hold. "No list …
  was made" (#1175, closing note).
- **[fact]** `POST /live/row` gives a stopped train's nose within about 1 mm, on demand
  (rails49/occupancy-service#132). The archive does not say where a block ends (section 1).

Judgement. **[inference]** The car detector adds little here. The first comparison is
geometry in the archive, once it marks where a block ends (P4). For the second, the row is
finer than a box end. L0 would give the nose of every stopped train without a request per
stop, within 2 mm at the median and 10 mm at the 95th percentile, plus a shift of up to
about 20 mm far from the point under the camera.

What it may cause. A warning to the person setting up.

Verdict: worth doing later, and mostly not a use of the car detector. It follows from
P4, which 4.13 and the mid-block stop also need.

### 4.16 Telling an obstruction from an arrival

What it does. In #1490 an object on the next block's entry sensor read as the train
arriving, and the train ran into it. The maintainer's comment there proposes the car
detector, which "sees trains everywhere on the layout", as the wider answer.

- **[fact]** After spec #1492 one case remains: something on the entry sensor after the
  train's nose has passed its own block's exit sensor still reads as the arrival
  (GOALS.md:504–509).
- **[fact]** The object in #1490 was a styrofoam block.

Judgement. **[inference]** Three things stand against it.

- The car detector reports stock. For an object that is not stock the signal would be "the
  sensor reads `occupied` and no box is there". That weighs L0 against a sensor reading,
  which OPERATING.md:51 excludes, and it rests on a box not being seen.
- A reading acts on its first report or after the confirm time of 0.3 s. The newest L0 is
  1 to 12 s old.
- With 2 % of cars missed, a locomotive that is there and not seen would dispute its own
  arrival.

The other half of the comment, stock standing in the middle of a block, is the use studied
elsewhere.

Verdict: not worth doing.

### 4.17 Ranking

Ordered by what an idea gives against what it needs. "Rate" is the slowest rate that still
gives the benefit.

| # | Idea | Effect | Needs | Rate | Verdict |
| ---: | :--- | :--- | :--- | :--- | :--- |
| 1 | 4.1 Train length, as a check | display, then a warning | P1, P2, P3 | 11 s | worth doing |
| 2 | 4.14 L0 in the bus record | none while running | a topic the recorder takes (P1) | 11 s | worth doing |
| 3 | 4.7 Sensor and classifier health | display on a setup page | nothing; outside `control` | 11 s | worth doing, outside `control` |
| 4 | 4.9 Stock drawn on the panel | display | P1, P2; P4 for turnouts and hidden track | 11 s | worth doing once P1 exists |
| 5 | 4.3 A train that has lost cars | display, then a warning | 4.1, and P5 before it warns | 11 s | later |
| 6 | 4.8 A train recorded, no stock seen | display, then a warning | P1, P3, P4, P5 | 11 s | later, with 4.9 |
| 7 | 4.4 A stalled train | a warning, later a stop | P1, P3 | about 2 s | later |
| 8 | 4.15 Stopped inside its block | a warning at setup | P4 | 11 s | later; mostly not L0 |
| 9 | 4.13 Stock on points | a train waits | P1, P4, P5, P6 | about 2 s | later, low |
| 10 | 4.2 Identity by length or by following boxes | none | boxes matched between runs | neither | not worth doing |
| 11 | 4.10 Free sidings for the scheduler | advice | P1, P4 | 11 s | not worth doing on its own |
| 12 | 4.5 Stock across or off the track | display | P1 | 11 s | not worth doing in `control` |
| 13 | 4.12 Speed from boxes | none | boxes matched between runs | neither | not worth doing |
| 14 | 4.6 Cancel of a started train | a release | block ends; faster than 2 s | neither | not worth doing with L0 |
| 15 | 4.16 Obstruction or arrival | a dispute | a second detector | neither | not worth doing |
| | 4.11 Hidden track | | | | a prerequisite (P4), nothing of its own |

**[inference]** The three that give the most for the least:

1. The length check (4.1). It is the problem #1598 names. The train stands, so the rate the
   box runs today is enough. A wrong figure costs a mark on a page. It needs no change to
   the archive for blocks whose two sensors share a trace.
2. L0 in the bus record (4.14). It needs one topic and nothing else: no mapping, no error
   figures, no rule in any app. It serves the kind of incident that stayed unexplained in
   early December.
3. The count of disagreements per sensor (4.7), in the service. It needs nothing from
   `control`, and it produces the frames for the measurement that every idea with an effect
   above display waits on.

The display (4.9) comes next. It is the first reader of P1 that tolerates every error, and
it gives a person 4.8 and 4.10 with no rule in any app.

### 4.18 Shared prerequisites

**[inference]** Built once, each serves several ideas.

- P1. L0 on `control`'s bus, in railroad terms. A publisher outside `control`, with
  whoever holds the archive (section 5, 5.4), and a row in `docs/BUS.md`. Per box or per
  group: the sensor `<block>.<end>` it lies nearest along its trace, the distance from it in
  millimetres, the extent, and the time of the frame. The row repeats or carries a last
  will, and says when no run was made, so that an empty list is not mistaken for no run
  (OPERATING.md:53–55). Serves 4.1, 4.3, 4.4, 4.8, 4.9, 4.13, 4.14, and both uses studied
  elsewhere.
- P2. Boxes grouped along one track. Boxes on one trace whose facing ends lie within
  about 10 mm are one group. End distance alone does not do: 21 of 296 cars have an end
  within 10 mm of a car on another track (section 1). Serves 4.1, 4.3, 4.9.
- P3. A group tied to a train by the lock table. The stock on the track of block B is
  the train recorded in B, while one train is recorded there and it stands. If two apps
  need the rule it is written once in `lib` (section 5, option d). Serves 4.1, 4.3, 4.4,
  4.8 and the mid-block stop.
- P4. What the archive does not hold. Where a block ends past its sensor; the area of
  each point; which stretch of each block the camera sees; the join of two traces that are
  one block (3 of 15 blocks in the corpus copy of one layout). Serves 4.8, 4.9, 4.10, 4.11,
  4.13, 4.15, the mid-block stop, and every statement that track is free of stock.
- P5. Errors measured away from sensors. Misses and phantoms per car on the box's
  frames, on the same scene over many runs, and with hands over the layout.
  rails49/detector#107 as written scores at sensor points only. Serves every idea with an
  effect above display: 4.3, 4.4, 4.8, 4.13.
- P6. A run about every 2 s. Needed by 4.4 and 4.13 only. Every idea ranked above them
  works at the rate the box runs today.
- P7. A decision on what L0 may cause (section 5, "To decide" 1 and 2). 4.8 reads
  meaning into stock not being seen, and 4.7 puts L0 beside a sensor reading. Both are
  kept to display here so that neither waits on that decision.

### 4.19 Not established

- No figure exists for a miss or a phantom on the same scene seen twice, or under a hand.
  The rates used above ("one stand in 25", "one stand in 50") are arithmetic on the held-out
  figures and assume misses do not depend on a car's place in its train.
- Whether traces in an archive stop at a tunnel mouth, and so whether the visible stretch of
  a block can be read from the traces, is not stated in `r49/FORMAT.md`.
- How the car detector answers a hand, a tool or an object that is not stock was not found
  measured anywhere.
- Which bus row P1 becomes, and who publishes it, is open (section 5, "To decide" 4). The
  ideas above assume only that it exists.
- The share of roster errors that are a wrong make-up (a car listed that is not in the
  train) against a wrong figure for one car is not known. #1529 shows one case of the
  first. 4.1 can see the first kind and not a small error of the second.
- Whether the service keeps any frames beyond the newest, apart from the one a row request
  saves, was read from its README only.
- The tracker was searched by keyword, not read in full. Incidents used here: #1441, #1490,
  #1504, #1529, #1555, #1418 and #1426.
- The sibling repositories were read as checked out, without pulling.

## 5. Where the safety rules sit, and where the car detector's rules would sit

The question: `control` keeps its safety rules partly in `layout` and partly in
the dispatcher. Is that division still right before a second source of
occupancy information is added?

Words. "The car detector" is the network in `rails49/detector`, run by
`rails49/occupancy-service`. "Sensor reading" is what arrives on
`tc49/layout/sensor` for a `<block>.<end>` today. GLOSSARY.md's Detector
(GLOSSARY.md:678) is whatever reports on sensors, and is not used here for the
new source.

Read at: control `9009e208`, occupancy-service `addeaef`, detector `9bded73`,
r49 `d02b96f`, .github `72567f4`, all local checkouts as they stood on
2026-12-10, not pulled. Paths are relative to `control/` unless a repository is
named. Each claim is tagged **[fact]** (read in the code, a doc or an issue) or
**[inference]**.

### 5.1 Inventory

One row per rule. "On the layout" is folded into the rule's sentence. "Reads"
names the state the rule needs; state another app owns is marked with that
app's name.

#### Dispatcher

| # | Rule | Function | Reads | Owner |
| :--- | :--- | :--- | :--- | :--- |
| D1 | A request is refused when its train is unknown, not placed, on a transit, not at the origin named, or has no route that fits and avoids blocks out of use. No train starts on a refused request. | `dispatcher/dispatch.py:946–1064` `_on_request`; `dispatcher/routing.py:19–58` `candidates` | lock table, layout document, roster lengths, settings | DISPATCH.md; #1152, #1287 |
| D2 | A train standing in a block that is out of use or disputed is not launched. | `dispatcher/locking.py:135–168` `_launchable` | lock table, unknown sensors (`layout`) | ADR-0048, ADR-0100, #1165 |
| D3 | No lock is given on a block or transit another train holds, on a transit that conflicts with a held one, or on a transit that conflicts with the one the train's own tail stands on. Two trains never hold track that touches. | `dispatcher/table.py:295–336` `obstacle`, `:338–363` `_tail_block` | lock table, the layout's conflict list | ADR-0006, ADR-0029, #1504 |
| D4 | No move is granted into a block that reads occupied or is out of use. A train is not sent at stock standing in the next block. | `dispatcher/table.py:270` `reads_occupied`, `:258–268` `out_of_use`, `:295–336` | settled sensor levels (`layout`), unknown sensors (`layout`) | ADR-0077, ADR-0100 |
| D5 | A lock is given only if every train can still finish afterwards. Trains do not run into a deadlock. | `dispatcher/safety.py:23–58` `safe`, `:61–86` `finishable`; `dispatcher/locking.py:260–336` | lock table, committed routes | ADR-0003, ADR-0029, SAFETY.md:15–20 |
| D6 | A train is placed only into a block free of locks and committed routes. A placement is not refused for length (#1597). | `dispatcher/dispatch.py:1251–1330` `_place`; `dispatcher/table.py:365–396` `free`, `:931–969` `placing` | lock table | GOALS.md; #1597 |
| D7 | A train taken off while running leaves its track locked until the sensors there read clear. | `dispatcher/table.py:972–997` `removing`, `:1000–1028` `opening` | lock table, settled sensor levels (`layout`) | ADR-0069 |
| D8 | A reading that no placed train and no followed move explains makes its block disputed. Signals into it show stop and nothing is granted into it until it reads clear. | `dispatcher/table.py:720–777` `reading`, `:780–839` `_explained`, `:279–293` `disputed_blocks` | lock table, settled sensor levels (`layout`) | ADR-0048, #1165, GLOSSARY.md:517, :533 |
| D9 | A move's sensors count in the order the train reaches them: exit, entry, far. A reading out of order is not the train. It ends no move and releases nothing. | `lib/following.py:61–105` `follow` (rule at `:86–89`), called at `dispatcher/table.py:1357` | lock table's record of each move, settled sensor levels (`layout`) | #1492, #1497 |
| D10 | The block behind a train is released only when the tail is out and the head is in the next block. | `dispatcher/table.py:1446–1463` `_tail_out`, `:879` `releasing` | as D9 | ADR-0077 |
| D11 | An unexplained reading ahead of a train that has not reached its exit sensor: the dispatcher asks `layout` to take the move back. The train stops at its own block's far sensor and keeps its locks. | `dispatcher/dispatch.py:1758–1796` `_published`, `:1513–1561` `_withdrawn`; `dispatcher/table.py:1157–1180` `withdrawing` | lock table; answer `move_withdrawn` (`layout`) | #1499 |
| D12 | A cancel of a request whose train has a move outstanding waits for `layout` to say whether the train left its block. | `dispatcher/dispatch.py:1402–1480` `_revoke`, `:1513–1561` | answer `move_withdrawn` (`layout`) | #1068, #1080 |
| D13 | The lock table's own rules are checked at every sweep. A broken one drains the railroad: moving trains stop, then power goes off. | `dispatcher/table.py:517–605` `broken`; `dispatcher/dispatch.py:1819–1848` `_check` | lock table | ADR-0076 |
| D14 | Nothing is granted unless power reads `on`, and nothing from the moment a drain is asked. | `dispatcher/dispatch.py:2036` in `_sweep`, `:1850–1873` `_drain` | `state/power` (`layout`) | ADR-0041, ADR-0078, #1087 |
| D15 | A move is granted only over a transit `layout` lists as set, and a signal shows stop until the points past it are set. A train on a throttle is not shown proceed over moving points. | `dispatcher/dispatch.py:2216` in `_apply_move`, `:380–448` `aspects` | `state/set` (`layout`) | #1425 |
| D16 | Points are asked for when a transit is locked. A transit that conflicts with an earlier one of the same route waits until the train releases that one. | `dispatcher/dispatch.py:2251–2279` `_locked`, `:2303–2327` `_align` | lock table | #1425, #1430 |
| D17 | A signal shows stop while power is not on, the block past it is out of use or disputed, the train was refused, or the points are not set. | `dispatcher/dispatch.py:380–448` `aspects` | lock table, `state/power`, `state/set`, unknown sensors (`layout`) | ADR-0093, ADR-0041 |
| D18 | A hand throw of a point on a locked transit is dropped. Points do not move under a train the dispatcher sent. A hand throw is not guarded against the person's own trains. | `dispatcher/dispatch.py:2329–2385` `_throw` | lock table | ADR-0068 |
| D19 | A train counts as moving from its grant until it stands, and the count is published. A drain waits on it. | `dispatcher/table.py:416–454` `moving`; `dispatcher/dispatch.py:2387` `_publish_moving` | lock table, `state/taken`, `state/overdue`, unknown sensors (`layout`) | ADR-0062, #1187 |
| D20 | The dispatcher comes up with power taken as `off`, restores placements from its own retained allocation, adopts no lock and no request, and cancels listed requests. | `dispatcher/dispatch.py:254`, `:565` `restored`, `:836–866`, `:880–884` | retained rows on the broker | ADR-0054, ADR-0074 |

#### `layout`

| # | Rule | Function | Reads | Owner |
| :--- | :--- | :--- | :--- | :--- |
| L1 | At start the supply is commanded off and every locomotive's speed is written 0. | `layout/interface.py:1058–1059`, `:1073`, `:2330` `_traction_rest` | none | ADR-0054, ADR-0074 |
| L2 | `layout` says it is up once a second. Something off the box cuts track power when that stops. | `layout/__main__.py:158`, `:394–395` | none | ADR-0074 |
| L3 | A lost link to the hardware reads as power `off`. | `layout/interface.py:4023–4055` `_folded` | device rows | ADR-0050 |
| L4 | `off` is applied at once. `draining` keeps the supply on until no train is moving, then cuts it. No row reads as a train moving. | `lib/power.py:38–` `TrackPower`; `layout/interface.py:3262` `_on_power_wanted`, `:3280–3312` `_apply` | `state/moving` (dispatcher) | ADR-0062, ADR-0078 |
| L5 | A `move` that arrives while the rails are dead is kept and writes no speed. | `layout/interface.py:1560–1562` in `_cross` | own power reading | ADR-0041 |
| L6 | A `move` is dropped unless its train stands at the near end of the transit. A late or repeated `move` drives nothing. | `layout/interface.py:1563–1564` | `_position`, its own copy of where each train stands (`:883–887`) | ADR-0047 |
| L7 | A `move` waits for its `align`, and an `align` allows one crossing. No train starts over points nobody asked for. | `layout/interface.py:1565–1567`, `:1587`; `:1238–1321` `_on_align` | own record of aligns | ADR-0031 |
| L8 | Points are written one gap apart. A transit is listed as set once each point is written, has had its gap, and each reported point reports the position asked. | `layout/set_transits.py:44–103`; `layout/interface.py:1667` `_publish_set` | device point rows | ADR-0097, #1425 |
| L9 | A reported point that reads the wrong position under a move stops the train. | `layout/interface.py:1694–1726` `_on_point` | device point rows, own moves | ADR-0097 |
| L10 | A `move` waits until the train's facing names the block it departs, and a move that reverses the train waits until it stands. | `layout/interface.py:1570–1574`, `:1580–1582`, `:1619–1653` `_reverses` | `state/facing` (scheduler) | ADR-0095 |
| L11 | A reading is passed on once it has stood: `occupied` for the confirm time, `clear` for the clear hold. | `layout/interface.py:1130–1202` `settle`, `:3877–3894` `_settled` | sensor reports, own clock | ADR-0098, GLOSSARY.md:684, :690 |
| L12 | The first `occupied` report at a move's far sensor brakes the train. The train stops inside its block. | `layout/interface.py:3475–3501` `_stand`, `:2127` `_brake`, `:3960–3987` `_arrival` | own record of each move (`_Crossing`, `:533–659`), sensor reports | ADR-0081, ADR-0098 |
| L13 | A train whose head comes into a block whose far sensor already reads occupied is stopped at once. | `layout/interface.py:3588–3609` `_blocked` | `_Crossing`, sensor reports | #1492 |
| L14 | `layout` counts a move's sensors in the same order as D9, on first reports. | `layout/interface.py:3527–3542` `_follow`, `:3544–3563` `_short_of_exit`, `:3565–3579` `_in_order`, calling `lib/following.py:61` | `_Crossing`, sensor reports | #1492, #1498 |
| L15 | Asked to take a move back, `layout` stops the train at its own far sensor if it has not left its block, and says so. A train already on the points runs on. | `layout/interface.py:1336–1412` `_on_withdraw_wanted`, `:1414–1459` `_take_back` | `_Crossing`, every speed it wrote | #1068, #1495 |
| L16 | A sensor not heard from reads `unknown` and is listed. A train `layout` drives into a block with both sensors unknown is stopped, unless a throttle holds it. | `layout/interface.py:3731` `_list_unknown`, `:3746–3764` `_call_unknown`, `:2251–2261` `_blind`, `:2177–2230` `_give` | sensor reports, own clock, `state/taken` (own) | ADR-0100, ADR-0081 |
| L17 | A train that does not arrive within its allowance is stopped and listed as overdue. | `layout/interface.py:3766–3794` `_stop_overdue` | `_Crossing`, own clock | ADR-0040, #1157 |
| L18 | A train `layout` drives is slowed when the aspect ahead of it drops. | `layout/interface.py:2300–2328` `_lower` | `state/aspects` (dispatcher) | #1169, rails49/.github#88 |
| L19 | A lever is dropped on dead rails and for a train standing nowhere. A lever of the other sign at speed writes 0. A throttle that goes silent lets go of its train. | `layout/interface.py:2668` `_on_throttle_wanted` (`:2770`, `:2793–2797`), `:2512` `_let_go_of_silent` | own power reading, `_position` | ADR-0079, ADR-0081, ADR-0084 |
| L20 | A train taken off is stopped. | `layout/interface.py:3083–3107` `_on_removed` | `train_removed` (dispatcher) | ADR-0069 |

#### Driver, scheduler, `lib`, UI, simulator

| # | Rule | Function | Reads | Owner |
| :--- | :--- | :--- | :--- | :--- |
| V1 | The driver publishes no `move` for a grant that shows stop, for an aspect it cannot price, or before it has heard the speeds. | `driver/driver.py:65–97` `_on_move` | grant, `state/speeds` (`layout`) | ADR-0025, #261 |
| S1 | The scheduler drops a turn-around for a train with a request in flight or a granted move not yet taken up. It judges no request. | `scheduler/scheduler.py:562–624` `_turn`, `_at_rest` | requests the dispatcher announced | ADR-0028, #1025, #439 |
| B1 | A retained row is taken only if its stamp is later than the one held. | `lib/payload.py:1867` `Ordering` | row stamps | #240 |
| U1 | The page leaves a point out of what a person can throw where the dispatcher would drop the throw, and draws a throttle dead while power is `off`. It refuses nothing the apps accept. | `ui/src/model/scene.ts:163–181`; docs/ui/THROTTLE.md:331, :430; docs/ui/PANEL.md:420 | published rows | ADR-0068 |

**[fact]** The simulator keeps `layout`'s command rules for a railroad with no
hardware (near-end check, `simulator/sim.py:515–546`), and
`tests/system/test_layout_bindings.py` runs one suite over both.

**[fact]** `lib/invariants.py` states 19 invariants over retained values
(`:874`) and 34 over a record of messages (`:3350`), checked in tests only
(ADR-0096 decision 4). Rules that need an app's internal state, `broken()` and
`safe()` among them, stay in that app's tests (ADR-0096 decision 5).

### 5.2 The principle of the division

**[fact]** The docs state it in these places:

- GOALS.md:183–185: "The lock table is the one record of where trains are …
  The dispatcher keeps the table and publishes it, and the layout interface
  and the UI read it."
- GOALS.md:388–391: "The layout interface passes on what each sensor reads once
  the reading has stood … drives trains and stops them. It keeps no record of
  which block is occupied: that is the lock table's."
- SYSTEM.md:1590–1596: the interface is "commands in, observations out, and it
  owns time"; the dispatcher "recovers identity from its own lock table".
- ADR-0009: placing the time source anywhere but the layout interface "would
  give an app component a clock". **[fact]** A search of `src/tc49/dispatcher/`
  for `clock`, `time()` and `monotonic` finds nothing.
- docs/layout/README.md:28–30: "this app throws what it is told and holds no
  table of its own".
- ADR-0041 (title): the layout says whether a train may move, and the run
  holds when it may not.

**[inference]** In three sentences. The dispatcher owns authority and identity:
which train is where, which track each may use, and what a reading means. It
reads no clock. `layout` owns time, the wheels and the hardware: it decides
when a reading has stood, writes every speed and every point, stops trains, and
says what the supply reads. The driver and the scheduler decide nothing about
safety beyond V1 and S1.

**[inference]** Checked against the inventory, 39 of the 40 dispatcher and
`layout` rows sit where that principle puts them: a rule that needs locks or a
train's identity is in the dispatcher (D1–D20), and a rule that needs a clock,
a speed or a device row is in `layout` (L1–L13, L15–L20). One does not: L14.
`layout` follows each move through its sensors, which is a judgement of what a
reading means. It does so to brake on the first report with no trip over the
bus (ADR-0098 decision 2). L6 and L12–L15 depend on two records `layout` keeps
that the principle gives to the dispatcher: where each train stands
(`_position`) and how far each move has got (`_Crossing`).

**[fact]** ADR-0043's body still says `layout` "folds sensor state into
`block_occupied` and `block_vacated` … and keeps the position table". The block
events are gone from the code (5.3) and ADR-0043 has no amendment line for it.
Under CLAUDE.md, where a doc and GOALS.md disagree the doc is the bug.

### 5.3 Where the division costs something today

Each item states the fact first. Whether it justifies a rework is in 5.5.

#### One fact kept in two apps

**[fact]** The block fold is gone. #1164 and #1167–#1173 are all closed as
completed on 2026-11-05. `grep -rn "block_occupied\|block_vacated" src/ ui/src`
returns nothing. The two bugs filed against the fold (#311, #331, 2026-09-02)
were in the copy #1165 removed.

**[fact]** Three copies remain.

1. Where each train stands. The dispatcher's lock table, and `layout`'s
   `_position` (`layout/interface.py:883–887`), seeded once from the retained
   allocation and kept up from `train_placed`, `train_removed` and its own
   moves (`:1588`, `:3076`, `:3103`). docs/layout/README.md:219–230 and
   ADR-0047 argue for it: the near-end check (L6) must drop a repeated `move`
   on `layout`'s own state. This is a decision.
2. How far each move has got through its sensors. The dispatcher's `Following`
   record (`dispatcher/table.py:110–139`, `:1333–1366`) and `layout`'s
   `_Crossing` (`layout/interface.py:533–659`). Both call one function,
   `lib/following.py:61` (`dispatcher/table.py:24`, `layout/interface.py:378`),
   so the rule is written once (#1493). The inputs differ: `layout` counts
   first reports, the dispatcher counts levels that have stood. ADR-0098 says
   so under Consequences: "`layout` acts on a first report and the dispatcher
   on a level that has stood, so the two can read one sensor differently." This
   is a decision with a stated cost.
3. Rows one app publishes and the other keeps. The dispatcher holds copies of
   `layout`'s power, unknown sensors, overdue, set, taken and settings rows
   (`dispatcher/dispatch.py:241–276`, `:836–866`). `layout` holds the
   dispatcher's aspects and moving rows. Each is ordered by stamp (B1). These
   are the bus working as designed, not a second derivation of a fact.

#### A rule whose owner gets its state over the bus

**[fact]** Ten rows read another app's state: D4, D7, D8 and D9 (settled
levels), D14 (`state/power`), D15 (`state/set`), D19 (`state/taken`,
`state/overdue`), L4 (`state/moving`), L10 (`state/facing`), L18
(`state/aspects`). Two rules are a request and an answer across the boundary:
D11 and D12 with L15 (`withdraw_wanted`, `move_withdrawn`). The dispatcher
cannot tell a train that never left its block from one stopped on the points;
`layout` can, because every speed passes through it
(`layout/interface.py:1343–1351`).

#### A rule enforced twice, or by neither

**[fact]** Five rules are enforced on both sides, each on purpose:

- no move before the points are set: D15 and L7;
- nothing moves on dead rails: D14 and L5;
- readings out of order: D9 and L14;
- both sensors unknown: D4 and L16;
- stock ahead: D11 and L13.

In each pair the dispatcher withholds authority and `layout` withholds the
speed. On the layout this means a train stays put if either app is wrong or
late. **[inference]** None is a defect.

**[fact]** GOALS.md lists the cases nothing guards (GOALS.md:485–545). Three of
them come from the boundary:

- An entry sensor report shorter than the confirm time. `layout` stops the
  train at the far sensor; the dispatcher reads that far sensor as out of
  order. "The move never ends and the block stays disputed until the train is
  removed and placed again" (GOALS.md:521–526).
- An exit sensor report shorter than the confirm time. The next block is
  disputed "and the move is asked back and not given" (GOALS.md:527–532).
- A dispatcher restart between a take-back and the second grant loses the
  second `align`, "so the train stays at its own block's far sensor"
  (GOALS.md:541–545).

On the layout all three end with a train standing and a person placing it
again. None ends with a train moving without authority.

#### Bugs from real running

Read from the tracker by following the issues cited in the code and docs
above, and by keyword searches. This is not a full read of the tracker.

**[fact]** Seen on a layout, and caused by the two apps holding different
state:

| Issue | Date | What happened | How it ended |
| :--- | :--- | :--- | :--- |
| #960 | 2026-10-23 | After a restart `layout` had no `_position`; a throttle's lever wrote nothing. | Fixed: `layout` reads the retained allocation. |
| #1041 | 2026-10-25 | A `move` reached `layout` before the facing did. The train stopped and the request never completed. | Fixed: ADR-0095 (L10). |
| #1068 | 2026-10-25 | A cancel never retired and the drain never ended. | Fixed: the `withdraw_wanted` round trip (D12, L15). |
| #1419 | 2026-11-30 | A signal showed proceed before the points were set. A hand-driven train set off and the points were thrown after. | Fixed: `state/set` (D15, L8), spec #1425. |
| #1529 | 2026-12-03 | The dispatcher restarted during a move. `layout` finished the move; the dispatcher followed nothing and the train stayed recorded on the transit. | Closed, not planned (2026-12-09): one placement records the train. |

**[fact]** Found by tests before they reached a layout, same cause: #1061,
##1062 (a placement left `layout` driving a move the dispatcher had ended) and
##1087 (a grant after a drain was asked), all 2026-10-25.

**[fact]** Seen on a layout, and not caused by the boundary: #1490
(2026-12-02, an obstruction on the next block's entry sensor was taken for the
train's arrival; the locomotive ran into it and derailed) and #1441
(2026-11-30). The cause was the reading rule itself, which did not ask whether
the train could be at that sensor. The fix, spec #1492, took ten tickets: one
in `lib` (#1493), four in the dispatcher (#1494, #1496, #1497, #1499), one in
`layout` (#1498), one on the bus (#1495), and one each for the UI, tests and
docs (#1500, #1502, #1503). While #1499 was built, work stopped on a question
the spec had not answered: after a take-back, which app allows the second
crossing. It was decided the next day (#1499, comment of 2026-12-03).

**[inference]** The count. Over three months, five bugs seen on a layout trace
to the boundary. Four are fixed inside the present division and one is closed
by decision. Each fix added a row, a hold or a round trip; none moved a rule
from one app to the other. No open issue was found whose fix needs a different
division. The cost that recurs is breadth: a change to what a reading means
touches `lib`, both apps and the bus.

### 5.4 Where the car detector's consumers would sit

#### What exists

**[fact]** `control` reads no car detection. A search of `src/tc49` for `l0`
and `occupancy/` finds only `store/backup.py`. The one call from `control` to
the occupancy service is `stop_test`'s `POST <base>/row`
(`stop_test/occupancy.py:1–60`), which asks how far past a sensor a train
stands, in mm along the track. `stop_test` is no app
(`tests/system/test_app_boundaries.py:7–8`).

**[fact]** The service runs the car detector every `detect_every`, 10 s
(occupancy-service README.md:43, :109). One run gives a list of boxes: centre,
length, width, angle, class, confidence, in the pixels of the archive's first
image (occupancy-service LIVE.md:126–142). It can publish each run on
`occupancy/<archive id>/l0`, not retained, in its own profile only
(README.md:130, :299, :316).

**[fact]** With `combine_l0` on, a box over a sensor's position makes that
sensor read `occupied` in what the service publishes (README.md:111–123). It is
off by default (README.md:44). With it on, car detector output reaches
`tc49/layout/sensor` as a sensor reading, and `layout` "believes every report"
(docs/BUS.md:649–660).

**[fact]** The detector's README says it "sometimes misses rolling stock and
sometimes reports trains where there are none. It is not a safety interlock"
(detector README.md:9–10). Its error rates on the box are not measured
(#1598, rails49/detector#107).

#### Who turns pixels into railroad terms

**[fact]** The archive holds sensors as points with an id, and tracks as lines.
"A track has no `id` and no name. Nothing refers to a single track. Tracks do
not branch: a turnout or a crossing is not traced" (r49 FORMAT.md:136–158). So
the archive relates a box to a sensor point and to the nearest track line. It
does not say which block or transit a stretch of track is.

**[fact]** `control` holds no camera geometry. Its rule is that it "speaks the
bus language only" (CLAUDE.md), hardware meets the bus (ADR-0058), and the
archive is the occupancy service's.

**[inference]** The translation belongs with whoever holds the archive, outside
`control`. It publishes in railroad terms on a topic `control` defines, as a
sensor publisher does today (docs/SENSORS.md). Two things are missing for it:

- the archive cannot name a block or a transit for a piece of track, so either
  the format gains that, or the publisher works from sensor points (a box so
  many mm past `<block>.<end>` along the track, which `POST /row` already
  measures in the other direction);
- no topic in docs/BUS.md carries a car's position.

**[inference]** A box has no identity. Turning "a box in block B" into "train T"
needs the lock table (dispatcher) or `_position` (`layout`). That step stays in
`control`, in whichever app acts.

#### The four uses

| Use | App that acts | Needs on the bus | Does the division get in the way |
| :--- | :--- | :--- | :--- |
| (i) Stock where no train is recorded, or a train overhanging its block end. Result: a dispute or a lock. | Dispatcher. A dispute is D8; a lock is D3. #1165 rejected keeping this in `layout`: "It lacks the placements and the locks, and would need a second record of both." | A row or event: track seen occupied, in railroad terms, with the frame's time. | No. A dispute is the dispatcher's act alone. If it must stop a train already moving, the path exists: D11 with L15. At one run in 10 s the round trip adds nothing that matters. |
| (ii) Where along a station block a train stands, to stop it mid-block. | `layout`. It owns braking and the stop (L12). It can tie a box in block B to the train it drives there from `_position` and `_Crossing`. | The same position information, plus a stop place per block in the layout document. | No, as far as read. At one run in 10 s the car detector cannot time a stop; it can measure where a train stopped, as `stop_test` does. Not established: whether `layout` has what it needs to pick a stop place for a train of a given length. `layout/interface.py` reads block lengths (`:3717`) and no train length was found there. |
| (iii) Checks when a person places a train. | Dispatcher (D6, `_place`). | As (i). | No. The org rule "A person is never refused" (.github docs/OPERATING.md) and #1597 mean the check can warn or dispute, not refuse. |
| (iv) Display. | UI. No app acts. | A row the page can draw: a position in railroad terms, since the camera's pixels are not the drawing's. | No. |

**[inference]** On the layout, use (i) is the only one that changes what trains
may do. A phantom box would dispute a block and hold trains out of it until a
later run sees it empty or a person clears it. A missed car changes nothing,
provided "not seen" is given no meaning. Uses (ii)–(iv) stop no train that
would otherwise run and start none.

#### Rules the new source meets

**[fact]** .github docs/OPERATING.md:51: "Every report is believed. No
plausibility check, no second detector, no retry." A car detection used to
doubt or confirm a sensor reading is a second detector in that sentence's
sense. A car detection used only to add a dispute is one more report.

**[fact]** ADR-0098 sorts a reading by what it would cause: a first report may
slow or stop a train, the confirm time stands before a move ends or a block is
disputed, the clear hold before anything is released. The car detector's
figures (10 s, misses, phantoms) fit none of the three periods.

**[fact]** docs/BUS.md:655: "A sensor has one publisher … Nothing enforces
this."

### 5.5 Options and a recommendation

#### (a) Keep the division

- Defect fixed: none.
- Cost for use (i): one topic and payload in docs/BUS.md; one transition or one
  more line of `_explained` in `dispatcher/table.py`; its tests; invariants in
  `lib/invariants.py` if the row is retained. No ADR superseded.
- On the layout: as today. The three unguarded cases of 5.3 stay; each leaves a
  train standing.

#### (b) Move specific rules

- (b1) Take move-following out of `layout` (L12–L14): `layout` brakes only
  when the dispatcher says. Fixes the two confirm-time cases
  (GOALS.md:521–532), since one app would read each sensor. Cost: a bus round
  trip between the far sensor's first report and the brake, which ADR-0098
  decision 2 exists to avoid; ADR-0098 and ADR-0081 change; `tests/layout`
  (35 files, 16,106 lines) reworked. On the layout: every train stops later
  past its far sensor.
- (b2) Take move-following out of the dispatcher (D9–D11): `layout` publishes
  "head in" and "tail out" and the dispatcher consumes them. This is the block
  fold under another name. #1165 removed it on 2026-11-05 after #311 and #331,
  and rejected `layout` keeping the table. Cost: ADR-0047, ADR-0048, ADR-0077
  change again; `dispatcher/table.py`'s `reading` and its tests move.

**[inference]** Neither is supported by an open defect. (b1) trades two
standing-train cases for a longer stop on every arrival.

#### (c) A separate app for occupancy or for safety

- An occupancy app that settles readings, follows moves, raises disputes, and
  takes the car detector's input. Defect fixed: the two confirm-time cases, and
  one place for the new source. Cost: explaining a reading needs the placements
  and the locks (`dispatcher/table.py:780–839`), and braking on a first report
  needs to be next to the speeds (L12). So the new app either holds a copy of
  the lock table and `layout` keeps a copy of move-following, or both pay a
  round trip. **[inference]** That is three holders of the fact in place of two.
  Also: a new process and deploy name (ADR-0075 lists the names another
  repository uses); new bus rows; ADR-0041, ADR-0043, ADR-0047, ADR-0048,
  ADR-0077, ADR-0098 and ADR-0100 touched, the last two dated 2026-12-09;
  `tests/dispatcher` (33 files, 13,807 lines) and `tests/layout` reworked; the
  53 invariants restated. On the layout: one more process whose silence must
  stop trains, and one more hop before a stop.
- A safety app that only watches the bus and stops trains. **[fact]** ADR-0096
  already names this and puts it off: "A check on the running railroad waits
  until they have run in tests without false alarms", and rejects "a live check
  now" because it "needs a rule for how long a breach of a cross-app invariant
  must last before it counts". It moves no rule out of either app.

#### (d) Keep the division and share a rule through `lib` where both apps need it

**[fact]** This is what the code does now for the reading order
(`lib/following.py`, #1493) and the power rule (`lib/power.py`, #752, #753).
**[inference]** If uses (i) and (ii) both need one rule, for example which
train a box belongs to, it is written once in `lib` and called from both apps.
Cost: one module and its tests. No app boundary moves.

#### Recommendation

**[inference]** Keep the division: option (a), with (d) for any rule both apps
turn out to need. The car detector's judgement about track (uses i and iii)
goes in the dispatcher, anything about where a train stops (use ii) in
`layout`, display in the UI, and the pixel-to-railroad step outside `control`
with whoever holds the archive.

It rests on three facts:

1. #1165 moved the one record of occupancy to the dispatcher five weeks ago and
   all eight follow-ups landed; the block fold is gone from the code. The two
   copies that remain are each argued for in a doc (docs/layout/README.md:219–230;
   ADR-0098).
2. Every boundary bug found in three months was fixed inside the division or
   closed by decision, and the cases left unguarded end with a train standing.
3. Each of the four uses has one app that already owns the act, and none needs
   state at a speed the bus cannot give at one run in 10 s.

#### To decide before car-detector work starts

1. What a car detection may cause, in ADR-0098's terms. The reading above
   assumes: it may add a dispute; it ends no dispute, explains no reading,
   releases no lock and ends no move; and "not seen" means nothing. This
   includes how a dispute it raised ends.
2. Whether .github docs/OPERATING.md:51, "no second detector", stands as
   written. It does if a car detection is one more report. It does not if a car
   detection is ever weighed against a sensor reading.
3. That car detector output does not arrive as a sensor reading: `combine_l0`
   stays off where the `control` profile runs, or the contract in
   docs/BUS.md:638–660 says otherwise.
4. The topic and its terms: block, transit, or block end plus mm; who publishes
   it; whether it is `layout`'s topic passed on (ADR-0043 has hardware under
   `layout`) or the dispatcher's own. And whether the archive gains a way to
   name the block a track belongs to.

#### What can wait

Uses (ii) and (iv), and a measured train length. Use (ii) also waits on the
block definition raised in #1598 (comment of 2026-12-09): a block as the track
between its two sensors plus a braking section at each end. That changes the
layout document and both apps under any division.

#### What would change the recommendation

- A car-detector rule that must change locks and stop a moving train in one
  step, faster than D11 with L15 allows.
- Use (ii) needing the lock table inside `layout`'s braking, beyond what
  `_position` and `_Crossing` hold.
- More bugs of the #1529 kind, where one app restarts and the two records part,
  once #1586 (placements kept across a restart) has run for a while.
- A measured rate for the car detector fast enough to act as a sensor
  (rails49/detector#107). Then it is a sensor publisher under docs/SENSORS.md,
  and the question in this section does not arise.

#### Not established

- The sibling repositories were read as checked out, without pulling.
- The tracker was searched, not read in full. The count of five boundary bugs
  is a lower bound.
- UI enforcement was read from docs/ui and one search of `ui/src/model`, not
  from every component.
- `src/tc49/camera`, `curves`, `recorder` and `store` were not read for rules.
- Whether `layout` holds a train's length (use ii).
- ADR-0003, 0029, 0037, 0050, 0062, 0068, 0069 were read at the head only;
  their rows cite the title's rule and the code.

## Appendix A. Prior art: stopping places, in-block stopping in control software, and second position sources

All sources read 2026-12-10. Tags: **[fact]** = read off the named source. **[inference]** = my reading of facts, not stated by the source.
"Unverified" marks a claim that rests on a secondary source I did not follow to a primary one.

### 1. Where a real train stops at a platform

#### 1.1 Switzerland

- **[fact]** The Swiss rule is the "normal stopping place" (normaler Halteort). Trains with a prescribed stop stop there "in stations or at commercial stopping places". It is "the place suited for passengers to board and alight, or for loading and unloading goods".
  Source: FDV R 300.6 Zugfahrten, edition 01.07.2024, section 5.2.3 "Normaler Halteort", p. 439. https://www.bav.admin.ch/dam/de/sd-web/pggvw0pgKi00/fdv-r-300-1-15-a2024.pdf (one PDF holding R 300.1 to R 300.15).
- **[fact]** "Der Halteort kann mit Halteort- oder Zuglängentafeln angezeigt werden. Besondere Halteorte können in der Fahrordnung oder in den Ausführungsbestimmungen der ISB geregelt werden." The board is optional. The infrastructure manager (ISB) can set special stopping places in its own rules.
  Same source, 5.2.3.
- **[fact]** Boards, R 300.2 Signale, section 5.5.7 "Halteort- und Zuglängentafel für haltende Züge", p. 160:
  - A "Halteort" board means the stopping place for all passenger trains.
  - A variant means the stopping place for passenger trains of 100 m. Added boards 05, 15, 2, 25, 3 ... stand for 50, 150, 200, 250, 300 m and so on.
  - A "Zuglängentafel" means the stopping place "for all trains of the matching train length". "Entsprechen die Zuglängen nicht den auf den Tafeln angegebenen Werten, verschiebt sich der Halteort dementsprechend." The length includes the locomotive.
  - Older boards can show an axle count instead of a length.
  Same PDF, R 300.2, p. 160.
- **[fact]** The driver (LF) finds the stopping place. If the stopping place is not obvious to the driver, the dispatcher (FDL) gives a hand signal. For an exception the dispatcher tells the driver, with acknowledgement: stop before the normal place (5.2.4) or run past it (5.2.5). Without notice the dispatcher can wave the train forward ("Winken: Vorrücken über den normalen Halteort"). R 300.6, p. 439; R 300.2, p. 115.
- **[fact]** Freight and every other train: the latest stopping place is in front of a signal at Halt. "Züge haben spätestens vor dem Halt zeigenden Haupt-, Sperr- oder Strassenbahnsignal anzuhalten." R 300.6 5.2.1, p. 438. A group signal or a short track has its own latest place in 5.2.2 (before the safety sign, or before the group signal stop board).
- **[inference]** In Switzerland the signal sets the latest stopping place for every train. The board sets the normal place for passenger trains and moves with train length. A short train is held short of the far end by the board, not by the signal.
- Not found: SBB's own platform-sector rule (sectors A to E) is not in the FDV. I did not read an SBB source for it.

#### 1.2 Germany

- **[fact]** The Signal Ne 5 "Haltetafel" "Kennzeichnung des Halteplatzes der Zugspitze bei planmäßig haltenden Zügen". It marks the stopping place of the train's head for scheduled stops. Source: Eisenbahn-Signalordnung (ESO), Abschnitt B, XVI "Nebensignale", https://www.gesetze-im-internet.de/eso_1959/BJNR210220959.html. Note: this is the 1959 ESO. It is the legal text, but the current rule book (Ril 301 Signalbuch) was not reached.
- **[fact, secondary]** The ESO text has no train-length signal. A German Wikipedia article says Ne 5 can carry added plates with lengths, and that a train must stop at the board that matches its length or at the first board that is longer. It also mentions an older axle-count form. It cites Ril 301. https://de.wikipedia.org/wiki/Haltetafel. Unverified: I did not read Ril 301 itself.
- **[inference]** The German scheme resembles the Swiss one: boards mark where the head of a train stops, selected by train length.

#### 1.3 United Kingdom

- **[fact]** UK "car stop markers": the RSSB page says they "are signs that are installed to help drivers stop trains in the correct positions at platforms". RIS-3782-TOM and sign AK104 set a framework to make them consistent across the GB mainline. https://www.rssb.co.uk/about-rssb/key-industry-topics/platform-train-interface/stations-platforms-and-trains/providing-car-stop-markers-on-platforms (page gives no rule on length or who provides them).
- **[fact, secondary]** A UK signage reference says a marker "may show more than one figure where the stopping points for trains of different lengths coincide", an "S" means all lengths, and older figures "denoted the stopping position for trains composed of the corresponding number of vehicles". https://www.railsigns.uk/sect21page1.html . Some markers name a train class. Not an official rule text.
- **[fact]** The RDG incident guide defines a "station overrun" and a "stop short" relative to the "designated stopping point", where doors for passengers are not on the platform. The form asks "Are there multiple stopping points?" and "Are stopping point boards on the same side as the platform?" RDG-OPS-GN-009 issue 5, pp. 4 and 11. https://raildeliverygroup.com/files/Publications/RDG-OPS-GN-009-InvestigationofStationStoppingIncidents-Issue5-1.pdf
- **[inference]** UK practice also marks the stopping place per train length (per number of cars). Whoever drives picks the marker that matches the train. A wrong choice is a recorded incident class.
- Not read: the GB Rule Book module TW1 section 39 (stopping short or overrunning a platform). Only its contents list appeared in a search.

### 2. How model-railroad software stops a train at a place inside a block

#### 2.1 Win-Digipet (Handbuch 2021 Premium Edition, https://www.windigipet.de/files/Handbuch_2021.pdf)

- Mechanism, plain case [fact]. A route has start, optional drive, brake and target contacts. At the brake contact the vehicle slows to the speed set there. At the target contact it is brought to a stop (Kapitel 6, Abb. 6.1).
- Mechanism, "intelligent vehicle indicator" (iFAZ) [fact]. The target contact is "extended by further contacts". The vehicle slows on "a evenly falling brake ramp" to a stand at the defined target. "Win-Digipet übernimmt die Berechnung des Bremsweges zum definierten Haltepunkt" (7.8, p. 453). Speed set at the brake contact is ignored for an iFAZ.
- Distance from time [fact]. Section 4.8, p. 191: "Hier nutzt Win-Digipet eine sogenannte Weg-/Zeit-Berechnung, um ein Fahrzeug an definierten Haltepunkten zum Stillstand zu bringen." Driving in km/h "für ein punktgenaues Anhalten ... unabdingbar".
- Stop positions [fact], 7.8.6 to 7.8.9, pp. 450 to 451:
  - platform end (the head of the train at the platform end);
  - platform middle ("die Mitte des Fahrzeugs bzw. Zuges an der errechneten Bahnsteigmitte", only while the train is shorter than the platform; "Das Bremsverhalten des Zuges wird aber in Abhängigkeit der Zuglänge variieren");
  - platform start (the tail at the start, "je kürzer ein Zug ist umso steiler wird hier die Bremsrampe");
  - at the signal;
  - up to two individual stopping points.
  A train longer than the computed platform stops at the signal.
- Inputs [fact].
  - Each vehicle must be measured ("eingemessen") for km/h: on a measuring track with known contact lengths, on a roller test stand, or by an optical sensor (4.8, p. 191). Up to five measuring tracks.
  - Train length: a "Länge LüP" (length over buffers) per vehicle and train; contact lengths and unmonitored stretches (contact number 0) entered in the iFAZ, "ansonsten wird das Ergebnis verfälscht" (p. 957).
  - A manual "Bremskorrektur" per vehicle makes the brake ramp steeper: "Der richtige Wert lässt sich wie so oft nur durch Probieren herausfinden" (4.8, p. 198). It is to be used only after the decoder is set and the vehicle measured.
  - The manual advises that short trains need an added contact ahead of the platform so the brake ramp is long enough to stop them in time (p. 454).
- Accuracy [fact]. The manual says "punktgenau" and "zentimetergenau" for train length input. It gives no number for stopping error.
- Position correction while moving. The manual does not describe it. The iFAZ contacts only give a later start for the ramp ("Die Bremsrampe beginnt ... mit Erreichen des blau eingefärbten Kontaktes", p. 351). **[inference]** Each contact reached restarts the distance calculation. The text does not say so.
- Second source [fact]. RailCom detectors and Uhlenbrock Lissy can detect wrong-way running ("Falschfahrten", 3.9.7, p. 134), identify a vehicle at a contact (16.13.8 and 16.13.9, pp. 955 to 956), and give an address when a new vehicle is placed on a detector section.

#### 2.2 Rocrail (wiki.rocrail.net, now at https://www.rocrail-wiki.net; pages read with `&do=export_xhtml`)

- Events [fact]. "Sensors and Blocks" (`sensors_and_blocks-en`). Order: enter, (shortin), (pre2in), in. "Rocrail needs two sensor events for every block ... enter and in."
  - With enter and in: the train runs at V_mid from enter and slows to a stop at in. "a stopping accuracy in the range of a few centimetres is achieved easily" if brake behaviour and V_mid are set equal for all locomotives.
  - With enter, pre2in and in and a low V_min: "The divergence lies within clearly less than 1 cm!"
  - Short trains: a locomotive set to "stop at pre2in" or "use shortin event" treats that sensor as `in`, so it stops earlier (for example in front of a station building). The wiki says pre2in is "abused" for this.
  - One sensor: `enter2in`: the sensor starts a timer, the timer makes `in`. The wiki says it "should not be taken into account or only be used exceptionally". Event timers 1 and 2 set an offset for each entry side, per loco.
- Block Brake Timer (BBT) [fact]. `loc-bbt-en`. Self-learning: it times the slowdown between enter and in, in steps of 10 ms and a chosen number of steps (default 10), recalculated at every stop. "It needs multiple stops in a block for (re-)calculating a right interval; The first times it won't fit." Changed load needs new learning stops. It does not work with `enter2in`.
- Centering [fact]. "Center train": with a block length, the train length, and platform offsets set, and a fixed BBT, an `in` is generated so that the front, middle or rear of the train stops at a point in the platform. Positions: "Center → the middle of the train at 3". BBT must be finished learning first and set to Fixed (`loc-bbt-en`).
- Inputs [fact]. Block length (`block-gen-en`: a train fits if train length plus a minimum margin, preset 20, is not more than block length), train length per loco, decoder CV3 and CV4 left small, V_min, V_mid, V_max per loco.
- Position correction and second source [fact].
  - Event `exit` stops a train that did not stop between `in` and `exit`.
  - Event `free` and "Free previous block on enter" release the earlier block.
  - Ghost handling: an occupied reading with no assigned loco raises "Ghost". Default: power off. With "Accept a ghost train" the ghost is blocked to other trains and tracked into the next block (`block-gen-en`).
  - Block option "Rear collision protection" exists. I did not read it.
- Not found: a camera-based position source. `MVTrack` is a speed measure between two sensors only (`mvtrack-en`).

#### 2.3 JMRI (help pages from github.com/JMRI/JMRI, `help/en/package/jmri/jmrit/...`, master branch)

- Order of ways to stop [fact]. Dispatcher help (`dispatcher/Dispatcher.shtml`, "Running trains automatically"): 1) a train with a speed profile that stops a distance into its destination Section, or in a Section with a Stop Point, slows over that distance; 2) a Stop Sensor for the direction; 3) "Stop By Speed Profile"; 4) otherwise train length is compared with Section length: if the train fits and detection is "Entire Train" or "Head and Tail", it stops when the block behind the needed track becomes unoccupied; else it stops on entering the Section.
- Accuracy [fact]. "Stopping using a Stop Sensor is the most precise way to stop an Auto Active Train at a specific location." Stop Sensors are "strongly recommended" for automatic station stops.
- Stop point inside a section [fact]. "since 5.19.1" a Section can have a Stop Point per direction in mm or inches for the front of a train. "Each Block its front enters, and each Block the end of a detected train leaves, corrects how far it has to go." This is a correction from the occupancy sensors while the train moves. `NewTrain.shtml` adds "Stop by distance into destination section", measured to the head, or to the tail by maximum train length. With stop sensors in the section the train slows to minimum speed within the distance and stops at the sensor.
- Failure of the stop sensor [fact]. "since 5.19.1": if the stop sensor fails, the train stops when its speed profile says it reaches the end of the Section, or as soon as it enters a free block beyond. A warning is written to the console.
- Inputs [fact]. Block lengths (Block Table), train length, a speed profile per loco, "Loco Speed Correction" 10 to 200 percent, and full detection along the train ("resistance wheels on all cars highly recommended"). "Train Detection" choice: Entire Train, Head and Tail, Head Only. A "Markers..." list tells Dispatcher where detected parts sit in a train.
- Speed profile [fact]. `roster/swing/speedprofile/SpeedProfileFrame.shtml`: a roster tool times the loco over a measuring section per speed step, in mm/s. Profiles can also be recorded during warrant runs and merged (`logix/SpeedChanges.shtml`, since 4.9.2). Warrants need path lengths. Missing lengths give "trains over-running their stopping points". Look-ahead distance is "what is needed to stop from its present speed". Without a profile, throttle factor and layout scale give a rough speed (`logix/NXWarrant.shtml`).
- Dark blocks [fact]. `Options.shtml`: "Track Trains through Dark Blocks" lets Dispatcher mark a block without a sensor occupied as the train comes to it.

#### 2.4 TrainController (Freiwald)

- Primary manual not reached. freiwald.com did not give a manual link, and only a Scribd copy of the V10 guide appeared. The facts below come from user-run tc-wiki.de documents. They are pointers. Claims about the manual are unverified.
- Markers [fact, tc-wiki]. In the block editor: yellow brake marker, red stop marker, grey action marker, green speed marker (Gold). "Yellow brake markings indicate the places in a block where trains that have to stop in that block start to brake." "Red stop markings indicate the places in a block where trains stop." https://tc-wiki.de/index.php/Markierungen_ihre_Farben_und_Aufgaben/en ; glossary https://www.tc-wiki.de/images/7/75/Woerterbuch_TrainControllerbegriffe.pdf ("Bremsrampe: Abstand zwischen Brems- und Haltemarkierung").
- Virtual detector [fact, tc-wiki glossary]. A virtual detector is a point on the layout fixed "durch die Angabe eines Referenzmelders (Distanz)", a distance from a real detector.
- Brake offset [fact, tc-wiki glossary]. "Bremsausgleich" per loco lets a shifted software stop point be hit exactly. "Je höher der Wert, desto eher wird gehalten."
- Calibration [fact, tutorial citing the V9 manual p. 133ff]. Each loco is measured ("Einmessen") on three detectors with the length "cm-genau", full speed profile forward and backward. The brake offset comes from a test run to a mark on the layout, found "durch Probieren". "Sollte ein Decoderwert nach dem Einmessen verändert werden, muß der Einmessvorgang wiederholt werden." Gold has "adaptive braking" with a speed and ramp length per loco. https://tc-wiki.de/images/6/61/Einmessen_tutorial_90.pdf
- Block rule [fact, tc-wiki]. "Blöcke sollten stets so lang sein, dass der längste Zug darin komplett zum Stehen kommen kann." Speed change always happens in the current block toward the next block's speed (https://www.tc-wiki.de/images/7/75/Woerterbuch_TrainControllerbegriffe.pdf and a Geschwindigkeitsverhalten note by S. Richter, 2019, seen in a search result, not read in full).
- Not found: a train-length stop in the middle of a platform, a stated accuracy, a correction from a second source.

#### 2.5 iTrain (Berros)

- Not reached. berros.eu hosts no public manual. The 6.0.5 jar (8.8 MB) holds no help text. No iTrain mechanism is verified here.
- **[fact, secondary, unverified for iTrain]** A forum thread on the web says iTrain asks for train and loco length and shows occupancy from them, and that braking and stop positions inside blocks are set per block, with a "shift". It also says that without RailCom detectors the loco must be placed by hand in the switchboard. These are forum statements only.

#### 2.6 Does any of them correct position while the train moves from a second source?

- **[fact]** JMRI does, from block occupancy changes: every block the front enters and every block the tail leaves corrects the remaining distance (Dispatcher help, 5.19.1). A failed stop sensor is backed up by dead reckoning.
- **[fact]** Rocrail's BBT and Win-Digipet's iFAZ re-time or restart the brake ramp from contacts only. Neither text names a separate source. Rocrail BBT relearns across stops.
- **[inference]** None of the five uses a camera or any whole-layout source for stopping. All stop from detector events plus a measured or learned speed.

### 3. What a second, slower or whole-layout position source is used for

#### 3.1 Real railways

- Train integrity.
  - **[fact]** ERA ERTMS glossary v4.0.0 (05/07/2023): train integrity is "the level of belief in the train being complete and not having left coaches or wagons behind." https://www.era.europa.eu/era-railway-terminology-collection/trainintegrity/term/ertms
  - **[fact, secondary: search summary of ERA FRS 5.00]** At ETCS Level 3, integrity is reported by the train, so trackside train detection can be optional. I did not read the specification.
  - **[fact]** Swiss practice: the dispatcher checks completeness of a train by the end-of-train signal, or the driver does for his own run (FDV R 300.9, 1.2.1, p. 515: "Die Vollständigkeit einer Fahrt wird durch den LF ... oder den FDL vor Ort durch Beachten des Zugschlusssignals ... festgestellt. Dabei darf innerhalb des gestörten Abschnittes keine Änderung in der Formation ... stattgefunden haben."). A train must show a Zugschlusssignal (R 300.2 5.7.2, "Kennzeichnung des Zugschlusses"; and the train-preparation rule that the train end shows the signal before departure).
  - **[fact]** With continuously active track-free detection (GFM), completeness of the last train need not be checked, if the next move is a train and the main signal clears without emergency operation (R 300.9, 2.6, p. 522).
  - **[inference]** Detection that covers the whole length of a train replaces the end-of-train check. Without it a person checks the tail.
- Clearance point at a turnout.
  - **[fact]** Swiss Sicherheitszeichen: "Das Zeichen zeigt an, bis zu welchem Punkt sich Fahrzeuge den Weichen und Kreuzungen nähern dürfen, ohne sich selbst und andere Fahrzeuge zu gefährden." R 300.2 2.5.7, p. 108. Vehicles must be parked so no part projects beyond the line set by the sign (R 300.4 2.8.3 "Profilfreies Abstellen"). A second mark shows where the track-free detector ends so turnouts can still move (R 300.2 2.5.8).
  - **[fact]** German Grenzzeichen (Ra 12): "Grenze, bis zu der bei zusammenlaufenden Gleisen das Gleis besetzt werden darf" (ESO, Abschnitt B VIII C).
  - **[fact]** English "fouling point": "The place where a vehicle standing on a converging line would come into contact with a vehicle on the other line" (ERA ERTMS glossary v4.0.0). US rule 49 CFR 218.93 defines the clearance point as "the location near a turnout beyond which it is unsafe for passage on an adjacent track(s)".
  - **[inference]** In all three the question is the same: does any part of a standing vehicle lie between the clearance point and the points. A long train stopped near a turnout must have its tail on the safe side.
- Occupied with no train known; proving clear.
  - **[fact]** Swiss R 300.9, 1.2.2 "Örtliche Kontrolle", p. 516: a person checks on site that a disturbed element (turnout, level crossing, GFM) is free, and for a turnout "alle Zweige bis zu den Enden der GFM". 2.1.3, p. 517: the dispatcher may reset a disturbed GFM by emergency operation only after the local check shows it free. 2.1.4: the dispatcher records the last move over the element and checks no train is in the disturbed section. 2.2: the disturbed section is driven "auf Sicht", in sight, until the second move. 2.3.3: a turnout can be moved despite an occupied indication after a local check. 4.3.2 lists "GFM trotz freiem Zustand belegt" as a cause of a turnout not moving.
  - **[inference]** An occupied reading with no known train is handled as a disturbance. Nothing is cleared on the system's own word. A person checks, the reading is reset, and the next move runs on sight.
  - **[fact]** Model software: Rocrail marks an unexpected occupied block "Ghost" and cuts power or blocks it for other trains (Block General). JMRI shows UNKNOWN for blocks without detection (Dispatcher help).

#### 3.2 Model railroading

- RailCom detection and train numbers.
  - **[fact]** Win-Digipet reads the address from a RailCom-capable decoder through a detector (Tams RC-Link, up to 24 local detectors) and uses it for train number identification and for detecting wrong-way runs. Handbuch 2021, 3.9.7 and 16.13.8, 16.13.9, pp. 134, 955 to 956. It also offers to create a new vehicle when an unknown address is read.
  - **[fact, secondary]** Forum text: RailCom detectors report address per block, ordinary detectors report occupancy only, and in iTrain without RailCom the loco must be placed by hand. Unverified for the product.
  - **[inference]** RailCom answers "which loco is in this block". It gives no position inside a block and does not report cars without a decoder.
- Lissy. **[fact, secondary]** Win-Digipet lists Uhlenbrock Lissy for wrong-way detection (3.9.7). The Uhlenbrock manual (Bes68000-04) could not be read, so what Lissy reports is unverified. A search summary says it reads address, train category, speed and direction by infrared at fixed sensors.
- Camera projects.
  - **[fact]** "pi-detection-zones": camera and OpenCV on a Raspberry Pi; compares each frame with an empty background; marks user-drawn zones occupied or free; "the first step towards detecting trains on a model railway, using only a camera". Limits: fixed camera, stable lighting, a stationary object keeps a zone occupied. No accuracy given; "Early development and experimental". https://github.com/ioannisp7/pi-detection-zones
  - **[fact]** "railway2026": cameras compare areas with an empty-track baseline and report clear, occupied or unknown, over MQTT for JMRI. Aim: avoid wiring and rolling stock changes. Shunting areas where "a few frames per second is often enough". "Active development - not ready for download or operational use." https://github.com/davidgoddard/railway2026
  - **[fact]** Both detect occupancy in fixed zones. Neither finds or identifies individual cars with a neural network.
  - Not found: a published model-railroad project with a neural-network box detector for cars, and no commercial optical system was reached. A search returned only full-size railway work.
- Uses named across the sources. Finding trains at start-up (RailCom address read, Win-Digipet vehicle assistant); wrong-way detection (Win-Digipet with RailCom or Lissy); train numbers on the display (Win-Digipet); occupancy where no wiring exists (camera projects). Not found for lost cars: no model product in the sources checks that a train has all its cars. Rocrail and JMRI use full-length detection or the loco's own length instead (JMRI "Train Detection: Entire Train, Head and Tail, Head Only").

### What carries over to a model railroad with point sensors plus a slow whole-layout camera

- **[inference]** Stop at a place in a block from a sensor plus distance. Every program does it. JMRI's Stop Point with a correction at each block entered and left is the closest to a design with a second source.
- **[inference]** Choose the stopping place by train length, as the real boards and Win-Digipet's platform start, middle, end do. A short train then stops at its own place and not at the far end. The inputs are train length and block length. Rocrail adds a minimum margin of 20 units per block.
- **[inference]** Keep the signal or block end as the latest stopping place for every train, as FDV 5.2.1 does. The length-based place is a normal place before it, and a failed stop falls back to the end.
- **[inference]** Per-loco speed calibration is the one input all five programs need. Rocrail BBT learns it from normal stops; the others measure it. A calibration changes when the decoder changes.
- **[inference]** A slow camera cannot be a stopping sensor. It fits the uses on real railways: confirm the train is complete, check that nothing stands past a clearance point, and judge an occupied reading with no known train. This follows the Swiss pattern: a second check resets or clears a reading, and the dispatcher never clears it on the first source's word.
- **[inference]** Treat a camera box as a claim to confirm, not an event. The camera projects found give occupancy only, with no accuracy stated, and need a fixed camera and stable light. A rule built on a missed or false box should clear itself and stop no more than needed.
- **[inference]** A reading "occupied, no train known" should raise a disturbance, as Rocrail's Ghost and Swiss R 300.9 do, and be proved clear by a second source (here the camera) before reset. Sight-speed running until proved clear is the Swiss rule.
- **[inference]** Identity does not come from the camera for free. RailCom and Lissy give identity at a detector. A camera box gives place and size.

### Sources not reached

- iTrain manual (no public manual, none inside the program file); iTrain claims are forum-level only.
- Freiwald TrainController manual (freiwald.com gave no link; only tc-wiki.de user documents and a Scribd copy were seen).
- Ril 301 Signalbuch and Ril 408 (German current text); only the 1959 ESO and Wikipedia were read.
- SBB sector rules and any SBB regulation outside the FDV.
- GB Rule Book TW1 section 39 and the RSSB car-stop-marker standard text.
- Uhlenbrock LISSY manual (the download returned a web page, not the PDF).
- www.rocrail.net and www.jmri.org (not needed: wiki read at rocrail-wiki.net, JMRI help read from GitHub raw files).
- Win-Digipet forum posts (only seen in search results).
