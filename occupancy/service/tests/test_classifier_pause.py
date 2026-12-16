"""Pausing the classifier: it scores no frame, and the detector and the drift check go on."""

import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fake_l1 import (
    FakeChecks,
    FakeDetector,
    FakeScorer,
    FakeSource,
    picture,
    running,
    wait_for,
    write_archive,
)

from occupancy_service.l1 import L1Entry, L1Loop, L1Result, L1Settings

SENSORS = {"s1": (160.0, 120.0)}
OCCUPIED = {"s1": L1Entry("occupied", confidence=0.9)}
PAUSED = {"s1": L1Entry("unknown", reason="classifier paused")}
POWER_OFF = {"s1": L1Entry("unknown", reason="track power off")}
SETTLE = 0.1  # Seconds for a call already under way to finish.


def _loop(
    tmp_path: Path,
    source: FakeSource,
    scorer: FakeScorer,
    checks: FakeChecks | None = None,
    detector: FakeDetector | None = None,
    **settings: Any,
) -> L1Loop:
    folder = write_archive(tmp_path / "archive", SENSORS)
    (folder / "first.png").write_bytes(picture())
    settings = {"drift_every": 0.01, "detect_every": 0.01, "stalled_after": 60.0, **settings}
    return L1Loop(
        L1Settings(folder, **settings),
        source,
        scorer,
        make_drift_check=checks or FakeChecks(),
        detector=detector or FakeDetector(),
    )


def _where(loop: L1Loop, holds: Callable[[L1Result], bool]) -> L1Result:
    def found() -> L1Result | None:
        result = loop.latest()
        return result if holds(result) else None

    return wait_for(found)


def test_a_paused_classifier_scores_nothing_and_the_detector_and_drift_check_go_on(
    tmp_path: Path,
) -> None:
    source = FakeSource()
    source.show(picture())
    scorer, checks, detector = FakeScorer({"s1": 0.9}), FakeChecks(), FakeDetector()
    with running(_loop(tmp_path, source, scorer, checks, detector)) as loop:
        _where(loop, lambda r: r.l1 == OCCUPIED)

        loop.set_classifier_paused(True)
        result = loop.latest()
        assert result.l1 == PAUSED
        assert not result.scores
        time.sleep(SETTLE)
        calls, reads, runs = scorer.calls, checks.reads, detector.runs
        for _ in range(5):
            source.show(picture())
            time.sleep(0.02)

        assert scorer.calls == calls
        assert checks.reads > reads
        assert detector.runs > runs
        assert loop.latest().l1 == PAUSED
        assert loop.stats().classifier_paused


def test_after_a_pause_the_reason_stands_until_the_first_result(tmp_path: Path) -> None:
    source = FakeSource()
    source.show(picture())
    gate = threading.Event()
    gate.set()
    scorer = FakeScorer({"s1": 0.9}, gate)
    with running(_loop(tmp_path, source, scorer)) as loop:
        _where(loop, lambda r: r.l1 == OCCUPIED)
        loop.set_classifier_paused(True)
        time.sleep(SETTLE)
        gate.clear()
        calls = scorer.calls

        loop.set_classifier_paused(False)
        frame = source.show(picture())
        wait_for(lambda: scorer.calls > calls)
        assert loop.latest().l1 == PAUSED
        assert not loop.stats().classifier_paused

        gate.set()
        assert _where(loop, lambda r: r.frame == frame and bool(r.scores)).l1 == OCCUPIED


def test_a_result_scored_as_the_classifier_paused_is_dropped(tmp_path: Path) -> None:
    source = FakeSource()
    gate = threading.Event()
    scorer = FakeScorer({"s1": 0.9}, gate)
    with running(_loop(tmp_path, source, scorer)) as loop:
        source.show(picture())
        wait_for(lambda: scorer.calls)

        loop.set_classifier_paused(True)
        gate.set()
        time.sleep(SETTLE)

        result = loop.latest()
        assert result.l1 == PAUSED
        assert not result.scores


def test_track_power_and_a_paused_classifier_are_separate_flags(tmp_path: Path) -> None:
    source = FakeSource()
    source.show(picture())
    scorer = FakeScorer({"s1": 0.9})
    with running(_loop(tmp_path, source, scorer)) as loop:
        _where(loop, lambda r: r.l1 == OCCUPIED)
        loop.set_classifier_paused(True)
        loop.pause(True)
        assert loop.latest().l1 == POWER_OFF

        loop.pause(False)
        time.sleep(SETTLE)
        calls = scorer.calls
        source.show(picture())
        time.sleep(SETTLE)
        assert scorer.calls == calls
        assert loop.latest().l1 == PAUSED

        loop.pause(True)
        loop.set_classifier_paused(False)
        time.sleep(SETTLE)
        calls = scorer.calls
        source.show(picture())
        time.sleep(SETTLE)
        assert scorer.calls == calls
        assert loop.latest().l1 == POWER_OFF

        loop.pause(False)
        source.show(picture())
        _where(loop, lambda r: r.l1 == OCCUPIED)


def test_each_switch_starts_a_new_delays_period_and_the_state_in_use_changes_nothing(
    tmp_path: Path,
) -> None:
    source = FakeSource()
    source.show(picture())
    with running(_loop(tmp_path, source, FakeScorer({"s1": 0.9}))) as loop:
        _where(loop, lambda r: r.l1 == OCCUPIED)
        wait_for(lambda: loop.stats().delays)
        since = loop.stats().delays
        assert since is not None

        loop.set_classifier_paused(True)
        assert loop.stats().delays is None
        loop.set_classifier_paused(True)
        source.show(picture())
        time.sleep(SETTLE)
        assert loop.stats().delays is None

        loop.set_classifier_paused(False)
        source.show(picture())
        delays = wait_for(lambda: loop.stats().delays)
        assert delays.since > since.since
