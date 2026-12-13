"""A transit's points are asked for when it is locked (#1430, spec #1425).

The dispatcher sends `tc49/layout/align` for a transit when it locks the
transit to a train, not when it grants the move over it: at a launch, for a
grant's own transit where the grant newly locks it, and for the increment it
locks ahead. A transit that conflicts with an earlier transit of the same
route that the train still holds waits for its `align` until the train
releases the last such transit.

Driven by the batch loop on `reversing-loops`, read off the trace. `looper`
stands in A1 and goes to A2 round a loop, out through j1 by one transit and
back through it by another that conflicts with the first.
"""

from typing import Any

import pytest

from tc49.dispatcher import FullRoute, Incremental
from tc49.lib.scenario import RequestSpec, Scenario, TrainSpec
from tests.harness import events, load, run, stock

LOOP = [
    "j1.A1_A__CE1_B",
    "j5.C2_A__CE1_A",
    "j4.C2_B__CW_B",
    "j1.A2_A__CW_A",
]
"""`looper`'s transits from A1 to A2, in route order: out through j1 and back
through it."""


def trace_of(strategy: type[Incremental | FullRoute], *requests: str) -> str:
    """The trace of a batch run with each of `requests` submitted:
    `looper` from A1 to A2, `crosser` from A1 to CW, `mover` from C4 to A2."""
    stood = {
        "looper": TrainSpec("A1", "B-to-A"),
        "crosser": TrainSpec("A1", "B-to-A"),
        "mover": TrainSpec("C4", "B-to-A"),
    }
    asked = {
        "looper": RequestSpec("looper", "A1.A", ("A2.A",)),
        "crosser": RequestSpec("crosser", "A1.A", ("CW.A",)),
        "mover": RequestSpec("mover", "C4.A", ("A2.A",)),
    }
    layout, _, _ = load("reversing-loops/positions")
    scenario = Scenario(
        "align-at-lock",
        "reversing-loops",
        {train: stood[train] for train in requests},
        tuple(asked[train] for train in requests),
    )
    return run(layout, stock(**dict.fromkeys(requests, 250)), scenario, strategy)


def named(line: dict[str, Any]) -> str:
    """The transit an `align` names, as `connection.transit`."""
    return f"{line['connection']}.{line['transit']}"


def lines(trace: str) -> list[dict[str, Any]]:
    """The trace's `align`, lock and grant lines, in order."""
    kept = ("align", "lock_granted", "lock_released", "move_granted")
    return [line for line in events(trace) if line["event"] in kept]


def aligned_before_each_grant(trace: str) -> list[list[str]]:
    """The transits aligned before the first `move_granted`, then between it
    and the next, and so on; the last list is what follows the last grant."""
    spans: list[list[str]] = [[]]
    for line in lines(trace):
        if line["event"] == "align":
            spans[-1].append(named(line))
        elif line["event"] == "move_granted":
            spans.append([])
    return spans


def test_an_incremental_launch_aligns_the_first_transit_and_the_one_ahead() -> None:
    """The launch locks the first transit and the first grant locks the
    increment ahead: both are aligned before the first `move_granted`."""
    spans = aligned_before_each_grant(trace_of(Incremental, "looper"))

    assert spans[0] == LOOP[:2]


def test_a_grant_aligns_only_the_transit_it_locks_ahead() -> None:
    """Each later grant is over a transit aligned when it was locked ahead,
    and aligns the next one. The way back through j1 is held back, so the
    grant before it aligns nothing."""
    spans = aligned_before_each_grant(trace_of(Incremental, "looper"))

    assert spans[1:3] == [[LOOP[2]], []]


def test_a_grant_that_newly_locks_its_transit_aligns_it_before_the_grant() -> None:
    """`crosser` holds j1 while `mover` is refused the transit through it.
    The grant that locks it at last aligns it, once, before its
    `move_granted`."""
    trace = trace_of(Incremental, "crosser", "mover")
    transit = "j1.A2_A__CE2_B"
    found = [
        (line["event"], line.get("train"))
        for line in lines(trace)
        if transit in line.get("resources", [])
        or (line["event"] == "align" and named(line) == transit)
        or line.get("transit") == transit
    ]

    assert found[:3] == [
        ("lock_granted", "mover"),
        ("align", None),
        ("move_granted", "mover"),
    ]
    assert [named(line) for line in events(trace, "align")].count(transit) == 1


@pytest.mark.parametrize("strategy", [Incremental, FullRoute])
def test_the_way_back_through_a_junction_waits_for_the_way_out_to_be_released(
    strategy: type[Incremental | FullRoute],
) -> None:
    """The way back through j1 conflicts with the way out. Its `align` is
    sent at the `lock_released` that frees the way out, and not before."""
    trace = lines(trace_of(strategy, "looper"))
    freed = next(
        at
        for at, line in enumerate(trace)
        if line["event"] == "lock_released" and LOOP[0] in line["resources"]
    )
    back = [
        at
        for at, line in enumerate(trace)
        if line["event"] == "align" and named(line) == LOOP[3]
    ]

    assert back == [freed + 1]


@pytest.mark.parametrize("strategy", [Incremental, FullRoute])
def test_every_transit_of_the_loop_is_aligned_once(
    strategy: type[Incremental | FullRoute],
) -> None:
    aligned = [named(line) for line in events(trace_of(strategy, "looper"), "align")]

    assert aligned == LOOP
