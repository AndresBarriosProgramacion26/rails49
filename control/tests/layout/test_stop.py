"""The arithmetic of a stop (`tc49.layout.momentum`, #1662): speeds in mm/s on
the track, rates in mm/s² and distances in mm.

The numbers are N's: 1 scale km/h is 1000000 ÷ 3600 ÷ 160 = 1.7361 mm/s, so
10, 30 and 80 km/h are 17.361, 52.083 and 138.889 mm/s, and 15 and 45 km/h
per second are 26.042 and 78.125 mm/s².
"""

import pytest

from tc49.layout.momentum import from_clear, meeting, slowing, target

C = 17.361
THIRTY = 52.083
EIGHTY = 138.889
FIFTEEN = 26.042


def test_slowing_from_30_to_10_at_15_km_h_per_second_takes_46_mm() -> None:
    """(52.083² − 17.361²) ÷ (2 × 26.042) = 2411.3 ÷ 52.083."""
    assert slowing(THIRTY, C, FIFTEEN) == pytest.approx(46.30, abs=0.01)


def test_slowing_from_80_to_10_at_15_km_h_per_second_takes_365_mm() -> None:
    """(138.889² − 17.361²) ÷ 52.083 = 18989.0 ÷ 52.083."""
    assert slowing(EIGHTY, C, FIFTEEN) == pytest.approx(364.6, abs=0.1)


def test_slowing_to_a_speed_at_or_above_the_one_it_has_takes_no_distance() -> None:
    assert slowing(C, C, FIFTEEN) == 0.0
    assert slowing(13.889, C, FIFTEEN) == 0.0


def test_the_rate_that_slows_80_to_10_in_170_mm_is_32_km_h_per_second() -> None:
    """18989.0 ÷ 340 = 55.85 mm/s², and 55.85 ÷ 1.7361 = 32.2 km/h per
    second."""
    assert meeting(EIGHTY, C, 170.0) == pytest.approx(55.85, abs=0.01)


def test_the_rate_meets_the_point_the_slowing_distance_names() -> None:
    """Each is the other's inverse."""
    assert meeting(THIRTY, C, slowing(THIRTY, C, FIFTEEN)) == pytest.approx(FIFTEEN)


# -- a centered stop (#1663) ---------------------------------------------------


def test_a_200_mm_train_in_a_1000_mm_block_stops_with_its_front_600_mm_in() -> None:
    """Its middle 100 mm behind its front, at 500 mm: the block's middle."""
    assert target(1000.0, 200.0) == 600.0


def test_stopping_from_30_at_15_km_h_per_second_takes_52_mm() -> None:
    """52.083² ÷ (2 × 26.042) = 2712.7 ÷ 52.083."""
    assert slowing(THIRTY, 0.0, FIFTEEN) == pytest.approx(52.08, abs=0.01)


def test_the_rate_that_stops_80_in_200_mm_is_28_km_h_per_second() -> None:
    """138.889² ÷ 400 = 48.23 mm/s², and 48.23 ÷ 1.7361 = 27.8 km/h per
    second."""
    assert meeting(EIGHTY, 0.0, 200.0) == pytest.approx(48.23, abs=0.01)


# -- the entry sensor's clear (#1688) ------------------------------------------


def test_a_200_mm_train_cleared_at_300_mm_that_ran_52_mm_since_is_252_mm_in() -> None:
    """The count said 300 mm at the `clear`'s first report and 352 mm now:
    200 + 52."""
    assert from_clear(200.0, 352.0, 300.0) == 252.0
