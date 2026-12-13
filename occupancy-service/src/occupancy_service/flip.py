"""The camera's delay for one flip of a screen in front of it, between black and white."""

import io
import json
import math
import queue
import threading
from collections.abc import Iterable, Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

import numpy as np
from PIL import Image

from occupancy_service.capture import UNDECODABLE, Frame

_WAIT = timedelta(seconds=1)  # How long a flip waits for a frame that shows it.
_SHRINK = 8  # A frame is decoded at an eighth of its size, the smallest a JPEG decodes at.
_NOT_JSON = "body/json"
_NOT_AN_AREA = "area/number"
_NOT_IN_FRAME = "area/frame"
_FIELDS = ("x", "y", "width", "height")


@dataclass(frozen=True)
class Area:
    """A rectangle of a frame, in frame pixels: its top left corner, its width and its height."""

    x: int
    y: int
    width: int
    height: int


class FlipRefused(Exception):
    """A flip that is not timed, with the status and rule the README gives, and a reason where it
    gives one."""

    def __init__(self, status: int, rule: str, reason: str | None = None) -> None:
        super().__init__(status, rule, reason)
        self.status = status
        self.rule = rule
        self.reason = reason


def area_in(body: bytes) -> Area | None:
    """The area in ``body``, a JSON object with an optional ``area``, the object
    ``{"x": .., "y": .., "width": .., "height": ..}`` of whole numbers. None with an empty body or
    no ``area``. Refused with 422 and the rule it breaks: a body that is not a JSON object, or an
    area that is not such an object."""
    if not body:
        return None
    try:
        sent = json.loads(body)
    except (ValueError, RecursionError):
        raise FlipRefused(422, _NOT_JSON) from None
    if not isinstance(sent, dict):
        raise FlipRefused(422, _NOT_JSON)
    if "area" not in sent:
        return None
    area = sent["area"]
    if not (
        isinstance(area, dict)
        and sorted(area) == sorted(_FIELDS)
        and all(type(value) is int for value in area.values())
    ):
        raise FlipRefused(422, _NOT_AN_AREA)
    return Area(**area)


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

    ``frames`` holds the arrival time in seconds and the brightness of the area of each frame
    that came after the flip, in the order they came. ``level`` is the brightness seen before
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


def brightness(jpeg: bytes, area: Area | None = None) -> float | None:
    """The mean brightness, from 0 to 255, of ``area`` of the frame, or with None of the middle
    quarter of its width and of its height. None when the frame does not decode, and when
    ``area`` is not wholly inside it."""
    try:
        with Image.open(io.BytesIO(jpeg)) as image:
            width, height = image.size
            image.draft("L", (width // _SHRINK, height // _SHRINK))
            gray = np.asarray(image.convert("L"))
    except UNDECODABLE:
        return None
    if area is None:
        x, y = width * 3 // 8, height * 3 // 8
        area = Area(x, y, width * 5 // 8 - x, height * 5 // 8 - y)
    if not _inside(area, width, height):
        return None
    # The decoded frame is smaller. Its pixels that the area touches, at least one each way.
    x_scale, y_scale = gray.shape[1] / width, gray.shape[0] / height
    left, right = math.floor(area.x * x_scale), math.ceil((area.x + area.width) * x_scale)
    top, bottom = math.floor(area.y * y_scale), math.ceil((area.y + area.height) * y_scale)
    return float(gray[top:bottom, left:right].mean())


def _refuse_outside(jpeg: bytes, area: Area | None) -> None:
    """Refuse with 422 and the frame's size when ``area`` is not wholly inside the frame, or has
    no width or height. A frame that does not decode is not refused."""
    if area is None:
        return
    try:
        with Image.open(io.BytesIO(jpeg)) as image:
            width, height = image.size
    except UNDECODABLE:
        return
    if not _inside(area, width, height):
        raise FlipRefused(422, _NOT_IN_FRAME, f"the frame is {width} × {height}")


def _inside(area: Area, width: int, height: int) -> bool:
    """Whether ``area`` has a width and a height and is wholly inside a frame of this size."""
    return (
        0 <= area.x < area.x + area.width <= width and 0 <= area.y < area.y + area.height <= height
    )


def _arrivals(
    frames: queue.SimpleQueue[Frame], until: datetime, area: Area | None
) -> Iterator[tuple[float, float]]:
    """The arrival time in seconds and the brightness of ``area`` of each frame put on ``frames``
    that arrived by ``until``. A frame that does not decode, or that ``area`` is not wholly inside,
    is left out."""
    while True:
        try:
            frame = frames.get(timeout=max((until - datetime.now(UTC)).total_seconds(), 0))
        except queue.Empty:
            return
        if frame.arrived_at > until:
            return
        level = brightness(frame.jpeg, area)
        if level is not None:
            yield frame.arrived_at.timestamp(), level


class FlipTimer:
    """Times each flip against every frame of ``camera`` that follows it, one flip at a time.
    The levels are the brightness of the flip's area seen before each of the last two flips. A
    flip that comes while another is awaited is not timed, and is not one of those two."""

    def __init__(self, camera: EveryFrame) -> None:
        self._camera = camera
        self._lock = threading.Lock()
        self._last_level: float | None = None

    def delay_ms(self, flipped_at: datetime, area: Area | None = None) -> float | None:
        """The camera's delay for a flip at ``flipped_at``: the milliseconds until the first frame
        that shows it arrived. None when none arrived within 1 s, for the first flip, with no
        frame before the flip, and at once while another flip is awaited. Refused when ``area`` is
        not wholly inside the newest frame, or has no width or height, with nothing measured."""
        if not self._lock.acquire(blocking=False):
            return None
        try:
            with self._camera.every_frame() as (newest, frames):
                level = None
                if newest is not None:
                    _refuse_outside(newest.jpeg, area)
                    level = brightness(newest.jpeg, area)
                last_level, self._last_level = self._last_level, level
                if level is None:
                    return None
                return flip_delay_ms(
                    _arrivals(frames, flipped_at + _WAIT, area),
                    flipped_at.timestamp(),
                    level,
                    last_level,
                )
        finally:
            self._lock.release()
