"""Layout: the core app behind the layout interface, hardware-independent.

The seam between the system and the track, as an app that always runs
(ADR-0043). Above it the railroad is blocks, transits and trains; below it is
the **device vocabulary**, one retained state topic per device — what each
should do, written here, and what each is observed to do, written by whatever
answers for that address and read here. Nothing above this app names a device
and nothing below it names a transit, which is what lets two hardware systems
drive one railroad with no ownership table anywhere.

It holds a `Layout` and a `Roster`: the points a transit needs ride on `align`
(ADR-0031), so this app throws what it is told; the signal standing at a block
end is `signal_at`, which is why the aspect the dispatcher publishes for a
person to read needs no address on it (#203); and the roster is how a train
becomes the addresses that answer for it, no address ever reaching a command
(#199).

**Everything the bus hands it is read and never trusted** (BUS.md, rule 4).
Seventeen topics from eight publishers — the detectors joining them (#288), the
throttle's four gestures, the driving mode and the railroad's
settings coming from where a person's press already does (#297, ADR-0079,
#849, #1126), the moving row a
drain ends on (ADR-0078), the dispatcher asking for a move back (#1068),
the stock view and `curves` asking to read or write a CV
(rails49/.github#116), and
`curves` saying each locomotive's speed curve (rails49/.github#90) —
and the function rows it writes, read back (below). It answers none of them
but that ask — it reports observations — so a frame that cannot be read is
**dropped**, silently and to the trace, and a command the layout contradicts
goes the same way. Raising on one would take the app running the railroad
down at the whim of whoever published it. The reading is `lib.payload`'s and
whether the names name anything here is `lib.layout`'s. A CV request is the
one frame it answers (below).

**A move is given back where nothing drove the train, or where the train's
head is short of its block's far sensor.** A train is driven
if it was running when its move was acted on — the last speed written on some
addressed car not `0.0`, a decoder keeping what it was last told — or if a
non-zero speed has been written to any of its addressed cars since. A running
train gives a move back in two cases. A move held for that train's arrival:
the ask is kept and answered at the far sensor, where the train stops and the
move never starts (#1176). And a move carrying the train on out of a block
this app brought it into, by that block's far sensor, while that sensor has
had no `occupied` report since the head came in and is not `unknown`: the
train is answered at
once and stops at that far sensor, nothing being written at the take-back
(#1495). Otherwise none is taken of a move acted on and driven (#1068, #1076).

Three rules govern the two commands, and each exists because the bus promises
less than it looks like it does. A fourth thing stops a `move`, and it is a
refusal rather than a rule about the bus: **no facing, no move** (below).

**Align before move.** The two commands have two publishers and the bus
promises no ordering between topics, so a `move` naming a transit no `align`
has named is **held** until one does, and the points are written first. This
is the obligation SYSTEM.md puts on the interface, and starting a train onto
points that were never asked for is what it prevents. An `align` authorises
**one** crossing and the move that is acted on spends it, so the rule guards
every crossing of a transit rather than only its first — a record of every
transit ever aligned would let the second move through with the points
unthrown, which is a train taking the wrong path (#305). It costs nothing in
the ordinary order, the dispatcher sending an `align` with every lock of a
transit, before the grant over it (#1430). Every point is written each time
(#1136), one **point gap** apart behind whatever earlier `align` is still
going out (#1127). The `move` is not held for those writes, their gap or a
reported point's report (#1432). A reported point saying another position
than its `align` asked while the train may still be over it stops the train
(ADR-0097).

**Which transits are set** is said on `state/set` (#1425). The record and the
rule are `SetTransits`' (`set_transits.py`); this app feeds it and publishes
the list.

**Each train's speed now** is said on `state/speeds` (#1565): for each train
this app holds a position for, the speed it last wrote, signed as a lever
signs it, with the train's maximum speed, rates, full-power speed and speed
limit (`_publish_speeds`, #1660). The row is published at the end of each frame handled
and of each `settle` that changed it, so each step of a change of speed is
said.

**The near-end check.** A `move` is acted on only if that train is standing at
the transit's near end (ADR-0047). At-least-once delivery can repeat one
minutes late, and after arrival the train has left the near end — so a
redelivery is a no-op on state alone, with no clock, no stamp and no agreement
between apps. Where the train stands comes from `train_placed`,
`train_removed` and the moves this app has itself carried out.

**No move while the rails are dead.** Nothing is acted on while `state/power`
reads `off` (ADR-0041). That is what makes a restart safe, and it has teeth on
every one of them now that the app comes up with the railroad off. A `move`
that arrives then is **kept**, not dropped: the dispatcher granted it, and
`on` resumes every granted move (ADR-0078, decision 6), so when `state/power`
next reads `on` each kept move is put back through all three rules, as a held
one is when its `align` lands. Through a drain the supply is on and a `move`
is acted on as it is while `on`: the train runs through the next block and
stops at its far sensor, and the drain ends after it (#862, #1169).

**Power is one switch: `on`, `draining` or `off`** (ADR-0078). A
`power_wanted` is answered on arrival — there is no beat to quantise it
against, and an emergency stop that waits is not one (ADR-0051) — and the
rule is `lib.power.TrackPower`'s, the one the simulator keeps. `on` writes
`wanted/track: on`; `off` is the emergency stop, the traction rows zeroed and
`wanted/track: off` written at once whatever is moving; `draining`, from `on`
only, keeps the supply on while each moving train stops, and becomes that
same `off` the moment `tc49/dispatch/state/moving` reads false. `on` during a
drain ends it. The supply going is the one thing this app does without a
press of its own, and only at the end of a drain a person or the dispatcher
asked for.

**What `state/power` reads is observed from below, bar two words.** `on` and
`off` are folded from what the hardware reports: `_folded` is the rule. It
cannot verify that the supply really went and does not try; it is the system
designer's job to put a device there that does (#232). `draining` is held
from the press until the drain ends, no hardware being able to report one
(ADR-0063), and a cut reads `off` from the moment it is applied until the next
`on`, the supply still reporting live for as long as it takes to go dark.

**`on` resumes.** A train left between blocks by a cut has a move outstanding
and nothing turning its wheels, the cut having zeroed them, so the press that
brings the power back gives each one this app drives its speed limit and it
finishes its move (ADR-0078, decision 6).

**On startup the railroad is off, and at rest.** The app comes up having
written `wanted/track: off` and `state/power: off`, so nothing moves and no
turnout throws until a person turns it on, normally from the panel. It never
writes `off` of its own accord thereafter: it writes the word it was told to
write, and the `off` a drain it was asked for ends in. It also comes up having written `0.0` over every retained
`wanted/traction` row it finds, so a speed the last run left on the broker is
not sent to a station at the first connect and the locomotive does not roll on
the power-on (ADR-0054). `wanted/point` replays instead: a point has
no resting value to write.

**Levels in, levels out.** A detector reports presence at one block end, and
presence is a level that can be asked for at any time; the bus carries the
changes because it is an event bus (#243). So this app holds each sensor's
level and passes it on as `state/settled/sensor/<block>.<end>` once it has
stood: `occupied` for the installation's confirm time and `clear` for its
clear hold (#1168, rails49/.github#88). A repeated level is a no-op that
re-asserts what is already held, which is what at-least-once delivery needs and
the whole of it: no counter and no dedup. `unknown` is no information about an
end — the level held stands, no row comes of it, and the `reason` is logged once
for a person (#288).

**A block reads nothing here.** A sensor watches a point near a block end, and
this app keeps no record of which block is occupied: the dispatcher's lock table
is that record, followed from the rows (#1171). What a reading no move explains
comes to is the dispatcher's judgement too (ADR-0048).

**A sensor not reporting reads unknown** (#1151). Every sensor of the drawing
starts on `state/unknown_sensors`, nobody having heard it, and goes back on once
it reports `unknown` for the confirm time or nothing at all for
`sensor_silence_s`; a level that stands takes it off. The list writes no row of
its own, and what it holds back in the lock table is the dispatcher's. The train
this app is driving into a block with both sensors listed stops, because nothing
there would end its move, and carries on by itself when one of them reports
(`_settled`). One listed is enough to go on: the far sensor stops the train, or
with that one listed the entry sensor reading occupied then clear does (#1169).
A train a throttle holds is the person's and is never stopped for this
(ADR-0081).

**The arrival is at the far sensor** (#1169), bar a centered stop (below). A
train with no further grant runs
on through its block and stops at its far sensor, so it stands at its signal with
its tail off the turnout behind. The far sensor is the sensor at the end the
train leaves the block by, whichever end it came in at. The arrival is when
that sensor's `occupied` reading, in order, has stood for the confirm time. A
train this app drives is written `0.0` at the arrival, to every address, in
the turn `state/settled/sensor` says the level (`_arrival`, #1687); the
sensor's first report writes it nothing and changes nothing about its move,
and a reading that does not stand is no arrival. A train a throttle holds is
written `0.0` at once on the first report (`_stand`, `_stop`), stands, and is
given nothing back: the person drives on (#1689).
A further `move` carries it through with no
stop (`_passed`), and one going back out by the end it came in at waits for the
arrival, so it does not flip with its tail on the turnout (`_reverses`). One
received while the train stands for its far sensor is acted on at once, and so
is one onward before the arrival.

**A move that ends its train's request, into a `centered` block by a shorter
train, arrives with the whole train in** (#1663, #1681). A `move` says in
`last` whether the block it enters is the last of the route of the train's
request, so that the request ends with that move (`Command.last`). Where
`last` is true, `Layout.stop_position` gives the block `centered` and the
roster names the train, shorter than the block, the move is over when the
entry sensor has read `occupied` and then `clear`, each having stood
(`Facts.whole_in`, `_arrived_centered`). No stop is written then, whoever
drives the train: one this app drives runs on to its target, its count
corrected (*A centered stop*, below). The arrival allowance no longer times
the move, the train leaves `state/overdue`, and the moves held for the
arrival are put back through the rules once its `0.0` is written. The far
sensor still stops the train: where it reaches that sensor with no further
move, one this app drives is written `0.0` once the sensor's `occupied` has
stood, and a held train driven on is written `0.0` at once on its first
report. The train stands with its front short of the far sensor, so its next
move out by that end reads that sensor's report as this train (`_short_of`,
`_short_of_exit`).
Every other move arrives at the far sensor: one whose `last` is false, the
train's route going on, whatever the block's stop position, one by a train as
long as the block or longer, and one by a train the roster does not name. A
train whose route goes on so takes the far stop in every block and waits for
its way out at the far signal.

**A move's sensors count in the order the train reaches them** (#1492). A
train carried out of X into Y reaches X's far sensor, then Y's entry sensor,
then Y's far sensor, and this app reads each report and each level as the
dispatcher does (`tc49.lib.following`). Y's entry sensor reading `occupied`
while the head is known to be short of X's far sensor is not the train: the
head is short where the move before ended at that sensor and it has neither
reported nor been on `state/unknown_sensors` since. Y's far sensor reading
`occupied` before the head is in Y is not the train either, unless Y's entry
sensor is on `state/unknown_sensors`: then it is the arrival, as above. A
reading out of order writes nothing, asks no speed limit and times no pass,
and the move stays outstanding. A train placed in X, or one stopped at X's far
sensor, has its head past that sensor, so Y's entry sensor counts. Where the
head comes in while Y's far sensor still reads `occupied`, the train is
stopped at once with `0.0` (`_blocked`): that sensor will not read `occupied`
again when the head reaches it. For a train this app drives that is where the
sensor's settled level is `occupied`, and for a held train where the last
level it reported is `occupied`. The train then stands for its far
sensor, and the clear hold gives a train this app drives its speed back. The
head coming in while the far sensor's `occupied` count runs stops nothing.
Where that count stands with the head in, the entry sensor's level having
stood, it is the arrival. Where it stands with only a report from the entry
sensor, it is no arrival: the train is stopped then and stands, as one
stopped by `_blocked` does.

**A pass is timed** (`_timed`, rails49/.github#90). A train with one
locomotive that runs through a block at one steady speed is said on
`tc49/layout/pass_timed`: the train, the block, the end it entered by, the
seconds from the entry sensor's first `occupied` report in order to the far
sensor's first, on this app's run clock, the block's length, how many cars
the train has, its locomotive's address and the speed last written to it,
signed as written. It is published once per move acted on, at the far sensor's first
`occupied` report since then and before anything that report writes, where
the train is on a move this app drives or whose train a throttle holds, the
train has exactly one car of kind `locomotive` with an address, the entry
sensor reported `occupied` first, and the speed written to that locomotive did
not change between the two reports: no step under momentum, no lever change,
no change to the limit at the entry report, no stop and no `state/power`
reading `off`. The
far sensor is the end the train
leaves the block by, whichever end it came in at. The block's length is the
distance between its two sensors (GLOSSARY.md, **Block**).

**A train that does not arrive stops** (ADR-0040, #1190). A move this app
drives is timed from the speed it last gave it, and one that has not arrived
within the installation's arrival allowance is listed on `state/overdue` and
then told `0.0` where it stands. Its route and locks stay held and its arrival
still ends it; nothing retries, and nothing gives a listed train a speed until
it arrives, a throttle takes it, or it is placed or removed. Time with the
supply off does not count, a train standing for both sensors unknown is not
timed, one standing for its far sensor is, and a train a throttle holds is never
stopped for this.

**Time.** The confirm time is what an `occupied` and an `unknown` wait and
the clear hold is what a `clear` waits, and the layout
interface is where a clock is allowed to be read (ADR-0009) — the simulator
advances one and this app reads one, which is the same rule from the two
bindings. `settle()` is what applies a level that has stood long enough,
called by whoever owns the loop, so nothing here sleeps and a test drives the
clock directly. It also writes the next step of each speed changing under
momentum (below).

**The traction write.** On a `move` it acts on, this app publishes a signed
speed for every car of the train that has an address, unless both sensors of the
block it enters are unknown, and writes them `0.0` at the arrival.
**How fast** is the train's speed limit where its front is, in scale km/h
(GLOSSARY.md, **Speed limit**, `_limit`, #1659); a `move` states no speed.
In block Y, from Y's entry sensor's first `occupied` report in order
since the move into Y was acted on, or from that level having stood, until
Y's far sensor's first `occupied` report in order, the front is short of the
far sensor, and the limit is Y's passing speed where the signal at Y's far
end shows `caution` or `clear`, and Y's stopping speed where it shows `stop`
(`STOPPING_SPEED_KMH` where Y gives none). Y's far end is the end the train
leaves Y by. A block that gives no passing speed sets no limit. Past the far
sensor, until the next block's entry sensor reports, the limit is the
train's maximum speed. With no move out of Y the far sensor's report changes
no limit, and a speed given back to a train standing for that sensor is Y's
limit. A train
placed in a block, or standing where its last
move ended, is in that block, and a move out of it finds it past the far
sensor where the sensor it leaves by reads `occupied` then, and from that
sensor's next `occupied` report otherwise (`_short_of`). Every limit is held
to the train's maximum speed, the lowest of its locomotives' (`_rates`,
#1564), and turned into each car's fraction of its maximum through the speed
curve for its address (`tc49/curves/state/curve/<addr>`), and through the
assumed curve where no row has come: a straight line from 0 to 250 km/h at
full. A train runs at most at its top speed, the lowest of its locomotives'
curves, and one asked for more runs at that (`_fractions`, `_top`,
rails49/.github#90). A lever is held to the top speed only.
**When** a train this app drives is asked its limit: when a move acted on
gives it a speed (`_give`); at the entry sensor's first `occupied` report in
order, up or down (`_entered`); at the far sensor's first `occupied` report
in order where a further move carries the train on (`_left`); and at each
`state/aspects` that changes the limit of a train running short of its far
sensor (`_on_aspects`). A train that stands is started by a move, never by an
aspect, and one braking for its target is asked its limit only once a move
onward is acted on, the far signal leaves `stop`, or the correction of its
count puts it short of the point where it stops (`_to_limit`,
`_to_corrected_target`). A held train is written nothing by any of this. A
curve row takes effect on a train at the next speed asked of it while it
stands or runs at the speed last asked, never at a step of a change or of a
braking under way (`_ask`).
**How soon** is momentum: this app holds, for each train, the speed it last
wrote and the speed asked, and changes the one towards the other in steps
`STEP_S` apart, the first step of a change half a step. Where the magnitude
shrinks it falls at the train's deceleration. Where it grows it rises at the
train's rate at the speed the step starts from: its acceleration `A` up to its
full-power speed `K`, and `A` × `K` ÷ `v` at a speed `v` above it, the maximum
speed and above included (`_Rates.up`, #1575). A train's rates are the lowest
among its locomotives' at each speed, read off the roster at each step, and
for a train with no locomotive the roster's defaults, 30 and 45 km/h per
second and a `K` of 33 % of 60 km/h (`_rates`, #1564). The throttle holding a
train may replace its acceleration, deceleration and `K` until the train is
released (`_on_momentum_wanted`, #1566, #1577). A step
from 0 goes to the train's starting speed, or to the speed asked where that is
lower: the
highest, among the curve rows the change holds that have `measured`, of the
speed at a row's first point, so every motor turns at once. A train with no
such row steps up from 0 at its acceleration (#1563). A step never passes 0:
it writes `0.0` and the next goes up the other way. A grant's start, a
change of limit, a speed given back and a lever's speed are reached that way
(`_ask`).
**A stop at the far sensor** creeps the last centimetres (#1662). From the
entry sensor's first `occupied` report in order since the move was acted on,
this app counts how far the front of a train has run past that sensor: each
speed held for it, in mm/s on the track at the installation's scale, times
how long it stood, on the run clock, starting at 0 (`_Crossing.ran`). In a
far stop no sensor adds to it; a centered stop corrects it at the entry
sensor's `clear` (below). A train this app drives whose front is short of
the far sensor of the block its move enters, that sensor's signal showing
`stop`, is in a far stop (`_to_creep_point`). With `C` the creep speed, `CREEP_SPEED_KMH`
(10), and the creep point `CREEP_DISTANCE_MM` (30 mm) before the far sensor,
it runs at the stopping speed until the distance it needs to slow from the
speed last written to `C` at its deceleration reaches the distance left to
the creep point, less one step's run, and is then asked `C`
(`stop.slowing`, `_creeping`). It slows at its deceleration, or at the rate
that just reaches `C` at the creep point where that is higher
(`stop.meeting`), never above `FINAL_BRAKING_KMH_S`, and at that rate past
the creep point. It runs at `C` to the far sensor, and is written `0.0` at
the arrival, as above. A train asked `C` or less is not raised to it, and one with no
entry report has no count and no creep. The far signal leaving `stop` and a
move onward end a far stop, and a train a throttle holds is written nothing.
**A centered stop** puts a train whose request ends in a `centered` block,
shorter than that block, at rest with its middle near the block's middle
(#1663, #1681, GLOSSARY.md, **Stop position**). It is the stop of a move
whose `last` is true (`_Crossing.centered`); every other move takes the far
stop, above.
Its target is the front (block length + train length) ÷ 2 past the entry
sensor, by the same count (`stop.target`, `_to_target`). It runs at the
stopping speed until the distance it needs to stop from the speed last
written at its deceleration reaches the distance left to the target, less
one step's run, and is then asked 0 (`_asked_for_target`). It slows at its
deceleration, or at the rate that just stops it at the target where that is
higher, never above `FINAL_BRAKING_KMH_S`; the rate is set once, there
(`_step_to_target`). It ends with `0.0`, and a move back out by the end it came in at
waits for that `0.0` as for a braking's.
At the entry sensor's `clear` that stands with the head in, the arrival of
the move, the count is corrected, whoever drives the train (#1688). The
sensor is taken as a point: at the first report of that `clear` the tail was
at it and the front the train's length (the roster's) past it. The count
becomes the train's length plus what the train ran, by the count, since that
report, and runs on from there (`stop.from_clear`, `_Crossing.ran_at_clear`,
`_arrived_centered`). A `clear` that does not stand corrects nothing, and
nor does one whose sensor did not read `occupied` until its first report, as
on a return from `unknown`. In that turn a train not yet braking for its
target is looked at as at any step. One braking for it ends that braking and
goes on from the speed it has: asked 0 at the rate above where it has
reached the point where it stops for the corrected target, at the final
braking rate past the target, and asked its speed limit, the block's
stopping speed, short of that point, to be asked 0 again where it reaches it
(`_to_corrected_target`). A train at rest is written nothing. The far signal
leaving `stop` and a move onward acted on, before the train stands, send it
to the passing speed from the speed it has; the far sensor stops it at the
arrival as above, and a train a throttle holds is written nothing.
Every other stop this app makes of
its own is written at once and ends the change under way, a braking included:
the arrival's, the one for both sensors unknown, the overdue stop,
a release, a placement, a removal, a withdrawal, a wrong point report, a cut
and the reverser's (`_stop`).
**Which way** is three facts composed: whether the move leaves the end the
train faces and which end of the train leads — both read off
`tc49/schedule/state/facing`, there being nowhere else facing lives
(ADR-0045) — and which way round each car is coupled. A positive speed moves
a train head first, so a train led by its rear is written the reverse speed.
A move is signed once, when it is acted on, and a lever at each frame
(`_traction`, `_on_throttle_wanted`). A move whose facing and leading end this
app has not seen is held until they arrive, never guessed (ADR-0095), and a
train whose cars carry no address at all is carried out with nothing to
publish (#296).

**Who drives.** The railroad has one driving mode, `manual` or `automatic`,
and at most one throttle holds a train (ADR-0079). `driving_wanted` moves the
mode and `state/driving` says where it stands, `manual` from the start;
`take_wanted` and `throttle_alive` move who holds which train, and
`state/taken` says it. Neither changes the route: a train is granted moves,
gets its points thrown and its near end checked whoever drives. What they
decide is who writes the wheels: the throttle holding a train, in either mode
and at any time, granted move or not (ADR-0081); within a granted move, this
app in `automatic` for a train no throttle holds; and nobody for a train no
throttle holds in `manual`, which stands at its signal. A lever's speed
reaches the wheels under momentum, its `0` included. The far sensor's first
`occupied` report writes a held train `0.0` at once; a train this app drives
is written `0.0` at the arrival. A held train whose lever asked a speed at
that report stands until its throttle sends `0`: until then every nonzero
frame from that throttle writes `0.0`. A train a throttle takes as it brakes
for the target of a centered stop brakes on, and a nonzero frame from its
throttle writes nothing until its `0.0`. A `0` sent during that braking has
the speed fall at the train's deceleration where that is the higher. A take,
a release, a placement, a removal and `state/power` reading `off` end the
wait for a `0` without one (#1421). A lever
reversing a running train writes `0.0` until its throttle sends `0`
(ADR-0084). A throttle this app has not heard for `THROTTLE_SILENCE_S` by
default, an installation setting its own (`installation.yaml`, #1132), lets go
of its trains. A train let go of stops in
`manual`; in `automatic` mid-move it keeps the speed the person left where
that is at or below its limit, and is brought down to the limit where it is
above, until the next limit asked of it; it is given its limit if it stands
or is slowing to the lever's `0` (ADR-0083), or brakes on where it brakes for
its target, and with no move outstanding it is written `0.0`.

**A train's functions.** A throttle switches one by the name the catalogue
gives it, on `function_wanted`, and the press is the holding throttle's
alone, at any power and in either driving mode. It reaches every car in the
train that has an address and declares the name, each on its first number for
it, whichever way the train runs: one `wanted/function` row a car (#1097).
A function that is `off` is never reached by a press, and each build writes
it off on every car of the roster with an address (rails49/.github#116).
The one other write is a train let go of — a release, a silent throttle —
having each momentary function that is on written off, nobody holding its
button any more (#998); latching functions, `train_removed`, a cut and a
restart leave the rows standing. `state/functions`
says which of each train's functions are on, read off those rows: this app's
own writes and the ones a bus that outlived it hands back, so a light a
decoder still has on shows on after a restart (#849). A name is on where any
of its rows is.

**A CV request is passed on or refused** (rails49/.github#116). `layout` is
the only thing that asks the hardware, so a `cv_wanted` it can read goes out
as `cv_asked` with the same fields, for a translator to serve and answer on
`cv_answered`. It answers `failed` itself, and passes nothing on, for a
request on the programming track that names an address, a read on the main, a
write on the main with no address, a write on the main while `state/power`
does not read `on`, and a write on the main to an address whose last
`wanted/traction` it wrote is not `0.0`, an address it has written none for
standing (`_cv_refused`). A request it cannot read is answered `failed` where
its `id` reads and dropped where it does not. It keeps nothing about a
request, so a repeat is passed on again. The simulator subscribes no
`cv_wanted`, so under it nothing answers a CV request and the asker counts it
failed after 15 s.

The simulator is untouched and remains the second binding of the same
interface (ADR-0030).
"""

import logging
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace

from tc49.layout.set_transits import SetTransits
from tc49.layout.stop import from_clear, meeting, slowing, target
from tc49.lib import roster as rosters
from tc49.lib import settings
from tc49.lib.bus import Bus, Handler, Payload
from tc49.lib.clock import Clock
from tc49.lib.cv_request import (
    CV_ANSWERED,
    CV_ASKED,
    CV_WANTED,
    CvAnswer,
    CvRequest,
    cv_request,
    said_answer,
    said_request,
)
from tc49.lib.following import Facts, Seen, follow
from tc49.lib.inventory import (
    AUTOMATIC,
    CLEAR,
    DRAINING,
    MAIN,
    MANUAL,
    OCCUPIED,
    OFF,
    ON,
    PROGRAMMING,
    UNKNOWN,
    Aspect,
    device_topic,
    split_addressed,
    split_device,
)
from tc49.lib.layout import (
    FACINGS,
    HEAD,
    STOPPING_SPEED_KMH,
    Layout,
    block_of,
    end_letter,
    facing_ends,
    opposite_end,
    transit_ends,
)
from tc49.lib.loading import BUILT
from tc49.lib.payload import (
    Command,
    Ordering,
    Tuning,
    Withdrawal,
    alignment,
    alive_throttle,
    command,
    desired_function,
    detected,
    kept_allocation,
    kept_facing,
    kept_leading,
    link_up,
    named_train,
    observed_position,
    placement,
    readable_id,
    reported_reason,
    reported_sensor,
    shown_aspects,
    supply,
    wanted_driving,
    wanted_function,
    wanted_momentum,
    wanted_settings,
    wanted_take,
    wanted_throttle,
    withdrawal,
)
from tc49.lib.power import TrackPower
from tc49.lib.roster import FORWARD, KEPT_OFF, LOCOMOTIVE, MOMENTARY, Roster
from tc49.lib.settings import (
    POINT_GAP_S,
    KeptInstallation,
    KeptSettings,
    kmh,
    mm_per_s,
    said,
    taken,
)
from tc49.lib.speed_curve import (
    ASSUMED_TOP_KMH,
    CURVE,
    SpeedCurve,
    assumed,
    fraction_for,
    speed_curve,
)

_log = logging.getLogger(__name__)

ALIGN = "tc49/layout/align"
MOVE = "tc49/layout/move"
WITHDRAW_WANTED = "tc49/layout/withdraw_wanted"
MOVE_WITHDRAWN = "tc49/layout/move_withdrawn"
PASS_TIMED = "tc49/layout/pass_timed"
POWER_WANTED = "tc49/layout/power_wanted"
DRIVING_WANTED = "tc49/layout/driving_wanted"
TAKE_WANTED = "tc49/layout/take_wanted"
THROTTLE_ALIVE = "tc49/layout/throttle_alive"
THROTTLE_WANTED = "tc49/layout/throttle_wanted"
MOMENTUM_WANTED = "tc49/layout/momentum_wanted"
FUNCTION_WANTED = "tc49/layout/function_wanted"
SETTINGS_WANTED = "tc49/layout/settings_wanted"
PLACED = "tc49/dispatch/train_placed"
REMOVED = "tc49/dispatch/train_removed"
ASPECTS = "tc49/dispatch/state/aspects"
MOVING = "tc49/dispatch/state/moving"
ALLOCATION = "tc49/dispatch/state/allocation"
FACING = "tc49/schedule/state/facing"
DEVICE = "tc49/layout/state/device/#"

RAILROAD = "tc49/layout/state/railroad"
ALIVE_CONFIRMED = "tc49/layout/alive_confirmed"
POWER = "tc49/layout/state/power"
DRIVING = "tc49/layout/state/driving"
TAKEN = "tc49/layout/state/taken"
FUNCTIONS = "tc49/layout/state/functions"
SETTINGS = "tc49/layout/state/settings"
UNKNOWN_SENSORS = "tc49/layout/state/unknown_sensors"
OVERDUE = "tc49/layout/state/overdue"
SET = "tc49/layout/state/set"
SPEEDS_NOW = "tc49/layout/state/speeds"
SETTLED_SENSOR = "tc49/layout/state/settled/sensor"
WANTED_TRACTION = "tc49/layout/state/wanted/traction"
WANTED_FUNCTION = "tc49/layout/state/wanted/function"
WANTED_POINT = "tc49/layout/state/wanted/point"
WANTED_SIGNAL = "tc49/layout/state/wanted/signal"
WANTED_TRACK = "tc49/layout/state/wanted/track"
SENSOR = "tc49/layout/sensor"
DEVICE_TRACK = "tc49/layout/state/device/track"
DEVICE_LINK = "tc49/layout/state/device/link"
DEVICE_POINT = "tc49/layout/state/device/point"

THROTTLE_SILENCE_S = settings.THROTTLE_SILENCE_S
"""How long a throttle holding a train may go unheard before this app lets go
of its trains, in seconds of the run clock, by default: an installation keeps
its own in `installation.yaml` and a person sets it on `settings_wanted`
(#1132), and the default of the constructor argument that carries it. A throttle says `throttle_alive`
once a second, so this is five of them missed: a phone gone to sleep, a page
closed, a network gone (ADR-0079)."""

SENSOR_SILENCE_S = settings.SENSOR_SILENCE_S
"""How long a sensor may go unheard, in seconds, by default: an installation
keeps its own, which a person sets on `settings_wanted` (#1149)."""

ARRIVAL_ALLOWANCE_S = settings.ARRIVAL_ALLOWANCE_S
"""How long a move this app drives may run without arriving, in seconds, by
default: an installation keeps its own, which a person sets on
`settings_wanted` (#1188)."""

STEP_S = 0.1
"""How long after one step of a speed changing under momentum the next is
due, in seconds of the run clock."""

FINAL_BRAKING_KMH_S = 45.0
"""The final braking rate, in scale km/h per second: the highest rate a train
is slowed at short of its far sensor, to creep speed or to the target of a
centered stop (`_slows`)."""

CREEP_SPEED_KMH = 10.0
"""Creep speed, in scale km/h: what a train stopping at its far sensor runs
at from the creep point to that sensor (GLOSSARY.md, **Creep speed**,
`_creeping`, #1662)."""

CREEP_DISTANCE_MM = 30.0
"""How far before the far sensor the creep point is, in mm on the track
(`_creeping`, #1662)."""

NO_REPORT_SINCE_START = "no report since start"
NO_REASON_GIVEN = "no reason given"
CV_UNREADABLE = "the request could not be read"
CV_READ_ON_MAIN = "a CV is read on the programming track only"
CV_NO_ADDRESS = "a write on the main needs the decoder's address"
CV_ADDRESS_ON_PROGRAMMING = "a request on the programming track names no address"
CV_POWER_NOT_ON = "track power must be on for a write on the main"
CV_RUNNING = "the locomotive must stand still for a write on the main"


@dataclass(frozen=True)
class _Run:
    """How far a train's front has run past a block's entry sensor (#1662):
    `mm` on the track up to `at`, a run-clock reading, and `kmh` the speed
    held for the train since then, its magnitude in scale km/h
    (`_Momentum.speed`)."""

    mm: float
    kmh: float
    at: float

    def to(self, now: float, scale: str) -> float:
        """How far the front has run by `now`, in mm on the track at
        `scale`: `mm` and the run at `kmh` since `at`."""
        return self.mm + mm_per_s(self.kmh, scale) * (now - self.at)


@dataclass(frozen=True)
class _Crossing(Seen):
    """A move this app carried out, and what the entered block's detectors
    will report about it. What has been read of it is `Seen`'s
    (`tc49.lib.following`): only the entered block's sensors are followed.

    `origin` is the block the train is leaving, which is where a move asked
    back puts it (`_on_withdraw_wanted`): no detector can name the block behind
    a train, so the only thing that knows it is what accepted the move.

    `far` is the entered block's **far sensor**, the end the train's head
    reaches last, and not the end across the transit, which is the **entry
    sensor** (`entry`), the end it comes in *at*. The two are opposite ends of
    the one block and the axes have been confused before (#279).

    `train` is who is crossing, and it is here so that a train can be found by
    name: taking one in a throttle or giving it back has to reach the move it
    is in the middle of, and nothing else about a crossing says whose it is
    (#297). `transit` is what it crosses, qualified, which is how a
    `withdraw_wanted` names the move it asks back (#1068).

    `exit` is the sensor the train leaves `origin` by, the end of it the
    transit crosses. `left` is whether the train's front has passed it: where
    this app holds the crossing that brought the train into `origin` by that
    sensor as its far sensor, what that crossing says of it when the move is
    acted on (`far_said`), and where it holds none, whether the sensor reads
    `occupied` then; and from that sensor's next `occupied` report in order
    in either case (`_left`). Until the head is in the entered block it says
    whether the train's speed limit is the one of `origin` or its maximum
    speed (`_short_of`).

    `gives_speed` is whether this move gives the train a speed: it has a car
    with an address and the move could be signed (`_traction`). It is what
    decides whether a train is given a speed when this app takes up its
    driving mid-transit: released standing in `automatic`, the railroad
    switched to `automatic` under it, or `on` after a cut. It goes false
    where the move gives no speed any more: at the arrival, at a wrong point
    report, at the overdue stop and with a further move (`_passed`). The
    arrival of a centered stop leaves it, the train braking on to its target
    (`centered`).
    `head_first` is which way the move runs the train, set once when the
    move is acted on (`_traction`). How fast is the train's speed limit where
    its front is, worked out each time a speed is asked (`_limit`).

    `outstanding` is whether the move is still going anywhere. It goes false
    on the arrival, and with a further `move` that carries the train through
    (`_passed`). A throttle's lever is applied either way (ADR-0081).

    `head_in` is the head being in (`Seen`), and `tail_in` the whole train
    being in (`Facts.whole_in`). Both are kept whether or not the crossing is
    outstanding, the sensors going on saying them (#1169).

    `entry_said` is whether the entry sensor has reported `occupied` in order
    since the move was acted on (`_in_order`, #1492): one report, whatever
    the count does afterwards. A raw report reads it as the head in. The
    speed limit reads it and does not wait for the confirm time
    (`_short_of`), and it is never taken back (rails49/.github#88).

    `entry_at`, `entry_changes` and `far_said` are what timing a pass needs
    (`_timed`, rails49/.github#90). `entry_at` is the reading of the run
    clock at the entry sensor's first `occupied` report since the move was
    acted on, where the train has one locomotive (`_one_locomotive`), and
    None until then. `entry_changes` is how many times the speed written to
    that locomotive had changed at that report (`_traction_write`).
    `far_said` is whether the far sensor has reported `occupied` in order
    since the move was acted on, or read `occupied` as the head came in: the
    first such report is the one a pass is timed at. A further move out of
    this block reads it to tell whether the head is short of this far sensor
    (`_short_of_exit`).

    `far_since_entry` is whether the far sensor has reported `occupied` since
    the head came in, or read `occupied` as it came in: since the entry
    sensor's first `occupied` report after the move was acted on, or since
    the move was acted on where there has been no such report. While it is
    false and the far sensor is not `unknown`, the move carrying the train on
    out of the block can be taken back (`_take_back`, #1495).

    `driving` is whether the wheels are this app's for the length of this
    crossing: true where it was granted in `automatic` to a train no throttle
    holds, and moved by a take, a release in `automatic` and a change of
    driving mode. The far sensor stops the train where it is true or a
    throttle holds the train, since a car nothing was sent for is a car
    nothing may be sent for.

    `standing` is whether the train stands for its far sensor: this app
    stopped it as the head came in with that sensor already reading
    `occupied` (`_blocked`, #1492), or stopped a held train on that sensor's
    first `occupied` report (`_stand`). While it holds, `_give` writes no
    speed,
    whoever calls it. It ends at the arrival, the `occupied` having stood for
    the confirm time, and when the sensor has read `clear` for the clear hold,
    which gives the train its speed, bar one a throttle holds (`_stood_clear`).
    A further `move` ends
    it too, and so does a release in `automatic` that leaves the train
    running. A nonzero speed its throttle writes it does not, so a train the
    person drives on is stopped once for that sensor (rails49/.github#88).

    `reported` is each reported point of the transit's `align`, address and
    the position asked for: one reporting another stops the train
    (ADR-0097).
    It goes empty at `tail_in`, the train being past the points by then, and
    goes with the crossing at the far sensor (#1169).

    `timed` is the run-clock reading at which this app last gave the crossing
    a speed, and None where the crossing is not timed: what its arrival
    allowance runs from (ADR-0040, #1190). It starts again with a full
    allowance at each `_give` that writes a speed and at a release that leaves
    the train running in `automatic` (`_let_go`), and from `state/power`
    reading `on`. It stops at `off`, at both sensors unknown, and at the
    overdue stop; a `_give` that writes nothing leaves the crossing untimed,
    bar one to a train standing for its far sensor, which leaves it as it is.

    `ran` is how far the train's front has run past the entry sensor
    (`_Run`), and None until that sensor's first `occupied` report in order
    since the move was acted on, where it starts at 0 (`_entered`, #1662).
    It is brought up to date at each change of the speed held for the train
    (`_count`). In a centered stop the entry sensor's `clear` that stands
    with the head in corrects it (`ran_at_clear`, `_arrived_centered`,
    #1688); no other sensor adds to it.

    `ran_at_clear` is how far the count (`ran`) said the front had run past
    the entry sensor, in mm on the track, at the first report of the entry
    sensor's `clear` whose clear hold runs, and None where there is none
    (`_keep_ran_at_clear`, #1688). It is kept only for a move that ends in a
    centered stop with a count, and only where the sensor read `occupied`
    until that report; a `clear` hold started any other way, as by a return
    from `unknown`, drops it. Each new `clear` hold replaces it, so a
    `clear` that stands reads its own first report.

    `centered` is whether the move ends in a centered stop (#1663, #1681):
    its `move` says the train's request ends in the block it enters
    (`Command.last`), that block is `centered` (`Layout.stop_position`) and
    the roster names the train, shorter than that block. Its arrival is the
    whole train in (`_arrived_centered`), which leaves the crossing not
    outstanding and `gives_speed`, the train braking on to its target
    (`_to_target`). A further move (`_passed`) and any other arrival end it.
    """

    origin: str
    exit: str
    far: str
    train: str
    transit: str
    left: bool = False
    gives_speed: bool = False
    head_first: bool = True
    driving: bool = True
    outstanding: bool = True
    reported: tuple[tuple[str, str], ...] = ()
    tail_in: bool = False
    entry_said: bool = False
    standing: bool = False
    timed: float | None = None
    entry_at: float | None = None
    entry_changes: int = 0
    far_said: bool = False
    far_since_entry: bool = False
    ran: _Run | None = None
    ran_at_clear: float | None = None
    centered: bool = False

    @property
    def entry(self) -> str:
        """The sensor the train comes in at."""
        return opposite_end(self.far)

    def runs_its_way(self, asked: float) -> bool:
        """Whether `asked`, a signed speed, is other than 0 and the way this
        move runs the train (`head_first`)."""
        return asked != 0.0 and (asked > 0.0) == self.head_first

    @property
    def arrived_centered(self) -> bool:
        """Whether the move ended in a centered stop with the whole train in
        (`centered`, `_arrived_centered`)."""
        return self.centered and self.tail_in and not self.outstanding


@dataclass(frozen=True)
class _Count:
    """A level that has been seen and not yet acted on: what it says, and the
    reading of the run clock at the first report of it. How long it has to
    stand is read off the installation at each check. `reason` is what a
    report of `unknown` gave for it, and nothing for any other."""

    level: str
    since: float
    reason: str = ""


@dataclass(frozen=True)
class _Rates:
    """A train's acceleration and deceleration, in scale km/h per second, and
    its maximum speed and full-power speed, in scale km/h
    (`LayoutInterface._rates`, #1564, #1575)."""

    acceleration: float
    deceleration: float
    maximum: float
    full_power: float

    def up(self, speed: float) -> float:
        """The rate the train gains speed at from `speed`, a magnitude in
        scale km/h: its acceleration up to its full-power speed, and
        acceleration × full-power speed ÷ `speed` above it."""
        if speed <= self.full_power:
            return self.acceleration
        return self.acceleration * self.full_power / speed


@dataclass(frozen=True)
class _Momentum:
    """A train's speed under momentum (rails49/.github#90): `speed` is the
    one last written, `asked` the one the train is to reach, both in scale
    km/h and head first positive, so a facing row arriving during a change
    turns no step of it. `at` is the reading
    of the run clock at which the last step was due: the turn that wrote it
    for the first step of a change, and `STEP_S` after the step before for
    every later one, however late the turn that wrote it came. The speed is
    changing where `speed` and `asked` differ. A step from a `speed` of 0
    goes to the starting speed `curves` give (`_starting`).

    `braking` is the far sensor of the block whose centered stop's target the
    train brakes for, and None where it does not brake: a braking asks 0 and
    ends with `0.0` (`_brake_for_target`, #1663). `down` is the rate of that
    braking, in scale km/h per second, the rate that slows a train to creep
    speed by the creep point (`_creeping`), and None where the speed
    falls at the train's deceleration (`_rates`). `at` is moved on to the
    turn that looks at a train running steady in a far stop (`_creep`).
    `zeroed` says the train's throttle sent `0` during the braking
    (`_on_throttle_wanted`): from then each step falls at the higher of
    `down` and the train's deceleration as it stands at that step. A speed
    asked sets all three back, `down` to the rate it is asked with (`_ask`).

    `curves` is the speed curve row held for each of the train's addresses
    when the change of speed began, an address with no row left out: every
    step of the change and of a braking that follows it is read off these
    (`_take_step`)."""

    speed: float
    asked: float
    at: float
    braking: str | None = None
    down: float | None = None
    zeroed: bool = False
    curves: Mapping[str, SpeedCurve] = field(default_factory=dict[str, SpeedCurve])


class LayoutInterface:
    def __init__(
        self,
        bus: Bus,
        layout: Layout,
        roster: Roster,
        clock: Clock,
        throttle_silence_s: float = THROTTLE_SILENCE_S,
        position: dict[str, str] | None = None,
        built: bool = True,
        reread: Callable[[], Roster | None] | None = None,
        point_gap: float = POINT_GAP_S,
        keep: Callable[[KeptSettings | KeptInstallation], None] | None = None,
        sensor_silence_s: float = SENSOR_SILENCE_S,
        arrival_allowance_s: float = ARRIVAL_ALLOWANCE_S,
        short_blocks: bool = False,
        without_sensors: bool = False,
        confirm_time_s: float = settings.CONFIRM_TIME_S,
        clear_hold_s: float = settings.CLEAR_HOLD_S,
        scale: str = settings.SCALE,
    ) -> None:
        """`layout`: the railroad this app answers for — the transits a `move`
        may name, and the signal standing at each block end. The whole of what
        it reads: the points ride on `align` (ADR-0031).

        `roster`: the cars the railroad owns and the trains made up from them,
        which is how a train becomes addresses. No address ever reaches
        `tc49/layout/move` (#199), so turning the train the command names into
        the decoders that answer for it is this app's, and each car's
        orientation — the way round it is coupled — is half of the sign the
        traction write carries (ADR-0045). A car's kind is read for the
        train's top speed (`_top`), for its starting speed (`_starting`), for
        its rates and maximum speed (`_rates`) and for whether it has one
        locomotive, whose pass is timed (`_one_locomotive`), and for nothing
        else.

        `clock`: the run clock, read and never advanced here — the one thing
        the confirm time and the clear hold are measured against. Required
        rather than defaulted for `lib.bus`'s reason: an app given none would
        wait against a clock that never moves, and no level would ever have
        stood.

        `throttle_silence_s`: how long a throttle holding a train may go
        unheard before this app lets go of its trains, `THROTTLE_SILENCE_S`
        by default. Injected because how soon a phone sleeps is a fact about
        an installation and not about this app, which `__main__` reads off
        `installation.yaml`; a person changes it on `settings_wanted`, and it
        holds from the next check of who has gone silent (#1132).

        `sensor_silence_s`: how long a sensor may go unheard,
        `SENSOR_SILENCE_S` by default, the installation's as the throttle
        silence is: a sensor unheard for this long reads unknown (#1151), and
        it holds from the next check of who has gone silent. `__main__` reads
        it off `installation.yaml` and a person changes it on
        `settings_wanted` (#1149).

        `arrival_allowance_s`: how long a move this app drives may run without
        arriving, `ARRIVAL_ALLOWANCE_S` by default, the installation's as the
        silences are. `__main__` reads it off `installation.yaml` and a person
        changes it on `settings_wanted` (#1188). A train that has run this
        long without arriving is stopped and listed on `state/overdue`, the
        allowance read at each check (#1190).

        `confirm_time_s` and `clear_hold_s`: how long an `occupied` or
        `unknown` reading, and a `clear` one, must stand before it is acted
        on, `CONFIRM_TIME_S` and `CLEAR_HOLD_S` by default, the installation's
        as the silences are. `__main__` reads them off `installation.yaml` and
        a person changes them on `settings_wanted`. Each is read at every
        check of what has stood, so a change holds from the next `settle()`,
        and `0` is no wait (rails49/.github#88).

        `scale`: the installation's scale, `SCALE` by default, one of
        `SCALE_RATIOS`. `__main__` reads it off `installation.yaml` beside the
        silences, it is said on `state/settings` and a person changes it on
        `settings_wanted`. It is what turns scale km/h into mm/s on the
        track, read at each write of a speed, so a change holds from the
        next speed written (`_fractions`, rails49/.github#90).

        `position`: where each train stands as this app comes up, train to
        block. None from a process starting, which knows of no train until
        the dispatcher places one; the last build's, less any train whose
        block this drawing lacks, from a rebuild under the same railroad name
        (ADR-0071).

        `built`: whether `layout` is what the railroad's drawing derives to,
        said on `tc49/layout/state/railroad`. False where the drawing is not a
        valid drawing and `layout` is nothing under its name: the railroad
        stays named, nothing is built from it, and this app still answers the
        power (ADR-0085, decision 4).

        `reread`: the loaded railroad's roster read again, once and without
        waiting on a store that does not answer, None where it cannot be read
        (ADR-0092, decision 2). A placement or a take naming a train this app
        was not built with asks it, a train made in the stock view since the
        last build being on the store's roster and nowhere else. The simulator
        binding passes none.

        `point_gap`: the wait after a point command, the one the railroad
        keeps or `lib.settings.POINT_GAP_S`, half a second, where it keeps none:
        said on `tc49/layout/state/settings` (#1125), and changed by a
        person on `tc49/layout/settings_wanted` (#1126).

        `keep`: where a changed setting is kept, handed the railroad's
        settings as they now stand where a person changed the gap,
        `short_blocks` or `without_sensors`, and the installation's where they
        changed either silence, the arrival allowance, the confirm time, the
        clear hold or the scale. `__main__` writes them to the store off the
        loop's thread; None keeps them nowhere, which is the simulator
        binding's and a test's.

        `short_blocks`: whether a route may end in or pass through a block
        shorter than the train, the one the railroad keeps or `False` where it
        keeps none, said on `state/settings` and changed on `settings_wanted`
        (#1286). This app keeps and says it and runs on nothing: routing on it
        is the dispatcher's.

        `without_sensors`: whether the railroad runs without sensors, the one
        the railroad keeps or `False` where it keeps none, said on
        `state/settings` and changed on `settings_wanted` (#1316). This app
        keeps and says it and runs on nothing: acting on it is the
        dispatcher's.
        """
        self._bus = bus
        self._layout = layout
        self._roster = roster
        self._reread = reread
        self._clock = clock
        self._installation = KeptInstallation(
            throttle_silence_s,
            sensor_silence_s,
            arrival_allowance_s,
            confirm_time_s,
            clear_hold_s,
            scale,
        )
        self._settings = KeptSettings(point_gap, short_blocks, without_sensors)
        self._keep = keep
        # Where each train stands, which is the whole of the near-end check,
        # and which way each one points and which end of it leads, which the
        # traction write's sign is composed of. The one is this app's own
        # record and the others are read off the scheduler's state topic,
        # there being nowhere else facing lives.
        # `train_placed` is an event, so a restarted app takes where each train
        # stands from the dispatcher's retained allocation, which is what the
        # dispatcher restores from too (#960).
        self._position: dict[str, str] = dict(position or {})
        kept = kept_allocation(bus.last_values.get(ALLOCATION))
        for train, block in (kept.trains if kept is not None else {}).items():
            if block in layout.blocks:
                self._position.setdefault(train, block)
        self._facing: dict[str, str] = {}
        self._leading: dict[str, str] = {}
        # Who drives (ADR-0079): the railroad's one driving mode, which throttle
        # holds each train — what `state/taken` carries — and when each
        # throttle was last heard, on the run clock.
        self._driving = MANUAL
        self._taken: dict[str, str] = {}
        self._heard: dict[str, float] = {}
        # The last speed written on each address, a fraction, zeros at startup
        # and at a cut included, which is what says whether a train released
        # mid-move is running (ADR-0083); and the last nonzero speed written
        # for each train, in scale km/h and head first positive, which is
        # what a lever reversing it is held against until the train is stopped
        # (ADR-0084, ADR-0088).
        self._wrote: dict[str, float] = {}
        self._heading: dict[str, float] = {}
        # How many times the speed written on each address has changed, each
        # `state/power` reading `off` counted as one, which is what says a
        # pass was run at one steady speed (`_timed`, rails49/.github#90).
        self._changes: dict[str, int] = {}
        # Each train's speed under momentum, the one last written and the one
        # asked: a train with no entry stands at 0 and is asked 0, and a train
        # with no addressed car has none (rails49/.github#90).
        self._momentum: dict[str, _Momentum] = {}
        # The speed curve `curves` last said for each address, read when a
        # speed is asked of a train that stands or runs at a steady speed
        # (`_ask`, rails49/.github#90).
        self._curves: dict[str, SpeedCurve] = {}
        # The held trains stopped running at their far sensor, each standing
        # until its throttle sends `0` (#1421).
        self._wait_for_zero: set[str] = set()
        # The acceleration, deceleration and full-power speed a throttle
        # tuned each train it holds to, in force until the train is released
        # (#1566, #1577).
        self._tuned: dict[str, Tuning] = {}
        # The bit on each `wanted/function` row this app knows of, by address
        # and function number: its own writes and the rows a bus that
        # outlived it hands back, which is what `state/functions` is made of.
        self._lit: dict[tuple[str, str], bool] = {}
        # The crossings an `align` has authorised, one entry per transit and
        # each spent by the move that takes it, with the position the `align`
        # asked of each of its reported points, which a crossing train is
        # stopped for (ADR-0097); and the moves waiting on one.
        self._aligned: dict[str, dict[str, str]] = {}
        self._held: dict[str, Command] = {}
        # The point gap (#1127): the points still to write, in the order they
        # were asked, and when the last was written.
        self._points_out: deque[tuple[str, str]] = deque()
        self._point_written: float | None = None
        # What `state/set` is made of (#1425).
        self._set = SetTransits()
        # Where each reported point last said it lies, by address: the
        # `device/point` rows, read and never written here.
        self._lies: dict[str, str] = {}
        # The moves waiting on a facing naming the block their train departs,
        # one per transit, each put back through the rules when `state/facing`
        # next reads (ADR-0095).
        self._unfaced: dict[str, Command] = {}
        # The moves granted while the rails are dead, one per transit, each
        # put back through the rules when `state/power` next reads `on`.
        self._kept: dict[str, Command] = {}
        # The moves that go back out by the end their train came in at, one
        # per transit, each put back through the rules at the arrival (#1169).
        self._reversing: dict[str, Command] = {}
        # The `withdraw_wanted` for a move in `_reversing` asked with its train
        # running, one per transit, answered at the arrival (#1176).
        self._unwanted: dict[str, Withdrawal] = {}
        # What each signalled end last showed, read for the speed limit: an
        # end it does not name reads `stop` (#1169).
        self._aspects: Mapping[str, str] = {}
        # What a `withdraw_wanted` is judged on (#1068): the trains driven
        # since their last move was acted on — running when it was acted on,
        # or given a non-zero speed after (#1076) — and the move each train is
        # not to be sent over, its transit and the block it enters, asked
        # back before its `move` arrived (#1080). A train running now is
        # never withdrawn.
        self._driven: set[str] = set()
        self._withdrawing: dict[str, tuple[str, str]] = {}
        # The sensors: the settled level at each block end, the level each end
        # has most recently said (which is what makes the log of an `unknown`
        # once per transition into it), the levels that have not yet stood,
        # each with when it was first reported, and the moves whose readings
        # are still to come.
        self._level: dict[str, str] = {}
        self._said: dict[str, str] = {}
        self._counts: dict[str, _Count] = {}
        self._crossing: dict[str, _Crossing] = {}
        # The sensors the drawing has, in its order; those reading unknown,
        # each with the reason for a person, which is `state/unknown_sensors`;
        # the reports of `unknown` that have not yet stood for the confirm
        # time; and when each sensor was last heard, on the run clock (#1151).
        self._sensors = tuple(
            f"{block}.{letter}" for block in layout.blocks for letter in ("A", "B")
        )
        self._unknown: dict[str, str] = dict.fromkeys(
            self._sensors, NO_REPORT_SINCE_START
        )
        self._going_unknown: dict[str, _Count] = {}
        self._last_report: dict[str, float] = {}
        # The trains whose held moves are put back through the rules at the
        # next `settle` (`_put_back`): those a far sensor going unknown has
        # just stopped, whose moves wait for the list that says why
        # (`_call_unknown`, #1169), and those a stop at once ended the
        # braking of.
        self._to_put_back: list[str] = []
        # The trains stopped for not arriving within the allowance, each with
        # the block it was crossing into and the reason for a person, which is
        # `state/overdue`, and the list as it was last published (#1190).
        self._overdue: dict[str, tuple[str, str]] = {}
        self._overdue_said: dict[str, tuple[str, str]] = {}
        # `state/speeds` as it was last published, None before the first
        # (#1565).
        self._speeds_said: dict[str, dict[str, float]] | None = None
        # How a power press is answered, the rule both bindings keep: the
        # word applied, and the moving row a drain ends on (ADR-0078).
        self._track_power = TrackPower()
        # The two halves of the power fold, and what was last said about it.
        # A link is held under the id its publisher calls itself, which is
        # the topic's and nothing this app holds a list of: an id is learned
        # by being heard and never waited for (ADR-0058, ADR-0059).
        self._track = OFF
        self._links: dict[str, bool] = {}
        self._power = OFF
        # The stamps held against the state topics this app consumes: the
        # aspects, the facing and every device row. Two values of one topic
        # delivered
        # backwards would otherwise leave a signal showing an aspect the
        # railroad has moved on from, or the supply reading dead while it is
        # live, with nothing to notice (#240).
        self._ordering = Ordering()
        # The commands and the gestures, subscribed **before** a word is
        # published. A publish is asynchronous where a subscribe waits to be
        # acknowledged, so an app that published first would be deaf for as
        # long as its own subscriptions took to land — and what would be lost
        # in that gap is an event, which nothing hands over a second time: a
        # person's press on the power, a drag, a grant. The three state rows
        # this app reads are not here for the opposite reason: a retained
        # value is handed over whenever the subscription lands, so when it
        # lands does not matter, and the device rows below want to land
        # *after* the supply this app states (ADR-0059, decision 5).
        self._subscribe(ALIGN, self._on_align)
        self._subscribe(MOVE, self._on_move)
        self._subscribe(WITHDRAW_WANTED, self._on_withdraw_wanted)
        self._subscribe(POWER_WANTED, self._on_power_wanted)
        self._subscribe(DRIVING_WANTED, self._on_driving_wanted)
        self._subscribe(TAKE_WANTED, self._on_take_wanted)
        self._subscribe(THROTTLE_ALIVE, self._on_throttle_alive)
        self._subscribe(THROTTLE_WANTED, self._on_throttle_wanted)
        self._subscribe(MOMENTUM_WANTED, self._on_momentum_wanted)
        self._subscribe(FUNCTION_WANTED, self._on_function_wanted)
        self._subscribe(CV_WANTED, self._on_cv_wanted)
        self._subscribe(SETTINGS_WANTED, self._on_settings_wanted)
        self._subscribe(PLACED, self._on_placed)
        self._subscribe(REMOVED, self._on_removed)
        # Which railroad this is, said before anything is said about it. One
        # broker runs one railroad and a view needs to know which, so the
        # binding of the layout interface that is running publishes it — it
        # is the one app bound to a railroad (ADR-0059 decision 2, as amended
        # by ADR-0060). The name is the layout's own, which is the name the
        # store lists it under: a drawing is filed under the name it declares
        # and derives to a layout wearing it, so there is no second place for
        # this to be told and no way for the two to disagree. Whether
        # anything was built from it rides along (ADR-0085, decision 4).
        bus.publish(RAILROAD, {"name": layout.name, BUILT: built})
        # The railroad comes up dark, and this is the first thing said about
        # its supply: a person turns it on (ADR-0051). Before the **device**
        # subscription, so that a retained value handed back by a bus that
        # outlived the app supersedes it rather than being overwritten by it —
        # what the hardware is saying now outranks what the last session was
        # left believing (ADR-0030).
        bus.publish(WANTED_TRACK, {"power": OFF})
        bus.publish(POWER, {"power": OFF})
        # And it comes up **at rest**, which is the same ruling one level
        # down. A traction row is retained, so a bus that outlived the app
        # hands the last session's speed back verbatim and a translator
        # subscribed to it sends that speed at the first connect: the
        # locomotive rolls the moment somebody powers the rails, with no
        # grant, the run still held, and nothing on the bus that says why
        # (#333, ADR-0054). Held-by-default never enters the path, the row
        # having been written by a session that is gone.
        #
        # Zero is written here rather than by a translator standing down,
        # because this app is the row's one writer and this is where "the
        # railroad comes up dark" already lives: the ruling then holds when a
        # process is killed as well as when it exits.
        self._traction_rest()
        # And the railroad is `manual` with no train in a throttle, said
        # rather than left for a client to read out of an absence (ADR-0032).
        # Neither row is subscribed to, and a value left there by a previous
        # session is superseded rather than adopted: a throttle is a person's
        # hand, and a restart is not a hand (ADR-0079).
        bus.publish(DRIVING, {"driving": MANUAL})
        bus.publish(TAKEN, {"taken": {}})
        # No function is known to be on until a row says so. The rows are
        # read back rather than zeroed, unlike traction: a light left on is
        # no train rolling, and a row handed back is what the decoder was
        # last told, so it is what `state/functions` says (#849).
        bus.publish(FUNCTIONS, {"functions": {}})
        # Each function that is `off` is written off rather than read back
        # as the other function rows are: it is control's to keep off
        # (rails49/.github#116).
        self._keep_off()
        # The railroad's settings, retained so that every open page shows
        # what a person can change, and said with each build: a loaded
        # railroad starts on a broker cleared of the last one's (#1125).
        bus.publish(SETTINGS, said(self._settings, self._installation))
        # Which sensors are not reporting, said so a client that joins is
        # served a value rather than left to read one out of an absence
        # (ADR-0032). Every one, nothing having been heard (#1151).
        self._publish_unknown()
        # No train is overdue: no move has been timed yet, and every build
        # starts on a broker the load cleared of the last one's row (#1189).
        bus.publish(OVERDUE, {"trains": []})
        # No transit is set until an `align` names one (#1425).
        bus.publish(SET, {"transits": []})
        # Each train placed, standing (#1565).
        self._publish_speeds()
        self._subscribe(ASPECTS, self._on_aspects)
        self._subscribe(MOVING, self._on_moving)
        self._subscribe(FACING, self._on_facing)
        self._subscribe(DEVICE, self._on_device)
        self._subscribe(SENSOR, self._on_sensor)
        self._subscribe(WANTED_FUNCTION + "/#", self._on_function_row)
        self._subscribe(CURVE + "/+", self._on_curve)

    # -- live state, for the tests ------------------------------------------

    @property
    def point_gap(self) -> float:
        """The wait after a point command, in seconds, as a person last set
        it or the railroad was loaded with (#1126)."""
        return self._settings.point_gap

    @property
    def position(self) -> dict[str, str]:
        """Where this app believes each train stands. Nothing publishes it —
        occupancy is the detectors' and placement is the dispatcher's — and
        it is what the near-end check is made of."""
        return dict(self._position)

    # -- the confirm time and the clear hold ----------------------------------

    def settle(self) -> None:
        """Act on every level that has now stood, an `occupied` for the confirm
        time and a `clear` for the clear hold, oldest deadline first, then on
        the sensors that now read unknown. Both durations are the
        installation's as they stand at this call, so one a person changed
        holds from here, and a duration of `0` applies a level at the first
        call after its report. A `clear` that has stood gives a train standing
        for that far sensor its speed back (`_stood_clear`); where the level
        held was `clear` already it did not change, and no row is published.
        The moves held for a braking for the target of a centered stop that a
        stop at once ended since the last call are put back through the rules
        (`_stop`, `_put_back`, `_step_to_target`, #1663).

        What waits here, and where this app acts on the clock (ADR-0009). It
        is called by whoever owns the loop — this app's
        own process (`__main__`), which advances the clock to wall time and
        calls this each turn, or the suite, driving the clock rather than
        sleeping on it. Levels are applied in the order they
        came due, so two ends of one level due in one call publish in the
        order the steel produced them.

        A detector publishes a level change and nothing else, so a level that
        goes occupied and stays occupied has no second frame to be noticed on,
        and an app that only did this when the next reading arrived would sit
        on a quiet railroad holding an arrival nobody was told about. `due`
        says when the next count ends and when the next step is to be
        written, and the loop's owner calls this then.
        What else is done here by the clock is done at the loop's period.

        The same turn lets go of the trains of every throttle silent for
        `throttle_silence_s`, which is the other thing here measured against
        the clock and for the same reason: a throttle that has gone says
        nothing more to be noticed on (ADR-0079). A sensor gone silent is the
        same case, listed here after `sensor_silence_s` (#1151), and the row
        goes out once a call, only where the list ended it changed. A move this
        app drives that has run for the arrival allowance without arriving is
        stopped and listed on `state/overdue`, after the levels, so a far sensor
        whose `occupied` has stood by the same call is the arrival
        (`_stop_overdue`, #1190). After that stop it writes the next step
        of each train whose speed is changing under momentum and whose last
        step is `STEP_S` old (`_step`, rails49/.github#90), so a train
        stopped in this call takes no step. And
        it writes the next point a gap has come round for (#1127), and lists
        on `state/set` the transits whose points have had their gap (#1425),
        which nothing else would wake.
        """
        listed = dict(self._unknown)
        due = [
            (at, end, count.level)
            for end, count in self._counts.items()
            if (at := count.since + self._stands_for(count.level)) <= self._clock.now
        ]
        # By deadline, and by arrival among equals: the sort is stable and the
        # comprehension runs in the order the readings landed, so two levels
        # coming due together keep the order the detectors reported them in.
        due.sort(key=lambda settled: settled[0])
        for _at, end, level in due:
            del self._counts[end]
            if level != self._level.get(end) or end in self._unknown:
                self._settled(end, level)
            if level != OCCUPIED:
                self._stood_clear(end)
        self._list_unknown()
        if self._unknown != listed:
            self._publish_unknown()
        owed, self._to_put_back = self._to_put_back, []
        for train in owed:
            self._put_back(train)
        self._stop_overdue()
        self._step()
        self._write_points()
        self._publish_set()
        self._let_go_of_silent()
        self._publish_speeds()

    def due(self) -> float | None:
        """The reading of the run clock at which `settle` next has a level to
        act on or a step to write, or None with neither: the sooner of the
        next count coming due and the next step of a speed changing under
        momentum. A count is an `occupied` waiting out the confirm time, a
        `clear` waiting out the clear hold, the one that gives a train
        standing for its far sensor its speed back among them, and a report
        of `unknown` waiting out the confirm time. Both durations are the
        installation's as they stand at this call. A step is due `STEP_S`
        after the last one was due, of each train whose speed is changing
        (`_Momentum.at`, rails49/.github#90), and a look `STEP_S` after the
        last of each train running steady in a far stop above creep speed
        (`_creep`, #1662). After a call that came late
        this is a reading already past, so the loop calls again at once and
        the steps catch up, one a call.

        What else `settle` does by the clock is not counted: the sensor
        silence, the arrival allowance, the point gap and the throttle
        silence."""
        ends = [
            count.since + self._stands_for(count.level)
            for count in self._counts.values()
        ]
        ends += [
            going.since + self._installation.confirm_time
            for going in self._going_unknown.values()
        ]
        ends += [
            held.at + STEP_S
            for train, held in self._momentum.items()
            if held.speed != held.asked or self._watched(train)
        ]
        return min(ends, default=None)

    # -- the two commands ---------------------------------------------------

    def _on_align(self, topic: str, payload: Payload) -> None:
        """Set the route: throw the points the command carries, then let
        through whatever `move` was waiting for it.

        One write per **address**, so two pairs naming one address are one
        write: a crossover's two ends on one accessory output move together,
        which is a wiring fact the layout is allowed to state twice
        (ADR-0031). Where the two disagree about the position the first is
        written — a way that wants one address in two positions cannot be set
        at all, and the drawing's review is where that fault is reported, not
        the wire.

        **Every point is written each time, one point gap apart** (#1127,
        #1136). A `wanted/point` row says what this app last asked, not where
        the point lies: a hand may have flipped it since, or its solenoid
        failed to fire on a drained CDU, and a point not reported cannot say
        so. Writing it again is the only way to put it right, and the gap
        lets a shared CDU recharge between two writes, so a solenoid fired
        where the point already lies costs a gap and nothing else. The points
        are queued in route order behind every point any earlier `align` or
        hand throw left to write, and each goes out no sooner than one gap
        after the last point written, measured on the injected clock and
        written from `settle` once its turn comes.

        **The transit is set one gap after its last point** (#1425). A
        stall motor takes a second or two, and a train starting from rest
        onto a point still moving derails, so a transit whose `align` moves
        a point is listed on `state/set` no sooner than one gap after that
        write. The gap is the one in force as each point is written; a
        person's change applies from the next. The `move` is not held for
        it (#1432).

        Whether this railroad holds the transit is not asked — this app holds
        no table of points and the command carries its own — and marking a
        transit it does not hold costs nothing, a `move` naming one being
        dropped anyway.

        **A reported point is checked** (ADR-0097). The points the `align`
        marks `reported` are kept with the position asked of each. The
        transit is listed on `state/set` only once each has a `device/point`
        saying that position, and the crossing the `align` authorises is
        stopped by one saying another (`_on_point`). A point not reported is
        taken to lie where `wanted/point` puts it once the gap after its
        write has passed.

        **What it keeps for `state/set`** (#1425). The `align` is handed to
        `SetTransits`, and the row is published here, from `settle` once a
        gap ends, and on a `device/point` report, each time only if the list
        changed.

        An `align` naming no transit is a throw by hand the dispatcher let
        through (ADR-0068): its points are written like any other's, and it
        authorises no crossing, so no waiting `move` is let through. It
        takes a transit off `state/set` as any
        `align` does. Nothing
        else is checked — no lock, no power, no run state — because this app
        holds none of what a check would need, and with the rails dead the
        row is stored for when they come back (ADR-0054).
        """
        aligning = alignment(payload)
        if aligning is None:
            return
        thrown: dict[str, str] = {}
        for point in aligning.points:
            thrown.setdefault(point.addr, point.position)
        self._points_out.extend(thrown.items())
        self._write_points()
        transit = aligning.transit_id
        self._set.align(
            transit,
            thrown,
            frozenset(point.addr for point in aligning.points if point.reported),
        )
        self._publish_set()
        if transit is None:
            return
        self._aligned[transit] = {
            point.addr: thrown[point.addr]
            for point in aligning.points
            if point.reported
        }
        waiting = self._held.pop(transit, None)
        if waiting is not None:
            self._cross(waiting)

    def _on_move(self, topic: str, payload: Payload) -> None:
        """Take a train across a transit, or hold the command until the
        `align` that names it arrives."""
        commanded = command(payload)
        if commanded is None:
            return
        # The train's next move, whichever it is, ends a withdrawal waiting
        # for one; the one it names is dropped (#1068).
        withdrawn = self._withdrawing.pop(commanded.train, None)
        if withdrawn == (commanded.transit_id, commanded.into):
            return
        self._cross(commanded)

    def _on_withdraw_wanted(self, topic: str, payload: Payload) -> None:
        """The dispatcher asking for a train's outstanding move back, for a
        cancel or for an unexplained reading ahead of the train (#1499). It is
        given where nothing has driven the train since this app acted on it
        (#1068), and from a running train whose head is short of its own
        block's far sensor (`_take_back`, #1495).

        A turnout usually has no detector, so the dispatcher cannot tell a
        train that never left its block from one stopped halfway across the
        points, and releasing the points under the second routes another
        train over it. This app can: every speed a train is given passes
        through it, the move's own and a throttle's. A train is "driven" if
        it was running when the move was acted on — the last speed written on
        some addressed car not `0.0`, which a decoder keeps — or if a non-zero
        speed has been written to any of its addressed cars since; one
        reading `0.0` now may still have moved (#1076).

        A running train gives a move back in two cases only, since one rolling
        under a throttle may be on the points whether its move was acted on,
        held or not yet here. A move held for its train's arrival: that train
        stops at its far sensor anyway, so the ask is kept with nothing
        written, and `_put_back` answers it there instead of acting on the
        move (#1176). And a move carrying the train on out of a block this app
        brought it into, while its head is short of that block's far sensor
        (`_take_back`). Otherwise a move held for its `align`, a facing, the
        power or the arrival before it has not been acted on, so it is never
        driven. Taken back, it is dropped as `_forget` drops it, the train
        given `0.0` unless a throttle holds it, and `move_withdrawn` says so.
        A move waiting is matched on its train, transit and the block it
        enters; a crossing on its train and transit. A move acted on and
        driven since, one whose train has read at its entry sensor, or one
        already carried out — the train stands in the block it enters — gets
        no answer: the cancel waits for the sensors. A transit names the way
        and not the direction, so the block is what tells a move back over the
        transit it just crossed from that crossing (#1080). A move not here yet is answered at once and
        dropped when it comes, unless the train's next move is another or a
        placement or a removal lands first."""
        wanted = withdrawal(payload)
        if wanted is None:
            return
        train, transit, into = wanted.train, wanted.transit, wanted.into
        if self._running(train):
            reversing = self._reversing.get(transit)
            if (
                reversing is not None
                and reversing.train == train
                and reversing.into == into
            ):
                self._unwanted[transit] = wanted
            else:
                self._take_back(wanted)
            return
        for waiting in (self._held, self._unfaced, self._kept, self._reversing):
            held = waiting.get(transit)
            if held is not None and held.train == train and held.into == into:
                del waiting[transit]
                self._unwanted.pop(transit, None)
                self._withdraw(wanted)
                return
        crossed = [
            (block, crossing)
            for block, crossing in self._crossing.items()
            if crossing.train == train and crossing.transit == transit
        ]
        if crossed:
            block, crossing = crossed[-1]
            if crossing.head_in or train in self._driven:
                return
            del self._crossing[block]
            self._position[train] = crossing.origin
            self._withdraw(wanted)
            return
        if self._position.get(train) == into:
            return
        self._withdrawing[train] = (transit, into)
        self._withdraw(wanted)

    def _take_back(self, wanted: Withdrawal) -> None:
        """The move a running train has outstanding taken back, where it
        carries the train on out of block X by X's far sensor and this app
        brought the train into X: the crossing into X is held, its far sensor
        has had no `occupied` report since the head came in
        (`far_since_entry`), and it is not `unknown` (#1495). A move out by
        the end the train came in at is not taken back.

        The crossing into the next block goes, and the one into X is the
        train's outstanding one again, so the train is handled as one with no
        further grant: the speed limit of X (`_limit`) and the stop at X's
        far sensor (`_stand`). Where the move taken back carried it through
        (`_passed`), it takes whether that move gives a speed, its driving and
        arrival allowance, which are what the train runs on now. Where it did
        not, a move in `manual` that nobody drives, it is outstanding as it
        was. Nothing is written here, so a train a throttle holds keeps the
        person's speed. Any other move gets no answer."""
        flight = self._outstanding(wanted.train)
        if flight is None:
            return
        into, onward = flight
        if into != wanted.into or onward.transit != wanted.transit:
            return
        brought = self._crossing.get(onward.origin)
        ends = transit_ends(self._layout, into, onward.transit)
        if (
            brought is None
            or brought.train != wanted.train
            or ends is None
            or ends[1] != brought.far
            or brought.far_since_entry
            or brought.far in self._unknown
        ):
            return
        del self._crossing[into]
        if not brought.outstanding:
            self._crossing[onward.origin] = replace(
                brought,
                outstanding=True,
                gives_speed=onward.gives_speed,
                head_first=onward.head_first,
                driving=onward.driving,
                timed=onward.timed,
            )
        self._position[wanted.train] = onward.origin
        self._withdrawn(wanted)

    def _withdraw(self, withdrawn: Withdrawal) -> None:
        """A move taken back from a train that stands: told to stand, unless
        the speed is a throttle's, and the dispatcher told (`_withdrawn`)."""
        if withdrawn.train not in self._taken:
            self._stop(withdrawn.train)
        self._withdrawn(withdrawn)

    def _withdrawn(self, withdrawn: Withdrawal) -> None:
        """`move_withdrawn`: the dispatcher told the train is still in its
        block."""
        self._bus.publish(
            MOVE_WITHDRAWN,
            {
                "train": withdrawn.train,
                "transit": withdrawn.transit,
                "into": withdrawn.into,
            },
        )

    def _cross(self, commanded: Command) -> None:
        """The three rules, in the order a command meets them, applied at the
        moment of acting: a held command is put back through all of them when
        its `align` lands, and a kept one when `state/power` next reads `on`,
        since the railroad may have moved under it while it waited.

        Dead rails **keep** the command rather than act on it or drop it
        (#862). The dispatcher granted it before reading the `off`, so it
        holds the train in a crossing no sensor will end unless the move is
        carried out, and `on` resumes every granted move (ADR-0078, decision
        6). It is kept before the near-end check, which is applied when it is
        acted on: a train taken off or placed elsewhere meanwhile fails it
        then and the move is dropped. A second `move` for the same transit
        replaces the one kept, as it does the one held. `draining` is not
        dead: the supply is on, and the move runs to its far sensor before the
        drain ends.

        A command naming a transit this railroad does not hold, or one whose
        transit reaches neither end of the block it says the train is
        entering, names no near end for a train to be standing at and is
        dropped like a frame that could not be read (#276). Everything else
        that stops it here is a command that was true once and is not now,
        and none of them is an error: the interface answers nothing, so a
        refusal would have nowhere to go (ADR-0034).

        The train is recorded as crossing and every car of it that has an
        address is told how fast and which way to run. Recording the crossing
        at the moment of acting is what makes the redelivery a no-op — the
        train has left the near end as surely as it has on the steel — and the
        sensors that will say it arrived are the detectors'.

        There is a fourth thing that stops a command here: a train with wheels
        to turn and no facing this app can use for the block it departs is
        **held** until one arrives, because the sign cannot be composed and a
        guess is a locomotive driven the wrong way down the track
        (`_traction`, ADR-0095). The scheduler publishes that facing and the
        dispatcher the move, and the bus promises no order between two writers,
        so a move reaching here first is the ordinary case and not a fault.
        Each value of `state/facing` puts every move held for it back through
        all of this, and a second `move` for the same transit replaces the
        one held. There is no timer. It is checked last, after the hold for
        the `align`, so a command waiting for its `align` is judged on the
        facing it has when it acts, like every other rule here.

        A move this app is not to drive runs the whole of this and writes
        nothing: one for a train a throttle holds, whose speed is the
        person's, and one in `manual` for a train no throttle holds, which
        stands at its signal until a throttle takes it (ADR-0079). The refusal
        above has nothing to refuse there. The points still throw, the near
        end is still checked and the crossing is still recorded, because those
        are the route and not the driving (#297). What the move was worth is
        kept all the same: it is what the train is given if this app takes up
        its driving before it arrives. Bar one thing written: a held train
        whose move is acted on while its far sensor's `occupied` count runs
        is stopped at once, as on that sensor's first report (`_stand`).

        **A move back out by the end the train came in at waits for the
        arrival**, and for the `0.0` that ends a braking for the target of a
        centered stop (`_reverses`, #1169, #1663). It is put back through all
        of this at the arrival, or at that `0.0` where the train still brakes
        then. A
        second `move` for the same transit replaces the one held.

        A train already crossing is carried through: the crossing it departs
        stops being outstanding where this app drives the further move or a
        throttle holds the train (`_passed`). In `manual` with no throttle it
        stays outstanding, so the train stops at its far sensor and its next
        grant is nobody's (ADR-0079): nothing else would stop it running on at
        its last speed.

        The crossing is what the readings of the entered block are read against,
        and nothing above the interface could supply it: no detector names the
        move a train is in, so the move that was carried out is the only thing
        that knows it (#288).
        """
        transit = commanded.transit_id
        ends = transit_ends(self._layout, commanded.into, transit)
        if ends is None:
            return
        entered, near = ends
        if self._power == OFF:
            self._kept[transit] = commanded
            return
        if self._position.get(commanded.train) != block_of(near):
            return
        if transit not in self._aligned:
            self._held[transit] = commanded
            return
        driving = self._drives(commanded.train)
        wheels = bool(self._addressed(commanded.train))
        head_first = self._traction(commanded, near)
        if wheels and head_first is None:
            if driving:
                self._unfaced[transit] = commanded
                return
            # A move this app is not driving runs its course whatever it could
            # have made of the sign: nothing is being written, so there is no
            # wrong way to drive it and no refusal to make (#297).
            wheels = False
        if wheels and self._reverses(commanded.train, near):
            self._reversing[transit] = commanded
            return
        # The authorisation is spent here, with the act it authorised: an
        # `align` stands for one crossing, so the next move over this transit
        # waits for one of its own (#305). Its reported points go with the
        # crossing, which a wrong report of one stops (ADR-0097).
        reported = tuple(self._aligned.pop(transit).items())
        self._position[commanded.train] = commanded.into
        # Acted on: from here a speed written for the train is one that may
        # have taken it onto the points (#1068), and a train already running
        # is driven from the start, its decoder keeping the last speed it was
        # given (#1076).
        if self._running(commanded.train):
            self._driven.add(commanded.train)
        else:
            self._driven.discard(commanded.train)
        # Whether the front is past the sensor it leaves by: the train's own
        # crossing into this block says so where that sensor is its far
        # sensor, and the sensor's reading where the train was placed here or
        # its last move ended here (`_Crossing.left`).
        before = self._crossing.get(block_of(near))
        if (
            before is not None
            and before.train == commanded.train
            and before.far == near
        ):
            left = before.far_said
        else:
            left = self._reads_occupied(near)
        made_up = self._roster.trains.get(commanded.train)
        crossing = _Crossing(
            origin=block_of(near),
            exit=near,
            far=opposite_end(entered),
            train=commanded.train,
            transit=transit,
            left=left,
            gives_speed=wheels,
            head_first=bool(head_first),
            driving=driving,
            reported=reported,
            centered=commanded.last
            and self._layout.stops_centered(
                commanded.into, None if made_up is None else made_up.length
            ),
        )
        # A stale crossing into this block keeps no earlier place: the order
        # is what says which of a train's crossings is the later (`_outstanding`).
        self._crossing.pop(commanded.into, None)
        self._crossing[commanded.into] = crossing
        if driving:
            self._give(commanded.into, crossing)
        elif commanded.train in self._taken:
            self._passed(commanded.train, commanded.into)
            count = self._counts.get(crossing.far)
            if count is not None and count.level == OCCUPIED:
                self._stand(crossing.far)

    def _reverses(self, train: str, near: str) -> bool:
        """Whether a move leaving through `near` flips a train this app is
        driving with its tail on the turnout: the crossing in that block is the
        train's, outstanding and driven, and came in at `near` (#1169). Or
        flips a train still braking for the target of a centered stop in the
        block `near` is an end of, whether its crossing is still there or not
        and whoever drives it (`_Momentum.braking`, #1663).

        The near end is compared rather than the heading: a train leaving
        through the end it came in by reverses whatever its facing says, and a
        facing lags the train. There is no wait between the `0.0` and the speed
        that follows: nothing reports that a train has stopped, ADR-0084 rejects
        a fixed wait as a guess at CV4, and it measured a decoder ramping
        through 0 with no jolt. A train a throttle holds is not held, no speed
        being written for it: the person reverses with the lever (ADR-0084).
        Nor is a train standing for its far sensor: it has stopped, and the
        move is acted on as after an arrival (rails49/.github#88). A move
        onward, out through the far end, is not held either.

        A move into a `centered` block that has arrived with the whole train
        in holds a move back out the same way while the train still runs to
        its target (`_step_to_target`, #1663)."""
        held = self._momentum.get(train)
        if (
            held is not None
            and held.braking is not None
            and opposite_end(held.braking) == near
        ):
            return True
        departed = self._crossing.get(block_of(near))
        return (
            departed is not None
            and departed.train == train
            and (
                departed.outstanding
                or (departed.arrived_centered and train in self._momentum)
            )
            and departed.driving
            and not departed.standing
            and departed.entry == near
        )

    def _passed(self, train: str, block: str) -> None:
        """The train's crossings earlier than the one into `block` carried
        through: no stop at their far sensors, `head_in`, `tail_in`, `reported`
        and the deletion at the far sensor going on as before (#1169). One
        that arrived in a centered stop stops there no longer (#1663)."""
        for entered, crossing in list(self._crossing.items()):
            if entered == block:
                return
            if crossing.train == train and (
                crossing.outstanding or crossing.arrived_centered
            ):
                self._crossing[entered] = replace(
                    crossing,
                    outstanding=False,
                    gives_speed=False,
                    standing=False,
                    centered=False,
                )

    def _publish_set(self) -> None:
        """`state/set`, the transits whose points are set, sorted, where the
        list differs from the one last published (#1425). The constructor's
        empty row is the first."""
        listed = self._set.changed(self._points_out, self._lies, self._clock.now)
        if listed is not None:
            self._bus.publish(SET, {"transits": listed})

    # -- the point gap ------------------------------------------------------

    def _write_points(self) -> None:
        """Write the queued points whose turn has come, in the order they
        were asked: each one point gap after the last point written, the gap
        being the one in force now (#1127). A gap of `0` writes them all at
        once."""
        gap = self._settings.point_gap
        now = self._clock.now
        while self._points_out:
            if self._point_written is not None and now < self._point_written + gap:
                return
            addr, position = self._points_out.popleft()
            self._bus.publish(
                device_topic(WANTED_POINT, addr), {"addr": addr, "position": position}
            )
            self._point_written = now
            self._set.written(addr, position, now + gap)

    def _on_point(self, addr: str, payload: Payload) -> None:
        """Where a point says it lies (ADR-0097, decisions 6 and 7).

        A report naming another position than the one a crossing's `align`
        asked of the point stops that train, as an arrival does: `0.0` where
        this app or a throttle drives it, and the grant implying nothing more,
        so no `on` or switch to `automatic` drives it on over the point. A
        throttle may (ADR-0081): nothing holds the train against one, and the
        same report heard again stops nothing. The points are checked until
        the entry sensor has read occupied then clear, the train then being
        past them, whatever the block it left says. After that a report stops
        nothing (#1169).

        A report that completes a transit's reported points lists it on
        `state/set` (#1425). One this cannot read is dropped, the position
        held standing.
        """
        position = observed_position(payload)
        if position is None:
            return
        before, self._lies[addr] = self._lies.get(addr), position
        if before != position:
            for block, crossing in list(self._crossing.items()):
                if all(
                    asked == position
                    for reported, asked in crossing.reported
                    if reported == addr
                ):
                    continue
                if crossing.driving or crossing.train in self._taken:
                    self._stop(crossing.train)
                self._crossing[block] = replace(crossing, gives_speed=False)
        self._publish_set()

    # -- the traction write -------------------------------------------------

    def _traction(self, commanded: Command, near: str) -> bool | None:
        """Which way this move runs the train: whether head first, and None
        where the move cannot be signed for want of a facing (#296). The move
        is signed here once: every later write for it reads this and no
        facing row (`_Crossing.head_first`, `_Momentum`).

        **How fast** is not the move's to say: it is the train's speed limit
        where its front is, worked out at each speed asked (`_limit`, #1659).
        Each car's fraction is read
        off the speed curve for its address (`_fractions`,
        rails49/.github#90).

        **Which way** is three facts composed. The first is whether the move
        leaves the end the train faces: `near` is the end of the origin block
        this transit crosses, which is the end the train departs through, and
        facing says which end its nose points at. Equal is nose-first;
        different is **propelled** — pushed out of the end its nose points
        away from — which is an ordinary movement and not an error
        (GLOSSARY.md, **Facing**). The second is the train's leading end, held
        beside its facing: the movement is head first where it is nose-first
        and the leading end is `head`, or propelled and `rear` (GLOSSARY.md,
        **Leading end**). The third is the car's `orientation`, the way round
        it is coupled, which lets a locomotive at each end of a train run
        opposite (ADR-0045). So a car runs positive when the movement is head
        first and the car is `forward`, or rear first and the car is
        `reverse`, and negative otherwise (`_fractions`).

        **Which cars.** Every car with an `addr`, in the train's own order. No
        `kind` is read: a powered van is a real thing, and the address is what
        says a car can be told a speed. A kind counts only for the train's
        top speed (`_top`), its starting speed (`_starting`), its rates and
        maximum speed (`_rates`) and for whether it has one locomotive
        (`_one_locomotive`).

        **No address, no command**, and it is not a failure: a train whose
        cars carry no address at all — the simulator's trains are like this,
        and so is anything a hand moves — still gets its `align`, its near-end
        check and its crossing record, and simply has nothing to publish. That
        is why `_cross` asks for its addressed cars before it asks this, and
        why a train the roster does not name at all is carried out the same
        way: there are no wheels here to turn wrongly.

        **No facing, no move.** A train that has wheels to turn and no facing
        this app can use — none published, one it cannot spell, or one naming
        another block than the one the train is departing — gets None, and
        `_cross` holds the move until a facing naming the departed block
        arrives (ADR-0095).
        """
        facing = self._faces(commanded.train, block_of(near))
        if facing is None:
            return None
        nose_first = facing_ends(facing)[1] == near
        return self._head_first(commanded.train, nose_first)

    def _head_first(self, train: str, nose_first: bool) -> bool:
        """Whether a movement of the train is head first: nose-first with
        its leading end `head`, or propelled with it `rear`. Read off the
        leading end held now, which a train with a facing here always has
        (`_on_facing`)."""
        return nose_first == (self._leading.get(train) == HEAD)

    def _addressed(self, train: str) -> tuple[tuple[str, str], ...]:
        """Each car of the train that can be told a speed, as its address and
        the way round it is coupled, in the train's own order.

        `()` for a train the roster does not name and for one whose cars carry
        no address, which are the same answer arrived at a step apart: either
        way there are no wheels here to turn. No `kind` is read — a powered
        van is a real thing, and the address is what says a car can be told
        anything (ADR-0045). A kind is read in four places, `_top`,
        `_starting`, `_rates` and `_one_locomotive`."""
        made_up = self._roster.trains.get(train)
        return tuple(
            (coupled.car.addr, coupled.orientation)
            for coupled in (made_up.cars if made_up is not None else ())
            if coupled.car.addr is not None
        )

    def _one_locomotive(self, train: str) -> str | None:
        """The address of the train's one locomotive: its one car whose kind
        is locomotive and that has an address (`Train.locomotives`). None for
        a train the roster does not name, and for one with no such car or
        more than one. Only such a train's pass is timed (`_timed`,
        rails49/.github#90)."""
        made_up = self._roster.trains.get(train)
        addrs = made_up.locomotives if made_up is not None else ()
        return addrs[0] if len(addrs) == 1 else None

    def _fractions(
        self,
        train: str,
        head_first: bool,
        speed: float,
        curves: Mapping[str, SpeedCurve] | None = None,
    ) -> tuple[tuple[str, float], ...]:
        """The signed fraction each addressed car of the train is given, out
        of how fast the train is to run, `speed`, a magnitude in scale km/h,
        whether it runs head first, and which way round each of its cars is
        coupled. No facing row is read here.

        A car runs positive when the movement is head first and the car is
        `forward`, or when it is rear first and the car is `reverse` — which
        is what lets one number drive a top-and-tail set, the two
        locomotives running opposite (ADR-0045). A `move` is head first or
        not as `_traction` composes it, once, and each step of a change of
        speed by the sign of the speed held, head first positive (`_Momentum`).
        A person's lever is converted at each frame (`_on_throttle_wanted`).

        Each car's fraction is read off the speed curve for its own address,
        the same either way the car runs, and rounded to six decimal places.
        A train asked for more than its top speed runs at it (`_top`). The
        curves are `curves`, the rows a change of speed began with
        (`_Momentum.curves`), or the rows now held where none is given. The
        installation's scale is read at each call (rails49/.github#90)."""
        scale = self._installation.scale
        on_track = mm_per_s(min(speed, self._top(train, curves)), scale)
        fractions: list[tuple[str, float]] = []
        for addr, orientation in self._addressed(train):
            forward = (orientation == FORWARD) == head_first
            fraction = round(fraction_for(self._curve(addr, curves), on_track), 6)
            fractions.append((addr, fraction if forward else -fraction))
        return tuple(fractions)

    def _curve(
        self, addr: str, curves: Mapping[str, SpeedCurve] | None = None
    ) -> SpeedCurve:
        """The speed curve for the address: the one `curves` holds for it,
        which is the rows last said where none is given, or the assumed curve
        at the installation's scale where it holds none."""
        held = self._curves if curves is None else curves
        return held.get(addr) or assumed(addr, self._installation.scale)

    def _top(self, train: str, curves: Mapping[str, SpeedCurve] | None = None) -> float:
        """The train's top speed, in scale km/h: the lowest `top` among the
        speed curves of its cars whose kind is locomotive and that have an
        address, and `ASSUMED_TOP_KMH` for a train with no such car. The
        curves are read as `_curve` reads them. One of the four places a
        car's kind is read, `_starting`, `_rates` and `_one_locomotive` being
        the others: an addressed car of another kind is written a speed
        and does not count here (rails49/.github#90)."""
        made_up = self._roster.trains.get(train)
        tops = [
            self._curve(addr, curves).top
            for addr in (made_up.locomotives if made_up is not None else ())
        ]
        if not tops:
            return ASSUMED_TOP_KMH
        return kmh(min(tops), self._installation.scale)

    def _rates(self, train: str) -> _Rates:
        """The train's acceleration, deceleration, maximum speed and
        full-power speed. The first three are the lowest of each among its
        cars whose kind is locomotive, with an address or not, as the roster
        holds them now, and the roster's defaults for a train with no such
        car (#1564); the full-power speed is worked out below. The acceleration,
        deceleration and full-power speed a throttle tuned the train to
        replace its locomotives' while they hold (`_on_momentum_wanted`,
        #1566, #1577).

        Its full-power speed is the speed up to which it gains speed at its
        acceleration (`_Rates.up`, #1575). A locomotive's is its `full_power`
        percentage of its maximum speed, and it gains speed at the lowest
        rate any of them has at each speed: the lowest of acceleration ×
        full-power speed among them, divided by the train's acceleration.
        It may lie above the train's maximum speed. A train with no
        locomotive has the default percentage of the default maximum
        speed."""
        made_up = self._roster.trains.get(train)
        cars = [
            coupled.car
            for coupled in (made_up.cars if made_up is not None else ())
            if coupled.car.kind == LOCOMOTIVE
        ]
        maximum = min((car.max_speed for car in cars), default=rosters.MAX_SPEED_KMH)
        acceleration = min(
            (car.acceleration for car in cars), default=rosters.ACCELERATION_KMH_S
        )
        if cars:
            pull = min(
                car.acceleration * car.full_power / 100 * car.max_speed for car in cars
            )
            full_power = pull / acceleration
        else:
            full_power = rosters.FULL_POWER_PERCENT / 100 * rosters.MAX_SPEED_KMH
        tuned = self._tuned.get(train)
        if tuned is not None:
            return _Rates(
                tuned.acceleration,
                tuned.deceleration,
                maximum,
                tuned.full_power_speed,
            )
        return _Rates(
            acceleration,
            min((car.deceleration for car in cars), default=rosters.DECELERATION_KMH_S),
            maximum,
            full_power,
        )

    def _starting(self, train: str, curves: Mapping[str, SpeedCurve]) -> float | None:
        """The train's starting speed, in scale km/h: the highest among the
        `curves` of its addressed locomotives of the speed at a curve's first
        point, counting only a curve that has `measured`, so every motor
        turns. None where no curve has one (#1563). An addressed car of
        another kind does not count, as in `_top`."""
        made_up = self._roster.trains.get(train)
        scale = self._installation.scale
        return max(
            (
                kmh(curve.points[0][1], scale)
                for addr in (made_up.locomotives if made_up is not None else ())
                if (curve := curves.get(addr)) is not None
                and curve.measured is not None
            ),
            default=None,
        )

    def _points(self, train: str) -> str | None:
        """The facing this app holds for the train, or None where it holds
        none it can spell: none published for that train, or a value outside
        the `<block>.<A-to-B|B-to-A>` form, a bare end letter among them
        (#241)."""
        facing = self._facing.get(train)
        if facing is None or end_letter(facing) not in FACINGS:
            return None
        return facing

    def _faces(self, train: str, block: str) -> str | None:
        """The same, of a train standing in `block`: None where the facing
        held names another block.

        A facing is a run across one block, so a value about a block the train
        is not in says nothing about what it would do here and is refused
        rather than read as propelled (#296). Asked by the `move`, whose sign
        is composed out of the end it departs through, and **not** by the
        throttle, whose sign is the lever's own: a facing lags the train it is
        about, being published by another app on another topic, and a lever
        that went dead for as long as the lag lasted would be a person pulling
        back to stop and not being heard."""
        facing = self._points(train)
        return facing if facing is not None and block_of(facing) == block else None

    def _traction_write(self, addr: str, speed: float) -> None:
        """One decoder told how fast and which way to run, on the row that
        answers for its address. The address is **bare**, unlike a point's: a
        decoder answers to the number it was programmed with whoever sends the
        packet (ADR-0043). Held as the last speed written on it, and counted
        where it differs from that one (`_changes`): a pass is timed only
        where no write changed the speed between its two reports (`_timed`).
        A row never written counts as changed by its first write."""
        if speed != self._wrote.get(addr):
            self._changes[addr] = self._changes.get(addr, 0) + 1
        self._wrote[addr] = speed
        self._bus.publish(
            device_topic(WANTED_TRACTION, addr), {"addr": addr, "speed": speed}
        )

    def _headed(self, train: str, heading: float) -> None:
        """A speed written for the train, in scale km/h and head first
        positive: held as the last nonzero one, which a lever of the other sign
        is refused against (ADR-0084). A zero leaves the one held standing:
        the `0.0` a refused lever writes is not a stop the person asked for."""
        if heading != 0.0:
            self._heading[train] = heading

    def _ask(self, train: str, speed: float, down: float | None = None) -> None:
        """The speed the train is to reach, in scale km/h and head first
        positive, its magnitude held to the train's top speed (`_top`), so a
        change ends at the speed the train runs at. It is reached under
        momentum, in steps (`_take_step`, rails49/.github#90). `down` is the
        rate it slows at, in scale km/h per second, where that is not its
        deceleration (`_Momentum.down`, `_creep`).

        Where it is the speed last written, nothing is written. Otherwise a
        train that was at the speed asked of it, or stood with no entry, is
        written the first step of the change in this turn, half a step. A
        train whose speed was changing already takes its next step when it
        was due (`_step`), towards the speed asked here. A train with no
        addressed car has nothing to write and gets no entry.

        A speed asked ends a braking (`_brake_for_target`): the train goes on from the
        speed it has, at the rates of any other change.

        **Which curves.** A speed asked of a train that stands, or that runs
        at the speed last asked of it, is read off the speed curve rows held
        now, its top speed included, and so is every step of the change it
        starts and of a braking that follows. A speed asked while a change or
        a braking is under way goes on with the rows that change began with.
        So a row takes effect on a train at the next speed asked of it, never
        at a step of a change or a braking under way."""
        addressed = self._addressed(train)
        if not addressed:
            return
        held = self._momentum.get(train, _Momentum(0.0, 0.0, self._clock.now))
        changing = held.speed != held.asked
        curves = held.curves
        if not changing:
            curves = {
                addr: self._curves[addr]
                for addr, _orientation in addressed
                if addr in self._curves
            }
        top = self._top(train, curves)
        asked = max(-top, min(top, speed))
        held = replace(held, braking=None, down=down, zeroed=False)
        if asked == held.speed:
            if asked == 0.0:
                self._momentum.pop(train, None)
                self._heading.pop(train, None)
            else:
                self._momentum[train] = replace(held, asked=asked)
            return
        self._momentum[train] = replace(held, asked=asked, curves=curves)
        if not changing:
            self._take_step(train, self._clock.now, 0.5)

    def _take_step(self, train: str, at: float, part: float = 1.0) -> None:
        """The next step of the train's speed towards the one asked, written
        to each of its addressed cars and held as due at `at`
        (`_Momentum.at`): the train's rate at the speed it steps from × `STEP_S`
        where the magnitude grows (`_Rates.up`) and its deceleration ×
        `STEP_S` where it shrinks, or
        the momentum's `down` × `STEP_S` during a braking (`_brake_for_target`), or the
        higher of it and the deceleration once the throttle sent `0`
        (`_Momentum.zeroed`), each rate as it stands at this step (`_rates`),
        times `part`, which is a half for the first step of a change. A step
        up from 0 goes to the train's starting speed instead, where its curves
        give one (`_starting`), whichever step of the change it is.

        The step that would pass the speed asked writes it. A step never
        passes 0: the one that would writes `0.0`, and the next goes up the
        other way. A nonzero step is held as the train's heading (`_headed`).
        The one that writes `0.0` with 0 asked ends the entry and drops the
        heading, as `_stop` does. Where it ends a braking, the moves held for
        that `0.0` are put back through the rules after it (`_put_back`,
        `_reverses`)."""
        held = self._momentum[train]
        speed, asked = held.speed, held.asked
        rates = self._rates(train)
        if speed == 0.0 or (speed > 0.0) == (asked > 0.0) and abs(asked) > abs(speed):
            starting = self._starting(train, held.curves) if speed == 0.0 else None
            if starting is None:
                reached = abs(speed) + rates.up(abs(speed)) * STEP_S * part
            else:
                reached = starting
            reached = min(reached, abs(asked))
            speed = reached if asked > 0.0 else -reached
        else:
            # Down to the speed asked, or to 0 where that lies the other way.
            floor = abs(asked) if (speed > 0.0) == (asked > 0.0) else 0.0
            down = rates.deceleration
            if held.down is not None:
                down = max(held.down, down) if held.zeroed else held.down
            reached = abs(speed) - down * STEP_S * part
            reached = max(reached, floor)
            speed = reached if speed > 0.0 else -reached
        if speed == 0.0 and asked == 0.0:
            del self._momentum[train]
            self._heading.pop(train, None)
        else:
            self._momentum[train] = replace(held, speed=speed, at=at)
        self._count(train)
        self._headed(train, speed)
        if speed == 0.0:
            for addr, _orientation in self._addressed(train):
                self._traction_write(addr, 0.0)
            if held.braking is not None:
                self._put_back(train)
            return
        fractions = self._fractions(train, speed > 0.0, abs(speed), held.curves)
        for addr, fraction in fractions:
            self._traction_write(addr, fraction)

    def _step(self) -> None:
        """The next step of every train whose speed is changing and whose
        next step is due, `STEP_S` after the last was (`_take_step`). One
        step a train a call, held as due when it was and not when this call
        came: a call that comes late leaves the next step due sooner, so a
        change of speed and a braking last as long as their rates say
        (`due`). Called from `settle`, after the overdue stop, so a train
        stopped there takes no step. Before each, a train in a far stop is
        looked at for creep speed (`_creep`, #1662), and so is one running
        steady in a far stop whose last look is `STEP_S` old; a train in a
        centered stop is looked at for its target the same way (`_step_to_target`,
        #1663)."""
        now = self._clock.now
        for train in list(self._momentum):
            held = self._momentum.get(train)
            if held is None or held.at + STEP_S > now:
                continue
            self._creep(train)
            self._step_to_target(train)
            held = self._momentum.get(train)
            if (
                held is not None
                and held.speed != held.asked
                and held.at + STEP_S <= now
            ):
                self._take_step(train, held.at + STEP_S)

    def _stop(self, train: str) -> None:
        """`0.0` to each of the train's addressed cars, at once, and the sign
        held against a reversing lever dropped with it: this app stopping a
        train, at its far sensor, a release or a removal, stops it as its
        throttle's own `0` does once reached (ADR-0088). A change of speed
        under way ends here, a braking included: the train's momentum goes
        first, so no step follows the `0.0` (rails49/.github#90). The moves
        held for a braking this ends are put back through the rules at the
        next `settle` (`_put_back`). The page shows the slider at
        0 after a release and a removal without sending it (#962), and keeps
        the person's speed after a stop at the far sensor (#1421)."""
        if self._braking(train):
            self._to_put_back.append(train)
        self._momentum.pop(train, None)
        self._count(train)
        self._heading.pop(train, None)
        for addr, _orientation in self._addressed(train):
            self._traction_write(addr, 0.0)

    def _give(self, block: str, crossing: _Crossing) -> None:
        """The train crossing into `block` given its speed limit where its
        front is (`_limit`), where its move gives a speed (`gives_speed`), with its
        crossing this app's to drive from here to the arrival, and its earlier
        crossings carried through (`_passed`). Not into a block with both
        sensors reading unknown
        (`_blind`): it stands, and is given the speed when one reports
        (`_settled`, #1151). Not to a train on `state/overdue`: a speed for
        it would be a retry, which ADR-0040 rejects (#1190).

        Not to a train standing for its far sensor: one that runs is written
        `0.0` at once (`_stop`), and it is given the speed when the sensor has
        read `clear` for the clear hold (`_stood_clear`,
        rails49/.github#88). A train is given its speed with that sensor's
        `occupied` count running like any other (`_read_crossing`).

        The limit is asked of the train's momentum the way the move runs it
        (`head_first`, `_ask`): it is reached in steps from the speed the train has, the
        first of them written here, and a train already running at it is
        written nothing. Each car's fraction is computed at each step, from
        the speed curves held when the speed was asked of a train standing or
        at a steady speed, so a curve row that came since the move was acted
        on holds from here, and one that comes during the change does not
        (`_ask`, rails49/.github#90).

        A speed other than `0.0` starts the arrival allowance again, in full,
        and a `_give` that asks none leaves the crossing untimed (#1190),
        bar one to a train standing for its far sensor, whose allowance runs
        on as it was."""
        crossing = replace(crossing, driving=True)
        if crossing.standing:
            self._crossing[block] = crossing
            self._passed(crossing.train, block)
            if self._running(crossing.train):
                self._stop(crossing.train)
            return
        timed = self._clock.now if self._gives(crossing) else None
        crossing = replace(crossing, timed=timed)
        self._crossing[block] = crossing
        self._passed(crossing.train, block)
        if crossing.train in self._overdue:
            return
        if self._blind(crossing):
            if self._running(crossing.train):
                self._stop(crossing.train)
            return
        if not crossing.gives_speed:
            return
        self._driven.add(crossing.train)
        limit = self._limit(crossing.train)
        self._ask(crossing.train, limit if crossing.head_first else -limit)

    def _timeable(self, crossing: _Crossing) -> bool:
        """Whether the arrival allowance may time this crossing (#1190): a
        move outstanding, `driving`, and whose train no throttle holds."""
        return (
            crossing.outstanding
            and crossing.driving
            and crossing.train not in self._taken
        )

    def _gives(self, crossing: _Crossing) -> bool:
        """Whether `_give` writes a speed other than `0.0` for this crossing,
        its standing for its far sensor aside: one that gives a speed, both sensors not
        unknown, and the train not overdue."""
        return (
            crossing.gives_speed
            and not self._blind(crossing)
            and crossing.train not in self._overdue
        )

    def _blind(self, crossing: _Crossing) -> bool:
        """Whether this app may not drive the train of this crossing, both
        sensors of the block reading unknown, so nothing there would end its
        move (#1151, #1169). One alone leaves an arrival to read. A train a
        throttle holds is the person's (ADR-0081)."""
        return (
            crossing.entry in self._unknown
            and crossing.far in self._unknown
            and crossing.outstanding
            and crossing.train not in self._taken
        )

    def _short_of(self, train: str) -> str | None:
        """The far sensor the train's front is short of: the end it leaves
        the block its front is in by. None where the front is past that
        sensor and short of the next block's entry sensor, and for a train
        this app holds no crossing for (#1659).

        The front is in the block of the last of the train's crossings whose
        entry sensor has reported `occupied` in order since its move was
        acted on (`entry_said`), or has had that level stand (`head_in`).
        With no such crossing it is in the block its first crossing leaves,
        where the train was placed or its last move ended.

        Where a move carries the train on out of that block, the far sensor
        is the one that move leaves by (`_Crossing.exit`), and the front is
        past it where that move says so (`_Crossing.left`). With no move out
        of the block, the far sensor is the end opposite the one the train
        came in by, and the front counts as short of it whatever that sensor
        has reported: the train stops there, and a speed given back to a train
        standing for it is that block's (`_stood_clear`)."""
        entered: _Crossing | None = None
        onward: _Crossing | None = None
        for crossing in self._crossing.values():
            if crossing.train != train:
                continue
            if crossing.entry_said or crossing.head_in:
                entered, onward = crossing, None
            elif onward is None:
                onward = crossing
        if onward is not None:
            return None if onward.left else onward.exit
        return entered.far if entered is not None else None

    def _limit(self, train: str) -> float:
        """The train's speed limit where its front is, in scale km/h
        (GLOSSARY.md, **Speed limit**, #1659).

        Short of the far sensor of the block its front is in (`_short_of`):
        that block's passing speed where the signal at that sensor shows
        `caution` or `clear`, and the block's stopping speed where it shows
        `stop`, `STOPPING_SPEED_KMH` where the block gives none. A block that
        gives no passing speed sets no limit. An end `state/aspects` does not
        name reads `stop`, which covers an end with no signal and the time
        before the first value (#1169). Past that sensor: the train's maximum
        speed. A train this app holds no crossing for stands in its block
        with no signal ahead showing `caution` or `clear`: that block's
        stopping speed (#1660). A train held in no block: its maximum speed.
        Every limit is held to the train's maximum speed (`_rates`,
        #1564), and a speed asked to its top speed (`_ask`)."""
        maximum = self._rates(train).maximum
        far = self._short_of(train)
        standing = self._position.get(train, "")
        if far is not None:
            block, aspect = block_of(far), self._aspects.get(far, Aspect.STOP)
        elif standing in self._layout.blocks and not any(
            crossing.train == train for crossing in self._crossing.values()
        ):
            block, aspect = standing, Aspect.STOP
        else:
            return maximum
        if aspect == Aspect.STOP:
            limit = self._layout.stopping_speed.get(block, STOPPING_SPEED_KMH)
        else:
            limit = self._layout.passing_speed.get(block, maximum)
        return min(limit, maximum)

    def _to_limit(self, train: str) -> None:
        """A train this app drives asked its speed limit where its front now
        is (`_limit`), up or down, from the speed it has (`_ask`, #1659).
        Called where the front reaches a sensor (`_entered`, `_left`,
        `_read_crossing`) and where `state/aspects` changes the limit
        (`_on_aspects`).

        Only a train with a move outstanding that this app drives and gives
        a speed, that no throttle holds, and whose momentum asks a speed
        other than 0 the way the move takes it. So a train that stands is
        written nothing here: a move starts it, and `_give` asks its limit
        then. Nor is a train a person left running
        back the other way, which is not heading for that sensor, and no
        sign changes here (ADR-0084). A train in a far stop that has reached
        the point where it slows to creep speed is asked that instead
        (`_creeping`, #1662).

        A train in a centered stop is asked its limit too after its arrival
        with the whole train in (`_stopping`), and one braking for its target
        is asked it once that stop has ended, the far signal having left
        `stop`: from the speed it has (#1663). One that has reached the point
        where it stops is asked 0 instead (`_asked_for_target`). A train
        braking for its target is otherwise written nothing here; the
        correction of its count at the entry sensor's `clear` asks it again
        (`_to_corrected_target`, #1688)."""
        flight = self._stopping(train)
        held = self._momentum.get(train)
        if flight is None or held is None or train in self._taken:
            return
        _block, crossing = flight
        if not crossing.driving or not crossing.gives_speed:
            return
        if held.braking is not None:
            if (
                held.braking != crossing.far
                or not crossing.centered
                or crossing.standing
                or self._to_target(train) is not None
            ):
                return
        elif not crossing.runs_its_way(held.asked):
            return
        limit, down = self._creeping(train, self._limit(train))
        limit, centering = self._asked_for_target(train, limit)
        if limit == 0.0:
            self._brake_for_target(train, centering)
            return
        self._ask(train, limit if crossing.head_first else -limit, down)

    def _held_kmh(self, train: str) -> float:
        """The magnitude of the speed held for the train, in scale km/h: the
        one last written under momentum, and 0 with no entry."""
        held = self._momentum.get(train)
        return abs(held.speed) if held is not None else 0.0

    def _count(self, train: str) -> None:
        """Each count of how far the train's front has run into its block
        brought up to now (`_Crossing.ran`, #1662): the speed held since the
        last time, in mm/s on the track at the installation's scale, times
        the seconds since, added, and the speed held from here noted. Called
        after each change of the speed held."""
        now = self._clock.now
        kmh_now = self._held_kmh(train)
        for block, crossing in list(self._crossing.items()):
            if crossing.train != train or crossing.ran is None:
                continue
            mm = crossing.ran.to(now, self._installation.scale)
            self._crossing[block] = replace(crossing, ran=_Run(mm, kmh_now, now))

    def _to_creep_point(self, train: str) -> float | None:
        """How far the train's front has left to run to the creep point, in
        mm on the track, where it is in a far stop, and None where it is not
        (#1662). The creep point is `CREEP_DISTANCE_MM` before the far
        sensor: the block's length less that past the entry sensor.

        A far stop is a train this app drives and gives a speed, that no
        throttle holds, whose move does not end in a centered stop
        (`_Crossing.centered`), with a count (`_Crossing.ran`), its front short of
        the far sensor of the block its move outstanding enters
        (`_short_of`), that sensor's signal showing `stop`, and its momentum
        asking a speed other than 0 the way the move takes it, not braking.
        So the far signal leaving `stop` and a move onward acted on end it."""
        flight = self._outstanding(train)
        held = self._momentum.get(train)
        if flight is None or held is None or train in self._taken:
            return None
        block, crossing = flight
        if (
            not crossing.driving
            or not crossing.gives_speed
            or crossing.standing
            or crossing.centered
            or crossing.ran is None
            or held.braking is not None
            or not crossing.runs_its_way(held.asked)
            or self._short_of(train) != crossing.far
            or self._aspects.get(crossing.far, Aspect.STOP) != Aspect.STOP
        ):
            return None
        ran = crossing.ran.to(self._clock.now, self._installation.scale)
        return self._layout.blocks[block] - CREEP_DISTANCE_MM - ran

    def _watched(self, train: str) -> bool:
        """Whether the train is in a far stop asked a speed above creep
        speed, or in a centered stop and not yet braking, so `_creep` and
        `_step_to_target` look at it each step whether its speed changes or not."""
        held = self._momentum.get(train)
        if held is None:
            return False
        if held.braking is None and self._to_target(train) is not None:
            return True
        return (
            abs(held.asked) > CREEP_SPEED_KMH
            and self._to_creep_point(train) is not None
        )

    def _creeping(self, train: str, speed: float) -> tuple[float, float | None]:
        """What the train is asked in place of `speed`, a magnitude in scale
        km/h, and the rate it slows at, in scale km/h per second, None for
        its deceleration (#1662). `speed` and None, bar a train in a far
        stop (`_to_creep_point`) that has reached the point where it slows to
        creep speed, `C`, `CREEP_SPEED_KMH`, by the creep point (`_slows`).
        There the train is asked the lower of `speed` and `C`, so the creep
        never raises a speed asked, and above `C` it slows at the rate
        `_slows` gives."""
        to_go = self._to_creep_point(train)
        if to_go is None:
            return speed, None
        down = self._slows(train, to_go, CREEP_SPEED_KMH)
        if down is None:
            return speed, None
        if abs(self._momentum[train].speed) <= CREEP_SPEED_KMH:
            down = None
        return min(speed, CREEP_SPEED_KMH), down

    def _creep(self, train: str) -> None:
        """A train in a far stop looked at once a step (`_step`): asked
        creep speed where it has reached the point to slow to it
        (`_creeping`, #1662). The rate it slows at is set once, where it is
        asked creep speed or, asked less already, where it reaches that
        point; past the creep point a train above creep speed slows at the
        final braking rate. A train running steady short of that point is
        looked at again a step later (`_Momentum.at`)."""
        to_go = self._to_creep_point(train)
        if to_go is None:
            return
        held = self._momentum[train]
        asked = abs(held.asked)
        speed, down = self._creeping(train, asked)
        if speed != asked:
            self._ask(train, speed if held.asked > 0.0 else -speed, down)
        elif down is not None and (held.down is None or to_go <= 0.0):
            self._momentum[train] = replace(held, down=down)
        held = self._momentum[train]
        if held.speed == held.asked:
            self._momentum[train] = replace(held, at=self._clock.now)

    def _stopping(self, train: str) -> tuple[str, _Crossing] | None:
        """The crossing this app drives the train to a stop in: its move
        outstanding (`_outstanding`), or where it has none, its last crossing
        where that move ended in a centered stop with the whole train in
        (`_Crossing.arrived_centered`, #1663). None otherwise."""
        found: tuple[str, _Crossing] | None = None
        for block, crossing in self._crossing.items():
            if crossing.train == train:
                found = (block, crossing)
        if found is None or not (found[1].outstanding or found[1].arrived_centered):
            return None
        return found

    def _to_target(self, train: str) -> float | None:
        """How far the train's front has left to run to its target, in mm
        on the track, where it is in a centered stop, and None where it is
        not (#1663). The target is `stop.target`: the front (block length +
        train length) ÷ 2 past the entry sensor, by the count
        (`_Crossing.ran`), less than 0 where the front is past it.

        A centered stop is a train this app drives and gives a speed, that no
        throttle holds, whose crossing (`_stopping`) is `centered`, with a
        count, not standing for its far sensor, that sensor's signal showing
        `stop`, and its momentum asking a speed other than 0 the way the move
        takes it or braking for its target (`_step_to_target`). So the far signal
        leaving `stop`, a move onward acted on and the far sensor's report
        end it."""
        flight = self._stopping(train)
        held = self._momentum.get(train)
        if flight is None or held is None or train in self._taken:
            return None
        block, crossing = flight
        if (
            not crossing.centered
            or not crossing.driving
            or not crossing.gives_speed
            or crossing.standing
            or crossing.ran is None
            or self._aspects.get(crossing.far, Aspect.STOP) != Aspect.STOP
        ):
            return None
        if held.braking is None:
            if not crossing.runs_its_way(held.asked):
                return None
        elif held.braking != crossing.far:
            return None
        ran = crossing.ran.to(self._clock.now, self._installation.scale)
        length = self._roster.trains[train].length
        return target(self._layout.blocks[block], length) - ran

    def _asked_for_target(self, train: str, speed: float) -> tuple[float, float | None]:
        """What the train is asked in place of `speed`, a magnitude in scale
        km/h, and the rate it slows at, in scale km/h per second, None for
        its deceleration (#1663). `speed` and None, bar a train in a centered
        stop (`_to_target`) that has reached the point where it stops at its
        target (`_slows`). There it is asked 0, at the rate `_slows` gives."""
        to_go = self._to_target(train)
        if to_go is None:
            return speed, None
        down = self._slows(train, to_go, 0.0)
        if down is None:
            return speed, None
        return 0.0, down

    def _slows(self, train: str, to_go: float, to: float) -> float | None:
        """The rate the train slows at, in scale km/h per second, where it
        has reached the point where it slows to `to`, in scale km/h, with
        `to_go` mm on the track to run; None short of that point
        (`_creeping`, `_asked_for_target`).

        That point is where the distance the train needs to slow from the
        speed last written to `to` at its deceleration (`stop.slowing`)
        reaches `to_go`, less the run of one step at the speed last written:
        the train is looked at once a step, and the next look would come too
        late. The rate is its deceleration, or the rate that just reaches
        `to` in `to_go` where that is higher (`stop.meeting`), never above
        `FINAL_BRAKING_KMH_S`, and that rate where `to_go` is not above 0."""
        scale = self._installation.scale
        running = mm_per_s(abs(self._momentum[train].speed), scale)
        aim = mm_per_s(to, scale)
        rates = self._rates(train)
        needs = slowing(running, aim, mm_per_s(rates.deceleration, scale))
        if needs < to_go - running * STEP_S:
            return None
        if to_go <= 0.0:
            return FINAL_BRAKING_KMH_S
        meets = kmh(meeting(running, aim, to_go), scale)
        return min(FINAL_BRAKING_KMH_S, max(rates.deceleration, meets))

    def _step_to_target(self, train: str) -> None:
        """A train in a centered stop looked at once a step (`_step`): where
        it has reached the point where it stops (`_asked_for_target`, #1663), it is
        asked 0 and brakes for its target, at a rate set here once
        (`_Momentum.braking`, the block's far sensor): a move back out by the
        end it came in at waits for its `0.0` (`_reverses`). A train running
        steady short of that point is looked at again a step later
        (`_Momentum.at`)."""
        held = self._momentum.get(train)
        if held is None or held.braking is not None or self._to_target(train) is None:
            return
        speed, down = self._asked_for_target(train, abs(held.asked))
        if speed == 0.0:
            self._brake_for_target(train, down)
            return
        if held.speed == held.asked:
            self._momentum[train] = replace(held, at=self._clock.now)

    def _brake_for_target(self, train: str, down: float | None) -> None:
        """The train in a centered stop asked 0 at `down` (`_ask`), and
        braking for its target: held as braking for the far sensor of its
        crossing (`_stopping`), so the step that writes its `0.0` puts back
        the moves held for it (`_take_step`)."""
        flight = self._stopping(train)
        if flight is None:
            return
        _block, crossing = flight
        self._ask(train, 0.0, down)
        held = self._momentum.get(train)
        if held is not None:
            self._momentum[train] = replace(held, braking=crossing.far)

    def _traction_rest(self) -> None:
        """Zero over every retained `wanted/traction` row the bus holds: the
        railroad at rest, which this app writes when it comes up and again
        when a cut is applied (ADR-0054, #435). At once: every change of
        speed under way ends, a braking included, and no step follows
        (rails49/.github#90). The moves held for a braking this ends are put
        back through the rules at the next `settle`, where dead rails keep
        them for `on` (`_put_back`, `_cross`).

        Every row and not the ones this app has commanded: a row a session
        that is gone left behind, or one a person's throttle wrote, is
        exactly the one nothing else can reach, and a translator standing
        down zeroes only the addresses it sent to itself. Whose the row is
        goes unasked either way — a cut takes the whole supply.

        `wanted/point` is left to replay on purpose. Traction has a resting
        value and a point has none — there is no neutral position to write
        into the row — so the retained belief about where the last session
        left the blades is the only answer short of throwing every point.
        """
        for topic in self._bus.last_values:
            split = split_device(topic)
            if split is not None and split[0] == WANTED_TRACTION:
                self._traction_write(split[1], 0.0)
        # Every train stopped, so no speed is changing and none is held to
        # the way it last ran (ADR-0088).
        self._to_put_back += [train for train in self._momentum if self._braking(train)]
        stopped = list(self._momentum)
        self._momentum.clear()
        for train in stopped:
            self._count(train)
        self._heading.clear()

    # -- who drives, and a person's throttle ---------------------------------

    def _drives(self, train: str) -> bool:
        """Whether a grant to this train is this app's to drive: in
        `automatic`, and no throttle holds it (ADR-0079)."""
        return self._driving == AUTOMATIC and train not in self._taken

    def _on_driving_wanted(self, topic: str, payload: Payload) -> None:
        """A person switched the railroad's driving mode (ADR-0079).

        Accepted at any power, and stated on `state/driving` before a wheel is
        written. The dispatcher routes the same in both, so the switch reaches
        only the trains with a move outstanding that no throttle holds.

        **To `manual`**, nothing is written. A train this app is driving
        finishes its move, the arrival at its far sensor stopping it, and
        its next grant is nobody's until a throttle takes it: stopping it
        between two blocks would strand it where no sensor says it stopped.

        **To `automatic`**, each of them is given its speed limit, as a train
        released standing in `automatic` is. Not over dead rails,
        where a move gives no speed (`_take_up`).
        """
        wanted = wanted_driving(payload)
        if wanted is None or wanted == self._driving:
            return
        self._driving = wanted
        self._bus.publish(DRIVING, {"driving": wanted})
        if wanted != AUTOMATIC:
            return
        for train in {crossing.train for crossing in self._crossing.values()}:
            if train not in self._taken and self._outstanding(train) is not None:
                self._take_up(train)

    def _on_settings_wanted(self, topic: str, payload: Payload) -> None:
        """A person set the settings from the Settings dialog (#1126,
        #1132): taken whatever track power and the run are doing, said at
        once on `state/settings` so every open page shows them, and each
        kept in its document — the gap with the railroad, the two silences and
        the arrival allowance with the installation (#1188). A field left out
        keeps its value. The gap is used from the next `align`, each silence
        from the next check of who has gone silent, and the confirm time and
        the clear hold from the next `settle()`. Nothing is rebuilt. A gesture the contract does not read, an unknown
        field or a value out of range, is dropped whole as any
        malformed gesture is (ADR-0034)."""
        wanted = wanted_settings(payload)
        if wanted is None:
            return
        self._settings, self._installation, changed = taken(
            self._settings, self._installation, wanted
        )
        self._bus.publish(SETTINGS, said(self._settings, self._installation))
        if self._keep is None:
            return
        for document in changed:
            self._keep(document)

    def _on_take_wanted(self, topic: str, payload: Payload) -> None:
        """A throttle took a train, or the train was released (ADR-0079).

        **At most one throttle holds a train.** A take of a train no throttle
        holds is applied, and one of a train another throttle holds is
        dropped to the trace: the second person asks the first. A take by the
        throttle already holding it changes nothing and counts as hearing
        from it.

        **A throttle holds one train** (ADR-0089). A take by a throttle
        already holding another train releases that train first, as `null`
        would (`_let_go`), then takes the new one: what the page sends when a
        panel switches trains. A take that is dropped releases nothing.

        **Taking writes nothing.** The train keeps whatever speed it had and
        the person's first movement of the lever changes it: writing zero
        would stop a running train the instant somebody selected it (#207).
        What changes is the far sensor's stop: its first `occupied` report
        writes the train `0.0` at once rather than at the arrival, and a train
        running there stands until the throttle sends `0` (`_stand`). A
        braking for the target of a centered stop under way when the take
        comes goes on to its `0.0`. A take is a new start from 0 on the page,
        so it ends that wait for the train it takes.

        `throttle: null` releases the train whoever holds it, which is the
        force release a panel makes (`_let_go`).

        A take of a train the roster lacks reads the roster again first
        (`_learn`), so a train made since the last build can be driven.

        A take that is applied takes the train off `state/overdue`: the person
        now drives it on, and the next lever frame is written (#1190).
        """
        wanted = wanted_take(payload)
        if wanted is None:
            return
        if wanted.throttle is None:
            self._let_go(wanted.train)
            return
        if wanted.train not in self._roster.trains:
            self._learn()
        holder = self._taken.get(wanted.train)
        if holder is not None and holder != wanted.throttle:
            _log.info(
                "take of %s by %s dropped, %s holds it",
                wanted.train,
                wanted.throttle,
                holder,
            )
            return
        self._heard[wanted.throttle] = self._clock.now
        if holder is not None:
            return
        for train, throttle in list(self._taken.items()):
            if throttle == wanted.throttle:
                self._let_go(train)
        self._taken[wanted.train] = wanted.throttle
        self._wait_for_zero.discard(wanted.train)
        self._overdue.pop(wanted.train, None)
        self._publish_taken()
        flight = self._outstanding(wanted.train)
        if flight is not None:
            block, crossing = flight
            self._crossing[block] = replace(crossing, driving=False)
            self._passed(wanted.train, block)
        self._publish_overdue()

    def _learn(self) -> None:
        """The trains the store's roster has and this app lacks, added with
        their cars, addresses and functions (ADR-0092, decision 2). A train it
        already has keeps its entry until the next build (ADR-0071). A store
        that does not answer adds nothing, and the placement or take is
        applied as it would have been."""
        if self._reread is None:
            return
        read = self._reread()
        if read is None:
            return
        trains = dict(self._roster.trains)
        for name, train in read.trains.items():
            trains.setdefault(name, train)
        self._roster = replace(self._roster, trains=trains)

    def _on_throttle_alive(self, topic: str, payload: Payload) -> None:
        """A throttle saying it is still there, once a second while it holds a
        train. What it buys is `throttle_silence_s` more before this app lets
        go of its trains."""
        throttle = alive_throttle(payload)
        if throttle is None or throttle not in self._taken.values():
            return
        self._heard[throttle] = self._clock.now

    def _let_go_of_silent(self) -> None:
        """Release every train of each throttle not heard for
        `throttle_silence_s`, as `take_wanted` with `null` would: a phone gone
        to sleep does not leave its train running at its last speed
        (ADR-0079)."""
        holding = set(self._taken.values())
        self._heard = {
            throttle: at for throttle, at in self._heard.items() if throttle in holding
        }
        silent = {
            throttle
            for throttle, at in self._heard.items()
            if self._clock.now - at >= self._installation.throttle_silence
        }
        for train, throttle in list(self._taken.items()):
            if throttle in silent:
                _log.info("%s released, %s went silent", train, throttle)
                self._let_go(train)

    def _let_go(self, train: str) -> None:
        """A train no throttle holds any longer, stated on `state/taken`
        before a wheel is written. A train no throttle held changes nothing
        and writes nothing.

        **In `manual`** it stops: `0.0` to each addressed car (ADR-0081,
        decision 5).

        **In `automatic`, mid-move over live rails**, `on` or `draining`, it
        keeps the speed the person left where that is at or below its speed
        limit, and nothing is written: a train a person was running slowly
        does not lurch to the limit (ADR-0081, decision 6). Above the limit
        it is brought down to it (`_to_limit`, #1659). The crossing becomes
        this app's, so the next limit asked of it is asked (`_to_limit`), its
        far sensor stops it, a switch to `manual` lets it finish, and an
        `on` after a cut gives it its limit (`_resume`). Bar a train
        **standing**, whose last speed written is `0.0` on every car or none
        at all, the zeros at startup and at a cut counting: it would hold its
        route and never reach its far sensor, so it is given its limit
        (ADR-0083, `_take_up`). A train is running here only where its
        momentum asks a speed other than 0: one whose lever was at `0` and
        which is still slowing is taken up as a standing train is, and
        reaches its limit from the speed it has, through `0.0` where the move
        runs it the other way (rails49/.github#90). And bar one in a block
        with both sensors reading unknown, which `_take_up` stops (#1151). A
        train left running has the arrival allowance from the release, and
        one given its limit from that speed (#1190). One standing for its far sensor is
        given no speed (`_give`), and one the person drove on from there and
        left running stands for it no longer: the arrival stops it. Once its
        move has ended it has none outstanding and is written `0.0`, as
        below.

        **In `automatic` otherwise**, with no move outstanding or over dead
        rails, `_take_up` writes `0.0`.

        In either mode its momentary functions that are on are written off
        (`_unhold`): nobody holds their buttons any more.
        """
        if self._taken.pop(train, None) is None:
            return
        self._wait_for_zero.discard(train)
        self._tuned.pop(train, None)
        self._publish_taken()
        self._unhold(train)
        if self._driving != AUTOMATIC:
            self._stop(train)
            return
        flight = self._outstanding(train)
        if (
            flight is not None
            and self._power != OFF
            and self._asked(train)
            and not self._blind(flight[1])
        ):
            block, crossing = flight
            self._crossing[block] = replace(
                crossing, driving=True, standing=False, timed=self._clock.now
            )
            if abs(self._momentum[train].asked) > self._limit(train):
                self._to_limit(train)
            return
        self._take_up(train)

    def _running(self, train: str) -> bool:
        """Whether the last speed written on any of the train's addressed
        cars is other than `0.0`, or the train's speed is changing under
        momentum: one written `0.0` on its way from one sign to the other
        runs, its next step going up the other way. A car never written is
        standing: nothing this app said has moved it."""
        return train in self._momentum or any(
            self._wrote.get(addr, 0.0) != 0.0
            for addr, _orientation in self._addressed(train)
        )

    def _braking(self, train: str) -> bool:
        """Whether the train brakes for the target of a centered stop
        (`_Momentum.braking`)."""
        held = self._momentum.get(train)
        return held is not None and held.braking is not None

    def _asked(self, train: str) -> bool:
        """Whether the train's momentum asks a speed other than 0: the speed
        it runs at or is on its way to. False for a train slowing to a
        lever's `0`, which `_running` still reads as running until its `0.0`
        is written (rails49/.github#90)."""
        held = self._momentum.get(train)
        return held is not None and held.asked != 0.0

    def _take_up(self, train: str) -> None:
        """This app taking up the driving of a train no throttle holds, in
        `automatic`: where its outstanding grant gives it a speed, it is
        given its speed limit (`_give`), and `0.0` where none does. Reached by a train released
        standing (`_let_go`) and by the railroad switched to `automatic`
        under a train nobody was driving.

        There is no grant to imply a speed in three cases and they all write
        `0.0`: no move of this train's is outstanding, one is but this app
        could not sign it, and the rails are dead. The last is the third
        command rule arriving here — a grant cannot be acted on over dead
        track at all, so it gives no speed, and a desired speed left standing
        on a row is a train that would start the moment the power came back.
        A drain is not dead: the supply is on, and the move runs to its
        sensor before the drain ends.

        A train with no addressed car has nothing written either way, which is
        `_addressed` and not a case here.
        """
        flight = self._outstanding(train)
        if flight is not None and self._power != OFF and flight[1].gives_speed:
            self._give(*flight)
            return
        self._stop(train)

    def _publish_taken(self) -> None:
        self._bus.publish(TAKEN, {"taken": dict(self._taken)})

    def _outstanding(self, train: str) -> tuple[str, _Crossing] | None:
        """The move this train has outstanding — the block it is crossing
        into and the record of it — or None where it has none.

        The **last** crossing of the train's and not the first: a crossing
        lives until its far sensor settles occupied, so a train granted Y to Z
        before that has two, and the one that is still going anywhere is the
        later. Once it has arrived the train has no move outstanding until its
        next grant, and until then a train may stand or run between its
        sensors with its crossing outstanding (#1169).
        """
        found: tuple[str, _Crossing] | None = None
        for block, crossing in self._crossing.items():
            if crossing.train == train:
                found = (block, crossing)
        if found is None or not found[1].outstanding:
            return None
        return found

    def _on_throttle_wanted(self, topic: str, payload: Payload) -> None:
        """A person turned a lever, which reaches a locomotive by the same road
        a grant does: one signed fraction per addressed car, composed the way a
        `move`'s is (#297).

        The lever is scale km/h signed for the **train** — positive is the way
        the train faces — and a train asked for more than its top speed runs
        at its top speed (`_top`, rails49/.github#90). So the lever's sign
        says nose-first outright, and the train's leading end, held when the
        frame arrives, turns it into head first or rear first (`_head_first`):
        a train led by its rear is written the reverse speed. The facing's
        block is not read. A person pushes forward and the train moves the
        way it faces, whichever way round the locomotives are wired and
        however many of them there are.

        **The lever's speed is reached under momentum** (`_ask`,
        rails49/.github#90): in steps from the speed the train has, the first
        written in this turn where no change was under way, and `0` like any
        other speed. A frame asking the speed the train already has writes
        nothing, a `0` to a standing train included.

        **A throttle drives the train it holds at any time,** granted move or
        not, in either driving mode (ADR-0081, decision 1). A person backs a
        train up a few centimetres at a platform with no request made. Leaving
        the block is the person's to avoid: nothing here stops a held train at
        its block's ends, and one that leaves is a reading no move explains,
        which is named for a person (#1154). The far sensor of a granted move
        still stops the train, with `0.0` at once on its first `occupied`
        report (`_stand`).

        Four things drop a gesture, and none of them is an error to answer:

        A frame that names **no throttle**, or a throttle that does **not
        hold** the train. The lever is that throttle's, in either driving
        mode, and nobody else's (ADR-0079).

        **Dead rails refuse a person's hand** as they refuse a grant
        (ADR-0041). Nothing is written rather than a zero: the row already
        holds whatever the last move left, and a gesture that could not be
        acted on has said nothing about it. A drain is not dead: the supply is
        on, and a person pulling back to stop is heard.

        A train with **no facing** is the `move`'s refusal, arriving here for
        the `move`'s reason: without it the lever's sign cannot be composed
        onto each car (#296). A train the facing row names with no leading
        end has no facing here (`_on_facing`). Which block the facing names
        is not asked, and `_faces` says why.

        A train that **stands nowhere**, never placed or taken off by
        `train_removed`: its decoder is in a hand, if anywhere. After a
        restart, a train the retained allocation names stands where it says
        (#960).

        **A lever reversing a running train stops it instead** (ADR-0084). A
        frame whose speed, head first positive, is opposite to the last
        nonzero speed written for the train — the lever's or a grant's —
        writes `0.0`
        to each car, and so does every later frame of that sign until the
        throttle sends `0`. That `0.0` is at once and ends the change of speed
        under way, and the speed held against the lever stays. A train
        slowing to a lever's `0` is held to the way it runs until the step
        that writes its `0.0`, so a frame of the other sign in that time is
        refused the same way. How hard a decoder reverses is its make and its
        momentum, which the roster does not record, and behind a long train
        cars leave the rails.

        **A train braking for the target of a centered stop is written
        nothing in the turn of a frame** (#1663): one a throttle took as this
        app braked it. Every nonzero frame is dropped until the step that
        writes its `0.0`, one of the other sign included. After a `0`, from
        the braking's next step the speed falls at the higher of the
        braking's rate and the train's deceleration (`_rates`): the train
        stops no later than the lever's `0` asks, and no later than the
        braking would have.

        **A train stopped running at its far sensor stands until its throttle
        sends `0`** (#1421). From the stop, every nonzero frame
        writes `0.0` to each car, at once, as a reversing lever does, and the
        `0` is applied as any `0` is. The frame after it drives the train
        either way. A take, a
        release, a placement, a removal and `state/power` reading `off` end
        the wait without a `0`: the page shows the slider at 0 after each and
        sends nothing. A train the far sensor found with its lever at `0`,
        standing or still slowing to it, is not held.

        **A train whose leading end changes under a running lever stands
        until its throttle sends `0`** (#1514). A Turn around or a Front at
        other end made on the panel changes the sign the lever's frames are
        written with, so the facing row that carries it stops the train and
        puts it in the same wait as the far sensor's (`_on_facing`). A train a
        refused reversal stopped, its lever not yet at `0`, is put in that wait
        too. The frame after the `0` drives the train either way, signed with
        the leading end held then.

        A nonzero speed written here leaves the train standing for its far
        sensor (`_Crossing.standing`): a further `occupied` report in the same
        count and the arrival stop it no second time.
        """
        turned = wanted_throttle(payload)
        if turned is None or turned.throttle is None:
            return
        train = turned.train
        if self._taken.get(train) != turned.throttle:
            return
        if self._power == OFF or train not in self._position:
            return
        if self._points(train) is None:
            return
        # Head first positive, read with the leading end held now (`_Momentum`).
        speed = turned.speed if self._head_first(train, True) else -turned.speed
        addressed = self._addressed(train)
        if self._braking(train):
            if speed == 0.0:
                self._momentum[train] = replace(self._momentum[train], zeroed=True)
            return
        if train in self._wait_for_zero:
            if speed != 0.0:
                self._momentum.pop(train, None)
                self._count(train)
                for addr, _orientation in addressed:
                    self._traction_write(addr, 0.0)
                return
            self._wait_for_zero.discard(train)
        heading = self._heading.get(train)
        if speed == 0.0:
            if train not in self._momentum:
                self._heading.pop(train, None)
        elif heading is not None and (speed > 0.0) != (heading > 0.0):
            self._momentum.pop(train, None)
            self._count(train)
            for addr, _orientation in addressed:
                self._traction_write(addr, 0.0)
            return
        if speed != 0.0 and addressed:
            self._driven.add(train)
        self._ask(train, speed)

    def _on_momentum_wanted(self, topic: str, payload: Payload) -> None:
        """A person tuned the acceleration, deceleration and full-power speed
        of the train their throttle holds, to feel the effect while driving
        (#1566, #1577). The three replace the train's locomotives' (`_rates`)
        from the next step, of a change of speed under way included, and a
        `0` during a braking for a target reads the tuned deceleration. A
        release by anybody ends them (`_let_go`), and so does a build, which
        starts with none: they are never saved.

        A frame that cannot be read, a rate or a full-power speed that is
        not above 0 and at most `SPEED_MAX_KMH`, and a throttle that does not
        hold the train are dropped, as `_on_throttle_wanted` drops them."""
        tuning = wanted_momentum(payload)
        if tuning is None or self._taken.get(tuning.train) != tuning.throttle:
            return
        self._tuned[tuning.train] = tuning

    # -- a train's functions ------------------------------------------------

    def _on_function_wanted(self, topic: str, payload: Payload) -> None:
        """A person switched one of the train's functions, by the name the
        catalogue gives it (#849).

        The press is the holding throttle's and nobody else's, as the lever
        is (ADR-0079): a frame from another throttle, or naming none, is
        dropped. It is accepted at any power and in either driving mode — a
        light is not a wheel, and the row waits for the supply as any desired
        row does (ADR-0054).

        **Every addressed car declaring the name** is written, each on its
        first number for it, in the train's order: `Train.functions` lists a
        name once, and a press reaches each decoder that has it (#1097). Which
        way the train runs is not asked. A train the roster does not name, or
        a name no addressed car of it declares other than as `off`, is
        dropped with a log line: the throttle showed a button the roster
        cannot back.

        Besides the build writing each `off` function off (`_keep_off`),
        nothing else writes a function row, with one exception: a train let
        go of has its momentary functions that are on written off
        (`_unhold`). Latching functions, `train_removed`, a cut and a restart
        leave the rows as they are.
        """
        switched = wanted_function(payload)
        if switched is None or self._taken.get(switched.train) != switched.throttle:
            return
        reached = self._reaches(switched.train, switched.function)
        if not reached:
            _log.info(
                "%s of %s dropped, no addressed car declares it",
                switched.function,
                switched.train,
            )
            return
        for addr, number in reached:
            self._bus.publish(
                device_topic(WANTED_FUNCTION, addr, number),
                {"addr": addr, "function": number, "value": switched.on},
            )
            self._function_known(addr, number, switched.on)

    def _unhold(self, train: str) -> None:
        """Each momentary function of a train just let go of that
        `state/functions` says is on, written off on each row a press of its
        name writes that is on (#998).

        A momentary function is on only while a person holds its button, and
        once the train is let go nobody does: the off its throttle sends
        later is dropped as not the holder's, and on the real locomotive the
        horn would keep sounding. A latching function is left as the person
        left it — a light is nobody's to put out."""
        made_up = self._roster.trains.get(train)
        for function in made_up.functions if made_up is not None else ():
            if function.mode != MOMENTARY:
                continue
            for addr, number in self._reaches(train, function.name):
                if not self._lit.get((addr, number), False):
                    continue
                self._bus.publish(
                    device_topic(WANTED_FUNCTION, addr, number),
                    {"addr": addr, "function": number, "value": False},
                )
                self._function_known(addr, number, False)

    def _keep_off(self) -> None:
        """Each function a car of the roster with an address marks `off`,
        written off on every number it is `off` on, the car in a train or
        not, sorted by address and then number (rails49/.github#116).

        A decoder that remembers a shunting or momentum key as on is put
        right, and the key is control's to keep off: no press reaches it
        (`_reaches`). Held off without saying `state/functions` again, which
        never carries an `off` function, so the row read back changes
        nothing."""
        cars = [*self._roster.cars.values()]
        for made_up in self._roster.trains.values():
            cars.extend(coupled.car for coupled in made_up.cars)
        kept = {
            (car.addr, number)
            for car in cars
            if car.addr is not None
            for number, function in car.functions.items()
            if function.mode == KEPT_OFF
        }
        for addr, number in sorted(kept):
            self._bus.publish(
                device_topic(WANTED_FUNCTION, addr, number),
                {"addr": addr, "function": number, "value": False},
            )
            self._lit[(addr, number)] = False

    def _on_function_row(self, topic: str, payload: Payload) -> None:
        """A `wanted/function` row: this app's own write coming back, or one
        a bus that outlived it hands over at start. Read rather than trusted
        — a row that cannot be read is skipped — and stamp-guarded as every
        state row this app reads is (#240), so a light a decoder still has on
        shows on after a restart."""
        split = split_device(topic)
        if split is None or split[0] != WANTED_FUNCTION:
            return
        levels = split[1].split("/")
        value = desired_function(payload)
        if len(levels) != 2 or value is None:
            return
        if not self._ordering.accepts(topic, payload):
            return
        self._function_known(levels[0], levels[1], value)

    def _on_curve(self, topic: str, payload: Payload) -> None:
        """A locomotive's speed curve, `curves`' row for one address, held for
        that address until the next one. It writes nothing: it takes effect
        on a train at the next speed asked of it, never at a step of a change
        or of a braking under way (`_ask`). A row that cannot be
        read, or whose `addr` is not the topic's address, is dropped and the
        curve held stands. Stamp-guarded as every state row this app reads is
        (#240, rails49/.github#90)."""
        split = split_addressed(topic)
        curve = speed_curve(payload)
        if split is None or curve is None or curve.addr != split[1]:
            return
        if not self._ordering.accepts(topic, payload):
            return
        self._curves[curve.addr] = curve

    def _function_known(self, addr: str, number: str, value: bool) -> None:
        """A row's bit held, and `state/functions` said again where it moved."""
        if self._lit.get((addr, number)) == value:
            return
        self._lit[(addr, number)] = value
        self._bus.publish(FUNCTIONS, {"functions": self._functions()})

    def _reaches(self, train: str, name: str) -> list[tuple[str, str]]:
        """The address and function number of each row a press of `name` on
        `train` writes: every car in the train's order that has an address
        and declares the name, on the first number it declares it on. A
        function that is `off` is skipped, so a car declaring the name only
        as `off` is not reached (rails49/.github#116). Empty for a train the
        roster does not name and a name no addressed car declares."""
        made_up = self._roster.trains.get(train)
        reached: list[tuple[str, str]] = []
        for coupled in made_up.cars if made_up is not None else ():
            if coupled.car.addr is None:
                continue
            for number, function in coupled.car.functions.items():
                if function.name == name and function.mode != KEPT_OFF:
                    reached.append((coupled.car.addr, number))
                    break
        return reached

    def _functions(self) -> dict[str, dict[str, bool]]:
        """Which of each train's functions are on, by name: on where any row
        a press of that name writes is on. A train or name with no row known
        is absent, which reads off."""
        stated: dict[str, dict[str, bool]] = {}
        for train, made_up in self._roster.trains.items():
            for function in made_up.functions:
                known = [
                    self._lit[reached]
                    for reached in self._reaches(train, function.name)
                    if reached in self._lit
                ]
                if known:
                    stated.setdefault(train, {})[function.name] = any(known)
        return stated

    # -- a CV request -------------------------------------------------------

    def _on_cv_wanted(self, topic: str, payload: Payload) -> None:
        """A page asking to read or write one CV (rails49/.github#116).

        A request this app can read goes out on `cv_asked` with the fields
        the contract names and no other, for a translator to serve, or is
        answered `failed` on `cv_answered` here (`_cv_refused`). A request it
        cannot read is answered `failed` with no `cv` where its `id` reads,
        and dropped where it does not: an answer goes to an id (ADR-0034).
        Nothing about a request is held, so the same request published twice
        is passed on twice."""
        request = cv_request(payload)
        if request is None:
            rid = readable_id(payload)
            if rid is not None:
                answer = CvAnswer(rid, None, failed=CV_UNREADABLE)
                self._bus.publish(CV_ANSWERED, said_answer(answer))
            return
        refused = self._cv_refused(request)
        if refused is None:
            self._bus.publish(CV_ASKED, said_request(request))
        else:
            answer = CvAnswer(request.id, request.cv, failed=refused)
            self._bus.publish(CV_ANSWERED, said_answer(answer))

    def _cv_refused(self, request: CvRequest) -> str | None:
        """Why `request`, a read or write of one CV on the main or on the
        programming track, is answered `failed` rather than passed on, or
        None where it is passed on. The first that applies, what is wrong
        with the request itself before the state of the railroad:

        1. On the programming track, an address: the request reaches
           whichever decoder stands there, and names none. A request there is
           otherwise passed on at any power and whatever runs, since the
           programming track is not the main.
        2. On the main, a read: an answer from the main has no way back to
           the asker.
        3. On the main, no address: a write would reach no decoder.
        4. `state/power` not `on`, `draining` included: the write would be
           lost.
        5. The last speed written on the address not `0.0`: the write could
           change the locomotive's speed under it. An address with no speed
           written stands."""
        if request.track == PROGRAMMING and request.addr is not None:
            return CV_ADDRESS_ON_PROGRAMMING
        if request.track != MAIN:
            return None
        if request.value is None:
            return CV_READ_ON_MAIN
        if request.addr is None:
            return CV_NO_ADDRESS
        if self._power != ON:
            return CV_POWER_NOT_ON
        if self._wrote.get(request.addr, 0.0) != 0.0:
            return CV_RUNNING
        return None

    # -- where the trains stand ---------------------------------------------

    def _on_placed(self, topic: str, payload: Payload) -> None:
        """A hand lifted a train and put it somewhere else (#152), and the
        dispatcher accepted it. The one thing besides a `move` that moves a
        train, and what it changes is which move this app will act on next.

        The dispatcher cancels every request of the train's before it accepts
        a placement, so any move of the train's this app holds is one nobody
        granted any more, and it is forgotten as a removal forgets it (#1061).
        Kept, the crossing would be driven when the railroad next switches to
        `automatic` or a throttle lets the train go, from a block it no longer
        stands in and over a route nobody holds. A running train no throttle
        holds is told `0.0`: with no move outstanding it stands, in `manual`
        (ADR-0079) as in `automatic` (ADR-0081, decision 6), and a decoder
        lifted running keeps its last speed. A train a throttle holds keeps
        the person's.

        A `train_placed` never carries a null block — a train taken off the
        layout is `train_removed`, which names the train alone (ADR-0039) —
        so one that does is read the way an unreadable frame is.

        A placement of a train the roster lacks reads the roster again first
        (`_learn`): the accept is the first this app hears of a train made
        since the last build, and in `automatic` no take follows to read it.
        """
        placed = placement(payload)
        if placed is None or placed.block is None:
            return
        if placed.train not in self._roster.trains:
            self._learn()
        self._position[placed.train] = placed.block
        self._wait_for_zero.discard(placed.train)
        self._forget(placed.train)
        if placed.train not in self._taken and self._running(placed.train):
            self._stop(placed.train)
        self._publish_overdue()

    def _on_removed(self, topic: str, payload: Payload) -> None:
        """A hand lifted a train off the layout: it stands nowhere, so it
        stands at no transit's near end and no `move` naming it is acted on.

        It may come off running — a person lifts a train in any run state
        (ADR-0069) — and a decoder in a hand still holds the last speed it was
        told, so it would run the moment it is set down anywhere. Each
        addressed car is told `0.0`, manual or not and **whatever the power**:
        dead rails refuse a speed, not a stop, and a row left standing over
        them is a train that starts when the power comes back.

        Any move of the train's in flight is forgotten with it. The readings
        that crossing was waiting on are now about whatever the detectors see,
        which is not this train, so its arrival writes no speed for it and its
        tail releases nothing: the block behind reads clear on its own
        detectors, as any block does.
        """
        train = named_train(payload)
        if train is None:
            return
        self._position.pop(train, None)
        self._wait_for_zero.discard(train)
        self._forget(train)
        self._stop(train)
        self._publish_overdue()

    def _forget(self, train: str) -> None:
        """Every move of the train's this app holds dropped: its crossings, and
        the moves waiting on an `align`, a facing, the power or an arrival.
        With them goes what a `withdraw_wanted` is judged on and any ask kept
        for the arrival, unanswered: a train set down by hand starts a fresh
        account (#1068, #1176). The train leaves `state/overdue`, and the
        arrival allowance goes with its crossings (#1190)."""
        self._driven.discard(train)
        self._overdue.pop(train, None)
        self._withdrawing.pop(train, None)
        self._unwanted = {
            transit: wanted
            for transit, wanted in self._unwanted.items()
            if wanted.train != train
        }
        self._crossing = {
            block: crossing
            for block, crossing in self._crossing.items()
            if crossing.train != train
        }
        for waiting in (self._held, self._unfaced, self._kept, self._reversing):
            for transit in [t for t, c in waiting.items() if c.train == train]:
                del waiting[transit]

    # -- which way each train points ----------------------------------------

    def _on_facing(self, topic: str, payload: Payload) -> None:
        """Which way each train points, as the scheduler holds it: the run
        each would make across its block (ADR-0019).

        Read here because the sign of a speed cannot be composed without it
        and there is nowhere else it lives — `train_placed` carries a train
        and a block, and nothing under the interface knows which way round a
        train stands (ADR-0045). It is a **retained** state topic, so the last
        value is there to be handed over on subscribing even with the
        scheduler down, and stamp-guarded like every other state topic this
        app takes (#240).

        The value is the whole map and is adopted as one, the leading end of
        each train beside its facing (`kept_leading`): a state topic's last
        value is what facing *is*, so a train missing from a value that reads,
        or named with no leading end, has no facing here and its next move is
        held, which is the safe direction. A value that cannot be read at all
        is no value: the map already held stands, since forgetting every
        train's facing on one bad
        frame would stop the railroad on a payload.

        **A leading end changed under a running lever** (#1514). Where the
        value gives a train another leading end than the one held, and a
        throttle holds the train with a speed other than 0 asked of it, each
        addressed car is written `0.0` in this turn and the change of speed
        under way ends (`_stop`). The train then waits for its throttle's `0`
        as one stopped at its far sensor does (`_on_throttle_wanted`, #1421).
        A train its lever's reversal stopped (ADR-0084), its lever not yet
        sent `0`, is written nothing and waits for that `0` the same way: the
        other sign the row gives its lever does not drive it.
        Nothing is written for a train whose lever is at `0`, standing or
        slowing to it, for one no throttle holds, or for one that runs under
        a move this app drives: a move is signed once, and the scheduler's turn
        at a grant changes the facing and the leading end together. A value
        that changes a train's facing and not its leading end writes nothing,
        and a train the value stops naming is not judged by this rule.
        """
        if not self._ordering.accepts(topic, payload):
            return
        held = kept_facing(payload)
        leading = kept_leading(payload)
        if held is None or leading is None:
            return
        changed = [
            train
            for train, end in leading.items()
            if self._leading.get(train, end) != end
        ]
        self._facing = held
        self._leading = leading
        for train in changed:
            if train not in self._taken:
                continue
            if self._asked(train):
                self._wait_for_zero.add(train)
                self._stop(train)
            elif train in self._heading and train not in self._momentum:
                self._wait_for_zero.add(train)  # a lever refused as a reversal
        # Every move held for a facing meets every rule again, this value
        # included: one whose train was taken off or placed elsewhere
        # meanwhile fails the near-end check and is dropped, and one this
        # value still does not sign is held again (ADR-0095).
        waiting, self._unfaced = self._unfaced, {}
        for commanded in waiting.values():
            self._cross(commanded)

    # -- the signals --------------------------------------------------------

    def _on_aspects(self, topic: str, payload: Payload) -> None:
        """Every signalled end, restated as what the signal standing there is
        to show.

        The lookup is here and not in the dispatcher because `state/aspects`
        is read by the panel and by a person driving by eye, and neither wants
        an address (#203). An end no signal stands at is skipped: an end
        nothing ever leaves carries none, a signal that could only show `stop`
        being furniture.

        There is no seeding rule for startup and none is needed — the
        dispatcher's value names every signalled end, and a held run puts them
        all to `stop`, so the retained value this app is handed on subscribing
        is the seed. Two ends sharing one address are two writes to one topic
        and the last stands, which is the wiring saying that two signals show
        one aspect together.

        The value is kept for the speed limit (`_limit`, #1169). A train
        running short of its far sensor whose limit the value changes, or
        whose far signal the value takes to or from `stop`, is asked its
        limit from the speed it has: the passing speed where its far signal
        has left `stop`, the stopping speed where it has gone to `stop`
        (`_to_limit`, #1659). So a train creeping or braking for its target
        leaves that for a passing speed equal to the stopping speed.
        """
        if not self._ordering.accepts(topic, payload):
            return
        shown = shown_aspects(payload)
        if shown is None:
            return

        def ahead(train: str) -> tuple[float, bool]:
            far = self._short_of(train)
            stop = (
                far is not None and self._aspects.get(far, Aspect.STOP) == Aspect.STOP
            )
            return self._limit(train), stop

        before = {
            crossing.train: ahead(crossing.train)
            for crossing in self._crossing.values()
        }
        self._aspects = shown
        for train, was in before.items():
            if ahead(train) != was:
                self._to_limit(train)
        for end, aspect in shown.items():
            addr = self._layout.signal_at.get(end)
            if addr is None:
                continue
            self._bus.publish(
                device_topic(WANTED_SIGNAL, addr), {"addr": addr, "aspect": aspect}
            )

    # -- the power ----------------------------------------------------------

    def _on_moving(self, topic: str, payload: Payload) -> None:
        """Whether the dispatcher says a train is moving: some train crossing
        (GLOSSARY.md, **Moving**).

        The one thing this app reads it for is the end of a drain: the supply
        goes the first moment it reads false, and not before, because a cut
        under a train in motion strands it where no sensor will ever say it
        stopped (ADR-0062, ADR-0078). Nothing else here branches on it — a
        `move` is acted on because it was granted.

        It is a **retained** state topic, so the last value is handed over on
        subscribing even with the dispatcher down, and stamp-guarded like
        every other state topic this app takes (#240): two values delivered
        backwards would end a drain on stale evidence. A value that cannot be
        read reads as a train moving, and so does no value at all, which
        leaves a drain running until a person presses `off`.
        """
        word = self._track_power.moving(topic, payload)
        if word is not None:
            self._apply(word)

    def _on_power_wanted(self, topic: str, payload: Payload) -> None:
        """A person asked the railroad for power, a drain, or the supply
        removed at once (ADR-0078), or the dispatcher asked for a drain on a
        fault. `lib.power.TrackPower` decides what is applied, the same rule
        the simulator keeps.

        A press that cannot be read is dropped rather than taken for `off`,
        which is the other direction from the reading of the same axis: `off`
        is a word this app writes only when it was told to, or at the end of a
        drain it was told to make. A `draining` from anything but `on` is
        dropped with it, to the trace with the reason (ADR-0034): there is
        nothing running to drain, and a drain from `off` would be one that
        turned the supply back on.
        """
        word = self._track_power.answer(payload, self._folded())
        if word is not None:
            self._apply(word)

    def _apply(self, word: str) -> None:
        """The word the rule settled on, applied to the device vocabulary.

        **`off` leaves the railroad at rest**, the traction rows zeroed the
        way they are at startup (#435, ADR-0054), whether it is a person's
        emergency stop or the end of a drain. "The railroad comes up at rest"
        is a promise about a **power off** and the `on` after it as well as
        about a process start: an arrival zeroes the row of a train this app
        drives and nothing zeroes the row of one a person holds in a
        throttle, so a cut would otherwise leave a speed standing and the
        next `on` would bring current back over it. The zeros go out
        **before** the word, and the order is load-bearing: a translator
        acts on desired rows as they arrive, so the last thing the station is
        told before the supply goes is a stop.

        **`draining` writes nothing to the hardware.** The supply stays on
        and only `state/power` moves: the dispatcher grants nothing new, and
        each moving train stops at the end of the move it was granted.

        **`on` resumes** what a cut left between blocks (`_resume`).

        The arrival allowance follows `state/power` and not the word: `off`
        stops every crossing's, and the row reading `on` starts it again on
        each crossing this app drives, so time with no supply does not count
        (`_time_from_power`, #1190).
        """
        if word == OFF:
            self._traction_rest()
        if word != DRAINING:
            self._bus.publish(WANTED_TRACK, {"power": word})
        self._publish_power()
        if word == ON:
            self._resume()

    def _resume(self) -> None:
        """Every train with a move outstanding that this app drives — no
        throttle holds it, in `automatic` — given its speed limit,
        so a train a cut left between blocks carries on to its
        sensor (ADR-0078, decision 6).

        Written on the press and not when the hardware reports the supply
        back: a translator holds the row and sends it once the rails are
        live, and a press that waited for the report would leave the train
        standing on a live railroad with its move outstanding. In `manual`
        nothing is written, the trains that carry on being the ones a
        throttle holds, whose speed the person sets (#825). A train still
        running at its limit when `on` ends a drain is written
        nothing (`_ask`).
        """
        if self._driving != AUTOMATIC:
            return
        for train in {crossing.train for crossing in self._crossing.values()}:
            flight = self._outstanding(train)
            if train in self._taken or flight is None or not flight[1].gives_speed:
                continue
            self._give(*flight)

    def _on_device(self, topic: str, payload: Payload) -> None:
        """What the hardware reports about itself. Three of the four rows are
        read: the supply, each publisher's link to the hardware it drives,
        and where each point lies, which a `move` over a reported point waits
        for and a wrong report stops a train on (`_on_point`, ADR-0097).
        Nothing here publishes a `device/point`.

        One passes by unread rather than being taken for something else. A
        `device/refused` is the publisher's report that the
        hardware refused a command or could not parse it, keyed by whatever
        that publisher calls itself: it is for a UI, for a person to read, and
        nothing here branches on it — a refusal that is published happened,
        and one that is not published is no evidence that none occurred
        (ADR-0063). The row and the address come from the **topic**, which is
        where a device topic states them; the payload repeats the address so a
        trace line reads on its own, and a repetition is not a second
        authority.

        Every row is stamp-guarded for one reason (#240): two values of one
        topic delivered backwards would leave the older standing, which on a
        link row is a publisher reading up after it said it is down.
        """
        split = split_device(topic)
        if split is None:
            return
        row, address = split
        if row == DEVICE_POINT:
            if not self._ordering.accepts(topic, payload):
                return
            self._on_point(address, payload)
            return
        if row == DEVICE_TRACK:
            if not self._ordering.accepts(topic, payload):
                return
            self._track = supply(payload)
        elif row == DEVICE_LINK:
            if not self._ordering.accepts(topic, payload):
                return
            self._links[address] = link_up(payload)
        else:
            return
        self._publish_power()

    # -- the sensors ----------------------------------------------------------

    def _on_sensor(self, _topic: str, payload: Payload) -> None:
        """A report on a sensor. An event, so no stamp to guard (BUS.md, rule
        2), and the next report re-asserts the level within a second anyway.
        A report naming no sensor is about nothing and is dropped."""
        end = reported_sensor(payload)
        if end is not None:
            self._on_reading(end, payload)

    def _on_reading(self, end: str, payload: Payload) -> None:
        """One detector's level at one block end, held rather than acted on.

        Presence is a level, so what arrives here is what the end reads *now*
        and never an edge. A reading that re-asserts the level already held is
        an at-least-once repeat and a no-op, which is the whole of what
        delivery needs — no counter and no dedup (#243). A reading that
        differs starts a count from this report: an `occupied` is acted on
        once it has stood for the confirm time and a `clear` once it has stood
        for the clear hold (`settle`). A report of the other level starts the
        count again, and one of the level already held cancels it: the flip is
        never seen upstream. A further report of the level counting changes
        nothing. Bar a sensor on the list: a level equal to the one held
        counts like a new one, since standing is what takes it off the list
        (#1151). And bar the far sensor a train stands for: its `clear` starts
        the clear count though `clear` is the level held, a further `occupied`
        starts the confirm time again, and the `clear` that stands gives a
        train this app drives its speed back (`_stood_clear`).

        An `occupied` report out of the order a move's sensors are reached in
        is not the train (`_in_order`, #1492): it starts the count like any
        other, and it is not kept as the entry or far sensor's report, times
        no pass and stops nothing.

        `unknown` is **no information** about that end's level. It is not a
        level, it neither restarts a count nor ends one, and it
        does not discard the level held: the end goes on reading whatever it
        last actually said. What it does is list the sensor once it has stood
        for the confirm time, a level within that time cancelling it (#1151).
        The `reason` is logged once per transition into `unknown`, for a person
        — the detector knows why it cannot say, and nothing in the system
        branches on it (BUS.md, *what the hardware reports back*).

        Any report at all, `unknown` or a level, restarts the sensor's silence,
        by this app's clock at receipt.

        An `occupied` report for the entry sensor of a crossing is kept on it
        at once, whatever the count does afterwards, and asks the train its
        speed limit in that block (`_entered`). One leaving a block by the
        sensor a crossing's move leaves it by asks the train its maximum
        speed (`_left`). One for the far sensor of a crossing is
        kept on it too (`_far_reported`). One whose count runs, for the far
        sensor of a crossing whose train a throttle holds, stops the train in
        this turn (`_stand`). For a train this app drives it writes nothing:
        the arrival, when it has stood, stops the train (`_read_crossing`).
        A `clear` report that starts a clear hold for the entry sensor of a
        crossing whose move ends in a centered stop keeps the count on the
        crossing where the sensor read `occupied` until then, and drops it
        otherwise (`_keep_ran_at_clear`, #1688).

        The address is the block end the detector watches, the report's
        `addr`, and a reading for an end no block here has is never listed: it
        goes out on its row, and the dispatcher already names a reading it
        cannot explain (#1154).
        """
        level = detected(payload)
        said, self._said[end] = self._said.get(end), level
        now = self._clock.now
        on_drawing = end in self._sensors
        if on_drawing:
            self._last_report[end] = now
        if level == UNKNOWN:
            if on_drawing and end not in self._going_unknown:
                self._going_unknown[end] = _Count(
                    UNKNOWN, now, reported_reason(payload) or NO_REASON_GIVEN
                )
            if said != UNKNOWN:
                _log.info(
                    "detector at %s says unknown: %s",
                    end,
                    reported_reason(payload) or NO_REASON_GIVEN,
                )
            return
        self._going_unknown.pop(end, None)
        in_order = level == OCCUPIED and self._in_order(end)
        if in_order:
            self._entered(end)
            self._far_reported(end)
            self._timed(end)
            self._left(end)
        if (
            level == self._level.get(end)
            and end not in self._unknown
            and not self._stands_at(end)
        ):
            self._counts.pop(end, None)
            return
        count = self._counts.get(end)
        if count is None or count.level != level:
            self._counts[end] = _Count(level, now)
            if level == CLEAR:
                self._keep_ran_at_clear(end, said == OCCUPIED)
        if in_order:
            self._stand(end)

    def _keep_ran_at_clear(self, end: str, tail: bool) -> None:
        """A `clear` report from `end` that starts a clear hold, where `end`
        is the entry sensor of a crossing whose move ends in a centered stop
        and has a count (`_Crossing.ran_at_clear`, #1688). Where `tail`, the
        sensor having read `occupied` until this report, the count at this
        report is kept on the crossing; otherwise what was kept is dropped."""
        block = block_of(end)
        crossing = self._crossing.get(block)
        if (
            crossing is None
            or end != crossing.entry
            or not crossing.centered
            or crossing.ran is None
        ):
            return
        ran = crossing.ran.to(self._clock.now, self._installation.scale)
        self._crossing[block] = replace(crossing, ran_at_clear=ran if tail else None)

    def _stand(self, end: str) -> None:
        """An `occupied` report in order from `end` whose count runs, where it
        is the far sensor of an outstanding crossing whose train a throttle
        holds: the train is written `0.0` at once (`_stop`), a braking under
        way included, and stands (`_Crossing.standing`). A report after a
        `clear` that stood finds the train standing no longer and stops it
        again. A train whose lever asked a speed also stands until its
        throttle sends `0` (`_on_throttle_wanted`, #1421); one slowing to its
        lever's `0` waits for none (`_asked`). A train that stands already,
        which a train its throttle drove on still does, is written nothing.

        The far sensor of a move that arrived in a centered stop with the
        whole train in does the same to a held train its throttle drives on
        (#1663). A train this app drives, or nobody drives, is written
        nothing here: the far sensor stops one this app drives at the arrival
        (`_arrival`)."""
        block = block_of(end)
        crossing = self._crossing.get(block)
        if (
            crossing is None
            or end != crossing.far
            or crossing.standing
            or not (crossing.outstanding or crossing.arrived_centered)
            or crossing.train not in self._taken
        ):
            return
        if self._asked(crossing.train):
            self._wait_for_zero.add(crossing.train)
        self._stop(crossing.train)
        self._crossing[block] = replace(crossing, standing=True)

    def _stands_at(self, end: str) -> bool:
        """Whether `end` is the far sensor of a crossing whose train stands
        for it."""
        crossing = self._crossing.get(block_of(end))
        return crossing is not None and crossing.standing and crossing.far == end

    def _stood_clear(self, end: str) -> None:
        """A `clear` from `end` that has stood for the clear hold, where a
        train stands for it (`_blocked`, `_stand`): it stands no longer and is
        given its speed as a train taken up mid-move is (`_carry_on`), from
        the one it has (`_ask`). A train a throttle holds is given nothing:
        the person drives on, after a `0` where the train was running. The
        move stays outstanding: its arrival is the next `occupied` from `end`
        that stands (#1492)."""
        if not self._stands_at(end):
            return
        block = block_of(end)
        crossing = replace(self._crossing[block], standing=False)
        self._crossing[block] = crossing
        self._carry_on(block, crossing)

    def _follow(
        self, block: str, crossing: _Crossing, end: str, occupied: bool
    ) -> tuple[_Crossing, Facts]:
        """What `end` reading `occupied` or clear says of the crossing into
        `block`, by the shared reading function, in the order the train
        reaches the move's sensors (`follow`, #1492)."""
        return follow(
            crossing,
            exit=None,
            entry=crossing.entry,
            far=crossing.far,
            sensor=end,
            occupied=occupied,
            short_of_exit=self._short_of_exit(block, crossing),
            entry_unknown=crossing.entry in self._unknown,
        )

    def _short_of_exit(self, block: str, crossing: _Crossing) -> bool:
        """Whether the head of the train crossing into `block` is known to be
        short of the sensor it leaves its block by (#1492). It is where this
        app still holds the crossing that brought the train into that block,
        the move into `block` leaves by that crossing's far sensor, and that
        sensor has had no `occupied` report in order since this app acted on
        that crossing, did not read `occupied` as the head came in
        (`far_said`), and is not unknown. A train placed in its block, and
        one whose far sensor has read, is not known to be short: its crossing
        is gone. One that stopped in a centered stop is: its crossing stays
        past its arrival (`_arrived_centered`, #1663)."""
        before = self._crossing.get(crossing.origin)
        ends = transit_ends(self._layout, block, crossing.transit)
        return (
            before is not None
            and before.train == crossing.train
            and ends is not None
            and ends[1] == before.far
            and not before.far_said
            and before.far not in self._unknown
        )

    def _in_order(self, end: str) -> bool:
        """Whether an `occupied` report from `end` can be the train crossing
        into its block, by the order of the move's sensors (`_follow`). A
        report from an end no crossing waits on is about no train here and
        counts. The head counts as in from the entry sensor's
        first `occupied` report (`entry_said`) as well as from a level that has
        stood, as the speed limit counts it (`_short_of`): a report acts
        before its level stands."""
        block = block_of(end)
        crossing = self._crossing.get(block)
        if crossing is None:
            return True
        seen = replace(crossing, head_in=crossing.head_in or crossing.entry_said)
        _seen, facts = self._follow(block, seen, end, occupied=True)
        return not facts.out_of_order

    def _reads_occupied(self, end: str) -> bool:
        """Whether the last level `end` reported is `occupied`: the one
        counting, or the one held where none counts."""
        count = self._counts.get(end)
        level = count.level if count is not None else self._level.get(end)
        return level == OCCUPIED

    def _blocked(self, block: str) -> None:
        """The head of the train crossing into `block` in while that block's
        far sensor already reads `occupied`, which is not this train (#1492):
        the train is stopped at once and stands for that sensor
        (`_Crossing.standing`), where this app drives it or a throttle holds
        it and its move is outstanding. Called as the entry sensor reports
        and as its level stands, and as the far sensor's `occupied` stands
        with only a report from the entry sensor, which is no arrival
        (`_read_crossing`). For a train this app drives, the level read is
        the one that has stood: an `occupied` count that runs stops nothing.
        For a held train it is the last level reported (`_reads_occupied`). A held train whose lever asked a speed also
        stands until its throttle sends `0`, as at the far sensor (`_stand`).
        The sensor reading `clear` for the clear hold gives a train this app
        drives its speed back (`_stood_clear`)."""
        crossing = self._crossing.get(block)
        if crossing is None:
            return
        held = crossing.train in self._taken
        if held:
            occupied = self._reads_occupied(crossing.far)
        else:
            occupied = self._level.get(crossing.far) == OCCUPIED
        if (
            crossing.standing
            or not crossing.outstanding
            or not (crossing.driving or held)
            or not occupied
        ):
            return
        if held and self._asked(crossing.train):
            self._wait_for_zero.add(crossing.train)
        self._stop(crossing.train)
        self._crossing[block] = replace(crossing, standing=True)

    def _entered(self, end: str) -> None:
        """An `occupied` report in order from `end` (`_in_order`, #1492),
        kept where it is the entry sensor of a crossing (`entry_said`). The
        first such report puts the train's front in the block, so a train
        this app drives is asked its speed limit there, up or down
        (`_to_limit`, #1659). It is one report and has not stood: the sensor
        reading `clear` again before the confirm time takes nothing back.
        With the far sensor already reading `occupied`, the
        head is in and that sensor will not report it: the train is stopped
        (`_blocked`).

        The first such report of a train with one locomotive is where its
        pass is timed from: the crossing keeps the reading of the run clock
        and how many times the speed written to that locomotive had changed
        (`entry_at`, `entry_changes`). They are kept before the speed limit
        is asked, so a change of speed this report causes is a change within
        the pass (`_timed`, rails49/.github#90).

        The first such report starts the count of how far the front has run
        into the block (`_Crossing.ran`), and is the first point at which a
        train stopping at the far sensor may slow to creep speed
        (`_creeping`, #1662).

        The first such report is where the head came in, so a far sensor's
        report before it is not counted against a take-back
        (`far_since_entry`, #1495). A far sensor that reads `occupied` then
        has read since the head came in, as the dispatcher counts it: it
        counts against a take-back and for the head being past it
        (`far_said`, `_short_of_exit`)."""
        block = block_of(end)
        crossing = self._crossing.get(block)
        if crossing is None or end != crossing.entry:
            return
        addr = self._one_locomotive(crossing.train)
        if crossing.entry_at is None and addr is not None:
            crossing = replace(
                crossing,
                entry_at=self._clock.now,
                entry_changes=self._changes.get(addr, 0),
            )
        first = not crossing.entry_said
        if first:
            under = self._reads_occupied(crossing.far)
            crossing = replace(
                crossing,
                far_since_entry=under,
                far_said=crossing.far_said or under,
                ran=_Run(0.0, self._held_kmh(crossing.train), self._clock.now),
            )
        self._crossing[block] = replace(crossing, entry_said=True)
        self._blocked(block)
        if first:
            self._to_limit(crossing.train)

    def _far_reported(self, end: str) -> None:
        """An `occupied` report from `end`, kept where it is the far sensor of
        a crossing (`far_since_entry`, #1495)."""
        block = block_of(end)
        crossing = self._crossing.get(block)
        if crossing is not None and end == crossing.far:
            self._crossing[block] = replace(crossing, far_since_entry=True)

    def _left(self, end: str) -> None:
        """An `occupied` report in order from `end`, kept on each crossing
        that leaves its block by it (`_Crossing.left`): the train's front is
        past the far sensor of the block it was in. The first such report
        since the move was acted on is where no block's limit holds any
        longer, so a train this app drives is asked its limit, its maximum
        speed, from the speed it has (`_to_limit`, #1659). Called after the
        pass through that block is said (`_timed`), so the speed a pass
        states is the one the train ran the block at."""
        for block, crossing in list(self._crossing.items()):
            if crossing.exit == end and not crossing.left:
                self._crossing[block] = replace(crossing, left=True)
                self._to_limit(crossing.train)

    def _timed(self, end: str) -> None:
        """An `occupied` report from `end`, where it is the far sensor of a
        crossing and that sensor's first such report since the move was acted
        on: the pass through the block is said on `tc49/layout/pass_timed`,
        where it was run at one steady speed (rails49/.github#90). Called
        before anything this report writes, so the speed read is the one the
        train ran the block at.

        A pass is said where every one of these holds:

        - the entry sensor reported `occupied` first, in order, since the
          move was acted on, the train having one locomotive then
          (`entry_at`), and this report is in order too (`_in_order`);
        - this app drives the crossing or a throttle holds the train;
        - the train has one locomotive now (`_one_locomotive`), and the
          speed written to it has not changed since the entry sensor's
          report (`_changes`): no step under momentum, no lever change, no
          change of limit at that report or after it and no stop, and
          `state/power` has not
          read `off`, whatever turned it off;
        - that speed is not `0.0`;
        - time has passed between the two reports;
        - the block's length is known.

        The far sensor is the end the train leaves the block by, whichever
        end it came in at, and a crossing carried through by a further
        `move` counts like any other (`_passed`). A second report from the
        far sensor says nothing more, whatever came of the first
        (`far_said`)."""
        block = block_of(end)
        crossing = self._crossing.get(block)
        if crossing is None or end != crossing.far or crossing.far_said:
            return
        self._crossing[block] = replace(crossing, far_said=True)
        train = crossing.train
        addr = self._one_locomotive(train)
        if (
            crossing.entry_at is None
            or addr is None
            or not (crossing.driving or train in self._taken)
            or self._changes.get(addr, 0) != crossing.entry_changes
            or block not in self._layout.blocks
        ):
            return
        seconds = self._clock.now - crossing.entry_at
        fraction = self._wrote.get(addr, 0.0)
        if fraction == 0.0 or not seconds > 0.0:
            return
        self._bus.publish(
            PASS_TIMED,
            {
                "train": train,
                "block": block,
                "entry": crossing.entry,
                "seconds": seconds,
                "length": self._layout.blocks[block],
                "cars": len(self._roster.trains[train].cars),
                "addr": addr,
                "fraction": fraction,
            },
        )

    def _stands_for(self, level: str) -> float:
        """How long a level has to stand, as the installation now has it: the
        confirm time for `occupied` and the clear hold for `clear`."""
        if level == OCCUPIED:
            return self._installation.confirm_time
        return self._installation.clear_hold

    def _list_unknown(self) -> None:
        """Every sensor that now reads unknown, listed: a report of `unknown`
        that has stood for the confirm time, and a sensor with no report of
        any kind for `sensor_silence_s`. One already listed keeps its place
        and takes the reason a report now gives (#1151)."""
        now = self._clock.now
        for end, going in list(self._going_unknown.items()):
            if going.since + self._installation.confirm_time <= now:
                del self._going_unknown[end]
                self._call_unknown(end, going.reason)
        silence = self._installation.sensor_silence
        for end in self._sensors:
            if end not in self._unknown and now - self._last_report[end] >= silence:
                self._call_unknown(end, f"no report for {silence:g} s")

    def _call_unknown(self, end: str, reason: str) -> None:
        """A sensor on the list with this reason, and what its being newly
        there comes to for the crossing into its block. The far sensor going
        with `tail_in` already true is the arrival, the train having no other
        way left to say so. Either sensor going with the other already gone
        stops the train this app is driving, nothing there being able to end
        its move (`_blind`, #1151, #1169). One alone stops nothing."""
        newly = end not in self._unknown
        self._unknown[end] = reason
        block = block_of(end)
        crossing = self._crossing.get(block)
        if not newly or crossing is None:
            return
        if end == crossing.far and crossing.tail_in and crossing.outstanding:
            self._arrival(block, crossing)
            self._to_put_back.append(crossing.train)
        elif crossing.driving and self._blind(crossing):
            self._stop(crossing.train)
            self._crossing[block] = replace(crossing, timed=None)

    def _stop_overdue(self) -> None:
        """Every move this app drives that has run for the arrival allowance
        without arriving, stopped where it is (ADR-0040, #1190): outstanding,
        `driving`, no throttle holding the train, and timed. The allowance is
        the one in force now, a person's change holding from the next check.

        The train is listed and the row published first, so a reader of the
        bus sees why it stopped when the `0.0` arrives, and then the move
        gives no speed any more, as a wrong point report leaves it (ADR-0097).
        `outstanding` and `driving` stay: the arrival still ends the move, and
        a move held for reversing still waits for it. Nothing retries. A move
        that arrived with the whole train in a `centered` block is not
        outstanding, so it is not timed while its train brakes or stands
        (`_arrived_centered`, #1663).
        """
        allowance = self._installation.arrival_allowance
        now = self._clock.now
        overdue = [
            (block, crossing)
            for block, crossing in self._crossing.items()
            if self._timeable(crossing)
            and crossing.timed is not None
            and now - crossing.timed >= allowance
        ]
        reason = f"no arrival for {allowance:g} s"
        for block, crossing in overdue:
            _log.info("%s stopped short of %s: %s", crossing.train, block, reason)
            self._overdue[crossing.train] = (block, reason)
        self._publish_overdue()
        for block, crossing in overdue:
            self._stop(crossing.train)
            self._crossing[block] = replace(crossing, gives_speed=False, timed=None)

    def _publish_overdue(self) -> None:
        """`state/overdue`, sorted by train, where the list differs from the
        one last published (#1190). The constructor's empty row is the first."""
        if self._overdue == self._overdue_said:
            return
        self._overdue_said = dict(self._overdue)
        self._bus.publish(
            OVERDUE,
            {
                "trains": [
                    {"train": train, "into": into, "reason": reason}
                    for train, (into, reason) in sorted(self._overdue.items())
                ]
            },
        )

    def _subscribe(self, topic_filter: str, handler: Handler) -> None:
        """`handler` subscribed to `topic_filter`, `state/speeds` published
        after each frame it handles where the frame changed the row
        (#1565)."""

        def handled(topic: str, payload: Payload) -> None:
            handler(topic, payload)
            self._publish_speeds()

        self._bus.subscribe(topic_filter, handled)

    def _publish_speeds(self) -> None:
        """`state/speeds`, where it differs from the row last published
        (#1565): for each train this app holds a position for, the speed last
        written for it, in scale km/h rounded to 0.1 and positive the way the
        train faces, as a lever signs it (`_on_throttle_wanted`), 0 for a
        train with no momentum held; its maximum speed, rates and full-power
        speed (`_rates`, #1576); and its speed limit (`_limit`), rounded to
        0.1, whoever drives it (#1660)."""
        speeds: dict[str, dict[str, float]] = {}
        for train in self._position:
            held = self._momentum.get(train)
            speed = held.speed if held is not None else 0.0
            if not self._head_first(train, True):
                speed = -speed
            rates = self._rates(train)
            speeds[train] = {
                # `+ 0.0` turns a -0.0 into 0.0.
                "speed": round(speed, 1) + 0.0,
                "maximum": rates.maximum,
                "acceleration": rates.acceleration,
                "deceleration": rates.deceleration,
                "full_power_speed": rates.full_power,
                "limit": round(self._limit(train), 1),
            }
        if speeds == self._speeds_said:
            return
        self._speeds_said = speeds
        self._bus.publish(SPEEDS_NOW, {"speeds": speeds})

    def _publish_unknown(self) -> None:
        """`state/unknown_sensors`: `reported` is whether this sensor has had
        a level stand since this app started, which is what `_level` holds."""
        self._bus.publish(
            UNKNOWN_SENSORS,
            {
                "sensors": [
                    {
                        "sensor": end,
                        "reason": self._unknown[end],
                        "reported": end in self._level,
                    }
                    for end in sorted(self._unknown)
                ]
            },
        )

    def _publish_settled(self, end: str, level: str) -> None:
        """`state/settled/sensor`, for a name a topic can carry. A report may
        name anything (ADR-0048) and this is where a name stops being a payload:
        a broker's client raises on a wildcard in a topic, which would take this
        app down on whoever typed it (BUS.md, rule 4)."""
        if "+" not in end and "#" not in end:
            self._bus.publish(
                device_topic(SETTLED_SENSOR, end), {"addr": end, "occupancy": level}
            )

    def _settled(self, end: str, level: str) -> None:
        """A level that has stood, `occupied` for the confirm time or `clear`
        for the clear hold, passed on.

        It is the sensor's own row, each time, the level taking a sensor off
        the list being a repeat where it equals the last (#1168). It takes the
        sensor off the list, if it was on it (#1151). Where the block is one a
        train is crossing into, what the level comes to for that crossing is
        `_read_crossing`'s. Which block is occupied, whatever the level was, is
        the dispatcher's (#1171).
        """
        self._level[end] = level
        self._publish_settled(end, level)
        crossing = self._crossing.get(block_of(end))
        blind = crossing is not None and self._blind(crossing)
        self._unknown.pop(end, None)
        if crossing is not None:
            self._read_crossing(block_of(end), crossing, end, level, blind)

    def _read_crossing(
        self, block: str, crossing: _Crossing, end: str, level: str, blind: bool
    ) -> None:
        """What a settled level comes to for the crossing into its block, `blind`
        being whether it was so until this reading (#1169).

        The **arrival** is at the first of three readings: the far sensor
        occupied, which also ends the crossing and writes `0.0` to a train
        this app drives (`_arrival`, #1687), one a throttle holds having
        stopped at that sensor's first report (`_stand`); the entry sensor
        clear with
        `head_in` and the far sensor unknown, the crossing staying as it does
        for any train that never reads its far sensor; and the far sensor going
        unknown with `tail_in` (`_call_unknown`). What a reading says of the
        move is `follow`'s, which reads the sensors in the order the train
        reaches them (`_follow`, #1492): the far sensor occupied before the
        head is in is no arrival, bar the entry sensor unknown. Where it
        stands with only a report in order from the entry sensor, the train
        is stopped and stands as at the head coming in (`_blocked`). The
        entry sensor reading occupied in order stops nothing, bar the far
        sensor reading occupied already (`_blocked`). The far sensor
        occupied for a move that arrived with the whole train in a `centered`
        block writes `0.0` to a train this app drives that still runs. Where that level stands with
        no report in order before it, the front is in the block from then,
        and a train this app drives is asked its limit there, as at the
        entry sensor's first report (`_to_limit`, #1659).

        A move the far sensor ends with no `occupied` report in order from
        the entry sensor since it was acted on, as where that sensor is
        unknown, is logged once, naming that sensor, and is the arrival like
        any other (rails49/.github#88).

        A blind crossing is given its speed back by anything else that comes
        back: the entry sensor occupied, and then stopped when it reads clear;
        the entry sensor clear with no `head_in`; the far sensor clear
        (`_carry_on`). A sensor returning when the train was never stopped
        writes nothing, so a train a person left running slowly does not lurch
        (ADR-0081, decision 6). One accepted case: the entry sensor goes unknown
        as the train passes it, the far sensor then goes too, and the entry
        sensor returns clear having never read the train. It is given its speed
        back, and the far sensor returning does not stop it, the head not being
        in (#1492): the overdue stop does.
        """
        crossing, facts = self._follow(block, crossing, end, level == OCCUPIED)
        if facts.at_far:
            if crossing.outstanding:
                if not crossing.entry_said:
                    _log.info(
                        "%s arrived at %s with no reading from %s",
                        crossing.train,
                        crossing.far,
                        crossing.entry,
                    )
                crossing = self._arrival(block, crossing)
            elif (
                crossing.arrived_centered
                and crossing.driving
                and crossing.train not in self._taken
                and self._running(crossing.train)
            ):
                self._stop(crossing.train)
            del self._crossing[block]
            self._put_back(crossing.train)
            return
        if facts.whole_in:
            crossing = replace(crossing, tail_in=True, reported=())
        self._crossing[block] = crossing
        if end == crossing.far and level == OCCUPIED and crossing.entry_said:
            self._blocked(block)
        elif end == crossing.entry and level == OCCUPIED and not facts.out_of_order:
            self._blocked(block)
            if facts.head_in and not crossing.entry_said:
                self._to_limit(crossing.train)
        elif facts.whole_in and crossing.outstanding and crossing.centered:
            self._arrived_centered(block, crossing)
            if crossing.train not in self._momentum:
                self._put_back(crossing.train)
            return
        elif facts.whole_in and crossing.outstanding and crossing.far in self._unknown:
            self._arrival(block, crossing)
            self._put_back(crossing.train)
            return
        if blind:
            self._carry_on(block, crossing)

    def _arrival(self, block: str, crossing: _Crossing) -> _Crossing:
        """The move over: the train told to stand whoever was driving it, this
        app or a throttle: a train this app drives is written `0.0` here, at
        once (#1687). One standing for its far sensor was stopped already, as
        its head came in (`_blocked`) or, held, at that sensor's first
        `occupied` report (`_stand`): it is written nothing here, nor where
        its throttle has driven it on since. A held
        train whose lever asked a speed there, or asks one here with no such
        report, stands until its throttle sends `0`: every nonzero frame from it writes
        `0.0`, and the frame after the `0` drives the train either way
        (`_on_throttle_wanted`, #1421). A take, a release, a placement, a
        removal and `state/power` reading `off` end that wait without a `0`.
        The wait carries on past the arrival.
        A train nobody was driving was never told to run and is told nothing.
        Either way the move gives no speed any more (`gives_speed`).
        What a held move does next is `_put_back`'s, once the crossing is
        settled. The train leaves `state/overdue`, by any of the three readings
        (#1190)."""
        if not crossing.standing and (
            crossing.driving or crossing.train in self._taken
        ):
            if crossing.train in self._taken and self._asked(crossing.train):
                self._wait_for_zero.add(crossing.train)
            self._stop(crossing.train)
        crossing = replace(
            crossing,
            gives_speed=False,
            outstanding=False,
            standing=False,
            centered=False,
        )
        self._crossing[block] = crossing
        self._overdue.pop(crossing.train, None)
        return crossing

    def _arrived_centered(self, block: str, crossing: _Crossing) -> None:
        """The move that ends its train's request, into a `centered` block by
        a train shorter than it, over with the whole train in
        (`_Crossing.centered`, #1663, #1681): the entry sensor has read
        `occupied` and then `clear`, each having stood. The arrival allowance
        no longer times it and the train leaves `state/overdue`. No stop is
        written, whoever drives the train: one
        this app drives runs on to its target (`_to_target`), and its far
        sensor still stops it, at once where a throttle holds it (`_stand`)
        and once its `occupied` has stood otherwise (`_read_crossing`). The
        crossing stays, so the next
        move out by the far sensor reads that sensor's report as this train
        (`_short_of_exit`). What a held move does next is `_put_back`'s: here
        where the train stands, and at the `0.0` that ends its braking for
        its target where it still runs (`_take_step`).

        Here the count is corrected, whoever drives the train (#1688). The
        tail was at the entry sensor at the first report of this `clear`, so
        the count becomes the train's length plus what it ran, by the count,
        since that report (`stop.from_clear`, `_Crossing.ran_at_clear`). It
        runs on from there, and a train this app drives is asked again for
        its target (`_to_corrected_target`). Where nothing was kept for this
        `clear`, the count stays as it is."""
        ran = crossing.ran
        if ran is not None and crossing.ran_at_clear is not None:
            now = self._clock.now
            length = self._roster.trains[crossing.train].length
            mm = ran.to(now, self._installation.scale)
            ran = replace(ran, mm=from_clear(length, mm, crossing.ran_at_clear), at=now)
        self._crossing[block] = replace(crossing, outstanding=False, ran=ran)
        self._overdue.pop(crossing.train, None)
        self._to_corrected_target(crossing.train)

    def _to_corrected_target(self, train: str) -> None:
        """A train in a centered stop (`_to_target`) asked again in the turn
        its count is corrected (`_arrived_centered`, #1688). One not yet
        braking for its target is looked at as at any step
        (`_step_to_target`). One braking for it ends that braking and goes on
        from the speed it has: asked 0 where it has reached the point where
        it stops for the corrected target, and its speed limit short of that
        point, to be asked 0 again where it reaches the point
        (`_asked_for_target`). A train at rest, or one a throttle holds, is
        written nothing."""
        if not self._braking(train):
            self._step_to_target(train)
            return
        flight = self._stopping(train)
        if flight is None or self._to_target(train) is None:
            return
        _block, crossing = flight
        limit, down = self._asked_for_target(train, self._limit(train))
        if limit == 0.0:
            self._brake_for_target(train, down)
            return
        self._ask(train, limit if crossing.head_first else -limit)

    def _put_back(self, train: str) -> None:
        """The moves held for this train's arrival back through the rules,
        after its `0.0` and with no wait (`_reverses`, #1169), except one asked
        back while the train ran, which is withdrawn and never starts (#1176).

        Called at the arrival, at the step that ends a braking for a target
        with `0.0` (`_take_step`), and from `settle` after a stop at once
        ended such a braking. While the train still brakes nothing is put back
        and no ask is answered: both wait for that `0.0` (#1663)."""
        if self._braking(train):
            return
        for transit, commanded in list(self._reversing.items()):
            if commanded.train == train:
                del self._reversing[transit]
                ask = self._unwanted.pop(transit, None)
                if (
                    ask is not None
                    and ask.train == commanded.train
                    and ask.into == commanded.into
                ):
                    self._withdraw(ask)
                else:
                    self._cross(commanded)

    def _carry_on(self, block: str, crossing: _Crossing) -> None:
        """A sensor back after both were gone, or a far sensor's `clear` that
        has stood (`_stood_clear`), so the train that stopped for it
        is given its speed with no press, in `automatic` over live rails, a
        drain being live (#1151). In `manual` a throttle takes it or a switch
        to `automatic` does (`_take_up`), and under `off` the `on` does
        (`_resume`). A move that gives no speed writes nothing (`_give`)."""
        if crossing.outstanding and self._drives(crossing.train) and self._power != OFF:
            self._give(block, crossing)

    def _folded(self) -> str:
        """Whether a train may move at all, folded from what the hardware
        says: the supply's own word, and `off` for any id ever heard to say
        its link is down.

        A link that has gone reports a participant that cannot reach its
        hardware, and a railroad half of which is unreachable is not a
        railroad a train may move on — whatever the supply says, since the
        participant saying it may be the unreachable one. "Ever seen" and not
        "currently connected", because a link is a retained level: a publisher
        that said `down` and then died leaves the value standing, and
        forgetting it would turn a broken railroad back on (ADR-0050).

        An id nothing has published is an id this app knows nothing of and
        waits for no word from: nothing must announce itself to come up
        (ADR-0058), and the ids here are whatever has spoken.

        Anything that cannot be read falls the same way. `supply` answers
        `off` for a supply it cannot read and `link_up` answers false for a
        link it cannot, so the fold needs no case for an unreadable frame:
        the direction a state topic must fail in is already in the readers
        (#181).

        The supply's own word is `on` or `off`, and never `draining`: a drain
        keeps the supply on, so the row reads `on` through one, and a frame
        claiming otherwise claims something no hardware can observe and is
        refused with everything else this cannot read (ADR-0063). Whether the
        railroad is draining is not a fold from hardware and never can be. It
        is held instead, and `_publish_power` is where the two meet.
        """
        if not all(self._links.values()):
            return OFF
        return self._track

    def _publish_power(self) -> None:
        """Whether a train may move at all, on a last-value topic, and only
        when the value moves: a state topic republishing the value it already
        holds is noise on the trace and news to nobody. The opening `off` is
        the constructor's, so a client that joins before the hardware has said
        anything is served a value rather than left to read one out of an
        absence (ADR-0032).

        **Two held words outrank the fold**, and are the ones on this row not
        read from hardware. `draining` is held because no hardware can hold
        it: the supply is live through a drain and goes on saying so, so a
        row folded from `device/track` alone would read `on` and the
        dispatcher would route into the drain (ADR-0063, ADR-0078). `off` is
        held from a cut until the next `on` for the same reason the other way
        round: the hardware reports the supply live until it has gone, and in
        that moment the row must not read `on`. Everything else is the
        fold's, unchanged, and the fold answers again on `on` — what the
        hardware said meanwhile is what the row then reads, rather than an
        `on` this app has taken its own word for.

        `off` counts as a change of the speed on every address written
        (`_changes`), whatever turned it off: a train stands while the supply
        is off, so no pass under way is timed across it (`_timed`).
        """
        stated = self._track_power.stated(self._folded())
        if stated != self._power:
            self._power = stated
            self._time_from_power(stated)
            if stated == OFF:
                self._wait_for_zero.clear()
                for addr in self._wrote:
                    self._changes[addr] = self._changes.get(addr, 0) + 1
            self._bus.publish(POWER, {"power": stated})
            if stated == ON:
                self._carry_out_kept()

    def _time_from_power(self, stated: str) -> None:
        """The arrival allowance at a change of `state/power` (#1190). `off`,
        whatever turned it off, stops every crossing's: a train with no supply
        cannot arrive, so time without supply does not count. `on` starts it
        again, in full, on each crossing `_give` would give a speed to, the
        supply being back whether or not a press brings it."""
        now = self._clock.now
        for block, crossing in list(self._crossing.items()):
            if stated == OFF:
                self._crossing[block] = replace(crossing, timed=None)
            elif stated == ON and self._timeable(crossing) and self._gives(crossing):
                self._crossing[block] = replace(crossing, timed=now)

    def _carry_out_kept(self) -> None:
        """Every move kept over dead rails, put back through `_cross` now that
        `state/power` reads `on` (#862).

        Here and not on the `on` press, because what the row reads is folded
        from the hardware and can come back after the press. Each one meets
        every rule again: a train no longer at the near end is dropped, and a
        move whose `align` has not landed is held for it. Where `_resume` also
        gives a speed to a move carried out here, it asks the speed already
        asked and writes nothing more.
        """
        kept, self._kept = self._kept, {}
        for commanded in kept.values():
            self._cross(commanded)
