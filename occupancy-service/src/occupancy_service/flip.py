"""The camera's delay for one flip of a screen in front of it, between black and white."""

from collections.abc import Iterable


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
