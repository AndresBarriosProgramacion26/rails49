"""A train's speed under momentum, read off `Momentum` with a clock, a roster
and no bus (#1840, GLOSSARY.md, **Momentum**).

Run in N. `express` is `test_block_speeds.py`'s locomotive at address `3`:
maximum speed 80 km/h, acceleration 10 and deceleration 15 km/h per second,
full-power speed 40 km/h, on the assumed curve, 250 km/h at full. A step is
0.1 s, so it gains 1 km/h a step and loses 1.5, the first step of a change
half that.
"""

from typing import Literal

import pytest
from bus.clock import Clock

from tc49.layout.momentum import STEP_S, Ahead, Momentum
from tc49.lib.roster import Roster
from tc49.lib.settings import mm_per_s
from tests.layout.test_block_speeds import TRAIN, roster
from tests.layout.test_centered_stop import roster as centered_roster


class Rig:
    """`Momentum` with a run clock at 0, `express`'s roster, the scale N and
    `ahead` answering `self.ahead` for every train.

    `written` is each speed written, as the run-clock reading, the address
    and the speed in scale km/h. `braked` is each train whose braking for a
    target ended with its `0.0`."""

    def __init__(self, train: Roster | None = None) -> None:
        self.clock = Clock()
        self.ahead: Ahead | None = None
        self.written: list[tuple[float, str, float]] = []
        self.braked: list[str] = []
        self.roster = train or roster()
        self.momentum = Momentum(
            self.clock,
            lambda: self.roster,
            lambda: "N",
            self._write,
            lambda _train: self.ahead,
            self.braked.append,
        )

    def _write(self, addr: str, speed: float) -> None:
        self.written.append((self.clock.now, addr, round(speed * 250, 6)))

    def runs(self, seconds: float) -> None:
        """The clock moved on a step at a time, `step` called at each."""
        for _step in range(round(seconds / STEP_S)):
            self.clock.now = round(self.clock.now + STEP_S, 6)
            self.momentum.step()

    def kmh(self) -> list[float]:
        return [speed for _at, _addr, speed in self.written]


# -- a change of speed ---------------------------------------------------------


def test_a_change_of_speed_rises_at_the_acceleration_and_falls_at_the_deceleration() -> (
    None
):
    rig = Rig()

    rig.momentum.ask(TRAIN, 3.0)
    rig.runs(0.5)
    rig.momentum.ask(TRAIN, 0.0)
    rig.runs(0.5)

    assert rig.kmh() == [0.5, 1.5, 2.5, 3.0, 2.25, 0.75, 0.0]
    assert not rig.momentum.under_way(TRAIN)
    assert rig.momentum.written("3") == 0.0
    assert rig.momentum.changes("3") == 7


def test_it_counts_how_far_the_train_has_run() -> None:
    """3 km/h in N is 5.208 mm/s."""
    rig = Rig()
    rig.momentum.ask(TRAIN, 3.0)
    rig.runs(1.0)
    before = rig.momentum.ran(TRAIN)

    rig.runs(1.0)

    assert rig.momentum.ran(TRAIN) - before == pytest.approx(5.208, abs=0.001)


# -- the two stops -------------------------------------------------------------


def one_step(kmh: float) -> float:
    """How far a train runs in one step at `kmh`, in mm in N."""
    return mm_per_s(kmh, "N") * STEP_S


class Stopping(Rig):
    """`express` running steady at 30 km/h, then entering a 1000 mm block
    whose far sensor `b.B` shows `stop`, in the stop `stop`: `written` starts
    there, and `run` is how far the front had run past the entry sensor at
    each write."""

    def __init__(self, stop: Literal["far", "centered"], train: Roster | None = None):
        super().__init__(train)
        self.run: list[float] = []
        self.momentum.ask(TRAIN, 30.0)
        self.runs(4.0)
        assert self.kmh()[-1] == 30.0
        entry = self.momentum.ran(TRAIN)
        self.ahead = Ahead(stop, "b.B", 1000.0, True, entry)
        self.written.clear()

    def _write(self, addr: str, speed: float) -> None:
        super()._write(addr, speed)
        if self.ahead is not None and self.ahead.entry is not None:
            self.run.append(self.momentum.ran(TRAIN) - self.ahead.entry)


def test_a_far_stop_slows_to_creep_speed_by_the_creep_point() -> None:
    """`test_far_stop.py`'s numbers: from 30 km/h at 15 km/h per second a
    train needs 46.3 mm to reach 10, so it starts to slow at about 924 mm
    and reaches 10 at about 970 mm, the creep point, each within the run of
    one step at 30 km/h."""
    rig = Stopping("far")

    rig.runs(30.0)

    kmh = rig.kmh()
    assert kmh[-1] == 10.0
    assert min(kmh) == 10.0
    assert rig.run[0] == pytest.approx(924.0, abs=one_step(30.0))
    assert rig.run[kmh.index(10.0)] == pytest.approx(970.0, abs=one_step(30.0))


def test_a_steady_train_in_a_far_stop_is_due_a_look_each_step() -> None:
    rig = Stopping("far")

    rig.runs(1.0)

    assert rig.written == []
    due = rig.momentum.due()
    assert due is not None
    assert due <= rig.clock.now + STEP_S


def test_a_centered_stop_brakes_to_the_target_and_says_so_at_its_0() -> None:
    """`test_centered_stop.py`'s numbers: a 200 mm train in a 1000 mm block
    stops with its front 600 mm past the entry sensor. From 30 km/h it needs
    52.1 mm at 15 km/h per second, so it is asked 0 at about 548 mm."""
    rig = Stopping("centered", centered_roster(200))

    rig.runs(30.0)

    assert rig.kmh()[-1] == 0.0
    assert rig.run[0] == pytest.approx(548.0, abs=one_step(30.0))
    assert rig.run[-1] == pytest.approx(600.0, abs=one_step(30.0))
    assert rig.braked == [TRAIN]
    assert not rig.momentum.under_way(TRAIN)
