"""A camera's measured delay, kept on disk with the setup it was measured on."""

import dataclasses
import json
import os
import secrets
import threading
from dataclasses import dataclass
from pathlib import Path

from occupancy_service.l1 import L1Stats
from occupancy_service.setup import Processor, Setup, setup_of

FILE = "camera-delay.json"


@dataclass(frozen=True)
class CameraDelay:
    """The camera's delay at each flip of one run, in milliseconds, and the name of the screen
    that flipped."""

    samples_ms: tuple[float, ...]
    screen: str


class CameraDelays:
    """The camera delay in ``folder``'s ``camera-delay.json``, with the setup it was measured on.
    ``processor`` is the machine's, for that setup."""

    def __init__(self, folder: Path, processor: Processor) -> None:
        self._file = folder / FILE
        self._processor = processor
        self._lock = threading.Lock()
        self._stored: CameraDelay | None = None

    def put(self, delay: CameraDelay, stats: L1Stats) -> None:
        """Store ``delay`` as measured on the setup ``stats`` is of, in place of any stored. The
        file goes to a dot-named temp file in the folder, which this makes if need be, is flushed
        to disk, then renamed."""
        stored = {"setup": dataclasses.asdict(self._setup(stats)), **dataclasses.asdict(delay)}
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
            self._stored = delay

    def on(self, stats: L1Stats) -> CameraDelay | None:
        """The stored camera delay. None with none stored."""
        return self._stored

    def _setup(self, stats: L1Stats) -> Setup:
        return setup_of(stats.camera.frame_size, self._processor, stats.classifier, stats.camera)
