"""Three presses of `adjust` bring a simulated decoder's top speed within 100%
to 120% of its car's maximum speed (#1618).

The decoder runs straight-through: with the top CV at `cv`, a fraction `x`
gives `top_speed(cv) * x` mm/s. In four of the six the make file's scale is
off: each step of the CV changes the logarithm of the top speed 1.2 or 0.8
times as much as the file says.
"""

import random
from collections.abc import Callable

import pytest

from tc49.curves.fit import points
from tc49.lib.decoders import Decoder, Measurement, appended, passes_since, rescaled
from tc49.lib.makes import shipped
from tc49.lib.settings import mm_per_s
from tc49.lib.top_speed import fraction_reaching, new_top, ratio_applied, target

type TopSpeed = Callable[[float, int], float]
"""The top speed in mm/s from the speed at the full value and the CV."""

DECODERS: dict[str, tuple[str, TopSpeed, int | None]] = {
    "linear": (
        "lenz-silver-plus-mini",
        lambda at_full, cv: at_full * (cv / 255),
        1,
    ),
    "linear file, 1.2": (
        "lenz-silver-plus-mini",
        lambda at_full, cv: at_full * (cv / 255) ** 1.2,
        1,
    ),
    "linear file, 0.8": (
        "lenz-silver-plus-mini",
        lambda at_full, cv: at_full * (cv / 255) ** 0.8,
        1,
    ),
    "ratio": (
        "doehler-haass-dh05c",
        lambda at_full, cv: at_full * 1.017 ** (cv - 127),
        None,
    ),
    "ratio file, 1.2": (
        "doehler-haass-dh05c",
        lambda at_full, cv: at_full * (1.017**1.2) ** (cv - 127),
        None,
    ),
    "ratio file, 0.8": (
        "doehler-haass-dh05c",
        lambda at_full, cv: at_full * (1.017**0.8) ** (cv - 127),
        None,
    ),
}

RANGES = {"0.2 to 1.0": (0.2, 1.0), "0.1 to 0.4": (0.1, 0.4)}
"""The speeds a pass is asked at, as shares of the maximum speed."""


def at(t: int) -> str:
    return f"2026-12-10T00:{t // 60:02d}:{t % 60:02d}Z"


def run(decoder: str, speeds: str, seed: int) -> tuple[float, list[float]]:
    """The car's maximum speed and the decoder's top speed after each of
    three presses, in mm/s."""
    make, top_speed, start = DECODERS[decoder]
    top = shipped()[make].top
    lowest, highest = RANGES[speeds]
    draw = random.Random(seed)
    max_speed = draw.uniform(40, 200)
    maximum = mm_per_s(max_speed, "N")
    at_full = draw.uniform(1.3, 5.0) * maximum
    cv = top.full
    record = Decoder("11", ())
    t = 0
    set_at = at(0)
    after: list[float] = []
    for _ in range(3):
        for _ in range(60):
            asked = draw.uniform(lowest, highest) * maximum
            fraction = round(min(1.0, asked / top_speed(at_full, cv)), 6)
            speed = round(
                top_speed(at_full, cv) * fraction * (1 + draw.gauss(0, 0.02)), 1
            )
            t += 1
            one = Measurement(
                at(t), fraction, "forward", speed, "up_w", "up_w.A", 2.0, 200, 3
            )
            record = appended(record, one)
        t += 1
        since = passes_since(record.measurements, set_at)
        f = fraction_reaching(
            points([(m.fraction, m.speed) for m in since]), target(max_speed, "N")
        )
        new = new_top(top, cv, f, start)
        if new != cv:
            record = Decoder(
                "11", rescaled(record.measurements, ratio_applied(top, cv, new))
            )
            cv = new
            set_at = at(t)
        after.append(top_speed(at_full, cv))
    return maximum, after


@pytest.mark.parametrize("seed", range(20))
@pytest.mark.parametrize("speeds", RANGES)
@pytest.mark.parametrize("decoder", DECODERS)
def test_three_presses_bring_the_top_speed_within_the_band(
    decoder: str, speeds: str, seed: int
) -> None:
    maximum, after = run(decoder, speeds, seed)
    assert maximum <= after[2] <= 1.2 * maximum


@pytest.mark.parametrize("seed", range(20))
@pytest.mark.parametrize("speeds", RANGES)
@pytest.mark.parametrize("decoder", ["linear", "ratio"])
def test_where_the_make_file_is_right_one_press_does(
    decoder: str, speeds: str, seed: int
) -> None:
    maximum, after = run(decoder, speeds, seed)
    assert maximum <= after[0] <= 1.2 * maximum
