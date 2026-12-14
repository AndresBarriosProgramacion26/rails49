"""The `curves` app on a bus: each locomotive's speed curve, published as a
row, and fitted again from each timed pass (rails49/.github#90, #1478), and
the decoder makes control ships, published as a row (rails49/.github#116).

At its build it publishes `tc49/curves/state/makes`, the decoder makes shipped
in `tc49.lib`, each with its name and the CV writes refused for it, sorted by
`make`. It also publishes the row `tc49/curves/state/curve/<addr>` for each
of the railroad's locomotives, fitted from the decoder's record read at the
build, at the scale the row `tc49/layout/state/settings` on the bus says then
and at `SCALE` where the bus holds none that states one. On each `tc49/layout/pass_timed` it adds a measurement to that
decoder's record in the store, and fits and publishes the row again from the
record the store answers. On a `tc49/layout/state/settings` saying another
scale it publishes its rows again at that scale, since a curve with no
measurements is a speed in km/h at the scale.

The curve row's `estimated` is the top speed of the points fitted to the
passes made since the record's `set_at`, when control last wrote the
decoder's top-speed CV, and to all passes where the record has no `set_at`.
It is absent where there is no such pass. The rest of the row is fitted from
all the measurements.

A pass under `SHORTEST_PASS_S` seconds is not counted: it writes nothing to the
store and publishes nothing.

A `tc49/curves/decoder_wanted` for a locomotive of the railroad starts a
decoder action, which `Actions` runs and says on the setup row
`tc49/curves/state/setup/<addr>`. One action runs at a time, and a request
that arrives while one runs is dropped. An action asks one CV at a time
through `tc49/layout/cv_wanted`; an answer that says `failed`, or none within
15 s, ends it `failed` and leaves the decoder's record as it was. `setup`
checks the decoder's address on the programming track, takes or recognises
its make, and writes the make's straight-through CVs and the top-speed CV at
its highest value (`steps.py`). At its end the decoder's whole record is
written: the make, the CVs written and the start CV read, the time, and no
measurements, since a pass made before says nothing of the decoder as it is
now. A pass timed while a setup runs is added as always and dropped with the
others at the end. Then the curve row is published again, and the `done` row
after it.

`adjust` is a later press, on the main at the car's address. From the
passes timed since the record's `set_at` it works out the top-speed CV that
brings the car to its throttle maximum, 120% of its maximum speed rounded
up to a multiple of 5 km/h (`tc49.lib.top_speed`), at the scale held when it
starts, and writes it and the mid CV (`steps.py`). Where that is the value
the record holds it writes nothing. Otherwise the record is written with the
new CVs, the time and every measurement rescaled. It is the record held when
the action starts: a pass timed while an `adjust` runs is not in it, since
it cannot be said which top-speed CV it ran under.
"""

from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, datetime
from typing import Protocol, cast

from bus.bus import Bus, Payload
from bus.inventory import DecoderAction

from tc49.curves.actions import Actions
from tc49.curves.fit import fitted, points
from tc49.curves.steps import Failed, Steps, adjust, setup
from tc49.lib.decoder_setup import (
    MAKES_ROW,
    DecoderWanted,
    ListedMake,
    NeverWrite,
    said_makes,
)
from tc49.lib.decoders import Decoder, Measurement, passes_since
from tc49.lib.makes import Make, shipped
from tc49.lib.payload import timed_pass
from tc49.lib.roster import FORWARD, LOCOMOTIVE, REVERSE, Car, Roster
from tc49.lib.settings import SCALE, scale
from tc49.lib.speed_curve import curve_topic, estimated_top, said_curve

SETTINGS = "tc49/layout/state/settings"
PASS_TIMED = "tc49/layout/pass_timed"
SHORTEST_PASS_S = 1.0
"""The seconds of the shortest pass counted."""


class Measurements(Protocol):
    """Where a decoder's measurements and its record are kept: `Documents`."""

    def add_measurement(self, addr: str, one: Measurement) -> Decoder: ...

    def put_decoder(self, decoder: Decoder) -> Decoder: ...


def _utc_now() -> datetime:
    return datetime.now(UTC)


def locomotives(roster: Roster) -> list[str]:
    """The address of each locomotive on the roster, its cars and its
    trains' cars, each once and sorted."""
    owned = {
        car.addr
        for car in roster.cars.values()
        if car.kind == LOCOMOTIVE and car.addr is not None
    }
    made_up = {addr for train in roster.trains.values() for addr in train.locomotives}
    return sorted(owned | made_up)


def locomotive_cars(roster: Roster) -> dict[str, Car]:
    """The locomotive car at each address `locomotives` lists: a car of the
    roster, then of each train, whose kind is locomotive and that has an
    address. The first car found at an address stands."""
    found: dict[str, Car] = {}
    cars = [*roster.cars.values()] + [
        coupled.car for train in roster.trains.values() for coupled in train.cars
    ]
    for car in cars:
        if car.kind == LOCOMOTIVE and car.addr is not None:
            found.setdefault(car.addr, car)
    return found


def listed(makes: Mapping[str, Make]) -> tuple[ListedMake, ...]:
    """The makes row's entries: each make with its name and the writes it
    refuses, sorted by `make`."""
    return tuple(
        ListedMake(
            one.make, one.name, tuple(NeverWrite(n.cv, n.value) for n in one.never)
        )
        for one in sorted(makes.values(), key=lambda one: one.make)
    )


def _stated(settings: object) -> str | None:
    """The scale a `state/settings` row states, or None where it is no row
    or states none that reads."""
    if not isinstance(settings, dict):
        return None
    return scale(cast(dict[str, object], settings).get("scale"))


class Curves:
    def __init__(
        self,
        bus: Bus,
        roster: Roster,
        decoders: Mapping[str, Decoder],
        store: Measurements,
        log: Callable[[str], None],
        now: Callable[[], datetime] = _utc_now,
        makes: Mapping[str, Make] | None = None,
    ) -> None:
        """`decoders` are the records read at the build, by address. The
        scale is the one `bus.last_values` holds on `state/settings`, which
        whoever builds this waits for (`__main__`). `makes` are the decoder
        makes it knows, `shipped()` where None."""
        self._bus = bus
        self._decoders = dict(decoders)
        self._store = store
        self._log = log
        self._now = now
        self._makes = shipped() if makes is None else makes
        self._locomotives = locomotives(roster)
        self._cars = locomotive_cars(roster)
        self._scale = _stated(bus.last_values.get(SETTINGS)) or SCALE
        # The addresses this build has published a row for.
        self._published: set[str] = set()
        bus.subscribe(SETTINGS, self._on_settings)
        bus.subscribe(PASS_TIMED, self._on_pass)
        self._actions = Actions(bus, self._steps, self._keep, log, now)
        bus.publish(MAKES_ROW, said_makes(listed(self._makes)))
        for addr in self._locomotives:
            self._publish(addr)

    def tick(self) -> None:
        """Ends a decoder action whose request has waited too long for an
        answer. The loop calls it each turn."""
        self._actions.tick()

    def _at(self) -> str:
        """The time now, as a measurement's `at` is written."""
        return self._now().strftime("%Y-%m-%dT%H:%M:%SZ")

    def _steps(self, wanted: DecoderWanted) -> Steps | None:
        """The action `wanted` asks for, None where the address is no
        locomotive of the railroad."""
        if wanted.addr not in self._locomotives:
            return None
        match wanted.action:
            case DecoderAction.SETUP:
                return setup(wanted.addr, self._makes, wanted.make, self._at)
            case DecoderAction.ADJUST:
                return adjust(
                    self._decoders.get(wanted.addr),
                    self._cars[wanted.addr].max_speed,
                    self._scale,
                    self._makes,
                    self._at,
                )

    def _keep(self, record: Decoder) -> None:
        """`record` written as the decoder's whole record, and its curve row
        published from the record the store answers. A write the store does
        not take raises `Failed` and publishes nothing. The write is made on
        this thread and waited for, as a measurement's is."""
        try:
            self._decoders[record.addr] = self._store.put_decoder(record)
        except (OSError, ValueError, TypeError) as refused:
            raise Failed(f"writing the record: {refused}") from refused
        self._publish(record.addr)

    def _publish(self, addr: str) -> None:
        """The row for `addr`, fitted from the record held for it, one curve
        over the measurements of both directions."""
        record = self._decoders.get(addr)
        measurements = () if record is None else record.measurements
        since = () if record is None else passes_since(measurements, record.set_at)
        curve = fitted(addr, [(m.fraction, m.speed) for m in measurements], self._scale)
        estimated = estimated_top(points([(m.fraction, m.speed) for m in since]))
        self._bus.publish(
            curve_topic(addr), said_curve(replace(curve, estimated=estimated))
        )
        self._published.add(addr)

    def _on_settings(self, topic: str, payload: Payload) -> None:
        """A scale other than the one held publishes every row again at it. A
        row with no readable scale changes nothing."""
        said = _stated(payload)
        if said is None or said == self._scale:
            return
        self._scale = said
        for addr in sorted(self._published):
            self._publish(addr)

    def _on_pass(self, topic: str, payload: Payload) -> None:
        """One pass as a measurement, added in the store, and the row for its
        address fitted from the record the store answers. A frame that does
        not read is dropped, and so is a pass under `SHORTEST_PASS_S`
        seconds. A write the store does not take is said on the log and
        publishes nothing: one it refuses, one for an address it has no
        route for, and an answer that does not read.

        The write is made on this thread and waited for, so a store that does
        not answer holds the loop and the passes after it wait on the bus."""
        passed = timed_pass(payload)
        if passed is None or passed.seconds < SHORTEST_PASS_S:
            return
        one = Measurement(
            at=self._at(),
            fraction=abs(passed.fraction),
            direction=FORWARD if passed.fraction > 0 else REVERSE,
            speed=round(passed.length / passed.seconds, 1),
            block=passed.block,
            entry=passed.entry,
            seconds=round(passed.seconds, 3),
            length=passed.length,
            cars=passed.cars,
        )
        try:
            self._decoders[passed.addr] = self._store.add_measurement(passed.addr, one)
        except (OSError, ValueError, TypeError) as refused:
            self._log(f"measurement for '{passed.addr}' refused: {refused}")
            return
        self._publish(passed.addr)
