"""Which throttle holds each train, and what taking and releasing one is worth
on the rails (ADR-0079).

At most one throttle holds a train: `take_wanted` names the throttle by the id
its page minted, a second take is dropped, and `throttle: null` releases the
train whoever holds it. A throttle holds one train (ADR-0089): its take of
another releases the first as `null` would. `state/taken` says who holds which.

The two edges are not symmetric, and that is the design. **Taking** a train
writes nothing: it keeps whatever speed it had, and a person's first movement
of the lever changes it. **Releasing** it writes what the driving mode makes
of it: in `manual`, `0.0`; in `automatic` with a move outstanding, nothing,
the train keeping the speed the person left until its move ends (ADR-0081),
unless it stands, when it is given its speed limit (ADR-0083); in
`automatic` with no move outstanding, `0.0`. A throttle not heard for 5 s is
released the same way.

A speed is reached under momentum (rails49/.github#90), so a test reads it
after its steps (`runs`): 0.1 s for each km/h up.
"""

from collections.abc import Callable
from itertools import pairwise

import pytest
from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import AUTOMATIC, MANUAL

from tc49.layout import LayoutInterface
from tc49.layout.interface import THROTTLE_SILENCE_S
from tc49.lib.roster import Colour, Coupled, Roster, Train
from tests.layout.railroad import (
    DEVICE_TRACK,
    NEVER_SILENT_S,
    POWER_WANTED,
    TAKE_WANTED,
    TAKEN,
    WANTED_TRACTION,
    align,
    alive,
    arrives,
    build,
    commanded,
    drains,
    elapse,
    energised,
    faces,
    gives,
    heard,
    loco,
    move,
    reads,
    runs,
    settle,
    speeds,
    stand,
    switches,
    takes,
    turns,
    wired,
)


def held_by(said: list[tuple[str, Payload]]) -> list[dict[str, str]]:
    """Every value `state/taken` carried, as the maps they carry: the stamp is
    the row's shape rather than the news."""
    return [
        {
            str(train): str(throttle)
            for train, throttle in dict(payload["taken"]).items()
        }
        for _topic, payload in said
    ]


FIRST_STEP = 0.002
"""What the first step of a start writes: 0.5 km/h over the 250 km/h assumed
at full."""


def held_to_its_arrival(written: list[tuple[str, Payload]], steps: int = 4) -> None:
    """From the 20 km/h it was released at, below the 30 km/h stopping speed
    of `dn_e`, whose far signal shows `stop`, the train goes up toward that
    speed from the entry sensor of `dn_e` (#1919), 1 km/h a step after a
    first half one: 20.5, 21.5, 22.5 and 23.5 km/h. The far sensor's
    `occupied`, read in the turn of the entry report, has stood `steps`
    steps on, and the arrival writes `0.0`. `steps` is 4 where three steps
    on the run clock sum short of `CONFIRM_TIME_S` in the layout's
    unrounded comparison of run-clock readings, and 3 where they reach
    it."""
    rising = [("3", speed) for speed in (0.082, 0.086, 0.09, 0.094)]
    assert speeds(written) == [*rising[:steps], ("3", 0.0)]


def live(
    driving: str = AUTOMATIC, reread: Callable[[], Roster | None] | None = None
) -> tuple[InProcessBus, LayoutInterface, Clock]:
    """The app with no sensor and no throttle going silent, however long a
    speed takes to reach."""
    return wired(
        driving=driving,
        reread=reread,
        sensor_silence_s=NEVER_SILENT_S,
        throttle_silence_s=NEVER_SILENT_S,
    )


def granted(bus: InProcessBus, train: str) -> None:
    """The move into `dn_e`. No end shows anything but `stop`, so the train's
    limit is 30 km/h, the stopping speed of a block that gives none, in the
    block it starts in (#1659). A train released running keeps a person's
    speed below that. The head coming into `dn_e` starts its far stop: a
    train at or below the stopping speed of `dn_e` is held to it, and one
    above slows from the speed it has toward creep speed (#1885, #1919)."""
    align(bus, "crossover", "to_dn")
    move(bus, train, "crossover", "to_dn", "dn_e", last=True)


def test_a_take_publishes_the_map_with_the_train_and_its_throttle() -> None:
    bus, _app = build()
    said = heard(bus, TAKEN)
    takes(bus, "single")

    assert held_by(said) == [{}, {"single": "t-1"}]


def test_a_second_take_by_another_throttle_is_dropped() -> None:
    """The second person asks the first: the last take does not win, and the
    second throttle's lever drives nothing (ADR-0079, decision 5)."""
    bus, _app = build()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    takes(bus, "single")
    said = heard(bus, TAKEN)
    written = commanded(bus)
    granted(bus, "single")
    takes(bus, "single", throttle="t-2")
    turns(bus, "single", 150, throttle="t-2")

    assert held_by(said) == [{"single": "t-1"}]
    assert speeds(written) == []


def test_a_take_by_the_throttle_already_holding_it_says_nothing() -> None:
    bus, _app = build()
    takes(bus, "single")
    said = heard(bus, TAKEN)
    takes(bus, "single")

    assert held_by(said) == [{"single": "t-1"}]


def test_a_take_of_a_second_train_releases_the_first() -> None:
    """A throttle holds one train (ADR-0089): taking another lets go of the
    first as `null` would, here in `manual`, so it stops once `state/taken`
    no longer lists it, and then takes the second as any take is."""
    bus, _app = build(driving=MANUAL)
    energised(bus)
    stand(bus, "single", "up_w")
    takes(bus, "single")
    turns(bus, "single", 125)
    said: list[object] = []
    bus.subscribe(TAKEN, lambda _t, payload: said.extend(held_by([(_t, payload)])))
    bus.subscribe(
        WANTED_TRACTION + "/#",
        lambda _t, payload: said.extend(speeds([(_t, payload)])),
    )
    bus.drain()
    said.clear()
    takes(bus, "lit")

    assert said == [{}, ("3", 0.0), {"lit": "t-1"}]


def test_a_second_take_from_a_running_train_changes_its_speed_only_in_its_far_stop() -> (
    None
):
    """The first train is released as a release is: running mid-move, nothing
    is written until the entry sensor starts its far stop, which holds it to
    the stopping speed, and its arrival stops it (ADR-0081, decision 6)."""
    bus, app, clock = live()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    takes(bus, "single")
    written = commanded(bus)
    granted(bus, "single")
    turns(bus, "single", 20)
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1:] == [("3", 0.08)]
    written.clear()
    said = heard(bus, TAKEN)
    takes(bus, "lit")
    runs(bus, app, clock, 1.0)
    assert held_by(said) == [{"single": "t-1"}, {}, {"lit": "t-1"}]
    assert speeds(written) == []

    reads(bus, "dn_e.A", "occupied")
    reads(bus, "dn_e.B", "occupied")
    arrives(bus, app, clock, 2.5)

    held_to_its_arrival(written)


def test_a_second_take_of_a_train_another_throttle_holds_keeps_the_first() -> None:
    """The take is dropped as any take of a train another throttle holds is,
    and nothing is released."""
    bus, _app = build(driving=MANUAL)
    energised(bus)
    stand(bus, "single", "up_w")
    takes(bus, "single")
    takes(bus, "lit", throttle="t-2")
    said = heard(bus, TAKEN)
    written = commanded(bus)
    takes(bus, "lit")

    assert held_by(said) == [{"single": "t-1", "lit": "t-2"}]
    assert speeds(written) == []


def test_silence_after_a_second_take_releases_the_second_train_only() -> None:
    """The first train, taken since by another throttle, stays with it."""
    bus, app, clock = wired(driving=MANUAL)
    energised(bus)
    stand(bus, "single", "up_w")
    takes(bus, "single")
    takes(bus, "lit")
    takes(bus, "single", throttle="t-2")
    said = heard(bus, TAKEN)
    written = commanded(bus)
    bus.drain()
    written.clear()
    elapse(clock, 3.0)
    alive(bus, "t-2")
    settle(bus, app, clock, after=2.0)

    assert held_by(said) == [
        {"lit": "t-1", "single": "t-2"},
        {"single": "t-2"},
    ]
    assert speeds(written) == [("5", 0.0), ("6", 0.0)]


def test_a_take_that_cannot_be_read_is_dropped() -> None:
    """A missing `throttle` is not a release, and an empty id names no
    throttle: both leave the train where it was."""
    bus, _app = build()
    takes(bus, "single")
    said = heard(bus, TAKEN)
    for payload in ({}, {"train": "single"}, {"train": "single", "throttle": ""}):
        bus.publish(TAKE_WANTED, payload)
        bus.drain()

    assert held_by(said) == [{"single": "t-1"}]


def test_taking_a_running_train_writes_nothing() -> None:
    """It keeps the speed it had: writing zero here would stop a running train
    the instant somebody selected it, which is not what selecting it means."""
    bus, app, clock = live()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    written = commanded(bus)
    granted(bus, "single")
    runs(bus, app, clock, 15.0)
    assert speeds(written)[-1:] == [("3", 0.12)]
    written.clear()

    takes(bus, "single")
    runs(bus, app, clock, 1.0)

    assert speeds(written) == []


def test_a_train_taken_mid_transit_is_still_stopped_on_arrival() -> None:
    """The move ending writes `0.0` whoever drives it."""
    bus, app, clock = live()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    written = commanded(bus)
    granted(bus, "single")
    runs(bus, app, clock, 15.0)
    assert speeds(written)[-1:] == [("3", 0.12)]
    takes(bus, "single")
    turns(bus, "single", 75)
    runs(bus, app, clock, 5.0)
    assert speeds(written)[-1:] == [("3", 0.3)]
    written.clear()

    reads(bus, "dn_e.A", "occupied")
    reads(bus, "dn_e.B", "occupied")
    runs(bus, app, clock, 2.0)

    assert speeds(written) == [("3", 0.0)]


def test_a_train_released_while_it_stands_for_its_far_sensor_is_given_no_speed() -> (
    None
):
    """Stopped by its far sensor's first `occupied` report while a throttle
    held it, it is this app's from the release and stands on: it is given
    its speed limit when the sensor has read `clear` for the clear hold
    (rails49/.github#88). It starts from standstill in `dn_e`, whose far
    signal shows `stop`, so it is held to the stopping speed, 30 km/h. It
    rises 1 km/h a step to 30, then slows at one rate toward creep speed at
    the creep point: 0.083 km/h a step after the first, which is half."""
    bus, app, clock = live()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    takes(bus, "single")
    written = commanded(bus)
    granted(bus, "single")
    turns(bus, "single", 10)
    runs(bus, app, clock, 2.0)
    reads(bus, "dn_e.A", "occupied")
    reads(bus, "dn_e.B", "occupied")
    runs(bus, app, clock, 0.2)
    assert speeds(written)[-2:] == [("3", 0.04), ("3", 0.0)]
    written.clear()
    clock.now = 0.0

    gives(bus, "single")
    reads(bus, "dn_e.B", "clear")
    settle(bus, app, clock, after=0.95)
    assert speeds(written) == []

    settle(bus, app, clock, after=0.05)
    assert speeds(written) == [("3", FIRST_STEP)]
    runs(bus, app, clock, 15.0)
    said = [speed for _addr, speed in speeds(written)]
    top = said.index(0.12)
    assert said[: top + 1] == pytest.approx(
        [0.002 + 0.004 * n for n in range(30)] + [0.12]
    )
    slowing = [before - after for before, after in pairwise(said[top:])]
    assert slowing == pytest.approx(
        [0.000166] + [0.000332] * (len(slowing) - 1), abs=2e-6
    )


def test_a_held_trains_move_acted_on_while_the_far_count_runs_stops_it_at_once() -> (
    None
):
    """The far sensor's `occupied` count already runs when the move of a
    train a person is running is acted on: it is written `0.0` in that turn,
    with no step after it, and it stands until its throttle sends `0`, as on
    a first report."""
    bus, app, clock = live()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    takes(bus, "single")
    written = commanded(bus)
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)
    reads(bus, "dn_e.B", "occupied")
    assert speeds(written)[-1:] == [("3", 0.4)]
    written.clear()

    granted(bus, "single")
    assert speeds(written) == [("3", 0.0)]
    alive(bus)
    runs(bus, app, clock, 2.5)
    assert speeds(written) == [("3", 0.0)]
    written.clear()

    for speed in (100, 0, 100):
        turns(bus, "single", speed)
    assert speeds(written) == [("3", 0.0), ("3", FIRST_STEP)]
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1:] == [("3", 0.4)]


def test_a_release_publishes_the_map_without_the_train() -> None:
    bus, _app = build()
    takes(bus, "single")
    said = heard(bus, TAKEN)
    gives(bus, "single")

    assert held_by(said) == [{"single": "t-1"}, {}]


def test_releasing_a_train_no_throttle_holds_changes_nothing() -> None:
    bus, _app = build()
    energised(bus)
    stand(bus, "single", "up_w")
    said = heard(bus, TAKEN)
    written = commanded(bus)
    gives(bus, "single")

    assert held_by(said) == [{}]
    assert speeds(written) == []


def test_a_train_released_standing_mid_move_gets_its_limit() -> None:
    """Taken before its grant and never moved by the lever, the train stands
    with its route held. A release hands the move back to `layout`, which
    gives it its speed limit (ADR-0083)."""
    bus, app, clock = live()
    energised(bus)
    stand(bus, "topped", "up_w")
    faces(bus, topped="up_w.A-to-B")
    takes(bus, "topped")
    written = commanded(bus)
    granted(bus, "topped")
    assert speeds(written) == []

    gives(bus, "topped")
    assert speeds(written) == [("8", FIRST_STEP), ("4", -FIRST_STEP)]

    runs(bus, app, clock, 15.0)
    assert speeds(written)[-2:] == [("8", 0.12), ("4", -0.12)]


def test_a_train_released_standing_under_its_brake_gets_its_limit() -> None:
    """Its lever was raised to 10 km/h with the brake held, which moved
    nothing: it is taken up as any standing train is (ADR-0083, #1913)."""
    bus, app, clock = live()
    energised(bus)
    stand(bus, "topped", "up_w")
    faces(bus, topped="up_w.A-to-B")
    takes(bus, "topped")
    written = commanded(bus)
    granted(bus, "topped")
    turns(bus, "topped", 10, braking=True)

    gives(bus, "topped")
    runs(bus, app, clock, 15.0)

    assert speeds(written)[-2:] == [("8", 0.12), ("4", -0.12)]


def released_running(
    silent: bool = False,
) -> tuple[InProcessBus, LayoutInterface, Clock, list[tuple[str, Payload]]]:
    """In `automatic`, `single` taken, granted, driven at 20 km/h mid-move and
    released — by `take_wanted` with `null`, or by its throttle going silent —
    and every traction write from the release on. The throttle says it is
    there once a second while the train gathers speed."""
    bus, app, clock = wired(sensor_silence_s=NEVER_SILENT_S)
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    takes(bus, "single")
    written = commanded(bus)
    granted(bus, "single")
    turns(bus, "single", 20)
    for _second in range(10):
        runs(bus, app, clock, 1.0)
        alive(bus)
    assert speeds(written)[-1:] == [("3", 0.08)]
    written.clear()
    said = heard(bus, TAKEN)
    if silent:
        settle(bus, app, clock, after=THROTTLE_SILENCE_S + 0.1)
    else:
        gives(bus, "single")
    assert held_by(said) == [{"single": "t-1"}, {}]
    return bus, app, clock, written


def test_a_train_released_running_in_automatic_changes_speed_only_in_its_far_stop() -> (
    None
):
    """A train a person was running slowly does not lurch to its speed
    limit: nothing is written until the entry sensor starts its far stop,
    which holds it to the stopping speed, and the arrival stops it
    (ADR-0081, decision 6)."""
    bus, app, clock, written = released_running()
    runs(bus, app, clock, 1.0)
    assert speeds(written) == []

    reads(bus, "dn_e.A", "occupied")
    reads(bus, "dn_e.B", "occupied")
    arrives(bus, app, clock, 2.5)

    held_to_its_arrival(written)


def test_a_train_released_running_by_silence_changes_speed_only_in_its_far_stop() -> (
    None
):
    """Three steps on the run clock reach the confirm time here."""
    bus, app, clock, written = released_running(silent=True)
    runs(bus, app, clock, 1.0)
    assert speeds(written) == []

    reads(bus, "dn_e.A", "occupied")
    reads(bus, "dn_e.B", "occupied")
    arrives(bus, app, clock, 2.5)

    held_to_its_arrival(written, steps=3)


@pytest.mark.parametrize("way", [1, -1])
def test_a_release_in_automatic_ends_the_brake(way: int) -> None:
    """`single` runs at 20 km/h the way its move takes it, or the other, and
    is released with its throttle's brake held: it goes back up to the speed
    the person left (#1913)."""
    bus, app, clock = live()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    takes(bus, "single")
    written = commanded(bus)
    granted(bus, "single")
    turns(bus, "single", 20 * way)
    runs(bus, app, clock, 3.0)
    turns(bus, "single", 20 * way, braking=True)
    runs(bus, app, clock, 0.5)
    assert speeds(written)[-1:] == [("3", 0.047 * way)]

    gives(bus, "single")
    runs(bus, app, clock, 2.0)

    assert speeds(written)[-1:] == [("3", 0.08 * way)]


def test_a_cut_after_a_release_resumes_at_the_limit() -> None:
    """The cut zeroed the wheels and the speed the person left is gone with
    it, so the `on` gives the train its speed limit, as it gives any
    train this app drives (ADR-0078, decision 6)."""
    bus, app, clock, written = released_running()
    bus.publish(POWER_WANTED, {"power": "off"})
    bus.drain()
    bus.publish(POWER_WANTED, {"power": "on"})
    bus.drain()

    assert speeds(written) == [("3", 0.0), ("3", FIRST_STEP)]
    runs(bus, app, clock, 15.0)
    assert speeds(written)[-1:] == [("3", 0.12)]


def test_a_switch_to_manual_after_a_release_still_stops_it_on_arrival() -> None:
    """The crossing went back to `layout` at the release, so a switch to
    `manual` lets the train finish its move and the arrival writes `0.0`."""
    bus, app, clock, written = released_running()
    switches(bus, MANUAL)
    reads(bus, "dn_e.A", "occupied")
    reads(bus, "dn_e.B", "occupied")
    arrives(bus, app, clock, 2.5)

    held_to_its_arrival(written)


def test_a_release_in_automatic_while_draining_keeps_its_speed() -> None:
    """A drain keeps the supply on, so the train runs on to its sensor at the
    person's speed and the drain ends after it."""
    bus, app, clock = live()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    takes(bus, "single")
    written = commanded(bus)
    granted(bus, "single")
    turns(bus, "single", 20)
    runs(bus, app, clock, 10.0)
    assert speeds(written)[-1:] == [("3", 0.08)]
    written.clear()
    drains(bus)
    gives(bus, "single")
    runs(bus, app, clock, 1.0)

    assert speeds(written) == []


def test_a_train_released_in_automatic_is_stopped_on_arrival() -> None:
    """Released standing, the train is given its limit, 30 km/h, and comes
    into `dn_e` at it, the stopping speed of `dn_e`. It slows at one rate
    to creep speed at the creep point, 920 mm in: (52.083² − 17.361²) ÷
    (2 × 920) = 1.311 mm/s², 0.755 km/h per second, 0.0755 km/h a step
    after a first half one, until the arrival writes `0.0`. Four steps come
    before it, as three steps on the run clock sum short of `CONFIRM_TIME_S`
    (`held_to_its_arrival`)."""
    bus, app, clock = live()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    takes(bus, "single")
    written = commanded(bus)
    granted(bus, "single")
    gives(bus, "single")
    runs(bus, app, clock, 15.0)
    assert speeds(written)[-1:] == [("3", 0.12)]
    written.clear()

    reads(bus, "dn_e.A", "occupied")
    reads(bus, "dn_e.B", "occupied")
    arrives(bus, app, clock, 3.5)

    assert speeds(written) == [
        ("3", 0.119849),
        ("3", 0.119547),
        ("3", 0.119245),
        ("3", 0.118943),
        ("3", 0.0),
    ]


def test_a_release_in_automatic_with_no_move_outstanding_writes_zero() -> None:
    """A train released does not keep the speed a person left on it, and there
    is no grant here to imply another one."""
    bus, _app = build()
    energised(bus)
    stand(bus, "topped", "up_w")
    takes(bus, "topped")
    written = commanded(bus)
    gives(bus, "topped")

    assert speeds(written) == [("8", 0.0), ("4", 0.0)]


def test_a_release_in_manual_mid_transit_writes_zero() -> None:
    """Released, a train stops in `manual`: nobody drives it, so it stands
    until a throttle takes it (ADR-0079, decision 6). Nothing is written at its
    arrival either, the train having been told to stand already."""
    bus, app, clock = live(MANUAL)
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    takes(bus, "single")
    written = commanded(bus)
    granted(bus, "single")
    turns(bus, "single", 125)
    runs(bus, app, clock, 12.5)
    assert speeds(written)[-1:] == [("3", 0.5)]
    written.clear()
    gives(bus, "single")

    reads(bus, "dn_e.A", "occupied")
    settle(bus, app, clock)

    assert speeds(written) == [("3", 0.0)]


def test_a_release_over_dead_rails_writes_zero() -> None:
    """A grant cannot be acted on over dead track at all, so it implies
    nothing: a desired speed left standing on a row is a train that would start
    the moment the power came back (ADR-0041)."""
    bus, _app = build()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    takes(bus, "single")
    granted(bus, "single")
    bus.publish(DEVICE_TRACK, {"power": "off"})
    bus.drain()
    written = commanded(bus)
    gives(bus, "single")

    assert speeds(written)[-1:] == [("3", 0.0)]


def test_a_release_of_a_train_with_no_addressed_car_writes_nothing() -> None:
    bus, _app = build()
    energised(bus)
    stand(bus, "freight_1", "up_w")
    takes(bus, "freight_1")
    written = commanded(bus)
    gives(bus, "freight_1")

    assert speeds(written) == []


def test_a_throttle_silent_for_five_seconds_is_released() -> None:
    """A phone gone to sleep does not leave its train running at its last
    speed: the train is released as `take_wanted` with `null` would release
    it, here in `manual`, so it stops."""
    bus, app, clock = wired(driving=MANUAL)
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    takes(bus, "single")
    granted(bus, "single")
    turns(bus, "single", 125)
    said = heard(bus, TAKEN)
    written = commanded(bus)

    settle(bus, app, clock, after=4.9)
    assert held_by(said) == [{"single": "t-1"}]

    settle(bus, app, clock, after=0.1)

    assert held_by(said) == [{"single": "t-1"}, {}]
    assert speeds(written)[-1:] == [("3", 0.0)]


def test_the_silence_a_throttle_is_allowed_is_the_apps_to_be_told() -> None:
    """An installation whose phones sleep sooner, or later, sets how long
    `layout` waits (docs/DEPLOY.md): the train is held to the last tenth of a
    second of it and released on it."""
    bus, app, clock = wired(driving=MANUAL, throttle_silence_s=2.0)
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    takes(bus, "single")
    granted(bus, "single")
    turns(bus, "single", 125)
    said = heard(bus, TAKEN)

    settle(bus, app, clock, after=1.9)
    assert held_by(said) == [{"single": "t-1"}]

    settle(bus, app, clock, after=0.1)

    assert held_by(said) == [{"single": "t-1"}, {}]


def test_a_throttle_that_keeps_saying_it_is_there_keeps_its_train() -> None:
    bus, app, clock = wired()
    takes(bus, "single")
    said = heard(bus, TAKEN)
    for _second in range(10):
        elapse(clock, 1.0)
        alive(bus)
        app.settle()
        bus.drain()

    assert held_by(said) == [{"single": "t-1"}]


def test_another_throttle_saying_it_is_there_keeps_nothing() -> None:
    """The id names the throttle, so one throttle's word does not hold another
    throttle's trains."""
    bus, app, clock = wired()
    takes(bus, "single")
    said = heard(bus, TAKEN)
    for _second in range(5):
        elapse(clock, 1.0)
        alive(bus, "t-2")
    settle(bus, app, clock, after=0.0)

    assert held_by(said) == [{"single": "t-1"}, {}]


def test_silence_releases_every_train_of_that_throttle_and_no_other() -> None:
    bus, app, clock = wired()
    takes(bus, "single")
    takes(bus, "topped", throttle="t-2")
    said = heard(bus, TAKEN)
    elapse(clock, 3.0)
    alive(bus, "t-2")
    settle(bus, app, clock, after=2.0)

    assert held_by(said) == [
        {"single": "t-1", "topped": "t-2"},
        {"topped": "t-2"},
    ]


def test_a_take_of_a_train_made_since_the_build_drives_its_car() -> None:
    """A train made in the stock view after the last build is on the store's
    roster and nowhere else; its placement reads the roster again, so the
    take finds the train and the lever reaches the car's address (ADR-0092,
    decision 2)."""
    asked: list[None] = []

    def reread() -> Roster | None:
        asked.append(None)
        return Roster(
            "bench", {"railcar": Train((Coupled(loco("7")),), colour=Colour.ORANGE)}
        )

    bus, app, clock = live(MANUAL, reread)
    energised(bus)
    stand(bus, "railcar", "up_w")
    faces(bus, railcar="up_w.A-to-B")
    written = commanded(bus)
    takes(bus, "railcar")
    turns(bus, "railcar", 100)
    runs(bus, app, clock, 10.0)

    assert speeds(written)[-1:] == [("7", 0.4)]
    assert len(asked) == 1


def test_a_take_of_a_train_it_has_reads_no_roster() -> None:
    """Only a train the interface lacks costs a store read: one it was built
    with keeps its entry until the next build (ADR-0071)."""
    asked: list[None] = []

    def reread() -> Roster | None:
        asked.append(None)
        return Roster(
            "bench", {"single": Train((Coupled(loco("9")),), colour=Colour.ORANGE)}
        )

    bus, app, clock = live(MANUAL, reread)
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    written = commanded(bus)
    takes(bus, "single")
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)

    assert speeds(written)[-1:] == [("3", 0.4)]
    assert {addr for addr, _speed in speeds(written)} == {"3"}
    assert asked == []


def test_a_train_read_again_keeps_the_entry_of_one_it_has() -> None:
    """The answer adds the trains the interface lacks and nothing else: a
    train it has, changed in the store since, drives as it was built."""
    store = Roster(
        "bench",
        {
            "single": Train((Coupled(loco("9")),), colour=Colour.ORANGE),
            "railcar": Train((Coupled(loco("7")),), colour=Colour.ORANGE),
        },
    )
    bus, app, clock = live(MANUAL, lambda: store)
    energised(bus)
    stand(bus, "railcar", "up_w")
    stand(bus, "single", "up_e")
    faces(bus, railcar="up_w.A-to-B", single="up_e.A-to-B")
    takes(bus, "railcar", throttle="t-2")
    written = commanded(bus)
    takes(bus, "single")
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)

    assert speeds(written)[-1:] == [("3", 0.4)]
    assert {addr for addr, _speed in speeds(written)} == {"3"}


def test_a_store_that_does_not_answer_applies_the_take_as_before() -> None:
    """None is a store that did not answer: the roster stays as it was, the
    take is held all the same, and the lever has no wheels to turn."""
    bus, _app, _clock = wired(driving=MANUAL, reread=lambda: None)
    energised(bus)
    stand(bus, "railcar", "up_w")
    faces(bus, railcar="up_w.A-to-B")
    said = heard(bus, TAKEN)
    written = commanded(bus)
    takes(bus, "railcar")
    turns(bus, "railcar", 100)

    assert held_by(said)[-1] == {"railcar": "t-1"}
    assert speeds(written) == []
