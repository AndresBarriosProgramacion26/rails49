"""A train's speed under momentum, read off `Momentum` with a clock, a roster
and no bus (#1840, GLOSSARY.md, **Momentum**).

Run in N. `express` is `test_block_speeds.py`'s locomotive at address `3`:
maximum speed 80 km/h, acceleration 10 and deceleration 15 km/h per second,
full-power speed 40 km/h, on the assumed curve, 250 km/h at full. A step is
0.1 s, so it gains 1 km/h a step and loses 1.5, the first step of a change
half that.
"""

import pytest
from bus.clock import Clock

from tc49.layout.momentum import STEP_S, Ahead, Momentum
from tests.layout.test_block_speeds import TRAIN, roster


class Rig:
    """`Momentum` with a run clock at 0, `express`'s roster, the scale N and
    `ahead` answering `self.ahead` for every train.

    `written` is each speed written, as the run-clock reading, the address
    and the speed in scale km/h. `braked` is each train whose braking for a
    target ended with its `0.0`."""

    def __init__(self) -> None:
        self.clock = Clock()
        self.ahead: Ahead | None = None
        self.written: list[tuple[float, str, float]] = []
        self.braked: list[str] = []
        self.roster = roster()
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
