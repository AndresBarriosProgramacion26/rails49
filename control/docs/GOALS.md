# Control Model Railroads

A model railroad comprises **assets** (what it is made of) and **operations**
(what is done with them). Terminology follows the glossary in
[GLOSSARY.md](../GLOSSARY.md).

## Assets

### Tracks

The rails the railroad runs on, divided into blocks and the connections between
them.

**Blocks** are sections of track without turnouts where a train can park. Each
block is oriented with ends `A` and `B`. Each end has a **sensor**, which
watches a point near that end and reports whether something is at it. A sensor
does not report on the block: with a train standing between them, a block's
two sensors both read `clear`. A block's length is the distance between its two
sensors. A train stopped at a far sensor rests about a centimetre past it, more
where the sensor reports late, so each sensor sits that far, plus a margin, in
from where its block ends and the train stays inside the block. Each end a
train can leave through carries a **signal**, which is how a driver is told
whether to go; an end nothing ever leaves carries none.

A block gives three fields, one set for both directions. Its **passing speed**
is the fastest a train runs in it, whatever the far signal shows, and a block
that gives none sets no limit. Its **stopping speed** is the fastest a train
runs in it where the far signal shows `stop` and the train started from
standstill in the block, ran at or below the stopping speed as it entered or
as the far signal went to `stop`, has no count of how far it has run in it,
or is on its way to a centered stop there; 30 km/h where the block gives
none, and the passing speed where that is lower. Its **stop position** is where a train whose request
ends in it comes to rest, `far` or `centered`, `far` where the block gives none.

A block also says what it is for. Its **role** — `station`, `siding` or
`through` — is whether a train may be sent there and how long it may then
stand: called at and left again, held as long as it likes, or never a
destination. What it **admits** is a set of train kinds. Both are advice to
the generator that invents traffic, never feasibility: a person may send any
train anywhere the steel allows, and the dispatcher checks neither
([ADR-0046](adr/0046-a-blocks-role-and-filter-are-advice-to-the-generator.md)).
A block with no role is a station, and `through` on a terminal block is a
headshunt rather than a contradiction. A block with no admits takes every
kind, and `[passenger, mixed]` takes a mixed train and refuses a freight one.
Nothing enforces admits: a request that sends a train to a block shorter
than it is already refused on length as `no_fit`, and what is left is policy
the layout permits.

**Connections** join one end (`A` or `B`) of each of one or more blocks, and
are realized by zero or more turnouts. The ways a train can traverse a
connection are its **transits** — (end, end) pairs — and often only some of
the possible ones exist:

| Blocks joined | Typical realization | Transits |
| --- | --- | --- |
| 1 | Terminal station | — |
| 2 | Track segment, possibly of length zero | `a ↔ b` |
| 3 | Turnout | Only some, e.g. `a ↔ b` and `a ↔ c` but not `b ↔ c` |

Transits are undirected, so one entry covers both directions of travel. Each
connection also declares which of its transits are **`concurrent`** — usable by
two trains at once, e.g. the two straight paths of a crossing. Everything not
declared conflicts, which is why a plain turnout declares nothing at all
([ADR-0006](adr/0006-conflicts-declared-by-inversion.md)).

> **Note** the resemblance to a graph, with connections as vertices and blocks
> as edges.

### Stock

The rolling stock traveling or parked on the tracks, in three levels
([ADR-0045](adr/0045-the-railroad-owns-cars-and-a-train-is-an-ordered-list-of-them.md)):

- A **model** is what a product is, independent of any railroad: a length, a
  **kind** — locomotive, passenger, freight, special — and the meaning of each
  numbered function.
- A **car** is one item a railroad owns: a model with zero or more fields
  overridden, and its own decoder address where it has one. A locomotive is a
  car whose model's kind says so.
- A **train** is an ordered list of cars, each coupled one way round or the
  other. Its length is the sum of its parts, its kind is derived from the cars
  it hauls, and it carries a **priority**. A train at rest occupies exactly one
  block; while crossing it occupies the transit and, until its tail has been
  seen to leave, the block behind as well. It must fit in every block of its
  route, and it fits a block when it is no longer than the block. A route
  through a shorter block is refused. A placement is not judged on length:
  it says where a train stands, and the length is what a request is planned
  with. A railroad's settings may let a route end in or pass through a
  shorter block. Exceptions for one block or one
  request are intended and not designed. A train let into a block shorter than itself would occupy whatever
  its tail has not been seen to leave, turnouts included, and what lies behind
  it could not be reached while it stands there. It is outside the deadlock
  argument until the check is extended to it.

A railroad **owns** its stock: its **roster** is the cars it has and the trains
made up from them, whether any of them is on the layout or not
([ADR-0039](adr/0039-a-train-may-be-off-the-layout.md)). That is what a run
begins from — a railroad, its roster, and a person who puts the trains on the
layout and drags them where they should go. Nothing else is needed to start
one, and a run whose trains are all still **off the layout** is the ordinary
way an evening starts rather than a failure.

A train comes onto the layout and leaves it only when a person places or
removes it and says so in the UI. No sensor reading puts a train on the layout
or takes one off, and cars a train leaves behind are not a train.

## Operations

Railroad operations divide into three distinct functions, each of them an app
([ADR-0013](adr/0013-apps-are-deployment-units.md)). What follows is the whole
of them.

### Scheduling

Decides which train departs from where, to what destination, and when — as
soon as possible, or at a stated time. A stated time is read off the
railroad's **fast clock**, the scaled time a model railroad runs its
operations on and the only thing a timetable can be written against; posting
a request at its time is the scheduler's own responsibility, and nothing of
it reaches the dispatcher's contract
([ADR-0047](adr/0047-the-dispatcher-grants-on-events-and-the-boundary-leaves-the-contract.md)).
The fast clock stands while track power is off and runs on from where it stood
when power is on again, so a break in operations does not make every time
that passed in it due at once. Its prototype counterpart is the timetable,
though a model railroad more often wants plausible random traffic than an
exact one. Requests arrive continually; a schedule may also be set up in
advance.

A request delivers a train out through one end of the block it stands in and
in through one of a set of arrival ends
([ADR-0007](adr/0007-requests-name-a-set-of-arrival-ends.md)). Three sources
produce them — a timetable released at its due times, a generator inventing
traffic, and a person clicking on the panel — and all three are the one
scheduler, so there is a single writer and a single minter of request ids.
The person's click reaches it as a **gesture**, which names a train and where
to put it and is not itself a request
([ADR-0036](adr/0036-the-scheduler-is-an-app-the-panel-is-a-view.md)).

A **timetable** is a railroad's named document of where its trains start and
a list of **entries** in time order. An entry is a time, a train, and either
a set of arrival ends with a **dwell** or a turn-round. It names no block the
train leaves from. A timetable repeats every `repeat`, one day unless a
person sets another, and never ends: each round runs its entries again, and a
train late at the end of one round runs late into the next
([#1345](https://github.com/rails49/control/issues/1345),
[#1363](https://github.com/rails49/control/issues/1363)).

A timetable is a recording of a person's drags. With power on and no
timetable loaded, the scheduler starts one named `untitled`: it notes the
clock's time and where each train stands, and from then on adds every drag
and every turn-round as an entry, with the fast-clock time it was made. A
person starts one under another name with power off, and switches recording
off and on. Every change is written to the store at once. Cancelling a
request leaves its entry in the timetable. Placing a train, removing one and
reordering the request list are not recorded.

A person loads a timetable with power off. The app moves a train only by a
request, so each train that stands elsewhere is driven to its start block,
to arrive facing as recorded where a route allows. When they are in place
and power is on, or when the person says so, the clock is set to the
timetable's start time, and each entry goes to the dispatcher as an
ordinary request when the clock reaches its time. A train's entries go in
order, so a train that arrives late leaves late, and a dwell is the least
time it stands before the next. A train off the layout is left out, and an
entry the dispatcher rejects does not stop the ones after it. A person's
own drag still goes to the dispatcher at once. Loading leaves recording
off ([#1353](https://github.com/rails49/control/issues/1353)).

A person stops a running timetable and starts it again. Stopped, it
releases no entry and keeps its place and its time. Before it goes on,
after a load and after a stop alike, each train is driven to its start
block: after a stop the block it stood in when the timetable was stopped.
It goes on when they are in place and power is on, or when the person says
so, from the entry and the time it was stopped at
([#1674](https://github.com/rails49/control/issues/1674)).

To invent traffic that can succeed, the scheduler has to know which trains are
idle and where they stand, so it reads the layout and follows the dispatcher's
events. It judges nothing: whether a request is possible is the dispatcher's
answer and only ever the dispatcher's
([ADR-0028](adr/0028-the-scheduler-knows-where-trains-stand.md)).

### Dispatching

Accepts requests by finding and allocating routes, deadlock-free and with high
throughput — the research core, in [DISPATCH.md](dispatcher/DISPATCH.md) and
[SAFETY.md](dispatcher/SAFETY.md). A route is chosen when the train starts
moving and never changed
([ADR-0002](adr/0002-fixed-route-per-request.md)); only its locks are
incremental.

**Incrementally** is the point. An express running Milano to Zürich without
intermediate stops crosses many blocks, and locking all of them at departure
would hold most of the railroad for one train for the whole journey. Instead
the dispatcher locks a little way ahead, sets the turnouts of what it has
locked, and clears the signal. As the train advances it locks further ahead
and releases what the train has left. A signal shows `stop` unless a block
beyond it has been explicitly reserved for a train, which is a consequence of
locks rather than a rule about signals.

The lock table is the one record of where trains are. Each lock says whether
its train **occupies** the block or transit, or holds it ahead. The dispatcher
keeps the table and publishes it, and the layout interface and the UI read it.
Sensors are how the dispatcher follows a train, each reading taken against the
move that train was granted
([#1165](https://github.com/rails49/control/issues/1165)). For a move out of
block X through its exit sensor, over transit T, into block Y through its
entry sensor, with Y's far sensor at Y's other end:

| Reading | What it shows | The table |
| --- | --- | --- |
| none: the move is granted | | T is occupied |
| X's exit sensor reads `occupied`, then `clear`, and the nose is in Y, at whichever comes last | the tail has left X | X is released |
| Y's entry sensor reads `occupied` | the nose is in Y | Y is occupied, and the train may be granted its next move |
| that sensor then reads `clear` | the whole train is in Y | T is released, with anything of that train's still held behind it |

The train reaches the move's sensors in order: X's exit sensor, then Y's
entry sensor, then Y's far sensor. An `occupied` reading out of that order is
not the train, and gives no fact
([#1492](https://github.com/rails49/control/issues/1492)):

- Y's entry sensor, while the nose is known to be short of X's exit sensor.
  It is known to be short when a move brought the train into X through X's
  other end, so that X's exit sensor is that move's far sensor, and that
  sensor has not read `occupied` since the nose came into X and is not
  `unknown`. A train placed in X, and one that has reached X's far sensor, can
  stand wholly past it, so for those the reading counts.
- Y's far sensor, until the nose is in Y, unless Y's entry sensor is
  `unknown`. Where the nose comes in while that sensor still reads
  `occupied`, the reading stays out of order and ends no move.

So X is released only once the nose is in Y. Something over X's exit sensor
releases nothing while the nose is in X, and a train shorter than the run from
X's exit sensor to Y's entry sensor keeps X until its nose is in Y.

X's exit sensor reading `occupied` when the move is granted counts as its first
reading, unless the train came into X by that end. Its tail may then still
roll off that sensor before the train stops and turns, so only a reading after
the grant counts. Where none comes, the train having stopped with its tail on
the sensor, X is released with T at the last line
([#1336](https://github.com/rails49/control/issues/1336)). The last line
does not release a block on the train's route ahead that it holds with the
transit into it
([#1230](https://github.com/rails49/control/issues/1230)).

A reading changes the table only for the move that expects it. A train that
leaves a block by the end it came in through follows the same four lines, and
a person backing a train at a platform changes nothing. The last line also
covers a train placed beyond the sensor it would leave by, and an exit sensor
that is `unknown` as the train passes it and still `unknown` when the nose
comes into Y. A report that never comes is not covered
([What the app is assumed to be told](#what-the-app-is-assumed-to-be-told)).

Where the entry sensor is `unknown` as the train passes, the far sensor reading
`occupied` says the nose is in. A request ends when the whole train is in its
last block, or when the far sensor reads `occupied` if the entry sensor was not
seen to clear. A transit left that way stays occupied until the train's next
move or a placement. A train reversing starts only after its last request has
ended, so it is never sent back over its own tail
([#1171](https://github.com/rails49/control/issues/1171)).

A request can end with the train's tail still on the turnout it came over. So
a train is granted no transit that conflicts with one it occupies while its
tail may be on that one: the occupied transit ends in a block the train
occupies behind the one it stands in, and the sensor at that end reads
`occupied`. The refusal names that block and ends when the sensor reads `clear`
([#1504](https://github.com/rails49/control/issues/1504)).

How far ahead it has locked is what the train's signal says:

| Locked ahead | Aspect | The train |
| --- | --- | --- |
| nothing | `stop` | stands |
| one block | `caution` | enters that block and slows from its entry sensor to stop in it |
| two or more | `clear` | passes the next block at that block's passing speed |

So one block ahead is enough to move — a train can at least reach the next
block, and may have to wait there — and **two is what lets it pass**. Two is
also the most that is ever asked for: a third block ahead shows the same aspect
as the second, so it buys nothing and holds track another train may be waiting
for ([ADR-0026](adr/0026-two-blocks-ahead-is-full-speed.md)). A disputed
block does not count as locked ahead, since no train is sent into it. A train
that is refused its next move shows `stop`.

The waiting requests are a **list** a person can see, and the dispatcher
serves them in its order: an earlier request gets the first claim, and a later
one still starts when an earlier one cannot. A new request goes in after every
request of the same or a higher **priority**, lowest number highest, and a
person may cancel or reorder any request that has not started. A train's later
request starts where its earlier one ends, so two drags send a train to a
block by way of another
([ADR-0080](adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)).

The dispatcher routes only while the railroad's **power** is `on`. Power is
one switch a person sets, `on`, `draining` or `off`, and the railroad comes up
`off`. A drain stops every moving train in the next block, keeping its route,
and then cuts the supply; an emergency stop cuts it at once. Turning power on
again resumes what was granted
([ADR-0078](adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md)).

### Driving

Takes the role of a locomotive engineer, one per train, performed by a person
or automatically. A driver decides one thing — whether to go or to stop — by
reading the signal it faces. It does not decide where the train goes: the
turnouts are already set when the signal clears, so the train follows the rails
it is given.

Who drives is the railroad's **driving mode**, and the railroad comes up
`manual`: people drive every train from throttles. In `automatic` the app
drives every train no throttle holds. At most one throttle holds a train, and
it drives the train at any time, granted move or not. A granted move still
ends with the train stopped in the block it enters. A train driven out of its
block shows up as a sensor reading `occupied` where no train is expected, and
that block is named for a person while the others run
([#1154](https://github.com/rails49/control/issues/1154),
[ADR-0079](adr/0079-the-railroad-has-one-driving-mode-and-a-train-one-throttle.md),
[ADR-0081](adr/0081-a-throttle-drives-outside-a-grant-and-a-release-keeps-its-speed.md)).

A train with no further grant runs on through the block it enters and is
stopped when the block's far sensor reads `occupied`, so it stands at its signal
with the whole block for a next grant to arrive in. The arrival is when that
reading has stood for the confirm time. A train `layout` drives is stopped at
once at the arrival, and a reading that does not stand changes nothing about
its move. A train a throttle holds is stopped at once on the far sensor's
first `occupied` report. It gets nothing back: one that was running stands
until its throttle sends `0`, and the person then drives on
([rails49/.github#88](https://github.com/rails49/.github/issues/88),
[rails49/.github#90](https://github.com/rails49/.github/issues/90)). With the
far sensor `unknown`
it is stopped when the sensor it entered by has read `occupied` and then `clear`,
or, with that already so, when the far sensor goes `unknown`. Each of these is an
arrival. Whatever the train's tail has not been seen to leave stays occupied by
it until its next move or a placement. With both sensors `unknown` a train
`layout` is driving stops, nothing there being able to end its move, and is given
its speed back when one of them returns and does not say it has arrived.

A train the app drives runs at the **speed limit** where its front is. From the
entry sensor's first `occupied` report since the move was acted on, that is the
block's passing speed, or its stopping speed where that applies (above). From
the far sensor until the next block's entry sensor reports, it is the next
block's passing speed. Each is no faster than the train's maximum speed and
its top speed. An action that lowers a speed does not wait for the confirm
time. A far stop begun at the entry sensor's report goes on whatever that
sensor reads next: a short train whose tail clears it before the confirm time
still slows. Where the far signal leaves `stop` while the train is in the
block, the train goes to the passing speed from the speed it has.

The train speeds up at its locomotives' acceleration and full-power speed and
slows at their deceleration. It brakes harder only to reach creep speed in time
or to stop at the block's centre. Stopping at a far sensor, it slows at one rate
from the entry sensor's report to **creep speed** at the creep point, 30 mm and
5 % of the block's length before the sensor: the lowest rate that reaches creep
speed there, or its deceleration where the block is too short for that. It is
stopped at the arrival. In a
`centered` block a
train whose request ends there, shorter than the block, rests with its middle at
the middle of the block, from timing and the entry sensor's `clear`. A train as
long as the block or longer stops at the far sensor. So does a train whose route
goes on, in every block, whatever the block's stop position: it waits for its
way out at the far signal.
The dispatcher says with each move whether the request ends in the block it
enters.
Where a train is inside a block is counted from the speeds written since the
entry sensor's report. In a `centered` block the count where the entry
sensor's `clear` says the tail has passed it is the train's length, and the
train stops by the count from there. No sensor is added, and the far sensor
stops the train in every case.

A train a throttle holds is shown its speed limit and is not held to it. With no
further move, the far sensor stops it at once.

A train whose next move goes back out through the end it came in by must not flip
with its tail on the turnout. `layout` holds that move until the train has been
written its `0.0`, then acts on it with no wait: nothing reports that a train has stopped.
A train a throttle holds is not held, the person reversing it with the lever.

A person driving looks out of the window. An automated driver needs the aspect
of the signal its train faces, and `layout` reads it off what the dispatcher
publishes for every signalled end
([ADR-0025](adr/0025-a-signal-is-what-the-dispatcher-tells-the-driver.md)). No
app turns a grant into a speed.

Each locomotive has a **speed curve**, measured as it runs, so a speed in km/h
is the same on every one of them
([rails49/.github#90](https://github.com/rails49/.github/issues/90)).

A decoder runs straight-through: its own momentum, speed table and switched
modes are off, so it passes each fraction `layout` writes to the motor on a
straight line from stop to its top speed. control sets that top speed to a
little above the locomotive's maximum speed, from the passes ordinary running
gives, when a person asks for it in the stock view (GLOSSARY.md, **Decoder
setup**). Momentum and the speed curve stay control's
([ADR-0099](adr/0099-the-speed-table-lives-in-control.md),
[rails49/.github#116](https://github.com/rails49/.github/issues/116)).

## Approach

The app does not talk to hardware. It talks to the **layout interface**: sensor
readings come in, turnout, signal and throttle commands go out. Which hardware
sits behind it is irrelevant to this app — the interface assumes only that
individual turnouts can be aligned, individual signals lit, and individual
trains throttled.

The interface has two bindings, and they are **ranked**. A physical railroad is
the normative one: the interface is shaped by what real track, real detectors
and real locomotives can do, and where the two bindings could differ the
physical railroad decides even at cost to the simulator. The **simulator** is
the second binding. It is useful for testing and for evaluating a layout before
it is built, may grow as elaborate as those uses need, and stays confined to
its own app rather than shaping the contract
([ADR-0030](adr/0030-the-physical-railroad-is-the-normative-binding.md)).

The layout interface also owns time
([ADR-0009](adr/0009-layout-interface-owns-time.md)) and is the only part that
knows how a locomotive actually behaves: told to take a train into a block, it
is what throttles up, watches the detector and stops. Under the
simulator travel time is a pair of fixed delays of the simulator's own; on a
physical railroad transits take as long as they take
([ADR-0047](adr/0047-the-dispatcher-grants-on-events-and-the-boundary-leaves-the-contract.md)).

The layout interface passes on what each sensor reads once the reading has
stood, `occupied` for the confirm time and `clear` for the clear hold, drives
trains and stops them. It keeps no record of which block is
occupied: that is the lock table's. The simulator reports sensor readings at
block ends, as the physical railroad does, and nothing else.

A railroad may be set to run **without sensors**, for the time its sensors
are not installed or not working. Sensor readings are then ignored. A request
locks its whole route and sets its points when it starts, and a person drives
the train with a throttle. The route stays locked until the person says where
the train is: arrived in its destination block, not left its block, or in a
block they name. The lock table still keeps two routes that share track from
being set at once. What a sensor would have shown is the person's word, and a
wrong word is not guarded.

### What the app is assumed to be told

Everything above assumes the layout interface tells the truth: that a detector
reporting `occupied` is right, and that points told to throw have thrown.
Collision safety rests on that, since the lock table keeps two trains apart
only if the track the dispatcher thinks it set is the track that is there. A
physical railroad guarantees neither. Points fail to throw and report nothing,
so a route that failed to set looks correct
([ADR-0017](adr/0017-turnout-position-is-inferred-by-the-panel.md)). A decoder misses its
packet, a locomotive stalls, or someone lifts a train off the track by hand.
Collision safety is the property that matters when these happen, and it is the
one the current argument does not cover.

Failures come in four kinds, and what each takes out of use and what resumes
it is the org's
[OPERATING.md](../../docs/OPERATING.md):

1. **On the railroad, observed:** a failure that is seen takes only what it
   names out of use and the rest runs, except that the station's link down, or a
   trip of the last powered district, takes everything out of use.
2. **In control's own picture:** a broken lock-table rule or a software bug
   drains the railroad, and a person turning power on acknowledges it.
3. **The controller silent:** when `layout`, the broker or the box stops,
   something off the box cuts track power.
4. **Not observed:** a wrong reading, a point that did not throw or a hand that
   moved a train is not guarded, and the consequences are accepted.

The fourth kind is the set assumed perfect, and that is a decision rather than
an oversight.

**The operator is assumed to leave the railroad to the app**, and that is a
decision of the same kind. The app is correct about the railroad it is told
about, and a person can change the steel without saying so. Some of that it
sees. A sensor's reading is judged when it changes to `occupied`, and the
answer is kept ([#1492](https://github.com/rails49/control/issues/1492)). A
reading on a sensor of block B is explained when one of these holds:

1. A move still followed expects that sensor, and the order of the move's
   sensors ([Dispatching](#dispatching)) allows it.
2. A throttle holds a train that occupies B: a person backing a train at a
   platform.
3. A train occupies B, came into it by a move, and the sensor is that move's
   far sensor: where the train stands or will stand.
4. A train occupies B, came into it by a move, the sensor is that move's entry
   sensor, and the train's tail has not been seen in.
5. A train occupies B, was placed there, and has not left B since. Nothing
   says where in the block it stands, so it explains both sensors. A train
   adopted at a restart, and one left by a change of `without_sensors`, count
   as placed.
6. B is residue of a removal, or is at either end of a transit a train is
   recorded on with no move behind it, as a restart or a change of
   `without_sensors` leaves it.

A lock held ahead explains nothing. A reading that is already `occupied` when
the dispatcher starts, or when a sensor returns from `unknown`, is explained by
any train that occupies B or has the move into it outstanding. A block that
reads `occupied` where no train occupies it, no move enters it and line 6 does
not hold is judged by that rule too, whatever explained its reading when it
came: the train that did has left B, been placed elsewhere or run without
sensors.

Otherwise the reading is unexplained and B is **disputed** until that sensor
reads `clear` or a train is placed in B. A disputed block is named for a
person to walk, and no train is sent into it, whoever holds it ahead. It can
be a block a train occupies, and that train is granted no move out of it. The
others run ([#1154](https://github.com/rails49/control/issues/1154)). Where
B is the block a train is granted into and the train's nose is known to be
short of the sensor it leaves by, the move is taken back: the train stops at
its own block's far sensor, keeps its route and its locks, and is granted the
move again when B is no longer disputed
([BUS.md](../../bus/docs/BUS.md#layout), `withdraw_wanted`). So a hand over the layout stops
no train at once, bar a train whose nose comes into a block while the hand is
over that block's far sensor: `layout` stops it there, and gives it its speed
back when the sensor reads `clear`. A hand's disputes end when it leaves. A
`clear` reading never contradicts a train, since both sensors of a block read
`clear` with a train between them.

A dispute under a train that stands on the sensor whose reading is
unexplained does not end by itself: the train keeps that sensor from reading
`clear`. A person ends it by removing the train and placing it again, and the
removal drops the train's leading end.

Most of it it cannot see, and none of this is guarded:

- A train lifted off, or pushed off its sensor, without the UI being told. It
  stays in the table and is granted its moves. The first sign is a train that
  does not arrive, or an `occupied` reading somewhere else.
- A train reversed on a throttle after its nose has passed a sensor and before
  its tail has. The readings are those of a short train that came in whole, so
  the table has it in the block and releases the transit it stands on.
- Cars left between sensors.
- A train whose entry sensor goes `unknown` as the train passes it, whose far
  sensor then goes `unknown`, and whose entry sensor returns `clear` having never
  read it. It is given its speed back, and nothing but the overdue stop stops
  it: the far sensor returning is out of order, the nose not having been seen
  in.
- A sensor that reads `clear` between two cars of a passing train for the
  clear hold, which ends the move early. From the moment a train's nose
  reaches the point a sensor watches until its tail has left it, no `clear`
  lasts as long as the clear hold.
- A train driven from a throttle the app does not know about.
- Something on the entry sensor of the block a train is granted into. It reads
  as that train's nose coming in, unless the nose is known to be short of the
  sensor the train leaves by ([Dispatching](#dispatching)). A train placed in
  its block is not known to be short. Nor is one whose exit sensor has read
  `occupied` since its nose came in, whatever made that reading
  ([#1492](https://github.com/rails49/control/issues/1492)).
- Something on the far sensor of the block a train's nose is in. It reads as
  the train reaching that sensor. A train with no move out of that block is
  stopped where it is by `layout`. Where the whole train is not yet in, the
  dispatcher's move ends there, and the request where that block is the last.
  Nothing is released: the train keeps what its tail has not been seen to
  leave ([#1492](https://github.com/rails49/control/issues/1492)).
- A train stopped by a false reading of its block's far sensor, with its tail
  past the sensor of the block it left and still on the turnout. The table and
  the readings are those of a long train standing clear of the turnout, so it
  is granted a transit that conflicts with the one it stands on
  ([#1504](https://github.com/rails49/control/issues/1504)).
- An entry sensor report shorter than `layout`'s confirm time. `layout` takes
  it as the nose coming in and stops the train at the block's far sensor. The
  dispatcher, which reads only a level that has stood, takes that far sensor's
  reading as out of order: the move never ends and the block stays disputed
  until the train is removed and placed again
  ([#1497](https://github.com/rails49/control/issues/1497)).
- An exit sensor report shorter than `layout`'s confirm time. `layout` counts
  it, so its nose is no longer known to be short of that sensor. The
  dispatcher, which reads only a level that has stood, does not: the train's
  reading at the next block's entry sensor is out of order and disputes that
  block, and the move is asked back and not given
  ([#1492](https://github.com/rails49/control/issues/1492)).
- A sensor that gives no report as a train passes it. Only the overdue stop
  stops the train
  ([#1492](https://github.com/rails49/control/issues/1492)). A missed entry
  sensor makes the far sensor's reading out of order: it stops no train and
  is no arrival, and the train runs on into a block it was not granted. A
  missed far sensor of the block a train leaves, at `layout`, makes the next
  block's entry reading out of order for `layout` too, so the train is not
  stopped at that block's far sensor.
- A dispatcher restart after a move was taken back for a dispute and before it
  is granted again. The `align` the dispatcher sends again for its transit
  with the second grant is lost, so the train stays at its own block's far
  sensor
  ([#1499](https://github.com/rails49/control/issues/1499)).

Asking for power off with a train in hand is a user error it does not guard
(`GLOSSARY.md`, **Moving**).

What that costs is correctness, not liveness. A consumer never raises on what
it reads (bus's [BUS.md](../../bus/docs/BUS.md), rule 4) and an unexplained
reading is handled rather than
thrown, so nothing here makes the app fall over. The lock table stops
describing the steel, and collision safety is the property that rests on it.

Placing and lifting stock by hand is not the deviation. It is how stock joins
an evening and how every session starts
([ADR-0039](adr/0039-a-train-may-be-off-the-layout.md)), and it ends with a
person confirming a placement. A removal keeps the track under any sensor that
still reads `occupied` until that sensor reads `clear`
([ADR-0069](adr/0069-a-train-comes-off-while-running-and-its-track-opens-when-it-reads-clear.md)).
The deviation is moving a train the app believes is somewhere else, or driving
one it does not know is moving.

### What the system does not do

- **Prove deadlock freedom mechanically.** A written argument is the bar
  ([SAFETY.md](dispatcher/SAFETY.md#rigor)).
- **Plan for a collision.** A driver can go through a stop signal as a car can run
  a red light, and a collision can follow. The system does not model rogue
  operation and has no mechanism to prevent it. An asleep driver who does not
  stop a train causes an accident on a real railroad too.
- **Share a model catalogue between railroaders.** The catalogue is one local
  database for the installation, shared between one owner's railroads and no
  further ([#199](https://github.com/rails49/control/issues/199)).
