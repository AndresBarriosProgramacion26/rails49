"""A far stop and a centered stop, read off `Momentum` with a clock, a roster
and no bus (#1840, GLOSSARY.md, **Far stop**, **Centered stop**).

Run in N. `express` is `test_block_speeds.py`'s locomotive at address `3`:
maximum speed 80 km/h, acceleration 10 and deceleration 15 km/h per second,
full-power speed 40 km/h, on the assumed curve, 250 km/h at full.
"""

from itertools import pairwise
from typing import Literal

import pytest

from tc49.layout.momentum import STEP_S, Ahead
from tc49.lib.roster import Roster
from tc49.lib.settings import mm_per_s
from tests.layout.momentum_rig import Rig
from tests.layout.railroad import covered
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


# -- the cases of test_far_stop.py and test_centered_stop.py -------------------
#
# Each module docstring there gives the numbers. The block's far sensor `b.B`
# shows `stop`, and the train runs into the block at 80 km/h.


def steps(kmh: list[float]) -> list[float]:
    """How much each write took off the one before, in km/h."""
    return [round(before - after, 6) for before, after in pairwise(kmh)]


class Entering(Rig):
    """`express`, `train` its roster where given, running at 80 km/h, its
    front past the far sensor of the block before (`enters`)."""

    def __init__(self, train: Roster | None = None) -> None:
        super().__init__(train)
        self.momentum.ask(TRAIN, 80.0)
        self.runs(12.0)
        assert self.kmh()[-1] == 80.0
        self.entered = (0.0, 80.0)

    def enters(
        self, stop: Literal["far", "centered"], length: float, limit: float
    ) -> None:
        """The entry sensor's first `occupied` report of a block `length` mm
        long, in the stop `stop`, and the train asked `limit`, the block's
        speed limit: `written` starts here."""
        self.written.clear()
        self.entered = (self.clock.now, self.kmh_now())
        self.ahead = Ahead(stop, "b.B", length, True, self.momentum.ran(TRAIN))
        self.momentum.to_limit(TRAIN, limit)

    def kmh_now(self) -> float:
        return self.momentum.speed(TRAIN)

    def trace(self) -> list[tuple[float, float]]:
        """The speed at `enters` and each write since, as the run-clock
        reading and the speed in scale km/h."""
        return [self.entered, *((at, kmh) for at, _addr, kmh in self.written)]

    def run_at(self, kmh: float) -> float:
        """How far past the entry sensor the train was at the first write of
        `kmh` since `enters`, in mm."""
        at = next(at for at, speed in self.trace()[1:] if speed == kmh)
        return covered(self.trace(), at)

    def started_to_creep_at(self, stopping: float) -> float:
        """How far past the entry sensor the train was at the first write
        below `stopping` after it reached `stopping`, in mm."""
        steady = self.kmh().index(stopping)
        trace = self.trace()
        at = next(at for at, speed in trace[steady + 2 :] if speed < stopping)
        return covered(trace, at)

    def stopped_at(self) -> float:
        """How far past the entry sensor the train was at the `0.0`, in mm."""
        return self.run_at(0.0)


# -- a far stop in a 1000 mm block ---------------------------------------------


def creeping() -> Entering:
    """`express` in a 1000 mm block whose stopping speed is 30, run until it
    creeps."""
    rig = Entering()
    rig.enters("far", 1000.0, 30.0)
    rig.runs(30.0)
    return rig


def test_it_starts_to_slow_to_creep_speed_at_about_924_mm() -> None:
    """970 − 46.3 = 923.7 mm, looked at once a step: within the 5.2 mm a
    step runs at 30 km/h."""
    rig = creeping()

    assert rig.started_to_creep_at(30.0) == pytest.approx(924.0, abs=one_step(30.0))


def test_it_slows_to_creep_speed_at_its_deceleration() -> None:
    """15 km/h per second: 0.75 km/h in the first step, which is half, then
    1.5 km/h a step, the last taking what is left above 10."""
    rig = creeping()
    kmh = rig.kmh()
    creep = steps(kmh[kmh.index(30.0) :])

    assert creep[0] == 0.75
    assert creep[1:-1] == pytest.approx([1.5] * len(creep[1:-1]))
    assert 0.0 < creep[-1] <= 1.5


def test_it_reaches_creep_speed_within_one_steps_run_of_970_mm() -> None:
    """It starts to slow up to a step's run early, at 30 km/h, and slows at
    15 km/h per second from there."""
    rig = creeping()

    assert rig.run_at(10.0) == pytest.approx(970.0, abs=one_step(30.0))


def test_it_runs_at_creep_speed_until_the_far_sensors_report() -> None:
    rig = creeping()

    assert rig.kmh()[-1] == 10.0
    assert min(rig.kmh()) == 10.0


# -- a far stop in a short block -----------------------------------------------


def test_in_a_200_mm_block_it_slows_at_the_rate_that_reaches_creep_speed_at_170_mm() -> (
    None
):
    """32.17 km/h per second from the entry report, 3.217 km/h a step after
    the first, which is half."""
    rig = Entering()
    rig.enters("far", 200.0, 80.0)
    rig.runs(5.0)

    kmh = rig.kmh()
    assert kmh[0] == pytest.approx(80.0 - 1.6085, abs=0.001)
    falling = steps(kmh[: kmh.index(10.0) + 1])[:-1]
    assert falling == pytest.approx([3.217] * len(falling), abs=0.001)
    assert rig.run_at(10.0) == pytest.approx(170.0, abs=one_step(13.217))


def test_in_a_100_mm_block_it_slows_at_the_final_braking_rate_until_the_far_sensor_stops_it() -> (
    None
):
    """4.5 km/h a step. The far sensor reports at 100 mm with the train above
    creep speed: the train slows on at 4.5 km/h a step towards creep speed,
    and is stopped when the `occupied` has stood, 0.3 s later, in that turn
    before its step."""
    rig = Entering()
    rig.enters("far", 100.0, 80.0)
    while covered(rig.trace(), rig.clock.now + STEP_S) < 100.0:
        rig.runs(STEP_S)
    falling = steps(rig.kmh())[1:]
    assert falling == pytest.approx([4.5] * len(falling))
    before = rig.kmh_now()
    assert before > 10.0
    rig.written.clear()

    rig.runs(0.2)
    rig.clock.advance(rig.clock.now + STEP_S)
    rig.momentum.stop(TRAIN)
    rig.runs(0.7)

    kmh = rig.kmh()
    assert kmh[-1] == 0.0
    assert steps([before, *kmh[:-1]]) == pytest.approx([4.5] * (len(kmh) - 1))
    assert len({at for at, _addr, _speed in rig.written}) == len(kmh)


# -- no creep ------------------------------------------------------------------


def test_a_stopping_speed_below_creep_speed_holds_to_the_far_sensor() -> None:
    rig = Entering()
    rig.enters("far", 1000.0, 8.0)
    rig.runs(30.0)

    kmh = rig.kmh()
    assert kmh[-1] == 8.0
    assert kmh.count(8.0) == 1
    assert min(kmh) == 8.0


# -- a centered stop: a 200 mm train in a 1000 mm block ------------------------


def stopping() -> Entering:
    """`express`, 200 mm, in a 1000 mm block whose stopping speed is 30, run
    until it stands."""
    rig = Entering(centered_roster(200))
    rig.enters("centered", 1000.0, 30.0)
    rig.runs(30.0)
    return rig


def test_it_rests_with_its_front_between_500_and_700_mm_past_the_entry_sensor() -> None:
    rig = stopping()

    assert rig.kmh()[-1] == 0.0
    assert 500.0 <= rig.stopped_at() <= 700.0


def test_it_stops_from_the_stopping_speed_at_its_deceleration() -> None:
    """15 km/h per second: 0.75 km/h in the first step, which is half, then
    1.5 km/h a step, the last taking what is left above 0."""
    rig = stopping()
    kmh = rig.kmh()
    stop = steps(kmh[kmh.index(30.0) :])

    assert stop[0] == 0.75
    assert stop[1:-1] == pytest.approx([1.5] * len(stop[1:-1]))
    assert 0.0 < stop[-1] <= 1.5


# -- a centered stop: a 100 mm train in a 300 mm block -------------------------


def short() -> Entering:
    """`express`, 100 mm, into a 300 mm block at 80 km/h, run until it
    stands."""
    rig = Entering(centered_roster(100))
    rig.enters("centered", 300.0, 80.0)
    rig.runs(10.0)
    return rig


def test_from_80_in_a_300_mm_block_it_stops_at_about_28_km_h_per_second() -> None:
    """27.8 km/h per second from the entry report: 1.389 km/h in its turn,
    which is half a step, then 2.778 km/h a step, the last taking what is
    left above 0."""
    rig = short()
    kmh = rig.kmh()

    assert kmh[0] == pytest.approx(80.0 - 1.389, abs=0.001)
    assert steps(kmh)[:-1] == pytest.approx([2.778] * (len(kmh) - 2), abs=0.001)
    assert kmh[-1] == 0.0


def test_from_80_in_a_300_mm_block_it_rests_between_170_and_230_mm_in() -> None:
    assert 170.0 <= short().stopped_at() <= 230.0
