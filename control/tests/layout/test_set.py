"""`layout` lists on `tc49/layout/state/set` the transits whose points are set
(#1425).

A transit is set once every point its `align` asked for has been written, has
had its point gap since the last write that changed its position, and, where
the `align` marked it reported, says that position on `device/point`. It comes
off when a later `align` gives one of its points another position, or a
reported point of it reports another position. A crossing does not take it
off. Time is the injected clock's, driven here.
The rule itself, fed by hand, is `test_points.py`'s.

The bench railroad's `to_dn` throws `12` and `13`, and `straight` wants `12`
closed; the suite's own `align` adds `14` where it wants three points.
"""

from bus.bus import InProcessBus, Payload
from bus.clock import Clock

from tc49.layout import LayoutInterface
from tests.layout.railroad import (
    ALIGN,
    SET,
    align,
    commanded,
    energised,
    faces,
    heard,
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
