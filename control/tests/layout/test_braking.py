"""A train `layout` drives that brakes for the target of a centered stop
(#1663): which report or command leaves that braking as it is and which ends
it. It is the one braking `layout` makes: a far sensor starts none (#1687).
The braking's speeds over time are tested on `Momentum` in
`test_momentum_module.py`.

Run on the line of `test_centered_stop.py`: `express`, 200 mm, in N, into a
1000 mm `centered` block `b` whose stopping speed is 30 km/h, its whole train
in and braking for its target below 29 km/h. No curve row is published, so
each row is the km/h over the 250 km/h assumed at full.
"""

import pytest
from bus.inventory import AUTOMATIC, MANUAL

from tests.layout.railroad import (
    POWER_WANTED,
    gives,
    removed,
    switches,
    takes,
    turns,
)
from tests.layout.test_centered_stop import TRAIN, Rig, braking_for_its_target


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


def test_a_levers_0_with_shunting_leaves_a_braking_as_one_without_it_does() -> None:
    """Below 30 km/h the frame puts the train in shunting, whose deceleration
    the braking does not take (#1909)."""
    plain, shunted = braking(taken=True), braking(taken=True)

    turns(plain.bus, TRAIN, 0)
    turns(shunted.bus, TRAIN, 0, shunting=True)
    for rig in (plain, shunted):
        rig.runs(30.0)

    assert kmh(shunted) == kmh(plain)


def test_the_stop_buttons_zero_ends_a_braking_at_once() -> None:
    """`at_once` with `0` ends the braking with `0.0` in that turn, and no
    step follows (#1851)."""
    rig = braking(taken=True)

    turns(rig.bus, TRAIN, 0, at_once=True)

    assert kmh(rig) == [0.0]
    rig.runs(1.0)
    assert kmh(rig) == [0.0]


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

    # The cut left the railroad `manual`, and a person switched it back (#1848).
    switches(rig.bus, AUTOMATIC)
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
