"""The top-speed CV that brings a decoder to a target speed (#1618). In N,
75 km/h is 130.208 mm/s."""

import pytest

from tc49.lib.makes import Top
from tc49.lib.top_speed import (
    fraction_reaching,
    new_top,
    ratio_applied,
    target,
    throttle_maximum,
)

LINEAR = Top(5, 2, 255, None)
RATIO = Top(5, 0, 127, 1.017)
POINTS = ((0.25, 25.0), (0.5, 100.0))


@pytest.mark.parametrize(
    ("maximum", "expected"),
    [(100, 120), (80, 100), (90, 110), (160, 195), (75, 90), (25, 30), (82.5, 100)],
)
def test_the_throttle_maximum_is_120_percent_rounded_up_to_5(
    maximum: float, expected: int
) -> None:
    """A share that is already a multiple of 5 stays as it is (#1852)."""
    assert throttle_maximum(maximum) == expected


def test_the_target_is_the_throttle_maximum_on_the_track() -> None:
    """75 km/h gives 90 km/h: 156.25 mm/s in N."""
    assert target(75, "N") == pytest.approx(156.25)
    assert target(75, "H0") == pytest.approx(287.356, abs=0.001)


def test_a_speed_is_reached_on_the_line_between_two_points() -> None:
    """Below the first point on the line from the origin to it."""
    assert fraction_reaching(POINTS, 12.5) == 0.125
    assert fraction_reaching(POINTS, 25.0) == 0.25
    assert fraction_reaching(POINTS, 62.5) == 0.375
    assert fraction_reaching(POINTS, 100.0) == 0.5


def test_above_the_highest_point_the_line_from_the_origin_runs_on() -> None:
    assert fraction_reaching(POINTS, 150.0) == 0.75
    assert fraction_reaching(POINTS, 300.0) == 1.5


def test_one_point_reaches_the_target_on_its_line_from_the_origin() -> None:
    assert fraction_reaching(((0.3, 90.0),), target(75, "N")) == pytest.approx(
        0.52083, abs=0.00001
    )


def test_no_point_reaches_nothing() -> None:
    with pytest.raises(ValueError, match="no fitted point"):
        fraction_reaching((), 100.0)


def test_a_linear_top_is_the_current_value_times_f() -> None:
    assert new_top(LINEAR, 255, 0.47743, 2) == 122
    assert new_top(LINEAR, 255, 0.33, 2) == 84
    assert new_top(LINEAR, 122, 1.0, 2) == 122


def test_a_half_goes_up() -> None:
    assert new_top(LINEAR, 5, 0.5, None) == 3


def test_a_linear_top_stays_between_low_two_above_start_and_full() -> None:
    assert new_top(LINEAR, 200, 1.5, 2) == 255
    assert new_top(LINEAR, 100, 0.01, None) == 2
    assert new_top(LINEAR, 100, 0.01, 2) == 4
    assert new_top(LINEAR, 100, 0.01, 10) == 12


def test_full_wins_over_two_above_start() -> None:
    assert new_top(LINEAR, 255, 0.5, 254) == 255


def test_a_ratio_top_moves_by_the_steps_that_multiply_the_speed_by_f() -> None:
    """1.017 to the power -41.1 is 0.5."""
    assert new_top(RATIO, 127, 0.5, None) == 86
    assert new_top(RATIO, 127, 1.0, None) == 127
    assert new_top(RATIO, 100, 2.0, None) == 127
    assert new_top(RATIO, 127, 0.001, None) == 0


def test_the_ratio_applied_is_new_over_old_on_a_linear_scale() -> None:
    assert ratio_applied(LINEAR, 255, 84) == 84 / 255


def test_the_ratio_applied_is_the_ratio_to_the_steps_taken() -> None:
    assert ratio_applied(RATIO, 127, 86) == pytest.approx(0.5010, abs=0.0001)
    assert ratio_applied(RATIO, 86, 86) == 1.0
