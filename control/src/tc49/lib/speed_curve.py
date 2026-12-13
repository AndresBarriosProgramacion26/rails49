"""A locomotive's speed curve: the row `tc49/curves/state/curve/<addr>`, one
per decoder address, which `curves` publishes and keeps (GLOSSARY.md,
**Speed curve**; rails49/.github#90).

A row holds one curve for both ways a decoder runs: `points`, a list of
`[fraction, speed]` points, the fraction of the locomotive's maximum above 0
and at most 1 and the speed in mm/s on the track, both rising strictly from
each point to the next, the last at fraction 1. Beside them, `measured` is
the speed of the highest point fitted from measurements, absent where the
decoder has none, `measurements` counts what the curve was fitted from, and
`top` is the speed at fraction 1. Above `measured` the curve is assumed
(#1534).

`estimated`, where present, is the speed at fraction 1 on the straight line
from the origin through the highest point fitted to the passes made since the
decoder's top-speed CV was last written, or to all its passes where control
has not set the decoder. It is bound to no other field: it is fitted from
other passes than `top` and `measured` are, and can be above `top`
(rails49/.github#116).

Reading a curve: fraction 0 is speed 0. Between two points, and between the
origin and the first point, the speed lies on the straight line joining them.
Nothing is read above the last point, since it is at fraction 1. A payload
whose points do not end at fraction 1 is no row.

An address with no row reads as the assumed curve: one point, at fraction 1
and 250 km/h at the installation's scale. A locomotive with no measurements
that runs slower than that at full runs slower than asked, and its first stops
fall short of the sensor. One that runs faster than that at full runs faster
than asked until its first pass.
"""

import math
from dataclasses import dataclass
from typing import cast

from tc49.lib.bus import Payload
from tc49.lib.settings import mm_per_s

CURVE = "tc49/curves/state/curve"

ASSUMED_TOP_KMH = 250.0
"""The top speed, in scale km/h, an address with no measurements is assumed to
run at fraction 1."""

type Points = tuple[tuple[float, float], ...]
"""`(fraction, mm/s)` pairs, both rising from each to the next."""


def curve_topic(addr: str) -> str:
    """The row of the locomotive at `addr`."""
    return f"{CURVE}/{addr}"


@dataclass(frozen=True)
class SpeedCurve:
    """One row, read."""

    addr: str
    points: Points
    measured: float | None
    measurements: int
    top: float
    estimated: float | None = None


def speed_curve(payload: object) -> SpeedCurve | None:
    """The curve a row states, or None where it states none the contract
    allows. `top` is read as stated and not checked against the points;
    `measured`, where given, is above 0 and at most `top`; `estimated`, where
    given, is above 0 and checked against no other field."""
    if not isinstance(payload, dict):
        return None
    row = cast(dict[str, object], payload)
    addr = row.get("addr")
    points = _points(row.get("points"))
    measurements = row.get("measurements")
    top = _number(row.get("top"))
    if not isinstance(addr, str) or not addr or points is None:
        return None
    if isinstance(measurements, bool) or not isinstance(measurements, int):
        return None
    if measurements < 0 or top is None or not top > 0:
        return None
    measured = _number(row.get("measured")) if "measured" in row else None
    if "measured" in row and (measured is None or not 0 < measured <= top):
        return None
    estimated = _number(row.get("estimated")) if "estimated" in row else None
    if "estimated" in row and (estimated is None or not estimated > 0):
        return None
    return SpeedCurve(addr, points, measured, measurements, top, estimated)


def _points(stated: object) -> Points | None:
    if not isinstance(stated, list) or not stated:
        return None
    points: list[tuple[float, float]] = []
    last = (0.0, 0.0)
    for point in cast(list[object], stated):
        if not isinstance(point, list) or len(cast(list[object], point)) != 2:
            return None
        fraction, speed = (_number(value) for value in cast(list[object], point))
        if fraction is None or speed is None:
            return None
        # The origin before the first point makes "above 0" one more rise.
        if not (last[0] < fraction <= 1 and last[1] < speed):
            return None
        last = (fraction, speed)
        points.append(last)
    if last[0] != 1:
        return None
    return tuple(points)


def _number(stated: object) -> float | None:
    """A finite number, a boolean refused: JSON `true` is an `int` here."""
    if isinstance(stated, bool) or not isinstance(stated, (int, float)):
        return None
    if not math.isfinite(stated):
        return None
    return float(stated)


def said_curve(curve: SpeedCurve) -> Payload:
    """The row's payload without `at`, which the binding stamps."""
    said: Payload = {
        "addr": curve.addr,
        "points": [list(point) for point in curve.points],
    }
    if curve.measured is not None:
        said["measured"] = curve.measured
    said["measurements"] = curve.measurements
    said["top"] = curve.top
    if curve.estimated is not None:
        said["estimated"] = curve.estimated
    return said


def estimated_top(points: Points) -> float | None:
    """mm/s at fraction 1 on the line from the origin through the last of
    `points`, or None where there are none."""
    if not points:
        return None
    fraction, speed = points[-1]
    return speed / fraction


def speed_at(points: Points, fraction: float) -> float:
    """mm/s at `fraction`, from 0 to 1, on points whose last is at fraction 1."""
    last = (0.0, 0.0)
    for point in points:
        if fraction <= point[0]:
            return _between(last, point, fraction)
        last = point
    return last[1]


def fraction_for(curve: SpeedCurve, speed: float) -> float:
    """The fraction from 0 to 1 that gives `speed` mm/s, a magnitude, either
    way the decoder runs: 0 for no speed, 1 for a speed at or above `top`."""
    if speed <= 0:
        return 0.0
    last = (0.0, 0.0)
    for point in curve.points:
        if speed <= point[1]:
            # The same line read the other way, speed to fraction.
            return _between((last[1], last[0]), (point[1], point[0]), speed)
        last = point
    return 1.0


def _between(start: tuple[float, float], end: tuple[float, float], x: float) -> float:
    """y at `x` on the line from `start` to `end`, each `(x, y)`."""
    return start[1] + (x - start[0]) * (end[1] - start[1]) / (end[0] - start[0])


def assumed(addr: str, scale: str) -> SpeedCurve:
    """The curve of an address with no measurements: `ASSUMED_TOP_KMH` at
    fraction 1, at `scale`."""
    top = mm_per_s(ASSUMED_TOP_KMH, scale)
    return SpeedCurve(addr, ((1.0, top),), None, 0, top)
