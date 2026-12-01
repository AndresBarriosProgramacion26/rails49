"""The camera's delay for one flip of a screen in front of it, between black and white."""

import io
import queue
import threading
from collections.abc import Iterable, Iterator
from contextlib import AbstractContextManager
from datetime import UTC, datetime, timedelta
from typing import Protocol

import numpy as np
from PIL import Image

from occupancy_service.capture import UNDECODABLE, Frame

_WAIT = timedelta(seconds=1)  # How long a flip waits for a frame that shows it.
_SHRINK = 8  # A frame is decoded at an eighth of its size, the smallest a JPEG decodes at.


class EveryFrame(Protocol):
    """Where every frame comes from: a ``Capture``, or a test's fake."""

    def every_frame(
        self,
    ) -> AbstractContextManager[tuple[Frame | None, queue.SimpleQueue[Frame]]]: ...


def flip_delay_ms(
    frames: Iterable[tuple[float, float]],
    flipped_at: float,
    level: float,
    last_level: float | None,
) -> float | None:
    """The milliseconds from a flip at ``flipped_at`` to the first of ``frames`` that shows it.

    ``frames`` holds the arrival time in seconds and the centre brightness of each frame that
    came after the flip, in the order they came. ``level`` is the centre brightness seen before
    this flip, and ``last_level`` the one seen before the flip before it, None for a first flip.
    A frame shows the flip when its brightness is past the midpoint of the two, on
    ``last_level``'s side. None with no such frame, and for a first flip.
    """
    if last_level is None:
        return None
    midpoint = (level + last_level) / 2
    for arrived_at, brightness in frames:
        if (brightness - midpoint) * (last_level - level) > 0:
            return (arrived_at - flipped_at) * 1000
    return None


def centre_brightness(jpeg: bytes) -> float | None:
    """The mean brightness, from 0 to 255, of the middle quarter of the frame's width and of its
    height. None when the frame does not decode."""
    try:
        with Image.open(io.BytesIO(jpeg)) as image:
            image.draft("L", (image.width // _SHRINK, image.height // _SHRINK))
            gray = np.asarray(image.convert("L"))
    except UNDECODABLE:
        return None
    height, width = gray.shape
    centre = gray[height * 3 // 8 : height * 5 // 8, width * 3 // 8 : width * 5 // 8]
    return float(centre.mean())


def _arrivals(frames: queue.SimpleQueue[Frame], until: datetime) -> Iterator[tuple[float, float]]:
    """The arrival time in seconds and the centre brightness of each frame put on ``frames`` that
    arrived by ``until``. A frame that does not decode is left out."""
    while True:
        try:
            frame = frames.get(timeout=max((until - datetime.now(UTC)).total_seconds(), 0))
        except queue.Empty:
            return
        if frame.arrived_at > until:
            return
        brightness = centre_brightness(frame.jpeg)
        if brightness is not None:
            yield frame.arrived_at.timestamp(), brightness


class FlipTimer:
    """Times each flip against every frame of ``camera`` that follows it, one flip at a time.
    The levels are the centre brightness seen before each of the last two flips. A flip that
    comes while another is awaited is not timed, and is not one of those two."""

    def __init__(self, camera: EveryFrame) -> None:
        self._camera = camera
        self._lock = threading.Lock()
        self._last_level: float | None = None

    def delay_ms(self, flipped_at: datetime) -> float | None:
        """The camera's delay for a flip at ``flipped_at``: the milliseconds until the first frame
        that shows it arrived. None when none arrived within 1 s, for the first flip, with no
        frame before the flip, and at once while another flip is awaited."""
        if not self._lock.acquire(blocking=False):
            return None
        try:
            with self._camera.every_frame() as (newest, frames):
                level = None if newest is None else centre_brightness(newest.jpeg)
                last_level, self._last_level = self._last_level, level
                if level is None:
                    return None
                return flip_delay_ms(
                    _arrivals(frames, flipped_at + _WAIT), flipped_at.timestamp(), level, last_level
                )
        finally:
            self._lock.release()
