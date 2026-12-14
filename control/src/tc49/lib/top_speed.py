"""The top-speed CV that brings a decoder to a target speed (#1618).

`throttle_maximum` is how fast a throttle may run a train: 120% of its
maximum speed, rounded up to a multiple of 5 km/h (#1852).

`adjust` of the `curves` app brings a decoder's top speed to `target`, the
throttle maximum of its car's maximum speed. It finds `f`, the fraction at which the
points fitted to the passes since the top CV was last written reach the
target, with `fraction_reaching`; writes `new_top`, the value that
multiplies the top speed by `f` on the make's scale; and rescales the
measurements by `ratio_applied`, how many times the top speed is taken to
have changed. None of them reads a bus, a store or a make file.

`target`, `fraction_reaching` and `ratio_applied` are not rounded.
`new_top` is rounded to the nearest whole number, a half going up, then
held between the lowest value it may take and the make's full value.
"""

import math

from tc49.lib.makes import Top
from tc49.lib.settings import mm_per_s
from tc49.lib.speed_curve import Points, SpeedCurve, fraction_for

THROTTLE_SHARE = 1.2
"""The share of a train's maximum speed a throttle may run it at, before
rounding up."""


def throttle_maximum(maximum: float) -> int:
    """How fast a throttle may run a train whose maximum speed is `maximum`
    scale km/h: `THROTTLE_SHARE` of it rounded up to a multiple of 5 km/h.
    The share is rounded to 9 places first, so that 1.2 times 75 is 90."""
    return 5 * math.ceil(round(THROTTLE_SHARE * maximum / 5, 9))


def target(max_speed: float, scale: str) -> float:
    """The target in mm/s on the track for a car whose maximum speed is
    `max_speed` scale km/h, at the installation's `scale`: its
    `throttle_maximum`."""
    return mm_per_s(throttle_maximum(max_speed), scale)


def fraction_reaching(points: Points, speed: float) -> float:
    """The fraction at which fitted `points`, without the assumed point at
    fraction 1, reach `speed` mm/s: as `fraction_for` reads them up to the
    highest point `(f, s)`, and `f * speed / s` above it, which may be
    above 1. No point raises `ValueError`."""
    if not points:
        raise ValueError("no fitted point")
    highest, top = points[-1]
    if speed > top:
        return highest * speed / top
    return fraction_for(SpeedCurve("", points, top, 0, top), speed)


def new_top(top: Top, current: int, f: float, start: int | None) -> int:
    """The top CV's value that multiplies the top speed by `f`, from
    `current`, the value the record holds for it. `start` is the value the
    record holds for the start CV where the make has a `mid`, else None.

    `current * f` on a linear scale, `current + log f / log ratio`
    otherwise, rounded with a half going up (`round` sends a half to the
    even number). Then at least `top.low`, at least `start + 2`, so that
    the mid value lies between the start and the top, and at most
    `top.full`, which wins over `start + 2`."""
    if top.ratio is None:
        exact = current * f
    else:
        exact = current + math.log(f) / math.log(top.ratio)
    least = top.low if start is None else max(top.low, start + 2)
    return min(max(math.floor(exact + 0.5), least), top.full)


def ratio_applied(top: Top, old: int, new: int) -> float:
    """How many times the top speed is taken to have changed when the top
    CV goes from `old` to `new`: `new / old` on a linear scale,
    `ratio ** (new - old)` otherwise."""
    if top.ratio is None:
        return new / old
    return top.ratio ** (new - old)
