"""A train's speed under momentum, read off `Momentum` with a clock, a roster
and no bus (#1840, GLOSSARY.md, **Momentum**).

Run in N. `express` is `test_block_speeds.py`'s locomotive at address `3`:
maximum speed 80 km/h, acceleration 10 and deceleration 15 km/h per second,
full-power speed 40 km/h, on the assumed curve, 250 km/h at full. A step is
0.1 s, so it gains 1 km/h a step and loses 1.5, the first step of a change
half that.
"""

import math
from collections.abc import Callable
from itertools import pairwise

import pytest

from tc49.layout.momentum import STEP_S, Ahead, Momentum, Rates
from tc49.lib.payload import Tuning
from tc49.lib.settings import kmh as to_kmh
from tc49.lib.settings import mm_per_s
from tc49.lib.speed_curve import Points, SpeedCurve, speed_at
from tests.layout.momentum_rig import (
    FROM_STANDSTILL,
    TRAIN,
    Rig,
    car,
    centered_roster,
    near,
    powered,
    rated_roster,
    starts_at,
)
from tests.layout.railroad import THROTTLE, line, stock

SINGLE = "single"
"""The bench's train of one locomotive at address `3` (`stock`)."""

RATED = "rated"
"""The train `rated_roster` makes up."""


def later(rig: Rig, seconds: float) -> None:
    """The clock moved on `seconds`, `step` called once."""
    rig.clock.advance(rig.clock.now + seconds)
    rig.momentum.step()


def on(rig: Rig, addr: str) -> list[float]:
    """The speeds written to `addr`, in scale km/h."""
    return [speed for _at, written, speed in rig.written if written == addr]


def fractions(rig: Rig) -> list[tuple[str, float]]:
    """Each speed written, as the address and the fraction of full."""
    return [(addr, round(speed / 250, 6)) for _at, addr, speed in rig.written]


def on_curve(rig: Rig, points: Points) -> list[float]:
    """Every speed written, read back off `points` as scale km/h, to three
    places."""
    return [
        round(to_kmh(speed_at(points, abs(fraction)), "N"), 3)
        * (1 if fraction >= 0 else -1)
        for _addr, fraction in fractions(rig)
    ]


def row(addr: str, points: Points, measured: bool = True) -> SpeedCurve:
    """The speed curve row of the locomotive at `addr`, with `measured` at its
    top or without it."""
    top = points[-1][1]
    return SpeedCurve(addr, points, top if measured else None, 1, top)


# -- a speed asked during a change ---------------------------------------------
#
# `single` is the bench's locomotive at address `3`: 10 km/h per second up and
# 15 down, no maximum speed and no full-power speed below it.


def test_a_train_released_while_slowing_the_other_way_goes_through_0() -> None:
    """The train backs at 30 km/h, is asked 0, and half a second later, still
    slowing, is asked 60 km/h the other way: down to `0.0` and then up."""
    rig = Rig(stock())
    rig.momentum.ask(SINGLE, -30.0)
    rig.runs(3.0)
    assert rig.kmh()[-1] == -30.0
    rig.momentum.ask(SINGLE, 0.0)
    rig.runs(0.5)
    assert rig.kmh()[-6:] == [-29.25, -27.75, -26.25, -24.75, -23.25, -21.75]
    rig.written.clear()

    rig.momentum.ask(SINGLE, 60.0)
    assert rig.kmh() == []

    rig.runs(1.5)
    slowing = [-(20.25 - 1.5 * step) for step in range(14)]
    assert rig.kmh() == [*slowing, 0.0]
    rig.runs(6.0)
    assert rig.kmh() == [*slowing, 0.0, *(float(step) for step in range(1, 61))]
    rig.runs(1.0)
    assert len(rig.kmh()) == 75


def test_a_lower_speed_asked_on_the_way_up_is_stepped_to_when_the_step_was_due() -> (
    None
):
    """Going up to 30 km/h, the train is at 5.5 when it is asked 2: nothing
    is written in that turn, and the next step, a tenth of a second after the
    last, goes down at 15 km/h per second."""
    rig = Rig(stock())
    rig.momentum.ask(SINGLE, 30.0)
    rig.runs(0.5)
    assert rig.kmh()[-1] == 5.5
    rig.written.clear()

    later(rig, 0.05)
    rig.momentum.ask(SINGLE, 2.0)
    assert rig.kmh() == []
    later(rig, 0.04)
    assert rig.kmh() == []

    later(rig, 0.02)
    assert rig.kmh() == [4.0]
    rig.runs(1.0)
    assert rig.kmh() == [4.0, 2.5, 2.0]


def test_a_higher_speed_asked_on_the_way_down_is_stepped_to_at_the_rate_up() -> None:
    rig = Rig(stock())
    rig.momentum.ask(SINGLE, 20.0)
    rig.runs(2.0)
    rig.momentum.ask(SINGLE, 0.0)
    rig.runs(0.2)
    assert rig.kmh()[-3:] == [19.25, 17.75, 16.25]
    rig.written.clear()

    rig.momentum.ask(SINGLE, 18.5)
    assert rig.kmh() == []

    rig.runs(1.0)
    assert rig.kmh() == [17.25, 18.25, 18.5]


# -- a start from standstill ramps from 0 ---------------------------------------


def test_a_start_from_standstill_ramps_from_0_whatever_the_curve_measured() -> None:
    """The curve's first point is at 40 km/h. Asked 30 km/h, the train steps
    up from 0 as it does with no curve row."""
    measured = Rig(stock())
    measured.momentum.curve(row("3", starts_at(40)))
    assumed = Rig(stock())

    for rig in (measured, assumed):
        rig.momentum.ask(SINGLE, 30.0)
        rig.runs(0.3)

    assert on_curve(measured, starts_at(40)) == assumed.kmh() == [0.5, 1.5, 2.5, 3.5]


def test_a_train_of_two_locomotives_ramps_from_0_whatever_their_curves_measured() -> (
    None
):
    """Car 8's curve starts at 15 km/h and car 4's at 40. Car 4 is coupled
    `reverse`, so it is written the other sign."""
    curves = {"8": starts_at(15), "4": starts_at(40)}
    measured = Rig(stock())
    for addr, points in curves.items():
        measured.momentum.curve(row(addr, points))
    assumed = Rig(stock())

    for rig in (measured, assumed):
        rig.momentum.ask("topped", 30.0)
        rig.runs(0.3)

    assert [addr for _at, addr, _speed in measured.written] == [
        addr for _at, addr, _speed in assumed.written
    ]
    read_back = [
        math.copysign(to_kmh(speed_at(curves[addr], abs(speed) / 250), "N"), speed)
        for _at, addr, speed in measured.written
    ]
    assert read_back == near([speed for _at, _addr, speed in assumed.written])
    assert assumed.written[:2] == [(0.0, "8", 0.5), (0.0, "4", -0.5)]


def test_a_train_with_no_curve_row_starts_with_a_half_step() -> None:
    rig = Rig(stock())

    rig.momentum.ask(SINGLE, 60.0)

    assert rig.kmh() == [0.5]


def test_a_train_whose_row_has_no_measured_starts_with_a_half_step() -> None:
    rig = Rig(stock())
    rig.momentum.curve(row("3", starts_at(20), measured=False))

    rig.momentum.ask(SINGLE, 60.0)

    assert on_curve(rig, starts_at(20)) == [0.5]


def test_a_start_after_a_change_of_direction_through_0_ramps_from_0() -> None:
    """The train backs at 30 km/h, is asked 0, and is asked 60 km/h the other
    way while it still slows: down to `0.0`, then up from 0 as it goes with
    no curve row. The curve's first point is at 40 km/h."""
    measured = Rig(stock())
    measured.momentum.curve(row("3", starts_at(40)))
    assumed = Rig(stock())

    for rig in (measured, assumed):
        rig.momentum.ask(SINGLE, -30.0)
        rig.runs(3.5)
        rig.momentum.ask(SINGLE, 0.0)
        rig.runs(0.5)
        rig.written.clear()
        rig.momentum.ask(SINGLE, 60.0)
        rig.runs(2.0)

    written = on_curve(measured, starts_at(40))
    assert written == assumed.kmh()
    assert written[written.index(0.0) + 1 :][:3] == [1.0, 2.0, 3.0]


# -- a train holds the curves it started with until it stands ------------------


def at_30() -> Rig:
    """`single` started with no curve row and running steady at 30 km/h,
    fraction 0.12 on the assumed curve, what was written taken out."""
    rig = Rig(stock())
    rig.momentum.ask(SINGLE, 30.0)
    rig.runs(4.0)
    assert rig.kmh()[-1] == 30.0
    rig.written.clear()
    return rig


def test_a_curve_row_that_comes_while_the_train_runs_moves_no_fraction() -> None:
    """A line to 100 km/h at full gives 30 km/h as fraction 0.3. Asked 20
    km/h, the train slows on the assumed curve it started with: a half step,
    then 1.5 km/h a step, each 0.006 of full."""
    rig = at_30()

    rig.momentum.curve(row("3", line(100)))
    rig.momentum.ask(SINGLE, 20.0)
    rig.runs(1.0)

    assert rig.kmh() == near([29.25, 27.75, 26.25, 24.75, 23.25, 21.75, 20.25, 20.0])
    written = [0.12] + [fraction for _addr, fraction in fractions(rig)]
    assert all(
        round(abs(after - before), 6) <= 0.006 for before, after in pairwise(written)
    )


def test_a_curve_row_that_comes_while_the_train_runs_moves_no_top_speed() -> None:
    """The row's top is 40 km/h. Asked 60 km/h, the train runs up to it on
    the assumed curve, whose top is 250 km/h."""
    rig = at_30()

    rig.momentum.curve(row("3", TOP_40, measured=False))
    rig.momentum.ask(SINGLE, 60.0)
    rig.runs(5.0)

    assert rig.kmh()[-1] == 60.0


def test_the_start_after_the_train_stood_reads_the_row_that_came_while_it_ran() -> None:
    rig = at_30()
    rig.momentum.curve(row("3", line(100)))
    rig.momentum.ask(SINGLE, 0.0)
    rig.runs(3.0)
    assert rig.kmh()[-1] == 0.0
    rig.written.clear()

    rig.momentum.ask(SINGLE, 30.0)
    rig.runs(0.2)

    assert on_curve(rig, line(100)) == near([0.5, 1.5, 2.5])


# -- a train's rates are its locomotives' --------------------------------------


def ramps(rig: Rig) -> tuple[list[float], list[float]]:
    """The first three speeds written to car 3 as `rated` is asked 60 km/h
    from standstill, and the first three as it is asked 0 again."""

    def written() -> list[float]:
        speeds = on(rig, "3")
        rig.written.clear()
        return speeds

    rig.momentum.ask(RATED, 60.0)
    rig.runs(0.2)
    up = written()
    rig.runs(6.0)
    assert written()[-1] == 60.0
    rig.momentum.ask(RATED, 0.0)
    rig.runs(0.2)
    return up, written()


def test_a_train_speeds_up_and_slows_down_at_its_locomotives_rates() -> None:
    assert ramps(Rig(rated_roster(car("3", up=20, down=40)))) == (
        [1.0, 3.0, 5.0],
        [58.0, 54.0, 50.0],
    )


def test_a_train_of_two_locomotives_takes_the_lower_of_each_rate() -> None:
    rig = Rig(rated_roster(car("3", up=30, down=40), car("4", up=20, down=60)))

    assert ramps(rig) == ([1.0, 3.0, 5.0], [58.0, 54.0, 50.0])


def test_a_train_whose_locomotives_state_no_rates_runs_at_the_defaults() -> None:
    assert ramps(Rig(rated_roster(car("3"), car("4")))) == (
        [1.5, 4.5, 7.5],
        [57.75, 53.25, 48.75],
    )


def test_a_train_with_no_locomotive_runs_at_the_defaults() -> None:
    """Its cars' stated rates are not a locomotive's, and count for
    nothing."""
    rig = Rig(rated_roster(car("3", "passenger", up=20, down=40)))

    assert ramps(rig) == ([1.5, 4.5, 7.5], [57.75, 53.25, 48.75])


# -- above its full-power speed a train gains speed more slowly ----------------


def test_a_train_gains_speed_more_slowly_above_its_full_power_speed() -> None:
    """3 km/h a step below 20 km/h, 1.5 a step at 40 and 0.75 a step at 80.
    Each speed asked starts a change, so its first step is half a step."""
    rig = Rig(rated_roster(powered()))

    rig.momentum.ask(RATED, 40.0)
    rig.runs(0.8)
    assert on(rig, "3") == near(FROM_STANDSTILL)
    rig.runs(5.0)
    assert on(rig, "3")[-1] == 40.0
    rig.written.clear()

    rig.momentum.ask(RATED, 80.0)
    rig.runs(0.1)
    assert on(rig, "3") == near([40.75, 42.222393])
    rig.runs(15.0)
    assert on(rig, "3")[-1] == 80.0
    rig.written.clear()

    rig.momentum.ask(RATED, 100.0)
    rig.runs(0.1)
    assert on(rig, "3") == near([80.375, 81.121501])


def test_a_lever_above_the_maximum_speed_keeps_gaining_more_slowly() -> None:
    """At 100 km/h, above the maximum of 80, the rate is 30 × 20 ÷ 100,
    6 km/h per second."""
    rig = Rig(rated_roster(powered()))
    rig.momentum.ask(RATED, 100.0)
    rig.runs(12.0)
    assert on(rig, "3")[-1] == 100.0
    rig.written.clear()

    rig.momentum.ask(RATED, 120.0)
    rig.runs(0.1)

    assert on(rig, "3") == near([100.3, 100.898205])


def test_a_train_of_two_locomotives_gains_speed_at_the_lower_rate_at_each_speed() -> (
    None
):
    """Car 3 gains 30 km/h per second up to 20 km/h and 600 ÷ `v` above. Car
    4 gains 20 up to 60 km/h, 50 % of 120, and 1200 ÷ `v` above. The lower
    is 20 up to 30 km/h and 600 ÷ `v` above."""
    rig = Rig(rated_roster(powered(), car("4", up=20, maximum=120, full_power=50)))

    rig.momentum.ask(RATED, 60.0)
    rig.runs(1.6)

    assert on(rig, "3") == near([*(1.0 + 2.0 * step for step in range(16)), 32.935484])


def test_a_full_power_of_100_gains_speed_at_one_rate_up_to_the_maximum() -> None:
    rig = Rig(rated_roster(car("3", full_power=100)))

    rig.momentum.ask(RATED, 60.0)
    rig.runs(2.0)

    assert on(rig, "3") == [*(1.5 + 3.0 * step for step in range(20)), 60.0]


def test_a_train_with_no_locomotive_gains_speed_at_the_defaults() -> None:
    """30 km/h per second up to 19.8 km/h, 33 % of 60, and 594 ÷ `v` above.
    Its car's stated full-power speed is not a locomotive's, and counts for
    nothing."""
    rig = Rig(rated_roster(car("3", "passenger", maximum=80, full_power=25)))

    rig.momentum.ask(RATED, 60.0)
    rig.runs(0.8)

    assert on(rig, "3") == near([1.5, 4.5, 7.5, 10.5, 13.5, 16.5, 19.5, 22.5, 25.14])


# -- a train runs no faster than its top speed ---------------------------------


TOP_40: Points = ((0.1, mm_per_s(4, "N")), (1.0, mm_per_s(40, "N")))
"""A curve whose top speed is 40 km/h, in N."""


def test_a_limit_above_the_top_speed_runs_the_train_at_its_top_speed() -> None:
    """Asked 60 km/h, with a maximum speed below it and above it."""
    for maximum in (50, 120):
        rig = Rig(rated_roster(car("3", maximum=maximum, full_power=100)))
        rig.momentum.curve(row("3", TOP_40, measured=False))

        rig.momentum.ask(RATED, 60.0)
        rig.runs(5.0)

        assert on_curve(rig, TOP_40)[-1] == 40.0


# -- a throttle tunes its train's rates -----------------------------------------


def on_the_way_up() -> Rig:
    """`rated`, at 20 km/h per second up and 40 down, three steps into a
    start towards 60 km/h, what was written taken out."""
    rig = Rig(rated_roster(car("3", up=20, down=40)))
    rig.momentum.ask(RATED, 60.0)
    rig.runs(0.2)
    assert rig.kmh() == [1.0, 3.0, 5.0]
    rig.written.clear()
    return rig


def tuned(up: float, down: float, full_power: float) -> Tuning:
    return Tuning(RATED, THROTTLE, up, down, full_power)


def said(rates: Rates) -> tuple[float, float, float]:
    """The acceleration, deceleration and full-power speed `state/speeds`
    says."""
    return (rates.acceleration, rates.deceleration, rates.full_power)


def test_a_tuned_rate_applies_from_the_next_step_of_a_change_under_way() -> None:
    rig = on_the_way_up()

    rig.momentum.tune(tuned(10, 30, 19.8))
    rig.runs(0.2)

    assert rig.kmh() == [6.0, 7.0]
    assert said(rig.momentum.rates(RATED)) == (10, 30, 19.8)


def test_a_tuned_full_power_speed_applies_from_the_next_step_of_a_change_under_way() -> (
    None
):
    """Tuned to 5 km/h at 5 km/h: 2 km/h a step to 7, then 20 × 5 ÷ 7 km/h
    per second, where the train's own 19.8 km/h gives 2 km/h a step to 9
    (#1577)."""
    rig = on_the_way_up()

    rig.momentum.tune(tuned(20, 40, 5))
    rig.runs(0.2)

    assert rig.kmh() == near([7.0, 8.428571])
    assert said(rig.momentum.rates(RATED)) == (20, 40, 5)


def test_a_tuned_deceleration_applies_to_a_slowing_under_way() -> None:
    rig = Rig(rated_roster(car("3", up=20, down=40)))
    rig.momentum.ask(RATED, 60.0)
    rig.runs(6.0)
    rig.momentum.ask(RATED, 0.0)
    rig.written.clear()

    rig.momentum.tune(tuned(20, 10, 19.8))
    rig.runs(0.2)

    assert rig.kmh() == [57.0, 56.0]


# -- a braking for the target of a centered stop --------------------------------


def braking(deceleration: float = 15) -> Rig:
    """`express`, 200 mm, with this deceleration, running steady at 30 km/h
    into a 1000 mm block whose far sensor `b.B` shows `stop`, in a centered
    stop, and braking for its target below 29 km/h: `written` starts
    there."""
    rig = Rig(centered_roster(200, deceleration))
    rig.momentum.ask(TRAIN, 30.0)
    rig.runs(4.0)
    rig.ahead = Ahead("centered", "b.B", 1000.0, True, rig.momentum.ran(TRAIN), 600.0)
    while rig.momentum.braking(TRAIN) is None or rig.momentum.speed(TRAIN) >= 29.0:
        rig.runs(STEP_S)
    rig.written.clear()
    return rig


def steps(kmh: list[float]) -> list[float]:
    """How much each write took off the one before, in km/h."""
    return [round(before - after, 6) for before, after in pairwise(kmh)]


def test_a_levers_0_during_a_braking_falls_at_the_trains_deceleration_above_it() -> (
    None
):
    """With a deceleration of 60 km/h per second the braking is held to the
    final braking rate, 45, 4.5 km/h a step: from the step after the lever's
    `0` the speed falls at 60, 6 km/h a step."""
    rig = braking(deceleration=60)
    rig.runs(0.2)
    assert steps(rig.kmh()) == pytest.approx([4.5])
    rig.written.clear()

    rig.momentum.lever_zero(TRAIN)
    rig.runs(1.0)

    falling = rig.kmh()
    assert falling[-1] == 0.0
    assert steps(falling)[:-1] == pytest.approx([6.0] * (len(falling) - 2))


def test_shunting_leaves_a_braking_as_it_is_after_a_levers_0() -> None:
    """Shunting's deceleration, 45 km/h per second, is above the braking's
    rate and `express`'s own 15 (#1909)."""
    plain, shunted = braking(), braking()

    shunted.momentum.shunt(TRAIN, True)
    for rig in (plain, shunted):
        rig.momentum.lever_zero(TRAIN)
        rig.runs(30.0)

    assert shunted.momentum.shunting(TRAIN)
    assert shunted.kmh() == plain.kmh()


def lasts(rig: Rig, late: float, stalled: float = 0.0) -> float:
    """How long after now the braking's `0.0` is written, where `step` is
    called `late` seconds after each step is due, as a loop that waits for
    `due()` and is then held up does. `stalled` is how late its first call
    is on top."""
    began = rig.clock.now
    rig.clock.now = began + stalled
    while 0.0 not in rig.kmh():
        due = rig.momentum.due()
        assert due is not None
        later(rig, max(due - rig.clock.now, 0.0) + late)
    return rig.clock.now - began


def test_a_loop_late_at_every_step_does_not_lengthen_the_braking() -> None:
    """A loop 20 ms late at each step writes the `0.0` 20 ms late, not once
    for each step."""
    on_time, late = braking(), braking()

    assert lasts(late, late=0.02) == pytest.approx(
        lasts(on_time, late=0.0) + 0.02, abs=0.001
    )


def test_a_loop_held_up_catches_the_braking_up() -> None:
    """The steps that came due in 0.3 s are written one a call, each call at
    once after the last, and the `0.0` comes when it was due."""
    on_time, held_up = braking(), braking()

    assert lasts(held_up, late=0.0, stalled=0.3) == pytest.approx(
        lasts(on_time, late=0.0), abs=0.001
    )
    assert held_up.kmh() == on_time.kmh()


def test_a_curve_row_that_comes_during_a_braking_moves_no_step_of_it() -> None:
    """A line to 100 km/h at full would write each speed as a larger
    fraction."""
    quiet, fitted_during = braking(), braking()

    fitted_during.momentum.curve(row("3", line(100)))
    for rig in (quiet, fitted_during):
        rig.runs(30.0)

    assert fitted_during.kmh() == quiet.kmh()
    assert quiet.kmh()[-1] == 0.0


# -- a change of speed ---------------------------------------------------------


def test_a_change_of_speed_rises_at_the_acceleration_and_falls_at_the_deceleration() -> (
    None
):
    rig = Rig()

    rig.momentum.ask(TRAIN, 3.0)
    rig.runs(0.5)
    rig.momentum.ask(TRAIN, 0.0)
    rig.runs(0.5)

    assert rig.kmh() == [0.5, 1.5, 2.5, 3.0, 2.25, 0.75, 0.0]
    assert not rig.momentum.under_way(TRAIN)
    assert rig.momentum.written("3") == 0.0
    assert rig.momentum.changes("3") == 7


# -- a throttle's lowered lever coasts ------------------------------------------
#
# Coasting takes off 0.5 km/h a step, 0.25 in the first.


def levered(kmh: float, deceleration: float = 15) -> Rig:
    """`express` with this deceleration, its throttle's lever at `kmh` and the
    train running steady there, what was written taken out."""
    rig = Rig(centered_roster(200, deceleration))
    rig.momentum.lever(TRAIN, kmh)
    rig.runs(20.0)
    assert rig.kmh()[-1] == kmh
    rig.written.clear()
    return rig


@pytest.mark.parametrize("deceleration", [3, 15, 45])
def test_a_levers_0_coasts_the_train_to_a_stand_whatever_its_deceleration(
    deceleration: float,
) -> None:
    rig = levered(80.0, deceleration)
    lowered = rig.clock.now

    rig.momentum.lever(TRAIN, 0.0)
    rig.runs(20.0)

    assert rig.kmh() == near([*(79.75 - 0.5 * step for step in range(160)), 0.0])
    assert rig.written[-1][0] - lowered == pytest.approx(16.0)
    assert not rig.momentum.under_way(TRAIN)


@pytest.mark.parametrize("way", [1, -1])
def test_a_lever_lowered_to_a_lower_speed_coasts_the_train_to_it(way: int) -> None:
    rig = levered(80.0 * way)

    rig.momentum.lever(TRAIN, 40.0 * way)
    rig.runs(20.0)

    falling = [*(79.75 - 0.5 * step for step in range(80)), 40.0]
    assert rig.kmh() == near([way * speed for speed in falling])
    assert rig.momentum.speed(TRAIN) == 40.0 * way


def test_a_lever_raised_while_the_train_coasts_gains_speed_at_the_acceleration() -> (
    None
):
    """10 km/h per second up to the full-power speed, 40 km/h, and 10 × 40 ÷
    `v` above it."""
    rig = levered(40.0)
    rig.momentum.lever(TRAIN, 0.0)
    rig.runs(0.2)
    assert rig.kmh() == [39.75, 39.25, 38.75]
    rig.written.clear()

    rig.momentum.lever(TRAIN, 80.0)
    rig.runs(0.4)

    assert rig.kmh() == near([39.75, 40.75, 41.731595, 42.690102])


def test_a_limit_asked_of_a_train_that_coasts_falls_at_the_deceleration() -> None:
    """The train's throttle released it as it coasted from 80 to 40 km/h, and
    `LayoutInterface` drives it on."""
    rig = levered(80.0)
    rig.momentum.lever(TRAIN, 40.0)
    rig.runs(0.2)
    assert rig.kmh() == [79.75, 79.25, 78.75]
    rig.written.clear()

    rig.ahead = Ahead(None, "b.B", 1000.0, True, None)
    rig.momentum.to_limit(TRAIN, 40.0)
    rig.runs(0.2)

    assert rig.kmh() == [77.25, 75.75]


# -- a throttle's brake slows the train at its deceleration ---------------------
#
# `express` loses 1.5 km/h a step with its brake held, 0.75 in the first.


@pytest.mark.parametrize("asked", [0.0, 40.0, 80.0, 120.0])
def test_a_held_brake_slows_the_train_to_a_stand_whatever_speed_is_asked(
    asked: float,
) -> None:
    rig = levered(80.0)
    pressed = rig.clock.now

    rig.momentum.lever(TRAIN, asked, braking=True)
    assert rig.momentum.asked(TRAIN) == asked
    rig.runs(20.0)

    assert rig.kmh() == near([*(79.25 - 1.5 * step for step in range(53)), 0.0])
    assert rig.written[-1][0] - pressed == pytest.approx(5.3)


def test_a_train_braked_to_a_stand_is_asked_0_and_may_go_the_other_way() -> None:
    rig = levered(80.0)
    assert rig.momentum.reverses(TRAIN, -40.0)

    rig.momentum.lever(TRAIN, 80.0, braking=True)
    rig.runs(6.0)

    assert rig.momentum.asked(TRAIN) == 0.0
    assert not rig.momentum.running(TRAIN)
    assert rig.momentum.due() is None
    assert not rig.momentum.reverses(TRAIN, -40.0)


@pytest.mark.parametrize("asked", [0.0, 40.0])
def test_a_held_brake_writes_nothing_to_a_train_that_stands(asked: float) -> None:
    rig = Rig()

    rig.momentum.lever(TRAIN, asked, braking=True)
    rig.runs(2.0)

    assert rig.kmh() == []
    assert not rig.momentum.running(TRAIN)


def test_a_lever_raised_under_the_brake_of_a_standing_train_is_the_speed_asked() -> (
    None
):
    """The train stands, with no step due, until the brake is released
    (#1913)."""
    rig = Rig()

    rig.momentum.lever(TRAIN, 40.0, braking=True)
    rig.runs(2.0)
    assert rig.momentum.asked(TRAIN) == 40.0
    assert rig.kmh() == []
    assert rig.momentum.due() is None
    assert not rig.momentum.running(TRAIN)

    rig.momentum.lever(TRAIN, 40.0)
    rig.runs(0.1)
    assert rig.kmh() == [0.5, 1.5]


ENDS: dict[str, Callable[[Momentum], object]] = {
    "the lever at 0": lambda momentum: momentum.lever(TRAIN, 0.0, braking=True),
    "a stop": lambda momentum: momentum.stop(TRAIN),
    "a refused lever": lambda momentum: momentum.refuse(TRAIN),
    "the railroad at rest": lambda momentum: momentum.rest([]),
    "a release": lambda momentum: momentum.release_brake(TRAIN),
}


@pytest.mark.parametrize("end", ENDS)
def test_a_speed_asked_under_the_brake_of_a_standing_train_ends(end: str) -> None:
    rig = Rig()
    rig.momentum.lever(TRAIN, 40.0, braking=True)

    ENDS[end](rig.momentum)

    assert rig.momentum.asked(TRAIN) == 0.0


def test_a_lever_raised_while_the_brake_is_held_raises_nothing() -> None:
    """Both frames say `braking`: the second moves no step of the slowing."""
    rig = levered(40.0)
    rig.momentum.lever(TRAIN, 40.0, braking=True)
    rig.runs(0.2)
    assert rig.kmh() == [39.25, 37.75, 36.25]

    rig.momentum.lever(TRAIN, 80.0, braking=True)
    rig.runs(0.2)

    assert rig.kmh() == [39.25, 37.75, 36.25, 34.75, 33.25]


def test_a_brake_pressed_while_the_train_gains_speed_slows_it_at_the_next_step() -> (
    None
):
    rig = Rig()
    rig.momentum.lever(TRAIN, 40.0)
    rig.runs(1.0)
    assert rig.kmh()[-1] == 10.5
    rig.written.clear()

    rig.momentum.lever(TRAIN, 40.0, braking=True)
    assert rig.kmh() == []
    rig.runs(0.2)

    assert rig.kmh() == [9.0, 7.5]


def test_a_brake_released_below_the_speed_asked_gains_speed_at_the_acceleration() -> (
    None
):
    rig = levered(40.0)
    rig.momentum.lever(TRAIN, 40.0, braking=True)
    rig.runs(1.0)
    assert rig.kmh()[-1] == 24.25
    rig.written.clear()

    rig.momentum.lever(TRAIN, 40.0)
    rig.runs(5.0)

    assert rig.kmh() == near([*(25.25 + step for step in range(15)), 40.0])


def test_a_brake_released_above_the_speed_asked_coasts_the_train_to_it() -> None:
    rig = levered(80.0)
    rig.momentum.lever(TRAIN, 40.0, braking=True)
    rig.runs(1.0)
    assert rig.kmh()[-1] == 64.25
    rig.written.clear()

    rig.momentum.lever(TRAIN, 40.0)
    rig.runs(10.0)

    assert rig.kmh() == near([*(63.75 - 0.5 * step for step in range(48)), 40.0])


def test_a_speed_written_at_once_ends_the_brake() -> None:
    rig = levered(80.0)
    rig.momentum.lever(TRAIN, 80.0, braking=True)
    rig.runs(1.0)
    rig.written.clear()

    rig.momentum.at_once(TRAIN, 40.0)
    rig.runs(1.0)

    assert rig.kmh() == [40.0]


def test_a_limit_asked_of_a_braked_train_ends_the_brake() -> None:
    """The train's throttle released it with its brake held, and
    `LayoutInterface` drives it on."""
    rig = levered(40.0)
    rig.momentum.lever(TRAIN, 40.0, braking=True)
    rig.runs(1.0)
    assert rig.kmh()[-1] == 24.25
    rig.written.clear()

    rig.ahead = Ahead(None, "b.B", 1000.0, True, None)
    rig.momentum.to_limit(TRAIN, 40.0)
    rig.runs(5.0)

    assert rig.kmh() == near([*(25.25 + step for step in range(15)), 40.0])


# -- a train in shunting --------------------------------------------------------
#
# A shunting train gains 3 km/h a step, 1.5 in the first, and loses 4.5, 2.25
# in the first. `express` gains 1 and loses 1.5 by its own rates, up to its
# full-power speed, 40 km/h.


UP_TO_SHUNTING_SPEED = [*(1.5 + 3 * step for step in range(10)), 30.0]


@pytest.mark.parametrize("way", [1, -1])
def test_a_shunting_train_is_brought_to_the_shunting_speed_at_shuntings_acceleration(
    way: int,
) -> None:
    rig = Rig()

    rig.momentum.shunt(TRAIN, True)
    rig.momentum.lever(TRAIN, 80.0 * way)
    rig.runs(3.0)

    assert rig.kmh() == near([way * speed for speed in UP_TO_SHUNTING_SPEED])
    assert rig.momentum.asked(TRAIN) == 30.0 * way


def shunting(kmh: float) -> Rig:
    """`express` in shunting, its throttle's lever at `kmh` and the train
    running steady there, what was written taken out."""
    rig = Rig()
    rig.momentum.shunt(TRAIN, True)
    rig.momentum.lever(TRAIN, kmh)
    rig.runs(5.0)
    assert rig.kmh()[-1] == kmh
    rig.written.clear()
    return rig


@pytest.mark.parametrize("braking", [False, True])
def test_a_shunting_train_whose_lever_is_lowered_slows_at_shuntings_deceleration(
    braking: bool,
) -> None:
    rig = shunting(30.0)

    rig.momentum.lever(TRAIN, 0.0, braking=braking)
    rig.runs(2.0)

    assert rig.kmh() == near([*(27.75 - 4.5 * step for step in range(7)), 0.0])
    assert not rig.momentum.running(TRAIN)


@pytest.mark.parametrize("braking", [False, True])
def test_a_shunting_train_slows_to_a_lower_speed_asked_and_runs_there(
    braking: bool,
) -> None:
    rig = shunting(30.0)

    rig.momentum.lever(TRAIN, 20.0, braking=braking)
    rig.runs(2.0)

    assert rig.kmh() == [27.75, 23.25, 20.0]


def test_a_held_brake_holds_no_standing_train_in_shunting() -> None:
    rig = Rig()

    rig.momentum.shunt(TRAIN, True)
    rig.momentum.lever(TRAIN, 80.0, braking=True)
    rig.runs(3.0)

    assert rig.kmh() == near(UP_TO_SHUNTING_SPEED)


def test_a_shunting_train_gains_speed_more_slowly_above_its_own_full_power_speed() -> (
    None
):
    """Full-power speed 20 km/h: above it 30 × 20 ÷ `v` km/h per second,
    `v` the speed the step starts from."""
    rig = Rig(rated_roster(car("3", up=10, maximum=80, full_power=25)))

    rig.momentum.shunt(RATED, True)
    rig.momentum.lever(RATED, 80.0)
    rig.runs(2.0)

    assert rig.kmh() == near([*FROM_STANDSTILL, 27.550773, 29.72857, 30.0])


def test_a_train_above_the_shunting_speed_is_not_put_in_shunting() -> None:
    rig = levered(60.0)

    rig.momentum.shunt(TRAIN, True)
    rig.momentum.lever(TRAIN, 40.0)
    rig.runs(0.2)

    assert not rig.momentum.shunting(TRAIN)
    assert rig.momentum.asked(TRAIN) == 40.0
    assert rig.kmh() == [59.75, 59.25, 58.75]


@pytest.mark.parametrize("way", [1, -1])
def test_a_train_at_the_shunting_speed_is_put_in_shunting(way: int) -> None:
    rig = levered(30.0 * way)

    rig.momentum.shunt(TRAIN, True)
    assert rig.momentum.shunting(TRAIN)
    rig.momentum.lever(TRAIN, 0.0)
    rig.runs(0.1)

    assert rig.kmh() == [27.75 * way, 23.25 * way]


def test_a_train_taken_out_of_shunting_goes_on_at_its_own_acceleration() -> None:
    """Out of shunting at 13.5 km/h on its way to 30: the speed asked stands,
    and the steps after it gain 1 km/h."""
    rig = Rig()
    rig.momentum.shunt(TRAIN, True)
    rig.momentum.lever(TRAIN, 30.0)
    rig.runs(0.4)
    assert rig.kmh()[-1] == 13.5
    rig.written.clear()

    rig.momentum.shunt(TRAIN, False)
    assert rig.momentum.speed(TRAIN) == 13.5
    assert rig.momentum.asked(TRAIN) == 30.0
    rig.runs(0.2)

    assert rig.kmh() == [14.5, 15.5]


def test_a_train_out_of_shunting_coasts_and_brakes_again() -> None:
    rig = shunting(30.0)

    rig.momentum.shunt(TRAIN, False)
    rig.momentum.lever(TRAIN, 0.0)
    rig.runs(0.2)
    assert rig.kmh() == [29.75, 29.25, 28.75]

    rig.momentum.lever(TRAIN, 0.0, braking=True)
    rig.runs(0.2)
    assert rig.kmh()[3:] == [27.25, 25.75]


def test_shuntings_rates_stand_over_a_throttles_tuning_until_it_ends() -> None:
    rig = Rig(rated_roster(car("3")))
    rig.momentum.tune(tuned(10, 20, 19.8))

    rig.momentum.shunt(RATED, True)
    assert said(rig.momentum.rates(RATED)) == (30, 45, 19.8)

    rig.momentum.shunt(RATED, False)
    assert said(rig.momentum.rates(RATED)) == (10, 20, 19.8)


def test_a_speed_written_at_once_in_shunting_is_held_to_the_shunting_speed() -> None:
    rig = shunting(20.0)

    rig.momentum.at_once(TRAIN, 80.0)
    rig.runs(1.0)

    assert rig.kmh() == [30.0]


def test_a_step_is_written_at_a_rounded_clock_reading() -> None:
    """A clock that reads 0.1, 0.2 and 0.3 writes a step at each (#1846)."""
    rig = Rig()
    rig.momentum.ask(TRAIN, 30.0)
    for _ in range(3):
        rig.clock.advance(round(rig.clock.now + STEP_S, 6))
        rig.momentum.step()
    assert [at for at, _a, _s in rig.written] == [0.0, 0.1, 0.2, 0.3]


def test_it_counts_how_far_the_train_has_run() -> None:
    """3 km/h in N is 5.208 mm/s."""
    rig = Rig()
    rig.momentum.ask(TRAIN, 3.0)
    rig.runs(1.0)
    before = rig.momentum.ran(TRAIN)

    rig.runs(1.0)

    assert rig.momentum.ran(TRAIN) - before == pytest.approx(5.208, abs=0.001)
