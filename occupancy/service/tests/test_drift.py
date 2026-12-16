"""The drift monitor over the L1 loop, with the real check and with a fake one."""

import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fake_l1 import (
    HEIGHT,
    WIDTH,
    FakeChecks,
    FakeDetector,
    FakeScorer,
    FakeSource,
    aligned,
    detection,
    jpeg,
    picture,
    png,
    running,
    wait_for,
    write_archive,
)

from occupancy_service.capture import Frame
from occupancy_service.drift import Alignment, DriftReading, DriftUnmeasured, FailedFit
from occupancy_service.l1 import L1Entry, L1Loop, L1Result, L1Settings
from occupancy_service.l1_changes import L1Change

SENSORS = {"s1": (160.0, 120.0), "s2": (170.0, 120.0)}
SCORES = {"s1": 0.9, "s2": 0.1}
REPORTING = {"s1": L1Entry("occupied", confidence=0.9), "s2": L1Entry("clear")}
DRIFT = L1Entry("unknown", reason="drift")
REFUSED = {"s1": DRIFT, "s2": DRIFT}
TOLERANCE_PX: Any = pytest.approx(4.1235, abs=1e-3)  # 0.25 G at the test archive's DPT of 16.494.
PAST = aligned(error_px=100.0)
TOO_FEW = FailedFit("too few usable blocks")


def _archive(tmp_path: Path, **replaced: Any) -> Path:
    """An archive whose reference image is ``first.png``, and which also holds ``second.png``, the
    camera's view from 20 pixels away."""
    folder = write_archive(tmp_path / "archive", SENSORS, **replaced)
    (folder / "first.png").write_bytes(picture())
    (folder / "second.png").write_bytes(picture(dx=20))
    return folder


def _loop(
    archive: Path, source: FakeSource, checks: FakeChecks | None = None, **settings: Any
) -> L1Loop:
    # Each test shows one frame, so it scores once. A stall only after ``wait_for``'s timeout, so
    # a slow machine never sees ``scoring stalled`` where a test reads drift or L1. The test
    # pictures hold 8 blocks, fewer than the check needs by default.
    settings = {"drift_every": 0.01, "stalled_after": 60.0, "drift_min_blocks": 4, **settings}
    scorer = FakeScorer(SCORES)
    if checks is None:
        return L1Loop(L1Settings(archive, **settings), source, scorer)
    return L1Loop(L1Settings(archive, **settings), source, scorer, make_drift_check=checks)


def _result_where(loop: L1Loop, holds: Callable[[L1Result], bool]) -> L1Result:
    def found() -> L1Result | None:
        result = loop.latest()
        return result if holds(result) else None

    return wait_for(found)


def _served(loop: L1Loop, frame: Frame) -> L1Result:
    return _result_where(loop, lambda result: result.frame == frame)


def _l1_is(loop: L1Loop, l1: dict[str, L1Entry]) -> L1Result:
    return _result_where(loop, lambda result: result.l1 == l1)


def _alignment_where(loop: L1Loop, holds: Callable[[Alignment], bool]) -> Alignment:
    def found(result: L1Result) -> bool:
        drift = result.drift
        return (
            isinstance(drift, DriftReading)
            and isinstance(drift.fit, Alignment)
            and holds(drift.fit)
        )

    drift = _result_where(loop, found).drift
    assert isinstance(drift, DriftReading) and isinstance(drift.fit, Alignment)
    return drift.fit


def test_the_check_follows_a_moved_camera_and_refuses_a_view_it_cannot_fit(
    tmp_path: Path,
) -> None:
    source = FakeSource()
    source.show(picture())
    with running(_loop(_archive(tmp_path), source)) as loop:
        _l1_is(loop, REPORTING)
        still = _alignment_where(loop, lambda _: True)
        assert still.px == pytest.approx(0, abs=0.1)

        source.show(picture(dx=20))
        moved = _alignment_where(loop, lambda fit: fit.px > 10)
        assert moved.px == pytest.approx(20, abs=0.5)
        assert moved.homography[2] == pytest.approx(-20, abs=0.5)
        _l1_is(loop, REPORTING)

        source.show(jpeg())
        assert _l1_is(loop, REFUSED).drift == DriftReading(TOO_FEW, TOLERANCE_PX)

        source.show(picture())
        _l1_is(loop, REPORTING)


@pytest.mark.parametrize(
    ("settings", "fits"),
    [
        ({"drift_min_blocks": 16}, False),
        ({"drift_min_blocks": 16, "drift_block_size": 64}, True),
        ({"drift_min_blocks": 16, "drift_block_size": 64, "drift_working_width": 100}, False),
    ],
)
def test_the_blocks_and_the_working_width_are_settings(
    tmp_path: Path, settings: dict[str, Any], fits: bool
) -> None:
    """A test picture holds 8 blocks of 128 px and 54 of 64 px, but 2 of 64 px at 100 px wide."""
    source = FakeSource()
    source.show(picture())
    with running(_loop(_archive(tmp_path), source, **settings)) as loop:
        drift = _result_where(loop, lambda r: isinstance(r.drift, DriftReading)).drift
    assert isinstance(drift, DriftReading)
    assert isinstance(drift.fit, Alignment) is fits


def test_the_check_is_built_with_the_sensors(tmp_path: Path) -> None:
    source = FakeSource()
    checks = FakeChecks()
    with running(_loop(_archive(tmp_path), source, checks)):
        source.show()
        wait_for(lambda: checks.reads)
    assert checks.sensors == list(SENSORS.values())


def test_each_new_fit_replaces_the_last(tmp_path: Path) -> None:
    source = FakeSource()
    checks = FakeChecks(aligned(dx=5))
    with running(_loop(_archive(tmp_path), source, checks)) as loop:
        source.show()
        _alignment_where(loop, lambda fit: fit == aligned(dx=5))
        checks.fit = aligned(dx=-3)
        _alignment_where(loop, lambda fit: fit == aligned(dx=-3))


def test_the_classifier_judges_each_sensor_where_the_alignment_puts_it(tmp_path: Path) -> None:
    # Tilted away along x, and moved 10 pixels right and 5 up.
    tilted = Alignment((1.0, 0.0, 10.0, 0.0, 1.0, -5.0, 0.001, 0.0, 1.0), 0.0, 0.0, (WIDTH, HEIGHT))
    source = FakeSource()
    scorer = FakeScorer(SCORES)
    settings = L1Settings(_archive(tmp_path), drift_every=0.01, stalled_after=60.0)
    with running(L1Loop(settings, source, scorer, make_drift_check=FakeChecks(tilted))) as loop:
        source.show()
        _alignment_where(loop, lambda fit: fit == tilted)
        _served(loop, source.show())
    s1, s2 = scorer.sensors[-1]
    assert (s1.id, s1.x, s1.y) == ("s1", pytest.approx(146.5517), pytest.approx(99.1379))
    assert (s2.id, s2.x, s2.y) == ("s2", pytest.approx(153.8462), pytest.approx(98.2906))
    assert (s1.heading, s2.heading) == (pytest.approx(-0.1156433), pytest.approx(-0.1156433))


def test_a_sensor_whose_patch_the_alignment_moves_past_the_frame_edge_is_outside_the_frame(
    tmp_path: Path,
) -> None:
    # A patch reaches 49.5 pixels each way along the track. s1 goes to x = 265, its patch to
    # 314.5, and s2 to 275, its patch to 324.5, past the frame's 320.
    source = FakeSource()
    checks = FakeChecks(aligned(dx=105))
    with running(_loop(_archive(tmp_path), source, checks)) as loop:
        source.show()
        _alignment_where(loop, lambda fit: fit == aligned(dx=105))
        result = _served(loop, source.show())
    assert result.l1 == {
        "s1": L1Entry("occupied", confidence=0.9),
        "s2": L1Entry("unknown", reason="outside the frame"),
    }
    assert "s2" not in result.scores
    assert "s2" not in result.patches


# A quarter turn: x' = 280 - y and y' = x - 40. It leaves s1 at (160, 120), and puts s2 at
# (160, 130).
TURNED = Alignment((0.0, -1.0, 280.0, 1.0, 0.0, -40.0, 0.0, 0.0, 1.0), 0.0, 10.0, (WIDTH, HEIGHT))


def _l0_after_alignment(loop: L1Loop, source: FakeSource, alignment: Alignment) -> L1Result:
    """The result of a frame shown once ``alignment`` is in, with that frame's L0."""
    _alignment_where(loop, lambda fit: fit == alignment)
    frame = source.show()
    return _result_where(
        loop, lambda r: r.frame == frame and r.l0 is not None and r.l0.frame == frame
    )


def test_l0_is_in_reference_pixels_and_the_detector_judges_there(tmp_path: Path) -> None:
    # Across the track in the frame at (160, 140): along it at (180, 120) in the reference. The
    # box covers s2 only, there. Unmapped, or mapped with its angle kept, it covers s1.
    found = detection(160, 140, length=10, angle=0.0)
    source = FakeSource()
    settings = L1Settings(
        _archive(tmp_path),
        drift_every=0.01,
        stalled_after=60.0,
        detect_every=0.01,
        combine_l0=True,
    )
    loop = L1Loop(
        settings,
        source,
        FakeScorer({"s1": 0.1, "s2": 0.1}),
        make_drift_check=FakeChecks(TURNED),
        detector=FakeDetector([found]),
    )
    with running(loop):
        source.show()
        result = _l0_after_alignment(loop, source, TURNED)
    assert result.l0 is not None
    (mapped,) = result.l0.detections
    assert (mapped.x, mapped.y) == (pytest.approx(180), pytest.approx(120))
    assert mapped.angle == pytest.approx(-np.pi / 2)
    assert (mapped.length, mapped.width, mapped.confidence) == (10, 30, 0.8)
    assert result.l1 == {"s1": L1Entry("clear"), "s2": L1Entry("occupied", confidence=0.8)}


def test_an_exclusion_zone_moves_with_the_camera(tmp_path: Path) -> None:
    # The zone spans x 100 to 140 in the reference, and 130 to 170 in a frame moved 30 pixels
    # right. A car found at x = 150 there is in it; one found at x = 120 is not.
    corners = [(100, 100), (140, 100), (140, 140), (100, 140)]
    zone = {"points": [{"x": x, "y": y} for x, y in corners]}
    archive = write_archive(tmp_path / "archive", {"s1": (160.0, 120.0)}, exclusion_zones=[zone])
    (archive / "first.png").write_bytes(picture())
    source = FakeSource()
    settings = L1Settings(archive, drift_every=0.01, stalled_after=60.0, detect_every=0.01)
    loop = L1Loop(
        settings,
        source,
        FakeScorer({"s1": 0.1}),
        make_drift_check=FakeChecks(aligned(dx=30)),
        detector=FakeDetector([detection(150, 120), detection(120, 120)]),
    )
    with running(loop):
        source.show()
        result = _l0_after_alignment(loop, source, aligned(dx=30))
    assert result.l0 is not None
    assert [(d.x, d.y) for d in result.l0.detections] == [(pytest.approx(90), pytest.approx(120))]


def test_the_dpt_stays_the_reference_images_through_an_alignment_that_scales(
    tmp_path: Path,
) -> None:
    larger = Alignment((1.5, 0.0, 0.0, 0.0, 1.5, 0.0, 0.0, 0.0, 1.0), 0.0, 100.0, (WIDTH, HEIGHT))
    source = FakeSource()
    scorer = FakeScorer(SCORES)
    detector = FakeDetector()
    settings = L1Settings(
        _archive(tmp_path), drift_every=0.01, stalled_after=60.0, detect_every=0.01
    )
    loop = L1Loop(settings, source, scorer, make_drift_check=FakeChecks(larger), detector=detector)
    with running(loop):
        source.show()
        _l0_after_alignment(loop, source, larger)
    assert scorer.sensors[-1][0].x == pytest.approx(240)
    dpt: Any = pytest.approx(16.494, abs=1e-3)
    assert (scorer.dpts[-1], detector.dpts[-1]) == (dpt, dpt)


@pytest.mark.parametrize(
    ("settings", "fit", "drift"),
    [
        ({"drift_tolerance_g": None}, aligned(dx=30), None),
        ({}, RuntimeError("the check failed"), DriftUnmeasured("check failed")),
        ({"reference": "absent.png"}, aligned(dx=30), DriftUnmeasured("no reference image")),
    ],
    ids=["check off", "unmeasured", "nothing to measure against"],
)
def test_with_no_alignment_frames_are_used_as_if_the_camera_had_not_moved(
    tmp_path: Path,
    settings: dict[str, Any],
    fit: Alignment | Exception,
    drift: DriftUnmeasured | None,
) -> None:
    reference = settings.pop("reference", "first.png")
    source = FakeSource()
    scorer = FakeScorer(SCORES)
    detector = FakeDetector([detection(160, 120)])
    l1 = L1Settings(
        _archive(tmp_path, reference=reference),
        drift_every=0.01,
        stalled_after=60.0,
        detect_every=0.01,
        **settings,
    )
    loop = L1Loop(l1, source, scorer, make_drift_check=FakeChecks(fit), detector=detector)
    with running(loop):
        source.show()
        _result_where(loop, lambda r: r.drift == drift)
        frame = source.show()
        result = _result_where(
            loop, lambda r: r.frame == frame and r.l0 is not None and r.l0.frame == frame
        )
    assert [(s.x, s.y) for s in scorer.sensors[-1]] == list(SENSORS.values())
    assert result.l0 is not None and result.l0.detections == (detection(160, 120),)


def test_the_detector_says_nothing_of_a_sensor_the_alignment_puts_outside_the_frame(
    tmp_path: Path,
) -> None:
    # "far" has no track. Moved 30 pixels right it is at x = 330, past the frame's 320, where a
    # car is found.
    archive = write_archive(
        tmp_path / "archive",
        {"s1": (160.0, 120.0), "far": (300.0, 20.0)},
    )
    (archive / "first.png").write_bytes(picture())
    source = FakeSource()
    settings = L1Settings(
        archive, drift_every=0.01, stalled_after=60.0, detect_every=0.01, combine_l0=True
    )
    loop = L1Loop(
        settings,
        source,
        FakeScorer({"s1": 0.1}),
        make_drift_check=FakeChecks(aligned(dx=30)),
        detector=FakeDetector([detection(330, 20)]),
    )
    with running(loop):
        source.show()
        result = _l0_after_alignment(loop, source, aligned(dx=30))
    assert result.l1 == {"s1": L1Entry("clear"), "far": L1Entry("unknown", reason="no track")}


def test_a_result_keeps_the_alignment_its_frame_was_scored_through(tmp_path: Path) -> None:
    # "far" has no track. The frame is scored with the camera still, and a car is found at "far".
    # A fit that then moves "far" 30 pixels right, out of the frame, leaves that result as it was.
    archive = write_archive(
        tmp_path / "archive",
        {"s1": (160.0, 120.0), "far": (300.0, 20.0)},
    )
    (archive / "first.png").write_bytes(picture())
    source = FakeSource()
    checks = FakeChecks(aligned())
    settings = L1Settings(
        archive, drift_every=0.01, stalled_after=60.0, detect_every=0.01, combine_l0=True
    )
    loop = L1Loop(
        settings,
        source,
        FakeScorer({"s1": 0.1}),
        make_drift_check=checks,
        detector=FakeDetector([detection(300, 20)]),
    )
    scored = {"s1": L1Entry("clear"), "far": L1Entry("occupied", confidence=0.8)}
    with running(loop):
        source.show()
        result = _l0_after_alignment(loop, source, aligned())
        checks.fit = aligned(dx=30)
        _alignment_where(loop, lambda fit: fit == aligned(dx=30))
        later = loop.latest()
    assert result.l1 == scored
    assert (later.frame, later.l1) == (result.frame, scored)


def test_models_and_sampling_keep_running_while_refused(tmp_path: Path) -> None:
    source = FakeSource()
    checks = FakeChecks(PAST)
    scorer = FakeScorer(SCORES)
    settings = L1Settings(_archive(tmp_path), drift_every=0.01)
    with running(L1Loop(settings, source, scorer, make_drift_check=checks)) as loop:
        source.show()
        _l1_is(loop, REFUSED)
        calls, reads = scorer.calls, checks.reads
        frame = source.show()
        assert _served(loop, frame).scores == SCORES
        assert scorer.calls > calls
        wait_for(lambda: checks.reads > reads)


@pytest.mark.parametrize("refusing", [PAST, TOO_FEW], ids=["past the tolerance", "failed fit"])
def test_a_subscriber_hears_the_refusal_and_its_end(
    tmp_path: Path, refusing: Alignment | FailedFit
) -> None:
    source = FakeSource()
    checks = FakeChecks()
    with running(_loop(_archive(tmp_path), source, checks)) as loop:
        source.show()
        _l1_is(loop, REPORTING)
        subscription = loop.subscribe()
        checks.fit = refusing
        heard = {subscription.get(5), subscription.get(5)}
        assert heard == {L1Change("s1", DRIFT), L1Change("s2", DRIFT)}
        checks.fit = aligned()
        heard = {subscription.get(5), subscription.get(5)}
        assert heard == {L1Change(id, entry) for id, entry in REPORTING.items()}
        subscription.close()


def test_an_error_exactly_at_the_tolerance_passes_and_one_past_it_refuses(
    tmp_path: Path,
) -> None:
    source = FakeSource()
    checks = FakeChecks()
    with running(_loop(_archive(tmp_path), source, checks)) as loop:
        source.show()
        _l1_is(loop, REPORTING)
        reading = _result_where(loop, lambda r: isinstance(r.drift, DriftReading)).drift
        assert isinstance(reading, DriftReading)
        assert reading.tolerance_px == TOLERANCE_PX

        at = reading.tolerance_px
        checks.fit = aligned(error_px=at)
        result = _result_where(loop, lambda r: r.drift == DriftReading(aligned(error_px=at), at))
        assert result.l1 == REPORTING
        assert result.drift is not None and not result.drift.past

        past = aligned(error_px=np.nextafter(at, np.inf).item())
        checks.fit = past
        assert _l1_is(loop, REFUSED).drift == DriftReading(past, at)


def test_the_tolerance_is_a_setting(tmp_path: Path) -> None:
    source = FakeSource()
    source.show()
    checks = FakeChecks(aligned(error_px=1.0))
    with running(_loop(_archive(tmp_path), source, checks, drift_tolerance_g=0.01)) as loop:
        refused = _l1_is(loop, REFUSED)
    tolerance: Any = pytest.approx(0.16494, abs=1e-3)
    assert refused.drift == DriftReading(aligned(error_px=1.0), tolerance)


def test_the_check_samples_the_newest_frame_at_the_interval(tmp_path: Path) -> None:
    source = FakeSource()
    checks = FakeChecks()
    with running(_loop(_archive(tmp_path), source, checks, drift_every=0.2)):
        source.show()
        wait_for(lambda: checks.reads == 1)
        time.sleep(0.05)
        assert checks.reads == 1
        wait_for(lambda: checks.reads >= 2)


def test_before_any_reading_l1_reports_and_drift_says_so(tmp_path: Path) -> None:
    source = FakeSource()
    with running(_loop(_archive(tmp_path), source, FakeChecks())) as loop:
        assert loop.latest().drift == DriftUnmeasured("no reading yet")
        frame = source.show()
        wait_for(lambda: loop.latest().drift != DriftUnmeasured("no reading yet"))
        assert _served(loop, frame).l1 == REPORTING


def test_with_no_reference_image_l1_reports_and_drift_says_why(tmp_path: Path) -> None:
    source = FakeSource()
    checks = FakeChecks(PAST)
    with running(_loop(_archive(tmp_path, reference="absent.png"), source, checks)) as loop:
        result = _served(loop, source.show())
    assert result.l1 == REPORTING
    assert result.drift == DriftUnmeasured("no reference image")
    assert checks.built == 0


def test_with_no_dpt_drift_says_why_and_never_refuses(tmp_path: Path) -> None:
    source = FakeSource()
    checks = FakeChecks(PAST)
    with running(_loop(_archive(tmp_path, calibration={}), source, checks)) as loop:
        result = _served(loop, source.show())
    assert result.drift == DriftUnmeasured("DPT unresolved")
    assert {entry.reason for entry in result.l1.values()} == {"DPT unresolved"}
    assert checks.reads == 0


def test_a_first_image_that_does_not_decode_is_a_failed_check(tmp_path: Path) -> None:
    source = FakeSource()
    archive = _archive(tmp_path)
    (archive / "first.png").write_bytes(b"not an image")
    with running(_loop(archive, source)) as loop:
        frame = source.show()
        wait_for(lambda: loop.latest().drift == DriftUnmeasured("check failed"))
        assert _served(loop, frame).l1 == REPORTING


def test_a_first_image_too_small_to_read_is_a_failed_check(tmp_path: Path) -> None:
    source = FakeSource()
    archive = _archive(tmp_path)
    (archive / "first.png").write_bytes(png(np.zeros((16, 64, 3), np.uint8)))
    with running(_loop(archive, source)) as loop:
        frame = source.show()
        wait_for(lambda: loop.latest().drift == DriftUnmeasured("check failed"))
        assert _served(loop, frame).l1 == REPORTING


def test_a_check_that_raises_ends_a_refusal_and_a_good_fit_is_taken_again(
    tmp_path: Path,
) -> None:
    source = FakeSource()
    checks = FakeChecks(PAST)
    with running(_loop(_archive(tmp_path), source, checks)) as loop:
        source.show()
        _l1_is(loop, REFUSED)
        checks.fit = RuntimeError("the check failed")
        assert _l1_is(loop, REPORTING).drift == DriftUnmeasured("check failed")
        checks.fit = PAST
        _l1_is(loop, REFUSED)


def test_a_frame_that_does_not_decode_is_a_failed_check(tmp_path: Path) -> None:
    source = FakeSource()
    with running(_loop(_archive(tmp_path), source, FakeChecks())) as loop:
        source.show(b"not an image")
        wait_for(lambda: loop.latest().drift == DriftUnmeasured("check failed"))


def test_turned_off_there_is_no_reading_and_no_refusal(tmp_path: Path) -> None:
    source = FakeSource()
    checks = FakeChecks(PAST)
    with running(_loop(_archive(tmp_path), source, checks, drift_tolerance_g=None)) as loop:
        result = _served(loop, source.show())
        loop.reload()
        time.sleep(0.05)
        assert loop.latest().l1 == REPORTING
    assert result.drift is None
    assert result.l1 == REPORTING
    assert (checks.built, checks.reads) == (0, 0)


def test_a_reload_measures_against_the_new_reference_image(tmp_path: Path) -> None:
    archive = _archive(tmp_path)
    source = FakeSource()
    source.show(picture())
    with running(_loop(archive, source)) as loop:
        assert _alignment_where(loop, lambda _: True).px == pytest.approx(0, abs=0.1)
        write_archive(archive, SENSORS, reference="second.png")
        loop.reload()
        moved = _alignment_where(loop, lambda fit: fit.px > 10)
        assert moved.homography[2] == pytest.approx(20, abs=0.5)


def test_the_check_measures_against_the_image_the_manifest_names(tmp_path: Path) -> None:
    # images/first.png comes before z.png in order of path, and is the camera's view now.
    archive = write_archive(tmp_path / "archive", SENSORS, reference="z.png")
    (archive / "images").mkdir()
    (archive / "images" / "first.png").write_bytes(picture())
    (archive / "z.png").write_bytes(picture(dx=20))
    source = FakeSource()
    source.show(picture())
    with running(_loop(archive, source)) as loop:
        moved = _alignment_where(loop, lambda _: True)
    assert moved.homography[2] == pytest.approx(20, abs=0.5)


@pytest.mark.parametrize("fit", [aligned(dx=5), PAST], ids=["alignment", "refusal"])
def test_a_reload_that_names_an_absent_reference_image_drops_the_fit_at_once(
    tmp_path: Path, fit: Alignment
) -> None:
    archive = _archive(tmp_path)
    source = FakeSource()
    checks = FakeChecks(fit)
    with running(_loop(archive, source, checks)) as loop:
        source.show()
        _alignment_where(loop, lambda found: found == fit)
        write_archive(archive, SENSORS, reference="absent.png")
        loop.reload()
        assert loop.latest().drift == DriftUnmeasured("no reference image")


@pytest.mark.parametrize("fit", [aligned(dx=5), PAST], ids=["alignment", "refusal"])
def test_a_fit_lasts_through_a_reload_until_the_next_reading(
    tmp_path: Path, fit: Alignment
) -> None:
    source = FakeSource()
    checks = FakeChecks(fit)
    with running(_loop(_archive(tmp_path), source, checks, drift_every=60)) as loop:
        source.show()
        before = _alignment_where(loop, lambda _: True)
        loop.reload()
        reading = loop.latest().drift
    assert before == fit
    assert reading == DriftReading(fit, TOLERANCE_PX)


def test_a_fit_kept_through_a_reload_takes_the_new_tolerance(tmp_path: Path) -> None:
    # The reload halves the DPT, and so the tolerance, to 2.06 pixels.
    archive = _archive(tmp_path)
    half_dpt = {
        "points": [
            {"px": {"x": 10, "y": 10}, "world": {"x": 0, "y": 0, "z": 0}},
            {"px": {"x": 60, "y": 10}, "world": {"x": 100, "y": 0, "z": 0}},
        ]
    }
    source = FakeSource()
    checks = FakeChecks(aligned(error_px=3.0))
    with running(_loop(archive, source, checks, drift_every=60)) as loop:
        source.show()
        _alignment_where(loop, lambda _: True)
        write_archive(archive, SENSORS, calibration=half_dpt)
        loop.reload()
        reading = loop.latest().drift
    tolerance: Any = pytest.approx(2.0617, abs=1e-3)
    assert reading == DriftReading(aligned(error_px=3.0), tolerance)
    assert reading is not None and reading.past


def test_a_reading_begun_before_a_reload_is_not_taken(tmp_path: Path) -> None:
    archive = _archive(tmp_path)
    source = FakeSource()
    checks = FakeChecks(PAST)
    checks.gate = threading.Event()
    with running(_loop(archive, source, checks)) as loop:
        source.show()
        assert checks.reading.wait(5)
        write_archive(archive, SENSORS, reference="absent.png")
        loop.reload()
        reads = checks.reads
        checks.gate.set()
        time.sleep(0.05)
        assert loop.latest().drift == DriftUnmeasured("no reference image")
        assert checks.reads == reads


def test_a_slow_check_does_not_delay_l1(tmp_path: Path) -> None:
    source = FakeSource()
    checks = FakeChecks()
    checks.gate = threading.Event()
    with running(_loop(_archive(tmp_path), source, checks)) as loop:
        source.show()
        assert checks.reading.wait(5)
        for _ in range(3):  # The check is still on its one reading.
            result = _served(loop, source.show())
            assert result.l1 == REPORTING
        assert checks.reads == 1
        checks.gate.set()
