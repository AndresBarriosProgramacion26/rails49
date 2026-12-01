"""A camera's measured delay, kept on disk with the setup it was measured on."""

import dataclasses
import json
import logging
import math
import os
import secrets
import threading
from dataclasses import dataclass
from pathlib import Path

from occupancy_service.archive_writer import Refused
from occupancy_service.capture import CaptureStatus, Mode
from occupancy_service.l1 import L1Stats
from occupancy_service.setup import Processor, setup_of

_log = logging.getLogger(__name__)

FILE = "camera-delay.json"
_NOT_JSON = "body/json"
_NO_SAMPLES = "samples/none"
_NOT_A_DELAY = "samples/number"
_NO_SCREEN = "screen/none"

type _Camera = tuple[str | None, str | None, Mode | None]  # Its model, USB id and mode asked.


@dataclass(frozen=True)
class CameraDelay:
    """The camera's delay at each flip of one run, in milliseconds, and the name of the screen
    that flipped."""

    samples_ms: tuple[float, ...]
    screen: str


def parse(body: bytes) -> CameraDelay:
    """The camera delay in ``body``, the JSON object ``{"samples_ms": [...], "screen": <name>}``.
    Refused with 422 and the rule it breaks: a body that is not a JSON object, no samples, a
    sample that is not a number from 0, or no screen."""
    try:
        sent = json.loads(body, parse_int=float)
    except (ValueError, RecursionError):
        raise Refused(422, _NOT_JSON) from None
    if not isinstance(sent, dict):
        raise Refused(422, _NOT_JSON)
    samples, screen = sent.get("samples_ms"), sent.get("screen")
    if not isinstance(samples, list) or not samples:
        raise Refused(422, _NO_SAMPLES)
    if not all(isinstance(ms, float) and math.isfinite(ms) and ms >= 0 for ms in samples):
        raise Refused(422, _NOT_A_DELAY)
    if not isinstance(screen, str) or not screen:
        raise Refused(422, _NO_SCREEN)
    return CameraDelay(tuple(samples), screen)


class CameraDelays:
    """The camera delay in ``folder``'s ``camera-delay.json``, with the setup it was measured on.
    ``processor`` is the machine's, for that setup. The file is read once, here. One that cannot
    be read is logged, left, and not used."""

    def __init__(self, folder: Path, processor: Processor) -> None:
        self._file = folder / FILE
        self._processor = processor
        self._lock = threading.Lock()
        self._stored = _read(self._file)

    def put(self, delay: CameraDelay, stats: L1Stats) -> None:
        """Store ``delay`` as measured on the setup ``stats`` is of, in place of any stored. The
        file goes to a dot-named temp file in the folder, which this makes if need be, is flushed
        to disk, then renamed."""
        setup = setup_of(stats.camera.frame_size, self._processor, stats.classifier, stats.camera)
        stored = {"setup": dataclasses.asdict(setup), **dataclasses.asdict(delay)}
        temp = self._file.with_name(f".{secrets.token_hex(8)}.tmp")
        with self._lock:
            self._file.parent.mkdir(exist_ok=True)
            try:
                with temp.open("x") as out:
                    json.dump(stored, out, indent=2)
                    out.flush()
                    os.fsync(out.fileno())
                os.replace(temp, self._file)
            finally:
                temp.unlink(missing_ok=True)
            self._stored = _camera(stats.camera), delay

    def on(self, stats: L1Stats) -> CameraDelay | None:
        """The stored camera delay, when it was measured on the camera ``stats`` is of: the same
        model, USB id and mode asked. None with none stored, for another camera or mode, and for
        a stream, which has no mode asked."""
        if self._stored is None:
            return None
        camera, delay = self._stored
        running = _camera(stats.camera)
        return delay if running[2] is not None and running == camera else None


def _camera(status: CaptureStatus) -> _Camera:
    return status.model, status.usb_id, status.mode_asked


def _read(file: Path) -> tuple[_Camera, CameraDelay] | None:
    try:
        stored = json.loads(file.read_bytes())
        setup = stored["setup"]
        mode = setup["mode_asked"]
        camera = (setup["camera_model"], setup["usb_id"], None if mode is None else Mode(**mode))
        return camera, CameraDelay(tuple(stored["samples_ms"]), stored["screen"])
    except FileNotFoundError:
        return None
    except (OSError, ValueError, LookupError, TypeError):
        _log.exception("cannot read the camera delay in %s", file)
        return None
