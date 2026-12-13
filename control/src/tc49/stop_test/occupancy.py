"""Asking occupancy-service how far past a sensor a train stands:
`POST <base>/row` (rails49/occupancy-service#130, its LIVE.md)."""

import http.client
import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol, cast

STEP_MM = 2
"""The distance between two points of the row, along the track."""
LENGTH_MM = 150
"""How far past the sensor the row runs."""
TIMEOUT_S = 3.0
"""How long a row is waited for, in seconds. The loop waits on the call."""


@dataclass(frozen=True)
class RowPoint:
    """One point of a row, `mm` along the track past the sensor: the
    classifier's `score` there, and whether that reads `occupied`."""

    mm: float
    score: float
    occupied: bool


@dataclass(frozen=True)
class Row:
    """The points of a row, from the sensor out, and the name of the frame
    the service scored them on."""

    points: tuple[RowPoint, ...]
    frame: str


class RowFailed(Exception):
    """The service gave no row: a refusal, an answer that cannot be read, an
    answer cut short, or no answer."""


class Rows(Protocol):
    def row(self, sensor: str, away_from: str) -> Row:
        """The row past `sensor`, running away from `away_from`; `RowFailed`
        where there is none."""
        ...


class HttpRows:
    """`Rows` from occupancy-service at `base`, the `<base>` of its LIVE.md.
    No `Origin` is sent, so the service takes the request as no browser's."""

    def __init__(self, base: str, timeout_s: float = TIMEOUT_S) -> None:
        self._where = base.rstrip("/") + "/row"
        self._timeout_s = timeout_s

    def row(self, sensor: str, away_from: str) -> Row:
        body = {
            "sensor": sensor,
            "away_from": away_from,
            "step_mm": STEP_MM,
            "length_mm": LENGTH_MM,
        }
        asked = urllib.request.Request(
            self._where,
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(asked, timeout=self._timeout_s) as answer:
                status, text = answer.status, answer.read()
        except urllib.error.HTTPError as refused:
            raise RowFailed(
                f"{self._where}: {refused.code} {_said(refused.read())}"
            ) from None
        except (OSError, ValueError, http.client.HTTPException) as away:
            raise RowFailed(f"{self._where}: no answer ({away!r})") from None
        read = _row(text)
        if read is None:
            raise RowFailed(f"{self._where}: {status}, an answer that is not a row")
        return read


def _said(text: bytes) -> str:
    """The service's `error` and `reason`, or that it gave neither."""
    try:
        body = json.loads(text)
    except ValueError:
        return "and no error it said"
    if not isinstance(body, dict):
        return "and no error it said"
    fields = cast(dict[str, Any], body)
    return " ".join(str(fields[key]) for key in ("error", "reason") if key in fields)


def _row(text: bytes) -> Row | None:
    try:
        body = json.loads(text)
    except ValueError:
        return None
    if not isinstance(body, dict):
        return None
    fields = cast(dict[str, Any], body)
    points, frame = fields.get("points"), fields.get("frame")
    if not isinstance(points, list) or not isinstance(frame, str):
        return None
    read = [_point(each) for each in cast(list[object], points)]
    if any(each is None for each in read):
        return None
    return Row(tuple(each for each in read if each is not None), frame)


def _point(each: object) -> RowPoint | None:
    if not isinstance(each, dict):
        return None
    fields = cast(dict[str, Any], each)
    mm, score, occupied = (fields.get(key) for key in ("mm", "score", "occupied"))
    numbers = (mm, score)
    if any(isinstance(n, bool) or not isinstance(n, (int, float)) for n in numbers):
        return None
    if not isinstance(occupied, bool):
        return None
    return RowPoint(cast(float, mm), cast(float, score), occupied)
