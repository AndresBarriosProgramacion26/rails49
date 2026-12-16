"""A train runs at the speed asked through its locomotive's speed curve, with
every app that has a say in it on one bus (rails49/.github#90).

`layout`, the scheduler and the dispatcher on the line of
`test_far_sensor_stop.py`, with `tc49.lib.invariants` held throughout. The
curve rows are published here, as `curves` would. On this line the train runs
at 30 km/h, its maximum speed, which is fraction 0.12 on the assumed curve and
0.25 on a straight line to 120 km/h at full.
"""

from itertools import pairwise

import pytest

from tc49.curves import Curves
from tc49.lib.roster import REVERSE, Colour, Coupled, Roster, Train
from tc49.lib.speed_curve import CURVE, speed_curve
from tests.curves.test_curves import Store
from tests.layout.railroad import (
    alive,
    fitted,
    gives,
    heard,
    line,
    loco,
    reads,
    speeds,
    takes,
    turns,
)
from tests.system.test_far_sensor_stop import (
    GRANTED,
    TO_GRANTED_S,
    TRAIN,
    Railroad,
    steps,
)


def test_a_train_starts_at_the_fraction_its_curve_gives_for_the_grant() -> None:
    railroad = Railroad()
    fitted(railroad.bus, "3", line(120))

    railroad.requests("b.A")
    steps(railroad, TO_GRANTED_S)

    assert speeds(railroad.written)[-1] == ("3", 0.25)


def test_a_train_run_the_other_way_starts_at_the_same_fraction_negative() -> None:
    """The locomotive coupled `reverse` runs the decoder the other way on the
    same move: one curve for both ways (#1534)."""
    railroad = Railroad(orientation=REVERSE)
    fitted(railroad.bus, "3", line(120))

    railroad.requests("b.A")
    steps(railroad, TO_GRANTED_S)

    assert speeds(railroad.written)[-1] == ("3", -0.25)


def test_a_curve_row_changes_the_fraction_at_the_next_speed_asked() -> None:
    railroad = Railroad(fields={"b": {"stopping_speed": 20}})
    railroad.requests("b.A")
    steps(railroad, TO_GRANTED_S)
    del railroad.written[:-1]
    assert speeds(railroad.written) == [("3", 0.12)]

    # The row arrives while the train runs: nothing is written.
    fitted(railroad.bus, "3", line(120))
    steps(railroad, 1.0)
    assert speeds(railroad.written) == [("3", 0.12)]

    # The entry report asks the 20 km/h stopping speed of `b`, the next speed
    # asked of the train, and its first step is on the new curve: 29.25 km/h,
    # then down to 20.
    reads(railroad.bus, "b.A", "occupied")
    assert speeds(railroad.written) == [
        ("3", 0.12),
        ("3", pytest.approx(0.24375, abs=1e-6)),
    ]
    steps(railroad, 1.0)
    assert speeds(railroad.written)[-1] == ("3", pytest.approx(0.1667, abs=1e-4))


def test_a_curve_row_that_comes_at_the_far_report_holds_from_the_next_start() -> None:
    """`curves` is on the bus with a store that keeps what it is handed. The
    train runs through `b`, 1000 mm, in 40 s at fraction 0.12: 25 mm/s, so
    its curve runs from there to the assumed 434.03 mm/s at full, 250 km/h in
    N (#1534). The far sensor's report publishes the pass and stops the
    train, and the row comes in that turn. The next start runs on the new
    curve.

    A throttle holds the train through `b` at the 30 km/h it was given, so it
    runs there at one speed: a train this app drives would slow to creep
    speed short of the far sensor, and a pass is timed only at one steady
    speed (#1662). The throttle lets go once the train stands."""
    railroad = Railroad()
    roster = Roster("line", {TRAIN: Train((Coupled(loco("3")),), colour=Colour.ORANGE)})
    store = Store()
    Curves(railroad.bus, roster, {}, store, lambda _line: None)
    rows = heard(railroad.bus, f"{CURVE}/3")
    railroad.requests("b.A")
    steps(railroad, TO_GRANTED_S)
    takes(railroad.bus, TRAIN)
    turns(railroad.bus, TRAIN, 30.0)
    reads(railroad.bus, "b.A", "occupied")
    for _second in range(40):
        alive(railroad.bus)
        steps(railroad, 1.0)
    reads(railroad.bus, "a.B", "clear")
    railroad.bus.drain()
    del railroad.written[:-1]
    assert speeds(railroad.written) == [("3", GRANTED)]

    reads(railroad.bus, "b.B", "occupied")

    assert len(store.added) == 1
    fitted_to = speed_curve(rows[-1][1])
    assert fitted_to is not None
    assert fitted_to.points == (
        (0.12, 25.0),
        (1.0, pytest.approx(434.03, abs=0.01)),
    )
    alive(railroad.bus)
    steps(railroad, 3.0)
    stopped = [speed for _addr, speed in speeds(railroad.written)]
    assert stopped[-1] == 0.0
    assert all(after < before for before, after in pairwise(stopped))
    turns(railroad.bus, TRAIN, 0.0)
    gives(railroad.bus, TRAIN)

    # The next start is on the new curve: its first step, half a step at 10
    # km/h per second, 0.5 km/h, 0.868 mm/s, is on the line from the origin
    # to the row's first point: 0.12 × 0.868 / 25. 30 km/h, 52.08 mm/s, is
    # on the line from the pass to the top: 0.12 + 0.88 × 27.08 / 409.03.
    del railroad.written[:]
    railroad.requests("c.A")
    assert speeds(railroad.written)[0] == ("3", pytest.approx(0.004167, abs=1e-6))
    steps(railroad, TO_GRANTED_S)
    assert speeds(railroad.written)[-1] == ("3", pytest.approx(0.178268, abs=1e-6))
