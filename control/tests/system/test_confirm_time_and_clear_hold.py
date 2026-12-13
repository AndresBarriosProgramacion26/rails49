"""A dispute waits for the confirm time and a release for the clear hold, with
every app that has a say in it on one bus (rails49/.github#88).

`layout`, the scheduler and the dispatcher on the line of
`test_far_sensor_stop.py`, with `tc49.lib.invariants` held throughout. The
dispatcher reads the settled rows as it did. What changes is when `layout`
publishes one: an `occupied` after 0.3 s and a `clear` after 1 s.
"""

from tests.layout.railroad import reads, settle
from tests.system.test_far_sensor_stop import TRAIN, Railroad

DISPUTED = "tc49/dispatch/state/disputed"
ALLOCATION = "tc49/dispatch/state/allocation"
HELD = {"a": TRAIN, "ab.t": TRAIN, "b": TRAIN}
"""The locks with the train's head in `b` and its tail on `a.B`."""


def disputed(railroad: Railroad) -> list[str]:
    return list(railroad.bus.last_values[DISPUTED]["blocks"])


def locks(railroad: Railroad) -> dict[str, str]:
    return dict(railroad.bus.last_values[ALLOCATION]["locks"])


def passes(railroad: Railroad, seconds: float) -> None:
    settle(railroad.bus, railroad.app, railroad.clock, after=seconds)


def test_a_hand_over_an_empty_block_disputes_it_only_after_the_confirm_time() -> None:
    railroad = Railroad()

    reads(railroad.bus, "c.A", "occupied")
    passes(railroad, 0.25)
    assert disputed(railroad) == []

    passes(railroad, 0.05)
    assert disputed(railroad) == ["c"]


def test_an_occupied_shorter_than_the_confirm_time_disputes_nothing() -> None:
    railroad = Railroad()

    reads(railroad.bus, "c.A", "occupied")
    passes(railroad, 0.25)
    reads(railroad.bus, "c.A", "clear")
    passes(railroad, 2.0)

    assert disputed(railroad) == []


def test_a_block_and_transit_are_released_only_after_the_clear_hold() -> None:
    railroad = Railroad()
    railroad.requests("b.A")
    railroad.read("b.A")
    assert locks(railroad) == HELD

    reads(railroad.bus, "a.B", "clear")
    passes(railroad, 0.75)
    assert locks(railroad) == HELD

    passes(railroad, 0.25)
    assert locks(railroad) == {"ab.t": TRAIN, "b": TRAIN}

    reads(railroad.bus, "b.A", "clear")
    passes(railroad, 0.75)
    assert locks(railroad) == {"ab.t": TRAIN, "b": TRAIN}

    passes(railroad, 0.25)
    assert locks(railroad) == {"b": TRAIN}


def test_a_clear_under_a_train_shorter_than_the_clear_hold_releases_nothing() -> None:
    railroad = Railroad()
    railroad.requests("b.A")
    railroad.read("b.A")

    reads(railroad.bus, "a.B", "clear")
    passes(railroad, 0.75)
    reads(railroad.bus, "a.B", "occupied")
    passes(railroad, 2.0)

    assert locks(railroad) == HELD
