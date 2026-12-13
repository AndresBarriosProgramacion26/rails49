"""A request cancelled while its train runs on to the far sensor, with the move
back out held, ends as the train stops (#1176).

`layout`, the scheduler and the dispatcher on a line of four blocks,
with `tc49.lib.invariants` held throughout. The train stays at its far sensor,
and the move it was to make next never starts.

A move taken back for a reading ahead of the train is granted again when the
sensor reads `clear`, and the train runs on (#1499).
"""

import pytest

from tc49.lib.inventory import AUTOMATIC, MANUAL
from tests.layout.railroad import ALIGN, heard, speeds, switches
from tests.system.test_far_sensor_stop import TRAIN, Railroad

CANCEL_WANTED = "tc49/dispatch/cancel_wanted"
REQUEST_CANCELLED = "tc49/dispatch/request_cancelled"
REQUEST_SUBMITTED = "tc49/dispatch/request_submitted"
REVERSAL_WANTED = "tc49/schedule/reversal_wanted"
MOVE_WITHDRAWN = "tc49/layout/move_withdrawn"
ALLOCATION = "tc49/dispatch/state/allocation"


def test_a_request_cancelled_with_its_move_held_is_revoked_at_the_far_sensor() -> None:
    railroad = Railroad()
    submitted = heard(railroad.bus, REQUEST_SUBMITTED)
    cancelled = heard(railroad.bus, REQUEST_CANCELLED)
    answered = heard(railroad.bus, MOVE_WITHDRAWN)
    railroad.requests("b.A")
    railroad.read("b.A")
    railroad.read("a.B", "clear")
    railroad.read("b.A", "clear")
    assert len(railroad.completed) == 1
    assert railroad.stops() == 0

    # Its last request over and the train still running on to `b.B`: the next
    # goes back out through `b.A`, and is held for the arrival.
    railroad.bus.publish(REVERSAL_WANTED, {"train": TRAIN})
    railroad.bus.drain()
    railroad.requests("a.B")
    [(_topic, back)] = railroad.granted[1:]
    assert back["into"] == "a"
    assert railroad.app.position[TRAIN] == "b"
    assert railroad.stops() == 0
    assert back["transit"] in railroad.bus.last_values[ALLOCATION]["occupied"][TRAIN]

    _topic, request = submitted[-1]
    railroad.bus.publish(CANCEL_WANTED, {"id": request["id"]})
    railroad.bus.drain()
    assert answered == []
    assert cancelled == []
    assert railroad.stops() == 0

    running = len(railroad.written)
    railroad.read("b.B")
    railroad.arrives()

    # From 3.5 km/h, the arrival's `0.0`, and `_withdraw`'s second one.
    assert speeds(railroad.written[running - 1 :]) == [
        ("3", 0.014),
        ("3", 0.0),
        ("3", 0.0),
    ]
    assert [payload["into"] for _topic, payload in answered] == ["a"]
    assert [payload["reason"] for _topic, payload in cancelled] == ["revoked"]
    assert railroad.app.position[TRAIN] == "b"
    assert railroad.moving() is False
    picture = railroad.bus.last_values[ALLOCATION]
    assert picture["locks"] == {"b": TRAIN}
    assert picture["occupied"] == {TRAIN: ["b"]}
    assert picture["trains"] == {TRAIN: "b"}


@pytest.mark.parametrize("driving", [AUTOMATIC, MANUAL])
def test_a_request_cancelled_with_its_train_short_of_its_far_sensor_is_revoked(
    driving: str,
) -> None:
    """The train runs through `b` on the move into `c`, its head short of
    `b.B`. The cancel takes that move back at once, and the train stops at
    `b.B` (#1495). In `manual` nobody drives the move into `c`, and the train
    runs on from the move into `b` it had when the railroad went to
    `manual`."""
    railroad = Railroad()
    submitted = heard(railroad.bus, REQUEST_SUBMITTED)
    cancelled = heard(railroad.bus, REQUEST_CANCELLED)
    answered = heard(railroad.bus, MOVE_WITHDRAWN)
    railroad.requests("c.A")
    railroad.read("b.A")
    switches(railroad.bus, driving)
    railroad.read("a.B", "clear")
    assert [payload["into"] for _topic, payload in railroad.granted] == ["b", "c"]
    railroad.read("b.A", "clear")
    assert railroad.stops() == 0

    _topic, request = submitted[-1]
    railroad.bus.publish(CANCEL_WANTED, {"id": request["id"]})
    railroad.bus.drain()

    assert [payload["into"] for _topic, payload in answered] == ["c"]
    assert [payload["reason"] for _topic, payload in cancelled] == ["revoked"]
    assert railroad.stops() == 0
    assert railroad.app.position[TRAIN] == "b"

    railroad.read("b.B")

    assert speeds(railroad.written)[-1] == ("3", 0.0)
    assert railroad.stops() == 1
    assert railroad.moving() is False
    picture = railroad.bus.last_values[ALLOCATION]
    assert picture["locks"] == {"b": TRAIN}
    assert picture["occupied"] == {TRAIN: ["b"]}
    assert picture["trains"] == {TRAIN: "b"}


def test_a_move_taken_back_for_a_reading_ahead_starts_the_train_again_on_clear() -> (
    None
):
    """The train runs through `b` on the move into `c`, its head short of
    `b.B`, when something reads on `c.A`. The move is taken back and the train
    stops at `b.B`. When `c.A` reads `clear` the move is granted again with an
    `align` for its transit, so `layout` starts the train, and it arrives
    (#1499)."""
    railroad = Railroad()
    answered = heard(railroad.bus, MOVE_WITHDRAWN)
    aligned = heard(railroad.bus, ALIGN)
    railroad.requests("c.A")
    railroad.read("b.A")
    railroad.read("a.B", "clear")
    assert [payload["into"] for _topic, payload in railroad.granted] == ["b", "c"]
    assert [payload["connection"] for _topic, payload in aligned] == ["ab", "bc"]

    railroad.read("c.A")

    assert [payload["into"] for _topic, payload in answered] == ["c"]
    assert railroad.stops() == 0

    railroad.read("b.A", "clear")
    railroad.read("b.B")

    assert speeds(railroad.written)[-1] == ("3", 0.0)
    assert railroad.stops() == 1
    assert [payload["into"] for _topic, payload in railroad.granted] == ["b", "c"]

    railroad.read("c.A", "clear")

    assert [payload["into"] for _topic, payload in railroad.granted] == ["b", "c", "c"]
    assert speeds(railroad.written)[-1][1] > 0.0
    assert [payload["connection"] for _topic, payload in aligned] == ["ab", "bc", "bc"]

    railroad.read("c.A")
    railroad.read("b.B", "clear")
    railroad.read("c.A", "clear")
    railroad.read("c.B")

    assert speeds(railroad.written)[-1] == ("3", 0.0)
    assert railroad.stops() == 2
    assert len(railroad.completed) == 1
    assert railroad.moving() is False
    assert railroad.bus.last_values[ALLOCATION]["trains"] == {TRAIN: "c"}
