"""A locomotive's speed curve: the row `tc49/curves/state/curve/<addr>`, how
it is read, and the fraction that gives a speed (rails49/.github#90, #1534)."""

import json
from dataclasses import replace

import pytest

from tc49.lib.settings import SCALE_RATIOS, kmh, mm_per_s
from tc49.lib.speed_curve import (
    SpeedCurve,
    assumed,
    estimated_top,
    fraction_for,
    said_curve,
    speed_at,
    speed_curve,
)

CURVE = SpeedCurve(
    addr="11",
    points=((0.25, 25.0), (0.5, 100.0), (1.0, 400.0)),
    measured=100.0,
    measurements=7,
    top=400.0,
)


def test_a_speed_reads_as_the_fraction_on_the_line_between_two_points() -> None:
    """Below the first point on the line from the origin to it."""
    assert fraction_for(CURVE, 12.5) == 0.125
    assert fraction_for(CURVE, 25.0) == 0.25
    assert fraction_for(CURVE, 62.5) == 0.375
    assert fraction_for(CURVE, 250.0) == 0.75
    assert fraction_for(CURVE, 400.0) == 1.0


def test_a_speed_above_the_top_is_fraction_one() -> None:
    assert fraction_for(CURVE, 500.0) == 1.0


def test_no_speed_is_fraction_zero() -> None:
    assert fraction_for(CURVE, 0.0) == 0.0
    assert fraction_for(CURVE, -5.0) == 0.0


def test_the_speed_at_a_fraction_is_the_inverse() -> None:
    assert speed_at(CURVE.points, 0.0) == 0.0
    assert speed_at(CURVE.points, 0.125) == 12.5
    assert speed_at(CURVE.points, 0.375) == 62.5
    assert speed_at(CURVE.points, 0.75) == 250.0
    assert speed_at(CURVE.points, 1.0) == 400.0


@pytest.mark.parametrize("scale", SCALE_RATIOS)
def test_kmh_is_the_inverse_of_mm_per_s(scale: str) -> None:
    assert kmh(mm_per_s(60, scale), scale) == pytest.approx(60)


def test_the_assumed_curve_runs_250_kmh_at_full_speed() -> None:
    """In N, 250 km/h is 434.03 mm/s, so 60 km/h is about a quarter of it."""
    curve = assumed("11", "N")
    assert curve.addr == "11"
    assert curve.points == ((1.0, pytest.approx(434.03, abs=0.005)),)
    assert curve.measured is None
    assert curve.measurements == 0
    assert curve.top == pytest.approx(434.03, abs=0.005)
    assert fraction_for(curve, mm_per_s(60, "N")) == pytest.approx(0.24)


def test_a_said_curve_reads_back_as_itself() -> None:
    assert speed_curve(said_curve(CURVE)) == CURVE


def test_a_said_curve_reads_back_after_a_json_round_trip() -> None:
    payload = json.loads(json.dumps({"at": 12.5, **said_curve(CURVE)}))
    assert speed_curve(payload) == CURVE


def test_a_said_curve_carries_points_as_lists() -> None:
    assert said_curve(CURVE) == {
        "addr": "11",
        "points": [[0.25, 25.0], [0.5, 100.0], [1.0, 400.0]],
        "measured": 100.0,
        "measurements": 7,
        "top": 400.0,
    }


def test_a_curve_with_nothing_measured_says_no_measured() -> None:
    said = said_curve(assumed("11", "N"))
    assert "measured" not in said
    curve = speed_curve(said)
    assert curve is not None
    assert curve.measured is None


def test_whole_numbers_are_numbers_in_a_point_measured_and_top() -> None:
    payload = _with(points=[[1, 300]], measured=200, top=300)
    curve = speed_curve(payload)
    assert curve is not None
    assert curve.points == ((1.0, 300.0),)
    assert curve.measured == 200.0
    assert curve.top == 300.0


def _with(**fields: object) -> dict[str, object]:
    return {**said_curve(CURVE), **fields}


def test_a_payload_that_is_not_an_object_is_no_curve() -> None:
    for payload in ("curve", None, [said_curve(CURVE)]):
        assert speed_curve(payload) is None, payload


def test_a_curve_with_no_address_is_no_curve() -> None:
    payload = said_curve(CURVE)
    del payload["addr"]
    assert speed_curve(payload) is None
    assert speed_curve(_with(addr="")) is None
    assert speed_curve(_with(addr=11)) is None


def test_a_curve_with_no_points_is_no_curve() -> None:
    assert speed_curve(_with(points=[])) is None
    assert speed_curve(_with(points=None)) is None
    assert speed_curve(_with(points=[1.0, 100.0])) is None  # one point, unwrapped
    payload = said_curve(CURVE)
    del payload["points"]
    assert speed_curve(payload) is None


def test_a_row_each_way_is_no_curve() -> None:
    payload = said_curve(CURVE)
    points = payload.pop("points")
    assert speed_curve({**payload, "forward": points, "reverse": points}) is None


def test_points_that_do_not_end_at_fraction_one_are_no_curve() -> None:
    assert speed_curve(_with(points=[[0.5, 100.0]])) is None
    assert speed_curve(_with(points=[[0.25, 25.0], [0.99, 400.0]])) is None


def test_a_point_that_is_not_two_numbers_is_no_curve() -> None:
    for point in ([1.0], [1.0, 100.0, 1.0], (1.0, "100"), {"1.0": 100.0}):
        assert speed_curve(_with(points=[point])) is None, point


def test_a_boolean_is_not_a_number() -> None:
    """JSON `true` is an `int` in Python and would otherwise be fraction 1."""
    assert speed_curve(_with(points=[[True, 100.0]])) is None
    assert speed_curve(_with(points=[[1.0, True]])) is None
    assert speed_curve(_with(measured=True)) is None
    assert speed_curve(_with(top=True)) is None


def test_a_number_that_is_not_finite_is_no_curve() -> None:
    nan, inf = float("nan"), float("inf")
    assert speed_curve(_with(points=[[nan, 100.0]])) is None
    assert speed_curve(_with(points=[[1.0, nan]])) is None
    assert speed_curve(_with(points=[[1.0, inf]])) is None
    assert speed_curve(_with(measured=nan)) is None
    assert speed_curve(_with(top=nan)) is None
    assert speed_curve(_with(top=inf)) is None


def test_a_fraction_outside_zero_to_one_is_no_curve() -> None:
    assert speed_curve(_with(points=[[0, 50.0], [1.0, 100.0]])) is None
    assert speed_curve(_with(points=[[-0.5, 50.0], [1.0, 100.0]])) is None
    assert speed_curve(_with(points=[[0.5, 50.0], [1.5, 100.0]])) is None


def test_a_speed_not_above_zero_is_no_curve() -> None:
    assert speed_curve(_with(points=[[0.5, 0.0], [1.0, 400.0]])) is None
    assert speed_curve(_with(points=[[0.5, -100.0], [1.0, 400.0]])) is None


def test_a_falling_fraction_is_no_curve() -> None:
    assert speed_curve(_with(points=[[1.0, 25.0], [0.25, 400.0]])) is None
    assert speed_curve(_with(points=[[1.0, 25.0], [1.0, 400.0]])) is None


def test_a_falling_speed_is_no_curve() -> None:
    assert speed_curve(_with(points=[[0.25, 400.0], [1.0, 25.0]])) is None
    assert speed_curve(_with(points=[[0.25, 400.0], [1.0, 400.0]])) is None


def test_a_measured_that_is_not_a_speed_up_to_the_top_is_no_curve() -> None:
    for measured in (0, -100.0, 400.5, "100", None):
        assert speed_curve(_with(measured=measured)) is None, measured
    curve = speed_curve(_with(measured=400.0))
    assert curve is not None
    assert curve.measured == 400.0


def test_measurements_that_are_not_a_whole_number_from_zero_are_no_curve() -> None:
    for measurements in (2.5, 2.0, -1, True, "7", None):
        assert speed_curve(_with(measurements=measurements)) is None, measurements


def test_a_top_that_is_not_a_speed_is_no_curve() -> None:
    for top in (0, -200.0, "200", None):
        assert speed_curve(_with(top=top)) is None, top


def test_a_top_is_read_as_stated() -> None:
    """Not checked against the points: `curves` writes it from them."""
    curve = speed_curve(_with(top=123.0, measured=100.0))
    assert curve is not None
    assert curve.top == 123.0


def test_a_curve_with_no_estimate_says_no_estimated() -> None:
    said = said_curve(CURVE)
    assert "estimated" not in said
    curve = speed_curve(said)
    assert curve is not None
    assert curve.estimated is None


def test_an_estimate_is_said_last_and_reads_back() -> None:
    curve = replace(CURVE, estimated=200.0)
    said = said_curve(curve)
    assert said == {
        "addr": "11",
        "points": [[0.25, 25.0], [0.5, 100.0], [1.0, 400.0]],
        "measured": 100.0,
        "measurements": 7,
        "top": 400.0,
        "estimated": 200.0,
    }
    assert list(said)[-1] == "estimated"
    assert speed_curve(said) == curve
    assert speed_curve(json.loads(json.dumps({"at": 12.5, **said}))) == curve


def test_an_estimate_that_is_not_a_speed_is_no_curve() -> None:
    for estimated in (0, -100.0, "200", None, True, float("nan"), float("inf")):
        assert speed_curve(_with(estimated=estimated)) is None, estimated


def test_an_estimate_is_bound_to_no_other_field() -> None:
    """Fitted from other passes than `top` and `measured` are."""
    for estimated in (450.0, 50.0, 200):
        curve = speed_curve(_with(estimated=estimated))
        assert curve is not None, estimated
        assert curve.estimated == float(estimated)
    payload = _with(estimated=200.0)
    del payload["measured"]
    curve = speed_curve(payload)
    assert curve is not None
    assert curve.estimated == 200.0


def test_the_estimated_top_lies_on_the_line_through_the_highest_point() -> None:
    assert estimated_top(()) is None
    assert estimated_top(((0.25, 25.0), (0.5, 100.0))) == 200.0
    assert estimated_top(((0.5, 100.0), (1.0, 180.0))) == 180.0
