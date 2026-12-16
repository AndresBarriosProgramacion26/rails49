"""A train's speed changes under momentum, with every app that has a say in it
on one bus (rails49/.github#90).

`layout`, the scheduler and the dispatcher on the line of
`test_far_sensor_stop.py`, with `tc49.lib.invariants` held throughout. A speed
goes up at the bench locomotive's 10 km/h per second and down at its 15, or at
the coasting rate, 5, where a lever asks it, in steps 0.1 s apart, the first
step of a change half a step. No curve row is published, so each row is the
km/h over the 250 km/h assumed at full.
"""

from itertools import pairwise

from tests.layout.railroad import (
    POWER_WANTED,
    alive,
    reads,
    runs,
    settle,
    speeds,
    takes,
    turns,
)
from tests.system.test_far_sensor_stop import TRAIN, Railroad


def kmh(railroad: Railroad) -> list[float]:
    """Every speed written from the start, in scale km/h."""
    return [round(speed * 250, 6) for _addr, speed in speeds(railroad.written)]


def passes(railroad: Railroad, seconds: float) -> None:
    runs(railroad.bus, railroad.app, railroad.clock, seconds)


UP_TO_30 = [0.5, *(step + 0.5 for step in range(1, 30)), 30.0]
"""From rest to 30 km/h: half a step, then 1 km/h more each step."""
COASTING_FROM_30 = [29.75, *(29.75 - 0.5 * step for step in range(1, 60)), 0.0]
"""From 30 km/h to rest: half a step, then 0.5 km/h less each step."""


def test_a_lever_frame_is_reached_at_10_kmh_a_second_up_and_5_down() -> None:
    railroad = Railroad()
    takes(railroad.bus, TRAIN)

    turns(railroad.bus, TRAIN, 30)
    assert kmh(railroad) == [0.5]
    passes(railroad, 2.9)
    assert kmh(railroad) == UP_TO_30[:-1]
    passes(railroad, 0.1)
    assert kmh(railroad) == UP_TO_30
    passes(railroad, 1.0)
    assert kmh(railroad) == UP_TO_30

    alive(railroad.bus)
    turns(railroad.bus, TRAIN, 0)
    assert kmh(railroad) == [*UP_TO_30, 29.75]
    passes(railroad, 2.9)
    alive(railroad.bus)
    passes(railroad, 3.0)
    assert kmh(railroad) == [*UP_TO_30, *COASTING_FROM_30[:-1]]
    passes(railroad, 0.1)
    assert kmh(railroad) == [*UP_TO_30, *COASTING_FROM_30]
    passes(railroad, 1.0)
    assert kmh(railroad) == [*UP_TO_30, *COASTING_FROM_30]


def test_a_grants_start_goes_up_from_rest_to_the_limit() -> None:
    """`a.B` reads `occupied`, so the front is past it and the limit is the
    train's maximum speed, 30 km/h (#1659)."""
    railroad = Railroad()

    railroad.requests("b.A")
    assert kmh(railroad) == [0.5]
    passes(railroad, 2.9)
    assert kmh(railroad) == UP_TO_30[:-1]
    passes(railroad, 0.1)
    assert kmh(railroad) == UP_TO_30
    passes(railroad, 1.0)
    assert kmh(railroad) == UP_TO_30


def test_the_entry_report_under_stop_slows_it_at_one_rate_below_15_kmh_a_second() -> (
    None
):
    """`b`'s far signal shows `stop`. The train runs at 30 until the entry
    sensor's first `occupied` report, which starts its slowing toward creep
    speed at the creep point: at one rate, below its deceleration (#1885)."""
    railroad = Railroad()
    railroad.requests("b.A")
    passes(railroad, 3.0)
    assert kmh(railroad) == UP_TO_30

    reads(railroad.bus, "b.A", "occupied")
    passes(railroad, 1.0)
    slowing = kmh(railroad)[31:]
    assert len(slowing) == 11
    assert 29.25 < slowing[0] < 30.0
    downs = [before - after for before, after in pairwise(slowing)]
    assert all(0.0 < down < 1.5 for down in downs)
    assert max(downs) - min(downs) < 0.001


def test_a_power_off_while_the_speed_changes_stops_the_train_at_once() -> None:
    railroad = Railroad()
    railroad.requests("b.A")
    passes(railroad, 1.0)
    assert kmh(railroad) == UP_TO_30[:11]

    railroad.bus.publish(POWER_WANTED, {"power": "off"})
    railroad.bus.drain()
    assert kmh(railroad) == [*UP_TO_30[:11], 0.0]
    passes(railroad, 1.0)
    assert kmh(railroad) == [*UP_TO_30[:11], 0.0]


def test_a_lever_of_the_other_sign_while_the_speed_goes_up_stops_at_once() -> None:
    railroad = Railroad()
    takes(railroad.bus, TRAIN)
    turns(railroad.bus, TRAIN, 30)
    passes(railroad, 1.0)
    assert kmh(railroad) == UP_TO_30[:11]

    turns(railroad.bus, TRAIN, -30)
    assert kmh(railroad) == [*UP_TO_30[:11], 0.0]
    passes(railroad, 1.0)
    assert kmh(railroad) == [*UP_TO_30[:11], 0.0]


def test_the_far_sensor_while_the_speed_goes_up_leaves_it_going_up_to_the_arrival() -> (
    None
):
    """At 10.5 km/h, below the stopping speed of `b`, the entry report holds
    the train to that speed: its far signal shows `stop` (#1919). The far
    sensor's first report writes nothing, and the speed goes on up a step
    each 0.1 s until that report has stood: the arrival writes `0.0`
    (#1687)."""
    railroad = Railroad()
    railroad.requests("b.A")
    passes(railroad, 1.0)
    assert kmh(railroad) == UP_TO_30[:11]
    reads(railroad.bus, "b.A", "occupied")
    entered = len(kmh(railroad))

    reads(railroad.bus, "b.B", "occupied")
    assert len(kmh(railroad)) == entered
    passes(railroad, 0.2)
    assert railroad.completed == []
    passes(railroad, 0.2)
    assert len(railroad.completed) == 1
    written = kmh(railroad)
    assert written[:-1] == UP_TO_30[: len(written) - 1]
    assert written[-2] > 10.5
    assert written[-1] == 0.0
    passes(railroad, 1.0)
    assert kmh(railroad) == written


def test_a_clear_that_stands_for_the_clear_hold_gives_the_speed_back_from_rest() -> (
    None
):
    """The far sensor's `occupied` stood before the head came in, so the
    entry report stops the train from 30 km/h at once. The `clear` that
    stands gives it its speed back from rest, up to the stopping speed of
    `b`, which gives none: its maximum speed. Running steady there, it slows
    toward creep speed (#1885)."""
    railroad = Railroad()
    railroad.requests("b.A")
    passes(railroad, 3.0)
    reads(railroad.bus, "b.B", "occupied")
    settle(railroad.bus, railroad.app, railroad.clock, after=0.3)
    reads(railroad.bus, "b.A", "occupied")
    assert kmh(railroad) == [*UP_TO_30, 0.0]

    reads(railroad.bus, "b.B", "clear")
    settle(railroad.bus, railroad.app, railroad.clock, after=0.95)
    assert kmh(railroad) == [*UP_TO_30, 0.0]

    settle(railroad.bus, railroad.app, railroad.clock, after=0.1)
    assert kmh(railroad) == [*UP_TO_30, 0.0, 0.5]
    passes(railroad, 3.0)
    assert kmh(railroad) == [*UP_TO_30, 0.0, *UP_TO_30]
    passes(railroad, 1.0)
    slowing = kmh(railroad)[2 * len(UP_TO_30) + 1 :]
    assert slowing == sorted(slowing, reverse=True)
    assert 10.0 < slowing[-1] < 30.0
