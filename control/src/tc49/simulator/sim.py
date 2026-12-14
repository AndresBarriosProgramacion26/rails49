"""Simulator: the second layout interface binding, a discrete-event engine.

Commands in, observations out, plus ownership of time (SYSTEM.md, layout
interface; ADR-0009, ADR-0047). The commands it responds to,
`tc49/layout/align`, `tc49/layout/move`, `tc49/layout/power_wanted` and
`tc49/layout/settings_wanted`, are named for it rather than for whoever sends
them, and it never asks which component did: today the dispatcher sends two and
a page the rest, and nothing here would change if that moved. It names its commands
rather than filtering by prefix, which is the one exception rule 3 allows: a
`tc49/layout/#` filter would hand it back its own rows. It acts on a `move` only if that train
is standing at the transit's near end (ADR-0047): a stale redelivery
arrives after the train has left, so it is a no-op on state alone — no
clock, no stamp, no agreement between apps.

Everything the bus hands it is **read** and never trusted (#262, rule 4): the
`move` it acts on and the two placements that move steel without one. A leaf
names the component that answers for it and not the process that published
this frame — under MQTT the dispatcher and a page are each another
container — so a payload proves nothing, and a binding that raised on one
would be taken down by whoever published it, leaving the railroad running
without the thing that watches it. A frame that cannot be read is **dropped**,
silently and to the trace: this binding reports observations and answers
nothing, so a refusal would have nowhere to go even where a frame carried an
id (ADR-0034). The reading itself is `lib.payload`'s, and whether the names
it read name anything on this railroad is `lib.layout`'s.

It throws no points, so it lists a transit on `tc49/layout/state/set` as
soon as an `align` naming it arrives, and takes it off when a later `align`
gives one of its points another position (#1425).

It mimics what real trains do, with fixed delays standing in for travel
time, and publishes what the sensors at a train's block ends would read on
steel, on the row `layout` publishes (`state/settled/sensor`, #1170). For a
move out of block X through end `e`, into block Y through end `f`, started at
`t`, with `far` the end of Y opposite `f`:

- at `t`, `X.e` reads occupied;
- at `t + transit_s`, `Y.f` reads occupied: the head is in, and the train stands
  in Y for its next `move`;
- a clearing delay later, `X.e` and any other sensor of X last read occupied
  for this train read clear: the tail is past (ADR-0047);
- a clearing delay after that, `Y.f` reads clear, and then `Y.far` occupied
  where no later move of this train has started. A later move out through `f`
  holds `f` occupied instead, until its own tail is past.

A reading equal to the last one published for that sensor publishes nothing.
This binding has no train lengths, no roster and no notion of where a train
is inside a block, so the same two delays stand in for all of it. Both are
configurable, private to this app, and never on any topic (ADR-0030). No RNG:
transit times are fixed, so a run is reproducible by construction.

It answers the band's **power** presses as the layout interface does
(ADR-0070). It comes up `off`, and states on `state/power` the last `on` or
`off` it applied, having no hardware to report one, with `draining` held over
it from the press until `tc49/dispatch/state/moving` reads false; `off` is
applied at once (ADR-0078). The rule is `lib.power.TrackPower`'s, which the
layout keeps too. A `move` starts while the supply is on, which a drain
leaves it; one arriving while the supply is off is **kept**, as the layout
keeps it, and put back through the same checks when the supply is next on
(#863). A move under way follows the supply, as a train on steel does (#832): a drain leaves the supply
on, so it runs to its sensors, and while the supply is off its readings
wait, firing at ON with the time they had left — a train a cut left between
blocks finishes its move when the power comes back.

A move takes the same fixed delay at any speed: a delay this app chose is
not a distance divided by a speed, and pretending otherwise would put a
travel-time model in the one place ADR-0030 says the physical railroad
decides.

One event queue, ordered by (time, sequence), advances the run clock
(`bus.clock`), with the wait injected: batch (``run``) jumps the clock
to the next scheduled event and stops when the queue is empty — nothing is
pending and no train is rolling — or when everything queued waits on a
supply that is off; the event budget is a backstop against live-lock bugs only. Live (``run_live``, #69) sleeps the same spans on a
wall clock, polls for commands each period, and never terminates on
quiescence. The dispatcher cannot tell the modes apart: ADR-0009 stands,
and the same run leaves the same trace.

It says the **fast clock** as `layout` does, on `tc49/layout/state/clock`,
when it is built with one (`lib.clock_row`): read off the run clock and said
once a second of it, which is a real second live and a simulated one in
batch, so a replay stays byte-identical (ADR-0090, decision 1). It is no
event on the queue, so it never holds a batch run open. It stands while this
binding states power `off` and runs while it states `on` or `draining`, by
the rule `layout`'s clock keeps, which is the row's and not written here
(`lib.clock_row`, #1350).

Where each train stands is held in memory and goes with the process. On a
real railroad the steel is the persistence — the trains are simply still
there in the morning — and this binding stands in for the steel, so where
that memory lives in a container is open and on no topic: retained state
lives in the broker and nowhere else, and a placement is nothing the
inventory names (ADR-0030, ADR-0059 decision 3, `tc49/simulator/__main__.py`).
"""

import time
from collections.abc import Callable
from heapq import heapify, heappop, heappush

from bus.bus import Bus, Payload
from bus.clock import Clock
from bus.inventory import DRAINING, OFF, ON, device_topic

from tc49.lib.clock_row import FastClockRow
from tc49.lib.layout import Layout, block_of, opposite_end, transit_ends
from tc49.lib.loading import BUILT
from tc49.lib.payload import (
    Command,
    alignment,
    command,
    named_train,
    placement,
    wanted_settings,
)
from tc49.lib.power import TrackPower
from tc49.lib.settings import (
    ARRIVAL_ALLOWANCE_S,
    CLEAR_HOLD_S,
    CONFIRM_TIME_S,
    REPORT_DELAY_S,
    SCALE,
    SENSOR_SILENCE_S,
    THROTTLE_SILENCE_S,
    KeptInstallation,
    KeptSettings,
    said,
    taken,
)

CLOCK_S = 1.0
"""How often the fast clock is said, in seconds of run clock: once a real
second live, as `layout` says it, and once a simulated second in batch, so
the two runs say the same rows at the same stamps (ADR-0090, decision 1)."""

SETTINGS = "tc49/layout/state/settings"
"""The settings, said at each build and at once after a `settings_wanted`
(#1133, #1140)."""

UNKNOWN_SENSORS = "tc49/layout/state/unknown_sensors"
"""The sensors that are not reporting, said at each build and never changed:
this binding publishes the settled row itself and no report reaches it (#1148,
#1173)."""

OVERDUE = "tc49/layout/state/overdue"
"""The trains stopped for not arriving, said empty at each build and never
changed: this binding keeps the arrival allowance and times no move
(#1189)."""

SET = "tc49/layout/state/set"
"""The transits whose points are set, said empty at each build: this binding
throws no points, so it lists a transit as soon as an `align` names it, and
takes it off when a later `align` gives one of its points another position
(#1425)."""

SETTLED_SENSOR = "tc49/layout/state/settled/sensor"
"""What each sensor reads, the row `layout` publishes, said here as the steel
would have it so that nothing above can tell the bindings apart (#1170)."""

OCCUPIED = "occupied"
CLEAR = "clear"

# What a scheduled event is the passing of, one per step of the module
# docstring's list but the last, which is two, a later move dropping `_AT_FAR`
# alone. The sensor the event names gives the block.
_LEAVING = "leaving"  # the exit sensor reads occupied
_HEAD_IN = "head_in"  # the entry sensor reads occupied; the train stands
_TAIL_OUT = "tail_out"  # the block left reads clear
_PAST_ENTRY = "past_entry"  # the entry sensor reads clear
_AT_FAR = "at_far"  # the far sensor reads occupied

# One scheduled reading: fires at a time, in scheduling order among equals, and
# says what of which train passed which sensor.
_Event = tuple[float, int, str, str, str]  # (time, seq, what, train, sensor)


class Simulator:
    def __init__(
        self,
        bus: Bus,
        layout: Layout,
        clock: Clock,
        position: dict[str, str] | None = None,
        transit_s: float = 30.0,
        clear_s: float = 30.0,
        built: bool = True,
        fast: Callable[[], FastClockRow] | None = None,
        settings: KeptSettings | None = None,
        throttle_silence_s: float = THROTTLE_SILENCE_S,
        keep: Callable[[KeptSettings | KeptInstallation], None] | None = None,
        sensor_silence_s: float = SENSOR_SILENCE_S,
        arrival_allowance_s: float = ARRIVAL_ALLOWANCE_S,
        confirm_time_s: float = CONFIRM_TIME_S,
        clear_hold_s: float = CLEAR_HOLD_S,
        scale: str = SCALE,
        report_delay_s: float = REPORT_DELAY_S,
    ) -> None:
        """`layout`: the track this binding stands in for; what resolves a
        move's transit to the block its train must be standing in.

        `clock`: the run clock this binding advances and everything else only
        reads (ADR-0009).

        `position`: where the steel stands before anything has run, train to
        block, which is the harness's — a run built from a scenario document
        (`bench/runner.py`). A run an operator drives is given none: its steel
        arrives block by block as the dispatcher accepts each placement. A
        rebuild under the same railroad name is given the last build's, less
        any train whose block the new drawing lacks (ADR-0071).

        `transit_s` and `clear_s`: the fixed delays — head to the sensor it
        enters by, then tail past the one it left by, and then past the one it
        entered by.

        `built`: whether `layout` is what the railroad's drawing derives to,
        said on `tc49/layout/state/railroad` as the layout interface says it
        (ADR-0085, decision 4).

        `fast`: makes the fast clock, read off `clock`, said once each
        `CLOCK_S` of it from the run's start (ADR-0090), standing while this
        binding states power `off` (#1350). It is called once this binding
        has stated `off`, as `layout` makes its clock, so the row is handed
        no power row a process before this one left on a broker. A run given
        none says none, which is the research harness's: its traces are what
        they were.

        `settings`: the railroad's settings, said on
        `tc49/layout/state/settings` as the layout interface says them
        (#1133). None
        is the defaults, `lib.settings`'. This binding sends no point command
        and holds no throttle, so the point gap and the throttle silence are
        said and nothing here runs on them, nor on the sensor silence, the
        arrival allowance, the confirm time, the clear hold or the scale.
        `short_blocks` is said the same, routing on it being the dispatcher's
        (#1286), and so is `without_sensors`, acting on it being the
        dispatcher's too (#1316).

        `throttle_silence_s`: the installation's throttle silence, said
        beside the railroad's settings and run on by nothing here.

        `sensor_silence_s`: the installation's sensor silence, the same
        (#1149).

        `arrival_allowance_s`: the installation's arrival allowance, the same
        (#1188).

        `confirm_time_s` and `clear_hold_s`: the installation's confirm time
        and clear hold, the same (rails49/.github#88).

        `scale`: the installation's scale, the same (rails49/.github#90).

        `report_delay_s`: the installation's report delay, kept so that a
        setting a person changes keeps it. No `settings_wanted` changes it
        and this binding runs on nothing of it (#1847).

        `keep`: where a setting a person changes on
        `tc49/layout/settings_wanted` goes to be kept, the railroad's
        settings or the installation's, as `layout` hands them on (#1140).
        None keeps nothing, which is a batch run's.
        """
        self._bus = bus
        self._layout = layout
        self._settings = settings or KeptSettings()
        self._installation = KeptInstallation(
            throttle_silence_s,
            sensor_silence_s,
            arrival_allowance_s,
            confirm_time_s,
            clear_hold_s,
            scale,
            report_delay_s,
        )
        self._keep = keep
        self._clock = clock
        self._transit_s = transit_s
        self._clear_s = clear_s
        self._position = dict(position or {})
        self._events: list[_Event] = []
        # The run clock's next reading at which the fast clock is said.
        self._beat = clock.now
        self._seq = 0
        self._rolling: set[str] = set()  # trains between blocks, mid-move
        # The moves granted while the supply is off, one per train, each put
        # back through `_start` when it is next on (#863).
        self._kept: dict[str, Command] = {}
        # Per train, the sensors this binding last read occupied for it, in the
        # order they were read: what a hand lifting it clears (ADR-0069 decision
        # 7). A block a train was put in and never read occupied for has none
        # here. And what each sensor last read on the row: a reading equal to
        # that publishes nothing (#1170).
        self._sensors: dict[str, list[str]] = {}
        self._reading: dict[str, str] = {}
        # The word this binding last stated on `state/power`, the last `on`
        # or `off` it applied, and the run clock's reading when that supply
        # last went off: what the waiting events are moved later by when it
        # comes back (ADR-0070, decision 4).
        self._power = OFF
        self._supply = OFF
        self._cut_at = clock.now
        # How a power press is answered, the rule the layout keeps as well:
        # the word applied, and the moving row a drain ends on (ADR-0078).
        self._track_power = TrackPower()
        # The commands, subscribed **before** a word is published. A publish
        # is asynchronous where a subscribe waits to be acknowledged, so an
        # app that published first would be deaf for as long as its own
        # subscriptions took to land, and every one of these is an event that
        # nothing hands over a second time: a granted move, a hand's
        # placement (ADR-0059, decision 5).
        #
        # Simulated points are always aligned, so an `align` sets its transit
        # at once. The positions each listed transit asked for are kept, so a
        # later `align` that moves one of its points takes it off (#1425).
        self._set: dict[str, dict[str, str]] = {}
        bus.subscribe("tc49/layout/align", self._on_align)
        bus.subscribe("tc49/layout/move", self._on_move)
        bus.subscribe("tc49/dispatch/train_placed", self._on_placed)
        bus.subscribe("tc49/dispatch/train_removed", self._on_removed)
        bus.subscribe("tc49/layout/power_wanted", self._on_power_wanted)
        bus.subscribe("tc49/dispatch/state/moving", self._on_moving)
        bus.subscribe("tc49/layout/settings_wanted", self._on_settings_wanted)
        # Which railroad this binding stands in for, stated from the
        # constructor like the supply below: one broker runs one railroad and
        # a view needs to know which, and the binding of the layout interface
        # that is running is the one app bound to one (ADR-0059 decision 2,
        # as amended by ADR-0060). The name is the layout's own, which is the
        # name the store lists it under, and whether anything was built from
        # it rides along (ADR-0085, decision 4).
        bus.publish("tc49/layout/state/railroad", {"name": layout.name, BUILT: built})
        # Whether a train may move at all, stated from the constructor so a
        # joining client is served a value rather than left to read one out
        # of an absence (ADR-0032, ADR-0041). `off`, as the layout interface
        # comes up: a person presses ON, and the bench harness publishes
        # `power_wanted: on` before a run (ADR-0070, decision 2).
        bus.publish("tc49/layout/state/power", {"power": OFF})
        self._fast = None if fast is None else fast()
        # The railroad's settings, stated from the constructor as `layout`
        # states them on each build (#1133).
        bus.publish(SETTINGS, said(self._settings, self._installation))
        # No sensor is unknown, stated so a client on this binding is served
        # the value it would be served on `layout` (ADR-0032, #1148).
        bus.publish(UNKNOWN_SENSORS, {"sensors": []})
        # No train is overdue, said for the same reason (#1189).
        bus.publish(OVERDUE, {"trains": []})
        # No transit is set until an `align` names one (#1425).
        bus.publish(SET, {"transits": []})

    @property
    def position(self) -> dict[str, str]:
        """Where each train stands on this binding's steel, train to block:
        what a rebuild under the same name carries into the next one
        (ADR-0071), as the layout interface's own `position` is."""
        return dict(self._position)

    def _on_align(self, topic: str, payload: Payload) -> None:
        """Lists the transit the `align` names, and takes off each listed
        transit one of whose points it gives another position. Publishes only
        when the list changes; an `align` that cannot be read changes
        nothing."""
        aligned = alignment(payload)
        if aligned is None:
            return
        before = sorted(self._set)
        asked = {point.addr: point.position for point in aligned.points}
        self._set = {
            transit: points
            for transit, points in self._set.items()
            if all(
                asked.get(addr, position) == position
                for addr, position in points.items()
            )
        }
        if aligned.transit_id is not None:
            self._set[aligned.transit_id] = asked
        if sorted(self._set) != before:
            self._bus.publish(SET, {"transits": sorted(self._set)})

    def _on_settings_wanted(self, topic: str, payload: Payload) -> None:
        """A person set the settings from the Settings dialog, taken by the
        rule `layout` takes them by (`lib.settings.taken`, #1140): said at
        once on `state/settings` and each handed to `keep`, the gap with the
        railroad, the silences and the arrival allowance with the
        installation. A gesture the contract does not read is dropped whole
        (ADR-0034). Nothing here runs on the gap, the silences or the
        allowance."""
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

    def _on_moving(self, topic: str, payload: Payload) -> None:
        """Whether the dispatcher says a train is moving: what a drain ends
        on (ADR-0078), kept by `lib.power.TrackPower` as `layout` keeps it."""
        word = self._track_power.moving(topic, payload)
        if word is not None:
            self._apply(word)

    def _on_power_wanted(self, topic: str, payload: Payload) -> None:
        """A press on the one switch, `on`, `draining` or `off`, answered as
        the layout interface answers it (ADR-0070, ADR-0078): which press is
        applied, and when a drain ends, is `lib.power.TrackPower`'s."""
        word = self._track_power.answer(payload, self._supply)
        if word is not None:
            self._apply(word)

    def _apply(self, word: str) -> None:
        """The word the rule settled on. There is no hardware to report the
        supply, so the supply is the last `on` or `off` applied, which a drain
        leaves on, and `draining` stands over it until the drain ends (#752).

        The scheduled readings follow the supply, as a train on steel
        does (#832): a drain leaves it on, so a transit under way runs to its
        sensors. The supply going off stops them where they are, and coming
        back on moves each one later by the time it was off, so a transit goes
        on with the time it had left and the events keep their order (ADR-0070
        decision 4). Coming back on also starts the moves kept while it was
        off, each through `_start`'s checks again (#863).
        """
        supply = self._supply if word == DRAINING else word
        if supply != self._supply:
            if self._supply == ON:
                self._cut_at = self._clock.now
            elif supply == ON:
                waited = self._clock.now - self._cut_at
                self._events = [
                    (at + waited, seq, what, train, sensor)
                    for at, seq, what, train, sensor in self._events
                ]
                heapify(self._events)
            self._supply = supply
            if supply == ON:
                kept, self._kept = self._kept, {}
                for commanded in kept.values():
                    self._start(commanded)
        stated = self._track_power.stated(self._supply)
        if stated == self._power:
            return
        self._power = stated
        self._bus.publish("tc49/layout/state/power", {"power": stated})

    def _on_placed(self, topic: str, payload: Payload) -> None:
        """A hand lifted a locomotive and put it somewhere else (#152).

        The one thing that moves a train and is not a `move`. On a real
        railroad the steel simply is where the hand left it and nobody has to
        say so; the simulator stands in for the steel, so it has to be told,
        and `train_placed` is the dispatcher having accepted that it was.
        Without it the next `move` would start from the block the train used
        to be in and the sensors would describe a railroad nobody is on.

        The fact is read like any other payload, and one naming no block is
        dropped with the rest: `train_placed` never carries a null — a train
        taken off the layout is `train_removed`, which names the train alone
        (ADR-0039) — so there is no steel to stand anywhere.

        Its pending readings are forgotten, and it is no longer mid-move
        (#677): a head lifted short of the far detector never reaches it, and
        a tail lifted off the near one has nothing left to clear. Each sensor
        last read occupied for it reads clear, the steel having left it, as
        `_on_removed` has it: left reading occupied, the block would stand
        disputed with nothing to end it (#1154). That goes for the block it is
        put in as well: a hand has it, and no sensor here knows where in the
        block it was put.
        """
        placed = placement(payload)
        if placed is None or placed.block is None:
            return
        train = placed.train
        self._lifted(train)
        self._position[train] = placed.block

    def _on_removed(self, topic: str, payload: Payload) -> None:
        """A hand lifted a train off the layout (#170), in any run state
        (ADR-0069).

        The other half of `_on_placed`: the steel is no longer there, so the
        simulator forgets where it was, and stands in for the hand that took
        it (decision 7). Every sensor last read occupied for the train reads
        clear, and the readings it had scheduled for it are dropped — a head
        lifted short of the far detector never reaches it, and a tail lifted
        off the near one has nothing left to clear. A block the train was put
        in and never read occupied for reads nothing: no detector here ever
        said it was there.
        """
        train = named_train(payload)
        if train is None:
            return
        self._lifted(train)
        self._position.pop(train, None)

    def _lifted(self, train: str) -> None:
        """A hand has the train: it is no longer mid-move, nothing scheduled
        for it fires, and each sensor last read occupied for it reads clear."""
        self._rolling.discard(train)
        self._events = [event for event in self._events if event[3] != train]
        heapify(self._events)
        for sensor in self._sensors.pop(train, []):
            self._read(sensor, CLEAR)

    def _ends(self, commanded: Command) -> tuple[str, str] | None:
        """The two ends this move's transit joins, the one the train enters by
        and the one it leaves by: the second is the near end, whose block the
        train must stand in. None where this railroad has no such transit or
        that transit reaches neither end of the block named.

        The command states the connection and a bare transit and the layout
        names a transit qualified, so it asks with `Command.transit_id`.
        Either way the command names no block a train could start from —
        there is no track over that transit into that block — and neither is
        an error to raise on but a command with nowhere to go (rule 4).
        """
        return transit_ends(self._layout, commanded.into, commanded.transit_id)

    def _on_move(self, topic: str, payload: Payload) -> None:
        """One transit accepted: the train starts rolling and its readings are
        scheduled, as the module docstring has them. A move whose train is not standing at the transit's near end is stale
        — redelivered after arrival, mid-move, or overtaken by a hand's
        placement — and is ignored (ADR-0047). A command that cannot be read,
        or that names a transit this railroad does not hold, goes the same
        way: nothing rolls, and nothing raises. So does one whose transit
        reaches neither end of the block it says the train is entering
        (#276): that transit crosses no track to there, so the command names
        no near end to be standing at, and a train that happens to stand at
        one end of it is not being asked for a run this railroad can make.

        It is the supply that decides, not the word stated (#863): a drain
        leaves the supply on, so a move granted then starts as it does while
        `on` and the drain ends after it. While the supply is off the move is
        **kept**, not dropped — the dispatcher granted it before reading the
        `off`, and it holds the train in a crossing no sensor would end — and
        started when the supply is next on. It is kept before the checks,
        which are applied when it starts: a train taken off or placed
        elsewhere meanwhile fails them then and the move is dropped. A second
        `move` for the same train replaces the one kept."""
        commanded = command(payload)
        if commanded is None:
            return
        if self._supply != ON:
            self._kept[commanded.train] = commanded
            return
        self._start(commanded)

    def _start(self, commanded: Command) -> None:
        """The checks a move meets at the moment it starts, and the start: its
        train must stand at the transit's near end and not be rolling, which it
        is until its head is in. Every reading goes on the queue, the first as
        well, so a cut delays it with the rest (#832).

        The train leaves the move before it behind: it will not reach that
        move's far sensor, and it does not clear the sensor it is now going out
        by until its own tail is past."""
        ends = self._ends(commanded)
        if ends is None:
            return
        train = commanded.train
        entry, exit_ = ends
        if train in self._rolling or self._position.get(train) != block_of(exit_):
            return
        self._rolling.add(train)
        self._events = [
            (at, seq, what, each, sensor)
            for at, seq, what, each, sensor in self._events
            if each != train
            or not (what == _AT_FAR or (what == _PAST_ENTRY and sensor == exit_))
        ]
        heapify(self._events)
        now = self._clock.now
        head_in = now + self._transit_s
        tail_out = head_in + self._clear_s
        past_entry = tail_out + self._clear_s
        self._schedule(now, _LEAVING, train, exit_)
        self._schedule(head_in, _HEAD_IN, train, entry)
        self._schedule(tail_out, _TAIL_OUT, train, exit_)
        self._schedule(past_entry, _PAST_ENTRY, train, entry)
        self._schedule(past_entry, _AT_FAR, train, opposite_end(entry))

    def _schedule(self, at: float, what: str, train: str, sensor: str) -> None:
        heappush(self._events, (at, self._seq, what, train, sensor))
        self._seq += 1

    def _fire(self, event: _Event) -> None:
        """One sensor speaks. The head arriving is when the train's position
        moves and when it stops rolling and stands again. The tail clearing is
        when each sensor of the block left reads clear."""
        _at, _seq, what, train, sensor = event
        block = block_of(sensor)
        if what == _HEAD_IN:
            self._position[train] = block
            self._rolling.discard(train)
            self._read_occupied(train, sensor)
        elif what == _TAIL_OUT:
            for held in list(self._sensors.get(train, [])):
                if block_of(held) == block:
                    self._read_clear(train, held)
        elif what == _PAST_ENTRY:
            self._read_clear(train, sensor)
        else:
            self._read_occupied(train, sensor)

    def _read_occupied(self, train: str, sensor: str) -> None:
        held = self._sensors.setdefault(train, [])
        if sensor not in held:
            held.append(sensor)
        self._read(sensor, OCCUPIED)

    def _read_clear(self, train: str, sensor: str) -> None:
        held = self._sensors.get(train, [])
        if sensor in held:
            held.remove(sensor)
        self._read(sensor, CLEAR)

    def _read(self, sensor: str, level: str) -> None:
        """`state/settled/sensor`, where the level differs from the last, and
        for a name a topic can carry: a drawing may name a block with a
        wildcard, and a broker's client raises on one in a topic, which would
        take this app down over a block it can otherwise run (BUS.md, rule
        4)."""
        if self._reading.get(sensor) == level or "+" in sensor or "#" in sensor:
            return
        self._reading[sensor] = level
        self._bus.publish(
            device_topic(SETTLED_SENSOR, sensor), {"addr": sensor, "occupancy": level}
        )

    def run(self, event_limit: int = 100_000) -> None:
        """Batch: jump the clock event to event and stop at quiescence —
        nothing scheduled means nothing pending and no train rolling.

        It stops too where every queued event is waiting on a supply that is
        off: nothing can fire, and a batch run never presses `off`, so that
        case is only for safety.

        The fast clock, where there is one, is said at each whole `CLOCK_S`
        of run clock up to the last event, ahead of an event due at the same
        reading, as the live loop says it."""
        self._say_clock()
        self._bus.drain()  # the startup cascade: the scenario's requests all go in
        fired = 0
        while self._events and self._supply == ON:
            if self._fast is not None and self._beat <= self._events[0][0]:
                self._clock.advance(self._beat)
                self._say_clock()
                continue
            if fired == event_limit:
                raise RuntimeError(f"no quiescence within {event_limit} events")
            fired += 1
            event = heappop(self._events)
            self._clock.advance(event[0])
            self._fire(event)
            self._bus.drain()

    def run_live(
        self,
        period_s: float,
        sleep: Callable[[float], None] = time.sleep,
        stop: Callable[[], bool] = lambda: False,
        monotonic: Callable[[], float] | None = None,
    ) -> None:
        """The live loop: the same queue with the waits slept on a wall
        clock, cut to the next scheduled event so a sensor fires at the time
        batch mode stamps it. `period_s` caps a wait so commands arriving
        from the bus are drained while nothing is scheduled; `stop` is
        polled once per wait, and the deployed process sets it never and
        stops on a signal instead. No quiescence termination: an idle
        railroad keeps waiting until it is stopped.

        While the supply is off the scheduled events wait: a turn is the
        whole period, and nothing fires until a press brings the power back
        and moves them later by the time it was gone. A drain leaves the
        supply on, so they fire through it.

        A wait is cut to the fast clock's next beat as well, where there is a
        clock, so it is said on the run clock's seconds and a live run's rows
        are a batch run's.

        `monotonic` is a real clock, which the deployed process passes: a
        turn costs more than the wait it asked for, so after each wait the
        run clock is caught up to the real seconds since this loop began,
        and the fast clock is said once a real second rather than once a
        second of waits. Without one, which is the suite's, the run clock
        advances by the waits alone and a live run is a batch run."""
        began = None if monotonic is None else monotonic() - self._clock.now
        self._say_clock()
        self._bus.drain()  # the startup cascade: standing locks reach the trace
        while not stop():
            step = period_s
            if self._events and self._supply == ON:
                step = min(step, self._events[0][0] - self._clock.now)
            if self._fast is not None:
                step = min(step, self._beat - self._clock.now)
            sleep(max(step, 0.0))
            to = self._clock.now + max(step, 0.0)
            if monotonic is not None and began is not None:
                to = max(to, monotonic() - began)
            self._clock.advance(to)
            self._say_clock()
            while (
                self._supply == ON
                and self._events
                and self._events[0][0] <= self._clock.now
            ):
                self._fire(heappop(self._events))
                self._bus.drain()
            self._bus.drain()

    def _say_clock(self) -> None:
        """The fast clock said where a beat is due by the run clock, once
        however many were passed, and the next one set a `CLOCK_S` on from
        the one due, so the beats keep to the run's own seconds. The clock is
        no event, and a batch run ends at quiescence without waiting on it.
        It is said at each beat whatever the power is: while this binding
        states `off` the row stands and repeats the same time (#1350)."""
        if self._fast is None or self._beat > self._clock.now:
            return
        self._fast.say()
        self._bus.drain()
        while self._beat <= self._clock.now:
            self._beat += CLOCK_S
