"""A move's sensors count in the order the train reaches them (#1492).

For a move out of X into Y the train reaches X's far sensor, then Y's entry
sensor, then Y's far sensor. A report that comes out of that order is not the
train: one from Y's entry sensor while the head is known to be short of X's far
sensor, and one from Y's far sensor before the head is in Y, unless Y's entry
sensor is unknown (`tc49.lib.following`).

Run on the line of `test_arrival.py`, X being `x` and Y `y` where a train is
carried through `x`, and Y being `x` where the train comes from `w`, where it
was placed. The confirm time is 0.3 s and the clear hold 1 s.
"""

import pytest
from bus.bus import Payload
from bus.inventory import MANUAL

from tests.layout.railroad import elapse, heard, reads, stand, takes, turns
from tests.layout.test_arrival import (
    CLEAR,
    ENTRY,
    FAR,
    SLOWING,
    STARTED,
    Rig,
    crossing,
    given,
    onward,
    stopped,
)

PASS_TIMED = "tc49/layout/pass_timed"


def through_x(y_far: str = "stop") -> Rig:
    """A train carried through `x` into `y` at `clear`, its head in `x` and
    short of `x.B`, running at its 60 km/h. `y.B` shows `y_far`."""
    rig = Rig()
    rig.shows({"w.B": "clear", "x.B": "clear", "y.B": y_far, "z.B": "clear"})
    rig.crosses()
    rig.read(ENTRY)
    onward(rig)
    rig.runs(6.0)
    rig.takes_out()
    return rig


def timed(seen: list[tuple[str, Payload]], block: str) -> list[Payload]:
    return [payload for _topic, payload in seen if payload["block"] == block]


# -- Y's entry sensor while the head is short of X's far sensor ---------------


def test_the_entry_report_with_the_head_short_writes_nothing() -> None:
    """The far stop `y.B` at `stop` would start is not started."""
    rig = through_x()

    reads(rig.bus, "y.A", "occupied")
    rig.runs(3.0)

    assert rig.wrote() == []


def test_the_pass_is_timed_from_the_entry_report_after_x_far_read() -> None:
    rig = through_x(y_far="clear")
    seen = heard(rig.bus, PASS_TIMED)
    reads(rig.bus, "y.A", "occupied")
    rig.runs(2.0)
    reads(rig.bus, "y.A", "clear")
    rig.runs(2.0)

    rig.read(FAR)
    reads(rig.bus, "y.A", "occupied")
    elapse(rig.clock, 2.5)
    reads(rig.bus, "y.B", "occupied")

    assert [payload["seconds"] for payload in timed(seen, "y")] == [pytest.approx(2.5)]


def test_after_x_far_has_reported_the_entry_report_counts() -> None:
    """Past `x.B` the limit is the 60 km/h of `y`. The entry report counts,
    so it starts the far stop in `y`, whose far end shows `stop`: the first
    step of the slowing toward creep speed."""
    rig = through_x()
    reads(rig.bus, FAR, "occupied")

    reads(rig.bus, "y.A", "occupied")

    assert rig.wrote() == given(SLOWING)


def test_with_x_far_unknown_the_entry_report_counts() -> None:
    rig = through_x()
    rig.unknown(FAR)

    reads(rig.bus, "y.A", "occupied")

    assert rig.wrote() == given(SLOWING)


def test_a_train_placed_in_x_counts_the_entry_report() -> None:
    """Nothing is known of where in `x` a placed train stands."""
    rig = Rig()
    rig.shows({"x.B": "clear", "y.B": "stop"})
    stand(rig.bus, "single", "x")
    onward(rig)
    rig.runs(6.0)
    rig.takes_out()

    reads(rig.bus, "y.A", "occupied")

    assert rig.wrote() == given(SLOWING)


def test_a_train_stopped_at_x_far_counts_the_entry_report() -> None:
    rig = crossing()
    rig.shows({"x.B": "clear", "y.B": "stop"})
    rig.read(ENTRY)
    rig.read(FAR)
    onward(rig)
    rig.runs(6.0)
    rig.takes_out()

    reads(rig.bus, "y.A", "occupied")

    assert rig.wrote() == given(SLOWING)


def test_a_train_whose_head_came_in_under_x_far_counts_the_entry_report() -> None:
    """`x.B` read `occupied` as the head came into `x`, so it has read: the
    head is not known to be short of it, as the dispatcher counts it."""
    rig = crossing()
    rig.shows({"x.B": "clear", "y.B": "stop"})
    rig.read(FAR)
    rig.read(ENTRY)
    onward(rig)
    rig.runs(6.0)
    rig.takes_out()

    reads(rig.bus, "y.A", "occupied")

    assert rig.wrote() == given(SLOWING)


def test_an_entry_report_out_of_order_leaves_the_train_at_the_stopping_speed() -> None:
    """`y.A` reports with the head short of `x.B`, and `x.B` reports after.
    Once the level at `y.A` has stood the front is in `y` with no count of
    how far it has run there: its limit is the stopping speed of `y`, 30
    km/h where `y` gives none, and not the 60 of its passing speed. It slows
    from 60 at its deceleration, 1.5 km/h a step, the first a half step, and
    with no count it does not creep."""
    rig = through_x()
    reads(rig.bus, "y.A", "occupied")
    reads(rig.bus, FAR, "occupied")
    assert rig.wrote() == []

    rig.runs(10.0)

    written = [speed for _addr, speed in rig.wrote()]
    assert written == pytest.approx([0.237 - 0.006 * n for n in range(20)] + [0.12])


# -- Y's far sensor before the head is in Y -----------------------------------


def test_the_far_report_before_the_head_is_in_writes_nothing() -> None:
    rig = crossing()
    seen = heard(rig.bus, PASS_TIMED)

    reads(rig.bus, FAR, "occupied")
    rig.runs(2.0)

    assert rig.wrote() == []
    assert seen == []


def test_the_move_is_still_outstanding_after_that_far_report() -> None:
    """The train's own pass stops it at the far sensor."""
    rig = crossing()
    rig.read(FAR)
    rig.read(FAR, "clear")

    rig.read(ENTRY)
    assert rig.wrote() == []
    reads(rig.bus, FAR, "occupied")
    assert rig.wrote() == []
    rig.arrives()
    assert rig.wrote() == stopped()


def test_the_head_coming_in_with_the_far_sensor_occupied_stops_the_train() -> None:
    rig = crossing()
    rig.read(FAR)

    reads(rig.bus, ENTRY, "occupied")

    assert rig.wrote() == stopped()


def test_the_far_report_still_counting_stops_the_head_coming_in_once_it_stands() -> (
    None
):
    rig = crossing()
    reads(rig.bus, FAR, "occupied")

    reads(rig.bus, ENTRY, "occupied")
    assert rig.wrote() == []

    rig.arrives()
    assert rig.wrote() == stopped()


def test_that_train_is_given_its_speed_back_by_the_clear_that_stands() -> None:
    rig = crossing()
    rig.read(FAR)
    rig.read(ENTRY)
    rig.takes_out()

    reads(rig.bus, FAR, "clear")
    rig.settle()

    assert rig.wrote() == given(STARTED)
    assert rig.reaches() == given()


def test_that_train_stands_while_the_far_sensor_goes_on_reporting() -> None:
    rig = crossing()
    rig.read(FAR)
    rig.read(ENTRY)
    rig.takes_out()

    rig.read(FAR)
    rig.read(FAR)

    assert rig.wrote() == []


def test_a_train_a_throttle_holds_is_stopped_and_given_nothing_back() -> None:
    rig = crossing(driving=MANUAL)
    takes(rig.bus, "single")
    turns(rig.bus, "single", 60)
    assert rig.reaches() == given(CLEAR)
    rig.read(FAR)
    assert rig.wrote() == []

    reads(rig.bus, ENTRY, "occupied")
    assert rig.takes_out() == stopped()

    reads(rig.bus, FAR, "clear")
    rig.runs(3.0)
    assert rig.wrote() == []


def test_with_the_entry_sensor_unknown_the_far_report_is_the_arrival() -> None:
    rig = crossing()
    rig.unknown(ENTRY)

    reads(rig.bus, FAR, "occupied")
    rig.arrives()
    assert rig.takes_out() == stopped()

    rig.settle()
    rig.read(FAR, "clear")
    assert rig.wrote() == []
