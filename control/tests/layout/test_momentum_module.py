"""A train's speed under momentum, read off `Momentum` with a clock, a roster
and no bus (#1840, GLOSSARY.md, **Momentum**).

Run in N. `express` is `test_block_speeds.py`'s locomotive at address `3`:
maximum speed 80 km/h, acceleration 10 and deceleration 15 km/h per second,
full-power speed 40 km/h, on the assumed curve, 250 km/h at full. A step is
0.1 s, so it gains 1 km/h a step and loses 1.5, the first step of a change
half that.
"""

import pytest

from tests.layout.momentum_rig import Rig
from tests.layout.test_block_speeds import TRAIN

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
