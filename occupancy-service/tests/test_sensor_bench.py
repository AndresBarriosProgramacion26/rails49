"""sensor-bench on a small recorded-frames folder, with the packaged model on the CPU."""

import math

import pytest
import r49

from occupancy_service.sensor_bench import fit, sensors_along


def _track(*nodes: tuple[float, float, float]) -> r49.Track:
    return r49.Track(nodes=[r49.TrackNode(x=x, y=y, heading=h) for x, y, h in nodes])


def test_four_points_on_a_line_give_that_line_and_no_distance() -> None:
    line = fit([(0, 3.0), (10, 3.5), (100, 8.0), (1000, 53.0)])

    assert line.fixed_ms == pytest.approx(3.0)
    assert line.per_sensor_ms == pytest.approx(0.05)
    assert line.from_line_ms == pytest.approx((0, 0, 0, 0), abs=1e-9)


def test_a_point_off_the_line_is_its_distance_above_or_below_it() -> None:
    # Least squares through these is 0.8 + 0.13 x: 0.8, 2.1, 3.4 and 4.7 at the four counts.
    off = fit([(0, 1.0), (10, 2.0), (20, 3.0), (30, 5.0)])

    assert off.fixed_ms == pytest.approx(0.8)
    assert off.per_sensor_ms == pytest.approx(0.13)
    assert off.from_line_ms == pytest.approx((0.2, -0.1, -0.4, 0.3))


def test_sensors_are_spaced_evenly_along_the_tracks_one_after_the_other() -> None:
    across = _track((0, 120, 0), (320, 120, 0))
    down = _track((100, 0, math.pi / 2), (100, 160, math.pi / 2))

    sensors = sensors_along([across, down], 6)

    # 480 pixels of track in all, so one sensor every 80, the first 40 from the start.
    where = [(s.x, s.y, s.heading) for s in sensors]
    expected = [(40, 120, 0), (120, 120, 0), (200, 120, 0), (280, 120, 0)]
    expected += [(100, 40, math.pi / 2), (100, 120, math.pi / 2)]
    assert where == [pytest.approx(e, abs=0.01) for e in expected]
    assert len({s.id for s in sensors}) == 6


def test_a_count_of_0_makes_no_sensors() -> None:
    assert sensors_along([_track((0, 120, 0), (320, 120, 0))], 0) == []
