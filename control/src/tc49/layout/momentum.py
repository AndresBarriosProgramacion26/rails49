"""A train's speed under momentum (GLOSSARY.md, **Momentum**,
rails49/.github#90): the rates and speed curves a speed is read off, the
steps of a change of speed, a far stop (#1662) and a centered stop (#1663),
the traction writes and how far each train has run.

`Momentum` has no bus. It reads the run clock and never advances it
(ADR-0009); it reads the roster and the scale as they stand at each call; it
writes each speed through the `write` it is given; and it asks `ahead` which
stop `LayoutInterface` drives a train to. It reads no crossing, position,
aspect or block speed: the speed limit where the front is comes from
`LayoutInterface`, and the stops are worked out here from `Ahead`.

Speeds are in scale km/h, head first positive, unless said otherwise. The
arithmetic of a stop below them is in mm/s on the track, rates in mm/s² and
distances in mm, under a constant rate.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Literal

from bus.clock import Clock

from tc49.lib import roster as rosters
from tc49.lib.layout import (
    COASTING_RATE_KMH_S,
    CREEP_SPEED_KMH,
    SHUNTING_ACCELERATION_KMH_S,
    SHUNTING_DECELERATION_KMH_S,
    SHUNTING_SPEED_KMH,
)
from tc49.lib.payload import Tuning
from tc49.lib.roster import FORWARD, LOCOMOTIVE, STEP_S, Colour, Roster, Train
from tc49.lib.settings import kmh, mm_per_s
from tc49.lib.speed_curve import ASSUMED_TOP_KMH, SpeedCurve, assumed, fraction_for

FINAL_BRAKING_KMH_S = 45.0
"""The final braking rate, in scale km/h per second: the highest rate a train
is slowed at short of its far sensor, to creep speed or to the target of a
centered stop (`Momentum._slows`)."""

CREEP_DISTANCE_MM = 30.0
"""How far before the far sensor the creep point is, in mm on the track,
beside `CREEP_PART` of the block's length (`creep_point`, #1662, #1885)."""

CREEP_PART = 0.05
"""The part of the block's length the creep point lies before the far sensor,
beside `CREEP_DISTANCE_MM` (`creep_point`, #1885)."""


def creep_point(length: float) -> float:
    """How far past the entry sensor the creep point of a block `length` mm
    long is, in mm on the track: `CREEP_DISTANCE_MM` and `CREEP_PART` of
    `length` before the far sensor (GLOSSARY.md, **Creep point**)."""
    return length - CREEP_DISTANCE_MM - CREEP_PART * length


def slowing(speed: float, to: float, rate: float) -> float:
    """The distance a train needs to slow from `speed` to `to` at `rate`:
    (`speed`² − `to`²) ÷ (2 × `rate`), and 0 where `speed` is not above
    `to`."""
    if speed <= to:
        return 0.0
    return (speed * speed - to * to) / (2.0 * rate)


def meeting(speed: float, to: float, distance: float) -> float:
    """The rate that slows a train from `speed` to `to` in `distance`, which
    is above 0: (`speed`² − `to`²) ÷ (2 × `distance`)."""
    return (speed * speed - to * to) / (2.0 * distance)


def target(block: float, measured: float, speed: float, delay: float) -> float:
    """How far past the entry sensor the front of a train stands in a
    centered stop in a block `block` long, by the count (#1847): (`block` +
    `measured`) ÷ 2 − `speed` × `delay`. `measured` is the count at the
    first report of the entry sensor's `clear` that stands, the train's
    measured length; `speed` is the speed held at that report, in mm/s on
    the track, and `delay` the installation's report delay, in seconds. The
    middle of a train `measured` long stands at the block's (GLOSSARY.md,
    **Stop position**), the report having come `delay` after the tail
    passed the sensor."""
    return (block + measured) / 2.0 - speed * delay


_NO_CARS = Train(colour=Colour.ORANGE)


def made_up(roster: Roster, train: str) -> Train:
    """The train as the roster makes it up, a train of no cars where the
    roster does not name it."""
    return roster.trains.get(train, _NO_CARS)


def addressed(roster: Roster, train: str) -> tuple[tuple[str, str], ...]:
    """Each car of the train that can be told a speed, as its address and
    the way round it is coupled, in the train's own order.

    `()` for a train the roster does not name and for one whose cars carry
    no address. A car of any kind with an address counts (ADR-0045)."""
    return tuple(
        (coupled.car.addr, coupled.orientation)
        for coupled in made_up(roster, train).cars
        if coupled.car.addr is not None
    )


@dataclass(frozen=True)
class Rates:
    """A train's acceleration and deceleration, in scale km/h per second, and
    its maximum speed and full-power speed, in scale km/h
    (`Momentum.rates`, #1564, #1575)."""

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
class Ahead:
    """Which stop `LayoutInterface` drives a train to, the one question
    `Momentum` asks about the crossing (#1840).

    `stop` is `"far"` for a far stop, `"centered"` for a centered stop, and
    None where `LayoutInterface` drives the train with no stop ahead. `far`
    is the far sensor, `length` the block's length in mm, `head_first`
    which way the move runs the train, and `entry` the train's total run
    (`Momentum.ran`) at its entry sensor, as the crossing keeps it, None
    until that sensor's first `occupied` report in order. `target` is how
    far past the entry sensor the front stops in a centered stop, in mm by
    the count (`target`, #1847), and None for any other. `delayed` is how
    far the train ran during the installation's report delay at the speed
    held at the entry sensor's report, in mm on the track, which a far
    stop's count adds (`Momentum._to_creep_point`, #1883). `centered` is
    whether the move ends in a centered stop: until its arrival a far stop
    is given no one rate (`Momentum._creeping`), and creeps from the same
    creep point, with `delayed` added (#1923). `held` is whether the train
    is held to the block's stopping speed: it is given the one rate only
    once it runs at the speed asked (#1919). A stop is given only with an
    `entry`, and a centered stop only with a `target`."""

    stop: Literal["far", "centered"] | None
    far: str
    length: float
    head_first: bool
    entry: float | None
    target: float | None = None
    delayed: float = 0.0
    centered: bool = False
    held: bool = False

    def runs_its_way(self, asked: float) -> bool:
        """Whether `asked`, a signed speed, is other than 0 and the way the
        move runs the train (`head_first`)."""
        return asked != 0.0 and (asked > 0.0) == self.head_first


@dataclass(frozen=True)
class _Run:
    """How far a train has run in total: `mm` on the track up to `at`, a
    run-clock reading, and `kmh` the magnitude of the speed held for it since
    then (`_Held.speed`)."""

    mm: float
    kmh: float
    at: float

    def to(self, now: float, scale: str) -> float:
        """How far the train has run by `now`, in mm on the track at
        `scale`: `mm` and the run at `kmh` since `at`."""
        return self.mm + mm_per_s(self.kmh, scale) * (now - self.at)


@dataclass(frozen=True)
class _Held:
    """A train's speed under momentum: `speed` is the one last written,
    `asked` the one the train is to reach, so a facing row arriving during a
    change turns no step of it. `at` is the reading of the run clock at which
    the last step was due: the turn that wrote it for the first step of a
    change, and the step before's `due` for every later one, however late
    the turn that wrote it came. The speed is changing where `speed` and
    `asked` differ, and while `brake` is true (`changing`).

    `braking` is the far sensor of the block whose centered stop's target the
    train brakes for, and None where it does not brake: a braking asks 0 and
    ends with `0.0` (`Momentum._brake_for_target`, #1663). `down` is the rate
    of that braking, in scale km/h per second, the rate that slows a train to
    creep speed by the creep point (`Momentum._creeping`), the coasting rate
    where a lever asked the speed (`Momentum.lever`), and None where the
    speed falls at the train's deceleration. `at` is moved on to the turn
    that looks at a train running steady in a far stop (`Momentum._creep`).
    `zeroed` says the train's throttle sent `0` during the braking
    (`Momentum.lever_zero`): from then each step falls at the higher of
    `down` and the train's own deceleration as it stands at that step. A speed
    asked sets all three back, `down` to the rate it is asked with.

    `brake` is whether the brake of the train's throttle is held
    (GLOSSARY.md, **Brake**, `Momentum.lever`, #1913): each step then falls
    at the train's deceleration towards 0, whatever `asked` and `down` are.

    `curves` is the speed curve row held for each of the train's addresses
    when it started from standstill, an address with no row left out: every
    step and every speed asked until it stands again is read off these
    (`Momentum.ask`, `Momentum._take_step`)."""

    speed: float
    asked: float
    at: float
    braking: str | None = None
    down: float | None = None
    zeroed: bool = False
    brake: bool = False
    curves: Mapping[str, SpeedCurve] = field(default_factory=dict[str, SpeedCurve])

    def changing(self) -> bool:
        """Whether the speed is changing: not yet the one asked, or braked."""
        return self.brake or self.speed != self.asked

    def due(self) -> float:
        """The reading of the run clock at which the next step or look is
        due: `STEP_S` after `at`, rounded to six places (#1846)."""
        return round(self.at + STEP_S, 6)


class Momentum:
    def __init__(
        self,
        clock: Clock,
        roster: Callable[[], Roster],
        scale: Callable[[], str],
        write: Callable[[str, float], None],
        ahead: Callable[[str], Ahead | None],
        braked: Callable[[str], None],
    ) -> None:
        """`clock`: the run clock, read and never advanced here.

        `roster` and `scale`: the roster and the installation's scale as they
        stand now, read at each call, so a roster read again and a scale
        changed hold from the next speed written.

        `write(addr, speed)`: one speed, a signed fraction, written to one
        address.

        `ahead(train)`: which stop the train is driven to, None where
        `LayoutInterface` does not drive it to a stop (`Ahead`).

        `braked(train)`: called after the step that ends a braking for the
        target of a centered stop with its `0.0`."""
        self._clock = clock
        self._roster = roster
        self._scale = scale
        self._write = write
        self._ahead = ahead
        self._braked = braked
        # Each train's speed under momentum: a train with no entry stands at
        # 0 and is asked 0, and a train with no addressed car has none.
        self._held: dict[str, _Held] = {}
        # The speed asked of each train that stands with its throttle's brake
        # held, where the lever was raised (`lever`). It has no entry in
        # `_held`: no step of it is due until the brake is released.
        self._raised: dict[str, float] = {}
        # The speed curve `curves` last said for each address, read when a
        # speed is asked of a train that stands.
        self._curves: dict[str, SpeedCurve] = {}
        # The acceleration, deceleration and full-power speed a throttle
        # tuned each train it holds to (#1566, #1577).
        self._tuned: dict[str, Tuning] = {}
        # The trains in shunting (`shunt`, #1914).
        self._shunting: set[str] = set()
        # The last speed written on each address, a fraction, and how many
        # times it has changed, each `supply_off` counted as one.
        self._wrote: dict[str, float] = {}
        self._changes: dict[str, int] = {}
        # The last nonzero speed written for each train, which a lever of the
        # other sign is refused against until the train is stopped (ADR-0084,
        # ADR-0088).
        self._heading: dict[str, float] = {}
        # How far each train has run in total.
        self._ran: dict[str, _Run] = {}

    # -- commands -------------------------------------------------------------

    def ask(
        self,
        train: str,
        speed: float,
        *,
        down: float | None = None,
        brake: bool = False,
    ) -> None:
        """The speed the train is to reach, its magnitude held to the train's
        top speed, and to the shunting speed in shunting (`_hold`), so a
        change ends at the speed the train runs at.
        It is reached in steps (`_take_step`). `down` is the rate it slows
        at, in scale km/h per second, where that is not its deceleration
        (`_Held.down`, `_creep`, `lever`), and `brake` whether its throttle's
        brake is held (`_Held.brake`, `lever`).

        Where it is the speed last written and no brake slows the train,
        nothing is written. Otherwise a
        train that was at the speed asked of it, or stood with no entry, is
        written the first step of the change in this turn, half a step. A
        train whose speed was changing already takes its next step when it
        was due (`step`), towards the speed asked here. A train with no
        addressed car has nothing to write and gets no entry.

        A speed asked ends a braking (`_brake_for_target`): the train goes on
        from the speed it has, at the rates of any other change.

        **Which curves.** A speed asked of a train that stands with no entry
        is read off the speed curve rows held now, its top speed included,
        and so is every step and every speed asked until it stands again
        (`_Held.curves`). A change that writes `0.0` on its way to the other
        direction keeps them. So a row takes effect on a train at its next
        start from standstill, never while it runs."""
        self._raised.pop(train, None)
        wheels = addressed(self._roster(), train)
        if not wheels:
            return
        held = self._held.get(train, _Held(0.0, 0.0, self._clock.now))
        changing = held.changing()
        curves = self._curves_of(self._held.get(train), wheels)
        asked = self._hold(train, speed, curves)
        held = replace(held, braking=None, down=down, zeroed=False, brake=brake)
        if asked == held.speed and not (brake and asked != 0.0):
            if asked == 0.0:
                self._held.pop(train, None)
                self._heading.pop(train, None)
            else:
                self._held[train] = replace(held, asked=asked)
            return
        self._held[train] = replace(held, asked=asked, curves=curves)
        if not changing:
            self._take_step(train, self._clock.now, 0.5)

    def lever(self, train: str, speed: float, *, braking: bool = False) -> None:
        """The speed a throttle's lever asks of the train, reached as any
        other is (`ask`), bar one lower than the train's, `0` included: the
        train coasts to it, at `COASTING_RATE_KMH_S` whatever its
        deceleration (GLOSSARY.md, **Coasting**, #1912).

        `braking` is whether the throttle's brake is held (GLOSSARY.md,
        **Brake**, #1913). While it is, the train slows at its deceleration
        towards 0 and never gains speed, and `speed` is held as the speed
        asked. A lever without it releases the brake, and the train goes on
        to `speed` from the speed it has. A train that stands is written
        nothing: it is asked `speed` (`asked`), and stands (`running`) until
        the brake is released.

        A train in shunting does not coast, and `braking` has no effect on
        it: it slows to a lower speed at shunting's deceleration (`shunt`,
        #1914)."""
        if train in self._shunting:
            self.ask(train, speed)
            return
        if braking and speed != 0.0 and train not in self._held:
            wheels = addressed(self._roster(), train)
            if wheels:
                curves = self._curves_of(None, wheels)
                self._raised[train] = self._hold(train, speed, curves)
            return
        self.ask(train, speed, down=COASTING_RATE_KMH_S, brake=braking)

    def shunt(self, train: str, wanted: bool) -> None:
        """Whether a throttle asks shunting of the train it holds
        (GLOSSARY.md, **Shunting**, #1914). True puts the train in shunting
        where the magnitude of the speed last written is at or below
        `SHUNTING_SPEED_KMH`, and changes nothing elsewhere. False takes it
        out at any speed, as a release does.

        In shunting a speed asked is held to the shunting speed (`_hold`),
        and the train gains and loses speed at shunting's two rates
        (`rates`). Nothing is written here and the speed asked stands: the
        next step is at the rates in force then."""
        if not wanted:
            self._shunting.discard(train)
        elif abs(self.speed(train)) <= SHUNTING_SPEED_KMH:
            self._shunting.add(train)

    def release_brake(self, train: str) -> None:
        """The end of a throttle's brake on the train, at a release: the
        train goes on to the speed asked of it (`lever`), and one that stands
        is asked 0."""
        self._raised.pop(train, None)
        held = self._held.get(train)
        if held is not None:
            self._held[train] = replace(held, brake=False)

    def at_once(self, train: str, speed: float) -> None:
        """A speed other than 0 written at once and held, with no steps: the
        throttle's `at_once` (#1851). Its magnitude is held as `ask` holds
        it, the top speed read off the speed curve rows the train holds, or those
        held now where it stands with no entry (`ask`), and any change of
        speed under way ends, a braking included. It is held as the sign a
        reversing lever is refused against. A train with no addressed car
        has nothing to write and gets no entry."""
        self._raised.pop(train, None)
        wheels = addressed(self._roster(), train)
        if not wheels:
            return
        curves = self._curves_of(self._held.get(train), wheels)
        speed = self._hold(train, speed, curves)
        self._held[train] = _Held(speed, speed, self._clock.now, curves=curves)
        self._count(train)
        self._heading[train] = speed
        for addr, fraction in self._fractions(train, speed > 0.0, abs(speed), curves):
            self._traction_write(addr, fraction)

    def to_limit(self, train: str, limit: float) -> None:
        """The train asked `limit`, its speed limit where its front is, the
        way the move runs it, from the speed it has (#1659).

        Only where `ahead` says `LayoutInterface` drives the train and its
        momentum asks a speed other than 0 the way the move takes it. So a
        train that stands is written nothing here, nor one a person left
        running back the other way, and no sign changes here (ADR-0084). A
        train in a far stop that has reached the point where it slows to
        creep speed is asked that instead (`_creeping`, #1662).

        One braking for the target of a centered stop is asked its limit
        once that stop has ended, the far signal having left `stop`, from the
        speed it has (#1663); it is otherwise written nothing here. One in a
        centered stop that has reached the point where it stops is asked 0
        instead (`_asked_for_target`)."""
        ahead = self._ahead(train)
        held = self._held.get(train)
        if ahead is None or held is None:
            return
        if held.braking is not None:
            if held.braking != ahead.far or ahead.stop is not None:
                return
        elif not ahead.runs_its_way(held.asked):
            return
        limit, down = self._creeping(train, limit)
        limit, centering = self._asked_for_target(train, limit)
        if limit == 0.0:
            self._brake_for_target(train, centering)
            return
        self.ask(train, limit if ahead.head_first else -limit, down=down)

    def to_target(self, train: str) -> None:
        """A train looked at for the target of its centered stop in the turn
        that stop begins (#1847), as at any step (`_step_to_target`). A
        train at rest is written nothing."""
        self._step_to_target(train)

    def step(self) -> None:
        """The next step of every train whose speed is changing and whose
        next step is due, `STEP_S` after the last was (`_take_step`). A step
        is due once the run clock, rounded to six places, reaches
        `_Held.due` (#1846). One step a train a call, held as due when it was
        and not when this call came: a call that comes late leaves the next
        step due sooner, so a change of speed and a braking last as long as
        their rates say (`Momentum.due`). Before each, a train in a far stop is looked
        at for creep speed (`_creep`, #1662), and so is one running steady in
        a far stop whose last look is `STEP_S` old; a train in a centered
        stop is looked at for its target the same way (`_step_to_target`,
        #1663)."""
        now = round(self._clock.now, 6)
        for train in list(self._held):
            held = self._held.get(train)
            if held is None or held.due() > now:
                continue
            self._creep(train)
            self._step_to_target(train)
            held = self._held.get(train)
            if held is not None and held.changing() and held.due() <= now:
                self._take_step(train, held.due())

    def stop(self, train: str) -> bool:
        """`0.0` to each of the train's addressed cars, at once, and the sign
        held against a reversing lever dropped with it: this app stopping a
        train stops it as its throttle's own `0` does once reached
        (ADR-0088, decision 1). A change of speed under way ends here, a
        braking included, so no step follows the `0.0`. Whether it ended a
        braking."""
        braking = self.braking(train) is not None
        self._held.pop(train, None)
        self._raised.pop(train, None)
        self._count(train)
        self._heading.pop(train, None)
        self._zero(train)
        return braking

    def refuse(self, train: str) -> None:
        """The `0.0` for a refused lever, at once: the change of speed under
        way ended and the sign held against a reversing lever kept, the
        `0.0` not being a stop the person asked for (ADR-0084, ADR-0088,
        decision 2)."""
        self._held.pop(train, None)
        self._raised.pop(train, None)
        self._count(train)
        self._zero(train)

    def lever_zero(self, train: str) -> None:
        """A throttle's `0` during a braking for a target: from the next step
        the speed falls at the higher of the braking's rate and the train's
        own deceleration, in shunting too (`_Held.zeroed`)."""
        self._held[train] = replace(self._held[train], zeroed=True)

    def rest(self, addrs: list[str]) -> list[str]:
        """`0.0` to each address given, every speed held dropped and every
        sign held against a reversing lever with it: the railroad at rest
        (ADR-0054, ADR-0088). Every change of speed under way ends, a braking
        included, and no step follows. The trains whose braking it ended."""
        for addr in addrs:
            self._traction_write(addr, 0.0)
        braking = [
            train for train, held in self._held.items() if held.braking is not None
        ]
        stopped = list(self._held)
        self._held.clear()
        self._raised.clear()
        for train in stopped:
            self._count(train)
        self._heading.clear()
        return braking

    def curve(self, row: SpeedCurve) -> None:
        """A speed curve row for its address, held until the next. It takes
        effect on a train at its next start from standstill, never while it
        runs (`ask`)."""
        self._curves[row.addr] = row

    def tune(self, tuning: Tuning) -> None:
        """A throttle's tuning of the train it holds: its rates replace the
        locomotives' from the next step (`rates`, #1566, #1577)."""
        self._tuned[tuning.train] = tuning

    def untune(self, train: str) -> None:
        """The end of a throttle's tuning of the train, at a release."""
        self._tuned.pop(train, None)

    def supply_off(self) -> None:
        """A change counted on every address written (`changes`): a train
        stands while the supply is off."""
        for addr in self._wrote:
            self._changes[addr] = self._changes.get(addr, 0) + 1

    # -- questions ------------------------------------------------------------

    def due(self) -> float | None:
        """The reading of the run clock at which `step` next has a step to
        write or a train to look at, or None with none: `STEP_S` after the
        last step of each train whose speed is changing, and after the last
        look at each train running steady in a far stop above creep speed or
        in a centered stop not yet braking (`_watched`), each rounded to six
        places (`_Held.due`)."""
        return min(
            (
                held.due()
                for train, held in self._held.items()
                if held.changing() or self._watched(train)
            ),
            default=None,
        )

    def shunting(self, train: str) -> bool:
        """Whether the train is in shunting (`shunt`)."""
        return train in self._shunting

    def rates(self, train: str) -> Rates:
        """The rates in force: the train's own (`_own_rates`), with
        `SHUNTING_ACCELERATION_KMH_S` and `SHUNTING_DECELERATION_KMH_S` in
        place of its acceleration and deceleration, tuned or not, while it is
        in shunting (`shunt`, #1914)."""
        own = self._own_rates(train)
        if train not in self._shunting:
            return own
        return replace(
            own,
            acceleration=SHUNTING_ACCELERATION_KMH_S,
            deceleration=SHUNTING_DECELERATION_KMH_S,
        )

    def _own_rates(self, train: str) -> Rates:
        """The train's acceleration, deceleration, maximum speed and
        full-power speed. The first three are the lowest of each among its
        cars whose kind is locomotive, with an address or not, as the roster
        holds them now, and the roster's defaults for a train with no such
        car (#1564); the full-power speed is worked out below. The
        acceleration, deceleration and full-power speed a throttle tuned the
        train to replace its locomotives' while they hold (`tune`, #1566,
        #1577).

        Its full-power speed is the speed up to which it gains speed at its
        acceleration (`Rates.up`, #1575). A locomotive's is its `full_power`
        percentage of its maximum speed, and it gains speed at the lowest
        rate any of them has at each speed: the lowest of acceleration ×
        full-power speed among them, divided by the train's acceleration.
        It may lie above the train's maximum speed. A train with no
        locomotive has the default percentage of the default maximum
        speed."""
        cars = [
            coupled.car
            for coupled in made_up(self._roster(), train).cars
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
            return Rates(
                tuned.acceleration,
                tuned.deceleration,
                maximum,
                tuned.full_power_speed,
            )
        return Rates(
            acceleration,
            min((car.deceleration for car in cars), default=rosters.DECELERATION_KMH_S),
            maximum,
            full_power,
        )

    def speed(self, train: str) -> float:
        """The speed last written under momentum, 0 with none held."""
        held = self._held.get(train)
        return held.speed if held is not None else 0.0

    def asked(self, train: str) -> float:
        """The speed the train is to reach, 0 with none held: one slowing to
        a lever's `0` is asked 0 and still `running`. One that stands with its
        throttle's brake held is asked its lever's speed and is not
        `running` (`lever`)."""
        held = self._held.get(train)
        return held.asked if held is not None else self._raised.get(train, 0.0)

    def under_way(self, train: str) -> bool:
        """Whether a speed is held for the train."""
        return train in self._held

    def running(self, train: str) -> bool:
        """Whether the last speed written on any of the train's addressed
        cars is other than `0.0`, or the train's speed is changing under
        momentum: one written `0.0` on its way from one sign to the other
        runs, its next step going up the other way. A car never written is
        standing."""
        return train in self._held or any(
            self._wrote.get(addr, 0.0) != 0.0
            for addr, _orientation in addressed(self._roster(), train)
        )

    def braking(self, train: str) -> str | None:
        """The far sensor whose centered stop's target the train brakes for,
        None where it does not brake (`_Held.braking`)."""
        held = self._held.get(train)
        return held.braking if held is not None else None

    def reverses(self, train: str, speed: float) -> bool:
        """Whether a lever's `speed` is of the other sign to the one held
        against a reversing lever (ADR-0084)."""
        heading = self._heading.get(train)
        return heading is not None and speed != 0.0 and (speed > 0.0) != (heading > 0.0)

    def refused(self, train: str) -> bool:
        """Whether a sign is held with no speed held: a lever refused as a
        reversal, the train stopped and its lever not yet at `0`."""
        return train in self._heading and train not in self._held

    def written(self, addr: str) -> float:
        """The last speed written on the address, a fraction, `0.0` where
        none was."""
        return self._wrote.get(addr, 0.0)

    def changes(self, addr: str) -> int:
        """How many times the speed written on the address has changed, a
        first write and each `supply_off` counted."""
        return self._changes.get(addr, 0)

    def ran(self, train: str) -> float:
        """How far the train has run in total, in mm on the track at the
        scale as it stands now: each speed held for it times how long it was
        held, on the run clock (#1662)."""
        run = self._ran.get(train)
        return run.to(self._clock.now, self._scale()) if run is not None else 0.0

    # -- the steps --------------------------------------------------------------

    def _take_step(self, train: str, at: float, part: float = 1.0) -> None:
        """The next step of the train's speed towards the one asked, written
        to each of its addressed cars and held as due at `at` (`_Held.at`):
        the train's rate at the speed it steps from × `STEP_S` where the
        magnitude grows (`Rates.up`) and its deceleration × `STEP_S` where it
        shrinks, or the held `down` × `STEP_S` where there is one
        (`_Held.down`), or the higher of it and the deceleration once
        the throttle sent `0` during a braking (`_Held.zeroed`), each rate as it stands at this
        step (`rates`), times `part`, which is a half for the first step of a
        change. A braking falls at the train's own rates, in shunting too
        (`_own_rates`). With the throttle's brake held (`_Held.brake`) the magnitude
        shrinks towards 0 at the deceleration, whatever is asked.

        The step that would pass the speed asked writes it. A step never
        passes 0: the one that would writes `0.0`, and the next goes up the
        other way. A nonzero step is held as the sign a reversing lever is
        refused against. The one that writes `0.0` with 0 asked, or with the
        brake held, ends the entry and drops that sign, as `stop` does: a
        train braked to a stand is asked 0. Where it ends a braking,
        `braked` is called after it."""
        held = self._held[train]
        speed, asked = held.speed, held.asked
        braking = held.braking is not None
        rates = self._own_rates(train) if braking else self.rates(train)
        onward = (speed > 0.0) == (asked > 0.0)
        if not held.brake and (speed == 0.0 or onward and abs(asked) > abs(speed)):
            reached = abs(speed) + rates.up(abs(speed)) * STEP_S * part
            reached = min(reached, abs(asked))
            speed = reached if asked > 0.0 else -reached
        else:
            # Down to the speed asked, or to 0 where that lies the other way
            # or the brake is held.
            floor = abs(asked) if onward and not held.brake else 0.0
            down = rates.deceleration
            if held.down is not None and not held.brake:
                down = max(held.down, down) if held.zeroed else held.down
            reached = abs(speed) - down * STEP_S * part
            reached = max(reached, floor)
            speed = reached if speed > 0.0 else -reached
        if speed == 0.0 and (asked == 0.0 or held.brake):
            del self._held[train]
            self._heading.pop(train, None)
        else:
            self._held[train] = replace(held, speed=speed, at=at)
        self._count(train)
        if speed != 0.0:
            self._heading[train] = speed
        if speed == 0.0:
            self._zero(train)
            if braking:
                self._braked(train)
            return
        fractions = self._fractions(train, speed > 0.0, abs(speed), held.curves)
        for addr, fraction in fractions:
            self._traction_write(addr, fraction)

    def _zero(self, train: str) -> None:
        """`0.0` to each of the train's addressed cars."""
        for addr, _orientation in addressed(self._roster(), train):
            self._traction_write(addr, 0.0)

    def _traction_write(self, addr: str, speed: float) -> None:
        """One speed written to one address (`write`), held as the last
        written on it and counted where it differs from that one: a row never
        written counts as changed by its first write."""
        if speed != self._wrote.get(addr):
            self._changes[addr] = self._changes.get(addr, 0) + 1
        self._wrote[addr] = speed
        self._write(addr, speed)

    def _count(self, train: str) -> None:
        """How far the train has run brought up to now, and the speed held
        from here noted. Called after each change of the speed held."""
        held = self._held.get(train)
        kmh_now = abs(held.speed) if held is not None else 0.0
        self._ran[train] = _Run(self.ran(train), kmh_now, self._clock.now)

    # -- the speed written ------------------------------------------------------

    def _fractions(
        self,
        train: str,
        head_first: bool,
        speed: float,
        curves: Mapping[str, SpeedCurve],
    ) -> tuple[tuple[str, float], ...]:
        """The signed fraction each addressed car of the train is given, out
        of `speed`, a magnitude in scale km/h, whether it runs head first,
        and which way round each of its cars is coupled.

        A car runs positive when the movement is head first and the car is
        `forward`, or when it is rear first and the car is `reverse`
        (ADR-0045).

        Each car's fraction is read off the speed curve for its own address
        in `curves`, the rows the train started from standstill with, the same
        either way the car runs, and rounded to six decimal places. A train
        asked for more than its top speed runs at it (`_top`). The scale is
        read at each call."""
        on_track = mm_per_s(min(speed, self._top(train, curves)), self._scale())
        fractions: list[tuple[str, float]] = []
        for addr, orientation in addressed(self._roster(), train):
            forward = (orientation == FORWARD) == head_first
            fraction = round(fraction_for(self._curve(addr, curves), on_track), 6)
            fractions.append((addr, fraction if forward else -fraction))
        return tuple(fractions)

    def _curves_of(
        self, held: _Held | None, wheels: tuple[tuple[str, str], ...]
    ) -> Mapping[str, SpeedCurve]:
        """The speed curve rows a speed asked of a train is read off: the
        rows `held` holds, and the rows held now for its addresses `wheels`
        where the train stands with no entry, an address with no row left
        out."""
        if held is not None:
            return held.curves
        return {
            addr: self._curves[addr]
            for addr, _orientation in wheels
            if addr in self._curves
        }

    def _curve(self, addr: str, curves: Mapping[str, SpeedCurve]) -> SpeedCurve:
        """The speed curve for the address: the one `curves` holds for it, or
        the assumed curve at the scale where it holds none."""
        return curves.get(addr) or assumed(addr, self._scale())

    def _hold(
        self, train: str, speed: float, curves: Mapping[str, SpeedCurve]
    ) -> float:
        """A speed asked of the train, its magnitude held to the train's top
        speed (`_top`), and to the shunting speed in shunting (`shunt`)."""
        most = self._top(train, curves)
        if train in self._shunting:
            most = min(most, SHUNTING_SPEED_KMH)
        return max(-most, min(most, speed))

    def _top(self, train: str, curves: Mapping[str, SpeedCurve]) -> float:
        """The train's top speed: the lowest `top` among the speed curves of
        its cars whose kind is locomotive and that have an address, and
        `ASSUMED_TOP_KMH` for a train with no such car. An addressed car of
        another kind is written a speed and does not count here."""
        tops = [
            self._curve(addr, curves).top
            for addr in made_up(self._roster(), train).locomotives
        ]
        if not tops:
            return ASSUMED_TOP_KMH
        return kmh(min(tops), self._scale())

    # -- the two stops ----------------------------------------------------------

    def _to_creep_point(self, train: str) -> float | None:
        """How far the train's front has left to run to the creep point, in
        mm on the track, where it is in a far stop, and None where it is not
        (#1662). The creep point is `creep_point` past the entry sensor, by
        the count since the entry sensor (`Ahead.entry`, `ran`) and the run
        during the report delay (`Ahead.delayed`, #1883).

        A far stop is a train `ahead` says is in one, whose momentum asks a
        speed other than 0 the way the move takes it, not braking."""
        ahead = self._ahead(train)
        held = self._held.get(train)
        if (
            ahead is None
            or held is None
            or ahead.stop != "far"
            or ahead.entry is None
            or held.braking is not None
            or not ahead.runs_its_way(held.asked)
        ):
            return None
        run = self.ran(train) - ahead.entry + ahead.delayed
        return creep_point(ahead.length) - run

    def _watched(self, train: str) -> bool:
        """Whether the train is in a far stop asked a speed above creep
        speed, or in a centered stop and not yet braking, so `_creep` and
        `_step_to_target` look at it each step whether its speed changes or
        not."""
        held = self._held.get(train)
        if held is None:
            return False
        if held.braking is None and self._to_target(train) is not None:
            return True
        return (
            abs(held.asked) > CREEP_SPEED_KMH
            and self._to_creep_point(train) is not None
        )

    def _creeping(
        self, train: str, speed: float, *, rising: bool = True
    ) -> tuple[float, float | None]:
        """What the train is asked in place of `speed`, a magnitude, and the
        rate it slows at, in scale km/h per second, None for its deceleration
        (#1662). `speed` and None, bar a train in a far stop
        (`_to_creep_point`).

        There a train above creep speed, `C`, `CREEP_SPEED_KMH`, and not
        above `speed`, is asked `C` at the one rate that slows it from the
        speed last written to `C` at the creep point (`meeting`), where that
        rate is not above its deceleration (#1885). With `rising` false, or
        for a train held to the block's stopping speed (`Ahead.held`, #1919),
        one below `speed` is not, and nor is one whose move ends in a
        centered stop (`Ahead.centered`). Otherwise, where the train has reached
        the point where it slows to `C` by the creep point (`_slows`), it is
        asked the lower of `speed` and `C`, so the creep never raises a speed
        asked, and above `C` it slows at the rate `_slows` gives."""
        to_go = self._to_creep_point(train)
        if to_go is None:
            return speed, None
        held = self._held[train]
        running = abs(held.speed)
        ahead = self._ahead(train)
        if (
            ahead is not None
            and not ahead.centered
            and CREEP_SPEED_KMH < running <= speed
            and (running >= speed or (rising and not ahead.held))
            and to_go > 0.0
        ):
            scale = self._scale()
            gentle = kmh(
                meeting(
                    mm_per_s(running, scale), mm_per_s(CREEP_SPEED_KMH, scale), to_go
                ),
                scale,
            )
            if gentle <= self.rates(train).deceleration:
                return CREEP_SPEED_KMH, gentle
        down = self._slows(train, to_go, CREEP_SPEED_KMH)
        if down is None:
            return speed, None
        if abs(self._held[train].speed) <= CREEP_SPEED_KMH:
            down = None
        return min(speed, CREEP_SPEED_KMH), down

    def _creep(self, train: str) -> None:
        """A train in a far stop looked at once a step (`step`): asked creep
        speed at one rate once it runs steady above it, or where it has
        reached the point to slow to it in a block too short for that
        (`_creeping`, #1662, #1885). A train whose speed is rising is not
        given the one rate. The rate it slows at is set once, where it is
        asked creep speed or, asked less already, where it reaches that
        point; past the creep point a train above creep speed slows at the
        final braking rate. A train running steady short of that point is
        looked at again a step later (`_Held.at`)."""
        to_go = self._to_creep_point(train)
        if to_go is None:
            return
        held = self._held[train]
        asked = abs(held.asked)
        speed, down = self._creeping(train, asked, rising=False)
        if speed != asked:
            self.ask(train, speed if held.asked > 0.0 else -speed, down=down)
        elif down is not None and (held.down is None or to_go <= 0.0):
            self._held[train] = replace(held, down=down)
        self._looked_at(train)

    def _to_target(self, train: str) -> float | None:
        """How far the train's front has left to run to its target, in mm on
        the track, where it is in a centered stop, and None where it is not
        (#1663). The target is `Ahead.target`, by the count since the entry
        sensor (`Ahead.entry`, `ran`), less than 0 where the front is past
        it.

        A centered stop is a train `ahead` says is in one, whose momentum
        asks a speed other than 0 the way the move takes it or brakes for
        that far sensor's target (`_step_to_target`)."""
        ahead = self._ahead(train)
        held = self._held.get(train)
        if (
            ahead is None
            or held is None
            or ahead.stop != "centered"
            or ahead.entry is None
            or ahead.target is None
        ):
            return None
        if held.braking is None:
            if not ahead.runs_its_way(held.asked):
                return None
        elif held.braking != ahead.far:
            return None
        return ahead.target - (self.ran(train) - ahead.entry)

    def _asked_for_target(self, train: str, speed: float) -> tuple[float, float | None]:
        """What the train is asked in place of `speed`, a magnitude, and the
        rate it slows at, in scale km/h per second, None for its deceleration
        (#1663). `speed` and None, bar a train in a centered stop
        (`_to_target`) that has reached the point where it stops at its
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
        speed last written to `to` at its deceleration (`slowing`) reaches
        `to_go`, less the run of one step at the speed last written. The
        rate is its deceleration, or the rate that just reaches
        `to` in `to_go` where that is higher (`meeting`), never above
        `FINAL_BRAKING_KMH_S`, and that rate where `to_go` is not above 0."""
        scale = self._scale()
        running = mm_per_s(abs(self._held[train].speed), scale)
        aim = mm_per_s(to, scale)
        rates = self.rates(train)
        needs = slowing(running, aim, mm_per_s(rates.deceleration, scale))
        if needs < to_go - running * STEP_S:
            return None
        if to_go <= 0.0:
            return FINAL_BRAKING_KMH_S
        meets = kmh(meeting(running, aim, to_go), scale)
        return min(FINAL_BRAKING_KMH_S, max(rates.deceleration, meets))

    def _step_to_target(self, train: str) -> None:
        """A train in a centered stop looked at once a step (`step`): where
        it has reached the point where it stops (`_asked_for_target`, #1663),
        it is asked 0 and brakes for its target, at a rate set here once
        (`_brake_for_target`). A train running steady short of that point is
        looked at again a step later (`_Held.at`)."""
        held = self._held.get(train)
        if held is None or held.braking is not None or self._to_target(train) is None:
            return
        speed, down = self._asked_for_target(train, abs(held.asked))
        if speed == 0.0:
            self._brake_for_target(train, down)
            return
        self._looked_at(train)

    def _looked_at(self, train: str) -> None:
        """A train running steady held as looked at now, so the next look is
        due `STEP_S` from now (`_Held.at`, `due`)."""
        held = self._held[train]
        if held.speed == held.asked:
            self._held[train] = replace(held, at=self._clock.now)

    def _brake_for_target(self, train: str, down: float | None) -> None:
        """The train in a centered stop asked 0 at `down` (`ask`), and
        braking for its target: held as braking for the far sensor `ahead`
        names, so the step that writes its `0.0` calls `braked`
        (`_take_step`)."""
        ahead = self._ahead(train)
        if ahead is None:
            return
        self.ask(train, 0.0, down=down)
        held = self._held.get(train)
        if held is not None:
            self._held[train] = replace(held, braking=ahead.far)
