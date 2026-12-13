"""The `curves` app on the in-process bus (rails49/control#1478, #1534).

A `Curves` is built on a roster, the records read at the build and a store
client the test supplies, which records each measurement it is handed and
answers the record it holds for the address with the measurement added, as
the store does. The test reads the rows it publishes.

The roster is a train `freight` of a locomotive at `"11"`, a locomotive with
no address and a freight car at `"12"`.
"""

import json
import random
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from tc49.curves import Curves
from tc49.curves.curves import listed
from tc49.curves.fit import fitted
from tc49.lib.bus import InProcessBus, Payload
from tc49.lib.clock import Clock
from tc49.lib.decoder_setup import MAKES_ROW, ListedMake, NeverWrite, listed_makes
from tc49.lib.decoders import Decoder, Measurement, appended
from tc49.lib.makes import Make, shipped
from tc49.lib.roster import LOCOMOTIVE, Car, Colour, Coupled, Roster, Train
from tc49.lib.settings import mm_per_s
from tc49.lib.speed_curve import SpeedCurve, assumed, fraction_for, speed_curve

NOW = datetime(2026, 12, 2, 20, 14, 5, tzinfo=UTC)
CURVES = "tc49/curves/state/curve/#"
PASS_TIMED = "tc49/layout/pass_timed"
SETTINGS = "tc49/layout/state/settings"


class Store:
    """The store client a test hands the app: the records it holds, by
    address, every measurement it was handed and every record it was put.
    `refusing` is raised in place of a write."""

    def __init__(self, *held: Decoder) -> None:
        self.held = {one.addr: one for one in held}
        self.added: list[tuple[str, Measurement]] = []
        self.put: list[Decoder] = []
        self.refusing: Exception | None = None

    def add_measurement(self, addr: str, one: Measurement) -> Decoder:
        if self.refusing is not None:
            raise self.refusing
        self.added.append((addr, one))
        self.held[addr] = appended(self.held.get(addr, Decoder(addr, ())), one)
        return self.held[addr]

    def put_decoder(self, decoder: Decoder) -> Decoder:
        if self.refusing is not None:
            raise self.refusing
        self.put.append(decoder)
        self.held[decoder.addr] = decoder
        return decoder


def roster() -> Roster:
    """`freight`: a locomotive at "11", one with no address and a freight car
    at "12"."""
    cars = {
        "loco": Car("loco", LOCOMOTIVE, 100, addr="11"),
        "dummy": Car("dummy", LOCOMOTIVE, 100),
        "wagon": Car("wagon", "freight", 60, addr="12"),
    }
    train = Train(tuple(Coupled(car) for car in cars.values()), colour=Colour.ORANGE)
    return Roster("yard", {"freight": train}, cars)


class Running:
    """A `Curves` on an in-process bus, and every row it published since it
    was built, in order. The app reads the time from `now`, which a test
    moves by setting it."""

    def __init__(
        self,
        store: Store,
        *read: Decoder,
        settings: Payload | None = None,
        makes: Mapping[str, Make] | None = None,
    ) -> None:
        """`settings` is the row `tc49/layout/state/settings` the bus holds
        before the app is built, none unless given. `makes` are the decoder
        makes the app knows, the shipped ones unless given."""
        self.bus = InProcessBus(Clock())
        self.store = store
        self.now = NOW
        self.said: list[str] = []
        self.heard: list[tuple[str, Payload]] = []
        self.makes: list[Payload] = []
        self.bus.subscribe(CURVES, lambda topic, p: self.heard.append((topic, p)))
        self.bus.subscribe(MAKES_ROW, lambda topic, p: self.makes.append(p))
        if settings is not None:
            self.bus.publish(SETTINGS, settings)
            self.bus.drain()
        self.app = Curves(
            self.bus,
            roster(),
            {one.addr: one for one in read},
            store,
            self.said.append,
            now=lambda: self.now,
            makes=makes,
        )
        self.bus.drain()

    def say(self, topic: str, payload: Payload) -> None:
        self.bus.publish(topic, payload)
        self.bus.drain()

    def curves(self) -> list[tuple[str, SpeedCurve | None]]:
        return [(topic, speed_curve(payload)) for topic, payload in self.heard]


def test_with_no_records_each_locomotive_has_the_assumed_curve() -> None:
    running = Running(Store())
    assert running.curves() == [("tc49/curves/state/curve/11", assumed("11", "N"))]


def test_a_record_with_no_measurements_gives_the_assumed_curve() -> None:
    running = Running(Store(), Decoder("11", ()))
    assert running.curves() == [("tc49/curves/state/curve/11", assumed("11", "N"))]


def test_a_record_with_measurements_gives_the_fitted_curve() -> None:
    read = Decoder(
        "11",
        (
            Measurement(
                "2026-12-01T10:00:00Z", 0.5, "forward", 100.0, "b", "b.A", 2.0, 200, 1
            ),
            Measurement(
                "2026-12-01T10:01:00Z", 0.3, "reverse", 50.0, "b", "b.B", 4.0, 200, 1
            ),
        ),
    )
    running = Running(Store(), read)
    expected = replace(fitted("11", [(0.5, 100.0), (0.3, 50.0)], "N"), estimated=200.0)
    assert running.curves() == [("tc49/curves/state/curve/11", expected)]


def passed(second: int, fraction: float, speed: float) -> Measurement:
    """A pass forward through `b` on 2026-12-01 at 10:00:`second`."""
    return Measurement(
        f"2026-12-01T10:00:{second:02d}Z",
        fraction,
        "forward",
        speed,
        "b",
        "b.A",
        2.0,
        round(2 * speed),
        1,
    )


SET_AT = "2026-12-01T10:00:30Z"
"""When control last wrote the top-speed CV of a set record."""


def set_record(*measurements: Measurement) -> Decoder:
    """A record of a decoder control has set, at `SET_AT`."""
    return Decoder(
        "11",
        measurements,
        make="lenz-silver-plus-mini",
        cvs={2: 2, 5: 84, 6: 43},
        set_at=SET_AT,
    )


BEFORE_AND_AFTER = (
    passed(10, 0.5, 300.0),
    passed(20, 0.6, 360.0),
    passed(40, 0.25, 100.0),
    passed(50, 0.5, 220.0),
)
"""Two passes before `SET_AT` and two after."""


def test_with_no_set_at_every_pass_gives_the_estimated_top() -> None:
    """180 mm/s at 0.6 is 300 mm/s at full."""
    read = Decoder(
        "11", (passed(10, 0.2, 60.0), passed(20, 0.4, 130.0), passed(40, 0.6, 180.0))
    )
    running = Running(Store(), read)

    [(_topic, curve)] = running.curves()
    assert curve is not None
    expected = fitted("11", [(0.2, 60.0), (0.4, 130.0), (0.6, 180.0)], "N")
    assert curve == replace(expected, estimated=300.0)
    assert curve.measured == 180.0
    assert curve.measurements == 3
    assert curve.top == pytest.approx(434.03, abs=0.005)
    assert curve.estimated == pytest.approx(300.0, abs=1e-9)


def test_estimated_is_from_the_passes_since_set_at_and_the_rest_from_all() -> None:
    """The two passes after `SET_AT` give 220 mm/s at 0.5, 440 at full; all
    four would give 600."""
    running = Running(Store(), set_record(*BEFORE_AND_AFTER))

    [(_topic, curve)] = running.curves()
    assert curve is not None
    every = [(m.fraction, m.speed) for m in BEFORE_AND_AFTER]
    assert curve == replace(fitted("11", every, "N"), estimated=440.0)
    assert curve.points == ((0.25, 100.0), (0.5, 260.0), (0.6, 360.0), (1.0, 600.0))
    assert (curve.measured, curve.measurements, curve.top) == (360.0, 4, 600.0)
    assert curve.estimated == pytest.approx(440.0, abs=1e-9)


def test_a_new_scale_keeps_estimated() -> None:
    running = Running(Store(), set_record(*BEFORE_AND_AFTER))
    running.heard.clear()

    running.say(SETTINGS, {"scale": "H0"})

    [(_topic, curve)] = running.curves()
    assert curve is not None
    assert curve.top == pytest.approx(798.2, abs=0.1)
    assert curve.estimated == pytest.approx(440.0, abs=1e-9)


def test_with_no_pass_since_set_at_the_row_has_no_estimated() -> None:
    running = Running(Store(), set_record(*BEFORE_AND_AFTER[:2]))

    [(_topic, payload)] = running.heard
    assert isinstance(payload, dict)
    assert "estimated" not in payload
    curve = speed_curve(payload)
    assert curve is not None
    assert curve.estimated is None
    assert (curve.measured, curve.measurements, curve.top) == (360.0, 2, 600.0)


def test_a_pass_after_the_build_updates_estimated() -> None:
    """1000 mm in 5 s at 0.5 is 200 mm/s, 400 at full."""
    record = set_record(*BEFORE_AND_AFTER[:2])
    running = Running(Store(record), record)
    running.heard.clear()

    running.say(PASS_TIMED, timed(fraction=0.5, seconds=5.0))

    [(_topic, curve)] = running.curves()
    assert curve is not None
    assert curve.estimated == pytest.approx(400.0, abs=1e-9)
    assert curve.measurements == 3
    assert curve.points == ((0.5, 250.0), (0.6, 360.0), (1.0, 600.0))
    assert curve.top == 600.0


def test_with_no_record_a_pass_gives_estimated() -> None:
    """250 mm/s at 0.3 is 833.33 mm/s at full."""
    running = Running(Store())
    [(_topic, payload)] = running.heard
    assert speed_curve(payload) == assumed("11", "N")
    assert isinstance(payload, dict)
    assert "estimated" not in payload
    running.heard.clear()

    running.say(PASS_TIMED, timed())

    [(_topic, curve)] = running.curves()
    assert curve is not None
    assert curve.estimated == pytest.approx(833.33, abs=0.01)


def test_the_makes_row_lists_the_shipped_makes_sorted() -> None:
    running = Running(Store())

    [payload] = running.makes
    expected = (
        ListedMake("doehler-haass-dh05c", "Döhler & Haass DH05C", (NeverWrite(8),)),
        ListedMake(
            "esu-lokpilot-5-micro-dcc",
            "ESU LokPilot 5 micro DCC",
            (NeverWrite(8), NeverWrite(54, 0)),
        ),
        ListedMake("kato-em13", "Kato EM13", (NeverWrite(8),)),
        ListedMake("lenz-silver-plus-mini", "Lenz Silver+ mini", (NeverWrite(8),)),
        ListedMake("nmra", "NMRA standard CVs", (NeverWrite(8),)),
    )
    assert listed_makes(payload) == expected
    assert listed_makes(json.loads(json.dumps(payload))) == expected
    assert isinstance(payload, dict)
    entries = payload["makes"]
    assert isinstance(entries, list)
    assert {"make": "kato-em13", "name": "Kato EM13", "never": [{"cv": 8}]} in entries
    assert entries[1]["never"] == [{"cv": 8}, {"cv": 54, "value": 0}]


def test_the_makes_row_is_published_once_per_build() -> None:
    running = Running(Store())

    running.say(PASS_TIMED, timed())
    running.say(SETTINGS, {"scale": "H0"})

    assert len(running.makes) == 1


def test_listed_sorts_the_makes_by_make() -> None:
    makes = shipped()
    given = {
        "b": replace(makes["lenz-silver-plus-mini"], make="b"),
        "a": replace(makes["nmra"], make="a"),
    }
    assert [one.make for one in listed(given)] == ["a", "b"]


def timed(addr: str = "11", fraction: float = -0.3, **changed: object) -> Payload:
    """A pass `layout` timed: 1000 mm in 4 s through `b`, a train of 3 cars."""
    return {
        "train": "freight",
        "block": "b",
        "entry": "b.A",
        "seconds": 4.0,
        "length": 1000,
        "cars": 3,
        "addr": addr,
        "fraction": fraction,
        **changed,
    }


def test_a_pass_is_added_in_the_store_and_its_row_published_again() -> None:
    running = Running(Store())
    running.heard.clear()

    running.say(PASS_TIMED, timed())

    assert running.store.added == [
        (
            "11",
            Measurement(
                "2026-12-02T20:14:05Z", 0.3, "reverse", 250.0, "b", "b.A", 4.0, 1000, 3
            ),
        )
    ]
    [(topic, curve)] = running.curves()
    assert topic == "tc49/curves/state/curve/11"
    assert curve is not None
    assert curve.measurements == 1
    assert curve.points[0] == (0.3, 250.0)
    assert curve.measured == 250.0


def test_the_measurement_carries_the_passs_entry_seconds_and_length() -> None:
    """1700 mm in 2.40237 s: the seconds rounded to 0.001, the speed to 0.1."""
    running = Running(Store())

    running.say(PASS_TIMED, timed(entry="b.B", seconds=2.40237, length=1700))

    [(_addr, one)] = running.store.added
    assert (one.entry, one.seconds, one.length) == ("b.B", 2.402, 1700)
    assert one.speed == 707.6


def test_a_pass_for_an_address_with_no_row_publishes_one() -> None:
    running = Running(Store())
    running.heard.clear()

    running.say(PASS_TIMED, timed("7", 0.5))

    [(topic, curve)] = running.curves()
    assert topic == "tc49/curves/state/curve/7"
    assert curve is not None
    assert curve.points[0] == (0.5, 250.0)


def test_the_row_after_a_pass_is_fitted_from_the_stores_answer() -> None:
    """The store holds one measurement the build did not read."""
    earlier = Measurement(
        "2026-12-01T10:00:00Z", 0.5, "forward", 400.0, "b", "b.A", 2.0, 800, 1
    )
    running = Running(Store(Decoder("11", (earlier,))))
    running.heard.clear()

    running.say(PASS_TIMED, timed())

    [(_topic, curve)] = running.curves()
    assert curve is not None
    assert curve.measurements == 2


def test_a_write_the_store_refuses_is_said_and_publishes_nothing() -> None:
    running = Running(Store())
    running.heard.clear()
    running.store.refusing = ValueError("no")

    running.say(PASS_TIMED, timed())

    assert running.heard == []
    assert any("no" in line for line in running.said), running.said
    running.store.refusing = None
    running.say(PASS_TIMED, timed())
    assert len(running.heard) == 1, "the next pass was not handled"


def test_a_frame_that_does_not_read_writes_and_publishes_nothing() -> None:
    running = Running(Store())
    running.heard.clear()

    running.say(PASS_TIMED, timed(fraction=0))
    running.say(PASS_TIMED, timed(seconds="4"))

    assert running.store.added == []
    assert running.heard == []


def test_a_pass_under_1_s_writes_and_publishes_nothing() -> None:
    running = Running(Store())
    running.heard.clear()

    running.say(PASS_TIMED, timed(seconds=0.999))

    assert running.store.added == []
    assert running.heard == []


def test_a_pass_of_1_s_is_written_and_published() -> None:
    running = Running(Store())
    running.heard.clear()

    running.say(PASS_TIMED, timed(seconds=1.0))

    assert len(running.store.added) == 1
    assert len(running.heard) == 1


def test_a_new_scale_publishes_the_rows_again_at_it() -> None:
    running = Running(Store())
    running.heard.clear()

    running.say(SETTINGS, {"scale": "H0"})
    assert running.curves() == [("tc49/curves/state/curve/11", assumed("11", "H0"))]

    running.heard.clear()
    running.say(SETTINGS, {"scale": "H0"})
    running.say(SETTINGS, {"scale": 1})
    running.say(SETTINGS, {"speeds": {}})
    assert running.heard == []


def test_the_first_rows_are_at_the_scale_the_settings_row_already_says() -> None:
    running = Running(Store(), settings={"scale": "H0"})
    assert running.curves() == [("tc49/curves/state/curve/11", assumed("11", "H0"))]


def test_a_settings_row_with_no_scale_leaves_the_first_rows_at_n() -> None:
    running = Running(Store(), settings={"speeds": {}})
    assert running.curves() == [("tc49/curves/state/curve/11", assumed("11", "N"))]


def test_a_bin_keeps_its_last_50_passes_whatever_their_direction() -> None:
    running = Running(Store())
    for each in range(51):
        running.say(PASS_TIMED, timed(fraction=0.3 if each % 2 else -0.3))

    curve = running.curves()[-1][1]
    assert curve is not None
    assert curve.measurements == 50


def test_passes_of_both_directions_give_one_curve() -> None:
    """1000 mm in 4 s is 250 mm/s; in 5 s, 200 mm/s. The two passes at 0.3
    fall in one bin, so the curve has one point there at their mean."""
    running = Running(Store())

    running.say(PASS_TIMED, timed(fraction=0.3))
    running.say(PASS_TIMED, timed(fraction=-0.3, seconds=5.0))

    curve = running.curves()[-1][1]
    assert curve is not None
    assert curve.measurements == 2
    assert curve.points[:-1] == ((0.3, 225.0),)
    assert curve.measured == 225.0


def test_passes_one_way_give_the_curve_for_a_speed_the_other_way() -> None:
    """Every pass forward, and the speed asked of the locomotive run in
    reverse is read off the same curve, at the fraction of the pass."""
    running = Running(Store())
    for _ in range(3):
        running.say(PASS_TIMED, timed(fraction=0.3))

    curve = running.curves()[-1][1]
    assert curve is not None
    assert fraction_for(curve, 250.0) == pytest.approx(0.3)


def test_above_the_highest_pass_the_curve_runs_to_the_assumed_top() -> None:
    """250 km/h in N is 434.03 mm/s; the pass is 1000 mm in 20 s at 0.5, so
    the line through it reaches only 100 mm/s at full."""
    running = Running(Store())

    running.say(PASS_TIMED, timed(fraction=0.5, seconds=20.0))

    curve = running.curves()[-1][1]
    assert curve is not None
    assert curve.points == ((0.5, 50.0), (1.0, pytest.approx(434.03, abs=0.005)))
    assert curve.measured == 50.0


def test_a_record_with_no_measurements_says_no_measured() -> None:
    running = Running(Store())
    curve = running.curves()[-1][1]
    assert curve is not None
    assert curve.measured is None


BIASES = {
    "b1": 0.043,
    "b2": 0.041,
    "b3": 0.010,
    "b4": -0.020,
    "b5": -0.049,
    "b6": -0.050,
    "b7": -0.051,
}
"""Seven blocks, each with the bias its timing puts on every pass through it."""


def a_new_locomotive(trial: int) -> list[tuple[float, float]]:
    """One trial of a made-up locomotive's first 40 passes, each asked for 40
    or 60 km/h in N: the speed asked and the speed it ran, in mm/s.

    It runs at 170 f + 128 f² mm/s at fraction f, 298 mm/s at full. Each pass
    is through one of seven blocks at random, `BIASES`, each timing every pass
    with its own bias, and measured with noise drawn evenly from ±2 %. The
    fraction for the speed asked is read off the newest row, either way at
    random, as `layout` reads it."""
    draw = random.Random(trial)
    running = Running(Store())
    ran: list[tuple[float, float]] = []
    for _ in range(40):
        asked = mm_per_s(draw.choice((40, 60)), "N")
        curve = running.curves()[-1][1]
        assert curve is not None
        fraction = fraction_for(curve, asked)
        speed = 170 * fraction + 128 * fraction**2
        block = draw.choice(sorted(BIASES))
        timed_at = speed * (1 + BIASES[block]) * (1 + draw.uniform(-0.02, 0.02))
        sign = draw.choice((1, -1))
        running.say(
            PASS_TIMED,
            timed(
                fraction=sign * fraction,
                block=block,
                entry=f"{block}.A",
                seconds=2.0,
                length=round(2 * timed_at),
            ),
        )
        ran.append((asked, speed))
    return ran


def test_a_new_locomotive_never_runs_more_than_10_percent_over() -> None:
    """Over 200 trials no pass runs more than 10 % over the speed asked, and
    passes 30 to 40 run within 10 % of it either way."""
    for trial in range(200):
        ran = a_new_locomotive(trial)
        for n, (asked, speed) in enumerate(ran, start=1):
            assert speed <= 1.1 * asked, (trial, n, speed / asked)
            if n >= 30:
                assert speed >= 0.9 * asked, (trial, n, speed / asked)
