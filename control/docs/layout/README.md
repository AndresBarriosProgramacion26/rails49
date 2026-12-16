# Layout

The layout interface is a core app, `layout`: always running,
hardware-independent, and the only writer of what the hardware is asked to do
([ADR-0043](../adr/0043-the-layout-interface-is-a-core-app-and-hardware-hangs-under-it-by-address.md)).
Above it the railroad is blocks, transits and trains; below it is the **device
vocabulary**, one retained state topic per device
([BUS.md](../../../bus/docs/BUS.md#device-vocabulary)). Nothing above this app names a
device and nothing below it names a transit, which is what lets two hardware
systems drive one railroad with no ownership table anywhere.

It is the physical binding of the interface, and the normative one: the
`simulator` is the other binding of the same contract, and where the two could
differ the physical railroad decides
([ADR-0030](../adr/0030-the-physical-railroad-is-the-normative-binding.md)).
Neither knows about the other, and a run has one of them.

The general contract is [SYSTEM.md](../SYSTEM.md#layout-interface), which is
where the topics and their payloads are. This page is what this app does with
them. What a translator does with each device row is in that translator's
own repository.

## What it reads and writes

*Reads* the layout — the transits a `move` may name, and the signal standing at
each block end — and the **roster**, which is how a train becomes the addresses
that answer for it. Nothing else of the railroad's: the points a transit needs
ride on `align`
([ADR-0031](../adr/0031-the-layout-carries-the-points-a-transit-needs.md)), so
this app throws what it is told and holds no table of its own.

*Subscribes* `tc49/layout/align`, `tc49/layout/move`,
`tc49/layout/power_wanted`, `tc49/layout/driving_wanted`,
`tc49/layout/take_wanted`, `tc49/layout/throttle_alive`,
`tc49/layout/throttle_wanted`, `tc49/layout/function_wanted`,
`tc49/layout/cv_wanted`, `tc49/dispatch/train_placed`, `tc49/dispatch/train_removed`,
`tc49/dispatch/state/aspects`, `tc49/dispatch/state/moving`,
`tc49/dispatch/state/allocation`, read once as it starts,
`tc49/schedule/state/facing`, `tc49/occupancy/state/block_lengths`,
`tc49/layout/sensor`, `tc49/layout/state/device/#` and
`tc49/layout/state/wanted/function/#`, the function rows it writes, read back.

*Publishes* `tc49/layout/state/wanted/traction/<addr>`,
`tc49/layout/state/wanted/function/<addr>/<number>`,
`tc49/layout/state/wanted/point/<addr>`,
`tc49/layout/state/wanted/signal/<addr>`, `tc49/layout/state/wanted/track`,
`tc49/layout/state/power`, `tc49/layout/state/driving`,
`tc49/layout/state/taken`, `tc49/layout/state/functions`,
`tc49/layout/state/unknown_sensors`, `tc49/layout/state/overdue`,
`tc49/layout/state/settled/sensor/<block>.<end>`, `tc49/layout/pass_timed`,
`tc49/layout/cv_asked` and `tc49/layout/cv_answered`.

The facing is the one topic here that is nobody's hardware and nobody's
command: it is the scheduler's state, and this app reads it because the sign of
a speed cannot be composed without it and there is nowhere else it lives
([ADR-0052](../adr/0052-layout-reads-facing-and-composes-the-sign-of-a-speed.md)).
Whether a train is moving is the second of that kind, the dispatcher's, and
read for one thing only — when a drain may cut the supply, below
([ADR-0078](../adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md)).
Nothing else here branches on it: a `move` is acted on because it was granted.

A block's length is the one `tc49/occupancy/state/block_lengths` gives for it,
the row the occupancy service writes, and the drawing's for a block that row
does not name ([#1899](https://github.com/rails49/rails49/issues/1899)). A
name in the row that is no block of the drawing is passed over, and a row that
cannot be read leaves the one before it standing. A move acted on takes the
length that holds then for the block it enters and keeps it for that
crossing: a length published while a train is in the block changes nothing
for that train until its next move into the block. That length places the
creep point of a far stop, decides whether a train is shorter than the block
for a centered stop and places its target, and is the length a pass timed
records.

## The command line

```
python -m tc49.layout --broker <host:port> --store <url>
```

Two flags, the ones a compose service passes: where the broker is, and where
the store serves the documents the railroad is built from
([ADR-0059](../adr/0059-the-bus-is-a-broker-each-app-is-its-own-process-and-the-bridge-is-deleted.md),
decision 5). Started against an empty broker with no store and no other app
running, it waits for the broker, reads the store's record of the railroad
loaded last (`GET /loaded`) and then its two documents — retrying until the
store answers — waits out the moment the broker takes to hand back whatever
traction rows the last process left, publishes its own retained rows and stays
up. It exits on nothing but a signal.

**It starts on the railroad the store records**
([ADR-0072](../adr/0072-the-railroad-is-loaded-from-a-settings-dialog-and-the-store-records-which.md),
decision 5). Each time it is built on a railroad — on the way up, and on each
gesture it answers — it writes that railroad's name to the record (`PUT
/loaded`), so a box comes back on the railroad its rails were built to. Nothing
on the command line names one: a box that records none stands until its first
railroad is loaded or created in the settings dialog, and a recorded railroad
the store no longer has is refused as any starting point is, the record left
for the next load to overwrite.

**How long a throttle may go silent is not a flag.** It is the
installation's, the same whatever railroad is loaded, so it comes from
`installation.yaml` at the store root (`GET /installation`), read once as the
app starts, before any railroad is loaded: none is 5 s, and one that does not
read is said in the log and treated as none. A person sets it on
`settings_wanted`, 2 to 60 seconds, and `layout` writes it back there
([DEPLOY.md](../DEPLOY.md#a-silent-throttle),
[#1132](https://github.com/rails49/control/issues/1132)). The sensor silence
and the arrival allowance are read and written the same way, beside it in the
same document: none is 3 s and 60 s, the allowance set from 5 to 600 seconds
([#1149](https://github.com/rails49/control/issues/1149),
[#1188](https://github.com/rails49/control/issues/1188)). So are the confirm
time and the clear hold, how long a reading must stand before it is acted on:
none is 0.3 s and 1 s, each set from 0 to 5 seconds
([rails49/.github#88](https://github.com/rails49/.github/issues/88)).

The broker before the documents, because a railroad the store has not got is
one this app **stands** on: up, naming no railroad (`""`) on
`tc49/layout/state/railroad` and publishing nothing else, until a person picks
one it can read
([ADR-0060](../adr/0060-the-railroad-is-chosen-while-the-apps-run-not-at-startup.md),
[#564](https://github.com/rails49/control/issues/564),
[#727](https://github.com/rails49/control/issues/727)). A box whose store is
empty is an ordinary state, and the gesture that ends it comes over the bus.

That last wait is what the constructor's zeroing needs on this binding: a
traction row is retained, so a broker that outlived the last process hands the
speed it was left at back verbatim, and the row's one writer is this app
([#333](https://github.com/rails49/control/issues/333),
[ADR-0054](../adr/0054-the-railroad-comes-up-at-rest-and-points-replay.md)).
The in-process bus had those values synchronously; a broker sends them moments
after the subscription lands.

The app is constructed on the bus like the rest of them, with the two
documents the railroad is — the layout it answers for and the roster of stock
that runs on it — and the run clock. The installation's settings are
arguments with defaults, the confirm time and the clear hold among them:

```python
LayoutInterface(bus, layout, roster, clock)    # 0.3 s and 1 s
LayoutInterface(bus, layout, roster, clock, confirm_time_s=0.1, clear_hold_s=0.5)
```

The clock is required rather than defaulted for the bus's reason: an app given
none would wait against a clock that never moves.

**Whoever owns the loop calls `settle()`**, which is what acts on a level that
has stood long enough. In the deployment that is this app's own process: each
turn it advances the clock to wall time, calls `settle()`, drains the bus and
waits on it. The harness stood this app and the `dccex` translator in one process
where the simulator would be
([#314](https://github.com/rails49/control/issues/314)) until #587; the
translator is [`dccex`](../../../dccex/) now, so a
run on steel is this process and that one on a broker, and the loop is the
same either way. The wait ends when a message arrives, so a report
is taken as it comes, and when the next count comes due: `due()` gives the
clock reading at which the next confirm time or clear hold ends, so a level is
acted on as it has stood, and a train standing for its far sensor is given its
speed back as the clear hold ends. It gives the reading at which the next step
of a speed changing under momentum is to be written as well, a braking's steps
among them (*The traction write* below).
A detector publishes a level *change* and nothing
else, so an owner that called `settle()` on a message alone would sit on a
quiet railroad holding an arrival nobody was told about. With neither, the
wait lasts one period, 0.1 s, which is the resolution of what else `settle()`
does by the clock: the sensor silence, the arrival allowance, the point gap
and the throttle silence. The suite drives the clock rather than sleeping
on it and calls `settle()` itself.

**The same loop says the app is up.** Once a second by the monotonic clock,
whatever the period, it publishes `tc49/layout/alive_confirmed` with `{}`, so
something off the box can cut track power when the box goes silent. Standing
and reloading are outside the loop and say nothing. The simulator says it in
`layout`'s place, for the page, which names an app it has not heard for 3 s
([#716](https://github.com/rails49/control/issues/716),
[#1113](https://github.com/rails49/control/issues/1113), [BUS.md](../../../bus/docs/BUS.md)).

**Whose levels those are, on a physical railroad, is a person's.** No camera
publishes `tc49/layout/sensor` yet, so somebody types them a line at a time and
what they type is published as the report a detector would write, and said
again each second, by `tc49 readings` — that keyboard as a client of the broker beside this app
rather than in one process with it
([#315](https://github.com/rails49/control/issues/315),
[#379](https://github.com/rails49/control/issues/379)). This app is told
nothing about it: a typed level waits the confirm time or the clear hold, goes
out on its row and completes a crossing exactly as a camera's does, which is
the whole of what standing in for hardware means.

A box runs `python -m tc49.simulator` where it does not run
`python -m tc49.layout`, which is what makes it a simulation rather than steel
([DEPLOY.md](../DEPLOY.md)): a run has one binding
of the interface and neither knows the other exists
([ADR-0030](../adr/0030-the-physical-railroad-is-the-normative-binding.md)),
and the benchmarks measure a railroad nobody has to power on.

## The three command rules

Each of them exists because the bus promises less than it looks like it does,
and each turns a command that was true once into a no-op rather than into a
collision.

**Align before move.** The two commands have two publishers and the bus
promises no ordering between topics, so a `move` naming a transit no `align`
has named is **held** until one does, and the points are written first.
Starting a train onto points that were never asked for is what the rule
prevents, and this is the only component that sees both commands. The `move`
is not held for the points' gap or a reported point's report: the dispatcher
sends it only once the transit is on `state/set`
([#1432](https://github.com/rails49/control/issues/1432)). An `align` names its
transit before every grant, so a held command waits for the next frame and not
for a timer.

An `align` authorises **one** crossing and the move that is acted on spends
it, so the rule guards every crossing of a transit and not only its first. A
record of every transit ever aligned would pass the check forever after the
first move, which is a train sent over points that have not thrown or that a
later `align` for a crossing route has since thrown the other way (#305). This
fails closed — a move with no `align` of its own waits — and costs nothing in
the ordinary order, the points being thrown for each crossing whether or not
this app remembers the last one.

**A reported point is waited for.** Each point on an `align` says whether its
address is reported. The transit is listed on `state/set` only once each
reported point has a `device/point` saying the position the `align` asked
for, so a point that fails to throw holds the train at its signal rather than
sending it the wrong way. From when the move is acted on until its entry
sensor has read occupied then clear, the train then being past the points, a reported point saying another
position stops the train, as an arrival does; a throttle may drive it on. What the
block left reads does not come into it. A throw by hand waits for nothing
([ADR-0097](../adr/0097-a-reported-point-lies-where-device-point-says-and-a-train-waits-for-it.md)).

**The near-end check.** A `move` is acted on only if that train is standing at
the transit's near end
([ADR-0047](../adr/0047-the-dispatcher-grants-on-events-and-the-boundary-leaves-the-contract.md)).
At-least-once delivery can repeat one minutes late, and after arrival the train
has left the near end — so a redelivery is a no-op **on state alone**, with no
clock, no stamp and no agreement between apps. The same check refuses a command
overtaken by a hand's placement and one naming a train no longer on the layout.
Where each train stands comes from `train_placed`, `train_removed` and the
moves this app has itself carried out. Those are events, which the broker does
not keep, so the app starts from the dispatcher's retained
`state/allocation`: each train it names in a block of this railroad stands
there ([#960](https://github.com/rails49/control/issues/960)).

**No move while the rails are dead.** Nothing is acted on while `state/power`
reads `off`
([ADR-0041](../adr/0041-the-layout-says-whether-a-train-may-move-and-the-run-holds-when-it-may-not.md)).
That is what makes a restart safe, and it has teeth on every one of them now
that the app comes up with the railroad off. A command that arrives dead is
**kept**, one per transit, and not acted on: the dispatcher granted it, and
`on` resumes every granted move
([ADR-0078](../adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md),
decision 6). When `state/power` next reads `on`, each kept command is put back
through all three rules, so a train taken off or placed elsewhere meanwhile
fails the near-end check and its move is dropped then. Through a drain the
supply is on, and a `move` is acted on as it is while `on`: the train runs
through the next block and stops at its far sensor, and the drain ends after it
(ADR-0078, decision 4; [#862](https://github.com/rails49/control/issues/862)).
The value read is `state/power` as this app states it: folded from what the
hardware reports below, with a drain and a cut held over the fold, so a
`move` arriving while a cut is in flight is kept although the station still
reports the supply live.

A held or kept command meets all three at the moment it is acted on and not at the
moment it arrived, since the railroad can move under it while it waits.

**Every payload is read and never trusted**
([BUS.md](../../../bus/docs/BUS.md#event-inventory), rule 4). Nine topics from six
publishers reach this app and it answers none of them — it reports observations
— so a frame that cannot be read is **dropped**, silently and to the trace, and
so is a command the layout contradicts: one naming a transit this railroad does
not hold, or one whose transit reaches neither end of the block the command says
the train is entering. Either way the command names no near end for a train to
be standing at.

## The traction write

On a `move` it acts on, this app publishes
`tc49/layout/state/wanted/traction/<addr>` for every car of the train that has
an address, at the train's speed limit where its front is, and
writes those addresses `0.0` at the arrival (*Arrival* below). A speed comes
in as scale km/h and changes under momentum (*How fast*, *How soon* and *At
the far sensor* below).
It is the last thing between the device vocabulary and a wheel turning, and it
is the one write here that composes two facts rather than passing one on.

That is a train this app is **driving**: in `automatic`, with no throttle
holding it. A train a throttle holds gets the far sensor's stop and not the
speed limit, the same rows being where its lever lands, and a train nobody
drives in `manual` gets neither write (*Who drives* below).

**The speed limit**
([#1659](https://github.com/rails49/control/issues/1659); GLOSSARY.md,
**Speed limit**, **Passing speed**, **Stopping speed**, **Maximum speed**).
A train this app drives runs at the speed limit where its front is, and this
app works out every speed itself: it reads no `speed` on `tc49/layout/move`.

- **Where the front is.** In block Y, short of its far sensor: from Y's entry
  sensor's first `occupied` report in the order of the move's sensors since
  the move into Y was acted on, or from that level having stood, until Y's
  far sensor's first `occupied` report in order. Past Y's far sensor: from
  that report until the next block's entry sensor reports. A train placed in
  a block, and one standing where its last move ended, is in that block. A
  move out of it finds the front past the far sensor at once where the
  sensor the move leaves by reads `occupied` when it is acted on, and from
  that sensor's next `occupied` report otherwise. Y's far end is the end the
  train leaves Y by: the end opposite the one it entered by, or the end its
  move out leaves by. With no move out of Y the far sensor's report changes
  no limit, the arrival stops the train (*Arrival*), and a speed given back
  to a train standing for that sensor is Y's limit.
- **The limit**, in scale km/h. Short of Y's far sensor: Y's passing speed,
  whatever the signal at Y's far end shows. Where that signal shows `stop`,
  the lower of Y's passing speed and Y's stopping speed, 30 where Y gives
  none, is the limit for a train this app started from standstill in Y and
  for one that ran at or below that lower speed as its front came into Y or as that signal went to `stop`,
  each until its front comes into another block or that signal goes to
  `stop` with the train above it
  ([#1919](https://github.com/rails49/rails49/issues/1919)), for a
  train with no count in Y (*A stop at the far sensor*
  below): one standing where it was placed or where its last move ended, a
  move out of that block included, and one whose entry sensor gave no report
  in order ([#1885](https://github.com/rails49/rails49/issues/1885)), and for
  a train whose move ends in a centered stop in Y (*A centered stop* below).
  Any other train that enters Y is not held to Y's stopping speed. An end
  `tc49/dispatch/state/aspects` does not name reads `stop`, which covers an end
  with no signal and the time before the first value. A block that gives no
  passing speed sets no limit, and the limit is the train's maximum speed.
  Past the far sensor, short of the next block's entry sensor, the limit is
  the one the train will have at that entry: the next block's passing speed,
  and the train's maximum speed where that block gives none
  ([#1884](https://github.com/rails49/rails49/issues/1884)). Every limit is
  held to the train's maximum speed, and a speed asked to its top speed
  (*How fast*).
- **When it is asked.** A train this app drives is asked its limit when a
  move acted on gives it a speed: a start from standing, a move onward, `on`
  after a cut, a take-up, and a speed given back after a clear hold or after
  both sensors were unknown. At the entry sensor's first `occupied` report in
  order, up or down, so a train slower than the block's limit speeds up to
  it. At the far sensor's first `occupied` report in order where a further
  move carries the train on. At each
  `state/aspects` that changes the limit of a train running short of its far
  sensor, or takes its far signal to or from `stop`: where the far signal has
  left `stop` the train goes to its limit from the speed it has, and where it
  has gone to `stop` it starts a far stop from where the count puts it
  (below).
- A speed is reached under momentum (*How soon*). A train that stands is
  started by a move and never by an aspect, and a train braking for the
  target of a centered stop is written nothing until a move onward is acted
  on. A train a
  throttle holds is written nothing by any of this. What a release does is in
  *Who drives* below.
- **Where it is said.** Each train's limit is said as `limit` in its entry on
  `tc49/layout/state/speeds`, rounded to 0.1, whoever drives it: a train a
  throttle holds has it said and is not held to it. A train standing in a
  block with no move out of it has the block's stopping speed, or its
  passing speed where that is lower, as no signal ahead shows `caution` or
  `clear`; a train this app holds no block for has
  its maximum speed. A change of the limit alone publishes a new row
  ([#1660](https://github.com/rails49/control/issues/1660)).

**How fast** is the speed limit, a magnitude in scale km/h
([#283](https://github.com/rails49/control/issues/283),
[rails49/.github#90](https://github.com/rails49/.github/issues/90)). The sign
is this app's to give, from the facing and the train's cars (*Which way*
below). The km/h is turned into each car's fraction of its maximum
through the speed curve for its address, `tc49/curves/state/curve/<addr>`,
one curve for both ways the car runs, and through the assumed curve where no
row has come: a straight line from 0 to 250 km/h at full. A curve's last
point is at full, so no rule is read above it
([#1534](https://github.com/rails49/control/issues/1534)). A train runs at most
at its **top speed**, the lowest `top` of its locomotives' curves, and one
asked for more runs at that. Within a grant a train runs at most at its
**maximum speed**, the lowest `max_speed` of its cars whose kind is
locomotive, or 60 km/h for a train with none
([#1564](https://github.com/rails49/control/issues/1564)). Every limit is held
to it, so a train runs at the lowest of its limit, its maximum speed and its
top speed. A lever is held to the top speed
only. How quickly a train gets to the speed is *How soon*: above its
full-power speed it gains speed more slowly the faster it runs, up to any
speed asked. A fraction is written to six decimal places. A
row that arrives writes nothing. A train reads its locomotives' curve rows,
and its top speed from them, when it starts from standstill: a grant's start,
a speed given back or a lever's speed. It holds them until it next stands,
through every change of limit, change of speed and braking, so a row that
comes while a train runs changes no fraction written to it until its next
start. A change that writes `0.0` on its way to the other direction keeps
them. The installation's scale is read at each write.

**How soon** is momentum
([rails49/.github#90](https://github.com/rails49/.github/issues/90)). This app
holds, for each train, the speed it last wrote and the speed asked, both in
scale km/h, and changes the one towards the other in steps 0.1 s apart. Where
the magnitude shrinks it falls at the train's deceleration, in scale km/h per
second. Where a throttle's lever asked the lower speed, `0` included, the
train coasts to it instead: it falls at the coasting rate, 5 scale km/h per
second, the same for every train and at every scale, from 80 km/h to a stand
in 16 s ([#1912](https://github.com/rails49/rails49/issues/1912)). While the
throttle's brake is held (GLOSSARY.md, **Brake**) the train falls at its
deceleration towards 0, below the speed asked too, and gains no speed,
whatever the lever asks. Released, the train goes from the speed it has to the
speed asked: up at its acceleration, or down at the coasting rate. The step
that writes `0.0` to a braked train sets the speed asked to 0 and ends the
change, as a lever's `0` reached does, so the train stands until a later frame
asks a speed. A braked train that stands is written nothing. A lever raised
then is the speed asked of it, and the train starts towards it once the brake
is released ([#1913](https://github.com/rails49/rails49/issues/1913)). A train in
shunting (*Who drives*, below) rises at 30 scale km/h per second, more slowly
above its own full-power speed by the rule below, and falls at 45, the same
for every train and at every scale, tuned or not. It does not coast and no
brake slows it ([#1914](https://github.com/rails49/rails49/issues/1914)).
Where it
grows it rises at the train's rate at the speed the step
starts from: its acceleration `A`, in scale km/h per second, up to its
**full-power speed** `K`, in scale km/h, and `A` × `K` ÷ `v` at a speed `v`
above it, at the maximum speed and above it too
([#1575](https://github.com/rails49/control/issues/1575)). A locomotive's
full-power speed is its `full_power` percentage of its `max_speed`
([LAYOUT.md](../store/LAYOUT.md)). A train gains speed, at each speed, at the
lowest rate any of its locomotives has there: `A` is the lowest `acceleration`
of its cars whose kind is locomotive, and `K` the lowest of their
`acceleration` × full-power speed, divided by `A`, which may be above the
train's maximum speed. Its deceleration is the lowest `deceleration` among
them. A train with no locomotive gains speed at 30 up to 19.8 km/h, 33 % of
60, and falls at 45
([#1564](https://github.com/rails49/control/issues/1564)). A locomotive of
acceleration 30, maximum speed 80 and `full_power` 25 gains 3 km/h a step up
to 20 km/h, 1.5 a step at 40 and 0.75 a step at 80. One of acceleration 30,
maximum speed 60 and `full_power` 33 reaches 19.8 km/h after 0.66 s and
60 km/h after about 3.4 s: from `K` to a speed `v` takes
(`v`² − `K`²) ÷ (2 `A` `K`). The Stock view's speed graph draws this rule
from its own copy, `ui/src/model/momentum.ts`
([#1636](https://github.com/rails49/control/issues/1636)). All of these are read off
the roster at each step, so a train the roster is read again for runs at what
it reads. The throttle holding a train may replace its acceleration,
deceleration and full-power speed on `momentum_wanted`, from the next step, a
change under way included, until the train is released by anybody or the
railroad is built again; then the train is back to its locomotives' values.
Tuned values are never saved
([#1566](https://github.com/rails49/control/issues/1566),
[#1577](https://github.com/rails49/control/issues/1577)). The first
step of a change is half a step, written in the turn the speed is asked. A
step never passes 0: it writes `0.0`, and the next goes up the other way. A
grant's start, a change of limit, a speed given back and a lever's speed, its
`0` included, are reached this way, and a train already at the speed asked is
written nothing. `settle()` writes one step a call, once it is due, 0.1 s
after the last was due. A call that comes late leaves the next step due
sooner, and `due()` then names a time already past, so the loop calls again
at once: a change of speed and a braking last as long as their rates say,
however late a turn of the loop comes. Every
stop this app makes of its own, bar the braking for a centered stop's target
below, is written at once and
ends the change under way: the arrival's, the one for both sensors unknown,
the overdue stop, a release, a placement, a removal, a withdrawal, a wrong
point report, a cut and the reverser's. A lever frame with `at_once` true, the
throttle's stop button, is not reached under momentum (*The lever*, below).

A train ramps up from 0: the first step from standstill is a half step of
its acceleration, 1.5 km/h at the default 30 km/h per second, whatever its
curve rows say. The steps after it go on at the train's rate at the speed
each starts from. This holds for every start from 0: a grant's start, a speed
given back, a lever's speed, and the start after a step that brought a change
of direction to `0.0` (#1881).

**At the far sensor** a train this app drives is written `0.0` at the
arrival, at once, from the speed last written (*Arrival* below). A train may
enter a block by either end, and the far sensor is the one at the end it
leaves by: a train that comes in at `A` stops for `B`, and a train that comes
in at `B` for `A`. The far sensor's first `occupied` report writes a train
this app drives nothing. A train a throttle holds is written `0.0` at once in
the turn of that first report (*Who drives, and a person's throttle* below).

The **final braking rate**, 45 km/h per second, is the highest rate at which
a train this app drives slows short of its far sensor: to creep speed in a
far stop, and to the target of a centered stop (below). It is a constant in
the code (`FINAL_BRAKING_KMH_S`), the same at every scale, and is no setting.

**A stop at the far sensor**
([#1662](https://github.com/rails49/control/issues/1662),
[#1885](https://github.com/rails49/rails49/issues/1885); GLOSSARY.md,
**Creep speed**, **Creep point**, **Far stop**). A train this app drives to a
stop at a far sensor slows at one rate from its entry sensor's report to
creep speed at the creep point, 30 mm and 5 % of the block's length before
the sensor, and runs at creep speed from there to the sensor.

- **Where the train is in the block.** From the entry sensor's first
  `occupied` report in order since the move was acted on, this app counts how
  far the front has run past that sensor: each speed held for the train, as
  mm/s on the track at the installation's scale, times how long it stood, on
  the run clock, summed from 0 at that report. In a far stop the count adds
  `v` × report delay, where `v` is the speed held at that report and the
  report delay is the installation's `report_delay`; with a report delay of 0
  it adds nothing. No sensor adds to it. A centered stop corrects the count at
  the entry sensor's `clear` (below). Nothing of it is on the bus. A train
  with no such report has no count and does not creep: the arrival stops it.
  Such a train, one placed in the block or one whose entry sensor reported
  out of order, is held to the block's stopping speed (*The speed limit*
  above).
- **The far stop.** It applies to a train this app drives whose front is
  short of the far sensor of the block its move enters while that sensor's
  signal shows `stop`. A train whose route goes on — its `move` says `last`
  false — takes it in every block, whatever the block's stop position
  ([#1681](https://github.com/rails49/control/issues/1681)). With `C` the
  **creep speed**, 10 km/h, and the **creep point** 30 mm and 5 % of the
  block's length on the track before the far sensor (`creep_point`): from the
  entry report the train slows at one rate from the speed `v` it has to `C`
  at the creep point. The rate is (`v`² − `C`²) ÷ (2 × the distance left to
  the creep point), with speeds in mm/s: the lowest that reaches `C` there.
  A train at or below the block's stopping speed, or its passing speed where
  that is lower, at the report is held to that speed (*The speed limit*
  above): it speeds up to it, and slows at one
  rate from there once it runs at it
  ([#1919](https://github.com/rails49/rails49/issues/1919)). Where the far
  signal goes to `stop` with the train already in the block, the same holds
  at the speed the train then has, and the rate is worked out from where the
  count puts it then.
- A train faster than its limit at the entry report is brought down to the
  limit at its deceleration, and slows at one rate from there.
- **A block too short.** Where the rate is above the train's deceleration,
  the train runs at its limit, and at each step where the distance it needs
  to slow from the speed last written to `C` at its deceleration, (`v`² −
  `C`²) ÷ (2 × deceleration), reaches the distance left to the creep point
  less one step's run, it is asked `C`. It slows at its deceleration. Where
  that would miss the creep point, it slows at the rate that just reaches
  `C` there, never above the final braking rate. A train past the creep
  point and above `C` slows at the final braking rate.
- At `C` it runs on to the far sensor, and is written `0.0` at the arrival.
  A train that reaches the far sensor still above `C` is written `0.0` at
  the arrival from the speed it has.
- The creep never raises a speed: a train asked less than `C` keeps that
  speed to the far sensor.
- The far signal leaving `stop`, and a move onward acted on, end the far stop:
  the train speeds up from the speed it has to its limit. A train a throttle
  holds is written nothing.

In N with a deceleration of 15 km/h per second and no report delay, a train
that enters a 1000 mm block at 30 km/h slows at 0.755 km/h per second to
10 km/h at the creep point, 920 mm past the entry sensor. A report delay of
0.5 s at 30 km/h adds 26 mm to the count, so the rate is worked out over
26 mm less. Entered at 80 km/h, a 200 mm block, its creep point 160 mm past
the entry sensor, slows it at about 34 km/h per second, and a 100 mm block
at 45, the arrival stopping it from the speed it then has. Creep speed, the
two parts of the creep point and the final braking rate are constants in the
code, `CREEP_SPEED_KMH`, `CREEP_DISTANCE_MM`, `CREEP_PART` and
`FINAL_BRAKING_KMH_S`; none of them is a setting or on a topic.

**A centered stop**
([#1663](https://github.com/rails49/control/issues/1663),
[#1681](https://github.com/rails49/control/issues/1681),
[#1847](https://github.com/rails49/rails49/issues/1847); GLOSSARY.md,
**Stop position**). In a block whose stop position is `centered`, a train
whose request ends there, shorter than the block, comes to rest with its
middle near the block's middle.
It applies to a train this app drives whose front is in such a block short of
its far sensor while that sensor's signal shows `stop`, where the `move` that
brought it in says `last` true, the roster names the train and its length is
below the block's. A move whose `last` is false, a train as long as the
block or longer, a train the roster does not name, and a block whose stop
position is `far` take the far stop. Past that choice nothing in a centered
stop reads the roster's train length.

- **Until the whole train is in** the train runs at the stopping speed from
  the entry report, brought down to it at its deceleration, with no target.
  It is not given the far stop's one rate, and it creeps to the far sensor
  where it gets that far as in a block too short for that rate: it reaches
  creep speed at the far stop's creep point, 30 mm and 5 % of the block's
  length before the far sensor, by the count with the run over the report
  delay added.
- **The measured length.** The count at the first report of the entry
  sensor's `clear` that stands with the head in is the train's measured
  length, L̂. The count is not reset. A `clear` that does not stand, an
  `occupied` report coming inside its clear hold, measures nothing. Nor
  does one whose sensor did not read `occupied` until its first report, as
  on a return from `unknown`: the train goes on as in a far stop. Nothing of
  the measurement is on the bus.
- **The target** is the front at (block length + L̂) ÷ 2 − `v` × report
  delay past the entry sensor, by the count, where `v` is the speed held at
  that `clear`'s first report and the report delay is the installation's
  `report_delay` (`momentum.target`).
- At that `clear`, the arrival of the move, the centered stop begins. At
  each step, where the distance the train needs to stop from the speed last
  written at its deceleration, `v`² ÷ (2 × deceleration) with speeds in
  mm/s, reaches the distance left to the target less one step's run, it is
  asked 0.
- It slows at its deceleration. Where that would pass the target, it slows at
  the rate that just stops it there, `v`² ÷ (2 × the distance left), never
  above the final braking rate, and at that rate where it is past the
  target already. The rate is set once, where it is asked 0.
- It ends with `0.0`. A move back out by the end it came in at waits for that
  `0.0`.
- The far signal leaving `stop`, and a move onward acted on, before the train
  stands: it goes to the passing speed from the speed it has.
- The far sensor's `occupied` in order having stood, before the train
  stands, writes it `0.0` at once from the speed it has. Before the whole
  train is in, that is the arrival, as in a `far` block.
- A train a throttle holds is written nothing: the person stops it.

In N with a deceleration of 15 km/h per second and no report delay, a
200 mm train at 30 km/h in a 1000 mm block whose entry sensor reads `clear`
with the count at 200 mm has its target at 600 mm, needs 52 mm to stop, is asked 0 at about 548 mm and rests near 600 mm. Where the count is at
300 mm at that `clear`, the target is 650 mm, whatever the roster says. A
report delay of 0.5 s at 30 km/h moves the target back by 26 mm. The arrival
of such a move is the whole train in (*Arrival* below).

**Which way** is three facts composed:

1. **Does this move leave the end the train faces?** The move's departure end
   is the end of the origin block the transit crosses, and facing — read from
   `tc49/schedule/state/facing`, a retained state topic, so the last value is
   there even with the scheduler down — says which end the train's nose points
   at. Equal means the train goes nose-first; different means it is
   **propelled**, pushed out of the end its nose points away from. That is an
   ordinary movement and not an error. It is said of one move and never of a
   train, since the same train is propelled over one transit and nose-first
   over the next, and a propelled train enters the next block tail-first.
2. **Which end of the train leads?** The train's leading end, `head` or
   `rear`, read from the same row beside its facing (GLOSSARY.md, **Leading
   end**). The movement is **head first** where it is nose-first and the
   leading end is `head`, or propelled and `rear`, and **rear first**
   otherwise. A positive speed moves a train head first, so a train led by
   its rear is written the reverse speed. A train the row names with no
   leading end has no facing here.
3. **Which way round is this car coupled?** The `orientation` on the car's
   entry in the train, `forward` or `reverse`
   ([ADR-0045](../adr/0045-the-railroad-owns-cars-and-a-train-is-an-ordered-list-of-them.md)).
   This is what lets a locomotive at each end of a train run opposite.

So the sign sent to one car is **positive** when the movement is head first and
the car is `forward`, or when it is rear first and the car is `reverse`, and
negative otherwise. Each car's fraction is read off its speed curve, the same
whichever way that car runs.

**A move is signed once**, when it is acted on. Every later write for it uses
that answer: each step of its change of speed, a change of limit and the
braking for a centered stop's target. A facing row that arrives later does not
change it. The speed held for a train is head first positive, so no step reads
the row.

**Which cars.** Every car of the train that has an `addr`, in the train's own
order. A car whose `kind` is not locomotive but which carries a decoder is
written too, through the speed curve for its address, because a powered van is
a real thing and the address is what says a car can be told a speed. It does
not count for the train's top speed, nor for whether the train has one
locomotive (*A pass timed* below): the two places `kind` is read.

### Two refusals

**No facing, no move.** A `move` for a train with an address whose facing this
app cannot use is **held** until a facing naming the block the train departs
arrives ([ADR-0095](../adr/0095-layout-holds-a-move-until-its-facing-names-the-block-the-train-departs.md)):
none published for it, one it cannot spell, or one naming a block other than
the one the train is departing. Guessing is a locomotive driven the wrong way
down the track. The scheduler publishes the facing and the dispatcher the move,
and the bus promises no order between two writers, so the move arriving first
is ordinary running. Each facing puts the held move back through every rule, so
a train taken off or placed elsewhere meanwhile has its move dropped then. A
second `move` for the same transit replaces the one held, and there is no
timer. A command *held* for its `align` is likewise signed on the facing it has
at the moment it acts. A `move` with a `speed` and one without are acted on
alike: the speed is the speed limit (*The speed limit* above).

**No address, no command.** A train whose cars carry no address at all — the
simulator's trains are like this, and so is anything a hand moves — still gets
its `align`, its near-end check and its crossing record, and simply has nothing
to publish. That is not a failure and is not logged as one, and it is the same
answer for a train this railroad's roster does not name: there are no wheels
there to turn the wrong way, so no facing is wanted either.

### A move that reverses the train

A train whose next move goes back out through the end it came in by must not flip
with its tail on the turnout. A `move` is **held**, one per transit, where it has
addressed cars and the crossing in the block it departs is the same train's,
outstanding and `driving`, with its near end that crossing's entry sensor. The
near end is compared rather than the heading: a train leaving through the end it
came in by reverses whatever its facing says, and the comparison does not depend
on a facing that lags the train.

A `move` is held as well where the train still brakes for the target of a
centered stop and the move leaves by the end it came in at, whether the
crossing is still there or not and whoever drives the train. A move onward,
out through the far end, is not held: it is acted on at once, and the train
is given its speed limit under momentum from the speed it has.

A train standing for its far sensor (*Arrival* below) has stopped, so a move
back out received while it stands is not held and is acted on at once.

The arrival puts a held move back through every rule in the turn of its
`0.0`. A move held for a centered stop's braking is put back by the step that
writes the braking's `0.0`, in that turn, and a withdrawal asked for the move
meanwhile is answered then. A braking ended by a stop at once has its held
move put back at the next `settle()`. There is no wait between
the `0.0` and the speed: nothing reports that a train has stopped,
[ADR-0084](../adr/0084-a-reverser-moves-only-with-the-lever-at-0.md) rejected a
fixed wait as a guess at CV4, and it measured a decoder ramping through 0 with no
jolt. A withdrawal, a placement and a removal drop the held move as they drop the
other waiting moves, and a second `move` for the same transit replaces it,
unless the near-end check drops it first: one whose near end is in the block
the train left is dropped, and the held move and any withdrawal asked for it
stand. A withdrawal of the held move asked while the train runs takes effect at the arrival: stopping the
train earlier could leave it on the points, so it runs on to its far sensor, stops
there and the move never starts, `move_withdrawn` going out after the `0.0`
([#1176](https://github.com/rails49/control/issues/1176)). A placement or a removal
before then takes the ask with the move, with no answer. Under
`off` the move is kept first, and judged again on `on`. A train a throttle holds is
not held, since no speed is written for it: the person reverses with the lever.

### Arrival

A crossing remembers two things about its **entry sensor**, the end it comes in
at: `head_in`, that it has settled occupied, and `tail_in`, that it has then
settled clear. Both come from `tc49.lib.following.follow`, the function the
dispatcher reads the same sensors with. The **arrival** happens once, at the
first of:

| Reading | Result |
|---|---|
| The **far sensor** settles occupied | the arrival, then the crossing is deleted and the origin released |
| The entry sensor settles clear with `head_in`, and the far sensor is `unknown` | the arrival; the crossing stays for its far sensor |
| The far sensor goes `unknown` with `tail_in` already true | the arrival |
| The entry sensor settles clear with `head_in`, in a move with `last` true into a `centered` block by a train shorter than it | the arrival; the train's length is measured, no stop is written, and the crossing stays |

**A move that ends its train's request, into a `centered` block by a shorter
train, arrives with the whole train in**
([#1663](https://github.com/rails49/control/issues/1663), [#1681](https://github.com/rails49/control/issues/1681)). A `move`
says in `last` whether the block it enters is the last of the route of the
train's request. Where `last` is true, the block's stop position is
`centered` and the roster names the train,
shorter than the block, the move is over when the entry sensor has read
`occupied` and then `clear`, each having stood: `Facts.whole_in`, the reading
the dispatcher ends the request at. For every other move the arrival stays at
the far sensor: a train whose route goes on arrives there in every block and
waits for its way out at the far signal.

- From this arrival the arrival allowance no longer times the move, and the
  train leaves `state/overdue`.
- No stop is written to the train at this arrival, whoever drives it. Its
  length is measured at the entry sensor's `clear`, and a train this app
  drives runs on to the target worked out from it (*A centered stop*
  above).
- A move held for the arrival is put back through the rules once the train's
  `0.0` is written. A move back out by the end the train came in at, received
  while the train still runs to its target, waits for that `0.0` too.
- The far sensor still stops the train. Where it reaches that sensor with no
  further move after this arrival, a train this app drives is written `0.0`
  once that sensor's `occupied` has stood, and a held train driven on is
  written `0.0` at once on its first report.
- The train stands with its front short of the far sensor, and the crossing
  stays until that sensor settles `occupied`. On the train's next move out
  by that end, this app reads that sensor's report as this train, and the
  next block's entry sensor counts only after it. The train starts at the
  block's passing speed and goes to the next block's limit at that sensor's
  report (*The speed limit*).

**A move's sensors count in the order the train reaches them**, as the
dispatcher counts them ([GOALS.md](../GOALS.md#dispatching),
[#1498](https://github.com/rails49/control/issues/1498)). A train carried out
of X into Y reaches X's far sensor, then Y's entry sensor, then Y's far
sensor. Y's entry sensor reporting `occupied` while the head is known to be
short of X's far sensor is not the train: the head is known to be short where
this app still holds the crossing that brought the train into X, and X's far
sensor has not reported `occupied` since and is not unknown. Y's far sensor
reporting `occupied` before the head is in Y is not the train either, unless
Y's entry sensor is unknown. A report out of order writes nothing, asks no
speed limit, times no pass and is no arrival, and the move stays
outstanding. The head counts as in from the entry sensor's first `occupied`
report in order, as the speed limit counts it. A train placed in X, or one
stopped at X's far sensor, has no crossing into X left, so Y's entry sensor
counts. Where the head comes into Y while Y's far sensor already reads
`occupied`, that sensor will not report the train, so the train is stopped at
once with `0.0` and stands for its far sensor; the clear hold gives a train
this app drives its speed back. For a train this app drives, the level read
is the one that has stood, and for a held train the last level reported. The
head coming in while the far sensor's `occupied` count runs stops nothing.
Where that count stands with the head in, the entry sensor's level having
stood, it is the arrival. Where it stands with only a report from the entry
sensor, it is no arrival: the train is stopped then and stands for its far
sensor in the same way.

A move the far sensor ends with no `occupied` report from the entry sensor since
it was acted on is the arrival like any other. `layout` logs one line naming the
entry sensor, `<train> arrived at <far> with no reading from <entry>`, and
publishes nothing for it.

The arrival is `0.0` to every address this app commanded, where the crossing is
`driving` or a throttle holds the train, and nothing otherwise, since a car nothing
was sent for is a car nothing may be sent for. A train this app drives gets
its `0.0` at once, in the turn `state/settled/sensor` says the level; with a
confirm time of 0, at the next `settle()`. A train already stopped for its
far sensor is written nothing at the arrival. Then the move gives no speed
any more, and any move held for the train goes back through the rules. The entry sensor
reading occupied stops nothing: the train runs on through its block and stands at
its signal, with the whole block for a next grant to arrive in.

**The far sensor's first report**
([rails49/.github#88](https://github.com/rails49/.github/issues/88),
[#1687](https://github.com/rails49/control/issues/1687),
[#1689](https://github.com/rails49/control/issues/1689)). For a crossing that
is outstanding and `driving`, the far sensor's first `occupied` report writes
nothing and changes nothing about the move; a reading that does not stand is
no arrival. A train whose crossing is outstanding and whose train a throttle
holds is written `0.0` at once in that turn, and stands for its far sensor. A
train nobody drives is written nothing. A held train that was running also
stands until its throttle sends `0` (*Who drives* below).

A train stands for its far sensor where a throttle holds it and that sensor
reported `occupied`, or where it was stopped as its head came in (*A move's
sensors count in the order the train reaches them* above). This app gives it
no speed: not at `on`, a switch to `automatic`, a release or a sensor coming
back. Standing for the far sensor ends in one of two ways:

- The `occupied` stands for the confirm time. That is the arrival of the table
  above, with no second `0.0`.
- The sensor reads `clear` for the clear hold. A train this app drives is
  given the speed a train taken up mid-move is given: the speed limit of the
  block, and nothing in `manual`, with the power `off`, or to a train on
  `state/overdue`. A train a throttle holds is given nothing. The move stays
  outstanding. Where the level held was `clear` already, no
  `state/settled/sensor` row is published: the level that has stood did not
  change.

A further `occupied` report after a `clear` that stood finds the train
standing no longer, and stops it at once where a throttle holds it.

A stop at once ends a braking with `0.0` in that turn: `state/power` reading
`off`, the cut that ends a drain included, `train_removed`, a placement of a
train no throttle holds, the overdue stop, a wrong point report, and a release
in `manual` or after the move has ended.

For the far sensor a train stands for, a `clear` report starts the clear hold
even though `clear` is the level held, and a further `occupied` report starts
both counts again. `unknown` changes neither the stop nor a count. A move acted
on, or a train taken up by a switch to `automatic`, while the far sensor's
`occupied` count already runs is given its speed like any other. A held train
whose move is acted on then is written `0.0` in that turn, as on a first
report.
A further `move` received while the train stands is acted on as after an
arrival: the train is given its speed limit. A nonzero speed its throttle
writes a train stopped for its far sensor does not end that: a held train is
stopped once for its far sensor, and a further `occupied` report in the same
count and the arrival write nothing to one the person has driven on. Released
running in `automatic`, it is stopped for that sensor no longer, and the
arrival stops it.

**A further move carries the train through.** A further `move` for the train, this
app driving it or a throttle holding it, ends the crossing it departs as a move:
there is no stop at its far sensor, and `head_in`, `tail_in`, `reported` and the
deletion at the far sensor go on as before. The same goes for the train's earlier
crossings when this app gives the later one its speed or a throttle takes it. In
`manual` with no throttle holding the train, the crossing it departs stays
outstanding: the train finishes its move and stops at the far sensor, and its next
grant is nobody's. Without this a train nobody is driving runs on through the next
block at its last speed.

**A running train gives a move back while its head is short of its own block's
far sensor** ([#1495](https://github.com/rails49/control/issues/1495)). A
`withdraw_wanted` for the move carrying a train out of X by X's far sensor is
taken where this app brought the train into X and still holds that crossing,
and X's far sensor has had no `occupied` report since the head came in, did
not read `occupied` as it came in, and is not unknown. A move out of X by the
end the train came in at is not taken back.
The crossing into the next block goes, and the one into X is the train's
outstanding one again. Where the move taken back carried the train through,
the crossing into X takes whether that move gives a speed, its direction,
driving and arrival allowance. The train is then handled as one with no
further grant: the speed limit of X, and the stop at X's far sensor. Nothing is
written at the take-back, so a train a throttle holds keeps the person's speed,
and `move_withdrawn` answers at once. A move granted again comes with its own
`align` ([BUS.md](../../../bus/docs/BUS.md), `tc49/layout/align`). Every other running
train gives no move back, bar one held for its arrival (*A move that reverses
the train* above).

### A pass timed

A train with one locomotive that runs through a block at one steady speed is
said on `tc49/layout/pass_timed`
([rails49/.github#90](https://github.com/rails49/.github/issues/90)): the
train, the block, the end it entered by, the seconds from the entry sensor's
first `occupied` report in the order of the move's sensors to the far
sensor's first, on this app's run clock,
the block's length, how many cars the train has, its locomotive's address and
the speed last written to it, signed as written. The fields are in
[BUS.md](../../../bus/docs/BUS.md).

It is published once per move acted on, at the far sensor's first `occupied`
report in order since then and before anything that report writes: the
`0.0` of a held train. All of these hold:

- the train is on a move this app drives, or a throttle holds the train;
- the train has exactly one car of kind `locomotive` with an address. A car
  with an address and another kind, and a locomotive with none, do not count;
- the entry sensor reported `occupied` first, in order, since the move was
  acted on;
- the speed written to that locomotive did not change between the two
  reports: no step under momentum, no lever change, no change of limit, no
  braking and no stop. A change of limit the entry report itself asks is a
  change within the pass. A speed that changed and came back to the same value is one too.
  So is `state/power` reading `off` between the two reports, a short or a
  link down included, where nothing is written and the train stands until
  the supply is back;
- that speed is not `0.0`, and time passed between the two reports.

The far sensor is the end the train leaves the block by, whichever end it
came in at. A further `move` that carries the train through leaves the pass
standing. A second `occupied` report from the far sensor publishes nothing,
whatever came of the first.

Both readings come through the same detector, so its report delay cancels,
and the block's length is the distance between its two sensors, the one the
move was acted on with ([GLOSSARY.md](../../GLOSSARY.md), **Block**;
*What it reads and writes* above). The simulator publishes none:
it ignores speeds.

### A train that does not arrive

A train this app drives that has stalled or derailed while its sensors go on
reporting would otherwise run under power until a person noticed. So each
crossing holds `timed`, the run-clock reading at which this app last gave it a
speed, and `settle()` checks it against the installation's **arrival
allowance**, read at each check so a person's change holds from the next one
([ADR-0040](../adr/0040-a-cross-expires-and-an-unfinished-one-stops-the-train.md),
[#1190](https://github.com/rails49/control/issues/1190)).

**The clock starts**, with a full allowance, wherever this app writes the train
a speed other than `0.0`: the grant, a release of a standing train, a switch to
`automatic`, `on` and a sensor back after both were unknown. It starts too at a
release in `automatic` that leaves the train running, and on each crossing this
app would drive when `state/power` reads `on`. A change of limit does not
restart it.

**The clock stops** when `state/power` reads `off`, whatever turned it off,
since a train with no supply cannot arrive; and where both sensors of the block
are unknown, the train standing for that. It runs on while a train stands for
its far sensor, and a speed given back starts it again in full. A take, an
arrival and a further move
end the timing, the crossing no longer being this app's or outstanding, and a
removal or a placement drops it with the crossing. A switch to `manual`, a
drain, one sensor unknown and a wrong point report leave it running: a train
held for a wrong point report is late like any other.

**The check** comes after the levels are applied, so a far sensor that settles
in the same call is the arrival. A crossing that is outstanding and `driving`,
whose train no throttle holds, and that has been timed for the allowance is
**overdue**. The train is listed on `tc49/layout/state/overdue` as
`{train, into, reason: "no arrival for <n> s"}` and the row published, then each
addressed car is told `0.0`, and the move gives no speed any more, as a wrong
point report leaves it. The row goes out first so a reader sees why the train
stopped. Its route and locks stay held, its arrival still ends the move, and a
move held for it to reverse still waits for that arrival. Nothing retries.

**A listed train is given no speed.** `on`, a switch to `automatic`, a sensor
coming back, a new `state/aspects` and a further `move` for it write nothing
nonzero; the further move is otherwise acted on as any other, and the train
stays listed with the block it had. **It leaves the row** on its arrival, by
any of the three readings, on a take, and on a placement or a removal. A person
re-rails or unsticks it and drives it on with a throttle, or places it.

The row is published only where the list changed: once per `settle()` call,
and at the end of a take, a placement or a removal that changed it. Each build
starts it at `trains: []`.

### Removal

A train may be taken off running
([ADR-0069](../adr/0069-a-train-comes-off-while-running-and-its-track-opens-when-it-reads-clear.md)),
and a decoder in a hand keeps the last speed it was told. So `train_removed`
writes `0.0` to every addressed car of the train, held by a throttle or not and
whatever the power, and forgets any move of that train in flight: its later
readings write no speed for it, and the block behind reads clear on its own
detectors like any other. The train leaves `state/overdue`.

### Placement

The dispatcher cancels a train's requests before it accepts a placement, so on
`train_placed` this app forgets every move of that train's it holds: the one
in flight and any waiting on an `align`, a facing or the power
([#1061](https://github.com/rails49/control/issues/1061)). A train no throttle
holds that is running is written `0.0`, since a decoder lifted running keeps
its last speed. A train a throttle holds keeps the person's speed. The train
leaves `state/overdue`.

## Who drives, and a person's throttle

The railroad has one **driving mode**, `manual` or `automatic`, and at most one
throttle holds a train
([ADR-0079](../adr/0079-the-railroad-has-one-driving-mode-and-a-train-one-throttle.md)).
Neither changes the route: every train is dispatched the same, holds its block,
is granted moves and gets its points thrown and its near end checked. What they
decide is who writes the wheels
([ADR-0081](../adr/0081-a-throttle-drives-outside-a-grant-and-a-release-keeps-its-speed.md)):

| | no throttle holds the train | a throttle holds it |
| --- | --- | --- |
| `automatic` | this app, at the speed limit, within a granted move | the throttle, at any time |
| `manual` | nobody: the train stands at its signal | the throttle, at any time |

**The mode.** `tc49/layout/driving_wanted` switches it, at any power, and this
app states it on `tc49/layout/state/driving`. It comes up `manual`, and a value
a previous session left there is superseded rather than adopted. A gesture that
cannot be read is dropped. Track power reaching `off`, by an emergency stop or
the end of a drain, sets it `manual` and states it; a drain still running and
`on` leave it as it is
([#1848](https://github.com/rails49/rails49/issues/1848)).

- **To `manual`**, nothing is written. A train this app is driving finishes its
  outstanding move, is stopped at its far sensor's arrival, and stands: its
  next grant is nobody's until a throttle takes it.
- **To `automatic`**, each train with a move outstanding and no throttle is
  given its speed limit, a train standing between its sensors running
  on to the far sensor.

**Who holds which train.** `tc49/layout/take_wanted` `{train, throttle}` takes a
train for the throttle with that id. A take of a train another throttle holds
is dropped to the trace: the last take does not win. A take by a throttle
already holding another train releases that train first, as `null` would
([ADR-0089](../adr/0089-a-throttle-holds-one-train.md)). `throttle: null` releases
the train whoever holds it, which is also a panel's force release; a frame with
no `throttle` at all is dropped. This app states who holds which on
`tc49/layout/state/taken`, empty at startup. A throttle publishes
`tc49/layout/throttle_alive` once a second while it holds a train, and this app
releases every train of a throttle it has not heard for 5 s by default
(`THROTTLE_SILENCE_S`), set per installation in `installation.yaml`
([DEPLOY.md](../DEPLOY.md#a-silent-throttle)) and passed to `LayoutInterface`
as `throttle_silence_s`, checked each time the loop calls `settle()`. One a
person sets on `settings_wanted` holds from the next check.

**Taking a train writes nothing.** It keeps whatever speed it had and the
person's first movement of the lever is what changes it. Writing zero on
take-over would stop a running train the instant somebody selected it. A train
on `state/overdue` leaves it, and the person drives it on.

**Releasing it writes what the mode makes of it.** In `manual`, `0.0`. In
`automatic` with a move outstanding and the rails live (`on` or `draining`),
a running train keeps the speed the person left where that is at or below its
speed limit, and nothing is written, so a train run slowly does not lurch; one
running above the limit is brought down to it
([#1659](https://github.com/rails49/control/issues/1659)). The crossing
becomes this app's, so the next limit asked of the train is asked (*The
speed limit* above), the arrival stops it, a switch to `manual` lets the
train finish its move, and an `on` after a cut gives it its limit. A train
braking for the target of a centered stop is written nothing, and brakes on.
A train whose last speed written is `0.0` on every car, or that has none
written, or that is slowing to the lever's `0`, is given its limit
instead
([ADR-0083](../adr/0083-a-train-released-standing-mid-move-is-given-its-grants-speed.md)):
it would otherwise stand with its route held and never reach its far sensor. The
zeros written at startup and at a cut count. Either way the arrival allowance
starts from the release or from the speed given. In `automatic` with no move
outstanding, or over dead rails, `0.0`, so no speed waits on a row for the
power to come back. A release ends the brake, so a train kept running goes on
to the speed the person's lever asked, or to its limit where that is lower. A
train no throttle held writes nothing.

**A throttle drives at any time, granted move or not.** A person backs a train
up a few centimetres at a platform with no request made. A move this app is not
driving still throws its points, meets the near-end check and is recorded as
crossing, and nothing goes out on the grant. The facing refusal has nothing to
refuse there, since no sign is composed. On the first `occupied` report from the
move's far sensor this app writes a held train `0.0` at once, in that turn,
and a train nobody drove is told nothing. A held train that
was running at that report then stands
until its throttle sends `0`: until then each nonzero lever frame writes `0.0`,
and the frame after the `0` drives the train either way. A train a throttle
takes as it brakes for the target of a centered stop brakes on: each nonzero
lever frame writes nothing until its `0.0`, one of the other sign included,
and a `0` sent during the braking ends the wait for a `0`. From the braking's
next step the speed then falls at the higher of the braking's rate and the
train's deceleration, so the train stops no later than the lever's `0` asks,
and no later than the braking would have. This app gives a held
train nothing back. Where the reading does not stand, the move stays outstanding
and the person drives on. Where it stands, the move ends at the confirm time and
the wait for a `0` carries on. A take, a release, `train_placed` or
`train_removed` for the train, and `state/power` reading `off`, end the wait
without a `0`, since the throttle page puts its slider at 0 after each of them
and sends nothing. A train whose last speed written was `0.0` when it reached
the far sensor is not held
([#1421](https://github.com/rails49/control/issues/1421)). Leaving the block is
the person's responsibility: nothing stops a held train at its block's ends,
and one that leaves is a reading no move explains, which is named for a person
while the others run ([#1154](https://github.com/rails49/control/issues/1154)).

**The lever** is `tc49/layout/throttle_wanted`, a speed in scale km/h signed
for the train — positive is the way the train faces — and the `throttle`
turning it. It reaches the same rows a `move` does, one signed speed per
addressed car composed the same way. The one difference is where nose-first
comes from: a move states a destination block and the sign is composed against
the train's facing, where a lever states the direction outright. The lever is
signed at each frame with the leading end held when the frame arrives, so a
train led by its rear is written the reverse speed. A person pushes forward and
the train moves the way it faces, whichever way round the locomotives are wired
and however many of them there are. Where a facing row changes the leading end
of a train a throttle holds and the last speed its lever asked is not `0`, this
app writes `0.0` to each addressed car in that turn and ends the change of speed
under way. The train then stands until its throttle sends `0`, in the wait a
train stopped at its far sensor has, and the frame after the `0` drives it
signed with the leading end held then. The same events end the wait without a
`0`. A train whose lever was refused as a reversal (below) and has not sent
`0` since is written nothing and waits for that `0` the same way. Nothing is
written for a train whose lever is at `0`, for one no throttle holds, or for one
under a move this app drives: a move is signed once, and the scheduler changes
the facing and the leading end together at a grant. A row that changes a
train's facing and not its leading end writes nothing
([#1514](https://github.com/rails49/control/issues/1514)).

**`at_once` writes the lever's speed without momentum**
([#1851](https://github.com/rails49/rails49/issues/1851)). A frame with
`at_once` true and speed `0`, the throttle's stop button, is a stop this app
makes of its own: `0.0` to each addressed car in that turn, in either driving
mode. It ends the change of speed under way, a braking for a centered stop's
target included, drops the sign held against a reversing lever
([ADR-0088](../adr/0088-a-stop-the-layout-writes-frees-the-reverser-as-the-throttles-0-does.md))
and ends the wait for a `0` after a far-sensor stop. With another speed, the
speed is written in one write and held, with no steps, where the lever would
not be refused: a frame of the other sign on a running train still writes
`0.0`, as below, and a nonzero frame to a train braking for its target or
waiting for a `0` is handled as without `at_once`. Each frame says it for
itself.

**`braking` says the throttle's brake is held**
([#1913](https://github.com/rails49/rails49/issues/1913)). While it is, the
train slows at its deceleration (*How soon*, above), and the frame's speed is
the speed asked once the brake is released. Each frame says it for itself, and
one without it has no brake held. A frame with `at_once` is written without
momentum whatever `braking` says. A reversing lever is refused, and a train
braking for its target or waiting for a `0` is handled, as without `braking`.

**`shunting` asks for shunting** (GLOSSARY.md, **Shunting**,
[#1914](https://github.com/rails49/rails49/issues/1914)). This app holds, for
each train a throttle holds, whether it is shunting. A take starts with it off,
and a release ends it, whoever or whatever releases the train. Each frame
states it, one whose lever is refused included:

- `true` puts the train in shunting where the magnitude of the speed last
  written is at or below the **shunting speed**, 30 scale km/h. A train already
  shunting stays in it. Above that speed `shunting` is ignored and the rest of
  the frame is acted on.
- `false`, or no `shunting`, takes the train out at any speed. It keeps the
  speed it has, and its next step towards the frame's speed is at its own
  rates.

While the train shunts, the lever's speed is held to the shunting speed in
magnitude, with `at_once` too, and the train follows it at shunting's two rates
(*How soon*, above). `braking` has no effect. It works in both driving modes.
The shunting speed and the two rates are constants beside creep speed
(`SHUNTING_SPEED_KMH`, `SHUNTING_ACCELERATION_KMH_S`,
`SHUNTING_DECELERATION_KMH_S`), the same for every train and at every scale,
and no setting. Each train's entry on `tc49/layout/state/speeds` says
`shunting` and `shunting_speed`, and its `acceleration` and `deceleration` are
shunting's while the train shunts. A decoder's own shunting key stays off.

These drop a lever, and none of them is answered:

- **No `throttle`, or one that does not hold the train.**
- **Dead rails**, `state/power` reading `off`, which refuse a person's hand as
  they refuse a grant (ADR-0041). Nothing is written rather than a zero: the
  row holds whatever it last held. A lever is applied while `on` and while
  `draining`.
- **A train that stands nowhere**: never placed, or taken off by
  `train_removed`.
- **A train it has no facing for** — none published, or one it cannot spell.
  Which **block** that facing names is not asked, where a `move` asks it: the
  sign here is the lever's own, a facing lags the train it is about, and a
  lever that went dead for as long as the lag lasted would be a person pulling
  back to stop and not being heard.

**A flip at speed writes `0.0`**
([ADR-0084](../adr/0084-a-reverser-moves-only-with-the-lever-at-0.md)). A
frame whose sign is opposite to the last nonzero speed written for the train —
the lever's or a grant's, signed by the train's leading end before it is
composed onto the cars — writes `0.0` to each addressed car instead, and so
does every later frame of that sign until the throttle sends `0` or this app
stops the train: an arrival, a cut, a release that stops it, or a removal
([ADR-0088](../adr/0088-a-stop-the-layout-writes-frees-the-reverser-as-the-throttles-0-does.md)). The `0.0` a refused frame writes does not count.
How hard a decoder reverses
depends on settings the roster does not record, and behind a long train cars
can leave the rails.

## A train's functions

A throttle switches one of its train's functions by the name the catalogue
gives it: `tc49/layout/function_wanted` `{train, throttle, function, on}`
([#849](https://github.com/rails49/control/issues/849)). A frame that cannot be
read, or whose `throttle` does not hold the train, is dropped. Otherwise this
app writes `tc49/layout/state/wanted/function/<addr>/<number>` with
`{addr, function: <number>, value: <on>}` for the first car in the train's
order that has an address and declares a function of that name, on that car's
first number for it. Which way the train runs is not asked. A train the roster
does not name, or a name no addressed car declares, is dropped with a log
line. A press is accepted at any power and in either driving mode: a light is
not a wheel, and the row waits for the supply.

Besides the build's writes below, nothing else writes a function row, with one
exception: when this app lets go of a train (a release, `take_wanted` with
`throttle: null`, a silent throttle), each of the train's **momentary**
functions that `state/functions` says is on is written off, on the row a press
of its name writes ([#998](https://github.com/rails49/control/issues/998)).
Nobody holds its button any more, so the off its throttle sends later is
dropped as not the holder's, and on the real locomotive the horn would keep
sounding. Latching functions, `train_removed`, a cut and a restart leave the
rows as they are, so the lights a person left on stay on.

**A function that is `off`** (GLOSSARY.md, **Function**) is kept off. Each time
the railroad is built, this app writes `value: false` on the `wanted/function`
row of each number an `off` function sits on, for every car of the roster that
has an address, in a train or not, sorted by address and then number. It writes
them after `state/functions` is said empty and before it subscribes to the
function rows, so a row a bus that outlived the app hands back is the one just
written. A decoder that remembers a shunting or momentum key as on is put right
when the row reaches it. A press never reaches an `off` function: a car that
declares the name only as `off` is not written, and a train's functions, which
the throttle shows, leave it out
([rails49/.github#116](https://github.com/rails49/.github/issues/116)).

`tc49/layout/state/functions` says which of each train's functions are on, by
name: the `value` of the row a press of that name writes, absent where there is
no such row. This app reads the rows back, its own writes and the retained ones
a bus that outlived it hands over at start, so a light a decoder still has on
shows on after a restart. A row that cannot be read, or that no press would
write, is left out.

## A CV request

A page asks to read or write one CV of a decoder on `tc49/layout/cv_wanted`
`{id, track, addr?, cv, value?}`
([rails49/.github#116](https://github.com/rails49/.github/issues/116)).
This app is its one responder. A request it can read, and refuses for none of
the reasons below, goes out on `tc49/layout/cv_asked` with the same five
fields as the request gave them, for a translator to serve; a field the
contract does not name is left out. Nothing about a request is kept, so the
same request published twice is passed on twice.

A request is refused, answered on `tc49/layout/cv_answered` with
`{id, cv, failed}` and passed on to nothing, for the first of these that
applies, what is wrong with the request itself before the state of the
railroad:

| Refused for | `failed` |
| --- | --- |
| `track` `programming` with an `addr` | `a request on the programming track names no address` |
| `track` `main` with no `value`: a read | `a CV is read on the programming track only` |
| `track` `main` with no `addr` | `a write on the main needs the decoder's address` |
| `state/power` not `on`, `draining` included | `track power must be on for a write on the main` |
| the last `wanted/traction` this app wrote on `addr` not `0.0` | `the locomotive must stand still for a write on the main` |

A read on the main has no way back to the asker. A write while power is not
on would be lost, and one to a running locomotive could change its speed
under it. An address this app has written no traction for counts as
standing. A request on the programming track is passed on at any power and
whatever runs: the programming track is not the main.

A request that cannot be read is answered on `tc49/layout/cv_answered` with
`{id, failed}`, `failed` being `the request could not be read` and no `cv`
given, where its `id` reads, and dropped where it does not
([ADR-0034](../adr/0034-the-bridge-enforces-the-topic-the-dispatcher-the-payload.md)).

The simulator subscribes no `cv_wanted`, so under it nothing answers a CV
request, and the asker counts it failed after 15 s.

## Alignment

An `align` carries the points its transit needs as address-and-position pairs,
read from the layout by the dispatcher (ADR-0031). This app writes one desired
value per **address** and holds no table: two pairs naming one address are one
write, since one accessory output throws a crossover's two ends as a unit and a
way may name that address twice. Where two pairs on one address disagree about
the position the first is written — a way that wants one address in two
positions cannot be set at all, and the drawing's review is where that fault is
reported, not the wire.

The points are written **again on every `align`**, never only on change: a hand
may have flipped one since, and a translator throws what it is told (ADR-0043).

An `align` whose `connection` and `transit` are both `null` is a throw by hand
the dispatcher let through (ADR-0068). Its points are written like any other's,
and it authorises no crossing, so a held `move` keeps waiting. Nothing else is
checked: no lock, no power state, no run state. A frame with only one of the
two `null` is dropped whole.

## Aspects

On every `tc49/dispatch/state/aspects` this app writes `wanted/signal` for each
signalled end, looked up through the layout's `signal_at`. Ends no signal
stands at are skipped — an end nothing ever leaves carries none, a signal that
could only show `stop` being furniture. The lookup is here and not in the
dispatcher because `state/aspects` is read by the panel and by a person driving
by eye, and neither of them wants an address
([#203](https://github.com/rails49/control/issues/203)).

At startup every signalled end is seeded `stop`, and that needs no rule of its
own: a held run puts every signal to stop and the dispatcher's value names
every signalled end, so the retained value this app is handed on subscribing is
the seed. Two ends sharing one address are two writes to one topic and the last
stands, which is what one output driving two heads does.

## Sensors

**Levels in, levels out.** A detector reports presence at one block end, and
presence is a level that can be asked for at any time; the bus carries the
changes because it is an event bus
([#243](https://github.com/rails49/control/issues/243)). So this app holds each
sensor's level, settles it and passes it on, on
`state/settled/sensor/<block>.<end>`. A repeated level re-asserts what is already
held and is a no-op, which is the whole of what at-least-once delivery needs
here: no counter, no dedup.

**A block reads nothing here.** A sensor watches a point near a block end, and
this app keeps no record of which block is occupied. The dispatcher's lock table
is that record, followed from these rows
([#1171](https://github.com/rails49/control/issues/1171),
[#1173](https://github.com/rails49/control/issues/1173)). A level goes out whether
or not a move explains it: a hand putting a locomotive down is how every session
starts, and what to make of a reading nothing accounts for is the dispatcher's
judgement — it names the block for a person to walk
([#1154](https://github.com/rails49/control/issues/1154)) — not this app's.

Which end of the entered block the train comes in at is the end across the
transit, read off the layout from the `move` that was carried out. The block's
*far* end is a different thing — its second sensor, the one a train's head
reaches last — and the two are opposite ends of the one block
([#279](https://github.com/rails49/control/issues/279)).

**A level is acted on once it has stood.** A publisher reports each change as
soon as it sees it, so a new level is held before it is acted on: an
`occupied` for the **confirm time** and a `clear` for the **clear hold**
([rails49/.github#88](https://github.com/rails49/.github/issues/88)). A level
has stood when every report of that sensor since the first report of that
level said that level, and that time has passed on this app's clock. A report
of the other level starts the count again, and a report of the level already
held ends it: a flip that goes back inside its time is never seen upstream,
bar the far sensor a train stands for (*Arrival* above).
Both durations are the installation's, 0.3 s and 1 s where it keeps none, said
on `state/settings` and set on `settings_wanted`. `settle()` reads them at
each call, so a changed duration holds from the next call, counts already
running included, and `0` is no wait: the level is applied at the next call.
A `clear` that outlasts the clear hold is a `clear` like any other, and is
taken for the train's tail. Reading no `clear` that long under a train is
asked of whatever reports
([BUS.md](../../../bus/docs/BUS.md#event-inventory),
[#1167](https://github.com/rails49/control/issues/1167)).

**`unknown` gives no level for that end.** No row comes of it, it does not
discard the level the end last actually had, and it neither restarts a count
nor ends one. The `reason` beside it is logged once per transition into
`unknown`, for a person: the detector knows why it cannot say — no model, not
calibrated, drift — and nothing in the system branches on it.

**A sensor not reporting is listed** on `state/unknown_sensors`
([#1151](https://github.com/rails49/control/issues/1151)). Every sensor of the
drawing, `<block>.A` and `<block>.B`, starts there with `reported: false` and the
reason `no report since start`. `settle()` lists one with no report of any kind
for `sensor_silence_s`, reason `no report for <n> s`, timed on this app's clock
at receipt, and one whose report of `unknown` has stood for the confirm time,
with its `reason` or `no reason given`. A level within that time cancels it. An
`occupied` that has stood for the confirm time or a `clear` that has stood for
the clear hold takes the sensor off
and makes `reported` true, even a level equal to the one held. The row goes out
once a call to `settle()`, only where the list changed. A report naming a sensor
not on the drawing is held and passed on as any other and is never listed.

**What a sensor has settled on is kept**, one row per sensor, on
`state/settled/sensor/<block>.<end>`
([#1168](https://github.com/rails49/control/issues/1168)). Each level that stands
publishes it, including one that takes a sensor off the list and equals the last.
While a sensor is listed its row stands at the last level, and a sensor with no
settled level since this app started has none. Coming up and each load of a
railroad clear the rows, so no reading of the last run is read as current.

**The train stops with both sensors listed.** While both sensors of the block a
crossing enters are listed, and the crossing is outstanding and no throttle holds
its train, this app stops the train as the second is listed, where the crossing is
`driving`, and `_give` writes no speed: that covers a `move` acted on while they
are listed, `_resume`, `_take_up` and a change to `automatic`. One alone stops
nothing, an arrival still being there to read. A train a throttle holds keeps its
speed
([ADR-0081](../adr/0081-a-throttle-drives-outside-a-grant-and-a-release-keeps-its-speed.md)).
Coming off the list, in `automatic` with `state/power` `on` or `draining`:

| Was stopped for both, and then | Result |
|---|---|
| Entry sensor returns occupied, far still listed | `head_in`; `_carry_on` gives the speed back; stopped when the entry sensor reads clear |
| Entry sensor returns clear with `head_in`, far still listed | the arrival; it stays stopped |
| Entry sensor returns clear with no `head_in`, far still listed | speed given back |
| Far sensor returns occupied | the arrival |
| Far sensor returns clear | speed given back |

Under `off` the next `on` gives the speed. `_carry_on` runs only where the crossing
was stopped for both until that reading: a sensor returning when the train was never
stopped writes nothing, so a train a person left running slowly does not lurch
(ADR-0081, decision 6).

## Power

The rule is [SYSTEM.md](../SYSTEM.md#track-power). This is how `layout`
carries it out, in `src/tc49/layout/interface.py`. Which press is applied,
when a drain ends, and which word is held over the supply is `TrackPower` in
`src/tc49/lib/power.py`, which the simulator uses too.

At start-up the constructor (`__init__`, :326) does this, in this order:

1. Subscribes to the event topics, `power_wanted` among them (:428), so no
   press is lost while it starts.
2. Writes `wanted/track: off`, then `state/power: off` (:450-451).
3. Writes `0.0` on every retained `wanted/traction` row (:465,
   `_traction_rest` at :778).
4. Subscribes to the state rows, `tc49/dispatch/state/moving` (:474) and the
   device rows (:476) among them. A supply row kept by a bus that outlived
   the app then replaces the start-up `off` rather than being overwritten
   by it.

That start-up `off` is not a command, and `TrackPower` never sees it: until
the first press `state/power` is the fold's.

`_on_power_wanted` (:1142) asks `TrackPower.answer` for the word to apply
over the fold, and returns where it is `None`: a press that cannot be read,
`stopped` among them, and a `draining` while `state/power` is not `on`.
`_on_moving` (:1121) hands each `tc49/dispatch/state/moving` frame to
`TrackPower.moving`, which keeps the latest by its stamp, reads one it cannot
read as a train moving, and answers `off` where it ends a drain. A drain
pressed while nothing moves is answered `off` at once.

`_apply` (:1160) carries out the word:

- `off`, a person's emergency stop or the end of a drain: `_traction_rest`
  first, so the zeros reach a translator before the word does, then the
  driving mode set `manual` and stated on `state/driving` (#1848), then
  `wanted/track: off`.
- `draining`: nothing written to the hardware. The supply stays on.
- `on`: `wanted/track: on`, then `_resume` (:1189), which writes each train
  with a move outstanding and no throttle its speed limit, so a train a cut
  left between blocks carries on. In `manual` that is only a train whose
  crossing this app was driving (`_Crossing.driving`): it finishes its move
  and its next grant waits for a person (#1848). A throttle's train is the
  person's (#825).

Each calls `_publish_power`.

`_on_device` (:1214) keeps the latest `device/track` value and the latest
`device/link/<id>` value per id, each by its stamp, and calls
`_publish_power`. `_folded` (:1411) answers `off` unless every link it has
heard reads `up`, and the supply's value otherwise. `_publish_power` (:1445)
puts `TrackPower.stated` over that value — `draining` through a drain, and
`off` from a cut until the next `on` — and publishes `state/power` only when
it changes.

`_cross` (:580) acts on a `move` while `state/power` reads `on` or
`draining`, and keeps one that arrives while it reads `off` (:638). When
`_publish_power` next states `on`, `_carry_out_kept` (:1472) puts each kept
move back through `_cross`, under the same checks.

## What is not here yet

- **Any hardware protocol.** This app speaks the device vocabulary and nothing
  else; what a translator does with an address is its own business.
