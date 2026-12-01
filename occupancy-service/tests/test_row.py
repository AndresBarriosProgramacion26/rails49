"""A row of points along a track past a sensor: where the points go, and ``POST /live/row`` over
real HTTP, on the real L1 loop with a fake source and a scorer that reads the frame."""

import math
from itertools import pairwise
from pathlib import Path
from typing import Any

import classifier
import pytest
import r49
from fake_l1 import HEIGHT, TRACK, WIDTH, FakeScorer, write_archive

from occupancy_service.l1 import patch_inside
from occupancy_service.row import RowRefused, place

DPT = 1435 / 87  # The test archive's: one mm is one pixel.


def manifest(
    tmp_path: Path, sensors: dict[str, tuple[float, float]], **replaced: Any
) -> r49.Manifest:
    return r49.load(write_archive(tmp_path / "a", sensors, **replaced)).manifest


def inside(sensor: classifier.Sensor) -> bool:
    return patch_inside(sensor, FakeScorer.shape, DPT, (WIDTH, HEIGHT))


def everywhere(sensor: classifier.Sensor) -> bool:
    return True


def xs(points: list[tuple[float, classifier.Sensor]]) -> list[float]:
    return [round(sensor.x, 6) for _, sensor in points]


def test_the_row_runs_away_from_the_other_sensor(tmp_path: Path) -> None:
    sensors: dict[str, tuple[float, float]] = {
        "B": (160, 120),
        "west": (100, 120),
        "east": (220, 120),
    }
    on = manifest(tmp_path, sensors)

    east = place(on, "B", "west", 2, 10, 0.3, DPT, everywhere)
    west = place(on, "B", "east", 2, 10, 0.3, DPT, everywhere)

    assert [mm for mm, _ in east] == [0, 2, 4, 6, 8, 10]
    assert xs(east) == [160, 162, 164, 166, 168, 170]
    assert xs(west) == [160, 158, 156, 154, 152, 150]
    assert [sensor.id for _, sensor in east] == [f"row-{n}" for n in range(6)]
    assert all(round(sensor.y, 6) == 120 for _, sensor in east)
    # Each point's heading is the track's, whichever way the row runs.
    assert all(sensor.heading == pytest.approx(0) for _, sensor in east + west)


def test_point_0_is_the_point_on_the_track_nearest_the_sensor(tmp_path: Path) -> None:
    on = manifest(tmp_path, {"B": (160, 122), "A": (100, 118)})

    points = place(on, "B", "A", 1, 2, 0.3, DPT, everywhere)

    assert [(round(s.x, 6), round(s.y, 6)) for _, s in points] == [
        (160, 120),
        (161, 120),
        (162, 120),
    ]


def test_on_a_bend_the_points_follow_the_track_and_mm_is_along_it(tmp_path: Path) -> None:
    # A quarter circle of radius 100 from (100, 20) to (200, 120), then straight on to the right.
    bend = {
        "nodes": [
            {"x": 0, "y": 20, "heading": 0},
            {"x": 100, "y": 20, "heading": 0},
            {"x": 200, "y": 120, "heading": math.pi / 2},
        ]
    }
    on = manifest(tmp_path, {"B": (90, 20), "A": (50, 20)}, tracks=[bend])

    points = place(on, "B", "A", 5, 400, 0.3, DPT, everywhere)

    mm, last = points[-1]
    # Along the track: 10 straight, then a curve close to a quarter circle, 157 long.
    assert 160 < mm < 172
    assert (last.x, last.y) == pytest.approx((200, 120), abs=3)
    assert last.heading == pytest.approx(math.pi / 2, abs=0.05)
    steps = [math.dist((a.x, a.y), (b.x, b.y)) for (_, a), (_, b) in pairwise(points)]
    assert all(4.9 < step <= 5.0001 for step in steps)  # Chords of 5 mm along the track.
    middle = next(s for m, s in points if m == 90)  # 80 mm into the curve, about 46°.
    assert math.dist((middle.x, middle.y), (100, 120)) == pytest.approx(100, abs=2)
    assert middle.heading == pytest.approx(math.radians(46), abs=0.05)


def test_the_row_ends_at_the_end_of_the_track(tmp_path: Path) -> None:
    on = manifest(tmp_path, {"B": (160, 120), "A": (100, 120)})

    points = place(on, "B", "A", 2, 1000, 0.3, DPT, everywhere)

    assert points[-1][0] == 160
    assert xs(points)[-1] == WIDTH


def test_the_row_ends_at_the_first_point_whose_patch_crosses_a_frame_edge(
    tmp_path: Path,
) -> None:
    # A patch reaches 3 G, 49.5 pixels, each way along the track. The frame is 320 wide.
    on = manifest(tmp_path, {"B": (160, 120), "A": (100, 120)})

    points = place(on, "B", "A", 2, 150, 0.3, DPT, inside)

    assert points[-1][0] == 110
    assert xs(points)[-1] == 270


def test_the_row_stops_at_its_length(tmp_path: Path) -> None:
    on = manifest(tmp_path, {"B": (160, 120), "A": (100, 120)})

    assert [mm for mm, _ in place(on, "B", "A", 0.5, 1.2, 0.3, DPT, everywhere)] == [0, 0.5, 1]
    assert [mm for mm, _ in place(on, "B", "A", 2, 0, 0.3, DPT, everywhere)] == [0]


@pytest.mark.parametrize(
    ("sensors", "away_from"),
    [
        ({"B": (160, 120), "A": (100, 40)}, "A"),  # On the other track.
        ({"B": (160, 40), "A": (100, 120)}, "A"),
        ({"B": (160, 120), "A": (100, 126)}, "A"),  # 6 px off it: the limit is 0.3 G, 4.9 px.
        ({"B": (160, 126), "A": (100, 120)}, "A"),
        ({"B": (160, 120), "A": (100, 120)}, "B"),  # The same sensor.
    ],
)
def test_a_sensor_on_another_track_or_off_the_track_is_refused(
    tmp_path: Path, sensors: dict[str, tuple[float, float]], away_from: str
) -> None:
    other = {"nodes": [{"x": 0, "y": 40, "heading": 0}, {"x": WIDTH, "y": 40, "heading": 0}]}
    on = manifest(tmp_path, sensors, tracks=[TRACK, other])

    with pytest.raises(RowRefused) as refused:
        place(on, "B", away_from, 2, 10, 0.3, DPT, everywhere)

    assert (refused.value.status, refused.value.rule) == (422, "sensor/track")
