"""The simulator lists a transit on `tc49/layout/state/set` as soon as an
`align` names it (#1425).

It throws no points, so a transit is set the moment it is asked for. It comes
off when a later `align` gives one of its points another position.

Driven at the layout interface: `align` in, the row out.
"""

from typing import cast

from tc49.bench.runner import placement
from tc49.lib.bus import InProcessBus, Payload
from tc49.lib.clock import Clock
from tests.harness import load
from tests.simulator.test_placement import simulator

ALIGN = "tc49/layout/align"
SET = "tc49/layout/state/set"


def build() -> tuple[InProcessBus, list[list[str]]]:
    """A simulator on `crossover-yard`, and each `state/set` row it says."""
    layout, _roster, scenario = load("crossover-yard/meet")
    bus = InProcessBus(Clock())
    simulator(bus, layout, placement(scenario.trains))
    said: list[list[str]] = []
    bus.subscribe(SET, lambda _topic, payload: said.append(payload["transits"]))
    bus.drain()
    return bus, said


def align(bus: InProcessBus, transit: str | None, points: dict[str, str]) -> None:
    """An `align` for `transit`, `<connection>.<transit>`, or a throw by hand
    where it is None, asking each point for its position."""
    connection, name = transit.split(".") if transit else (None, None)
    payload = {
        "connection": connection,
        "transit": name,
        "points": [
            {"addr": addr, "position": position, "reported": False}
            for addr, position in points.items()
        ],
    }
    bus.publish(ALIGN, cast(Payload, payload))
    bus.drain()


def test_a_build_says_no_transit_is_set() -> None:
    _bus, said = build()
    assert said == [[]]


def test_an_align_lists_its_transit_at_once() -> None:
    bus, said = build()
    align(bus, "west_ladder.to_dn", {"1": "thrown"})
    assert said[-1] == ["west_ladder.to_dn"]


def test_a_second_transit_listed_keeps_the_list_sorted() -> None:
    bus, said = build()
    align(bus, "west_ladder.to_dn", {"1": "thrown"})
    align(bus, "east_ladder.to_dn", {"2": "closed"})
    assert said[-1] == ["east_ladder.to_dn", "west_ladder.to_dn"]


def test_a_later_align_moving_one_of_its_points_takes_it_off() -> None:
    bus, said = build()
    align(bus, "west_ladder.to_dn", {"1": "thrown", "3": "closed"})
    align(bus, "west_ladder.to_up", {"1": "closed"})
    assert said[-1] == ["west_ladder.to_up"]


def test_a_throw_by_hand_moving_one_of_its_points_takes_it_off() -> None:
    bus, said = build()
    align(bus, "west_ladder.to_dn", {"1": "thrown"})
    align(bus, None, {"1": "closed"})
    assert said[-1] == []


def test_an_align_asking_the_same_positions_keeps_it_and_says_nothing() -> None:
    bus, said = build()
    align(bus, "west_ladder.to_dn", {"1": "thrown"})
    align(bus, "west_ladder.to_up", {"1": "thrown"})
    align(bus, None, {"1": "thrown"})
    assert said[-1] == ["west_ladder.to_dn", "west_ladder.to_up"]
    align(bus, "west_ladder.to_dn", {"1": "thrown"})
    assert said == [
        [],
        ["west_ladder.to_dn"],
        ["west_ladder.to_dn", "west_ladder.to_up"],
    ]


def test_an_align_that_cannot_be_read_changes_nothing() -> None:
    bus, said = build()
    align(bus, "west_ladder.to_dn", {"1": "thrown"})
    for payload in ("west_ladder.to_up", {}, {"points": None}):
        bus.publish(ALIGN, cast(Payload, payload))
        bus.drain()
    assert said == [[], ["west_ladder.to_dn"]]
