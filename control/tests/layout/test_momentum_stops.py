"""A far stop and a centered stop, read off `Momentum` with a clock, a roster
and no bus (#1840, GLOSSARY.md, **Far stop**, **Centered stop**).

Run in N. `express` is `test_block_speeds.py`'s locomotive at address `3`:
maximum speed 80 km/h, acceleration 10 and deceleration 15 km/h per second,
full-power speed 40 km/h, on the assumed curve, 250 km/h at full.
"""

from typing import Literal

import pytest

from tc49.layout.momentum import STEP_S, Ahead
from tc49.lib.roster import Roster
from tc49.lib.settings import mm_per_s
from tests.layout.momentum_rig import Rig
from tests.layout.test_block_speeds import TRAIN
from tests.layout.test_centered_stop import roster as centered_roster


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
