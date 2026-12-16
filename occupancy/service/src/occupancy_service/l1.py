"""Turn the newest frame into L1: read the manifest, decode, cut, score, apply the threshold."""

import functools
import logging
import math
import os
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, Protocol

import classifier
import numpy as np
import numpy.typing as npt
import r49
from classifier.cut import Shape
from classifier.runtime import Engine

from occupancy_service import detector_model, engine_choice, models
from occupancy_service.capture import (
    CaptureStatus,
    Frame,
    FrameSource,
    Rate,
    decode,
    each_new_frame,
    jpeg_size,
)
from occupancy_service.delays import Delays, Period, ScoredResult
from occupancy_service.drift import (
    BLOCK_SIZE,
    MIN_BLOCKS,
    WORKING_WIDTH,
    Alignment,
    Check,
    DriftCheck,
    DriftMonitor,
    DriftReading,
    DriftUnmeasured,
    Gray,
    Point,
    point_and_angle_through,
)
from occupancy_service.engine_choice import Choice, ClassifierEngine
from occupancy_service.l0 import (
    L0,
    Detector,
    DetectorSays,
    L0Loop,
    L0Stats,
    L0View,
    car_width,
    detector_says,
    is_fresh,
)
from occupancy_service.l1_changes import L1Changes, L1Subscription
from occupancy_service.row import SENSOR_UNKNOWN, UNSCORED, Row, RowPoint, RowRefused, place

_log = logging.getLogger(__name__)

_WATCH_EVERY = 0.05  # Seconds between looks for a change that no new result brings.
_RATE_WINDOW = 2.0  # Seconds of results the rate and the times of ``L1Stats`` are taken over.
_JOIN_WAIT = 2.0  # Seconds stop() waits for a thread, which may be stuck in a scorer.

_NO_FRAMES = "no frames"
_SCORING_STALLED = "scoring stalled"
_WRONG_FRAME_SIZE = "wrong frame size"
_DPT_UNRESOLVED = "DPT unresolved"
_NO_TRACK = "no track"
_OUTSIDE_THE_FRAME = "outside the frame"
_NO_MODEL = "no model"
_DRIFT = "drift"
_POWER_OFF = "track power off"
_CLASSIFIER_PAUSED = "classifier paused"
# The classifier's reasons for ``unknown`` that the detector may answer. Every other one stands.
_DETECTOR_MAY_ANSWER = (_NO_TRACK, _NO_MODEL)


@dataclass(frozen=True)
class L1Settings:
    """``archive`` is what ``r49.load`` takes as a path, and None or a path with nothing at it is
    no archive. A sensor farther than ``no_track_limit_g`` gauges from every track is
    ``unknown``. ``model`` is the classifier's ONNX file, by default where the image holds it
    (``models.CLASSIFIER``). ``engine`` and ``device`` are as
    ``classifier.Classifier`` takes them, or ``auto``, as ``engine_choice`` picks them.
    Scoring has stalled after ``stalled_after`` seconds with the camera fine and no new result.
    The drift check fits an alignment every ``drift_every`` seconds. Every sensor is ``unknown``
    while the fit fails or its alignment error is past ``drift_tolerance_g`` gauges, and None
    turns the check off. The fit needs ``drift_min_blocks`` usable blocks of
    ``drift_block_size`` pixels, in images ``drift_working_width`` pixels wide.

    With ``detector_model`` set, the detector loads from that path (the command line sets
    ``models.DETECTOR`` when the image holds a file there), runs on ``detector_engine``
    and ``detector_device`` (None for no device, ``auto`` for ``engine_choice``'s) with at most
    ``detector_threads`` threads, and waits ``detect_every`` seconds after each run.
    ``detector_model`` None, the default, imports no detector. With ``combine_l0``, a result is
    combined with the newest L0 no older than ``l0_limit`` seconds, and a box is ``margin_g``
    gauges longer than its detection at both ends. Without it, L1 is the classifier's alone.
    """

    archive: str | os.PathLike[str] | None
    no_track_limit_g: float = 0.3
    engine: ClassifierEngine = "auto"
    device: str = "auto"
    model: Path = field(default_factory=lambda: models.CLASSIFIER)
    stalled_after: float = 1.0
    drift_every: float = 3.0
    drift_tolerance_g: float | None = 0.25
    drift_min_blocks: int = MIN_BLOCKS
    drift_block_size: int = BLOCK_SIZE
    drift_working_width: int = WORKING_WIDTH
    detector_model: Path | None = None
    detector_engine: str = "auto"
    detector_device: str | None = "auto"
    detector_threads: int = 2
    detect_every: float = 10.0
    combine_l0: bool = False
    l0_limit: float = 5.0
    margin_g: float = 2.0


@dataclass(frozen=True)
class L1Entry:
    """One sensor's L1. Only ``occupied`` has a ``confidence``; only ``unknown`` a ``reason``."""

    state: Literal["occupied", "clear", "unknown"]
    confidence: float | None = None
    reason: str | None = None


@dataclass(frozen=True)
class L1Result:
    """Everything from one frame, with its L1 entries from one manifest.

    ``frame`` is None with no frame to serve, and then ``scores`` and ``patches`` are empty. While
    every sensor reads ``track power off`` or ``classifier paused``, ``frame`` is not scored: the
    camera's newest while scoring is stopped, and the last of those from a resume until the first
    result. ``unscored`` is then True, and ``scores`` and ``patches`` are empty too. A sensor with
    no score or no patch has no entry in them. A patch is height × width × RGB, 8 bits.
    ``wrong_frame_size`` says ``frame`` is not at ``camera.resolution``. ``drift`` is the newest
    reading, from a frame of its own, and None with the check turned off. ``l0`` is the newest L0,
    however old, from a frame of its own, and None with none. ``block_lengths`` is the length in mm
    of each block the manifest lists that has one, by block name.
    """

    frame: Frame | None
    l1: Mapping[str, L1Entry]
    scores: Mapping[str, float]
    threshold: float | None
    patches: Mapping[str, npt.NDArray[np.uint8]]
    archive_id: str
    wrong_frame_size: bool = False
    drift: DriftReading | DriftUnmeasured | None = None
    l0: L0 | None = None
    unscored: bool = False
    block_lengths: Mapping[str, int] = field(default_factory=dict[str, int])


@dataclass(frozen=True)
class DetectorState:
    """Whether the detector loaded: ``ok``, with the ``engine`` and ``device`` it runs on, its
    ``model``'s file name, its target DPT, ``dpt``, the seconds it waits after each run,
    ``every_s``, and whether it is ``paused``; or ``failed`` with a ``reason``. ``model`` is None
    where the settings name no model."""

    state: Literal["ok", "failed"]
    reason: str | None = None
    engine: str | None = None
    device: str | None = None
    model: str | None = None
    dpt: float | None = None
    every_s: float | None = None
    paused: bool = False


@dataclass(frozen=True)
class L1Stats:
    """The results of the last 2 s: their mean stage times in milliseconds, the service delays of
    those that were scored, the sensors scored on the newest of those, and their rate; with the
    camera and the count of L1 changes per sensor.

    A result's wait starts when the first frame after the one scored before it reached the
    service: its own frame unless the loop skipped some or did not score them. The first result
    after start, after a pause, after the camera comes back or after ``reset_delays`` waits from
    its own frame.
    ``capture_ms`` runs from the start of the wait to the loop taking the frame, and the service
    delay from there to its L1 being ready to send, so the four stage times add up to the
    service delay less the time from the end of classify until the L1 is ready to send.
    ``service_ms`` holds one per scored result, oldest first, and ``service_frames`` the
    ``Frame.id`` of each. A result is scored when the scorer ran on its frame. A stage time is
    None with no result in the window, and ``cut_ms``, ``classify_ms`` and ``sensors`` also when
    no result in it was scored. A sensor outside the frame is not scored. ``l0`` holds the
    detector's, and ``detector`` whether it loaded. Both are None with no detector.
    ``classifier`` is where the model the settings name runs, None until it loads,
    ``classifier_paused`` whether the classifier is paused, and
    ``classifier_dpt`` the target DPT of the scorer's patch shape, None with no scorer. ``delays``
    holds the service delays of the period, None before its first scored result.
    """

    capture_ms: float | None
    decode_ms: float | None
    cut_ms: float | None
    classify_ms: float | None
    rate_fps: float
    camera: CaptureStatus
    changes: Mapping[str, int]
    sensors: int | None = None
    service_ms: tuple[float, ...] = ()
    service_frames: tuple[int, ...] = ()
    l0: L0Stats | None = None
    detector: DetectorState | None = None
    classifier: Choice | None = None
    classifier_dpt: float | None = None
    delays: Delays | None = None
    classifier_paused: bool = False


@dataclass(frozen=True)
class Scoring:
    """What a scorer gives for one frame, and the milliseconds the two stages of that took."""

    results: Mapping[str, classifier.Result]
    cut_ms: float
    classify_ms: float


class Scorer(Protocol):
    """Cuts and scores one frame's sensors, each a patch of ``shape``. The loop gives it only
    sensors whose patch lies inside the frame."""

    @property
    def threshold(self) -> float: ...

    @property
    def shape(self) -> Shape: ...

    def score(
        self, frame: npt.NDArray[np.uint8], sensors: Sequence[classifier.Sensor], dpt: float
    ) -> Scoring: ...


class CaptureSource(FrameSource, Protocol):
    """Where frames come from, with the camera's state: a ``Capture``, or a test's fake."""

    def status(self) -> CaptureStatus: ...

    def arrival_after(self, frame_id: int) -> datetime | None:
        """When the first frame after ``frame_id`` reached the service. None with none kept."""
        ...


class _ClassifierScorer:
    """``classifier.Classifier``, timing the cut and the model apart."""

    def __init__(self, model: Path, engine: Engine, device: str) -> None:
        self._classifier = classifier.Classifier(model, engine, device)
        self._classify_ms = 0.0
        # score() is one call with no public way to time its two stages, so this wraps the model
        # call inside it. It, and the patch shape read below, are why rails49-classifier is pinned.
        run = self._classifier._run

        def timed_run(patches: npt.NDArray[np.floating]) -> object:
            start = time.perf_counter()
            scores = run(patches)
            self._classify_ms = (time.perf_counter() - start) * 1000
            return scores

        self._classifier._run = timed_run

    @property
    def threshold(self) -> float:
        return self._classifier.threshold

    @property
    def shape(self) -> Shape:
        return self._classifier._shape

    def score(
        self, frame: npt.NDArray[np.uint8], sensors: Sequence[classifier.Sensor], dpt: float
    ) -> Scoring:
        self._classify_ms = 0.0
        start = time.perf_counter()
        results = self._classifier.score(frame, sensors, dpt)
        total_ms = (time.perf_counter() - start) * 1000
        return Scoring(results, total_ms - self._classify_ms, self._classify_ms)


@dataclass(frozen=True)
class _Geometry:
    """What one manifest says about scoring. ``unknown`` holds each sensor that is ``unknown``
    whatever the frame shows, with its reason, and ``to_score`` the others. With no archive there
    are no sensors, and ``size`` is None: a frame of any size is served."""

    sensor_ids: tuple[str, ...]
    positions: Mapping[str, tuple[float, float]]
    archive_id: str
    size: tuple[int, int] | None
    dpt: float | None
    to_score: tuple[classifier.Sensor, ...]
    unknown: Mapping[str, str]
    zones: tuple[r49.ExclusionZone, ...] = ()
    block_lengths: Mapping[str, int] = field(default_factory=dict[str, int])


def _no_geometry() -> _Geometry:
    return _Geometry((), {}, "", None, None, (), {})


def _block_lengths(archive: r49.R49Archive) -> dict[str, int]:
    """The length of each listed block that has one, by name."""
    at = {sensor.id: sensor for sensor in archive.sensors}
    lengths: dict[str, int] = {}
    for block in archive.blocks:
        length = r49.block_length(archive.manifest, at[f"{block.name}.A"], at[f"{block.name}.B"])
        if isinstance(length, int):
            lengths[block.name] = length
    return lengths


def _geometry_of(archive: r49.R49Archive, no_track_limit_g: float, has_model: bool) -> _Geometry:
    manifest, sensors = archive.manifest, archive.sensors
    resolution = manifest.camera.resolution
    dpt = r49.calibration_fit(manifest).dpt
    to_score: list[classifier.Sensor] = []
    unknown: dict[str, str] = {}
    for sensor in sensors:
        if not has_model:
            unknown[sensor.id] = _NO_MODEL
        elif dpt is None:
            unknown[sensor.id] = _DPT_UNRESOLVED
        else:
            at = r49.Point(x=sensor.x, y=sensor.y)
            nearest = r49.nearest_on_track(manifest.layout.tracks, at)
            if nearest is None or nearest.distance > no_track_limit_g * dpt:
                unknown[sensor.id] = _NO_TRACK
            else:
                to_score.append(classifier.Sensor(sensor.id, sensor.x, sensor.y, nearest.heading))
    return _Geometry(
        sensor_ids=tuple(sensor.id for sensor in sensors),
        positions={sensor.id: (sensor.x, sensor.y) for sensor in sensors},
        archive_id=manifest.id,
        size=(resolution.width, resolution.height),
        dpt=dpt,
        to_score=tuple(to_score),
        unknown=unknown,
        zones=tuple(manifest.layout.exclusion_zones),
        block_lengths=_block_lengths(archive),
    )


@dataclass(frozen=True)
class _Scored:
    """The result of one frame, as the scoring thread leaves it."""

    frame: Frame
    geometry: _Geometry
    l1: Mapping[str, L1Entry]
    capture_ms: float
    decode_ms: float
    cut_ms: float | None = None
    classify_ms: float | None = None
    sensors: int = 0  # The sensors given to the scorer.
    scores: Mapping[str, float] = field(default_factory=dict)
    patches: Mapping[str, npt.NDArray[np.uint8]] = field(default_factory=dict)
    wrong_frame_size: bool = False
    homography: tuple[float, ...] | None = None


@dataclass(frozen=True)
class _Timed:
    """What the window keeps of one result: its frame's id, its stage times and its service delay,
    in milliseconds, and the sensors given to the scorer. ``cut_ms`` and ``classify_ms`` are None
    when the scorer did not run."""

    frame_id: int
    capture_ms: float
    decode_ms: float
    cut_ms: float | None
    classify_ms: float | None
    sensors: int
    service_ms: float


def _ms_between(start: datetime, end: datetime) -> float:
    return max((end - start).total_seconds() * 1000, 0.0)


def _mean(values: Sequence[float | None]) -> float | None:
    """The mean of the values that are not None, None with none."""
    known = [value for value in values if value is not None]
    return sum(known) / len(known) if known else None


def _stand_in(detector: Detector, engine: str, device: str | None) -> Detector:
    return detector


def combine(entry: L1Entry, detector: DetectorSays | None) -> L1Entry:
    """One sensor's L1 from the classifier's ``entry`` and what the detector says, None with no
    fresh L0 or with the sensor outside the frame. The README's table states the rules."""
    if entry.state == "unknown" and entry.reason not in _DETECTOR_MAY_ANSWER:
        return entry
    if detector is not None and detector.occupied:
        return L1Entry(
            "occupied", confidence=max(entry.confidence or 0.0, detector.confidence or 0.0)
        )
    if entry.state != "unknown":
        return entry
    return L1Entry("clear") if detector is not None else entry


def _homography(drift: DriftReading | DriftUnmeasured | None) -> tuple[float, ...] | None:
    """The newest alignment's homography, None with no alignment."""
    if isinstance(drift, DriftReading) and isinstance(drift.fit, Alignment):
        return drift.fit.homography
    return None


def _moved(
    sensors: Sequence[classifier.Sensor], homography: tuple[float, ...] | None
) -> Sequence[classifier.Sensor]:
    """``sensors`` where ``homography`` puts them in the frame, unmoved with none."""
    if homography is None:
        return sensors
    return [
        classifier.Sensor(s.id, *point_and_angle_through(homography, s.x, s.y, s.heading))
        for s in sensors
    ]


def load_scorer(settings: L1Settings) -> tuple[Scorer, Choice]:
    """The model ``settings`` names, on the engine and device they give or ``engine_choice``
    picks, and where it runs. Raises what the model or the engine raises."""
    return engine_choice.choose_classifier(
        settings.engine,
        settings.device,
        engine_choice.openvino_devices,
        lambda engine, device: _ClassifierScorer(settings.model, engine, device),
    )


def patch_inside(
    sensor: classifier.Sensor, shape: Shape, dpt: float, size: tuple[int, int]
) -> bool:
    """Whether the patch ``shape`` at ``dpt``, centred on ``sensor`` along its heading, lies wholly
    inside a frame of ``size``."""
    along, across = shape.along_g / 2 * dpt, shape.across_g / 2 * dpt
    cos, sin = math.cos(sensor.heading), math.sin(sensor.heading)
    for a in (-along, along):
        for c in (-across, across):
            x, y = sensor.x + a * cos - c * sin, sensor.y + a * sin + c * cos
            if not (0 <= x <= size[0] and 0 <= y <= size[1]):
                return False
    return True


def _entry(p_occupied: float | None, threshold: float) -> L1Entry:
    if p_occupied is None:
        return L1Entry("unknown", reason=_OUTSIDE_THE_FRAME)
    if p_occupied >= threshold:
        return L1Entry("occupied", confidence=p_occupied)
    return L1Entry("clear")


def _opened(
    archive: str | os.PathLike[str] | None,
) -> tuple[str | os.PathLike[str] | None, r49.R49Archive | None]:
    """The path and the archive at it, both None with no archive. Raises what ``r49.load`` raises
    but for a path with nothing at it."""
    if archive is None:
        return None, None
    try:
        return archive, r49.load(archive)
    except FileNotFoundError:
        return None, None


class _Unpaused:
    """The frames of ``source``, and none while ``paused()``."""

    def __init__(self, source: FrameSource, paused: Callable[[], bool]) -> None:
        self._source = source
        self._paused = paused

    def latest(self) -> Frame | None:
        return None if self._paused() else self._source.latest()


class L1Loop:
    """Scores the newest frame on its own thread, skipping one already scored.

    A read works from the clock when it is called, and a second thread looks as often for the
    changes that no new result brings, so a scorer that hangs cannot hold up ``scoring stalled``
    or ``no frames``. The loop's lock is not held while a frame is scored: a lock of the scorer's
    own keeps it to one frame at a time, the loop's or a row's.

    While ``pause(True)`` stands, the scorer, the detector and the drift check get no frame. While
    ``set_classifier_paused(True)`` stands, the scorer gets none, and the detector and the drift
    check keep theirs. The two are separate: scoring runs only when neither is set. Until the first
    result after either, a read serves the camera's newest frame unscored.
    """

    def __init__(
        self,
        settings: L1Settings,
        source: CaptureSource,
        scorer: Scorer | None = None,
        make_drift_check: Callable[[Gray, Sequence[Point]], Check] | None = None,
        detector: Detector | None = None,
        camera: Callable[[r49.Resolution | None], None] | None = None,
    ) -> None:
        """Reads the manifest, and raises what ``r49.load`` raises when it cannot be read, but for
        a path with nothing at it, which is no archive. The model the settings name loads in
        ``start()``. ``camera`` is given the ``camera.resolution`` of each archive opened, here
        and in ``open``, and None for no archive.

        ``scorer`` stands in for the model the settings name, and ``make_drift_check`` for the
        drift check the settings describe. ``detector`` stands in for the detector model the
        settings name, and is reported as running where the settings would run that model.
        """
        self._settings = settings
        self._source = source
        self._scorer = scorer
        self._model_to_load = scorer is None
        self._detector = detector
        self._camera = camera
        self._detector_state: DetectorState | None = None
        self._classifier_choice: Choice | None = None
        self._l0_loop: L0Loop | None = None
        self._lock = threading.Lock()
        self._opening = threading.Lock()  # Held from reading an archive's path to using it.
        self._scoring = threading.Lock()  # Held around each call of the scorer.
        self._paused = False
        # From a pause until the first result after it, L1 reads ``track power off``.
        self._power_off_shown = False
        self._classifier_paused = False
        # From a classifier pause until the first result after it, L1 reads ``classifier paused``.
        self._classifier_shown = False
        # The newest frame served while nothing is scored.
        self._unscored: Frame | None = None
        self._frames = _Unpaused(source, lambda: self._paused)
        self._scoring_frames = _Unpaused(source, lambda: self._paused or self._classifier_paused)
        self._drift = (
            None
            if settings.drift_tolerance_g is None
            else DriftMonitor(
                settings.drift_every,
                settings.drift_tolerance_g,
                self._frames.latest,
                make_drift_check
                or functools.partial(
                    DriftCheck,
                    working_width=settings.drift_working_width,
                    block_size=settings.drift_block_size,
                    min_blocks=settings.drift_min_blocks,
                ),
            )
        )
        self._archive_path, archive = _opened(settings.archive)
        self._archive = archive
        self._geometry = self._geometry_from(archive)
        if self._drift is not None:
            self._drift.use(archive, self._geometry.dpt)
        self._tell_camera(archive)
        self._scored: _Scored | None = None
        self._scored_at = 0.0
        # The id of the frame the scorer ran on last, or the one in hand. None at start, after a
        # pause, after a loss and after a reset.
        self._taken: int | None = None
        self._camera_ok_since: float | None = None
        # The times of each result of the last 2 s, and when it was ready, oldest first. It
        # outlasts ``_scored`` when the camera is lost.
        self._window: deque[tuple[float, _Timed]] = deque()
        self._period = Period(datetime.now(UTC))
        self._results = Rate(_RATE_WINDOW)
        self._changes = L1Changes()
        self._stopping = threading.Event()
        self._threads: list[threading.Thread] = []
        with self._lock:
            self._advance()

    def start(self) -> None:
        if self._model_to_load:
            scorer = self._load_scorer()
            with self._lock:
                self._scorer = scorer
                self._model_to_load = False
                if scorer is None and self._archive is not None:
                    self._geometry = self._geometry_of(self._archive)
                    self._advance()
        self._start_detector()
        self._stopping.clear()
        self._threads = [
            threading.Thread(
                target=each_new_frame,
                args=(self._scoring_frames, self._stopping, self._handle, 0.0),
                name="l1",
                daemon=True,
            ),
            threading.Thread(target=self._watch, name="l1-watch", daemon=True),
        ]
        for thread in self._threads:
            thread.start()
        if self._drift is not None:
            self._drift.start()

    def stop(self) -> None:
        self._stopping.set()
        if self._drift is not None:
            self._drift.stop()
        if self._l0_loop is not None:
            self._l0_loop.stop()
            self._l0_loop = None
        for thread in self._threads:
            thread.join(_JOIN_WAIT)
        self._threads = []

    def latest(self) -> L1Result:
        """The newest result, with the state of the camera and of scoring at this moment."""
        with self._lock:
            return self._advance()

    def subscribe(self) -> L1Subscription:
        """Every L1 change from now on. The subscription's ``state`` leaves no gap before them."""
        with self._lock:
            self._advance()
            return self._changes.subscribe()

    def pause(self, paused: bool) -> None:
        """``True`` stops scoring, detection and the drift check from the next frame, and drops
        the result in hand. ``False`` starts them again, with ``scoring stalled`` counted from
        then. From a pause until the first result after it, a sensor is ``unknown`` with the
        reason ``track power off``, where the README's table names none before it."""
        with self._lock:
            if paused == self._paused:
                return
            self._paused = paused
            if paused:
                self._scored, self._power_off_shown, self._taken = None, True, None
            else:
                self._scored_at = time.monotonic()
                # A reason that no result will clear while the other pause holds.
                self._power_off_shown &= not self._classifier_paused
            self._advance()

    def set_classifier_paused(self, paused: bool) -> None:
        """Pause the classifier or set it running again. A pause scores no frame from the next
        one and drops the result in hand; the detector and the drift check go on. Resuming counts
        ``scoring stalled`` from then. From a pause until the first result after it, a sensor is
        ``unknown`` with the reason ``classifier paused``. Each switch starts a new period of
        service delays as ``reset_delays`` does; the state in use sent again changes nothing."""
        with self._lock:
            if paused == self._classifier_paused:
                return
            self._classifier_paused = paused
            if paused:
                self._scored, self._classifier_shown, self._taken = None, True, None
            else:
                self._scored_at = time.monotonic()
                self._classifier_shown &= not self._paused
            self._advance()
        self.reset_delays()

    def reset_delays(self) -> None:
        """Start a new period of service delays. The first result after it waits from its own
        frame."""
        with self._lock:
            self._period, self._taken = Period(datetime.now(UTC)), None

    def detect_every(self, seconds: float) -> bool:
        """Make the detector wait ``seconds`` after each run, the wait in progress included, and
        start a new period of service delays as ``reset_delays`` does. False, with nothing
        changed, when no detector runs."""
        with self._lock:
            if self._l0_loop is None or self._detector_state is None:
                return False
            self._l0_loop.set_every(seconds)
            self._detector_state = replace(self._detector_state, every_s=seconds)
        self.reset_delays()
        return True

    def set_detector_paused(self, paused: bool) -> bool:
        """Pause the detector or set it running again. A pause starts no run and drops L0 at once,
        a run in progress included. A run after it takes the newest frame at once. Each switch
        starts a new period of service delays as ``reset_delays`` does; the state in use sent again
        changes nothing. False, with nothing changed, when no detector runs."""
        with self._lock:
            if self._l0_loop is None or self._detector_state is None:
                return False
            if paused == self._detector_state.paused:
                return True
            self._l0_loop.set_paused(paused)
            self._detector_state = replace(self._detector_state, paused=paused)
            self._advance()
        self.reset_delays()
        return True

    @property
    def archive(self) -> str | os.PathLike[str] | None:
        """The path of the archive in use. None with no archive."""
        with self._lock:
            return self._archive_path

    def reload(self) -> None:
        """Read the archive again, for the next frame to use, and rebuild the drift check. The
        frame in progress finishes under the old one. When this raises, as ``r49.load`` does,
        nothing has changed."""
        with self._opening:
            self._open(self.archive)

    def open(self, archive: str | os.PathLike[str] | None) -> None:
        """Use the archive at this path from the next frame on, as ``reload`` does. None, or a
        path with nothing at it, is no archive. When this raises, nothing has changed."""
        with self._opening:
            self._open(archive)

    def _open(self, archive: str | os.PathLike[str] | None) -> None:
        path, opened = _opened(archive)
        geometry = self._geometry_from(opened)
        with self._lock:
            self._archive_path = path
            self._archive = opened
            self._geometry = geometry
            if self._l0_loop is not None:
                self._l0_loop.clear()
            if self._drift is not None:
                self._drift.use(opened, geometry.dpt)
            self._advance()
        self._tell_camera(opened)

    def _tell_camera(self, archive: r49.R49Archive | None) -> None:
        if self._camera is not None:
            self._camera(None if archive is None else archive.manifest.camera.resolution)

    @property
    def resolution(self) -> tuple[int, int] | None:
        """The archive's ``camera.resolution`` as width and height. None with no archive."""
        with self._lock:
            return self._geometry.size

    def fit(self, frame: Gray) -> DriftReading | None:
        """A fit of ``frame`` against the archive's reference image, of its own: the drift check's
        newest reading stays as it is. None with nothing to measure against, the check turned off
        among them."""
        return None if self._drift is None else self._drift.fit(frame)

    def row(self, sensor: str, away_from: str, step_mm: float, length_mm: float) -> Row:
        """The points ``place`` gives, scored on the newest frame the source gives, under the
        manifest and alignment in use. It is no result of the loop: nothing it serves changes.

        Refused with ``sensor/unknown`` and the id for an id that is no sensor of the archive,
        with ``row/unscored`` and why while the model has not loaded, ``sensor`` reads
        ``unknown``, there is no frame, or the frame is not at ``camera.resolution``, and as
        ``place`` refuses."""
        with self._lock:
            archive, geometry, scorer = self._archive, self._geometry, self._scorer
            homography = _homography(self._drift_reading())
            l1 = self._advance().l1
        for id in (sensor, away_from):
            if archive is None or id not in geometry.sensor_ids:
                raise RowRefused(422, SENSOR_UNKNOWN, id)
        if scorer is None:
            raise RowRefused(409, UNSCORED, _NO_MODEL)
        # A sensor new with a manifest has no L1 until a frame is scored under it.
        entry = l1.get(sensor, L1Entry("unknown", reason=_NO_FRAMES))
        if entry.state == "unknown":
            raise RowRefused(409, UNSCORED, entry.reason)
        dpt = geometry.dpt
        if dpt is None:
            raise RowRefused(409, UNSCORED, _DPT_UNRESOLVED)
        frame = self._frames.latest()
        image = None if frame is None else decode(frame.jpeg)
        if frame is None or image is None:
            raise RowRefused(409, UNSCORED, _NO_FRAMES)
        size = (image.shape[1], image.shape[0])
        if size != geometry.size:
            raise RowRefused(409, UNSCORED, _WRONG_FRAME_SIZE)

        def fits(point: classifier.Sensor) -> bool:
            return patch_inside(_moved([point], homography)[0], scorer.shape, dpt, size)

        placed = place(
            archive.manifest,
            archive.sensors,
            sensor,
            away_from,
            step_mm,
            length_mm,
            self._settings.no_track_limit_g,
            dpt,
            fits,
        )
        moved = _moved([point for _, point in placed], homography)
        with self._scoring:
            results = scorer.score(image, moved, dpt).results
        points = []
        for mm, point in placed:
            p_occupied = results[point.id].p_occupied
            if p_occupied is None:
                break
            points.append(RowPoint(mm, p_occupied, p_occupied >= scorer.threshold))
        return Row(tuple(points), frame)

    def _drift_reading(self) -> DriftReading | DriftUnmeasured | None:
        """The drift check's newest reading, None with the check turned off."""
        return None if self._drift is None else self._drift.reading()

    def stats(self) -> L1Stats:
        return self.read()[1]

    def read(self) -> tuple[L1Result, L1Stats]:
        """``latest()`` and ``stats()`` at one moment."""
        with self._lock:
            result = self._advance()
            now = time.monotonic()
            rate = self._results.per_second(now)
            self._forget(now)
            window = [timed for _, timed in self._window]
            scored = [timed for timed in window if timed.cut_ms is not None]
            l0_stats = self._l0_loop.newest()[1] if self._l0_loop is not None else None
            return result, L1Stats(
                capture_ms=_mean([timed.capture_ms for timed in window]),
                decode_ms=_mean([timed.decode_ms for timed in window]),
                cut_ms=_mean([timed.cut_ms for timed in scored]),
                classify_ms=_mean([timed.classify_ms for timed in scored]),
                rate_fps=rate,
                camera=self._source.status(),
                changes=self._changes.counts(),
                sensors=scored[-1].sensors if scored else None,
                service_ms=tuple(timed.service_ms for timed in scored),
                service_frames=tuple(timed.frame_id for timed in scored),
                l0=l0_stats,
                detector=self._detector_state,
                classifier=self._classifier_choice,
                classifier_dpt=None if self._scorer is None else self._scorer.shape.dpt,
                delays=self._period.delays(),
                classifier_paused=self._classifier_paused,
            )

    def _forget(self, now: float) -> None:
        """Drops the results older than the window. The caller holds the lock."""
        while self._window and self._window[0][0] < now - _RATE_WINDOW:
            self._window.popleft()

    def _start_detector(self) -> None:
        """Loads the detector once, as the model loads, and starts its loop. A detector that does
        not load is reported, and L1 comes from the classifier alone."""
        given, model = self._detector, self._settings.detector_model
        if given is not None:
            load = functools.partial(_stand_in, given)
        elif model is not None:
            load = functools.partial(
                detector_model.load, model, threads=self._settings.detector_threads
            )
        else:
            return
        try:
            self._detector, choice = engine_choice.choose_detector(
                self._settings.detector_engine,
                self._settings.detector_device,
                engine_choice.openvino_imports,
                load,
            )
        except detector_model.DetectorUnavailable as error:
            _log.error("no L0: %s", error)
            self._detector_state = DetectorState("failed", str(error))
            return
        # rails49-detector runs on the CPU when given no device.
        self._detector_state = DetectorState(
            "ok",
            engine=choice.engine,
            device=choice.device or "CPU",
            model=None if model is None else model.name,
            dpt=self._detector.dpt,
            every_s=self._settings.detect_every,
        )
        if self._l0_loop is None:
            self._l0_loop = L0Loop(
                self._detector, self._frames, self._l0_view, self._settings.detect_every
            )
        self._l0_loop.start()

    def _l0_view(self) -> L0View:
        with self._lock:  # With no archive there is no DPT, so the size is not used.
            drift = self._drift_reading()
            geometry = self._geometry
            return geometry.dpt, geometry.size or (0, 0), _homography(drift), geometry.zones

    def _newest_l0(self) -> L0 | None:
        return None if self._l0_loop is None else self._l0_loop.newest()[0]

    def _l0_to_combine(self, scored: _Scored, l0: L0 | None) -> L0 | None:
        """``l0`` when it is combined with ``scored``: with ``combine_l0`` on, ``l0`` no older than
        ``l0_limit``, and ``scored``'s frame at ``camera.resolution``."""
        settings = self._settings
        if not settings.combine_l0 or l0 is None or scored.wrong_frame_size:
            return None
        return l0 if is_fresh(l0, settings.l0_limit) else None

    def _combined(self, scored: _Scored, l0: L0 | None) -> Mapping[str, L1Entry]:
        """The classifier's L1 of ``scored`` with what ``l0`` says, under that result's manifest,
        with the sensors in the frame where that result's alignment puts them."""
        geometry = scored.geometry
        if l0 is None or geometry.dpt is None or geometry.size is None:
            says: Mapping[str, DetectorSays] = {}
        else:
            says = detector_says(
                l0.detections,
                geometry.positions,
                geometry.size,
                car_width(geometry.dpt),
                self._settings.margin_g * geometry.dpt,
                scored.homography,
            )
        return {id: combine(entry, says.get(id)) for id, entry in scored.l1.items()}

    def _load_scorer(self) -> Scorer | None:
        try:
            scorer, self._classifier_choice = load_scorer(self._settings)
        except Exception:  # What a model or an engine raises is theirs to choose.
            _log.exception("the model did not load")
            return None
        return scorer

    def _geometry_from(self, archive: r49.R49Archive | None) -> _Geometry:
        return _no_geometry() if archive is None else self._geometry_of(archive)

    def _geometry_of(self, archive: r49.R49Archive) -> _Geometry:
        has_model = self._scorer is not None or self._model_to_load
        return _geometry_of(archive, self._settings.no_track_limit_g, has_model)

    def _handle(self, frame: Frame) -> None:
        with self._lock:
            geometry = self._geometry
            homography = _homography(self._drift_reading())
            after = None if self._taken is None else self._source.arrival_after(self._taken)
            since = frame.arrived_at if after is None else after
            previous, self._taken = self._taken, frame.id
        scored = self._score(frame, geometry, homography, since)
        if scored is None or scored.cut_ms is None:
            with self._lock:
                if self._taken == frame.id:  # Not cleared while the frame was in hand.
                    self._taken = previous
        if scored is not None:
            now = time.monotonic()
            with self._lock:
                if self._paused or self._classifier_paused:
                    return  # Scored as the pause came.
                self._scored, self._scored_at = scored, now
                self._power_off_shown = self._classifier_shown = False
                self._results.add(now)
                self._advance()
                ready = datetime.now(UTC)
                timed = _Timed(
                    scored.frame.id,
                    scored.capture_ms,
                    scored.decode_ms,
                    scored.cut_ms,
                    scored.classify_ms,
                    scored.sensors,
                    _ms_between(since, ready),
                )
                self._window.append((now, timed))
                self._forget(now)
                if timed.cut_ms is not None and timed.classify_ms is not None:
                    self._period.add(
                        ScoredResult(
                            ready,
                            timed.service_ms,
                            timed.capture_ms,
                            timed.decode_ms,
                            timed.cut_ms,
                            timed.classify_ms,
                            timed.sensors,
                            self._l0_loop is not None and self._l0_loop.runs.overlap(since, ready),
                            self._drift is not None and self._drift.runs.overlap(since, ready),
                        )
                    )

    def _watch(self) -> None:
        while not self._stopping.wait(_WATCH_EVERY):
            with self._lock:
                self._advance()

    def _score(
        self,
        frame: Frame,
        geometry: _Geometry,
        homography: tuple[float, ...] | None,
        since: datetime,
    ) -> _Scored | None:
        """The result of ``frame``, with each sensor where ``homography`` puts it, and its wait
        counted from ``since``. None when it is dropped."""
        capture_ms = _ms_between(since, datetime.now(UTC))
        start = time.perf_counter()
        image = decode(frame.jpeg)
        decode_ms = (time.perf_counter() - start) * 1000
        if image is None:
            return None
        if geometry.size is not None and (image.shape[1], image.shape[0]) != geometry.size:
            l1 = {
                id: L1Entry("unknown", reason=geometry.unknown.get(id, _WRONG_FRAME_SIZE))
                for id in geometry.sensor_ids
            }
            return _Scored(frame, geometry, l1, capture_ms, decode_ms, wrong_frame_size=True)
        l1 = {id: L1Entry("unknown", reason=reason) for id, reason in geometry.unknown.items()}
        if self._scorer is None or geometry.dpt is None or not geometry.to_score:
            return _Scored(frame, geometry, l1, capture_ms, decode_ms, homography=homography)
        size = (image.shape[1], image.shape[0])
        inside = [
            s
            for s in _moved(geometry.to_score, homography)
            if patch_inside(s, self._scorer.shape, geometry.dpt, size)
        ]
        try:
            with self._scoring:
                scoring = self._scorer.score(image, inside, geometry.dpt)
        except Exception:  # As with a hang, the camera is fine and the results stop.
            _log.exception("scoring a frame failed")
            return None
        results = scoring.results
        for sensor in geometry.to_score:
            result = results.get(sensor.id)
            l1[sensor.id] = _entry(
                None if result is None else result.p_occupied, self._scorer.threshold
            )
        return _Scored(
            frame,
            geometry,
            l1,
            capture_ms,
            decode_ms,
            scoring.cut_ms,
            scoring.classify_ms,
            len(inside),
            scores={
                id: result.p_occupied
                for id, result in results.items()
                if result.p_occupied is not None
            },
            patches={
                id: result.patch for id, result in results.items() if result.patch is not None
            },
            homography=homography,
        )

    def _advance(self) -> L1Result:
        """The newest result as it stands now, handed to ``L1Changes`` under the geometry it came
        from. The caller holds the lock."""
        result = self._view()
        geometry = self._scored.geometry if self._scored is not None else self._geometry
        self._changes.update(result.l1, geometry)
        return result

    def _view(self) -> L1Result:
        """The newest result as it stands now. The caller holds the lock."""
        now = time.monotonic()
        if self._source.status().state == "lost":
            # Nothing from before the loss is served once the camera is back.
            self._camera_ok_since, self._scored, self._taken = None, None, None
            self._unscored = None
            if self._l0_loop is not None:
                self._l0_loop.clear()
        elif self._camera_ok_since is None:
            self._camera_ok_since = now
        scored = self._scored
        threshold = self._scorer.threshold if self._scorer is not None else None
        if self._camera_ok_since is None:
            live_reason = _NO_FRAMES
        elif self._paused or (
            self._power_off_shown and now - self._scored_at <= self._settings.stalled_after
        ):
            live_reason = _POWER_OFF
        elif self._classifier_paused or (
            self._classifier_shown and now - self._scored_at <= self._settings.stalled_after
        ):
            live_reason = _CLASSIFIER_PAUSED
        elif now - max(self._camera_ok_since, self._scored_at) > self._settings.stalled_after:
            live_reason = _SCORING_STALLED
        elif scored is None:
            live_reason = _NO_FRAMES  # The camera has just come back: there is no result yet.
        else:
            live_reason = None
        geometry = scored.geometry if scored is not None else self._geometry
        l0 = None if self._archive is None else self._newest_l0()
        drift = self._drift_reading()
        if live_reason is None and scored is not None:
            l1 = self._combined(scored, self._l0_to_combine(scored, l0))
        else:
            l1 = {
                id: L1Entry("unknown", reason=geometry.unknown.get(id, live_reason))
                for id in geometry.sensor_ids
            }
        if drift is not None and drift.past:
            l1 = {id: L1Entry("unknown", reason=_DRIFT) for id in geometry.sensor_ids}
        if scored is None and live_reason in (_POWER_OFF, _CLASSIFIER_PAUSED):
            # Nothing is scored, and the camera's newest frame is served unscored. From a resume
            # until the first result it stands, so that result is not of an older frame.
            if self._paused or self._classifier_paused:
                self._unscored = self._source.latest()
            frame = self._unscored
            wrong_size = (
                frame is not None
                and geometry.size is not None
                and jpeg_size(frame.jpeg) != geometry.size
            )
            return L1Result(
                frame,
                l1,
                {},
                threshold,
                {},
                geometry.archive_id,
                wrong_size,
                drift,
                l0,
                True,
                geometry.block_lengths,
            )
        if scored is None:
            return L1Result(
                None,
                l1,
                {},
                threshold,
                {},
                geometry.archive_id,
                drift=drift,
                l0=l0,
                block_lengths=geometry.block_lengths,
            )
        return L1Result(
            scored.frame,
            l1,
            scored.scores,
            threshold,
            scored.patches,
            geometry.archive_id,
            scored.wrong_frame_size,
            drift,
            l0,
            block_lengths=geometry.block_lengths,
        )
