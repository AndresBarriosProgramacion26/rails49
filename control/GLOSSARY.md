# Train Control

The words used in `control`, the software that schedules, dispatches and drives
trains on a model railroad. Words used in more than one rails49 repository are
in the [organisation's GLOSSARY.md](../GLOSSARY.md).
Each entry says what a thing is and links to the doc that owns it
([ADR-0025](../docs/adr/0025-each-fact-has-one-owner-and-an-adr-is-written-after-its-decision-has-run.md)).

## Language

### Layout

**Block**:
A section of track without turnouts where a train can park. It has two ends,
`A` and `B`, and a length, the distance between its two sensors
([LAYOUT.md](docs/store/LAYOUT.md#the-derived-layout)). Where occupancy
measures the block, the length is the one published on
`tc49/occupancy/state/block_lengths`, and it stands in place of the drawing's
from a train's next move into the block
([layout/README.md](docs/layout/README.md#what-it-reads-and-writes)).
_Avoid_: section, segment, track

**Passing speed**:
The fastest a train runs in a block, whatever its far signal shows, given per
block. It holds from the entry sensor until the train's front reaches the far
sensor. A block that gives none sets no limit.
_Avoid_: through speed, line speed

**Stopping speed**:
The fastest a train runs in a block whose far signal shows `stop` where it
started from standstill in that block, ran at or below the stopping speed
as its front came in or as the far signal went to `stop`, has no count of
how far it has run in it, or is on its way to a centered stop there; given
per block, and 30 km/h where the block gives none. Where the block's
passing speed is lower, the passing speed takes its place. It holds until
the train's front comes into another block, or the far signal goes to `stop`
with the train above it, and not where the far signal shows another aspect.
Any other train that enters such a block is not held to it.
_Avoid_: approach speed, caution speed

**Stop position**:
Where a train whose request ends in a block comes to rest, given per block:
`far`, at the far sensor, or `centered`, with the middle of the train at the
middle of the block. A train whose route goes on stops at the far sensor,
whatever the block gives, and so does a train as long as the block or longer.
A `centered` stop takes the train's length as measured at the entry sensor's
`clear`, not the roster's.
_Avoid_: stop mode, stopping point

**Creep speed**:
The low speed a train stopping at a far sensor runs at for the last few
centimetres before it, up to its arrival there.
_Avoid_: crawl speed, shunting speed

**Creep point**:
The point before a far sensor by which a train stopping at that sensor has
slowed to creep speed: 30 mm and 5% of the block's length before it.
_Avoid_: slow point

**Far stop**:
A stop with the train's front just past the block's far sensor: the train
slows at one rate from the entry sensor's report to creep speed at the creep
point, and is written `0.0` at its arrival at the sensor.
_Avoid_: signal stop

**Centered stop**:
A stop with the middle of the train at the middle of the block. Its target is
where the train's front stands then: the train brakes for the target and is
written `0.0` there.
_Avoid_: middle stop

**Final braking rate**:
The highest rate at which a train `layout` drives slows short of its far
sensor, to creep speed or to the target of a centered stop, the same at every
scale and no setting
([layout/README.md](docs/layout/README.md#the-traction-write)).
_Avoid_: emergency braking, stopping rate

**Speed limit**:
The fastest a train may run where its front is: in a block, the block's
passing speed or stopping speed; past the block's far sensor, the next
block's passing speed, or the train's maximum speed where that block gives
none. The app keeps a train it drives to it. A throttle shows it and
does not enforce it.
_Avoid_: allowed speed, max speed

**Role**:
What a block is for: a `station` is called at and left again, a `siding` holds
a train as long as it likes, and a `through` block is never a destination. It
is advice to the scheduler's generator about where to send a train, never about
where one may be ([GOALS.md](docs/GOALS.md#tracks)).
_Avoid_: transient (one letter from transit), type, category, purpose

**Admits**:
The set of train kinds a block takes. It is advice on the same terms as a role,
and nothing enforces it ([GOALS.md](docs/GOALS.md#tracks)).
_Avoid_: permits, allows, filter

**Terminal block**:
A block with only one connected end, derived from the connections rather than
declared. It can only start or end a route
([LAYOUT.md](docs/store/LAYOUT.md#the-derived-layout)).
_Avoid_: dead end, siding (a physical trailing track, usually a terminal block)

**Connection**:
What joins one end of each of one or more blocks, realized by zero or more
turnouts. It declares its named transits and which pairs of them are
`concurrent`; every other pair conflicts
([LAYOUT.md](docs/store/LAYOUT.md#the-derived-layout)).
_Avoid_: connector, node

**Transit**:
One named (end, end) pair through a connection. It is undirected, one transit
covering both directions of travel, and self-exclusive, so head-on use is
excluded without declaring anything
([LAYOUT.md](docs/store/LAYOUT.md#the-derived-layout)).
_Avoid_: route (the request-level path), path, crossing (as a noun for a
transit)

**Set**:
Of a transit: every point it needs has been written at the position it needs,
has had its point gap since that write, and, where the point is reported,
reports that position. A signal shows anything but `stop` only over a set
transit, and `layout` lists the set transits on `tc49/layout/state/set`
([#1425](https://github.com/rails49/control/issues/1425)).
_Avoid_: aligned, which is the request and not the result

**Signal**:
What stands at a block end and tells a driver whether to go and how fast. It
shows one aspect, set by the dispatcher, and an end nothing ever leaves carries
none ([DRAWING.md](docs/store/DRAWING.md#hardware-ids)).
_Avoid_: light, head, semaphore, distant

**Aspect**:
What a signal shows: `stop`, `caution` or `clear`, read off how far ahead the
dispatcher has locked
([DISPATCH.md](docs/dispatcher/DISPATCH.md#aspects)).
_Avoid_: indication, state, colour, signal (which shows the aspect), approach
(formerly)

**Lamp**:
One of a signal's lights, named for its colour: green, red or amber. An
aspect is a set of lit lamps, so no lamp is named for an aspect
([EDITOR.md](docs/ui/EDITOR.md#symbol-geometry)).
_Avoid_: bulb, light, LED, any aspect's name

### Drawing

**Drawing**:
The authored schematic of a railroad: symbols joined by wires through their
pins. It shows connectivity, not scale, and the layout is derived from it
([DRAWING.md](docs/store/DRAWING.md#what-a-drawing-is)).
_Avoid_: diagram, plan, track plan

**Valid drawing**:
A drawing the layout can be derived from. An invalid one is saved like any
other but nothing is built from it
([DRAWING.md](docs/store/DRAWING.md#what-a-drawing-is)).
_Avoid_: derives, does not derive, invalid layout

**Symbol**:
A drawing element that declares pins, transits between them, and which transit
pairs are `concurrent`: the shape of a connection, one level down
([DRAWING.md](docs/store/DRAWING.md#symbols)).
_Avoid_: element, tile, stencil

**Point**:
A motorised symbol: a turnout, a single slip or a double slip. It has one motor
and two positions ([DRAWING.md](docs/store/DRAWING.md#hardware-ids)).
_Avoid_: switch, turnout (one kind of point)

**Point gap**:
The time after one point command before the next point command goes ahead,
and before a transit it moved a point of is **set**: one per railroad, kept
with it and set from the Settings dialog ([SYSTEM.md](docs/SYSTEM.md)).
_Avoid_: point delay, throw interval

**Reported point**:
A point whose position the hardware reports. The drawing lists the reported
addresses
([ADR-0097](docs/adr/0097-a-reported-point-lies-where-device-point-says-and-a-train-waits-for-it.md)).
_Avoid_: feedback point, sensed point

**Arrival allowance**:
How long `layout` lets a move it drives run without arriving before it stops
the train and lists it on `tc49/layout/state/overdue`: one for the
installation, set from the Settings dialog ([BUS.md](../bus/docs/BUS.md)).
_Avoid_: timeout, deadline, expiry

**Position**:
What a point's motor is set to: `closed` or `thrown`
([DRAWING.md](docs/store/DRAWING.md#hardware-ids)).
_Avoid_: state, straight/curved, normal/reversed, leg (one way through the
symbol)

**Leg**:
One of a symbol's own transits, named on its kind: a turnout's `straight` and
`diverging`, a slip's `a`, `b` and `slip`. No kind's legs are named for its
positions ([DRAWING.md](docs/store/DRAWING.md#hardware-ids)).
_Avoid_: symbol transit, branch

**Way**:
The path a transit takes through a connection: the symbols it crosses and the
leg it takes through each. The layout keeps only its two ends and the points
along it ([DRAWING.md](docs/store/DRAWING.md#derivation)).
_Avoid_: path, walk, route (the request-level path)

**Pin**:
A connection point holding exactly two connections. A symbol pin takes one
wire, the symbol being its other connection, and a free-standing pin joins two
wires as a bend ([DRAWING.md](docs/store/DRAWING.md#pins-and-wires)).
_Avoid_: port

**Wire**:
The edge joining two pins. Its shape carries no meaning
([DRAWING.md](docs/store/DRAWING.md#pins-and-wires)).
_Avoid_: track, line, edge

**Terminal symbol**:
A one-pin symbol marking a deliberate track end, so a dangling pin always means
a mistake ([DRAWING.md](docs/store/DRAWING.md#pins-and-wires)).
_Avoid_: stop (the aspect), dead end

**Portal**:
A one-pin symbol paired by label with exactly one other portal. The pair joins
its wires as if directly connected and derives to nothing
([DRAWING.md](docs/store/DRAWING.md#portals)).
_Avoid_: connector, link (a participant's reach to its hardware)

**Junction**:
A connected group of non-block symbols declaring at least one transit. It
derives to exactly one connection, named by its members' `connection` or, for a
single symbol, by that symbol's own name
([EDITOR.md](docs/ui/EDITOR.md#junctions)).
_Avoid_: throat, node, cluster

**Joint**:
A way from one block end to another crossing no symbol that declares a
transit: one bare wire, or a chain of them through bend pins or a portal pair.
It derives to one connection with one transit, named on one of its own wires
([DRAWING.md](docs/store/DRAWING.md#a-wire-between-two-blocks)).
_Avoid_: gap, splice, bare wire (a joint may be several)

**Fixed wiring**:
Points and signals: the hardware an address reaches that stays where it was
installed, as against a locomotive's decoder. Its addresses are typed on the
drawing ([DRAWING.md](docs/store/DRAWING.md#hardware-ids)).
_Avoid_: accessories, infrastructure

**Widget**:
A text widget, a button or a toggle placed on the drawing. It has no pins and
the layout is not derived from it. Its typed name names its topic, and control
carries its payload without reading it
([ADR-0087](docs/adr/0087-a-widget-is-on-the-drawing-and-control-carries-its-payload-without-reading-it.md)).
_Avoid_: symbol, element, indicator, control

**Text widget**:
A widget showing the last text posted on its topic, or its default text until
something is posted
([ADR-0087](docs/adr/0087-a-widget-is-on-the-drawing-and-control-carries-its-payload-without-reading-it.md)).
_Avoid_: label, display, readout

**Button**:
A widget that sends its payload once each time a person presses it
([ADR-0087](docs/adr/0087-a-widget-is-on-the-drawing-and-control-carries-its-payload-without-reading-it.md)).
_Avoid_: trigger, action (a gesture)

**Toggle**:
A widget with two positions, on and off, each with its own payload. Its topic
keeps the payload of the position last pressed
([ADR-0087](docs/adr/0087-a-widget-is-on-the-drawing-and-control-carries-its-payload-without-reading-it.md)).
_Avoid_: switch (a point), lever

### Stock

**Model**:
What a product is, independent of any railroad that owns one: a name, a
scale, a length, a kind, whether it has a decoder and what its functions are,
and optionally a photo and notes. Two railroads owning the same item share one
model ([LAYOUT.md](docs/store/LAYOUT.md#catalogue-schema)).
_Avoid_: type (reads as kind), class, product

**Car**:
One item a railroad owns: a model with zero or more fields overridden, its own
address where it has a decoder, and its own camera where it carries one. No
two cars on one railroad share either. A car stands in at most one train. A
locomotive is a car whose model's kind says so
([LAYOUT.md](docs/store/LAYOUT.md#roster-schema)).
_Avoid_: vehicle, item, wagon, rolling stock (the mass noun is stock)

**Function**:
Something a decoder turns on and off, numbered on the decoder and named per
model, such as a horn or the headlights. It is **latching**, on at
one press and off at the next, **momentary**, on only while the throttle's
button is held, or **off**, kept off by control and shown on no throttle, for
a function that changes how the decoder drives. The stock view calls the
first two *toggle* and *hold*.
_Avoid_: feature, effect, output

**Decoder**:
The electronics in a car that answers one address. The installation keeps one
record per address, shared by every railroad whose roster has a car at that
address.
_Avoid_: chip, loco file

**CV**:
A numbered setting kept in a decoder. It is written to the decoder at an
address wherever the car stands on the railroad, and read or written on the
programming track.
_Avoid_: configuration variable, register, parameter

**Programming track**:
A track where the decoder standing on it is read and written without an
address.
_Avoid_: service track, prog track

**Decoder make**:
The maker and family of a decoder, which says which CVs give straight-through
running and which sets its top speed. It is part of the decoder's record.
_Avoid_: decoder type, decoder model (a model is a product), profile

**Decoder setup**:
Writing a decoder's CVs so that it runs straight-through, with no momentum,
speed table or switched mode of its own, and so that its top speed is a
little above its maximum speed. A person starts it for one locomotive while
it stands, and it needs no run of its own.
_Avoid_: calibration, tuning, programming (writing any CV)

**Speed curve**:
How fast the locomotive at one address runs, in scale km/h, at each fraction
of its maximum, the same both ways. It is fitted from the passes timed as it
runs and is part of its decoder's record. Above the highest speed measured it
is assumed. A locomotive slower than 250 km/h at full runs slower than asked
there, and its stops fall short of the sensor. One faster than that runs
faster than asked there until its first pass.
_Avoid_: speed table (a decoder's own CV table), calibration (as a noun),
calibrated (a curve is measured up to a speed)

**Top speed**:
How fast a locomotive runs at full, read off its speed curve. A train runs
at most at the lowest top speed of its locomotives.
_Avoid_: maximum speed (the prototype's)

**Maximum speed**:
The fastest a locomotive's prototype may run, given by its model and
overridden on a car. A train's is the lowest of its locomotives'. Where no
block's speed limit holds, a train runs at its maximum speed, no faster than
its top speed. A throttle may run a train up to 120% of it, rounded up to a
multiple of 5 km/h; `layout` never drives one above it.
_Avoid_: top speed (what the decoder gives at full), line speed

**Full-power speed**:
The speed above which a locomotive's pull is limited by its power instead of
its wheels' grip, so above it the locomotive gains speed more slowly the
faster it runs. Given by its model as a share of its maximum speed and
overridden on a car.
_Avoid_: changeover speed, base speed

**Pass**:
One run of a train with one locomotive through a block at one steady speed,
timed between the block's two sensors. Each pass is one measurement in the
record of that locomotive's decoder.
_Avoid_: calibration run, timed run, lap

**Camera car**:
A car that carries a camera. A throttle holding a train the camera car is in
shows the camera's live picture. The roster holds the URL of the camera's
MJPEG stream ([LAYOUT.md](docs/store/LAYOUT.md#roster-schema)).
_Avoid_: camera train, video car

**Catalogue**:
The models an installation knows, one set for every railroad in the store
([LAYOUT.md](docs/store/LAYOUT.md#catalogue-schema)).
_Avoid_: library (the symbol library), roster (which holds cars), inventory

**Kind**:
What a model is, `locomotive`, `passenger`, `freight` or `special`, and what a
train is, derived from the cars it hauls. A train's kinds are a different list,
with `mixed` and `light engine` and without `locomotive`
([LAYOUT.md](docs/store/LAYOUT.md#roster-schema)).
_Avoid_: type, class, category

**Train**:
An ordered list of cars, moving or parked as a unit, with a priority. Its
length and kind derive from its cars, and a railroad keeps it between sessions
([LAYOUT.md](docs/store/LAYOUT.md#roster-schema)).
_Avoid_: consist

**Train colour**:
The colour a train's route and marks wear on the panel: one of a fixed list, kept with the train ([LAYOUT.md](docs/store/LAYOUT.md#roster-schema)).
_Avoid_: route colour

**Orientation**:
Which way round a car is coupled in its train. With the train's facing and
leading end it gives a direction on the track
([LAYOUT.md](docs/store/LAYOUT.md#roster-schema)).
_Avoid_: direction, facing (the train's, about its block)

**Priority**:
Where a train's new request goes in the list of waiting requests: after every
request of the same or a higher priority, lowest number highest
([GOALS.md](docs/GOALS.md#dispatching)).
_Avoid_: rank, class, weight

**Roster**:
The cars a railroad owns and the trains made up from them, kept beside its
drawing. A car on it is known, which is separate from a train being placed.
Also the name of the pane that draws it
([LAYOUT.md](docs/store/LAYOUT.md#roster-schema)).
_Avoid_: closet, fleet, inventory

**Placed**:
Of a train: present in the dispatcher's `block_of`, standing in that block and
holding its standing lock. A person drags the train from the roster into a
free block, then puts its cars there. A train that is not placed is off the
layout, an ordinary state rather than a fault. Only a placement puts a train
on the layout and only a removal takes it off: no sensor reading does either
([SYSTEM.md](docs/SYSTEM.md#dispatcher)).
_Avoid_: closet, positioned, not on the layout (say off the layout)

**Free block**:
A block no train is placed in, with no lock on it, and on no active train's
remaining route. Only a free block takes a placement
([ADR-0080](docs/adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)).
_Avoid_: empty, clear (a sensor reading), vacant, unlocked

**Facing**:
The way a parked train goes next, written as the run it would make across its
block, `A-to-B` or `B-to-A`: a train facing `A-to-B` departs through B. The
panel's arrow shows it. A request and a throttle's Forward send the train that
way. Turn around changes it with the train left on the track. It is the
scheduler's state, not the dispatcher's
([SYSTEM.md](docs/SYSTEM.md#scheduler)).
_Avoid_: direction (ambiguous with travel direction), logical direction,
heading, orientation, the bare end letter (formerly)

**Leading end**:
Which end of a train goes first when it runs the way it faces: `head`, the
first car of its roster entry, or `rear`. A positive speed moves a train head
first, so a train led by its rear is written the reverse speed. Turn around
changes it together with the facing. A person changes it alone for a train put
on the track the other way round. Nose and tail name the ends as the train
faces now, head and rear the ends as the roster lists them.
_Avoid_: hardware direction, motor direction

**Propelled**:
Of one move: out of the end a train's nose points away from, pushed rather
than pulled. It is an ordinary movement, not an error
([layout/README.md](docs/layout/README.md#the-traction-write)).
_Avoid_: reversing (turning round at rest), backing, shunting, pushed (as a
noun)

**Driving mode**:
Who drives the trains, set for the whole railroad: `manual`, where people
drive every train from throttles, or `automatic`, where the app drives every
train no throttle has taken. The railroad comes up `manual`
([ADR-0079](docs/adr/0079-the-railroad-has-one-driving-mode-and-a-train-one-throttle.md)),
and track power going `off` sets it `manual`
([#1848](https://github.com/rails49/rails49/issues/1848)).
_Avoid_: hand control, taken over, mode (alone), auto

**Throttle**:
The control a person drives one train with: a panel of the throttle view whose
commands ride the bus as gestures that take a train, keep it held, turn its
speed, brake it while its brake is held, switch shunting on and off and switch
its functions. A throttle holds at most one train, and at most
one throttle holds a train, which it drives at any time, granted move or not.
Released, the train stops in manual driving mode; in automatic it keeps its
speed until its move ends, and is driven on if it stands
([THROTTLE.md](docs/ui/THROTTLE.md), ADR-0089).
_Avoid_: cab, controller, regulator, traction (what a decoder does with a
speed), driver (an app)

**Reverser**:
A throttle's forward/reverse switch. Forward drives the train nose-first,
reverse tail-first. It turns neither the train's facing nor any car's
orientation. The throttle offers it only while the train stands with the
lever at 0.
_Avoid_: direction, direction switch

**Momentum**:
The gradual change of a train's speed towards what its throttle or its grant
asks, made by control. A train speeds up at its locomotives' acceleration up
to their full-power speed and more slowly above it. It coasts to a lower speed
its throttle's lever asks. It slows down at its locomotives' deceleration
while its throttle's brake is held, and where control drives it. In shunting
it speeds up and slows down at shunting's two rates, the same for every train,
and does not coast. A stop control makes on its own is at once, bar the
braking to a centered stop's target, and so is the throttle's stop button. A
train in a far stop slows more gently than its deceleration where the block is
long enough. It brakes harder only to reach creep speed in a block too short
for its deceleration, or to stop at the block's centre. Decoders run with none
of their own.
_Avoid_: inertia, ramp

**Coasting**:
A train losing speed towards a lower speed asked, at the coasting rate, with
no brake.

**Coasting rate**:
The rate of coasting, the same for every train.

**Brake**:
A throttle's button that slows its train at the train's deceleration while
held.

**Shunting**:
A throttle's switch for moves at low speed. The lever tops out at the shunting
speed and the train follows it with little momentum.
_Avoid_: shunting mode

**Shunting speed**:
The fastest a throttle runs a train in shunting.

### Dispatch

**Request**:
An order to deliver a train out through one end of its block and in through
one of a set of arrival ends. It ends by arrival, by rejection or by
cancellation. A train's later request starts where its earlier one ends, so
two in a row send a train by way of a block. The waiting requests are a list
in the order the dispatcher serves them, and a person can cancel or reorder
any request that has not started
([DISPATCH.md](docs/dispatcher/DISPATCH.md#semantics)).
_Avoid_: order, job, working (kept only in the sweep's stored data), schedule
(a timetable's), run, trip

**Departure end**:
The end of its block a train leaves through on a request, written `<block>.A`
or `<block>.B`. It, and not facing, is what the dispatcher routes from
([DISPATCH.md](docs/dispatcher/DISPATCH.md#requests)).
_Avoid_: leaving end, origin end, exit

**Arrival end**:
One acceptable ending for a request: a block and the end the train enters
through, written `<block>.A` or `<block>.B`, or a bare `<block>` for either end.
A request names a set of them, all equally acceptable
([DISPATCH.md](docs/dispatcher/DISPATCH.md#requests)).
_Avoid_: destination (a request has no single one), arrival side, platform

**Route**:
A train's full path for a request: an alternating sequence of blocks and
transits, fixed when the train starts moving. It is a strict pass-through and a
simple path ([DISPATCH.md](docs/dispatcher/DISPATCH.md#semantics)).
_Avoid_: itinerary, journey, plan

**Lock**:
An exclusive claim on a block or transit by one train. Every train always holds
the lock on the block it stands in, its standing lock. A lock is on a block or
transit its train occupies, or on one it holds ahead
([DISPATCH.md](docs/dispatcher/DISPATCH.md#locking)).
_Avoid_: reservation, allocation

**Occupied**:
Of a block or transit: a train is on it, by the lock table. It stays occupied
until that train's tail has been seen to leave. Of a sensor: what it reads
while something is at the point it watches. A block or a transit does not read
anything ([GOALS.md](docs/GOALS.md#dispatching)).
_Avoid_: a block reads occupied, a block reads clear, vacated (a block or
transit is released)

**Committed**:
Of a resource: on the part of a chosen route still ahead of its train, with no
lock on it yet. Of a route: chosen, and so fixed
([DISPATCH.md](docs/dispatcher/DISPATCH.md#locking)).
_Avoid_: planned, plan, pending (a request pends, a resource does not)

**Lit**:
Of a transit: locked or committed, as the run view draws it. Of a point: on a
lit transit ([PANEL.md](docs/ui/PANEL.md#what-it-shows)).
_Avoid_: reserved, highlighted

**Power**:
The railroad's one switch a person sets: `on`, `draining` or `off`. While `on`
the dispatcher routes waiting requests as soon as it can; otherwise it
routes nothing and they wait. The railroad comes up `off`
([ADR-0078](docs/adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md)).
_Avoid_: run, go, hold, held, running (all formerly), track supply (what `on`
and `off` switch)

**Drain**:
The ordinary way from `on` to `off`: nothing new starts, every moving train
stops in the next block and keeps its route, and the track supply goes off
when none is moving. A person turning power back on ends it
([ADR-0078](docs/adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md)).
_Avoid_: shutdown, wind-down, quiesce, finish the route (formerly)

**Moving**:
Some train has a move between its grant and its entry sensor clearing or its far
sensor reading occupied, or a restored crossing, so cutting the track supply now
would strand it. A train standing in a block, at a signal partway along its route
or anywhere else, is not moving, nor is one no throttle holds that `layout` has
stopped with both its sensors `unknown`. Nor is one `layout` has stopped for not arriving within its
allowance and lists on `state/overdue`: it stands until it arrives, a throttle
takes it, or it is placed or removed. While the railroad runs **without
sensors** nothing is moving. It is a
boolean beside power, not a fourth value
([SYSTEM.md](docs/SYSTEM.md#dispatcher)).
_Avoid_: busy, in motion, rolling, quiet, still (say not moving)

**Overdue**:
Of a train: stopped by `layout` because its move did not arrive within the
arrival allowance, and listed on `tc49/layout/state/overdue` until it arrives, a
throttle takes it, or it is placed or removed. Its route and locks stay held, and
nothing retries ([BUS.md](../bus/docs/BUS.md)).
_Avoid_: late, stalled (one cause), timed out, expired

**Cancellation**:
A request ended without the train arriving, because a person cancelled it,
placed the train somewhere, or turned **without sensors** on or off, which ends
every request. The reason is `revoked`, `removed` or `displaced`
([SYSTEM.md](docs/SYSTEM.md#dispatcher)).
_Avoid_: abort, kill, delete, revoke (one of the three reasons), rejection
(which refuses a request before it is queued)

**Disputed**:
Of a block: it has an **unexplained reading**, at every power value. It can
be a block a train occupies. The set points a person at each block and
resolves nothing. No train is sent into a block on it, and a train that
occupies one is granted no move out of it. While the railroad runs **without
sensors** no block is disputed
([GOALS.md](docs/GOALS.md#what-the-app-is-assumed-to-be-told)).
_Avoid_: mismatch, discrepancy, error, conflict (two transits that may not be
in use at once)

**Unfit**:
The trains the last rebuild of the railroad under the same name took off the
layout, each with its block and why: the block is gone or too short
([BUS.md](../bus/docs/BUS.md#dispatch)).
_Avoid_: invalid, orphaned, disputed (a placement against the detectors)

**Unexplained reading**:
A sensor reading `occupied` that no train explained when the reading came. It
stays unexplained until the sensor reads `clear`, or until a train is placed in
its block. It puts the block on **Disputed** for a person, and the rest keeps
running. A `clear` reading is never one. What explains a reading is in
[GOALS.md](docs/GOALS.md#what-the-app-is-assumed-to-be-told).
_Avoid_: unexpected sensor, stray reading, phantom occupancy, false positive
(one cause of such a reading)

**Out of use**:
The [org glossary](../GLOSSARY.md)'s word. Here: a block the dispatcher grants nothing into while a failure holds on it. A sensor `unknown` stops grants into, out of and through its block (#1152). A dispute stops grants into its block (ADR-0077), and out of it for a train that occupies it (#1492). What resumes use is the org's [OPERATING.md](../docs/OPERATING.md). While the railroad runs **without sensors** no block is out of use.
_Avoid_: blocked, disabled, failed

**Without sensors**:
Of a railroad: its setting `without_sensors` is on. The dispatcher ignores sensor readings, locks the whole route of a request when the request starts, sets its points, and grants no move. A person drives each train with a throttle and says where it is: arrived, not left its block (a cancel), or in a block they name (a placement). Off by default and kept with the railroad
([GOALS.md](docs/GOALS.md#approach)).
_Avoid_: manual (the driving mode), sensorless, test mode

**Active / idle train**:
A train is active while it has a committed route, launched and not yet
completed, and idle otherwise, whether or not a request for it is pending
([SAFETY.md](docs/dispatcher/SAFETY.md#state)).
_Avoid_: running/stopped, busy/free

**Sweep**:
The dispatcher's grant pass over the active trains and the whole request
list, in its order, run where the lock table or the waiting set changes
([DISPATCH.md](docs/dispatcher/DISPATCH.md#time-model)).
_Avoid_: grant phase (said of a beat), boundary, tick (formerly)

**Fast clock**:
The railroad's operating time. It runs at its speed-up from a start
time, both kept with the railroad, begins at the start time each time the
railroad is loaded, and counts days from 0: a time is a day and a time of
day, written `1d06:00`, and the band shows only the time of day. It stands while track power is off
and runs on from the time it stood at when power is on again, so a break in
operations pauses it. There is one for the railroad and every page shows the
same one. Nothing in the control path reads it
([ADR-0090](docs/adr/0090-layout-publishes-the-fast-clock-and-the-railroad-keeps-its-start-and-speed-up.md)).
_Avoid_: scale time, sim time, run clock (the trace's elapsed seconds), session
clock (the elapsed time the band showed before)

**Speed-up**:
How many fast-clock seconds pass in one real second: at 8, an hour of the
railroad's day takes 7.5 minutes
([ADR-0090](docs/adr/0090-layout-publishes-the-fast-clock-and-the-railroad-keeps-its-start-and-speed-up.md)).
_Avoid_: multiplier, rate, scale

**Time form**:
How a fast-clock time or length is written as text: `[<day>d]HH:MM`, with day
0 written without `0d`, so `06:00` and `1d06:00` are a day apart
([LAYOUT.md](docs/store/LAYOUT.md#timetable-schema)).
_Avoid_: time format

### Timetable

**Timetable**:
A railroad's named document of where its trains start and a list of entries in
time order. The scheduler releases each entry at its time on the fast clock,
and a person's drags are added to it while it records. It repeats every
`repeat` and never ends. A person stops it and starts it again: stopped, it
releases no entry and keeps its place and its time
([GOALS.md](docs/GOALS.md#scheduling)).
_Avoid_: schedule, time schedule, scenario (the test harness's document, which
has no times)

**Repeat**:
The time from a timetable's start to where it begins again, one day unless a
person sets another
([LAYOUT.md](docs/store/LAYOUT.md#timetable-schema)).
_Avoid_: period, cycle, interval

**Round**:
One run through a timetable's entries, numbered from 0. In round _n_ an entry
is due at its time plus _n_ × repeat
([SYSTEM.md](docs/SYSTEM.md#scheduler)).
_Avoid_: cycle, pass, iteration, day (a round can be shorter or longer)

**Entry**:
One row of a timetable: a time, a train, and either a set of arrival ends with
a dwell or a turn-round. It names no block the train leaves from. The scheduler
makes a request from it when it is due
([GOALS.md](docs/GOALS.md#scheduling)).
_Avoid_: request (what the dispatcher receives), working, trip

**Dwell**:
The least time, in fast-clock minutes, a train stands where an entry took it
before its next entry is released. It defaults to 0
([GOALS.md](docs/GOALS.md#scheduling)).
_Avoid_: stop (the aspect), wait, layover

**Start block**:
The block a train stands in when a timetable starts: after a load the block the
timetable names, after a stop the block the train stood in when the timetable
was stopped. Starting sends each train that stands in another block there by a
request ([SYSTEM.md](docs/SYSTEM.md#scheduler)).
_Avoid_: home, origin, start position

### Bus

**Topic**:
A named bus channel, `tc49/<component>/<leaf>`, declared by the component that
writes its events or answers its requests
([BUS.md](../bus/docs/BUS.md#the-bus)).
_Avoid_: channel, queue

**Event topic / state topic**:
Every topic is one of the two. An event topic carries facts that happened and
is never replayed; a state topic keeps its last value for late subscribers and
is marked in the path, `…/state/<name>` ([BUS.md](../bus/docs/BUS.md#the-bus)).
_Avoid_: retained message (the MQTT mechanism)

**Stamp**:
The `at` every state payload carries and no event payload does: the run
clock's reading when the value was published. It orders two values of one
topic within one run ([BUS.md](../bus/docs/BUS.md#the-bus)).
_Avoid_: timestamp, clock time, sequence number, counter, version

**Device vocabulary**:
The retained state topics naming one device each, in two halves: what a device
should do, under `tc49/layout/state/wanted/`, and what it is observed to do,
under `tc49/layout/state/device/`
([BUS.md](../bus/docs/BUS.md#device-vocabulary)).
_Avoid_: device layer, hardware topics, driver (an app)

**Address**:
The string a piece of hardware answers to, typed by whoever wired it. It names
no system, and on a device topic it is the trailing levels, repeated in the
payload as `addr` ([BUS.md](../bus/docs/BUS.md#device-vocabulary)).
_Avoid_: id (a link row's key), number, cab, dcc address, loco address,
suffix, path

**Traction**:
Moving a train: what a locomotive's decoder does with a speed, as against the
fixed wiring an address also reaches. A speed is signed for direction along
the track, and its magnitude is a fraction of the locomotive's maximum
([layout/README.md](docs/layout/README.md#the-traction-write)).
_Avoid_: throttle (a person's control), motive power, traction power (the track
supply)

**Sensor**:
A point near one block end being watched, `<block>.<end>`. A block has two,
and the drawing defines them. It reads `occupied`, `clear` or `unknown`, and
`unknown` until a report arrives and again once reports stop. A reading says
what is at the point, not what is in the block
([BUS.md](../bus/docs/BUS.md#event-inventory)).
_Avoid_: detector (what reports on it)

**Detector**:
Whatever reports on sensors, one or many. `control` does not ask which one sent
a report.
_Avoid_: camera (the device one kind is built on), block detector, sensor (the
block end watched)

**Confirm time**:
How long an `occupied` or `unknown` reading must stand before `control` ends a
move, disputes a block or lists the sensor on it. Slowing or stopping a train
does not wait for it. An installation setting.
_Avoid_: settling time, debounce

**Clear hold**:
How long a `clear` reading must stand before `control` acts on it. An
installation setting.
_Avoid_: settling time, debounce

**Link**:
Whether a participant can reach the hardware it drives, `up` or `down`. It is
published like any other device state and keyed by the id the publisher calls
itself ([BUS.md](../bus/docs/BUS.md#device-vocabulary)).
_Avoid_: connection (between blocks), health, heartbeat, status, system
(formerly, for the id)

**Enum**:
A field whose values are a closed set the contract names
([BUS.md](../bus/docs/BUS.md#payload-schemas)).
_Avoid_: word (formerly), status

**Command**:
An imperative event the layout interface executes: `align`, which sets a
connection to a transit, and `move`, which takes a train across a transit into
a block. They are the only imperatives on the bus
([BUS.md](../bus/docs/BUS.md#event-inventory)).
_Avoid_: instruction, cross (formerly, for `move`; the verb is fine)

**Gesture**:
What a person's action on a UI puts on the bus: a train and where to put it,
and nothing else. It is not a request: the scheduler adds the id and the
departure end ([SYSTEM.md](docs/SYSTEM.md#scheduler)).
_Avoid_: command (the layout interface's imperatives), request, click, action

**Request id**:
The identity the scheduler mints for a request, used to drop duplicates and to
tie a request's events together. It is opaque: uniqueness is the whole
contract ([SYSTEM.md](docs/SYSTEM.md#scheduler)).
_Avoid_: event id (there is no envelope id)

### Interruptions

Three failures that look alike and differ in who still holds the truth, and
three things beside them ([SYSTEM.md](docs/SYSTEM.md#interruptions)).

**Rejoin**:
A client reconnecting to a run that never stopped. Nothing was lost
([SYSTEM.md](docs/SYSTEM.md#interruptions)).
_Avoid_: reconnect (the socket, not the catching up), recovery

**Restart**:
The apps coming back up while the rails stayed as they were. The dispatcher's
lock table is lost ([SYSTEM.md](docs/SYSTEM.md#interruptions)).
_Avoid_: reboot

**Cold start**:
An app clearing the retained rows it owns and building them again, without the
process restarting ([SYSTEM.md](docs/SYSTEM.md#interruptions)).
_Avoid_: reset, reload (a page reload is a rejoin), reboot, restart

**Standing**:
An app that is up with no railroad
([SYSTEM.md](docs/SYSTEM.md#interruptions)).
_Avoid_: idle, waiting (the store's own retry), down, off (power)

**Recovery**:
Coming back after the layout lost power, when what was believed is suspect.
Trains come back where they were placed, and a person checks them against the
layout ([SYSTEM.md](docs/SYSTEM.md#interruptions)).
_Avoid_: restart, resync

**Emergency stop**:
Power straight to `off`, without a drain. A train between blocks stands
there, and carries on with its move when power is back `on`
([ADR-0078](docs/adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md)).
_Avoid_: e-stop, stop (the aspect), stopped (formerly a third track supply
value, with the track live)

**Railroad at rest**:
Every retained `tc49/layout/state/wanted/traction` row holding `0.0`. It is a
property of the commanded rows, never an observation of the steel
([SYSTEM.md](docs/SYSTEM.md#track-power)).
_Avoid_: at rest (of a train, standing still), idle, quiet

### Store

**Railroad**:
One person's railroad, filed under one name: a drawing, the roster of the
stock it owns, the scenarios drawn on it and the script its translator loads.
One broker runs one, the loaded railroad, named on
`tc49/layout/state/railroad` ([SYSTEM.md](docs/SYSTEM.md#asset-store)).
_Avoid_: installation (the box and its store), site, world, session (one run of
one railroad), layout (the interface app), active layout (say loaded)

**Backup**:
A commit of an installation's store, made by the app driving git over the
store root ([BACKUP.md](docs/store/BACKUP.md)).
_Avoid_: snapshot, save (one document written by the editor), sync, archive

**Restore**:
Putting the store back as a named backup held it, or bringing the latest
backup into an empty store
([BACKUP.md](docs/store/BACKUP.md#restoring)).
_Avoid_: revert, roll back, undo (the editor's, over one drawing), recovery
(where trains stand)

### Contracts

**Binding**:
One implementation of a contract that bus's
[BUS.md](../bus/docs/BUS.md) or [SYSTEM.md](docs/SYSTEM.md) defines. The
contract is the authority, and replacing a binding changes no app
([ARCHITECTURE.md](docs/ARCHITECTURE.md#bindings)).
_Avoid_: implementation, adapter, backend, driver (an app)

**Language binding**:
One binding per language, all of them kept
([ARCHITECTURE.md](docs/ARCHITECTURE.md#bindings)).
_Avoid_: port, sibling library, SDK

**Layout binding**:
A binding of the layout interface, one per thing that can run the track. The
physical railroad is the normative one, and the simulator conforms to it
([GOALS.md](docs/GOALS.md#approach)).
_Avoid_: backend, mode, target

**Invariant**:
A statement an ADR makes about what the bus shows: the retained values, and
what the messages so far have said. It holds once the messages in flight are
delivered. "While power is not `on`, every signal shows stop" is one
([ADR-0096](docs/adr/0096-invariants-are-stated-over-what-the-bus-shows-and-checked-in-tests.md)).
_Avoid_: rule (the rules 1–4 of bus's [BUS.md](../bus/docs/BUS.md) are the bus
contract), predicate, check

**Camera app**:
The app `camera`: it reads a camera car's picture and serves it on control's
origin
([ADR-0082](docs/adr/0082-the-camera-cars-picture-is-relayed-by-the-camera-app.md)).
_Avoid_: camera relay, camera server, picture service

**Photo camera**:
What answers `GET /camera/snapshot` with one picture, for a model's photo. No
app of this repository answers that route
([SYSTEM.md](docs/SYSTEM.md#asset-store)).
_Avoid_: camera app, snapshot service, photo app, camera (the device a
detector is built on)
