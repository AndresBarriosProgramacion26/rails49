"""A pass timed: a train with one locomotive running through a block at one
steady speed is said on `tc49/layout/pass_timed`, with how long its head took
from the entry sensor to the far sensor (rails49/.github#90).

Run on the bench railroad, `up_w` and `dn_e` giving a passing speed of 30
km/h (`through`). `single`, one locomotive at address `3`, stands in `up_w`
with its nose to `up_w.B` and is moved over `crossover.to_dn` into `dn_e`, in
at `dn_e.A`. `up_w.B` reads `stop`, so the train starts at 30 km/h, the
stopping speed of a block that gives none, and `dn_e.B` shows `clear`, so it
runs at the 30 km/h of `dn_e` there and the entry report changes no speed
(#1659, #1885). No curve row is published, so 30 km/h is written as 0.12, its
part of the 250 km/h assumed at full. `dn_e` is 1000 mm long, and the far
sensor's report writes no speed: the train is stopped once that report has
stood.
"""

import pytest
from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import AUTOMATIC, MANUAL

from tc49.layout import LayoutInterface
from tc49.lib.layout import Layout
from tests.layout import test_block_speeds
from tests.layout.railroad import (
    ASPECTS,
    DEVICE_TRACK,
    POWER_WANTED,
    WANTED_TRACTION,
    align,
    document,
    elapse,
    energised,
    faces,
    heard,
    move,
    reads,
    runs,
    stand,
    takes,
    turns,
    unhurried,
)
from tests.layout.test_arrival import CLEAR, Rig

PASS_TIMED = "tc49/layout/pass_timed"
STOPPING = 30.0
"""The stopping speed of a block that gives none, in scale km/h."""
STARTED_S = 4.0
"""Longer than a start to 30 km/h takes under momentum, 3 s."""
Wired = tuple[InProcessBus, LayoutInterface, Clock]


def through() -> Layout:
    """The bench, `up_w` and `dn_e` giving a passing speed of 30 km/h."""
    doc = document()
    for block in ("up_w", "dn_e"):
        doc["blocks"][block]["passing_speed"] = STOPPING
    return Layout.from_document(doc)


def bench(driving: str = AUTOMATIC) -> Wired:
    """A live railroad on `through`, `dn_e.B` and `up_w.A` showing `clear`
    and every other end `stop`: no train runs in a far stop."""
    wired = unhurried(driving, through())
    bus = wired[0]
    bus.publish(ASPECTS, {"aspects": {"dn_e.B": "clear", "up_w.A": "clear"}})
    bus.drain()
    return wired


def placed(train: str = "single", driving: str = AUTOMATIC) -> Wired:
    """A live railroad with `train` standing in `up_w`, its nose to `up_w.B`."""
    wired = bench(driving)
    bus = wired[0]
    energised(bus)
    stand(bus, train, "up_w")
    faces(bus, **{train: "up_w.A-to-B"})
    return wired


def crosses(wired: Wired, train: str = "single") -> None:
    """The move into `dn_e`, acted on."""
    bus = wired[0]
    align(bus, "crossover", "to_dn")
    move(bus, train, "crossover", "to_dn", "dn_e", last=True)


def running(train: str = "single", driving: str = AUTOMATIC) -> Wired:
    """`train` on its move into `dn_e`, at a speed that has stopped changing.
    In `manual` a throttle holds it, the lever at 30 km/h."""
    wired = placed(train, driving)
    if driving == MANUAL:
        takes(wired[0], train)
    crosses(wired, train)
    if driving == MANUAL:
        turns(wired[0], train, STOPPING)
    steady(wired)
    return wired


def steady(wired: Wired) -> None:
    """Time passing until the start's speed has stopped changing."""
    runs(*wired, STARTED_S)


def passes(wired: Wired, seconds: float = 2.5) -> None:
    """The head at `dn_e.A` and, `seconds` later, at `dn_e.B`."""
    bus, _app, clock = wired
    reads(bus, "dn_e.A", "occupied")
    elapse(clock, seconds)
    reads(bus, "dn_e.B", "occupied")


def said(frames: list[tuple[str, Payload]]) -> list[Payload]:
    """The payloads of the frames heard, in order."""
    return [payload for _topic, payload in frames]


def test_a_steady_pass_is_published_in_the_turn_of_the_far_report() -> None:
    """That report writes no speed: the train is stopped at the arrival,
    once the report has stood."""
    wired = placed()
    bus = wired[0]
    crosses(wired)
    steady(wired)
    frames = heard(bus, "tc49/layout/#")
    bus.drain()
    frames.clear()

    passes(wired, 2.5)

    told = [
        (topic, payload)
        for topic, payload in frames
        if topic == PASS_TIMED or topic.startswith(WANTED_TRACTION)
    ]
    assert [topic for topic, _payload in told] == [PASS_TIMED]
    assert told[0][1] == {
        "train": "single",
        "block": "dn_e",
        "entry": "dn_e.A",
        "seconds": pytest.approx(2.5),
        "length": 1000,
        "cars": 1,
        "addr": "3",
        "fraction": 0.12,
    }
    assert list(told[0][1]) == [
        "train",
        "block",
        "entry",
        "seconds",
        "length",
        "cars",
        "addr",
        "fraction",
    ]


def test_the_far_sensor_reporting_again_publishes_nothing_more() -> None:
    wired = running()
    bus = wired[0]
    seen = heard(bus, PASS_TIMED)
    passes(wired)
    assert len(seen) == 1

    reads(bus, "dn_e.B", "occupied")
    reads(bus, "dn_e.B", "clear")
    reads(bus, "dn_e.B", "occupied")

    assert len(seen) == 1


def test_a_far_report_with_no_entry_report_before_it_publishes_nothing() -> None:
    wired = running()
    bus, _app, clock = wired
    seen = heard(bus, PASS_TIMED)

    elapse(clock, 2.5)
    reads(bus, "dn_e.B", "occupied")

    assert seen == []


def test_an_entry_report_while_the_starts_speed_changes_publishes_nothing() -> None:
    """The entry sensor reports a second into the start, at 10.5 km/h, and
    the far sensor once the train runs at its 30."""
    wired = placed()
    bus = wired[0]
    seen = heard(bus, PASS_TIMED)
    crosses(wired)
    runs(*wired, 1.0)

    reads(bus, "dn_e.A", "occupied")
    steady(wired)
    reads(bus, "dn_e.B", "occupied")

    assert seen == []


def on_the_line(far_clear: bool) -> Rig:
    """`single` on the line of `test_arrival.py`, its move into `x` acted on
    and the train running steady at the 60 km/h `w` gives. `x.B` shows
    `clear` where `far_clear` says so, and `stop` otherwise."""
    rig = Rig(far_clear=far_clear)
    rig.shows({"w.B": "clear", "x.B": "clear" if far_clear else "stop"})
    rig.crosses()
    rig.runs(7.0)
    return rig


def test_a_change_of_speed_at_the_entry_report_publishes_nothing() -> None:
    """`x.B` shows `stop`, so the entry report starts the train's far stop:
    it slows from the 60 km/h of `w` toward creep speed, and the far report
    comes while it slows."""
    rig = on_the_line(far_clear=False)
    seen = heard(rig.bus, PASS_TIMED)
    assert rig.takes_out()[-1:] == [("3", 0.24)]

    reads(rig.bus, "x.A", "occupied")
    rig.runs(STARTED_S)
    assert 0.04 < rig.takes_out()[-1][1] < 0.24
    reads(rig.bus, "x.B", "occupied")

    assert seen == []


def test_a_change_of_one_step_at_the_entry_report_publishes_nothing() -> None:
    """On the line of `test_block_speeds.py`: `a` gives 30.5 km/h and `b`
    30, both far signals showing `clear`. `a.B` gives no report, so the front
    is in `a` until `b.A` reports, and the change to the 30 of `b` is one
    step, written in the turn of the entry report: the speed does not change
    after that report, and the change still counts as a change within the
    pass."""
    rig = test_block_speeds.Rig(a={"passing_speed": 30.5}, b={"passing_speed": 30})
    rig.shows(a="clear", b="clear")
    seen = heard(rig.bus, PASS_TIMED)
    rig.moves("b")
    rig.runs(5.0)
    assert rig.kmh()[-1:] == [30.5]

    rig.reads("b.A")
    assert rig.kmh() == [30.0]
    elapse(rig.clock, 2.5)
    rig.reads("b.B")

    assert rig.kmh() == []
    assert seen == []


def test_a_pass_at_one_limit_through_two_blocks_is_published() -> None:
    """`x.B` shows `clear`, so `x` gives the 60 km/h `w` gives: the entry
    report changes no speed, and one pass at 60 km/h, written as 0.24, is
    said."""
    rig = on_the_line(far_clear=True)
    seen = heard(rig.bus, PASS_TIMED)

    reads(rig.bus, "x.A", "occupied")
    elapse(rig.clock, 1.0)
    reads(rig.bus, "x.B", "occupied")

    assert [(told["seconds"], told["fraction"]) for told in said(seen)] == [
        (pytest.approx(1.0), 0.24)
    ]


def test_a_power_off_and_on_between_the_two_reports_publishes_nothing() -> None:
    """The cut writes `0.0` and `on` gives the train its 30 km/h again, so
    the far report finds the speed the entry report found, changed between."""
    wired = running()
    bus = wired[0]
    seen = heard(bus, PASS_TIMED)
    written = heard(bus, f"{WANTED_TRACTION}/3")
    reads(bus, "dn_e.A", "occupied")

    for word in ("off", "on"):
        bus.publish(POWER_WANTED, {"power": word})
        bus.drain()
    steady(wired)
    assert said(written)[-1]["speed"] == 0.12
    reads(bus, "dn_e.B", "occupied")

    assert seen == []


def test_a_supply_the_hardware_reports_off_between_the_two_reports_publishes_nothing() -> (
    None
):
    """A short: `device/track` says `off` with no press. Nothing is written,
    the train stands for 20 s and runs on at its 0.12 when the supply is
    back, so the seconds between its two reports hold the outage."""
    wired = running()
    bus, _app, clock = wired
    seen = heard(bus, PASS_TIMED)
    written = heard(bus, f"{WANTED_TRACTION}/3")
    bus.drain()
    written.clear()
    reads(bus, "dn_e.A", "occupied")

    bus.publish(DEVICE_TRACK, {"power": "off"})
    bus.drain()
    elapse(clock, 20.0)
    energised(bus)
    elapse(clock, 2.0)
    assert said(written) == []
    reads(bus, "dn_e.B", "occupied")

    assert seen == []


@pytest.mark.parametrize("train", ["topped", "freight_1"])
def test_a_train_without_exactly_one_addressed_locomotive_publishes_nothing(
    train: str,
) -> None:
    """`topped` has two addressed locomotives and `freight_1` one with no
    address."""
    wired = running(train)
    seen = heard(wired[0], PASS_TIMED)

    passes(wired)

    assert seen == []


def test_a_locomotive_with_no_address_beside_the_one_does_not_count() -> None:
    """`van`: a locomotive at address `9` and one with no decoder."""
    wired = running("van")
    seen = heard(wired[0], PASS_TIMED)

    passes(wired)

    assert [(told["train"], told["addr"], told["cars"]) for told in said(seen)] == [
        ("van", "9", 2)
    ]


def test_in_manual_a_train_no_throttle_holds_publishes_nothing() -> None:
    wired = placed(driving=MANUAL)
    seen = heard(wired[0], PASS_TIMED)
    crosses(wired)
    steady(wired)

    passes(wired)

    assert seen == []


def test_a_held_train_pushed_by_hand_with_its_lever_at_0_publishes_nothing() -> None:
    """The speed written to its locomotive is `0.0` at both reports."""
    wired = placed(driving=MANUAL)
    takes(wired[0], "single")
    seen = heard(wired[0], PASS_TIMED)
    crosses(wired)
    steady(wired)

    passes(wired)

    assert seen == []


def test_a_train_a_throttle_holds_publishes_one_with_the_lever_steady() -> None:
    wired = running(driving=MANUAL)
    seen = heard(wired[0], PASS_TIMED)

    passes(wired)

    assert [(told["train"], told["fraction"]) for told in said(seen)] == [
        ("single", 0.12)
    ]


def test_a_lever_changed_between_the_two_reports_publishes_nothing() -> None:
    """The lever goes to 20 km/h and back to 30, so the far report finds the
    speed the entry report found."""
    wired = running(driving=MANUAL)
    bus = wired[0]
    seen = heard(bus, PASS_TIMED)
    written = heard(bus, f"{WANTED_TRACTION}/3")
    reads(bus, "dn_e.A", "occupied")

    turns(bus, "single", 20.0)
    steady(wired)
    turns(bus, "single", STOPPING)
    steady(wired)
    assert said(written)[-1]["speed"] == 0.12
    reads(bus, "dn_e.B", "occupied")

    assert seen == []


def test_the_two_reports_in_one_turn_publish_nothing() -> None:
    wired = running()
    seen = heard(wired[0], PASS_TIMED)

    passes(wired, seconds=0.0)

    assert seen == []


def test_a_train_entering_by_b_is_timed_to_the_blocks_a_end() -> None:
    """From `dn_e` back over the crossover into `up_w`: in at `up_w.B`, and
    `up_w.A` is the far sensor. The locomotive runs nose-first that way too,
    so the fraction is positive."""
    wired = bench()
    bus, _app, clock = wired
    energised(bus)
    stand(bus, "single", "dn_e")
    faces(bus, single="dn_e.B-to-A")
    align(bus, "crossover", "to_dn")
    move(bus, "single", "crossover", "to_dn", "up_w", last=True)
    steady(wired)
    seen = heard(bus, PASS_TIMED)

    reads(bus, "up_w.B", "occupied")
    elapse(clock, 4.0)
    reads(bus, "up_w.A", "occupied")

    assert said(seen) == [
        {
            "train": "single",
            "block": "up_w",
            "entry": "up_w.B",
            "seconds": pytest.approx(4.0),
            "length": 1000,
            "cars": 1,
            "addr": "3",
            "fraction": 0.12,
        }
    ]


def test_a_propelled_pass_states_the_fraction_negative() -> None:
    """The train's nose points away from the end it leaves `up_w` by, so its
    locomotive is written `-0.12`."""
    wired = bench()
    bus = wired[0]
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.B-to-A")
    crosses(wired)
    steady(wired)
    seen = heard(bus, PASS_TIMED)

    passes(wired)

    assert [told["fraction"] for told in said(seen)] == [-0.12]


# -- on the line of `test_arrival.py`, where a further move has somewhere to go --


def test_a_pass_carried_through_by_a_further_move_is_published() -> None:
    """The move into `y` is acted on between the two reports of `x`, with the
    front short of `x.B`, so the limit is the 60 km/h of `x` as before,
    nothing is written and the pass through `x` counts. Past `x.B` the train
    gains speed from there."""
    rig = Rig()
    seen = heard(rig.bus, PASS_TIMED)
    rig.crosses("x")
    rig.runs(7.0)
    rig.takes_out()

    reads(rig.bus, "x.A", "occupied")
    faces(rig.bus, **{rig.train: "x.A-to-B"})
    rig.crosses("y")
    assert rig.app.position == {rig.train: "y"}
    elapse(rig.clock, 2.5)
    assert rig.wrote() == []
    reads(rig.bus, "x.B", "occupied")

    assert [(told["block"], told["entry"], told["seconds"]) for told in said(seen)] == [
        ("x", "x.A", pytest.approx(2.5))
    ]
    rig.runs(1.0)
    assert all(speed > CLEAR for _addr, speed in rig.takes_out())


def test_a_far_sensor_a_train_runs_on_past_reports_again_and_says_no_more() -> None:
    """Carried through into `y`, the train is not stopped at `x.B`: its
    next report a second later, and the one after a `clear`, say no more."""
    rig = Rig()
    seen = heard(rig.bus, PASS_TIMED)
    rig.crosses("x")
    rig.runs(7.0)
    reads(rig.bus, "x.A", "occupied")
    faces(rig.bus, **{rig.train: "x.A-to-B"})
    rig.crosses("y")
    elapse(rig.clock, 2.5)
    reads(rig.bus, "x.B", "occupied")
    assert len(seen) == 1

    rig.runs(1.0)
    reads(rig.bus, "x.B", "occupied")
    reads(rig.bus, "x.B", "clear")
    reads(rig.bus, "x.B", "occupied")

    assert len(seen) == 1
