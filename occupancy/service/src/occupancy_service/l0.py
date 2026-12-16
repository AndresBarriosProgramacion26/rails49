"""L0, and what its boxes say about each sensor. The README's L0 section documents the rules."""

import dataclasses
import logging
import math
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np
import numpy.typing as npt
import r49
from r49.data import STANDARD_GAUGE

from occupancy_service.capture import Frame, FrameSource, Rate, decode, each_new_frame
from occupancy_service.delays import Runs
from occupancy_service.drift import inverse, point_and_angle_through

_log = logging.getLogger(__name__)

_RATE_WINDOW = 10.0  # Seconds of runs the rate is measured over: a run takes about a second.
_JOIN_WAIT = 2.0  # Seconds stop() waits for the thread, which may be stuck in the detector.

# The prototype's car width in mm, for the box's width: car width = DPT × this / standard gauge.
# detector's SPEC sets it, and its models are trained with it.
STANDARD_WIDTH = 3000.0


@dataclass(frozen=True)
class Detection:
    """One box the detector found, in ``camera.resolution`` pixels. ``angle`` is in radians, as a
    track's heading is, and runs along ``length``. ``width`` is the model's own prediction."""

    x: float
    y: float
    length: float
    width: float
    angle: float
    cls: str
    confidence: float


@dataclass(frozen=True)
class L0:
    """The detections in one frame: one run of the detector."""

    frame: Frame
    detections: tuple[Detection, ...]


@dataclass(frozen=True)
class L0Stats:
    """The newest run's milliseconds, the rate of runs, and the age of the newest L0 from when its
    frame reached the service. Each is None before the first run, and the rate is 0 then."""

    detect_ms: float | None
    rate_fps: float
    age_ms: float | None


L0View = tuple[float | None, tuple[int, int], Sequence[float] | None, Sequence[r49.ExclusionZone]]


class Detector(Protocol):
    """Finds the cars in one frame: the detector's model, or a test's fake."""

    @property
    def dpt(self) -> float:
        """The target DPT: the DPT the model was trained at."""
        ...

    def detect(self, frame: npt.NDArray[np.uint8], dpt: float) -> Sequence["Detection"]: ...


class L0Loop:
    """Runs the detector on its own thread: it takes the newest frame, runs the detector, and
    waits ``every`` seconds. ``view`` gives the DPT and ``camera.resolution`` to use, the
    homography from reference pixels to the frame's, None for none, and the archive's exclusion
    zones. With no DPT, or a frame of another size, there is no run. Each detection is kept in
    reference pixels: its centre goes through the homography's inverse, its angle through the
    inverse's local linear part, and its length and width are kept. A detection whose centre is
    then in an exclusion zone is dropped. A run that raises leaves the newest L0 as it was, and
    one that hangs holds up only this thread. ``clear`` drops the newest L0, and a run in
    progress then keeps none. ``runs`` records each run. ``set_every`` changes the wait, the one
    in progress included. ``set_paused(True)`` starts no run, clears, and drops the stats until
    the first run after ``set_paused(False)``, which takes the newest frame at once."""

    def __init__(
        self,
        detector: Detector,
        source: FrameSource,
        view: Callable[[], L0View],
        every: float,
    ) -> None:
        self._detector = detector
        self._source = source
        self._view = view
        self._every = every
        self._lock = threading.Lock()
        self._l0: L0 | None = None
        self._clears = 0
        self._paused = False
        self._switches = 0  # Counts each pause and each resume.
        self._stats_shown = True  # False from a pause until the first run after it.
        self._detect_ms: float | None = None
        self._runs = Rate(_RATE_WINDOW)
        self.runs = Runs()
        self._stopping = threading.Event()
        # Ends a wait, to look at ``_every`` and ``_paused`` again.
        self._every_set = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._stopping.clear()
        self._thread = threading.Thread(
            target=each_new_frame,
            args=(self._source, self._stopping, self._detect_and_wait, 0.0),
            name="l0",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        self._every_set.set()
        if self._thread is not None:
            self._thread.join(_JOIN_WAIT)
            self._thread = None

    def set_every(self, every: float) -> None:
        with self._lock:
            self._every = every
            self._every_set.set()

    def set_paused(self, paused: bool) -> None:
        with self._lock:
            if paused == self._paused:
                return
            self._paused, self._switches = paused, self._switches + 1
            if paused:
                self._l0, self._clears = None, self._clears + 1
                self._detect_ms, self._runs, self._stats_shown = None, Rate(_RATE_WINDOW), False
            self._every_set.set()

    def clear(self) -> None:
        with self._lock:
            self._l0 = None
            self._clears += 1

    def newest(self) -> tuple[L0 | None, L0Stats | None]:
        """The newest L0, however old, and the stats at this moment: None while paused and until
        the first run after it."""
        with self._lock:
            rate = self._runs.per_second(time.monotonic())
            l0 = self._l0
            age_ms = None if l0 is None else l0.frame.age_ms()
            return l0, L0Stats(self._detect_ms, rate, age_ms) if self._stats_shown else None

    def _detect_and_wait(self, frame: Frame) -> None:
        if self._wait_while_paused():
            newest = self._source.latest()
            if newest is None or self._stopping.is_set():
                return
            frame = newest
        with self._lock:
            if self._paused:
                return
            switches = self._switches
        self._detect(frame, switches)
        ran = time.monotonic()
        while not self._stopping.is_set():
            with self._lock:
                switched = self._switches != switches
                left = ran + self._every - time.monotonic()
                self._every_set.clear()
            if switched:
                self._wait_while_paused()
                return
            if left <= 0:
                return
            self._every_set.wait(min(left, threading.TIMEOUT_MAX))

    def _wait_while_paused(self) -> bool:
        """Wait until the loop is not paused, or stops. Whether it was paused."""
        waited = False
        while not self._stopping.is_set():
            with self._lock:
                if not self._paused:
                    return waited
                self._every_set.clear()
            waited = True
            self._every_set.wait()
        return waited

    def _detect(self, frame: Frame, switches: int) -> None:
        """Run on ``frame``. Nothing is kept from a run that a pause or resume came during."""
        with self._lock:
            clears = self._clears
        dpt, size, homography, zones = self._view()
        if dpt is None:
            return
        with self.runs.run():
            image = decode(frame.jpeg)
            if image is None or (image.shape[1], image.shape[0]) != size:
                return
            start = time.perf_counter()
            try:
                detections = tuple(self._detector.detect(image, dpt))
            except Exception:  # As with a hang, L0 goes stale and the classifier goes on.
                _log.exception("the detector failed on a frame")
                return
            detect_ms = (time.perf_counter() - start) * 1000
        if homography is not None:
            back = inverse(homography)
            detections = tuple(_in_reference(d, back) for d in detections)
        detections = tuple(
            d for d in detections if not r49.in_exclusion_zone(zones, r49.Point(x=d.x, y=d.y))
        )
        with self._lock:
            if self._switches != switches:
                return
            if self._clears == clears:
                self._l0 = L0(frame, detections)
            self._detect_ms, self._stats_shown = detect_ms, True
            self._runs.add(time.monotonic())


def _in_reference(detection: Detection, back: Sequence[float]) -> Detection:
    x, y, angle = point_and_angle_through(back, detection.x, detection.y, detection.angle)
    return dataclasses.replace(detection, x=x, y=y, angle=angle)


def is_fresh(l0: L0, limit: float) -> bool:
    """Whether ``l0``'s frame reached the service at most ``limit`` seconds ago."""
    return l0.frame.age_ms() <= limit * 1000


@dataclass(frozen=True)
class DetectorSays:
    """What the detector says about one sensor: ``occupied`` with ``confidence``, or ``clear``."""

    occupied: bool
    confidence: float | None = None


def car_width(dpt: float) -> float:
    """The width in pixels of a car, at ``dpt`` pixels to the track gauge."""
    return dpt * STANDARD_WIDTH / STANDARD_GAUGE


def detector_says(
    detections: Sequence[Detection],
    sensors: Mapping[str, tuple[float, float]],
    size: tuple[int, int],
    width: float,
    margin: float,
    homography: Sequence[float] | None = None,
) -> dict[str, DetectorSays]:
    """What the detections say about each sensor in the frame of ``size``. A sensor outside the
    frame has no entry. A box keeps a detection's centre and angle, takes ``width`` in place of
    the detection's own, and is ``margin`` pixels longer at both ends. A sensor strictly inside a
    box is occupied, with the highest confidence of the boxes it is in.

    With ``homography``, the sensors and the detections are in reference pixels, and a sensor is
    in the frame when the homography puts it there."""
    says: dict[str, DetectorSays] = {}
    for id, (x, y) in sensors.items():
        fx, fy = (
            (x, y) if homography is None else point_and_angle_through(homography, x, y, 0.0)[:2]
        )
        if not (0 <= fx < size[0] and 0 <= fy < size[1]):
            continue
        confidences = [d.confidence for d in detections if _inside(d, x, y, width, margin)]
        says[id] = DetectorSays(True, max(confidences)) if confidences else DetectorSays(False)
    return says


def _inside(detection: Detection, x: float, y: float, width: float, margin: float) -> bool:
    dx, dy = x - detection.x, y - detection.y
    cos, sin = math.cos(detection.angle), math.sin(detection.angle)
    along = dx * cos + dy * sin
    across = -dx * sin + dy * cos
    return abs(along) < detection.length / 2 + margin and abs(across) < width / 2


def l0_json(l0: L0) -> dict[str, Any]:
    """L0 as LIVE.md has it, but for ``frame_id``, which only ``latest`` can give."""
    return {
        "captured_at": l0.frame.arrived_at.isoformat(),
        "detections": [detection_json(detection) for detection in l0.detections],
    }


def detection_json(detection: Detection) -> dict[str, Any]:
    """A detection as LIVE.md has it."""
    return {
        "centre": {"x": detection.x, "y": detection.y},
        "length": detection.length,
        "width": detection.width,
        "angle": detection.angle,
        "class": detection.cls,
        "confidence": detection.confidence,
    }


def detection_from_json(value: Mapping[str, Any]) -> Detection:
    """A detection from LIVE.md's form. Raises ``KeyError`` or ``TypeError`` for another form."""
    centre = value["centre"]
    return Detection(
        x=float(centre["x"]),
        y=float(centre["y"]),
        length=float(value["length"]),
        width=float(value["width"]),
        angle=float(value["angle"]),
        cls=str(value["class"]),
        confidence=float(value["confidence"]),
    )
