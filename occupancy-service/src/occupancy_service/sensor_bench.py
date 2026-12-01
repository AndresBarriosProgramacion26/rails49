"""``sensor-bench``: how the processing time per frame grows with the number of sensors, on
recorded frames. The README's "The sensor bench" section gives the command line."""

import bisect
import math
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

import classifier
import r49

_STEP_PX = 1.0  # About how far apart the samples are that a track's length is measured from.


@dataclass(frozen=True)
class Fit:
    """A straight line through the mean processing times against the sensors scored: a fixed part
    and a cost per sensor, in milliseconds, and each mean's distance above the line."""

    fixed_ms: float
    per_sensor_ms: float
    from_line_ms: tuple[float, ...]


def fit(points: Sequence[tuple[int, float]]) -> Fit:
    """The least-squares line through ``points``, each the sensors scored and the mean time. It
    needs two different sensor counts."""
    n = len(points)
    mean_x = sum(x for x, _ in points) / n
    mean_y = sum(y for _, y in points) / n
    slope = sum((x - mean_x) * (y - mean_y) for x, y in points) / sum(
        (x - mean_x) ** 2 for x, _ in points
    )
    fixed = mean_y - slope * mean_x
    return Fit(fixed, slope, tuple(y - (fixed + slope * x) for x, y in points))


def sensors_along(tracks: Sequence[r49.Track], count: int) -> list[classifier.Sensor]:
    """``count`` sensors spaced evenly along ``tracks``, taken one after the other as one line,
    each half a spacing from where the line starts and ends, heading where its track runs."""
    # Each sample's distance along the line, with its segment and where on that segment it is.
    samples: list[tuple[float, r49.Segment, float]] = []
    length = 0.0
    for track in tracks:
        for a, b in pairwise(track.nodes):
            curve = r49.segment(a, b)
            n = max(4, math.ceil(math.hypot(b.x - a.x, b.y - a.y) / _STEP_PX))
            last = r49.point_at(curve, 0)
            samples.append((length, curve, 0.0))
            for k in range(1, n + 1):
                here = r49.point_at(curve, k / n)
                length += math.hypot(here.x - last.x, here.y - last.y)
                samples.append((length, curve, k / n))
                last = here
    distances = [sample[0] for sample in samples]
    sensors = []
    for index in range(count):
        at = (index + 0.5) * length / count
        after = max(1, bisect.bisect_left(distances, at))
        (d0, curve, t0), (d1, _, t1) = samples[after - 1], samples[after]
        t = t0 + (t1 - t0) * (at - d0) / (d1 - d0)
        point = r49.point_at(curve, t)
        sensors.append(
            classifier.Sensor(f"bench-{index}", point.x, point.y, r49.heading_at(curve, t))
        )
    return sensors
