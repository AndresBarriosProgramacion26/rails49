"""A train's speed changes under momentum: the cases the system tests are too
coarse for (`tests/system/test_momentum.py`, rails49/.github#90).

Run on the line of `test_arrival.py`, a train standing in `w` with its nose to
`w.B` and every far end showing `clear`, so a train runs at the 60 km/h
passing speed of each block it is short of the far sensor of (#1659). No
curve row is published unless a test says so, so each row is the km/h over
the 250 km/h assumed at full. The tests of a start from standstill publish
rows, and read each write back off the row's points.
"""

import pytest

from tc49.lib.bus import InProcessBus
from tc49.lib.inventory import AUTOMATIC, MANUAL
from tc49.lib.roster import (
    ACCELERATION_KMH_S,
    DECELERATION_KMH_S,
    FULL_POWER_PERCENT,
    LOCOMOTIVE,
    MAX_SPEED_KMH,
    Car,
    Colour,
    Coupled,
    Roster,
    Train,
)
from tc49.lib.settings import kmh as to_kmh
from tc49.lib.settings import mm_per_s
from tc49.lib.speed_curve import Points, SpeedCurve, curve_topic, said_curve, speed_at
from tests.layout.railroad import (
    MOMENTUM_WANTED,
    NEVER_SILENT_S,
    SETTINGS_WANTED,
    SPEEDS,
    THROTTLE,
    commanded,
    energised,
    faces,
    gives,
    reads,
    removed,
    runs,
    settle,
    speeds,
    stand,
    takes,
    tunes,
    turns,
    wired,
)
from tests.layout.test_arrival import ENTRY, FAR, Rig


def kmh(rig: Rig) -> list[float]:
    """Every speed written since the rig was built or last cleared, in scale
    km/h."""
    return [round(speed * 250, 6) for _addr, speed in rig.wrote()]


def passes(rig: Rig, seconds: float) -> None:
    runs(rig.bus, rig.app, rig.clock, seconds)


def starting(driving: str = AUTOMATIC) -> Rig:
    """The train a second into its start towards 60 km/h, at 10.5 km/h, what
    was written so far taken out. In `manual` a throttle holds it, and the
    lever asks the 60."""
    rig = Rig(driving)
    if driving == MANUAL:
        takes(rig.bus, rig.train)
        turns(rig.bus, rig.train, 60)
    else:
        rig.crosses()
    passes(rig, 1.0)
    assert kmh(rig)[-1] == 10.5
    rig.takes_out()
    return rig


# -- a stop made at once ends a change of speed --------------------------------


def test_both_sensors_going_unknown_stops_a_train_at_once_as_its_speed_changes() -> (
    None
):
    rig = starting()

    reads(rig.bus, ENTRY, "unknown", "a test")
    reads(rig.bus, FAR, "unknown", "a test")
    settle(rig.bus, rig.app, rig.clock, after=0.3)

    assert kmh(rig)[-1] == 0.0
    rig.takes_out()
    passes(rig, 1.0)
    assert kmh(rig) == []


def test_the_overdue_stop_is_at_once_as_the_speed_changes() -> None:
    rig = Rig()
    rig.bus.publish(SETTINGS_WANTED, {"arrival_allowance": 5})
    rig.bus.drain()
    rig.crosses()
    passes(rig, 4.9)
    assert kmh(rig)[-1] == 49.5

    settle(rig.bus, rig.app, rig.clock, after=0.2)

    assert kmh(rig)[-1] == 0.0
    rig.takes_out()
    passes(rig, 1.0)
    assert kmh(rig) == []


def test_a_release_in_manual_stops_a_train_at_once_as_its_speed_changes() -> None:
    rig = starting(MANUAL)

    gives(rig.bus, rig.train)

    assert kmh(rig) == [0.0]
    passes(rig, 1.0)
    assert kmh(rig) == [0.0]


def test_a_removal_stops_a_train_at_once_as_its_speed_changes() -> None:
    rig = starting()

    removed(rig.bus, rig.train)

    assert kmh(rig) == [0.0]
    passes(rig, 1.0)
    assert kmh(rig) == [0.0]


# -- what is asked, and when the next step comes -------------------------------


def test_a_further_move_that_leaves_the_limit_as_it_was_writes_nothing() -> None:
    """The move into `y` is acted on with the front short of `w.B`, so the
    limit is still the 60 km/h of `w`."""
    rig = Rig()
    rig.crosses()
    passes(rig, 6.0)
    assert kmh(rig)[-1] == 60.0
    rig.takes_out()

    rig.crosses("y")
    passes(rig, 1.0)

    assert kmh(rig) == []


def test_a_train_released_while_slowing_the_other_way_goes_through_0() -> None:
    """A person backs the train at 30 km/h inside its move into `x`, returns
    the lever to `0` and lets go half a second later, the train still slowing.
    It is taken up as a standing train is: given its limit, 60 km/h, from the
    speed it has, down to `0.0` and then up the way its move runs."""
    rig = Rig()
    takes(rig.bus, rig.train)
    rig.crosses()
    turns(rig.bus, rig.train, -30)
    passes(rig, 3.0)
    assert kmh(rig)[-1] == -30.0
    turns(rig.bus, rig.train, 0)
    passes(rig, 0.5)
    assert kmh(rig)[-6:] == [-29.25, -27.75, -26.25, -24.75, -23.25, -21.75]
    rig.takes_out()

    gives(rig.bus, rig.train)
    assert kmh(rig) == []

    passes(rig, 1.5)
    slowing = [-(20.25 - 1.5 * step) for step in range(14)]
    assert kmh(rig) == [*slowing, 0.0]
    passes(rig, 6.0)
    assert kmh(rig) == [*slowing, 0.0, *(float(step) for step in range(1, 61))]
    passes(rig, 1.0)
    assert len(kmh(rig)) == 75


def test_a_placement_in_the_turn_a_trains_speed_passes_0_stops_it() -> None:
    """A person backs the train at 3 km/h inside its move into `x`, returns
    the lever to `0` and lets go. The train is taken up towards its limit
    the other way, through `0.0`. A hand puts it down in `w` in the
    turn of that `0.0`: its move is forgotten, and it is given no speed."""
    rig = Rig()
    takes(rig.bus, rig.train)
    rig.crosses()
    turns(rig.bus, rig.train, -3)
    passes(rig, 1.0)
    turns(rig.bus, rig.train, 0)
    gives(rig.bus, rig.train)
    passes(rig, 0.2)
    assert kmh(rig)[-3:] == [-2.25, -0.75, 0.0]
    rig.takes_out()

    stand(rig.bus, rig.train, "w")

    assert kmh(rig) == [0.0]
    passes(rig, 2.0)
    assert kmh(rig) == [0.0]


def test_a_lower_speed_asked_on_the_way_up_is_stepped_to_when_the_step_was_due() -> (
    None
):
    """Going up to 30 km/h, the train is at 5.5 when the lever asks 2: nothing
    is written in that turn, and the next step, a tenth of a second after the
    last, goes down at 15 km/h per second."""
    rig = Rig(MANUAL)
    takes(rig.bus, rig.train)
    turns(rig.bus, rig.train, 30)
    passes(rig, 0.5)
    assert kmh(rig)[-1] == 5.5
    rig.takes_out()

    settle(rig.bus, rig.app, rig.clock, after=0.05)
    turns(rig.bus, rig.train, 2)
    assert kmh(rig) == []
    settle(rig.bus, rig.app, rig.clock, after=0.04)
    assert kmh(rig) == []

    settle(rig.bus, rig.app, rig.clock, after=0.02)
    assert kmh(rig) == [4.0]
    passes(rig, 1.0)
    assert kmh(rig) == [4.0, 2.5, 2.0]


def test_a_higher_speed_asked_on_the_way_down_is_stepped_to_at_the_rate_up() -> None:
    rig = Rig(MANUAL)
    takes(rig.bus, rig.train)
    turns(rig.bus, rig.train, 20)
    passes(rig, 2.0)
    turns(rig.bus, rig.train, 0)
    passes(rig, 0.2)
    assert kmh(rig)[-3:] == [19.25, 17.75, 16.25]
    rig.takes_out()

    turns(rig.bus, rig.train, 18.5)
    assert kmh(rig) == []

    passes(rig, 1.0)
    assert kmh(rig) == [17.25, 18.25, 18.5]


def test_a_held_train_slowing_to_its_levers_0_at_its_far_sensor_waits_for_no_0() -> (
    None
):
    """The far sensor stops it at once. Its lever is at `0` already, so the
    next frame drives it (#1421)."""
    rig = Rig(MANUAL)
    takes(rig.bus, rig.train)
    rig.crosses()
    turns(rig.bus, rig.train, 20)
    passes(rig, 2.0)
    turns(rig.bus, rig.train, 0)
    passes(rig, 0.2)
    assert kmh(rig)[-1] == 16.25
    rig.takes_out()

    reads(rig.bus, ENTRY, "occupied")
    reads(rig.bus, FAR, "occupied")
    assert kmh(rig) == [0.0]
    passes(rig, 0.4)
    assert kmh(rig) == [0.0]

    turns(rig.bus, rig.train, 10)
    assert kmh(rig) == [0.0, 0.5]


# -- a start from standstill goes to the lowest speed measured -----------------


def starts_at(first_kmh: float) -> Points:
    """A curve whose first point is at fraction 0.1 and `first_kmh`, rising
    to 250 km/h at full, in N."""
    return ((0.1, mm_per_s(first_kmh, "N")), (1.0, mm_per_s(250, "N")))


def has_curve(
    bus: InProcessBus, addr: str, points: Points, measured: bool = True
) -> None:
    """`curves` saying the row of the locomotive at `addr`, with `measured`
    at its top or without it."""
    top = points[-1][1]
    row = SpeedCurve(addr, points, top if measured else None, 1, top)
    bus.publish(curve_topic(addr), said_curve(row))
    bus.drain()


def on_curve(rig: Rig, points: Points) -> list[float]:
    """Every speed written since last cleared, read back off `points` as
    scale km/h, to three places."""
    return [
        round(to_kmh(speed_at(points, abs(fraction)), "N"), 3)
        * (1 if fraction >= 0 else -1)
        for _addr, fraction in rig.wrote()
    ]


def test_a_start_from_standstill_goes_first_to_the_lowest_speed_measured() -> None:
    rig = Rig()
    has_curve(rig.bus, "3", starts_at(20))

    rig.crosses()
    passes(rig, 1.0)

    assert on_curve(rig, starts_at(20))[:4] == [20.0, 21.0, 22.0, 23.0]


def test_a_start_asked_below_the_lowest_speed_measured_goes_to_the_speed_asked() -> (
    None
):
    """The train's maximum speed is 10 km/h, so that is its limit."""
    rig = Rig(train="rated", roster=rated_roster(car("3", maximum=10)))
    has_curve(rig.bus, "3", starts_at(20))

    rig.crosses()
    passes(rig, 1.0)

    assert on_curve(rig, starts_at(20)) == [10.0]


def test_a_train_of_two_locomotives_starts_at_the_higher_lowest_speed() -> None:
    """Car 4 is coupled `reverse`, so it is written the other sign."""
    rig = Rig(train="topped")
    has_curve(rig.bus, "8", starts_at(15))
    has_curve(rig.bus, "4", starts_at(20))

    rig.crosses()

    assert rig.wrote() == [
        ("8", round(0.1 + 0.9 * 5 / 235, 6)),
        ("4", -0.1),
    ]


def test_a_train_with_no_curve_row_starts_with_a_half_step() -> None:
    rig = Rig()

    rig.crosses()

    assert kmh(rig) == [0.5]


def test_a_train_whose_row_has_no_measured_starts_with_a_half_step() -> None:
    rig = Rig()
    has_curve(rig.bus, "3", starts_at(20), measured=False)

    rig.crosses()

    assert on_curve(rig, starts_at(20)) == [0.5]


def test_a_measured_curve_on_a_car_that_is_no_locomotive_does_not_raise_the_start() -> (
    None
):
    """Car 4 is an addressed passenger car. Its curve's 20 km/h counts for
    nothing, and locomotive 3 starts with a half step of the default 30 km/h
    per second."""
    rig = rated(car("3"), car("4", "passenger"))
    has_curve(rig.bus, "4", starts_at(20))

    turns(rig.bus, rig.train, 60)

    assert [round(speed * 250, 6) for addr, speed in rig.wrote() if addr == "3"] == [
        1.5
    ]


def test_a_lever_from_0_goes_first_to_the_lowest_speed_measured() -> None:
    rig = Rig(MANUAL)
    has_curve(rig.bus, "3", starts_at(20))
    takes(rig.bus, rig.train)

    turns(rig.bus, rig.train, 60)
    passes(rig, 0.3)

    assert on_curve(rig, starts_at(20)) == [20.0, 21.0, 22.0, 23.0]


def test_a_start_after_a_change_of_direction_through_0_goes_to_the_lowest_speed() -> (
    None
):
    """A person backs the train at 30 km/h inside its move into `x`, returns
    the lever to `0` and lets go while it still slows. It is taken up towards
    its limit, 60 km/h, the other way: down to `0.0`, then the lowest speed
    measured."""
    rig = Rig()
    has_curve(rig.bus, "3", starts_at(20))
    takes(rig.bus, rig.train)
    rig.crosses()
    turns(rig.bus, rig.train, -30)
    passes(rig, 2.0)
    assert on_curve(rig, starts_at(20))[:2] == [-20.0, -21.0]
    assert on_curve(rig, starts_at(20))[-1] == -30.0
    turns(rig.bus, rig.train, 0)
    passes(rig, 0.5)
    rig.takes_out()

    gives(rig.bus, rig.train)
    passes(rig, 2.0)

    written = on_curve(rig, starts_at(20))
    assert written[written.index(0.0) + 1 :][:3] == [20.0, 21.0, 22.0]


# -- a train's rates are its locomotives' --------------------------------------


def car(
    addr: str,
    kind: str = LOCOMOTIVE,
    up: float = ACCELERATION_KMH_S,
    down: float = DECELERATION_KMH_S,
    maximum: float = MAX_SPEED_KMH,
    full_power: float = FULL_POWER_PERCENT,
) -> Car:
    """A car at `addr` with `up` and `down`, in km/h per second, its
    `maximum` speed, in km/h, and its `full_power`, a percentage of the
    maximum: the roster's defaults where not given, as for a car whose model
    states none."""
    return Car(
        "rated",
        kind,
        600,
        addr=addr,
        acceleration=up,
        deceleration=down,
        max_speed=maximum,
        full_power=full_power,
    )


def rated_roster(*cars: Car) -> Roster:
    """A roster of one train, `rated`, made up of `cars`, each coupled
    forward."""
    train = Train(tuple(Coupled(each) for each in cars), colour=Colour.ORANGE)
    return Roster("rated", {"rated": train})


def rated(*cars: Car) -> Rig:
    """A throttle holding the train `rated_roster` makes up of `cars`."""
    rig = Rig(MANUAL, train="rated", roster=rated_roster(*cars))
    takes(rig.bus, rig.train)
    return rig


def ramps(rig: Rig) -> tuple[list[float], list[float]]:
    """The first three speeds written to car 3 as the lever takes the train
    from standstill to 60 km/h, and the first three as it brings it back to
    0."""

    def written() -> list[float]:
        return [round(speed * 250, 6) for addr, speed in rig.takes_out() if addr == "3"]

    turns(rig.bus, rig.train, 60)
    passes(rig, 0.2)
    up = written()
    rig.runs(6.0)
    assert written()[-1] == 60.0
    turns(rig.bus, rig.train, 0)
    passes(rig, 0.2)
    return up, written()


def test_a_train_speeds_up_and_slows_down_at_its_locomotives_rates() -> None:
    assert ramps(rated(car("3", up=20, down=40))) == (
        [1.0, 3.0, 5.0],
        [58.0, 54.0, 50.0],
    )


def test_a_train_of_two_locomotives_takes_the_lower_of_each_rate() -> None:
    rig = rated(car("3", up=30, down=40), car("4", up=20, down=60))

    assert ramps(rig) == ([1.0, 3.0, 5.0], [58.0, 54.0, 50.0])


def test_a_train_whose_locomotives_state_no_rates_runs_at_the_defaults() -> None:
    assert ramps(rated(car("3"), car("4"))) == (
        [1.5, 4.5, 7.5],
        [57.75, 53.25, 48.75],
    )


def test_a_train_with_no_locomotive_runs_at_the_defaults() -> None:
    """Its cars' stated rates are not a locomotive's, and count for
    nothing."""
    rig = rated(car("3", "passenger", up=20, down=40))

    assert ramps(rig) == ([1.5, 4.5, 7.5], [57.75, 53.25, 48.75])


# -- above its full-power speed a train gains speed more slowly ----------------


def on_3(rig: Rig) -> list[float]:
    """The speeds written to car 3 since last cleared, in scale km/h."""
    return [round(speed * 250, 6) for addr, speed in rig.wrote() if addr == "3"]


def near(expected: list[float]) -> object:
    """`expected` as a write can carry it: a fraction of full to six places,
    which is 0.00025 km/h over the 250 km/h assumed at full."""
    return pytest.approx(expected, abs=0.001)


def powered() -> Car:
    """A locomotive at acceleration 30 km/h per second and maximum speed
    80 km/h whose full-power speed is 25 % of it, 20 km/h."""
    return car("3", maximum=80, full_power=25)


FROM_STANDSTILL = [1.5, 4.5, 7.5, 10.5, 13.5, 16.5, 19.5, 22.5, 25.166667]
"""The first nine steps of `powered` from standstill: a half step, then 3 km/h
a step up to 20 km/h, then 30 × 20 ÷ `v` km/h per second from 22.5."""


def test_a_train_gains_speed_more_slowly_above_its_full_power_speed() -> None:
    """3 km/h a step below 20 km/h, 1.5 a step at 40 and 0.75 a step at 80.
    Each lever starts a change, so its first step is half a step."""
    rig = rated(powered())

    turns(rig.bus, rig.train, 40)
    passes(rig, 0.8)
    assert on_3(rig) == near(FROM_STANDSTILL)
    rig.runs(5.0)
    assert on_3(rig)[-1] == 40.0
    rig.takes_out()

    turns(rig.bus, rig.train, 80)
    passes(rig, 0.1)
    assert on_3(rig) == near([40.75, 42.222393])
    rig.runs(15.0)
    assert on_3(rig)[-1] == 80.0
    rig.takes_out()

    turns(rig.bus, rig.train, 100)
    passes(rig, 0.1)
    assert on_3(rig) == near([80.375, 81.121501])


def test_a_lever_above_the_maximum_speed_keeps_gaining_more_slowly() -> None:
    """At 100 km/h, above the maximum of 80, the rate is 30 × 20 ÷ 100,
    6 km/h per second."""
    rig = rated(powered())
    turns(rig.bus, rig.train, 100)
    rig.runs(12.0)
    assert on_3(rig)[-1] == 100.0
    rig.takes_out()

    turns(rig.bus, rig.train, 120)
    passes(rig, 0.1)

    assert on_3(rig) == near([100.3, 100.898205])


def test_a_grants_start_gains_speed_more_slowly_above_the_full_power_speed() -> None:
    rig = Rig(train="rated", roster=rated_roster(powered()))

    rig.crosses()
    passes(rig, 0.8)

    assert on_3(rig) == near(FROM_STANDSTILL)


def test_a_speed_given_back_gains_speed_more_slowly_above_the_full_power_speed() -> (
    None
):
    """The train is stopped for both sensors going unknown, and given its
    speed back when the entry sensor reads `clear`."""
    rig = Rig(train="rated", roster=rated_roster(powered()))
    rig.crosses()
    rig.runs(6.0)
    assert on_3(rig)[-1] == 60.0
    rig.unknown(ENTRY, FAR)
    assert on_3(rig)[-1] == 0.0
    rig.takes_out()

    rig.read(ENTRY, "clear")
    passes(rig, 0.8)

    assert on_3(rig) == near(FROM_STANDSTILL)


def test_a_train_of_two_locomotives_gains_speed_at_the_lower_rate_at_each_speed() -> (
    None
):
    """Car 3 gains 30 km/h per second up to 20 km/h and 600 ÷ `v` above. Car
    4 gains 20 up to 60 km/h, 50 % of 120, and 1200 ÷ `v` above. The lower
    is 20 up to 30 km/h and 600 ÷ `v` above."""
    rig = rated(powered(), car("4", up=20, maximum=120, full_power=50))

    turns(rig.bus, rig.train, 60)
    passes(rig, 1.6)

    assert on_3(rig) == near([*(1.0 + 2.0 * step for step in range(16)), 32.935484])


def test_a_full_power_of_100_gains_speed_at_one_rate_up_to_the_maximum() -> None:
    rig = rated(car("3", full_power=100))

    turns(rig.bus, rig.train, 60)
    passes(rig, 2.0)

    assert on_3(rig) == [*(1.5 + 3.0 * step for step in range(20)), 60.0]


def test_a_train_with_no_locomotive_gains_speed_at_the_defaults() -> None:
    """30 km/h per second up to 19.8 km/h, 33 % of 60, and 594 ÷ `v` above.
    Its car's stated full-power speed is not a locomotive's, and counts for
    nothing."""
    rig = rated(car("3", "passenger", maximum=80, full_power=25))

    turns(rig.bus, rig.train, 60)
    passes(rig, 0.8)

    assert on_3(rig) == near([1.5, 4.5, 7.5, 10.5, 13.5, 16.5, 19.5, 22.5, 25.14])


def test_a_roster_read_again_gives_a_train_the_full_power_speed_it_reads() -> None:
    """The train was made in the stock view after the build, its locomotive
    at 50 % of 80, 40 km/h: it gains 3 km/h a step up to 40, not up to the
    26.4 km/h of the default 33 %."""
    bus, app, clock = wired(
        driving=MANUAL,
        reread=lambda: rated_roster(car("3", maximum=80, full_power=50)),
        sensor_silence_s=NEVER_SILENT_S,
        throttle_silence_s=NEVER_SILENT_S,
    )
    energised(bus)
    stand(bus, "rated", "up_w")
    faces(bus, rated="up_w.A-to-B")
    takes(bus, "rated")
    written = commanded(bus)

    turns(bus, "rated", 60)
    runs(bus, app, clock, 1.5)

    assert [speed * 250 for _addr, speed in speeds(written)] == near(
        [*(1.5 + 3.0 * step for step in range(14)), 43.462963, 46.223934]
    )


# -- a train runs no faster than its maximum speed ------------------------------


TOP_40: Points = ((0.1, mm_per_s(4, "N")), (1.0, mm_per_s(40, "N")))
"""A curve whose top speed is 40 km/h, in N."""


def granted(maximum: float, far_clear: bool = True) -> Rig:
    """`layout` driving a train whose locomotive's maximum speed is
    `maximum`, standing in `w`, whose passing speed is 60 km/h."""
    return Rig(
        train="rated",
        far_clear=far_clear,
        roster=rated_roster(car("3", maximum=maximum, full_power=100)),
    )


def test_a_passing_speed_above_the_maximum_speed_runs_the_train_at_its_maximum() -> (
    None
):
    rig = granted(50)

    rig.crosses()
    passes(rig, 6.0)

    assert kmh(rig)[-1] == 50.0


def test_a_passing_speed_below_the_maximum_speed_runs_the_train_at_it() -> None:
    rig = granted(120)

    rig.crosses()
    passes(rig, 7.0)

    assert kmh(rig)[-1] == 60.0


def test_a_limit_above_the_top_speed_runs_the_train_at_its_top_speed() -> None:
    for maximum in (50, 120):
        rig = granted(maximum)
        has_curve(rig.bus, "3", TOP_40, measured=False)

        rig.crosses()
        passes(rig, 5.0)

        assert on_curve(rig, TOP_40)[-1] == 40.0


def test_a_stopping_speed_above_the_maximum_speed_runs_the_train_at_its_maximum() -> (
    None
):
    """The far signal of `w` shows `stop`, so the limit is the 30 km/h a
    block has where it gives no stopping speed."""
    rig = granted(20, far_clear=False)

    rig.crosses()
    passes(rig, 5.0)

    assert kmh(rig)[-1] == 20.0


def test_a_train_released_above_a_limit_held_to_its_maximum_falls_to_that() -> None:
    """A person drives the train at 80 km/h inside its move and lets go, its
    far end at `stop`: it falls to its maximum speed of 20, not to the 30 of
    the block."""
    rig = granted(20, far_clear=False)
    takes(rig.bus, rig.train)
    rig.crosses()
    turns(rig.bus, rig.train, 80)
    rig.runs(8.0)
    assert kmh(rig)[-1] == 80.0
    rig.takes_out()

    gives(rig.bus, rig.train)
    rig.runs(5.0)

    assert kmh(rig)[-1] == 20.0


# -- a throttle tunes its train's rates -----------------------------------------


def said_rates(rig: Rig) -> tuple[float, float, float]:
    """The acceleration, deceleration and full-power speed `state/speeds`
    says for `rated`."""
    row = rig.bus.last_values[SPEEDS]["speeds"]["rated"]  # type: ignore[index]
    return (row["acceleration"], row["deceleration"], row["full_power_speed"])  # type: ignore[index]


OWN = (20, 40, 19.8)
"""What `state/speeds` says for `on_the_way_up`'s train untuned: its full-power
speed is the default 33 % of the default 60 km/h."""


def on_the_way_up() -> Rig:
    """A throttle holding `rated`, at 20 km/h per second up and 40 down,
    three steps into a start towards 60 km/h, what was written taken out."""
    rig = rated(car("3", up=20, down=40))
    turns(rig.bus, rig.train, 60)
    passes(rig, 0.2)
    assert [round(speed * 250, 6) for _addr, speed in rig.takes_out()] == [
        1.0,
        3.0,
        5.0,
    ]
    return rig


def test_a_tuned_rate_applies_from_the_next_step_of_a_change_under_way() -> None:
    rig = on_the_way_up()

    tunes(rig.bus, rig.train, 10, 30, 19.8)
    passes(rig, 0.2)

    assert kmh(rig) == [6.0, 7.0]
    assert said_rates(rig) == (10, 30, 19.8)


def test_a_tuned_full_power_speed_applies_from_the_next_step_of_a_change_under_way() -> (
    None
):
    """Tuned to 5 km/h at 5 km/h: 2 km/h a step to 7, then 20 × 5 ÷ 7 km/h
    per second, where the train's own 19.8 km/h gives 2 km/h a step to 9
    (#1577)."""
    rig = on_the_way_up()

    tunes(rig.bus, rig.train, 20, 40, 5)
    passes(rig, 0.2)

    assert kmh(rig) == near([7.0, 8.428571])
    assert said_rates(rig) == (20, 40, 5)


def test_a_tuned_deceleration_applies_to_a_slowing_under_way() -> None:
    rig = rated(car("3", up=20, down=40))
    turns(rig.bus, rig.train, 60)
    rig.runs(6.0)
    turns(rig.bus, rig.train, 0)
    rig.takes_out()

    tunes(rig.bus, rig.train, 20, 10, 19.8)
    passes(rig, 0.2)

    assert kmh(rig) == [57.0, 56.0]


def test_a_tuning_from_another_throttle_or_out_of_range_changes_nothing() -> None:
    """A rate or a full-power speed of 0 or over 500 is out of range."""
    dropped: list[tuple[float, float, float, str]] = [
        (10, 30, 19.8, "t-2"),
        (0, 30, 19.8, THROTTLE),
        (10, 0, 19.8, THROTTLE),
        (501, 30, 19.8, THROTTLE),
        (10, 501, 19.8, THROTTLE),
        (10, 30, 0, THROTTLE),
        (10, 30, 501, THROTTLE),
    ]
    for up, down, full_power, throttle in dropped:
        rig = on_the_way_up()

        tunes(rig.bus, rig.train, up, down, full_power, throttle)
        passes(rig, 0.2)

        assert kmh(rig) == [7.0, 9.0], (up, down, full_power, throttle)
        assert said_rates(rig) == OWN


def test_a_tuning_without_a_full_power_speed_changes_nothing() -> None:
    rig = on_the_way_up()

    rig.bus.publish(
        MOMENTUM_WANTED,
        {
            "train": rig.train,
            "throttle": THROTTLE,
            "acceleration": 10,
            "deceleration": 30,
        },
    )
    rig.bus.drain()
    passes(rig, 0.2)

    assert kmh(rig) == [7.0, 9.0]
    assert said_rates(rig) == OWN


def test_a_tuning_of_a_train_no_throttle_holds_changes_nothing() -> None:
    rig = rated(car("3", up=20, down=40))
    gives(rig.bus, rig.train)

    tunes(rig.bus, rig.train, 10, 30, 5)
    takes(rig.bus, rig.train)
    rig.takes_out()

    assert ramps(rig) == ([1.0, 3.0, 5.0], [58.0, 54.0, 50.0])
    assert said_rates(rig) == OWN


def test_a_release_brings_the_train_back_to_its_locomotives_values() -> None:
    """Released by its throttle or by a panel, which send the same `null`, or
    by its throttle taking another train."""
    for release in ("gives", "takes another"):
        rig = rated(car("3", up=20, down=40))
        tunes(rig.bus, rig.train, 10, 30, 5)
        assert said_rates(rig) == (10, 30, 5)

        if release == "gives":
            gives(rig.bus, rig.train)
        else:
            takes(rig.bus, "other")

        assert said_rates(rig) == OWN, release
        takes(rig.bus, rig.train)
        rig.takes_out()
        assert ramps(rig) == ([1.0, 3.0, 5.0], [58.0, 54.0, 50.0]), release
