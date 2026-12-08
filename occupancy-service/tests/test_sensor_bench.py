"""sensor-bench on a small recorded-frames folder, with the pinned model on the CPU."""

import dataclasses
import json
import math
import sys
from importlib.metadata import version
from pathlib import Path

import pytest
import r49
from fake_l1 import FakeScorer, jpeg, write_archive

from occupancy_service import l1, sensor_bench
from occupancy_service.engine_choice import Choice
from occupancy_service.sensor_bench import fit, main, sensors_along
from occupancy_service.setup import read_processor


@pytest.fixture(autouse=True)
def pinned_model(classifier_model: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The command loads the pinned classifier model, where the image would hold it."""

    def load(settings: l1.L1Settings) -> tuple[l1.Scorer, Choice]:
        return l1.load_scorer(dataclasses.replace(settings, model=classifier_model))

    monkeypatch.setattr(sensor_bench, "load_scorer", load)


def _recorded(folder: Path, frames: int = 2) -> Path:
    """A folder as ``bench/alignment.py --save`` writes it: a 320 × 240 camera, a DPT of 16.494,
    and one straight track across the frame at y = 120."""
    write_archive(folder, {})
    for index in range(frames):
        (folder / f"frame-{index:03d}.jpg").write_bytes(jpeg())
    return folder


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


def test_the_command_writes_each_counts_times_the_fit_and_the_setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "openvino", None)  # The service would pick onnxruntime.
    frames = _recorded(tmp_path / "frames")
    setup = tmp_path / "setup"

    main([str(frames), "--setup", str(setup), "--counts", "0", "4", "10", "--frames", "3"])

    bench = json.loads((setup / "bench.json").read_text())
    counts = bench["counts"]
    assert [c["sensors_asked"] for c in counts] == [0, 4, 10]
    # A patch is 6 G long, 99 pixels here, so a sensor nearer an end of the frame than 49.5 is
    # outside it: of x = 40, 120, 200, 280 two are scored, and of every 32 from 16 six.
    assert [c["sensors_scored"] for c in counts] == [0, 2, 6]
    for c in counts:
        assert c["frames"] == 3
        assert 0 < c["p5_ms"] <= c["mean_ms"] <= c["longest_ms"]
        assert c["p5_ms"] <= c["p95_ms"] <= c["longest_ms"]
    line = bench["fit"]
    assert set(line) == {"fixed_ms", "per_sensor_ms"}
    for c in counts:
        on_line = line["fixed_ms"] + line["per_sensor_ms"] * c["sensors_scored"]
        assert c["from_line_ms"] == pytest.approx(c["mean_ms"] - on_line)
    processor = read_processor()
    assert bench["setup"] == {
        "frame_size": {"width": 320, "height": 240},
        "processor": {"cpu": processor.cpu, **({"gpu": processor.gpu} if processor.gpu else {})},
        "engine": "onnxruntime",
        "device": "CPU",
        "classifier_version": version("rails49-classifier"),
    }


def test_the_engine_and_device_given_are_the_ones_it_runs_on_and_stores(tmp_path: Path) -> None:
    # With neither, it would pick openvino here, as the service does.
    frames = _recorded(tmp_path / "frames", frames=1)
    setup = tmp_path / "setup"
    small = ["--counts", "0", "4", "--frames", "1"]

    main([str(frames), "--setup", str(setup), *small, "--engine", "onnxruntime", "--device", "CPU"])

    stored = json.loads((setup / "bench.json").read_text())["setup"]
    assert (stored["engine"], stored["device"]) == ("onnxruntime", "CPU")


def test_by_default_it_scores_300_frames_at_each_of_0_10_100_and_1000_sensors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scorer = FakeScorer({})  # The pinned model would take minutes over this many patches.
    monkeypatch.setattr(
        sensor_bench, "load_scorer", lambda _: (scorer, Choice("onnxruntime", "CPU"))
    )
    frames = _recorded(tmp_path / "frames")
    setup = tmp_path / "setup"

    main([str(frames), "--setup", str(setup)])

    counts = json.loads((setup / "bench.json").read_text())["counts"]
    assert [c["sensors_asked"] for c in counts] == [0, 10, 100, 1000]
    assert [c["frames"] for c in counts] == [300] * 4
    assert scorer.calls == 4 * 301  # One frame more goes first at each count, untimed.


def test_a_new_run_replaces_the_file(tmp_path: Path) -> None:
    frames = _recorded(tmp_path / "frames", frames=1)
    setup = tmp_path / "setup"
    setup.mkdir()
    (setup / "bench.json").write_text("old")

    main([str(frames), "--setup", str(setup), "--counts", "0", "4", "--frames", "1"])

    assert [
        c["sensors_asked"] for c in json.loads((setup / "bench.json").read_text())["counts"]
    ] == [0, 4]


def test_a_folder_with_no_frames_names_them(tmp_path: Path) -> None:
    frames = _recorded(tmp_path / "frames", frames=0)

    with pytest.raises(SystemExit) as stopped:
        main([str(frames), "--setup", str(tmp_path / "setup")])

    assert "frame-*.jpg" in str(stopped.value.code)
    assert not (tmp_path / "setup").exists()


def test_a_folder_with_no_manifest_names_it(tmp_path: Path) -> None:
    frames = _recorded(tmp_path / "frames")
    (frames / "manifest.json").unlink()

    with pytest.raises(SystemExit) as stopped:
        main([str(frames), "--setup", str(tmp_path / "setup")])

    assert "manifest.json" in str(stopped.value.code)
