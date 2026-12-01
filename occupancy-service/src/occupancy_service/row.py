"""A row of points along a track past a sensor: where the points go, what a row holds once
scored, and the frame it was scored on, saved. The README's Scoring a row section says what the
service does with it beyond LIVE.md."""

import json
import math
import os
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC
from itertools import pairwise
from pathlib import Path
from typing import TypeGuard

import classifier
import numpy as np
import numpy.typing as npt
import r49
from r49.data import SCALE_TO_RATIO, STANDARD_GAUGE

from occupancy_service.capture import Frame

FRAMES = "frames"  # The folder of the frames rows were scored on, beside the archives.
# The rules a row is refused by, as LIVE.md has them.
NOT_JSON = "body/json"
STEP = "step/number"
LENGTH = "length/number"
SENSOR_UNKNOWN = "sensor/unknown"
UNSCORED = "row/unscored"
TRACK = "sensor/track"
_STEPS_MM = (0.5, 100.0)  # The least and the most ``step_mm``.
_LENGTHS_MM = (0.0, 1000.0)  # The least and the most ``length_mm``.
_SAMPLE_PX = 0.5  # Pixels between the samples a track's line is measured along by.


@dataclass(frozen=True)
class RowPoint:
    """One point of a row, ``mm`` along the track from the first, and the classifier's
    P(occupied) there."""

    mm: float
    score: float
    occupied: bool


@dataclass(frozen=True)
class Row:
    """The scored points, from the first, and the frame they were scored on."""

    points: tuple[RowPoint, ...]
    frame: Frame


class RowRefused(Exception):
    """A row that is not given, with the status and rule LIVE.md gives, and a reason where it
    gives one."""

    def __init__(self, status: int, rule: str, reason: str | None = None) -> None:
        super().__init__(status, rule, reason)
        self.status = status
        self.rule = rule
        self.reason = reason


@dataclass(frozen=True)
class RowAsked:
    """What a ``POST /live/row`` asks for."""

    sensor: str
    away_from: str
    step_mm: float
    length_mm: float


def row_asked(body: bytes) -> RowAsked:
    """The row ``body`` asks for, a JSON object as LIVE.md has it. Refused with 422 and the rule
    it breaks first, in LIVE.md's order. An id that is no string is unknown."""
    try:
        sent = json.loads(body)
    except (ValueError, RecursionError):
        raise RowRefused(422, NOT_JSON) from None
    if not isinstance(sent, dict):
        raise RowRefused(422, NOT_JSON)
    step_mm, length_mm = sent.get("step_mm"), sent.get("length_mm")
    if not _number_in(step_mm, _STEPS_MM):
        raise RowRefused(422, STEP)
    if not _number_in(length_mm, _LENGTHS_MM):
        raise RowRefused(422, LENGTH)
    sensor, away_from = sent.get("sensor"), sent.get("away_from")
    if not isinstance(sensor, str) or not isinstance(away_from, str):
        raise RowRefused(422, SENSOR_UNKNOWN)
    return RowAsked(sensor, away_from, step_mm, length_mm)


def _number_in(value: object, bounds: tuple[float, float]) -> TypeGuard[float]:
    """Whether ``value`` is a number, which a bool is not, from ``bounds[0]`` to ``bounds[1]``."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    return bounds[0] <= value <= bounds[1]


class _Line:
    """A track's line, sampled every half pixel or so, to be measured along by arc length."""

    def __init__(self, track: r49.Track) -> None:
        self.segments = [r49.segment(a, b) for a, b in pairwise(track.nodes)]
        params: list[float] = []
        points: list[tuple[float, float]] = []
        for i, s in enumerate(self.segments):
            n = max(4, math.ceil(math.dist((s.p0.x, s.p0.y), (s.p1.x, s.p1.y)) / _SAMPLE_PX))
            for k in range(0 if i == 0 else 1, n + 1):
                point = r49.point_at(s, k / n)
                params.append(i + k / n)
                points.append((point.x, point.y))
        self.params = np.array(params)
        self.points = np.array(points)
        chords = np.hypot(*np.diff(self.points, axis=0).T)
        self.arc: npt.NDArray[np.float64] = np.concatenate([[0.0], np.cumsum(chords)])

    @property
    def length(self) -> float:
        return float(self.arc[-1])

    def along(self, at: r49.Point) -> float:
        """How far along the line the point of it nearest ``at`` is."""
        a, d = self.points[:-1], np.diff(self.points, axis=0)
        to = np.array([at.x, at.y])
        u = np.clip(((to - a) * d).sum(axis=1) / (d * d).sum(axis=1), 0.0, 1.0)
        j = int(np.argmin(np.hypot(*(a + u[:, None] * d - to).T)))
        return float(self.arc[j] + u[j] * (self.arc[j + 1] - self.arc[j]))

    def at(self, along: float) -> tuple[r49.Point, float]:
        """The point ``along`` the line, and the track's heading there."""
        param = float(np.interp(along, self.arc, self.params))
        i = min(int(param), len(self.segments) - 1)
        segment, t = self.segments[i], param - i
        return r49.point_at(segment, t), r49.heading_at(segment, t)


def place(
    manifest: r49.Manifest,
    sensor: str,
    away_from: str,
    step_mm: float,
    length_mm: float,
    no_track_limit_g: float,
    dpt: float,
    fits: Callable[[classifier.Sensor], bool],
) -> list[tuple[float, classifier.Sensor]]:
    """The points of a row, each with how far along the track it is in mm, as sensors named
    ``row-0``, ``row-1``, … with the track's heading. The first is the point on the track nearest
    ``sensor``, and the row runs along the track away from the point on it nearest ``away_from``,
    every ``step_mm`` up to ``length_mm``. It ends at the track's end, and before the first point
    that ``fits`` does not take.

    Refused with ``sensor/track`` for the same sensor twice, for two sensors on different tracks,
    and for either farther than ``no_track_limit_g`` gauges from its track."""
    if sensor == away_from:
        raise RowRefused(422, TRACK)
    positions = {s.id: r49.Point(x=s.x, y=s.y) for s in manifest.layout.sensors}
    tracks = manifest.layout.tracks
    start = r49.nearest_on_track(tracks, positions[sensor])
    away = r49.nearest_on_track(tracks, positions[away_from])
    limit = no_track_limit_g * dpt
    if (
        start is None
        or away is None
        or start.track != away.track
        or max(start.distance, away.distance) > limit
    ):
        raise RowRefused(422, TRACK)
    line = _Line(tracks[start.track])
    first = line.along(start.point)
    direction = 1 if line.along(away.point) < first else -1
    px_per_mm = dpt / (STANDARD_GAUGE / SCALE_TO_RATIO[manifest.layout.scale])
    points: list[tuple[float, classifier.Sensor]] = []
    for k in range(math.floor(length_mm / step_mm + 1e-9) + 1):
        mm = round(k * step_mm, 6)
        along = first + direction * mm * px_per_mm
        if not 0 <= along <= line.length:
            break
        point, heading = line.at(along)
        placed = classifier.Sensor(f"row-{k}", point.x, point.y, heading)
        if not fits(placed):
            break
        points.append((mm, placed))
    return points


def save_frame(folder: Path, frame: Frame) -> str:
    """Write ``frame``'s JPEG bytes to ``folder``, which this makes if need be, under the name of
    when it arrived, in UTC, and give that name. The bytes go to a dot-named temp file in the
    folder, are flushed to disk, then renamed. Raises the ``OSError`` when they cannot."""
    name = frame.arrived_at.astimezone(UTC).strftime("%Y%m%dT%H%M%S.%fZ") + ".jpg"
    temp = folder / f".{secrets.token_hex(8)}.tmp"
    folder.mkdir(exist_ok=True)
    try:
        with temp.open("xb") as out:
            out.write(frame.jpeg)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, folder / name)
    finally:
        temp.unlink(missing_ok=True)
    return name
