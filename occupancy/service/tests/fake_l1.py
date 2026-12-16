"""What the tests of the L1 loop and of the server share: an archive, a capture source and a scorer
that a test drives by hand."""

import io
import json
import queue
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import classifier
import numpy as np
import numpy.typing as npt
import r49
from classifier.cut import Shape
from PIL import Image

from occupancy_service.capture import CaptureStatus, Frame, Mode, jpeg_size
from occupancy_service.drift import Alignment, FailedFit, Gray, Point
from occupancy_service.l0 import Detection
from occupancy_service.l1 import L1Loop, Scoring

WIDTH, HEIGHT = 320, 240
# 100 pixels to 100 mm at HO, whose gauge is 1435 / 87 = 16.494 mm: a DPT of 16.494.
CALIBRATION = {
    "points": [
        {"px": {"x": 10, "y": 10}, "world": {"x": 0, "y": 0, "z": 0}},
        {"px": {"x": 110, "y": 10}, "world": {"x": 100, "y": 0, "z": 0}},
    ]
}
# A straight track along y = 120, running in the direction of +x.
TRACK = {
    "nodes": [
        {"x": 0, "y": 120, "heading": 0},
        {"x": WIDTH, "y": 120, "heading": 0},
    ]
}


def jpeg(width: int = WIDTH, height: int = HEIGHT, color: str = "gray") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), color).save(out, "JPEG")
    return out.getvalue()


def png(plane: npt.NDArray[np.uint8]) -> bytes:
    out = io.BytesIO()
    Image.fromarray(plane).save(out, "PNG")
    return out.getvalue()


def picture(dx: int = 0, format: str = "PNG") -> bytes:
    """A view at the test camera's size of one noise picture, from ``dx`` pixels to the right."""
    rng = np.random.default_rng(11)
    whole = rng.integers(0, 256, (HEIGHT, WIDTH + 64, 3), np.uint8)
    out = io.BytesIO()
    Image.fromarray(whole[:, dx : dx + WIDTH]).save(out, format, quality=95)
    return out.getvalue()


def write_archive(
    folder: Path,
    sensors: dict[str, tuple[float, float]] | None,
    **replaced: Any,
) -> Path:
    """A folder archive holding a manifest whose reference image is ``first.png``, not written,
    and a sensors file of ``sensors``, with none for None. ``replaced`` overrides manifest keys,
    with ``None`` leaving one out, sets the layout's ``exclusion_zones``, and sets ``blocks``,
    the names of the sensors file's blocks."""
    blocks: Sequence[str] = replaced.pop("blocks", ())
    layout: dict[str, Any] = {
        "scale": "HO",
        "calibration": replaced.pop("calibration", CALIBRATION),
        "tracks": replaced.pop("tracks", [TRACK]),
    }
    if "exclusion_zones" in replaced:
        layout["exclusion_zones"] = replaced.pop("exclusion_zones")
    manifest = {
        "version": r49.MANIFEST_VERSION,
        "id": "archive-1",
        "layout": layout,
        "camera": {"resolution": {"width": WIDTH, "height": HEIGHT}},
        "reference": "first.png",
        **replaced,
    }
    manifest = {key: value for key, value in manifest.items() if value is not None}
    folder.mkdir(exist_ok=True)
    (folder / "manifest.json").write_text(json.dumps(manifest))
    if sensors is not None:
        listed = [{"id": id, "x": x, "y": y} for id, (x, y) in sensors.items()]
        named = [{"name": name} for name in blocks]
        (folder / "sensors.json").write_text(json.dumps({"sensors": listed, "blocks": named}))
    return folder


class FakeSource:
    """A capture source a test drives by hand. Each frame it is shown gets the next id, and reached
    the service ``age_ms`` before it is shown. ``queues`` holds one queue per reader inside
    ``every_frame()``, and ``frames`` every frame shown."""

    def __init__(self) -> None:
        self.state: Any = "ok"
        self.next_id = 1
        self.frame: Frame | None = None
        self.frames: list[Frame] = []
        self.queues: list[queue.SimpleQueue[Frame]] = []
        self.model: str | None = None
        self.usb_id: str | None = None
        self.mode_asked: Mode | None = None

    def show(self, data: bytes | None = None, age_ms: float = 0.0) -> Frame:
        arrived_at = datetime.now(UTC) - timedelta(milliseconds=age_ms)
        self.frame = Frame(jpeg() if data is None else data, self.next_id, arrived_at)
        self.next_id += 1
        self.frames.append(self.frame)
        for frames in self.queues:
            frames.put(self.frame)
        return self.frame

    @contextmanager
    def every_frame(self) -> Iterator[tuple[Frame | None, queue.SimpleQueue[Frame]]]:
        frames: queue.SimpleQueue[Frame] = queue.SimpleQueue()
        newest = self.frame
        self.queues.append(frames)
        try:
            yield newest, frames
        finally:
            self.queues.remove(frames)

    def latest(self) -> Frame | None:
        return self.frame

    def arrival_after(self, frame_id: int) -> datetime | None:
        return next((f.arrived_at for f in self.frames if f.id > frame_id), None)

    def status(self) -> CaptureStatus:
        return CaptureStatus(
            self.state,
            0.0 if self.frame else None,
            0.0,
            self.model,
            self.usb_id,
            self.mode_asked,
            None if self.frame is None else jpeg_size(self.frame.jpeg),
        )


@contextmanager
def running(loop: L1Loop) -> Iterator[L1Loop]:
    loop.start()
    try:
        yield loop
    finally:
        loop.stop()


def wait_for[T](value: Callable[[], T | None], timeout: float = 5) -> T:
    """The first truthy ``value()``. A timeout fails the test."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        found = value()
        if found:
            return found
        time.sleep(0.005)
    raise AssertionError(f"not within {timeout} s")


class FakeScorer:
    """Scores each sensor from ``scores``, with None for a sensor it holds no number for or that is
    outside the frame, and logs the sensors and DPTs it is asked about. A patch is the frame's 2 × 2
    pixels from the sensor's position. With ``gate`` it waits there before it answers. Its patch
    shape is the pinned model's. It reports ``cut_ms`` and ``classify_ms`` as its stage times."""

    threshold = 0.5
    shape = Shape(across_g=3.0, along_g=6.0, dpt=16.0)
    cut_ms = 1.0
    classify_ms = 2.0

    def __init__(self, scores: Mapping[str, float], gate: threading.Event | None = None) -> None:
        self.scores = scores
        self.gate = gate
        self.started = threading.Semaphore(0)
        self.sensors: list[Sequence[classifier.Sensor]] = []
        self.dpts: list[float] = []
        self.calls = 0

    def score(
        self, frame: npt.NDArray[np.uint8], sensors: Sequence[classifier.Sensor], dpt: float
    ) -> Scoring:
        self.calls += 1
        self.sensors.append(sensors)
        self.dpts.append(dpt)
        self.started.release()
        if self.gate is not None:
            self.gate.wait()
        height, width = frame.shape[:2]
        results = {}
        for s in sensors:
            x, y = int(s.x), int(s.y)
            if s.id in self.scores and 0 <= s.x < width and 0 <= s.y < height:
                patch = np.ascontiguousarray(frame[y : y + 2, x : x + 2])
                results[s.id] = classifier.Result(self.scores[s.id], patch)
            else:
                results[s.id] = classifier.Result(None, None)
        return Scoring(results, self.cut_ms, self.classify_ms)


class PaintedScorer:
    """Gives 0.9 where the frame is white at a sensor's point and 0.1 elsewhere, and logs the
    sensors it is asked about. Its patch shape is the pinned model's."""

    threshold = 0.5
    shape = FakeScorer.shape

    def __init__(self) -> None:
        self.sensors: list[Sequence[classifier.Sensor]] = []

    def score(
        self, frame: npt.NDArray[np.uint8], sensors: Sequence[classifier.Sensor], dpt: float
    ) -> Scoring:
        self.sensors.append(sensors)
        results = {}
        for s in sensors:
            white = bool(np.all(frame[round(s.y), round(s.x)] == 255))
            results[s.id] = classifier.Result(0.9 if white else 0.1, None)
        return Scoring(results, 1.0, 2.0)


def aligned(dx: float = 0.0, error_px: float = 0.0) -> Alignment:
    """The alignment of a view ``dx`` pixels to the right of the reference, which moves every
    sensor by ``dx``."""
    return Alignment(
        (1.0, 0.0, dx, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0), error_px, abs(dx), (WIDTH, HEIGHT)
    )


class FakeChecks:
    """Stands in for ``DriftCheck``: every check answers ``fit``, or raises it, and keeps the
    sensors it was built with. With ``gate`` a reading waits there before it answers."""

    def __init__(self, fit: Alignment | FailedFit | Exception | None = None) -> None:
        self.fit = aligned() if fit is None else fit
        self.gate: threading.Event | None = None
        self.built = 0
        self.reads = 0
        self.reading = threading.Event()
        self.sensors: list[Point] = []

    def __call__(self, reference: Gray, sensors: Sequence[Point]) -> "FakeChecks":
        self.built += 1
        self.sensors = list(sensors)
        return self

    def read(self, frame: Gray) -> Alignment | FailedFit:
        self.reads += 1
        self.reading.set()
        if self.gate is not None:
            self.gate.wait()
        if isinstance(self.fit, Exception):
            raise self.fit
        return self.fit


def detection(
    x: float, y: float, length: float = 50, angle: float = 0, confidence: float = 0.8
) -> Detection:
    """A car the detector found, with a predicted width of 30 pixels."""
    return Detection(x, y, length, 30, angle, "passenger", confidence)


class FakeDetector:
    """Answers each frame with ``detections``, and logs the frames it is asked about. With ``gate``
    it waits there before it answers. ``error`` it raises instead. Its target DPT is 16."""

    dpt = 16.0

    def __init__(
        self, detections: Sequence[Detection] = (), gate: threading.Event | None = None
    ) -> None:
        self.detections = detections
        self.gate = gate
        self.error: Exception | None = None
        self.started = threading.Semaphore(0)
        self.dpts: list[float] = []

    @property
    def runs(self) -> int:
        return len(self.dpts)

    def detect(self, frame: npt.NDArray[np.uint8], dpt: float) -> Sequence[Detection]:
        self.dpts.append(dpt)
        self.started.release()
        if self.gate is not None:
            self.gate.wait()
        if self.error is not None:
            raise self.error
        return list(self.detections)
