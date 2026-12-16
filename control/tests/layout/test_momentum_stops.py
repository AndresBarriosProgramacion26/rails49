"""A far stop and a centered stop, read off `Momentum` with a clock, a roster
and no bus (#1840, GLOSSARY.md, **Far stop**, **Centered stop**).

Run in N. `express` is `test_block_speeds.py`'s locomotive at address `3`:
maximum speed 80 km/h, acceleration 10 and deceleration 15 km/h per second,
full-power speed 40 km/h, on the assumed curve, 250 km/h at full.

In N 1 km/h is 1.7361 mm/s. The creep point of a 1000 mm block is 30 mm and
5 % of 1000 mm before the far sensor, 920 mm past the entry sensor. A train
in a far stop slows at one rate from the speed it has to 10 km/h there:
from 30 km/h, 52.083 mm/s, at the entry sensor that is (52.083² − 17.361²) ÷
(2 × 920) = 1.311 mm/s², 0.755 km/h per second. From 80 km/h, 138.889 mm/s,
a train needs 364.6 mm to reach 10 at its deceleration: in a 200 mm block,
160 mm to the creep point, the rate that just reaches 10 there is 18989.0 ÷
320 = 59.34 mm/s², 34.2 km/h per second, above its deceleration, and in a
100 mm block it would be 84.1 km/h per second, held to 45.

A 200 mm train in a 1000 mm block stops in a centered stop with its front
(1000 + 200) ÷ 2 = 600 mm past the entry sensor. From 30 km/h, 52.083 mm/s,
it needs 52.083² ÷ (2 × 26.042) = 52.1 mm at its deceleration, so it is asked
0 at about 548 mm, up to a step's run early. A 100 mm train in a 300 mm block
stops 200 mm past the entry sensor: from 80 km/h it would need 370 mm at its
deceleration, so it slows from the entry report at 138.889² ÷ 400 = 48.23
mm/s², 27.8 km/h per second.
"""

from dataclasses import replace
from itertools import pairwise
from typing import Literal

import pytest

from tc49.layout.momentum import STEP_S, Ahead
from tc49.lib.roster import Roster
from tc49.lib.settings import mm_per_s
from tests.layout.momentum_rig import TRAIN, Rig, centered_roster
from tests.layout.railroad import covered


def one_step(kmh: float) -> float:
    """How far a train runs in one step at `kmh`, in mm in N."""
    return mm_per_s(kmh, "N") * STEP_S


def steps(kmh: list[float]) -> list[float]:
    """How much each write took off the one before, in km/h."""
    return [round(before - after, 6) for before, after in pairwise(kmh)]


class Stopping(Rig):
    """`express` running steady at 30 km/h, then entering a 1000 mm block
    whose far sensor `b.B` shows `stop`, in the stop `stop`: `written` starts
    there, and `run` is how far the front had run past the entry sensor at
    each write."""

    def __init__(
        self,
        stop: Literal["far", "centered"],
        train: Roster | None = None,
        target: float | None = None,
        delayed: float = 0.0,
        length: float = 1000.0,
    ):
        super().__init__(train)
        self.run: list[float] = []
        self.momentum.ask(TRAIN, 30.0)
        self.runs(4.0)
        assert self.kmh()[-1] == 30.0
        entry = self.momentum.ran(TRAIN)
        self.ahead = Ahead(stop, "b.B", length, True, entry, target, delayed)
        self.written.clear()
        self.after_write = self._note_run

    def _note_run(self) -> None:
        if self.ahead is not None and self.ahead.entry is not None:
            self.run.append(self.momentum.ran(TRAIN) - self.ahead.entry)


def test_a_steady_train_in_a_far_stop_slows_at_one_rate_to_the_creep_point() -> None:
    """It slows from its first look, a step's run in, at the same rate each
    step, and reaches 10 km/h at about 920 mm, the creep point, within the
    run of one step at 30 km/h."""
    rig = Stopping("far")

    rig.runs(30.0)

    kmh = rig.kmh()
    reached = kmh.index(10.0)
    assert kmh[reached:] == [10.0]
    assert rig.run[0] == pytest.approx(one_step(30.0), abs=0.01)
    falling = steps(kmh[: reached + 1])[1:-1]
    assert falling == pytest.approx([falling[0]] * len(falling), abs=0.001)
    assert rig.run[reached] == pytest.approx(920.0, abs=one_step(30.0))


def test_a_far_stop_reaches_creep_speed_earlier_by_the_run_over_the_report_delay() -> (
    None
):
    """A report delay of 0.5 s at 30 km/h, 52.083 mm/s, is a run of 26.0 mm:
    the train reaches 10 at about 894 mm, within the run of one step at
    30 km/h."""
    rig = Stopping("far", delayed=mm_per_s(30.0, "N") * 0.5)

    rig.runs(30.0)

    kmh = rig.kmh()
    assert kmh[-1] == 10.0
    assert rig.run[kmh.index(10.0)] == pytest.approx(894.0, abs=one_step(30.0))


def test_the_creep_point_of_a_2_m_block_lies_130_mm_before_the_far_sensor() -> None:
    """30 mm and 5 % of 2000 mm: the train reaches 10 km/h at about
    1870 mm, within the run of one step at 30 km/h."""
    rig = Stopping("far", length=2000.0)

    rig.runs(60.0)

    kmh = rig.kmh()
    assert kmh[-1] == 10.0
    assert rig.run[kmh.index(10.0)] == pytest.approx(1870.0, abs=one_step(30.0))


def test_a_steady_train_in_a_far_stop_is_due_a_look_within_a_step() -> None:
    rig = Stopping("far")

    due = rig.momentum.due()
    assert due is not None
    assert due <= round(rig.clock.now + STEP_S, 6)


def test_a_centered_stop_brakes_to_the_target_and_says_so_at_its_0() -> None:
    """A 200 mm train in a 1000 mm block
    stops with its front 600 mm past the entry sensor. From 30 km/h it needs
    52.1 mm at 15 km/h per second, so it is asked 0 at about 548 mm."""
    rig = Stopping("centered", centered_roster(200), target=600.0)

    rig.runs(30.0)

    assert rig.kmh()[-1] == 0.0
    assert rig.run[0] == pytest.approx(548.0, abs=one_step(30.0))
    assert rig.run[-1] == pytest.approx(600.0, abs=one_step(30.0))
    assert rig.braked == [TRAIN]
    assert not rig.momentum.under_way(TRAIN)


def test_a_centered_stop_reads_no_train_length_off_the_roster() -> None:
    """The roster says 800 mm and the target says 600 mm: the train stops
    at the target (#1847)."""
    rig = Stopping("centered", centered_roster(800), target=600.0)

    rig.runs(30.0)

    assert rig.run[-1] == pytest.approx(600.0, abs=one_step(30.0))


def test_a_centered_stop_with_no_target_has_none() -> None:
    """Nothing brakes a train `ahead` says is in a centered stop but gives
    no target: it runs on at its speed (#1847)."""
    rig = Stopping("centered", centered_roster(200))

    rig.runs(30.0)

    assert rig.kmh() == []
    assert rig.momentum.speed(TRAIN) == 30.0


# -- entering a block at 80 km/h -----------------------------------------------
#
# The module docstring gives the numbers. The block's far sensor `b.B` shows
# `stop`, and the train runs into the block at 80 km/h.


class Entering(Rig):
    """`express`, `train` its roster where given, running at `speed`, 80 km/h
    where not given, its front past the far sensor of the block before
    (`enters`)."""

    def __init__(self, train: Roster | None = None, speed: float = 80.0) -> None:
        super().__init__(train)
        self.momentum.ask(TRAIN, speed)
        self.runs(12.0)
        assert self.kmh()[-1] == speed
        self.entered = (0.0, speed)

    def enters(
        self,
        stop: Literal["far", "centered"],
        length: float,
        limit: float,
        target: float | None = None,
    ) -> None:
        """The entry sensor's first `occupied` report of a block `length` mm
        long, in the stop `stop` with this `target`, and the train asked
        `limit`, the block's speed limit: `written` starts here."""
        self.written.clear()
        self.entered = (self.clock.now, self.kmh_now())
        entry = self.momentum.ran(TRAIN)
        self.ahead = Ahead(stop, "b.B", length, True, entry, target)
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


# -- one rate from the entry sensor to the creep point -------------------------
#
# In N, 60 km/h is 104.167 mm/s. The creep point of a 600 mm block is 30 mm and
# 5 % of 600 mm before the far sensor, 540 mm past the entry sensor. The rate
# that slows the train from 60 to 10 km/h in 540 mm is (104.167² − 17.361²) ÷
# (2 × 540) = 9.768 mm/s², 5.626 km/h per second, below its 15.


def test_entering_at_60_it_slows_at_one_rate_to_creep_speed_at_the_creep_point() -> (
    None
):
    """0.281 km/h in the turn of the entry report, which is half a step, then
    0.563 km/h each step, 0.1 s apart, with no steady speed between, to 10
    km/h at about 540 mm."""
    rig = Entering(speed=60.0)
    rig.enters("far", 600.0, 80.0)
    rig.runs(15.0)

    kmh = rig.kmh()
    reached = kmh.index(10.0)
    assert kmh[0] == pytest.approx(60.0 - 0.2813, abs=0.001)
    falling = steps(kmh[: reached + 1])[:-1]
    assert falling == pytest.approx([0.5626] * len(falling), abs=0.001)
    times = [at for at, _addr, _speed in rig.written[: reached + 1]]
    assert steps(times) == pytest.approx([-STEP_S] * reached)
    assert rig.run_at(10.0) == pytest.approx(540.0, abs=one_step(10.6))
    assert kmh[reached:] == [10.0]


def test_where_the_far_signal_clears_on_the_way_it_speeds_up_from_the_speed_it_has() -> (
    None
):
    """3 s into the slowing from 60 km/h it runs at about 43. From there it
    rises at 10 × 40 ÷ `v` km/h per second, its rate above its full-power
    speed of 40, to 80: its speed was changing, so the first step comes when
    it was due."""
    rig = Entering(speed=60.0)
    rig.enters("far", 600.0, 80.0)
    rig.runs(3.0)
    rig.written.clear()
    before = rig.kmh_now()
    assert 40.0 < before < 45.0

    assert rig.ahead is not None
    rig.ahead = replace(rig.ahead, stop=None)
    rig.momentum.to_limit(TRAIN, 80.0)
    rig.runs(20.0)

    kmh = rig.kmh()
    assert kmh[0] == pytest.approx(before + 400.0 / before * STEP_S, abs=0.001)
    assert steps(kmh) == pytest.approx([-abs(step) for step in steps(kmh)])
    assert kmh[-1] == 80.0


def test_where_the_far_signal_goes_to_stop_it_slows_at_one_rate_from_where_it_is() -> (
    None
):
    """The block's limit is 60. 2 s past the entry sensor at 60 km/h the
    count puts the front at 208.3 mm, 331.7 mm short of the creep point:
    (104.167² − 17.361²) ÷ (2 × 331.7) = 15.90 mm/s², 9.160 km/h per second,
    0.458 km/h in the turn of the change, which is half a step, then 0.916
    km/h a step."""
    rig = Entering(speed=60.0)
    rig.written.clear()
    rig.entered = (rig.clock.now, 60.0)
    rig.ahead = Ahead(None, "b.B", 600.0, True, rig.momentum.ran(TRAIN))
    rig.momentum.to_limit(TRAIN, 60.0)
    rig.runs(2.0)
    assert rig.written == []

    rig.ahead = replace(rig.ahead, stop="far")
    rig.momentum.to_limit(TRAIN, 60.0)
    rig.runs(10.0)

    kmh = rig.kmh()
    reached = kmh.index(10.0)
    assert kmh[0] == pytest.approx(60.0 - 0.458, abs=0.001)
    falling = steps(kmh[: reached + 1])[:-1]
    assert falling == pytest.approx([0.916] * len(falling), abs=0.001)
    assert rig.run_at(10.0) == pytest.approx(540.0, abs=one_step(10.9))


def test_entering_below_creep_speed_and_held_to_30_it_rises_to_30_then_slows() -> None:
    """At 8 km/h, below creep speed, `layout` holds the train to the
    stopping speed, 30 (#1885). It rises at 1 km/h a step, the first half,
    and reaches 30 at 72.6 mm. Its next look, a step's run later at 77.8 mm,
    has it slow at one rate: (52.083² − 17.361²) ÷ (2 × 462.2) = 2.609
    mm/s², 1.5025 km/h per second, 0.15025 km/h a step after the first,
    which is half, to 10 km/h at the creep point, 540 mm."""
    rig = Entering(speed=8.0)
    rig.enters("far", 600.0, 30.0)
    rig.runs(30.0)

    kmh = rig.kmh()
    top = kmh.index(30.0)
    assert kmh[: top + 1] == [8.5 + n for n in range(22)] + [30.0]
    assert max(kmh) == 30.0
    assert rig.run_at(30.0) == pytest.approx(72.6, abs=0.1)
    falling = steps(kmh[top : kmh.index(10.0) + 1])
    assert falling[0] == pytest.approx(0.075, abs=0.001)
    assert falling[1:-1] == pytest.approx([0.15025] * len(falling[1:-1]), abs=0.001)
    assert rig.run_at(10.0) == pytest.approx(540.0, abs=one_step(10.2))
    assert kmh[-1] == 10.0


# -- a far stop in a 1000 mm block, entered above the limit --------------------
#
# From 80 to 30 km/h at 15 km/h per second takes (138.889² − 52.083²) ÷
# (2 × 26.042) = 318.3 mm.


def creeping() -> Entering:
    """`express` into a 1000 mm block whose limit is 30 at 80 km/h, run until
    it creeps."""
    rig = Entering()
    rig.enters("far", 1000.0, 30.0)
    rig.runs(30.0)
    return rig


def test_entering_above_its_limit_it_is_brought_to_it_at_its_deceleration() -> None:
    """0.75 km/h in the turn of the entry report, which is half a step, then
    1.5 km/h a step, the last taking what is left above 30."""
    rig = creeping()
    kmh = rig.kmh()
    down = steps([80.0, *kmh[: kmh.index(30.0) + 1]])

    assert down[0] == 0.75
    assert down[1:-1] == pytest.approx([1.5] * len(down[1:-1]))
    assert 0.0 < down[-1] <= 1.5


def test_from_its_limit_it_slows_at_one_rate_from_about_318_mm() -> None:
    """It is looked at once a step, so it starts within the 5.2 mm a step
    runs at 30 km/h: half a step first, then the same each step, the last
    taking what is left above 10."""
    rig = creeping()
    kmh = rig.kmh()
    creep = steps(kmh[kmh.index(30.0) : kmh.index(10.0) + 1])

    assert rig.started_to_creep_at(30.0) == pytest.approx(318.3, abs=one_step(30.0))
    assert creep[0] == pytest.approx(creep[1] / 2, abs=0.001)
    assert creep[1:-1] == pytest.approx([creep[1]] * len(creep[1:-1]), abs=0.001)
    assert creep[1] < 1.5


def test_it_reaches_creep_speed_within_one_steps_run_of_920_mm() -> None:
    """The rate is the one that reaches 10 km/h at the creep point."""
    rig = creeping()

    assert rig.run_at(10.0) == pytest.approx(920.0, abs=one_step(30.0))


def test_it_runs_at_creep_speed_until_the_far_sensors_report() -> None:
    rig = creeping()

    assert rig.kmh()[-1] == 10.0
    assert min(rig.kmh()) == 10.0


# -- a far stop in a short block -----------------------------------------------


def test_in_a_200_mm_block_it_slows_at_the_rate_that_reaches_creep_speed_at_160_mm() -> (
    None
):
    """34.18 km/h per second from the entry report, 3.418 km/h a step after
    the first, which is half."""
    rig = Entering()
    rig.enters("far", 200.0, 80.0)
    rig.runs(5.0)

    kmh = rig.kmh()
    assert kmh[0] == pytest.approx(80.0 - 1.709, abs=0.001)
    falling = steps(kmh[: kmh.index(10.0) + 1])[:-1]
    assert falling == pytest.approx([3.418] * len(falling), abs=0.001)
    assert rig.run_at(10.0) == pytest.approx(160.0, abs=one_step(13.418))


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
    rig.enters("centered", 1000.0, 30.0, target=600.0)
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
    rig.enters("centered", 300.0, 80.0, target=200.0)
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
