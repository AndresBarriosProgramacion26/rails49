"""A person's throttle, and the road it takes to a locomotive (#297).

`tc49/layout/throttle_wanted` carries a train, a signed speed in scale km/h and
the id of the throttle turning the lever, and it reaches a decoder by the same
road a `move` does: one signed speed per addressed car, composed out of the
way the train points and the way round each of its cars is coupled (#296). So
a person pushes the lever forward and the train moves nose-first, whichever
way round the locomotives are wired and however many of them there are.

The lever is signed for the **train**, positive nose-first, which is the whole
difference from a `move`: a move states a magnitude and the block it is going
into, and this states the direction outright. So facing is not in the number
here, only in the refusal beside it — this app will not drive a train the rest
of the system is not holding the geometry of, and which block that facing
names is not asked, a facing lagging the train it is about.

A throttle drives only the train it holds, and drives it at any time, granted
move or not (ADR-0079, ADR-0081): the first `occupied` report from its move's
far sensor writes `0.0`, and a train running there stands until its throttle
sends `0` (#1421, rails49/.github#88). A lever
reversing a running train stops it instead, until the throttle has sent `0` or
this app has stopped the train (ADR-0084, ADR-0088).

A lever's speed is reached under momentum (rails49/.github#90), so a test
reads it after its steps (`runs`): 0.1 s for each km/h up and 0.2 s for each
down, the coasting rate (#1912). No sensor and no throttle here goes silent in that time.
"""

from collections.abc import Callable

import pytest
from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import AUTOMATIC, MANUAL

from tc49.layout import LayoutInterface
from tc49.lib.settings import mm_per_s
from tests.layout.railroad import (
    NEVER_SILENT_S,
    POWER_WANTED,
    SPEEDS,
    THROTTLE,
    THROTTLE_WANTED,
    align,
    alive,
    build,
    commanded,
    drains,
    energised,
    faces,
    fitted,
    gives,
    leads,
    levels,
    move,
    reads,
    removed,
    runs,
    settle,
    speeds,
    stand,
    takes,
    turns,
    wired,
)
from tests.layout.test_momentum import car, rated_roster

FIRST_STEP = 0.002
"""What the first step of a start writes: 0.5 km/h over the 250 km/h assumed
at full."""

Rig = tuple[InProcessBus, LayoutInterface, Clock, list[tuple[str, Payload]]]


def live(
    driving: str | None = None, allocated: dict[str, str] | None = None
) -> tuple[InProcessBus, LayoutInterface, Clock]:
    """The app with no sensor and no throttle going silent, however long a
    speed takes to reach."""
    return wired(
        driving=AUTOMATIC if driving is None else driving,
        allocated=allocated,
        sensor_silence_s=NEVER_SILENT_S,
        throttle_silence_s=NEVER_SILENT_S,
    )


def granted(bus: InProcessBus, train: str) -> None:
    """The dispatcher's grant: `train` from `up_w` across the crossover into
    `dn_e`, which is what a throttle's lever drives within."""
    align(bus, "crossover", "to_dn")
    move(bus, train, "crossover", "to_dn", "dn_e", last=True)


def underway(train: str, facing: str, driving: str | None = None) -> Rig:
    """A live railroad with `train` standing in `up_w` facing as stated, a
    throttle holding it and a move granted, and every traction write from
    there on."""
    bus, app, clock = live(driving)
    energised(bus)
    stand(bus, train, "up_w")
    faces(bus, **{train: facing})
    takes(bus, train)
    granted(bus, train)
    return bus, app, clock, commanded(bus)


def held(train: str, facing: str) -> tuple[InProcessBus, list[tuple[str, Payload]]]:
    """The same, for a test with no business with the arrival."""
    bus, _app, _clock, written = underway(train, facing)
    return bus, written


def test_a_lever_pushed_forward_runs_the_locomotive_forward() -> None:
    """Nose-first is what positive means, and the locomotive is coupled
    `forward`, so the fraction goes out with the lever's sign: 150 km/h of
    the 250 assumed at full (rails49/.github#90)."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 150)
    runs(bus, app, clock, 15.0)

    assert speeds(written)[-1:] == [("3", 0.6)]


def test_a_lever_pulled_back_runs_it_backwards() -> None:
    """The same train the other way: a person backs it up, and the sign of the
    lever is the sign of the movement."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", -150)
    runs(bus, app, clock, 15.0)

    assert speeds(written)[-1:] == [("3", -0.6)]


def test_a_lever_past_the_top_speed_runs_the_train_at_its_top_speed() -> None:
    """A locomotive with no measurements is assumed to run 250 km/h at full,
    and a train asked for more runs at that (rails49/.github#90)."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", -400)
    runs(bus, app, clock, 25.0)

    assert speeds(written)[-1:] == [("3", -1.0)]
    runs(bus, app, clock, 1.0)
    assert len(written) == 251


def test_a_lever_is_not_held_to_the_trains_maximum_speed() -> None:
    """A train of maximum speed 50 km/h whose curve runs 15 km/h at 0.1 and
    150 at full, read off the roster when it is placed: a lever asking 100
    runs it at 100, 0.1 + 0.9 × 85 / 135 of full (#1564)."""
    bus, app, clock = wired(
        driving=MANUAL,
        reread=lambda: rated_roster(car("3", maximum=50, full_power=100)),
        sensor_silence_s=NEVER_SILENT_S,
        throttle_silence_s=NEVER_SILENT_S,
    )
    fitted(bus, "3", ((0.1, mm_per_s(15, "N")), (1.0, mm_per_s(150, "N"))))
    energised(bus)
    stand(bus, "rated", "up_w")
    faces(bus, rated="up_w.A-to-B")
    takes(bus, "rated")
    written = commanded(bus)

    turns(bus, "rated", 100)
    runs(bus, app, clock, 10.0)

    assert speeds(written)[-1:] == [("3", 0.666667)]


def test_one_lever_drives_a_top_and_tail_set_opposite() -> None:
    """The whole reason orientation is a car's place in its train (ADR-0045):
    one number, two locomotives, opposite signs — and the person pushing it
    knows nothing of either address."""
    bus, app, clock, written = underway("topped", "up_w.A-to-B")
    turns(bus, "topped", 125)
    runs(bus, app, clock, 12.5)

    assert speeds(written)[-2:] == [("8", 0.5), ("4", -0.5)]


def test_the_lever_says_which_way_and_the_facing_does_not() -> None:
    """Positive is nose-first whichever end of its block the train's nose
    points at: a person drives the train they can see, and where the block's
    ends are is not something they hold a lever about."""
    bus, app, clock, written = underway("topped", "up_w.B-to-A")
    turns(bus, "topped", 125)
    runs(bus, app, clock, 12.5)

    assert speeds(written)[-2:] == [("8", 0.5), ("4", -0.5)]


def test_a_lever_lowered_coasts_whatever_the_deceleration_and_the_full_power_speed() -> (
    None
):
    """A locomotive at 40 km/h per second down whose full-power speed is
    20 km/h, 25 % of 80: from 60 km/h a lever's `0` takes off 0.5 km/h a
    step, the first a half step, above that speed and below it (#1575,
    #1912)."""
    bus, app, clock = wired(
        driving=MANUAL,
        reread=lambda: rated_roster(car("3", down=40, maximum=80, full_power=25)),
        sensor_silence_s=NEVER_SILENT_S,
        throttle_silence_s=NEVER_SILENT_S,
    )
    energised(bus)
    stand(bus, "rated", "up_w")
    faces(bus, rated="up_w.A-to-B")
    takes(bus, "rated")
    turns(bus, "rated", 60)
    runs(bus, app, clock, 5.0)
    written = commanded(bus)
    bus.drain()
    written.clear()

    turns(bus, "rated", 0)
    runs(bus, app, clock, 13.0)

    assert [round(speed * 250, 3) for _addr, speed in speeds(written)] == [
        *(59.75 - 0.5 * step for step in range(120)),
        0.0,
    ]


def test_centring_the_lever_stops_every_car() -> None:
    """The control a person reaches for when something is wrong, and it reaches
    the same addresses the driving did, at 5 km/h per second."""
    bus, app, clock, written = underway("topped", "up_w.A-to-B")
    turns(bus, "topped", 125)
    runs(bus, app, clock, 12.5)
    turns(bus, "topped", 0.0)
    runs(bus, app, clock, 24.9)
    assert all(speed != 0.0 for _addr, speed in speeds(written))

    runs(bus, app, clock, 0.1)
    assert speeds(written)[-2:] == [("8", 0.0), ("4", 0.0)]


def test_a_car_with_no_address_is_not_commanded() -> None:
    """Nothing reads `kind`: the address is what says a car can be told a
    speed, so the van with no decoder is passed over."""
    bus, app, clock, written = underway("van", "up_w.A-to-B")
    turns(bus, "van", 125)
    runs(bus, app, clock, 12.5)

    assert speeds(written)[-1:] == [("9", 0.5)]
    assert {addr for addr, _speed in speeds(written)} == {"9"}


def test_a_throttle_drives_in_manual_as_in_automatic() -> None:
    """The driving mode decides who drives a train no throttle holds; a train
    a throttle holds is that throttle's either way (ADR-0079)."""
    bus, app, clock, written = underway("single", "up_w.A-to-B", MANUAL)
    turns(bus, "single", 150)
    runs(bus, app, clock, 15.0)

    assert speeds(written)[-1:] == [("3", 0.6)]


def stood(driving: str | None = None) -> Rig:
    """A live railroad with `single` standing in `up_w`, a throttle holding it
    and no move granted, and every traction write from there on."""
    bus, app, clock = live(driving)
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    takes(bus, "single")
    return bus, app, clock, commanded(bus)


def test_a_lever_with_no_move_outstanding_writes_its_speed_in_automatic() -> None:
    """A throttle drives the train it holds at any time, granted move or not:
    a person at a platform backs a train up a few centimetres (ADR-0081,
    decision 1)."""
    bus, app, clock, written = stood()
    turns(bus, "single", -75)
    runs(bus, app, clock, 7.5)

    assert speeds(written)[-1:] == [("3", -0.3)]


def test_a_lever_with_no_move_outstanding_writes_its_speed_in_manual() -> None:
    bus, app, clock, written = stood(MANUAL)
    turns(bus, "single", 75)
    runs(bus, app, clock, 7.5)

    assert speeds(written)[-1:] == [("3", 0.3)]


def arrived() -> Rig:
    """`single` held and run at 100 km/h to its far sensor, where this app
    stops it, the move over, and every traction write from that `0.0` on."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1:] == [("3", 0.4)]
    written.clear()
    reads(bus, "dn_e.A", "occupied")
    reads(bus, "dn_e.B", "occupied")
    settle(bus, app, clock)
    alive(bus)
    runs(bus, app, clock, 2.5)
    assert speeds(written) == [("3", 0.0)]
    return bus, app, clock, written


def test_the_moves_end_stops_the_train_until_the_lever_sends_zero() -> None:
    """The far sensor stops the throttle's train. The train then stands
    until its throttle sends `0`, the move ending meanwhile changing
    nothing: a nonzero frame writes `0.0`, the `0` to the standing train
    writes nothing, and the frame after it drives with no new grant
    (#1421)."""
    bus, app, clock, written = arrived()
    turns(bus, "single", 100)
    assert speeds(written) == [("3", 0.0), ("3", 0.0)]

    turns(bus, "single", 0)
    assert speeds(written) == [("3", 0.0), ("3", 0.0)]

    turns(bus, "single", 100)
    assert speeds(written)[2:] == [("3", FIRST_STEP)]
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1:] == [("3", 0.4)]


def at_80() -> Rig:
    """`single` held and run at 80 km/h towards its far sensor, the entry
    sensor having reported, with no traction write kept."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 80)
    runs(bus, app, clock, 8.0)
    assert speeds(written)[-1:] == [("3", 0.32)]
    reads(bus, "dn_e.A", "occupied")
    written.clear()
    return bus, app, clock, written


def test_the_far_sensors_first_occupied_report_stops_a_held_train_in_that_turn() -> (
    None
):
    """`0.0` in the turn of the report, with no braking and no step after it,
    and nothing more written by the arrival (rails49/.github#88)."""
    bus, app, clock, written = at_80()

    reads(bus, "dn_e.B", "occupied")
    assert speeds(written) == [("3", 0.0)]

    runs(bus, app, clock, 2.0)
    assert speeds(written) == [("3", 0.0)]


def test_a_train_stopped_on_the_first_report_stands_until_the_lever_sends_zero() -> (
    None
):
    """The wait for a `0` starts with the stop, before the confirm time: a
    lever speed writes `0.0`, and the one after the `0` is written."""
    bus, app, clock, written = at_80()
    reads(bus, "dn_e.B", "occupied")
    for speed in (80, 0, 10):
        turns(bus, "single", speed)

    assert speeds(written) == [("3", 0.0), ("3", 0.0), ("3", FIRST_STEP)]
    runs(bus, app, clock, 2.0)
    assert speeds(written)[-1:] == [("3", 0.04)]


def test_a_far_sensor_report_out_of_order_writes_nothing_to_a_held_train() -> None:
    """The far sensor reports before the entry sensor, so the report is not
    the train (#1492)."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 80)
    runs(bus, app, clock, 8.0)
    written.clear()

    reads(bus, "dn_e.B", "occupied")
    runs(bus, app, clock, 0.1)

    assert speeds(written) == []


def test_an_occupied_that_does_not_stand_gives_a_held_train_nothing_back() -> None:
    """The sensor reads `clear` again inside the confirm time. The `clear`
    that stands for the clear hold writes nothing: the train is the person's,
    who drives on after a `0`. The move is still outstanding, so the far
    sensor stops the train again."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 10)
    runs(bus, app, clock, 2.0)
    reads(bus, "dn_e.A", "occupied")
    settle(bus, app, clock)
    settled = levels(bus)
    reads(bus, "dn_e.B", "occupied")
    assert speeds(written)[-1:] == [("3", 0.0)]
    runs(bus, app, clock, 0.2)
    written.clear()
    reads(bus, "dn_e.B", "clear")
    settle(bus, app, clock, after=1.0)
    assert speeds(written) == []
    assert settled == []

    turns(bus, "single", 0.0)
    turns(bus, "single", 75)
    runs(bus, app, clock, 7.5)
    assert speeds(written)[-1:] == [("3", 0.3)]
    assert all(speed != 0.0 for _addr, speed in speeds(written))

    reads(bus, "dn_e.A", "occupied")
    reads(bus, "dn_e.B", "occupied")
    assert speeds(written)[-1:] == [("3", 0.0)]


def test_an_occupied_that_stands_ends_a_held_trains_move_at_the_confirm_time() -> None:
    """The train is at `0` already, stopped at the report, and is written no
    second `0.0`. The move over, the far sensor stops the person no more."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 10)
    runs(bus, app, clock, 2.0)
    reads(bus, "dn_e.A", "occupied")
    settle(bus, app, clock)
    settled = levels(bus)
    reads(bus, "dn_e.B", "occupied")
    runs(bus, app, clock, 0.2)
    settle(bus, app, clock, after=0.05)
    assert settled == []

    settle(bus, app, clock, after=0.05)
    assert settled == [("dn_e.B", "occupied")]
    assert speeds(written)[-2:] == [("3", 0.04), ("3", 0.0)]
    written.clear()

    turns(bus, "single", 0.0)
    turns(bus, "single", 75)
    runs(bus, app, clock, 7.5)
    reads(bus, "dn_e.B", "clear")
    settle(bus, app, clock)
    reads(bus, "dn_e.A", "occupied")
    reads(bus, "dn_e.B", "occupied")
    settle(bus, app, clock)

    assert speeds(written)[-1:] == [("3", 0.3)]
    assert all(speed != 0.0 for _addr, speed in speeds(written))


def test_a_held_train_standing_at_zero_on_the_first_report_waits_for_no_zero() -> None:
    """It was not running, so the report writes the `0.0` it already had, and
    the next frame drives."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)
    turns(bus, "single", 0.0)
    runs(bus, app, clock, 20.0)
    assert speeds(written)[-1:] == [("3", 0.0)]
    written.clear()

    reads(bus, "dn_e.A", "occupied")
    reads(bus, "dn_e.B", "occupied")
    turns(bus, "single", 100)

    assert speeds(written) == [("3", 0.0), ("3", FIRST_STEP)]
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1:] == [("3", 0.4)]


def test_a_release_and_take_after_the_far_sensor_stop_drives_at_once() -> None:
    """A take starts the page's slider at 0 with no `0` sent, so the next
    frame drives (#1421)."""
    bus, app, clock, written = arrived()
    gives(bus, "single")
    takes(bus, "single")
    turns(bus, "single", 100)

    assert speeds(written) == [("3", 0.0), ("3", 0.0), ("3", FIRST_STEP)]
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1:] == [("3", 0.4)]


def test_a_placement_after_the_far_sensor_stop_drives_at_once() -> None:
    """`train_placed` puts the page's slider at 0 with no `0` sent (#1421)."""
    bus, app, clock, written = arrived()
    stand(bus, "single", "dn_e")
    turns(bus, "single", 100)

    assert speeds(written) == [("3", 0.0), ("3", FIRST_STEP)]
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1:] == [("3", 0.4)]


def test_a_removal_after_the_far_sensor_stop_drives_at_once() -> None:
    """`train_removed` puts the page's slider at 0 with no `0` sent. The train
    is driven again once it is placed (#1421)."""
    bus, app, clock, written = arrived()
    removed(bus, "single")
    stand(bus, "single", "dn_e")
    turns(bus, "single", 100)

    assert speeds(written) == [("3", 0.0), ("3", 0.0), ("3", FIRST_STEP)]
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1:] == [("3", 0.4)]


def test_power_off_after_the_far_sensor_stop_drives_at_once() -> None:
    """`state/power` reading `off` puts the page's slider at 0 with no `0`
    sent, so the first frame once the rails are live again drives (#1421)."""
    bus, app, clock, written = arrived()
    bus.publish(POWER_WANTED, {"power": "off"})
    bus.drain()
    bus.publish(POWER_WANTED, {"power": "on"})
    bus.drain()
    energised(bus)
    turns(bus, "single", 100)

    assert speeds(written)[-1] == ("3", FIRST_STEP)
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1] == ("3", 0.4)


def test_a_train_coasting_on_a_zero_drives_on_after_its_far_sensor() -> None:
    """A train whose last write was `0.0` when it reached its far sensor was
    not running, so the far sensor did not stop it, and the next frame
    drives (#1421)."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)
    turns(bus, "single", 0.0)
    runs(bus, app, clock, 20.0)
    assert speeds(written)[-1:] == [("3", 0.0)]
    written.clear()
    reads(bus, "dn_e.A", "occupied")
    reads(bus, "dn_e.B", "occupied")
    settle(bus, app, clock)
    turns(bus, "single", 100)

    assert speeds(written) == [("3", 0.0), ("3", FIRST_STEP)]
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1:] == [("3", 0.4)]


def test_a_lever_while_draining_writes_its_speed() -> None:
    """A drain keeps the supply on, so the rails are live and a person's hand
    is heard: pulling back to stop is what a drain wants."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    drains(bus)
    turns(bus, "single", 50)
    runs(bus, app, clock, 5.0)

    assert speeds(written)[-1:] == [("3", 0.2)]


def test_a_lever_for_a_train_taken_off_the_layout_writes_nothing() -> None:
    """A train this app holds no position for stands nowhere, and a lever for
    it would drive a decoder in a hand."""
    bus, app, clock, written = stood()
    removed(bus, "single")
    turns(bus, "single", 100)
    runs(bus, app, clock, 1.0)

    assert speeds(written) == [("3", 0.0)]


def test_a_lever_after_a_restart_drives_a_train_the_allocation_names() -> None:
    """`train_placed` is an event, so a restarted app takes where the train
    stands from the dispatcher's retained allocation, and the lever is not
    dead until the train is dispatched or dragged (#579, #960)."""
    bus, app, clock = live(MANUAL, allocated={"single": "up_w"})
    energised(bus)
    faces(bus, single="up_w.A-to-B")
    takes(bus, "single")
    written = commanded(bus)
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)

    assert speeds(written)[-1:] == [("3", 0.4)]


def test_a_flip_at_speed_writes_zero_until_the_lever_is_at_zero() -> None:
    """A reverser moves only with the lever at 0 (ADR-0084): a frame of the
    other sign stops the train instead, at once, and so does every later one
    of that sign until the throttle sends `0`. From there the other way is
    free."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1:] == [("3", 0.4)]
    written.clear()

    for speed in (-100, -100, 0, -100):
        turns(bus, "single", speed)

    assert speeds(written) == [("3", 0.0), ("3", 0.0), ("3", -FIRST_STEP)]
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1:] == [("3", -0.4)]


def test_a_flip_late_in_a_long_coast_writes_zero_until_the_lever_sends_zero() -> None:
    """A train coasting on its lever's `0` runs until its `0.0` is written: 19
    s after the `0` it still runs at 4.75 km/h, and a frame of the other sign
    stops it at once (ADR-0084, #1912)."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)
    turns(bus, "single", 0)
    runs(bus, app, clock, 19.0)
    assert speeds(written)[-1:] == [("3", 0.019)]
    written.clear()

    turns(bus, "single", -100)
    assert speeds(written) == [("3", 0.0)]
    runs(bus, app, clock, 2.0)
    turns(bus, "single", -100)
    assert speeds(written) == [("3", 0.0), ("3", 0.0)]

    turns(bus, "single", 0)
    turns(bus, "single", -100)
    assert speeds(written)[2:] == [("3", -FIRST_STEP)]


def test_an_arrival_lets_the_lever_drive_the_other_way() -> None:
    """The arrival's `0.0` stops the train as the throttle's own `0` would,
    so the other way is free from there (#962). The train here was stopped
    by its reversed lever before it arrived, so it was not running and the
    far sensor does not hold it for a `0` (#1421)."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1:] == [("3", 0.4)]
    written.clear()
    turns(bus, "single", -100)
    reads(bus, "dn_e.A", "occupied")
    reads(bus, "dn_e.B", "occupied")
    settle(bus, app, clock)
    turns(bus, "single", -100)

    assert speeds(written) == [("3", 0.0), ("3", 0.0), ("3", -FIRST_STEP)]
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1:] == [("3", -0.4)]


def test_a_cut_lets_the_lever_drive_the_other_way() -> None:
    """A cut writes `0.0` over every row and stops every train (#962)."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)
    bus.publish(POWER_WANTED, {"power": "off"})
    bus.drain()
    bus.publish(POWER_WANTED, {"power": "on"})
    bus.drain()
    energised(bus)
    turns(bus, "single", -100)

    assert speeds(written)[-3:] == [("3", 0.4), ("3", 0.0), ("3", -FIRST_STEP)]
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1] == ("3", -0.4)


def test_a_release_in_manual_lets_the_next_take_drive_the_other_way() -> None:
    """A release in `manual` writes `0.0`, and the next take opens at
    Forward with the slider at 0: its first frame drives (#962)."""
    bus, app, clock, written = underway("single", "up_w.A-to-B", MANUAL)
    turns(bus, "single", -100)
    runs(bus, app, clock, 10.0)
    gives(bus, "single")
    takes(bus, "single")
    turns(bus, "single", 100)

    assert speeds(written)[-3:] == [("3", -0.4), ("3", 0.0), ("3", FIRST_STEP)]
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1:] == [("3", 0.4)]


def test_a_flip_against_the_speed_layout_gave_writes_zero() -> None:
    """The last speed written for the train is the one `layout` gave as much
    as the lever's: a train taken running nose-first and pulled back stops first."""
    bus, app, clock = live()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    written = commanded(bus)
    granted(bus, "single")
    runs(bus, app, clock, 15.0)
    takes(bus, "single")
    turns(bus, "single", -100)

    assert speeds(written)[-2:] == [("3", 0.12), ("3", 0.0)]


def test_a_flip_on_a_top_and_tail_set_stops_both_locomotives() -> None:
    """The sign compared is the train's, before it is composed onto the cars,
    so the two locomotives running opposite are one direction here."""
    bus, app, clock, written = underway("topped", "up_w.A-to-B")
    turns(bus, "topped", 125)
    runs(bus, app, clock, 12.5)
    turns(bus, "topped", -125)

    assert speeds(written)[-4:] == [
        ("8", 0.5),
        ("4", -0.5),
        ("8", 0.0),
        ("4", 0.0),
    ]


def test_the_next_grant_brings_the_lever_back() -> None:
    """A train that has arrived and been granted the next move is the
    throttle's to drive again."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    reads(bus, "dn_e.A", "occupied")
    reads(bus, "dn_e.B", "occupied")
    settle(bus, app, clock)
    stand(bus, "single", "up_w")
    granted(bus, "single")
    turns(bus, "single", 100)

    assert speeds(written) == [("3", 0.0), ("3", FIRST_STEP)]
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1:] == [("3", 0.4)]


def test_a_lever_naming_no_throttle_writes_nothing() -> None:
    """The id is what says whose the lever is, so a frame without one is
    nobody's and is dropped (ADR-0079)."""
    bus, written = held("single", "up_w.A-to-B")
    bus.publish(THROTTLE_WANTED, {"train": "single", "speed": 150})
    bus.drain()

    assert speeds(written) == []


def test_a_lever_on_a_throttle_that_does_not_hold_the_train_writes_nothing() -> None:
    """At most one throttle holds a train, and only that one drives it."""
    bus, written = held("single", "up_w.A-to-B")
    turns(bus, "single", 150, throttle="t-2")

    assert speeds(written) == []


def test_a_throttle_for_a_train_no_throttle_holds_writes_nothing() -> None:
    """The grant is what moves a train in `automatic`, and a lever nobody is
    holding does not get to overtake it."""
    bus, app, clock = live()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    written = commanded(bus)
    granted(bus, "single")
    runs(bus, app, clock, 15.0)
    assert speeds(written)[-1:] == [("3", 0.12)]
    written.clear()

    turns(bus, "single", 225)
    runs(bus, app, clock, 1.0)

    assert speeds(written) == []


def test_a_throttle_for_a_train_given_back_writes_nothing() -> None:
    """The gesture is refused from the moment the throttle lets go: released
    running in `automatic` below its limit of 30 km/h, the train keeps the
    speed the person left, and that is all that is on the row (ADR-0081,
    decision 6)."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 20)
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1:] == [("3", 0.08)]
    written.clear()

    gives(bus, "single")
    turns(bus, "single", 225)
    runs(bus, app, clock, 1.0)

    assert speeds(written) == []


def test_nothing_is_written_while_the_rails_are_dead() -> None:
    """Dead rails refuse a person's hand as they refuse a grant (ADR-0041).
    Nothing is written rather than a zero: the row holds whatever it last
    held, and a gesture that could not be acted on has said nothing."""
    bus, written = held("single", "up_w.A-to-B")
    bus.publish("tc49/layout/state/device/track", {"power": "off"})
    bus.drain()
    turns(bus, "single", 150)

    assert speeds(written) == []


def test_a_throttle_for_a_train_with_no_facing_writes_nothing() -> None:
    """No facing, no move, and no lever either: this app will not drive a
    train whose geometry it cannot say."""
    bus, _app = build()
    energised(bus)
    stand(bus, "single", "up_w")
    takes(bus, "single")
    granted(bus, "single")
    written = commanded(bus)
    turns(bus, "single", 150)

    assert speeds(written) == []


def test_a_facing_outside_the_vocabulary_is_no_facing() -> None:
    """The `<block>.<A-to-B|B-to-A>` form is the vocabulary, and a bare end
    letter is outside it (#241)."""
    bus, written = held("single", "up_w.B")
    turns(bus, "single", 150)

    assert speeds(written) == []


def test_a_facing_that_has_not_caught_up_with_the_train_still_drives_it() -> None:
    """Which block the facing names is not asked of a lever. A facing lags the
    train it is about — another app publishes it, on another topic — and a
    lever that went dead for as long as the lag lasted would be a person
    pulling back to stop and not being heard."""
    bus, app, clock, written = underway("single", "up_e.A-to-B")
    turns(bus, "single", 150)
    runs(bus, app, clock, 15.0)

    assert speeds(written)[-1:] == [("3", 0.6)]


def test_an_unreadable_gesture_writes_nothing() -> None:
    """A frame that cannot be read is dropped, silently and to the trace: this
    app answers nothing, so a refusal would have nowhere to go (ADR-0034)."""
    bus, written = held("single", "up_w.A-to-B")
    for payload in (
        {},
        {"train": "single", "throttle": "t-1"},
        {"speed": 125, "throttle": "t-1"},
        {"train": 1, "speed": 125, "throttle": "t-1"},
        {"train": "single", "speed": 125, "throttle": ""},
    ):
        bus.publish(THROTTLE_WANTED, payload)
        bus.drain()

    assert speeds(written) == []


def test_a_person_drives_their_train_across_a_transit_the_grant_set() -> None:
    """The whole point of the two halves meeting: the dispatcher granted the
    move, the points threw and the transit is armed, and the train crosses on
    a person's lever with nothing this app wrote of its own."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)

    assert speeds(written)[-1:] == [("3", 0.4)]


# -- a leading end changed under a running lever (#1514) ------------------------

CHANGED = [
    pytest.param({"single": "up_w.B-to-A"}, id="turn-around"),
    pytest.param({"single": "up_w.A-to-B"}, id="front-at-other-end"),
]
"""Rows that change the leading end of `single`, facing `up_w.A-to-B` and led
by its head, to `rear`: one that turns its facing with it, and one that leaves
its facing. Either way a positive lever then drives the train rear first."""


def rear_led(bus: InProcessBus, facing: dict[str, str]) -> None:
    """The scheduler's row naming `single` with its facing as stated and its
    leading end `rear`."""
    leads(bus, facing, {"single": "rear"})


@pytest.mark.parametrize("facing", CHANGED)
def test_a_changed_leading_end_stops_a_lever_driven_train_until_the_lever_sends_zero(
    facing: dict[str, str],
) -> None:
    """The row writes `0.0` in its own turn. Every nonzero frame then writes
    `0.0`, either sign, until the throttle sends `0`. The frame after the `0`
    drives the train rear first."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1:] == [("3", 0.4)]
    written.clear()

    rear_led(bus, facing)
    assert speeds(written) == [("3", 0.0)]

    turns(bus, "single", 100)
    turns(bus, "single", -100)
    assert speeds(written) == [("3", 0.0), ("3", 0.0), ("3", 0.0)]

    turns(bus, "single", 0)
    turns(bus, "single", 100)
    assert speeds(written)[3:] == [("3", -FIRST_STEP)]
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1:] == [("3", -0.4)]


@pytest.mark.parametrize("facing", CHANGED)
def test_a_changed_leading_end_keeps_a_refused_lever_waiting_for_zero(
    facing: dict[str, str],
) -> None:
    """The lever was pulled the other way while the train ran, which stopped
    it (ADR-0084). After the row the same lever, never at `0`, writes `0.0`
    until the throttle sends `0`, and the frame after the `0` drives the
    train."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)
    turns(bus, "single", -100)
    assert speeds(written)[-1:] == [("3", 0.0)]
    written.clear()

    rear_led(bus, facing)
    turns(bus, "single", -100)
    runs(bus, app, clock, 3.0)
    assert speeds(written) == [("3", 0.0)]

    turns(bus, "single", 0)
    turns(bus, "single", -100)
    assert speeds(written)[1:] == [("3", FIRST_STEP)]


def test_a_changed_leading_end_ends_a_change_of_speed_under_way() -> None:
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 100)
    runs(bus, app, clock, 2.0)
    assert 0.0 < speeds(written)[-1][1] < 0.4
    written.clear()

    rear_led(bus, {"single": "up_w.B-to-A"})
    runs(bus, app, clock, 10.0)

    assert speeds(written) == [("3", 0.0)]


def test_a_changed_leading_end_writes_nothing_with_the_lever_at_zero() -> None:
    """The train stands at its lever's `0`, so the next frame drives it."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)
    turns(bus, "single", 0)
    runs(bus, app, clock, 20.0)
    assert speeds(written)[-1:] == [("3", 0.0)]
    written.clear()

    rear_led(bus, {"single": "up_w.B-to-A"})
    assert speeds(written) == []

    turns(bus, "single", 100)
    assert speeds(written) == [("3", -FIRST_STEP)]


@pytest.mark.parametrize("facing", CHANGED)
def test_a_changed_leading_end_keeps_a_lever_raised_under_the_brake_waiting_for_zero(
    facing: dict[str, str],
) -> None:
    """The train stands with its brake held and its lever at 40 as the row
    comes. The brake released at 40 does not start it the other way
    (#1913)."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 40, braking=True)
    assert speeds(written) == []

    rear_led(bus, facing)
    turns(bus, "single", 40, braking=False)
    runs(bus, app, clock, 3.0)
    assert {speed for _addr, speed in speeds(written)} == {0.0}
    written.clear()

    turns(bus, "single", 0)
    turns(bus, "single", 40)
    assert speeds(written) == [("3", -FIRST_STEP)]


def test_a_facing_moved_on_with_the_leading_end_unchanged_writes_nothing() -> None:
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)
    written.clear()

    faces(bus, single="dn_e.A-to-B")
    turns(bus, "single", 100)
    runs(bus, app, clock, 1.0)

    assert speeds(written) == []


def test_a_changed_leading_end_under_a_move_this_app_drives_writes_nothing() -> None:
    """A move is signed once (#1513), and the scheduler turns the facing and
    the leading end together, so the decoder's sign stays."""
    bus, app, clock = live()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    written = commanded(bus)
    granted(bus, "single")
    runs(bus, app, clock, 2.0)
    count = len(written)

    rear_led(bus, {"single": "up_w.B-to-A"})
    assert len(written) == count

    runs(bus, app, clock, 15.0)
    assert speeds(written)[-1:] == [("3", 0.12)]
    assert all(speed > 0.0 for _addr, speed in speeds(written))


def flipped() -> Rig:
    """`single` held with no move granted, run at 100 km/h and then stopped
    by a row that turns its facing and its leading end, and every traction
    write from that stop on."""
    bus, app, clock, written = stood()
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)
    written.clear()
    rear_led(bus, {"single": "up_w.B-to-A"})
    assert speeds(written) == [("3", 0.0)]
    return bus, app, clock, written


def release_and_take(bus: InProcessBus) -> None:
    gives(bus, "single")
    takes(bus, "single")


def placement(bus: InProcessBus) -> None:
    stand(bus, "single", "up_w")


def removal(bus: InProcessBus) -> None:
    removed(bus, "single")
    stand(bus, "single", "up_w")


def power_off(bus: InProcessBus) -> None:
    bus.publish(POWER_WANTED, {"power": "off"})
    bus.drain()
    bus.publish(POWER_WANTED, {"power": "on"})
    bus.drain()
    energised(bus)


@pytest.mark.parametrize("ends", [release_and_take, placement, removal, power_off])
def test_the_wait_after_a_changed_leading_end_ends_without_a_zero(
    ends: Callable[[InProcessBus], None],
) -> None:
    """Where #1421's wait ends: a take, a release, a placement, a removal and
    `state/power` reading `off`. The page shows the slider at 0 after each
    and sends nothing, so the next frame drives."""
    bus, app, clock, written = flipped()
    ends(bus)
    turns(bus, "single", 100)

    assert speeds(written)[-1] == ("3", -FIRST_STEP)
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1] == ("3", -0.4)


# -- the stop button: `at_once` (#1851) -------------------------------------------


def test_the_stop_buttons_zero_stops_every_car_in_that_turn() -> None:
    """`at_once` with `0`: `0.0` to every address of the train at once, and
    no step follows."""
    bus, app, clock, written = underway("topped", "up_w.A-to-B")
    turns(bus, "topped", 125)
    runs(bus, app, clock, 12.5)
    written.clear()

    turns(bus, "topped", 0, at_once=True)

    assert speeds(written) == [("8", 0.0), ("4", 0.0)]
    runs(bus, app, clock, 10.0)
    assert speeds(written) == [("8", 0.0), ("4", 0.0)]


def test_a_zero_with_at_once_false_coasts() -> None:
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)
    written.clear()

    turns(bus, "single", 0, at_once=False)

    assert speeds(written) == [("3", 0.399)]
    runs(bus, app, clock, 20.0)
    assert speeds(written)[-1:] == [("3", 0.0)]


def test_after_the_stop_buttons_zero_a_lever_of_the_other_sign_is_taken() -> None:
    """The stop drops the sign held against a reversing lever, as the
    throttle's own `0` does once reached (ADR-0088)."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)
    turns(bus, "single", 0, at_once=True)
    written.clear()

    turns(bus, "single", -100)

    assert speeds(written) == [("3", -FIRST_STEP)]


def test_at_once_with_a_speed_writes_it_in_one_write() -> None:
    """Held there: no step follows."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")

    turns(bus, "single", 100, at_once=True)

    assert speeds(written) == [("3", 0.4)]
    runs(bus, app, clock, 10.0)
    assert speeds(written) == [("3", 0.4)]


def test_at_once_on_a_reversing_lever_writes_zero_and_holds_the_sign() -> None:
    """The reverser rule stands (ADR-0084): `at_once` or not, a lever of the
    other sign on a running train writes `0.0` until the throttle sends
    `0`."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)
    written.clear()

    turns(bus, "single", -100, at_once=True)
    turns(bus, "single", -100, at_once=True)

    assert speeds(written) == [("3", 0.0), ("3", 0.0)]


def test_a_frame_whose_at_once_is_not_a_boolean_writes_nothing() -> None:
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    bus.publish(
        THROTTLE_WANTED,
        {"train": "single", "speed": 100, "throttle": THROTTLE, "at_once": 1},
    )
    bus.drain()
    runs(bus, app, clock, 1.0)

    assert speeds(written) == []


def test_the_stop_buttons_zero_stops_a_train_in_manual() -> None:
    bus, app, clock, written = underway("single", "up_w.A-to-B", MANUAL)
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)
    written.clear()

    turns(bus, "single", 0, at_once=True)

    assert speeds(written) == [("3", 0.0)]
    runs(bus, app, clock, 10.0)
    assert speeds(written) == [("3", 0.0)]


def test_the_stop_buttons_zero_ends_the_wait_after_a_far_sensor_stop() -> None:
    """It is a `0` (#1421): the frame after it drives the train."""
    bus, _app, _clock, written = at_80()
    reads(bus, "dn_e.B", "occupied")

    turns(bus, "single", 0, at_once=True)
    turns(bus, "single", 10)

    assert speeds(written)[-1:] == [("3", FIRST_STEP)]


# -- the brake: `braking` (#1913) --------------------------------------------------
#
# `single` falls 1.5 km/h a step with its brake held, 0.75 in the first, and
# coasts at 0.5. A km/h is 0.004 of full.


def at_100() -> Rig:
    """`single` held, running steady at 100 km/h, fraction 0.4."""
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1:] == [("3", 0.4)]
    written.clear()
    return bus, app, clock, written


def test_a_frame_with_braking_slows_the_train_at_its_deceleration_to_a_stand() -> None:
    bus, app, clock, written = at_100()

    turns(bus, "single", 100, braking=True)
    assert speeds(written) == [("3", 0.397)]
    runs(bus, app, clock, 0.2)
    assert speeds(written) == [("3", 0.397), ("3", 0.391), ("3", 0.385)]
    runs(bus, app, clock, 6.5)

    assert speeds(written)[-1:] == [("3", 0.0)]


def test_the_frame_that_ends_the_braking_sends_the_train_on_to_its_speed() -> None:
    bus, app, clock, written = at_100()
    turns(bus, "single", 100, braking=True)
    runs(bus, app, clock, 1.0)
    assert speeds(written)[-1:] == [("3", 0.337)]

    turns(bus, "single", 100, braking=False)
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-1:] == [("3", 0.4)]


@pytest.mark.parametrize("braking", [None, False])
def test_a_frame_with_no_braking_coasts(braking: bool | None) -> None:
    bus, app, clock, written = at_100()

    turns(bus, "single", 0, braking=braking)
    runs(bus, app, clock, 0.2)

    assert speeds(written) == [("3", 0.399), ("3", 0.397), ("3", 0.395)]


def test_a_zero_after_a_braked_stand_writes_nothing_and_the_train_stands() -> None:
    bus, app, clock, written = at_100()
    turns(bus, "single", 100, braking=True)
    runs(bus, app, clock, 7.0)
    written.clear()

    turns(bus, "single", 0, braking=False)
    runs(bus, app, clock, 2.0)

    assert speeds(written) == []


def test_after_a_braked_stand_a_lever_of_the_other_sign_is_taken() -> None:
    bus, app, clock, written = at_100()
    turns(bus, "single", 100, braking=True)
    runs(bus, app, clock, 7.0)
    written.clear()

    turns(bus, "single", -100)

    assert speeds(written) == [("3", -FIRST_STEP)]


def test_a_lever_of_the_other_sign_under_the_brake_stops_the_train_at_once() -> None:
    """The refusal of a reversing lever stands (ADR-0084)."""
    bus, app, clock, written = at_100()
    turns(bus, "single", 100, braking=True)
    runs(bus, app, clock, 1.0)
    written.clear()

    turns(bus, "single", -100, braking=True)
    runs(bus, app, clock, 1.0)

    assert speeds(written) == [("3", 0.0)]


@pytest.mark.parametrize(("speed", "fraction"), [(0, 0.0), (50, 0.2)])
def test_at_once_is_written_without_momentum_whatever_braking_says(
    speed: float, fraction: float
) -> None:
    bus, app, clock, written = at_100()

    turns(bus, "single", speed, at_once=True, braking=True)
    runs(bus, app, clock, 1.0)

    assert speeds(written) == [("3", fraction)]


def test_a_frame_whose_braking_is_not_a_boolean_writes_nothing() -> None:
    bus, app, clock, written = at_100()
    bus.publish(
        THROTTLE_WANTED,
        {"train": "single", "speed": 0, "throttle": THROTTLE, "braking": 1},
    )
    bus.drain()
    runs(bus, app, clock, 1.0)

    assert speeds(written) == []


# -- shunting: `shunting` (#1914) ---------------------------------------------------
#
# The shunting speed, 30 km/h, is 0.12 of full. A shunting train gains 3 km/h a
# step, 1.5 in the first, and loses 4.5, 2.25 in the first. `single` gains 1 by
# its own rate.


def shunts(bus: InProcessBus) -> bool:
    """Whether `state/speeds` says `single` is in shunting."""
    row: Payload = bus.last_values[SPEEDS]["speeds"]  # type: ignore[assignment]
    return row["single"]["shunting"]  # type: ignore[index, return-value]


@pytest.mark.parametrize("driving", [MANUAL, AUTOMATIC])
def test_a_frame_with_shunting_brings_a_standing_train_to_the_shunting_speed(
    driving: str,
) -> None:
    """The speed asked is 80 km/h. The move is granted, in either mode."""
    bus, app, clock, written = underway("single", "up_w.A-to-B", driving)

    turns(bus, "single", 80, shunting=True)
    assert shunts(bus)
    assert speeds(written) == [("3", 0.006)]
    runs(bus, app, clock, 0.2)
    assert speeds(written) == [("3", 0.006), ("3", 0.018), ("3", 0.03)]
    runs(bus, app, clock, 2.0)

    assert speeds(written)[-1:] == [("3", 0.12)]


def shunting_at_30(driving: str | None = None) -> Rig:
    """`single` held, in shunting and running steady at 30 km/h, with no
    traction write kept."""
    bus, app, clock, written = underway("single", "up_w.A-to-B", driving)
    turns(bus, "single", 30, shunting=True)
    runs(bus, app, clock, 2.0)
    assert speeds(written)[-1:] == [("3", 0.12)]
    written.clear()
    return bus, app, clock, written


@pytest.mark.parametrize("braking", [None, True])
def test_a_shunting_trains_lowered_lever_slows_it_without_coasting(
    braking: bool | None,
) -> None:
    bus, app, clock, written = shunting_at_30()

    turns(bus, "single", 0, braking=braking, shunting=True)
    runs(bus, app, clock, 1.0)

    assert [round(speed * 250, 3) for _addr, speed in speeds(written)] == [
        *(27.75 - 4.5 * step for step in range(7)),
        0.0,
    ]


def test_shunting_is_ignored_on_a_train_above_the_shunting_speed() -> None:
    """At 100 km/h the frame's speed, 80, is acted on: the train coasts."""
    bus, app, clock, written = at_100()

    turns(bus, "single", 80, shunting=True)
    runs(bus, app, clock, 5.0)

    assert not shunts(bus)
    assert speeds(written)[:2] == [("3", 0.399), ("3", 0.397)]
    assert speeds(written)[-1:] == [("3", 0.32)]


def test_a_train_at_the_shunting_speed_is_put_in_shunting() -> None:
    bus, app, clock, written = underway("single", "up_w.A-to-B")
    turns(bus, "single", 30)
    runs(bus, app, clock, 4.0)
    assert speeds(written)[-1:] == [("3", 0.12)]
    assert not shunts(bus)
    written.clear()

    turns(bus, "single", 80, shunting=True)
    runs(bus, app, clock, 1.0)

    assert shunts(bus)
    assert speeds(written) == []


@pytest.mark.parametrize("shunting", [None, False])
def test_a_frame_without_shunting_takes_the_train_out_at_the_speed_it_has(
    shunting: bool | None,
) -> None:
    bus, app, clock, written = shunting_at_30()

    turns(bus, "single", 30, shunting=shunting)
    runs(bus, app, clock, 1.0)
    assert not shunts(bus)
    assert speeds(written) == []

    turns(bus, "single", 80, shunting=shunting)
    runs(bus, app, clock, 0.1)
    assert speeds(written) == [("3", 0.122), ("3", 0.126)]


def test_a_release_ends_shunting_and_a_take_starts_with_it_off() -> None:
    """In `automatic`, released on its move: the train keeps its speed and
    `layout` drives it on."""
    bus, app, clock, written = shunting_at_30(AUTOMATIC)

    gives(bus, "single")
    assert not shunts(bus)
    runs(bus, app, clock, 1.0)
    assert speeds(written) == []

    takes(bus, "single")
    assert not shunts(bus)


def test_a_refused_reversal_still_takes_the_train_out_of_shunting() -> None:
    """The lever is refused (ADR-0084), and the frame states no shunting."""
    bus, _app, _clock, written = shunting_at_30()

    turns(bus, "single", -20)

    assert speeds(written) == [("3", 0.0)]
    assert not shunts(bus)


def test_a_dropped_frame_changes_no_shunting() -> None:
    """One from another throttle, and one whose `shunting` is no boolean."""
    bus, app, clock, written = shunting_at_30()

    turns(bus, "single", 0, throttle="t-2", shunting=False)
    bus.publish(
        THROTTLE_WANTED,
        {"train": "single", "speed": 0, "throttle": THROTTLE, "shunting": 0},
    )
    bus.drain()
    runs(bus, app, clock, 1.0)

    assert shunts(bus)
    assert speeds(written) == []
