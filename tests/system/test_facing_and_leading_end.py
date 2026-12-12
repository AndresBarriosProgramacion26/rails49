"""A train turned, corrected and driven by a lever, with every app that has a
say in it on one bus (#1505, #1509).

The railroad is `test_far_sensor_stop.py`'s line of four blocks, `d` being
terminal, with `freight` standing in `a` nose to `a.B` and every invariant
checked. Each case reads what the bus carries back: the speeds written to the
locomotive, the facing row and the requests. The locomotive's forward points
at `a.B` throughout: nothing lifts the train, so a train led by its rear is
written the reverse speed.

A train run nose-first into `d` and sent back out on a request of its own is
`test_out_of_a_terminal_block.py`'s, which reads the facing row at the grant
(#1518). Here the request out is chained after the one in (#1523).
"""

from typing import Any

from tc49.lib.inventory import MANUAL
from tc49.scheduler.scheduler import FACING
from tests.layout.railroad import (
    WANTED_TRACTION,
    alive,
    runs,
    speeds,
    switches,
    takes,
    turns,
)
from tests.system.test_far_sensor_stop import MOVE_GRANTED, TRAIN, Railroad
from tests.system.test_out_of_a_terminal_block import STEP_S, enters, facing, leading


def gesture(railroad: Railroad, leaf: str) -> None:
    """A person's Turn around (`reversal_wanted`) or Front at other end
    (`leading_end_wanted`) for the train."""
    railroad.bus.publish(f"tc49/schedule/{leaf}", {"train": TRAIN})
    railroad.bus.drain()


def nonzero(railroad: Railroad) -> list[float]:
    """The nonzero speeds written since `written` was last cleared."""
    return [speed for _addr, speed in speeds(railroad.written) if speed != 0.0]


def test_a_train_turned_in_a_through_block_runs_back_led_by_its_rear() -> None:
    """Into `b`, Turn around, and back to `a`."""
    railroad = Railroad()
    railroad.requests("b.A")
    runs(railroad.bus, railroad.app, railroad.clock, STEP_S)
    enters(railroad, "a.B", "b.A")
    assert len(railroad.completed) == 1
    assert facing(railroad) == "b.A-to-B"
    assert leading(railroad) == "head"
    assert nonzero(railroad) and all(speed > 0 for speed in nonzero(railroad))

    gesture(railroad, "reversal_wanted")
    assert facing(railroad) == "b.B-to-A"
    assert leading(railroad) == "rear"
    railroad.written.clear()

    railroad.requests("a.B")
    runs(railroad.bus, railroad.app, railroad.clock, STEP_S)
    railroad.read("b.A")
    railroad.read("b.B", "clear")
    enters(railroad, "b.A", "a.B")
    assert len(railroad.completed) == 2
    assert facing(railroad) == "a.B-to-A"
    assert leading(railroad) == "rear"
    assert nonzero(railroad) and all(speed < 0 for speed in nonzero(railroad))


def runs_into_b(railroad: Railroad) -> list[float]:
    """The train sent from `a` into `b` and arrived there: the nonzero speeds
    written on the way."""
    railroad.requests("b.A")
    runs(railroad.bus, railroad.app, railroad.clock, STEP_S)
    enters(railroad, "a.B", "b.A")
    assert len(railroad.completed) == 1
    return nonzero(railroad)


def test_front_at_other_end_keeps_the_facing_and_gives_the_speeds_the_other_sign() -> (
    None
):
    plain = runs_into_b(Railroad())
    assert plain and all(speed > 0 for speed in plain)

    railroad = Railroad()
    gesture(railroad, "leading_end_wanted")
    assert facing(railroad) == "a.A-to-B"
    assert leading(railroad) == "rear"

    corrected = runs_into_b(railroad)
    assert corrected and all(speed < 0 for speed in corrected)
    assert facing(railroad) == "b.A-to-B"
    assert leading(railroad) == "rear"


def test_a_request_chained_after_one_into_a_terminal_block_leaves_it_nose_first() -> (
    None
):
    """A request into `d` and, while it is in flight, one back to `c`, with no
    gesture between: the second departs by `d.A` and the train is turned at
    its grant (#1518, #1523)."""
    railroad = Railroad()
    seen: list[tuple[str, Any]] = []
    railroad.bus.subscribe(
        MOVE_GRANTED, lambda _topic, grant: seen.append(("granted", grant["into"]))
    )
    railroad.bus.subscribe(
        FACING,
        lambda _topic, row: seen.append(
            ("facing", (row["facing"][TRAIN], row["leading"][TRAIN]))
        ),
    )
    railroad.bus.subscribe(
        WANTED_TRACTION + "/#",
        lambda _topic, write: seen.append(("speed", float(write["speed"]))),
    )
    railroad.bus.drain()
    seen.clear()

    railroad.requests("d.A")
    railroad.requests("c.B")
    runs(railroad.bus, railroad.app, railroad.clock, STEP_S)
    enters(railroad, "a.B", "b.A")
    enters(railroad, "b.B", "c.A")
    enters(railroad, "c.B", "d.A")
    grants = [i for i, (kind, _into) in enumerate(seen) if kind == "granted"]
    assert [seen[i][1] for i in grants] == ["b", "c", "d", "c"]

    out = grants[-1]
    before = seen[:out]
    assert [row for kind, row in before if kind == "facing"][-1] == ("d.A-to-B", "head")
    ahead = [speed for kind, speed in before if kind == "speed" and speed != 0.0]
    assert ahead and all(speed > 0 for speed in ahead)
    # What the grant out brings first, a stop's `0.0` aside, is the turn.
    turned = [(kind, value) for kind, value in seen[out + 1 :] if value != 0.0]
    assert turned[0] == ("facing", ("d.B-to-A", "rear"))

    runs(railroad.bus, railroad.app, railroad.clock, STEP_S)
    railroad.read("d.A")
    railroad.read("d.B", "clear")
    enters(railroad, "d.A", "c.B")
    assert len(railroad.completed) == 2
    assert facing(railroad) == "c.B-to-A"
    assert leading(railroad) == "rear"
    # The way back starts at the arrival's `0.0` at `d.B`.
    stopped = seen.index(("speed", 0.0), out)
    back = [speed for kind, speed in seen[stopped:] if kind == "speed" and speed != 0.0]
    assert back and all(speed < 0 for speed in back)


def test_in_manual_a_positive_lever_after_turn_around_writes_a_negative_speed() -> None:
    """No request is made: a throttle drives the train it holds with or
    without a granted move."""
    railroad = Railroad()
    switches(railroad.bus, MANUAL)
    takes(railroad.bus, TRAIN)

    turns(railroad.bus, TRAIN, 50)
    runs(railroad.bus, railroad.app, railroad.clock, 1.0)
    alive(railroad.bus)
    ahead = nonzero(railroad)
    assert ahead and all(speed > 0 for speed in ahead)
    turns(railroad.bus, TRAIN, 0.0)
    runs(railroad.bus, railroad.app, railroad.clock, 1.0)
    assert speeds(railroad.written)[-1] == ("3", 0.0)
    railroad.written.clear()

    gesture(railroad, "reversal_wanted")
    assert facing(railroad) == "a.B-to-A"
    assert leading(railroad) == "rear"
    assert railroad.written == []

    turns(railroad.bus, TRAIN, 50)
    runs(railroad.bus, railroad.app, railroad.clock, 1.0)
    back = nonzero(railroad)
    assert back and all(speed < 0 for speed in back)
