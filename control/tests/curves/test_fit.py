"""A locomotive's speed curve fitted to its measurements (rails49/.github#90,
#1534, #1542), read with `speed_at`. In N, 250 km/h is 434.03 mm/s."""

import random

import pytest

from tc49.curves.fit import fitted, points
from tc49.lib.speed_curve import (
    assumed,
    fraction_for,
    said_curve,
    speed_at,
    speed_curve,
)


def test_above_the_highest_point_the_curve_runs_to_the_assumed_top() -> None:
    """The line through 90 mm/s at 0.3 reaches 300 mm/s at full, below
    250 km/h."""
    measured = [(0.3, 90.0)] * 10
    assert points(measured) == ((0.3, 90.0),)
    curve = fitted("11", measured, "N")
    assert curve.points == ((0.3, 90.0), (1.0, pytest.approx(434.03, abs=0.005)))
    assert curve.top == pytest.approx(434.03, abs=0.005)
    assert curve.measured == 90.0


def test_a_line_through_the_highest_point_above_the_assumed_top_is_the_top() -> None:
    """The line through 150 mm/s at 0.3 reaches 500 mm/s at full, above
    250 km/h."""
    curve = fitted("11", [(0.1, 20.0), (0.3, 150.0)], "N")
    assert curve.points == ((0.1, 20.0), (0.3, 150.0), (1.0, 500.0))
    assert curve.top == 500.0
    assert curve.measured == 150.0


def test_a_highest_point_at_full_is_the_top() -> None:
    curve = fitted("11", [(0.5, 100.0), (1.0, 250.0)], "N")
    assert curve.points == ((0.5, 100.0), (1.0, 250.0))
    assert curve.top == curve.measured == 250.0


def test_the_points_rise_whatever_the_measurements() -> None:
    """35 mm/s at 0.35 falls below 40 at 0.3, so the two are pooled."""
    measured = [(0.3, 40.0), (0.35, 35.0), (0.5, 60.0)]
    low, high = points(measured)
    assert low == pytest.approx((0.325, 37.5))
    assert high == (0.5, 60.0)
    curve = fitted("11", measured, "N")
    assert speed_curve(said_curve(curve)) == curve


def test_a_known_curve_is_fitted_within_two_percent() -> None:
    """v(f) = 400 f - 100 f² mm/s, measured with 2% noise at 200 fractions
    from 0.1 to 0.9."""

    def v(fraction: float) -> float:
        return 400 * fraction - 100 * fraction**2

    draw = random.Random(0)
    measured: list[tuple[float, float]] = []
    for _ in range(200):
        fraction = draw.uniform(0.1, 0.9)
        measured.append((fraction, v(fraction) * (1 + draw.gauss(0, 0.02))))
    curve = fitted("11", measured, "N")
    for fraction in (0.2, 0.4, 0.6, 0.8):
        assert speed_at(curve.points, fraction) == pytest.approx(v(fraction), rel=0.02)


def test_with_no_measurements_the_curve_is_the_assumed_line() -> None:
    curve = fitted("11", [], "N")
    assert curve == assumed("11", "N")
    assert curve.points == ((1.0, pytest.approx(434.03, abs=0.005)),)
    assert round(speed_at(curve.points, 0.5), 2) == 217.01
    assert curve.measurements == 0
    assert curve.measured is None


def test_the_count_is_every_measurement_kept() -> None:
    """The pass of 20 mm/s at 0.5 stalled."""
    curve = fitted("11", [(0.5, 100.0)] * 7 + [(0.8, 150.0)] * 5 + [(0.5, 20.0)], "N")
    assert curve.measurements == 12


DECODER_11 = [
    (0.444, 64.9),
    (0.444, 71.4),
    (0.828514, 135.5),
    (0.855393, 151.9),
    (0.855393, 156.3),
    (0.45139, 69.5),
    (0.45139, 71.9),
    (0.585537, 92.2),
    (0.585537, 87.7),
    (0.447751, 65.8),
    (0.449077, 67.3),
    (0.449447, 68.5),
    (0.449447, 65.9),
    (0.449875, 71.5),
    (0.449716, 73.2),
    (0.449716, 61.3),
    (0.449993, 64.4),
    (0.450208, 64.5),
    (0.456115, 64.3),
    (0.463546, 67.3),
    (0.463546, 68.0),
    (0.463546, 73.5),
    (0.661373, 108.9),
    (0.661373, 108.1),
    (0.643657, 24.5),
]
"""Decoder 11's passes on a layout on 2026-12-03 (#1555). The last, 24.5 mm/s
at 0.644, stalled."""

DECODER_13 = [
    (0.428, 89.3),
    (0.249627, 18.0),
    (0.249627, 48.4),
    (0.274099, 59.8),
    (0.748, 162.8),
    (0.748, 166.8),
    (0.821248, 179.5),
    (0.862225, 194.7),
    (0.902055, 195.4),
    (0.902055, 201.8),
    (0.902055, 206.7),
    (0.140279, 25.0),
    (0.196431, 37.2),
    (0.22483, 41.9),
    (0.226287, 17.6),
    (0.226287, 44.2),
    (0.230676, 44.8),
    (0.230676, 45.9),
    (0.344746, 67.9),
    (0.344746, 80.6),
    (0.344746, 76.1),
]
"""Decoder 13's passes on a layout on 2026-12-02 and 03 (#1555). The two of
18.0 and 17.6 mm/s stalled."""


def test_a_stalled_pass_is_left_out_of_the_fit() -> None:
    """Asked for 40 km/h in N, 69.4 mm/s, decoder 11 gets a fraction where its
    passes ran 64 to 74 mm/s."""
    moving = DECODER_11[:-1]
    assert points(DECODER_11) == points(moving)
    curve = fitted("11", DECODER_11, "N")
    assert curve.measurements == 24
    assert fraction_for(curve, 69.4) < 0.47


def test_each_stalled_pass_is_left_out() -> None:
    moving = [(f, s) for f, s in DECODER_13 if s not in (17.6, 18.0)]
    assert len(moving) == 19
    assert points(DECODER_13) == points(moving)
    assert fitted("13", DECODER_13, "N").measurements == 19


def test_passes_on_a_curve_that_bends_upwards_are_kept() -> None:
    """v(f) = 100 f + 200 f² mm/s, measured with 5% noise at 200 fractions
    from 0.12 to 0.87: speed ÷ fraction runs from 124 to 274."""
    draw = random.Random(0)
    measured: list[tuple[float, float]] = []
    for _ in range(200):
        fraction = draw.uniform(0.12, 0.87)
        speed = 100 * fraction + 200 * fraction**2
        measured.append((fraction, speed * (1 + draw.gauss(0, 0.05))))
    assert fitted("11", measured, "N").measurements == 200


@pytest.mark.parametrize(
    "bin_mates", [(0.95, 1.0), (0.15, 0.199), (0.35, 0.36), (0.6, 0.64), (0.7, 0.74)]
)
def test_measurements_in_one_bin_of_the_store_give_one_point(
    bin_mates: tuple[float, float],
) -> None:
    """The store keeps measurements by the same bins (#1536)."""
    low, high = bin_mates
    assert points([(low, 100.0), (high, 200.0)]) == (((low + high) / 2, 150.0),)
