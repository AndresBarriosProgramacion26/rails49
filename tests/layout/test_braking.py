"""A train `layout` drives that brakes for the target of a centered stop
(#1663): what a throttle that takes it, a loop that comes late, a curve row
and a stop at once do to that braking. It is the one braking `layout` makes:
a far sensor starts none (#1687).

Run on the line of `test_centered_stop.py`: `express`, 200 mm, in N, into a
1000 mm `centered` block `b` whose stopping speed is 30 km/h, its whole train
in and braking for its target below 29 km/h. No curve row is published, so
each row is the km/h over the 250 km/h assumed at full.
"""

import pytest

from tc49.lib.inventory import MANUAL
from tests.layout.railroad import (
    POWER_WANTED,
    fitted,
    gives,
    line,
    removed,
    settle,
    switches,
    takes,
    turns,
)
from tests.layout.test_centered_stop import TRAIN, Rig, braking_for_its_target, steps


def braking(deceleration: float = 15, taken: bool = False) -> Rig:
    """`braking_for_its_target`, with nothing written since. Where `taken`, a
    throttle takes the train as it brakes."""
    rig = braking_for_its_target(deceleration)
    rig.written.clear()
    if taken:
        takes(rig.bus, TRAIN)
    return rig


def kmh(rig: Rig) -> list[float]:
    return [speed for _at, speed in rig.written]


def powers(rig: Rig, word: str) -> None:
    rig.bus.publish(POWER_WANTED, {"power": word})
    rig.bus.drain()


# -- a throttle that takes a train as it brakes ----------------------------------


def test_a_nonzero_frame_writes_nothing_to_a_train_braking_for_its_target() -> None:
    """The braking goes on to its `0.0` as in the same run with no throttle."""
    quiet, taken = braking(), braking(taken=True)

    turns(taken.bus, TRAIN, 20)
    assert kmh(taken) == []
    for rig in (quiet, taken):
        rig.runs(30.0)

    assert kmh(taken) == kmh(quiet)
    assert kmh(taken)[-1] == 0.0


def test_a_levers_0_leaves_a_braking_that_falls_faster_than_the_train_as_it_is() -> (
    None
):
    """`express` slows at 15 km/h per second, and the braking for its target
    at that rate or higher."""
    quiet, taken = braking(), braking(taken=True)

    turns(taken.bus, TRAIN, 0)
    for rig in (quiet, taken):
        rig.runs(30.0)

    assert kmh(taken) == kmh(quiet)


def test_a_levers_0_during_a_braking_falls_at_the_trains_deceleration_above_it() -> (
    None
):
    """With a deceleration of 60 km/h per second the braking is held to the
    final braking rate, 45, 4.5 km/h a step: from the step after the lever's
    `0` the speed falls at 60, 6 km/h a step."""
    rig = braking(deceleration=60, taken=True)
    rig.runs(0.2)
    assert steps(kmh(rig)) == pytest.approx([4.5])
    rig.written.clear()

    turns(rig.bus, TRAIN, 0)
    rig.runs(1.0)

    falling = kmh(rig)
    assert falling[-1] == 0.0
    assert steps(falling)[:-1] == pytest.approx([6.0] * (len(falling) - 2))


# -- a loop that comes late -------------------------------------------------------


def lasts(rig: Rig, late: float, stalled: float = 0.0) -> float:
    """How long after now the braking's `0.0` is written, where the loop
    calls `settle()` `late` seconds after each step is due, as a loop that
    waits for `due()` and is then held up does. `stalled` is how late its
    first turn is on top."""
    began = rig.clock.now
    rig.clock.advance(began + stalled)
    while 0.0 not in kmh(rig):
        due = rig.app.due()
        assert due is not None
        settle(rig.bus, rig.app, rig.clock, after=max(due - rig.clock.now, 0.0) + late)
    return rig.clock.now - began


def test_a_loop_late_at_every_step_does_not_lengthen_the_braking() -> None:
    """A loop 20 ms late at each step writes the `0.0` 20 ms late, not once
    for each step."""
    on_time, late = braking(), braking()

    assert lasts(late, late=0.02) == pytest.approx(
        lasts(on_time, late=0.0) + 0.02, abs=0.001
    )


def test_a_loop_held_up_catches_the_braking_up() -> None:
    """The steps that came due in 0.3 s are written one a turn, each turn at
    once after the last, and the `0.0` comes when it was due."""
    on_time, held_up = braking(), braking()

    assert lasts(held_up, late=0.0, stalled=0.3) == pytest.approx(
        lasts(on_time, late=0.0), abs=0.001
    )
    assert kmh(held_up) == kmh(on_time)


# -- the curve a braking is read off ----------------------------------------------


def test_a_curve_row_that_comes_during_a_braking_moves_no_step_of_it() -> None:
    """A line to 100 km/h at full would write each speed as a larger
    fraction."""
    quiet, fitted_during = braking(), braking()

    fitted(fitted_during.bus, "3", line(100))
    for rig in (quiet, fitted_during):
        rig.runs(30.0)

    assert kmh(fitted_during) == kmh(quiet)


# -- what leaves a braking as it is ----------------------------------------------


def test_on_writes_nothing_to_a_train_braking() -> None:
    quiet, powered = braking(), braking()

    powers(powered, "on")
    assert kmh(powered) == []
    for rig in (quiet, powered):
        rig.runs(30.0)

    assert kmh(powered) == kmh(quiet)


# -- what ends a braking ---------------------------------------------------------


def test_a_cut_ends_a_braking_at_once() -> None:
    rig = braking()

    powers(rig, "off")

    assert kmh(rig) == [0.0]
    rig.runs(1.0)
    assert kmh(rig) == [0.0]


def test_a_release_in_automatic_ends_a_braking_at_once() -> None:
    """Taken by a throttle as it brakes, and released: its move ended with
    the whole train in, so it has none outstanding, and a release writes it
    `0.0` (ADR-0081)."""
    rig = braking(taken=True)

    gives(rig.bus, TRAIN)

    assert kmh(rig) == [0.0]
    rig.runs(1.0)
    assert kmh(rig) == [0.0]


def test_a_removal_ends_a_braking_at_once() -> None:
    rig = braking()

    removed(rig.bus, TRAIN)

    assert kmh(rig) == [0.0]
    rig.runs(1.0)
    assert kmh(rig) == [0.0]


def test_a_move_onward_ends_the_braking_and_the_train_goes_on_from_its_speed() -> None:
    """The move into `c` takes the train on from the speed it has, at its
    acceleration, 10 km/h per second: 1 km/h a step."""
    rig = braking()
    rig.runs(0.2)
    before = rig.speed
    rig.written.clear()

    rig.moves("c")
    rig.runs(0.3)

    assert kmh(rig) == pytest.approx([before + 1.0, before + 2.0, before + 3.0])


def held_back(taken: bool = False) -> Rig:
    """`braking`, and a move back into `a` held for the `0.0` its braking
    ends with. Where `taken`, a throttle took the train as it braked, and
    the railroad is in `manual`."""
    rig = braking(taken=taken)
    if taken:
        switches(rig.bus, MANUAL)
    rig.backs()
    assert rig.app.position[TRAIN] == "b"
    return rig


def test_a_move_held_for_a_braking_that_a_cut_ends_is_acted_on_at_on() -> None:
    rig = held_back()

    powers(rig, "off")
    rig.runs(0.1)
    assert kmh(rig) == [0.0]
    assert rig.app.position[TRAIN] == "b"

    powers(rig, "on")
    assert rig.app.position[TRAIN] == "a"
    assert kmh(rig) == [0.0, 0.5]


def test_a_move_held_for_a_braking_that_a_release_ends_is_acted_on() -> None:
    """In `manual` a release stops the train at once, and the move it was
    held for is acted on with nothing written, as any move in `manual` is."""
    rig = held_back(taken=True)

    gives(rig.bus, TRAIN)
    assert kmh(rig) == [0.0]

    rig.runs(0.1)
    assert rig.app.position[TRAIN] == "a"
    assert kmh(rig) == [0.0]
