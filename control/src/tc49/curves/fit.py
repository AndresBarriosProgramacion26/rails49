"""A locomotive's speed curve fitted to its measurements (GLOSSARY.md, **Speed
curve**; rails49/.github#90, #1534, #1542).

One curve per decoder, fitted over its measurements whatever their direction.
It is piecewise linear and rising, passes through speed 0 at fraction 0, and
ends at fraction 1. With no measurements it is the line to `ASSUMED_TOP_KMH`,
250 km/h, at the installation's scale.

A pass where the train stalled is left out of the fit: one whose speed ÷
fraction is under `STALLED` of the median of speed ÷ fraction over the
decoder's measurements. The speed written to the locomotive did not change
during it, but the train crawled or stopped, uphill at low power, on dirty
track or held by a hand. Fitted, it would pull the curve down, and a curve
that reads low makes the train run faster than asked (#1555). The pass stays
in the decoder's record.

The measurements kept are fitted as follows. Each goes to its bin of fraction,
`fraction_bin` of `tc49.lib.decoders`, the bins the store keeps measurements
by. Each non-empty bin gives one point, the mean of its fractions and of its
speeds, weighted by its count. In
order of fraction, a point whose speed is not above the one before it is
pooled with it, the pool being the weighted mean of their fractions and of
their speeds, until the speeds rise strictly (pool adjacent violators).

Above the highest fitted point `(f, s)`, where `f` is under 1, the curve is
assumed: one more point at fraction 1, at the higher of
`ASSUMED_TOP_KMH` at the scale and `s / f`, the line from the origin through
the highest point. Where the highest fitted point is at fraction 1, the curve
ends there.
"""

import math
import statistics
from collections.abc import Sequence

from tc49.lib.decoders import BINS, fraction_bin
from tc49.lib.settings import mm_per_s
from tc49.lib.speed_curve import ASSUMED_TOP_KMH, Points, SpeedCurve, assumed

type Point = tuple[float, float]
"""A fraction's magnitude and the speed measured at it, in mm/s."""

STALLED = 0.5
"""A pass whose speed ÷ fraction is under this share of the decoder's median
speed ÷ fraction stalled, and is left out of the fit."""


def fitted(addr: str, measurements: Sequence[Point], scale: str) -> SpeedCurve:
    """The curve of the locomotive at `addr` from its measurements, in any
    order. Its `measurements` counts the measurements kept."""
    kept = _kept(measurements)
    fitted_points = _points(kept)
    if not fitted_points:
        return assumed(addr, scale)
    fraction, highest_measured = fitted_points[-1]
    if fraction < 1:
        top = max(mm_per_s(ASSUMED_TOP_KMH, scale), highest_measured / fraction)
        fitted_points = (*fitted_points, (1.0, top))
    return SpeedCurve(
        addr, fitted_points, highest_measured, len(kept), fitted_points[-1][1]
    )


def points(measurements: Sequence[Point]) -> Points:
    """The fitted points: empty where nothing is kept."""
    return _points(_kept(measurements))


def _kept(measurements: Sequence[Point]) -> list[Point]:
    """The measurements fitted: each with a fraction above 0 and not above 1
    and a speed above 0, and not stalled."""
    valid = [(f, s) for f, s in measurements if 0 < f <= 1 and s > 0]
    if not valid:
        return []
    usual = statistics.median(s / f for f, s in valid)
    return [(f, s) for f, s in valid if s / f >= STALLED * usual]


def _points(kept: Sequence[Point]) -> Points:
    """The points fitted to the measurements kept."""
    bins: list[list[Point]] = [[] for _ in range(BINS)]
    for fraction, speed in kept:
        bins[fraction_bin(fraction)].append((fraction, speed))
    # Each pool is (weight, fraction, speed).
    pools: list[tuple[int, float, float]] = []
    for pooled in bins:
        if not pooled:
            continue
        pool = (
            len(pooled),
            math.fsum(f for f, _ in pooled) / len(pooled),
            math.fsum(s for _, s in pooled) / len(pooled),
        )
        while pools and pool[2] <= pools[-1][2]:
            pool = _pooled(pools.pop(), pool)
        pools.append(pool)
    return tuple((fraction, speed) for _, fraction, speed in pools)


def _pooled(
    first: tuple[int, float, float], second: tuple[int, float, float]
) -> tuple[int, float, float]:
    """Two pools as one: their weights added, their fractions and speeds
    averaged by weight."""
    weight = first[0] + second[0]
    return (
        weight,
        (first[0] * first[1] + second[0] * second[1]) / weight,
        (first[0] * first[2] + second[0] * second[2]) / weight,
    )
