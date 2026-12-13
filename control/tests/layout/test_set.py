"""`layout` lists on `tc49/layout/state/set` the transits whose points are set
(#1425).

A transit is set once every point its `align` asked for has been written, has
had its point gap since the last write that changed its position, and, where
the `align` marked it reported, says that position on `device/point`. It comes
off when a later `align` gives one of its points another position, or a
reported point of it reports another position. A crossing does not take it
off. Time is the injected clock's, driven here.

The bench railroad's `to_dn` throws `12` and `13`, and `straight` wants `12`
closed; the suite's own `align` adds `14` where it wants three points.
"""

from tc49.layout import LayoutInterface
from tc49.lib.bus import InProcessBus, Payload
from tc49.lib.clock import Clock
from tests.layout.railroad import (
    ALIGN,
    SET,
    align,
    commanded,
    energised,
    faces,
    heard,
    lies,
    move,
    runs,
    settle,
    speeds,
    stand,
    wired,
)

GAP = 1.0
"""The gap the suite runs at, a round number to read the times by."""


def ready(
    gap: float = GAP,
) -> tuple[InProcessBus, LayoutInterface, Clock, list[tuple[str, Payload]]]:
    """A railroad with this point gap, and every `state/set` row it says,
    the one the build said first."""
    bus, app, clock = wired(point_gap=gap, sensor_silence_s=60.0)
    said = heard(bus, SET)
    bus.drain()
    return bus, app, clock, said


def listed(said: list[tuple[str, Payload]]) -> object:
    """The transits the last row lists."""
    return said[-1][1]["transits"]


def three(bus: InProcessBus, transit: str = "to_dn") -> None:
    """An `align` over `transit` carrying three points, all thrown."""
    bus.publish(
        ALIGN,
        {
            "connection": "crossover",
            "transit": transit,
            "points": [
                {"addr": addr, "position": "thrown", "reported": False}
                for addr in ("12", "13", "14")
            ],
        },
    )
    bus.drain()


def test_a_build_says_no_transit_is_set() -> None:
    _bus, _app, _clock, said = ready()
    assert [payload["transits"] for _topic, payload in said] == [[]]


def test_a_transit_is_listed_once_its_last_point_has_had_its_gap() -> None:
    """Written at 0, 1 and 2, the last point's gap ends at 3."""
    bus, app, clock, said = ready()
    three(bus)
    assert listed(said) == []

    settle(bus, app, clock, after=GAP)
    settle(bus, app, clock, after=GAP)
    settle(bus, app, clock, after=GAP / 2)
    assert listed(said) == []

    settle(bus, app, clock, after=GAP / 2)
    assert listed(said) == ["crossover.to_dn"]
    assert len(said) == 2


def test_a_reported_point_lists_its_transit_only_once_it_says_the_position() -> None:
    bus, app, clock, said = ready()
    align(bus, "crossover", "to_dn", reported=("12",))
    settle(bus, app, clock, after=GAP)
    settle(bus, app, clock, after=GAP)
    assert listed(said) == []

    lies(bus, "12", "closed")
    assert listed(said) == []

    lies(bus, "12", "thrown")
    assert listed(said) == ["crossover.to_dn"]


def hand(bus: InProcessBus, addr: str, position: str) -> None:
    """A point thrown by hand, an `align` naming no transit (ADR-0068)."""
    bus.publish(
        ALIGN,
        {
            "connection": None,
            "transit": None,
            "points": [{"addr": addr, "position": position, "reported": False}],
        },
    )
    bus.drain()


def listed_to_dn(
    gap: float = GAP,
) -> tuple[InProcessBus, LayoutInterface, Clock, list[tuple[str, Payload]]]:
    """`to_dn` asked for and listed, its two points past their gaps."""
    bus, app, clock, said = ready(gap)
    align(bus, "crossover", "to_dn")
    settle(bus, app, clock, after=gap)
    settle(bus, app, clock, after=gap)
    assert listed(said) == ["crossover.to_dn"]
    return bus, app, clock, said


def test_an_align_moving_a_shared_point_takes_the_transit_off_when_it_arrives() -> None:
    bus, app, clock, said = listed_to_dn()
    align(bus, "crossover", "straight")
    assert listed(said) == []

    settle(bus, app, clock, after=GAP)
    assert listed(said) == ["crossover.straight"]


def test_a_throw_by_hand_moving_one_of_its_points_takes_it_off() -> None:
    bus, app, clock, said = listed_to_dn()
    hand(bus, "13", "closed")
    assert listed(said) == []

    settle(bus, app, clock, after=GAP)
    hand(bus, "13", "thrown")
    settle(bus, app, clock, after=GAP)
    assert listed(said) == []


def test_an_align_writing_the_positions_already_shown_keeps_it_listed() -> None:
    """Locked again over points that lie right: both are written again a gap
    apart (#1136), and neither starts a gap, so no row drops it."""
    bus, app, clock, said = listed_to_dn()
    rows = len(said)
    align(bus, "crossover", "to_dn")
    hand(bus, "12", "thrown")
    settle(bus, app, clock, after=GAP / 2)
    settle(bus, app, clock, after=GAP)
    settle(bus, app, clock, after=GAP)
    assert listed(said) == ["crossover.to_dn"]
    assert len(said) == rows


def test_a_transit_locked_again_over_points_that_lie_right_is_listed_at_once() -> None:
    bus, app, clock, said = listed_to_dn()
    align(bus, "crossover", "straight")
    settle(bus, app, clock, after=GAP)
    assert listed(said) == ["crossover.straight"]

    align(bus, "crossover", "straight")
    assert listed(said) == ["crossover.straight"]
    hand(bus, "13", "closed")
    align(bus, "crossover", "straight")
    assert listed(said) == ["crossover.straight"]


def test_a_reported_point_saying_another_position_takes_it_off_until_it_comes_back() -> (
    None
):
    bus, app, clock, said = ready()
    align(bus, "crossover", "to_dn", reported=("12",))
    lies(bus, "12", "thrown")
    settle(bus, app, clock, after=GAP)
    settle(bus, app, clock, after=GAP)
    assert listed(said) == ["crossover.to_dn"]

    lies(bus, "12", "closed")
    assert listed(said) == []

    lies(bus, "12", "thrown")
    assert listed(said) == ["crossover.to_dn"]


def test_a_crossing_leaves_its_transit_listed() -> None:
    bus, app, clock, said = listed_to_dn()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    traction = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 15.0)

    assert speeds(traction)[-1] == ("3", 0.12)
    assert app.position == {"single": "dn_e"}
    settle(bus, app, clock, after=GAP)
    assert listed(said) == ["crossover.to_dn"]


def test_a_transit_with_no_points_is_listed_at_once() -> None:
    bus, _app, _clock, said = ready()
    bus.publish(ALIGN, {"connection": "crossover", "transit": "straight", "points": []})
    bus.drain()
    assert listed(said) == ["crossover.straight"]
