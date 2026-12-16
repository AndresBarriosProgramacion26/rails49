"""The layout interface under the assembly, driven by gestures and hardware.

`test_gestures_and_readings.py` runs the simulator as the layout binding, and
the simulator's trains carry no addresses, so nothing generated drives
`layout`, which writes the traction, point and signal rows and whose bugs stop
a train on the steel (#1041). This is the same kind of state machine over
`LayoutInterface`, the scheduler and the dispatcher on one bus,
with the bench railroad and roster of `tests/layout/railroad.py` (#1053). The
test plays the hardware: no translator runs, and the device rows are the ones
it publishes — a detector's reading, a point's position, the supply and a
link — whatever was asked for, including readings no train caused.

Each step is one publish and a drain, or time passing and what it brings
due. After every message the invariants over what the bus shows hold
(`tests/invariants.py`, ADR-0096), and no handler raises.
"""

import unittest
from copy import deepcopy
from typing import cast

import pytest
from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import AUTOMATIC, MANUAL
from hypothesis import note, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, precondition, rule

from tc49.bench.runner import DEFAULT_K, NONCE
from tc49.dispatcher import Dispatcher, Incremental
from tc49.layout import LayoutInterface
from tc49.layout.interface import THROTTLE_SILENCE_S
from tc49.lib.layout import Layout
from tc49.lib.settings import CLEAR_HOLD_S, CONFIRM_TIME_S
from tc49.scheduler import Scheduler
from tests.invariants import checked
from tests.layout.railroad import (
    ALLOCATION,
    ASPECTS,
    DEVICE_LINK,
    DEVICE_TRACK,
    DRIVING_WANTED,
    POINTS,
    POWER_WANTED,
    SENSOR,
    SETTINGS_WANTED,
    SPEEDS,
    TAKE_WANTED,
    THROTTLE_ALIVE,
    THROTTLE_WANTED,
    WANTED_POINT,
    WANTED_TRACTION,
    document,
    elapse,
    heard,
    report,
    runs,
    settle,
    stock,
)

DEVICE_POINT = "tc49/layout/state/device/point"
ARRIVAL_WANTED = "tc49/dispatch/arrival_wanted"
MOVE_GRANTED = "tc49/dispatch/move_granted"

NEVER_SILENT_S = 1e9
"""Longer than any run here: nothing repeats a report, so a shorter silence would
take every block out of use as `time_passes` runs."""

NEVER_LATE_S = 1e9
"""Longer than any run here: `time_passes` adds up past the arrival allowance,
and a move standing on a rule that never reports its arrival would be stopped
and listed overdue (#1190)."""

UNMINTED = "nobody-minted-this"
"""A request id no scheduler minted: a stale or forged gesture's."""

THROTTLES = ("t-1", "t-2")
"""Two throttle pages, so a take can find a train another throttle holds."""

LINKS = ("dccex", "detectors")
"""Two participants, so one's `up` cannot stand for the other's `down`."""

ADDRS = sorted({point["addr"] for way in POINTS.values() for point in way})
"""The bench railroad's addressed points, `12` and `13`."""


REPORTED = "12"
"""The point whose address is reported, on both ways over the crossover: a
move over it waits for its `device/point`, and a wrong one stops the train
(ADR-0097)."""


def railroad() -> Layout:
    """The bench railroad with `REPORTED` reported."""
    drawn = deepcopy(document())
    for way in drawn["connections"]["crossover"]["points"].values():
        for entry in way:
            if entry["addr"] == REPORTED:
                entry["reported"] = True
    return Layout.from_document(drawn)


def assembled(point_gap: float = 0.0) -> tuple[InProcessBus, LayoutInterface, Clock]:
    """The bench railroad with every app but a translator on one bus, come
    up and checked."""
    layout, roster = railroad(), stock()
    clock = Clock()
    bus = InProcessBus(clock)
    # No point gap by default (#1127): nothing here advances the clock for a
    # point.
    app = LayoutInterface(
        bus,
        layout,
        roster,
        clock,
        point_gap=point_gap,
        sensor_silence_s=NEVER_SILENT_S,
        arrival_allowance_s=NEVER_LATE_S,
    )
    Scheduler(bus, layout, {}, nonce=NONCE)
    Dispatcher(bus, layout, roster, {}, Incremental(layout, DEFAULT_K))
    bus.drain()
    checked(bus, layout, roster, Incremental)
    # Every sensor heard, or each block is out of use and nothing is granted
    # (#1152). A sensor goes unknown again by the `reading` rule, not by the
    # clock, so the rest of a run has a railroad that runs.
    report(bus)
    settle(bus, app, clock)
    return bus, app, clock


def test_on_ending_a_drain_over_a_dead_link() -> None:
    """A drain ended by `on` over a dead link is not a cut: a link goes
    `down` during a drain with a train moving, a person presses `on`, and
    power reads the fold, `off` for the dead link, while `layout` writes
    `wanted/track: on`. Found by the state machine below.
    """
    bus, _app, _clock = assembled()

    def press(topic: str, payload: Payload) -> None:
        bus.publish(topic, payload)
        bus.drain()

    press(DRIVING_WANTED, {"driving": AUTOMATIC})
    press("tc49/dispatch/placement_wanted", {"train": "single", "block": "up_w"})
    press(POWER_WANTED, {"power": "on"})
    press(DEVICE_TRACK, {"power": "on"})
    press("tc49/schedule/request_wanted", {"train": "single", "dest": ["up_e.A"]})
    press(POWER_WANTED, {"power": "draining"})
    press(f"{DEVICE_LINK}/dccex", {"id": "dccex", "link": "down"})
    press(POWER_WANTED, {"power": "on"})


def started(bus: InProcessBus) -> None:
    """`single` in dn_e on a live railroad in `automatic`, running its move
    to up_w."""
    press(bus, DRIVING_WANTED, {"driving": AUTOMATIC})
    press(bus, "tc49/dispatch/placement_wanted", {"train": "single", "block": "dn_e"})
    press(bus, POWER_WANTED, {"power": "on"})
    press(bus, DEVICE_TRACK, {"power": "on"})
    press(bus, "tc49/schedule/request_wanted", {"train": "single", "dest": ["up_w.B"]})


def press(bus: InProcessBus, topic: str, payload: Payload) -> None:
    bus.publish(topic, payload)
    bus.drain()


def aspect(bus: InProcessBus, end: str) -> str:
    return str(bus.last_values[ASPECTS]["aspects"][end])


def reported(bus: InProcessBus) -> None:
    """`REPORTED` reports the position `layout` last wrote it."""
    wanted = bus.last_values[f"{WANTED_POINT}/{REPORTED}"]["position"]
    press(bus, f"{DEVICE_POINT}/{REPORTED}", {"addr": REPORTED, "position": wanted})


def test_a_proceed_waits_for_its_reported_point() -> None:
    """`single`'s move to up_w is over reported point 12: dn_e.A shows `stop`
    and nothing is granted until 12 reports `thrown` (#1419)."""
    bus, _app, _clock = assembled()
    granted = heard(bus, MOVE_GRANTED)
    started(bus)
    assert aspect(bus, "dn_e.A") == "stop"
    assert granted == []

    reported(bus)

    assert aspect(bus, "dn_e.A") == "caution"
    assert [payload["into"] for _topic, payload in granted] == ["up_w"]


def test_a_proceed_waits_a_point_gap_after_its_points() -> None:
    """With a point gap of half a second, the points of `single`'s move to
    up_w are written one gap apart, and dn_e.A shows `stop` until the last
    has had its gap (#1419)."""
    bus, app, clock = assembled(point_gap=0.5)
    started(bus)
    reported(bus)
    settle(bus, app, clock, 0.5)
    assert aspect(bus, "dn_e.A") == "stop"

    settle(bus, app, clock, 0.5)

    assert aspect(bus, "dn_e.A") == "caution"


def crosses(
    bus: InProcessBus,
    app: LayoutInterface,
    clock: Clock,
    near: str,
    far: str,
    left: str,
) -> None:
    """A one-car train runs in at `near` and stops at `far`, clearing `left`,
    the sensor it stood on, on the way: each reading settled before the
    next."""
    for end, level in [
        (near, "occupied"),
        (left, "clear"),
        (near, "clear"),
        (far, "occupied"),
    ]:
        press(bus, SENSOR, {"addr": end, "occupancy": level})
        settle(bus, app, clock)


def test_two_trains_run_over_both_ways_at_a_point_gap() -> None:
    """At a point gap of half a second, `single` runs from dn_e to up_w and
    back, and then `freight_1` from up_e to up_w, which throws point 12 back.
    Each exit shows `stop` until the points of the transit past it have had
    their gap and 12 has reported, and every invariant holds throughout
    (#1425)."""
    bus, app, clock = assembled(point_gap=0.5)
    granted = heard(bus, MOVE_GRANTED)
    press(bus, DRIVING_WANTED, {"driving": AUTOMATIC})
    press(bus, "tc49/dispatch/placement_wanted", {"train": "single", "block": "dn_e"})
    press(
        bus, "tc49/dispatch/placement_wanted", {"train": "freight_1", "block": "up_e"}
    )
    press(bus, POWER_WANTED, {"power": "on"})
    press(bus, DEVICE_TRACK, {"power": "on"})
    for end in ("dn_e.A", "up_e.A"):
        press(bus, SENSOR, {"addr": end, "occupancy": "occupied"})
    settle(bus, app, clock)

    # Points 12 and 13 thrown, one gap apart, and 12 reports last.
    press(bus, "tc49/schedule/request_wanted", {"train": "single", "dest": ["up_w.B"]})
    settle(bus, app, clock, 0.5)
    settle(bus, app, clock, 0.5)
    assert aspect(bus, "dn_e.A") == "stop"
    reported(bus)
    assert aspect(bus, "dn_e.A") == "caution"
    crosses(bus, app, clock, "up_w.B", "up_w.A", "dn_e.A")

    # The same transit back: its points still lie as asked.
    press(bus, "tc49/schedule/request_wanted", {"train": "single", "dest": ["dn_e.A"]})
    assert aspect(bus, "up_w.B") == "caution"
    crosses(bus, app, clock, "dn_e.A", "dn_e.B", "up_w.A")

    # Point 12 back to closed for the straight way.
    press(
        bus, "tc49/schedule/request_wanted", {"train": "freight_1", "dest": ["up_w.B"]}
    )
    settle(bus, app, clock, 0.5)
    assert aspect(bus, "up_e.A") == "stop"
    reported(bus)
    assert aspect(bus, "up_e.A") == "caution"
    crosses(bus, app, clock, "up_w.B", "up_w.A", "up_e.A")

    assert [payload["into"] for _topic, payload in granted] == ["up_w", "dn_e", "up_w"]
    assert bus.last_values[ALLOCATION]["trains"] == {
        "single": "dn_e",
        "freight_1": "up_w",
    }


def test_on_switching_to_automatic_after_placing_a_train_granted_in_manual() -> None:
    """`single` is granted a move in `manual`, which nothing drives, and
    placed elsewhere, which cancels it. `layout` kept the crossing and drove
    it on the switch to `automatic`, from a block the train was no longer in
    (#1061). Found by the state machine below.
    """
    bus, _app, _clock = assembled()
    press(bus, DRIVING_WANTED, {"driving": AUTOMATIC})
    press(bus, "tc49/dispatch/placement_wanted", {"train": "single", "block": "up_w"})
    press(bus, POWER_WANTED, {"power": "on"})
    press(bus, DEVICE_TRACK, {"power": "on"})
    press(bus, DRIVING_WANTED, {"driving": MANUAL})
    press(bus, "tc49/schedule/request_wanted", {"train": "single", "dest": ["dn_e.A"]})
    press(bus, "tc49/dispatch/placement_wanted", {"train": "single", "block": "dn_e"})
    press(bus, DRIVING_WANTED, {"driving": AUTOMATIC})


def test_on_placing_a_running_train_in_manual() -> None:
    """A placement of `single` mid-move into dn_e, the block it departs. The
    dispatcher refused it, the train holding dn_e, but ended the move first,
    and no `train_placed` followed, so `layout` drove on with no
    throttle in `manual`. A refused placement now changes nothing (#1062).
    Found by the state machine below.
    """
    bus, _app, _clock = assembled()
    started(bus)
    press(bus, DRIVING_WANTED, {"driving": MANUAL})
    press(bus, "tc49/dispatch/placement_wanted", {"train": "single", "block": "dn_e"})


def test_on_releasing_a_train_placed_while_running() -> None:
    """The same refused placement in `automatic`, then a throttle takes
    `single` and lets it go. With the move ended on the bus, ADR-0081 had it
    written 0, and `layout` left it running. The move now stands, and the
    release keeps its speed (#1062). Found by the state machine below.
    """
    bus, _app, _clock = assembled()
    started(bus)
    press(bus, "tc49/dispatch/placement_wanted", {"train": "single", "block": "dn_e"})
    press(bus, TAKE_WANTED, {"train": "single", "throttle": "t-1"})
    press(bus, TAKE_WANTED, {"train": "single", "throttle": None})


def test_on_releasing_a_train_run_in_while_its_move_waits_for_a_point() -> None:
    """`single`'s move waits for reported point 12, and a throttle holds it as
    its entry sensor settles occupied. The silent throttle lets go in that same
    turn, and `layout`, with no crossing, writes 0, as ADR-0097 has it for a move
    waiting. The invariants had taken the sensor for the move's start and read
    that 0 as a train stopped mid-move (#1170). Found by the state machine
    below.
    """
    bus, app, clock = assembled()
    started(bus)
    press(bus, SENSOR, {"addr": "up_w.B", "occupancy": "occupied"})
    press(bus, TAKE_WANTED, {"train": "single", "throttle": "t-1"})
    elapse(clock, THROTTLE_SILENCE_S)
    settle(bus, app, clock)


def test_on_releasing_a_held_train_whose_point_bounced_before_it_left() -> None:
    """A throttle holds `single` as point 12 reports `closed`, which lets its
    move through. 12 then reports `thrown`, which stops the train before it
    left (ADR-0097, decision 7), and `closed` again. The throttle lets go and
    `layout` writes 0. The invariants marked a train halted only once its
    move had started, and read that 0 as a train stopped mid-move (#1644).
    Found by the state machine below.
    """
    bus, _app, _clock = assembled()
    press(bus, DRIVING_WANTED, {"driving": AUTOMATIC})
    press(bus, "tc49/dispatch/placement_wanted", {"train": "single", "block": "up_e"})
    press(bus, POWER_WANTED, {"power": "on"})
    press(bus, DEVICE_TRACK, {"power": "on"})
    press(bus, "tc49/schedule/request_wanted", {"train": "single", "dest": ["up_w.B"]})
    press(bus, TAKE_WANTED, {"train": "single", "throttle": "t-1"})
    for position in ("closed", "thrown", "closed"):
        press(bus, f"{DEVICE_POINT}/12", {"addr": "12", "position": position})
    press(bus, TAKE_WANTED, {"train": "single", "throttle": None})


def test_on_releasing_a_held_train_asked_again_after_its_point_bounced() -> None:
    """The same bounce, then the request is cancelled, which takes the move
    back, and asked again, which grants a new one. The throttle lets go and
    `layout` drives the new move. The invariants kept `single` halted from the
    move taken back and read that speed as a breach (#1644).
    """
    bus, _app, _clock = assembled()
    press(bus, DRIVING_WANTED, {"driving": AUTOMATIC})
    press(bus, "tc49/dispatch/placement_wanted", {"train": "single", "block": "up_e"})
    press(bus, POWER_WANTED, {"power": "on"})
    press(bus, DEVICE_TRACK, {"power": "on"})
    press(bus, "tc49/schedule/request_wanted", {"train": "single", "dest": ["up_w.B"]})
    press(bus, TAKE_WANTED, {"train": "single", "throttle": "t-1"})
    for position in ("closed", "thrown", "closed"):
        press(bus, f"{DEVICE_POINT}/12", {"addr": "12", "position": position})
    press(bus, "tc49/dispatch/cancel_wanted", {"id": "single-bench-1"})
    press(bus, "tc49/schedule/request_wanted", {"train": "single", "dest": ["up_w.B"]})
    press(bus, TAKE_WANTED, {"train": "single", "throttle": None})


def held_and_stopped_by_point_12(bus: InProcessBus) -> None:
    """A throttle holds `single` in up_e as point 12 reports `closed`, which
    lets its move to up_w through, then `thrown`, which stops it."""
    press(bus, DRIVING_WANTED, {"driving": AUTOMATIC})
    press(bus, "tc49/dispatch/placement_wanted", {"train": "single", "block": "up_e"})
    press(bus, POWER_WANTED, {"power": "on"})
    press(bus, DEVICE_TRACK, {"power": "on"})
    press(bus, "tc49/schedule/request_wanted", {"train": "single", "dest": ["up_w.B"]})
    press(bus, TAKE_WANTED, {"train": "single", "throttle": "t-1"})
    for position in ("closed", "thrown"):
        press(bus, f"{DEVICE_POINT}/12", {"addr": "12", "position": position})


def running_at(bus: InProcessBus) -> float:
    """`single`'s speed as `state/speeds` says it."""
    rows = cast(dict[str, dict[str, float]], bus.last_values[SPEEDS]["speeds"])
    return rows["single"]["speed"]


def lever(bus: InProcessBus, speed: float) -> None:
    press(bus, THROTTLE_WANTED, {"train": "single", "speed": speed, "throttle": "t-1"})


def test_on_releasing_a_held_train_driven_on_after_its_point_bounced() -> None:
    """After the bounce the throttle runs `single`'s head onto up_w.B, and 12
    reporting `closed` again begins the move. The throttle stops the train
    and lets go, and `layout` writes 0: the move gives no speed since the
    wrong report (ADR-0097, decision 7). The invariants dropped the halted
    mark as the move began and read that 0 as a train stopped mid-move
    (#1644).
    """
    bus, app, clock = assembled()
    held_and_stopped_by_point_12(bus)
    lever(bus, 125.0)
    press(bus, SENSOR, {"addr": "up_w.B", "occupancy": "occupied"})
    settle(bus, app, clock)
    press(bus, f"{DEVICE_POINT}/12", {"addr": "12", "position": "closed"})
    lever(bus, 0.0)
    runs(bus, app, clock, 0.4)
    press(bus, TAKE_WANTED, {"train": "single", "throttle": None})


def test_on_releasing_a_held_train_driven_in_after_its_point_bounced() -> None:
    """The same, with 12 reporting `closed` again first: the head on up_w.B
    begins the move (#1644).
    """
    bus, app, clock = assembled()
    held_and_stopped_by_point_12(bus)
    press(bus, f"{DEVICE_POINT}/12", {"addr": "12", "position": "closed"})
    lever(bus, 125.0)
    press(bus, SENSOR, {"addr": "up_w.B", "occupancy": "occupied"})
    settle(bus, app, clock)
    lever(bus, 0.0)
    runs(bus, app, clock, 0.4)
    press(bus, TAKE_WANTED, {"train": "single", "throttle": None})


@pytest.mark.parametrize("closed_first", [True, False])
def test_on_releasing_a_train_still_slowing_to_a_levers_0_after_its_point_bounced(
    closed_first: bool,
) -> None:
    """The same two runs, the train let go while it still coasts to the
    lever's `0`. `layout` writes 0: a train asked 0 is taken up as a standing
    one is, and the move gives no speed since the wrong report (ADR-0097,
    decision 7). The invariants took the train for one still running and read
    that 0 as a train stopped mid-move (#1909).
    """
    bus, app, clock = assembled()
    held_and_stopped_by_point_12(bus)
    closed = (f"{DEVICE_POINT}/12", {"addr": "12", "position": "closed"})
    if closed_first:
        press(bus, *closed)
    lever(bus, 125.0)
    press(bus, SENSOR, {"addr": "up_w.B", "occupancy": "occupied"})
    settle(bus, app, clock)
    if not closed_first:
        press(bus, *closed)
    runs(bus, app, clock, 3.0)
    lever(bus, 0.0)
    runs(bus, app, clock, 0.4)
    assert running_at(bus) > 0.0

    press(bus, TAKE_WANTED, {"train": "single", "throttle": None})

    assert running_at(bus) == 0.0


@pytest.mark.parametrize("asked", [0.0, -125.0])
@pytest.mark.parametrize("started_first", [True, False])
def test_on_releasing_a_train_that_runs_the_other_way_from_its_move(
    started_first: bool, asked: float
) -> None:
    """A throttle takes `single`, its move begun or not, runs it the other
    way, and lets it go while its speed still changes. With the lever at `0`
    `layout` takes the train up, through 0 and then the way of its move. With
    the lever at 125 it lets the train run on, as a release does (ADR-0081,
    decision 6). The invariants read the steps before that 0 as ones of the
    move, with the wrong sign, and the 0 as a train stopped mid-move
    (#1909).
    """
    bus, app, clock = assembled()
    if started_first:
        started(bus)
        reported(bus)
        press(bus, TAKE_WANTED, {"train": "single", "throttle": "t-1"})
    else:
        press(bus, TAKE_WANTED, {"train": "single", "throttle": "t-1"})
        started(bus)
        reported(bus)
    lever(bus, 0.0)
    runs(bus, app, clock, 1.0)
    lever(bus, -125.0)
    runs(bus, app, clock, 2.0)
    lever(bus, asked)
    runs(bus, app, clock, 0.4)
    assert running_at(bus) < 0.0

    press(bus, TAKE_WANTED, {"train": "single", "throttle": None})
    runs(bus, app, clock, 15.0)

    if asked:
        assert running_at(bus) == -125.0
    else:
        assert running_at(bus) > 0.0


def test_a_run_without_sensors_ended_by_arrived() -> None:
    """The setting on, `single` dragged from up_w to dn_e and said to have
    arrived, and the setting off: the rules below in that order (#1324)."""
    bus, _app, _clock = assembled()
    submitted = heard(bus, "tc49/dispatch/request_submitted")
    press(bus, DRIVING_WANTED, {"driving": AUTOMATIC})
    press(bus, "tc49/dispatch/placement_wanted", {"train": "single", "block": "up_w"})
    press(bus, POWER_WANTED, {"power": "on"})
    press(bus, DEVICE_TRACK, {"power": "on"})
    press(bus, SETTINGS_WANTED, {"without_sensors": True})
    press(bus, "tc49/schedule/request_wanted", {"train": "single", "dest": ["dn_e.A"]})
    press(bus, ARRIVAL_WANTED, {"id": submitted[-1][1]["id"]})
    press(bus, SETTINGS_WANTED, {"without_sensors": False})

    assert bus.last_values[ALLOCATION]["trains"] == {"single": "dn_e"}


def test_on_ending_a_drain_by_running_without_sensors() -> None:
    """`single` is released mid-move during a drain, and `without_sensors`
    turns on. That ends its run, nothing is moving, and the drain ends with a
    cut: `layout` writes 0 on every car before `state/power: off`. The
    invariants had read that 0 as a train released mid-move and stopped, and
    now read it as dead rails (#1413). Found by the state machine below.
    """
    bus, _app, _clock = assembled()
    press(bus, DRIVING_WANTED, {"driving": AUTOMATIC})
    press(
        bus, "tc49/dispatch/placement_wanted", {"train": "freight_1", "block": "dn_e"}
    )
    press(bus, "tc49/dispatch/placement_wanted", {"train": "single", "block": "up_w"})
    press(bus, POWER_WANTED, {"power": "on"})
    press(bus, DEVICE_TRACK, {"power": "on"})
    press(bus, "tc49/schedule/request_wanted", {"train": "single", "dest": ["up_e.A"]})
    press(bus, POWER_WANTED, {"power": "draining"})
    press(bus, f"{DEVICE_POINT}/12", {"addr": "12", "position": "closed"})
    press(bus, TAKE_WANTED, {"train": "single", "throttle": "t-1"})
    press(bus, TAKE_WANTED, {"train": "single", "throttle": None})
    press(bus, SETTINGS_WANTED, {"without_sensors": True})


def test_on_pressing_draining_with_nothing_moving() -> None:
    """`single` is released mid-move on live rails, and `without_sensors`
    turns on, which ends its run. `draining` pressed with nothing moving
    applies as `off` at once, so `state/power` never reads `draining`, and
    `layout` writes 0 on every car while it reads `on`. The invariants had
    read that 0 as a train released mid-move and stopped (#1413).
    """
    bus, _app, _clock = assembled()
    press(bus, DRIVING_WANTED, {"driving": AUTOMATIC})
    press(
        bus, "tc49/dispatch/placement_wanted", {"train": "freight_1", "block": "dn_e"}
    )
    press(bus, "tc49/dispatch/placement_wanted", {"train": "single", "block": "up_w"})
    press(bus, POWER_WANTED, {"power": "on"})
    press(bus, DEVICE_TRACK, {"power": "on"})
    press(bus, "tc49/schedule/request_wanted", {"train": "single", "dest": ["up_e.A"]})
    press(bus, f"{DEVICE_POINT}/12", {"addr": "12", "position": "closed"})
    press(bus, TAKE_WANTED, {"train": "single", "throttle": "t-1"})
    press(bus, TAKE_WANTED, {"train": "single", "throttle": None})
    press(bus, SETTINGS_WANTED, {"without_sensors": True})
    press(bus, POWER_WANTED, {"power": "draining"})


DEAD = [
    (f"{DEVICE_LINK}/detectors", {"id": "detectors", "link": "down"}),
    (DEVICE_TRACK, {"power": "off"}),
]
"""What the hardware says that makes the rails dead with nobody pressing."""


def released_mid_move(bus: InProcessBus) -> None:
    """`single` in up_e is sent to up_w or dn_e, starts its move, and is taken
    and let go over live rails."""
    press(bus, "tc49/dispatch/placement_wanted", {"train": "single", "block": "up_e"})
    press(bus, DEVICE_TRACK, {"power": "on"})
    press(bus, f"{DEVICE_POINT}/12", {"addr": "12", "position": "closed"})
    press(bus, DRIVING_WANTED, {"driving": AUTOMATIC})
    press(
        bus,
        "tc49/schedule/request_wanted",
        {"train": "single", "dest": ["up_w.B", "dn_e.B"]},
    )
    press(bus, TAKE_WANTED, {"train": "single", "throttle": "t-1"})
    press(bus, TAKE_WANTED, {"train": "single", "throttle": None})
    assert bus.last_values[f"{WANTED_TRACTION}/3"]["speed"] > 0.0


@pytest.mark.parametrize("dead", DEAD, ids=["link down", "supply off"])
def test_on_switching_to_automatic_over_rails_that_died_after_a_release(
    dead: tuple[str, Payload],
) -> None:
    """The rails die after the release, with nobody pressing `off`, and the
    switch to `manual` and back has `layout` write 0 over them (ADR-0081,
    decision 6). The invariants read the power at the release alone and took
    that 0 for a train stopped mid-move (#1968). Found by the state machine
    below.
    """
    bus, _app, _clock = assembled()
    released_mid_move(bus)
    press(bus, *dead)
    press(bus, DRIVING_WANTED, {"driving": MANUAL})
    press(bus, DRIVING_WANTED, {"driving": AUTOMATIC})

    assert bus.last_values[f"{WANTED_TRACTION}/3"]["speed"] == 0.0


def test_on_switching_to_automatic_over_rails_that_died_and_came_back() -> None:
    """The same with the link back `up` before the switch: the rails are
    live, the move is outstanding, and `layout` leaves the train its speed
    (#1968)."""
    bus, _app, _clock = assembled()
    released_mid_move(bus)
    press(bus, f"{DEVICE_LINK}/detectors", {"id": "detectors", "link": "down"})
    press(bus, f"{DEVICE_LINK}/detectors", {"id": "detectors", "link": "up"})
    press(bus, DRIVING_WANTED, {"driving": MANUAL})
    press(bus, DRIVING_WANTED, {"driving": AUTOMATIC})

    assert bus.last_values[f"{WANTED_TRACTION}/3"]["speed"] > 0.0


def far_report_before_the_request(bus: InProcessBus) -> None:
    """`single` in up_w and `freight_1` in dn_e, up_e.B reports `occupied`,
    and `single` is sent to up_e over the straight way, which 12 reports
    `closed` for: the move runs with its far sensor's report not stood."""
    press(bus, DRIVING_WANTED, {"driving": AUTOMATIC})
    press(bus, "tc49/dispatch/placement_wanted", {"train": "single", "block": "up_w"})
    press(
        bus, "tc49/dispatch/placement_wanted", {"train": "freight_1", "block": "dn_e"}
    )
    press(bus, POWER_WANTED, {"power": "on"})
    press(bus, DEVICE_TRACK, {"power": "on"})
    press(bus, f"{DEVICE_POINT}/12", {"addr": "12", "position": "closed"})
    press(bus, SENSOR, {"addr": "up_e.B", "occupancy": "occupied"})
    press(
        bus,
        "tc49/schedule/request_wanted",
        {"train": "single", "dest": ["dn_e.A", "up_e.A"]},
    )


def test_on_a_wrong_point_report_while_a_far_report_has_not_stood() -> None:
    """12 then reports `thrown`, and `layout` stops `single` for it (ADR-0097,
    decision 7). The invariants read that 0 as a stop on a far report that
    has not stood (#1730). Found by the state machine below.
    """
    bus, _app, _clock = assembled()
    far_report_before_the_request(bus)
    press(bus, f"{DEVICE_POINT}/12", {"addr": "12", "position": "thrown"})


def test_on_pressing_off_while_a_far_report_has_not_stood() -> None:
    """The same run with `off` pressed: `layout` writes 0 on every car while
    `state/power` still reads `on` (ADR-0078), and the invariants read it as
    a stop on a far report that has not stood (#1730).
    """
    bus, _app, _clock = assembled()
    far_report_before_the_request(bus)
    press(bus, POWER_WANTED, {"power": "off"})


@settings(deadline=None, stateful_step_count=40)
class LayoutUnderTheAssembly(RuleBasedStateMachine):
    """One run of the bench railroad, driven one publish at a time."""

    bus: InProcessBus
    app: LayoutInterface
    clock: Clock
    minted: list[str]

    @initialize(data=st.data())
    def come_up(self, data: st.DataObject) -> None:
        self.layout = railroad()
        self.roster = stock()
        self.minted = []
        self.bus, self.app, self.clock = assembled()

        def collect(topic: str, payload: Payload) -> None:
            self.minted.append(str(payload["id"]))

        self.bus.subscribe("tc49/dispatch/request_submitted", collect)
        self.press(DRIVING_WANTED, {"driving": AUTOMATIC})
        # A train or two standing and the power on, as #1042's run starts
        # from a scenario's: from nothing, few of 40 steps would move a train,
        # and with all three blocks full none can. Only the one-car trains
        # fit a block of this railroad, so only they can be sent anywhere.
        shortest = min(self.layout.blocks.values())
        fits = sorted(
            name
            for name, train in self.roster.trains.items()
            if train.length <= shortest
        )
        blocks = data.draw(st.permutations(sorted(self.layout.blocks)))
        standing = data.draw(
            st.lists(st.sampled_from(fits), min_size=1, max_size=2, unique=True)
        )
        for train, block in zip(standing, blocks):
            self.press(
                "tc49/dispatch/placement_wanted", {"train": train, "block": block}
            )
        self.press(POWER_WANTED, {"power": "on"})
        self.press(DEVICE_TRACK, {"power": "on"})

    def press(self, topic: str, payload: Payload) -> None:
        note(f"{topic} {payload}")
        self.bus.publish(topic, payload)
        self.bus.drain()

    def trains(self) -> st.SearchStrategy[str]:
        """A train of the roster, the ones standing first: a train off the
        railroad goes nowhere, so drawn evenly most drags would move nothing."""
        everyone = st.sampled_from(sorted(self.roster.trains))
        placed = self.bus.last_values.get(ALLOCATION, {}).get("trains", {})
        return st.sampled_from(sorted(placed)) | everyone if placed else everyone

    def ids(self) -> st.SearchStrategy[str]:
        return st.sampled_from([*self.minted, UNMINTED])

    def ends(self) -> st.SearchStrategy[str]:
        return st.sampled_from(
            sorted(f"{block}.{end}" for block in self.layout.blocks for end in "AB")
        )

    # -- a person's gestures, as #1042 draws them -------------------------

    @rule(data=st.data())
    def drag(self, data: st.DataObject) -> None:
        dest = data.draw(st.lists(self.ends(), min_size=1, max_size=2, unique=True))
        train = data.draw(self.trains())
        self.press("tc49/schedule/request_wanted", {"train": train, "dest": dest})

    @rule(data=st.data())
    def cancel(self, data: st.DataObject) -> None:
        self.press("tc49/dispatch/cancel_wanted", {"id": data.draw(self.ids())})

    @rule(data=st.data())
    def reorder(self, data: st.DataObject) -> None:
        self.press(
            "tc49/dispatch/reorder_wanted",
            {
                "id": data.draw(self.ids()),
                "before": data.draw(st.none() | self.ids()),
            },
        )

    @rule(
        addr=st.sampled_from(ADDRS),
        position=st.sampled_from(["closed", "thrown"]),
    )
    def point(self, addr: str, position: str) -> None:
        self.press("tc49/dispatch/point_wanted", {"addr": addr, "position": position})

    @rule(power=st.sampled_from(["on", "draining", "off"]))
    def power(self, power: str) -> None:
        self.press(POWER_WANTED, {"power": power})

    @rule(data=st.data())
    def placement(self, data: st.DataObject) -> None:
        self.press(
            "tc49/dispatch/placement_wanted",
            {
                "train": data.draw(self.trains()),
                "block": data.draw(
                    st.none() | st.sampled_from(sorted(self.layout.blocks))
                ),
            },
        )

    @rule(data=st.data())
    def arrived(self, data: st.DataObject) -> None:
        self.press(ARRIVAL_WANTED, {"id": data.draw(self.ids())})

    @rule(without_sensors=st.booleans())
    def setting(self, without_sensors: bool) -> None:
        self.press(SETTINGS_WANTED, {"without_sensors": without_sensors})

    # -- a throttle, and the driving mode ---------------------------------

    @rule(data=st.data())
    def take(self, data: st.DataObject) -> None:
        self.press(
            TAKE_WANTED,
            {
                "train": data.draw(self.trains()),
                "throttle": data.draw(st.none() | st.sampled_from(THROTTLES)),
            },
        )

    @rule(
        data=st.data(),
        speed=st.sampled_from([-250.0, -125.0, 0.0, 125.0, 250.0]),
    )
    def lever(self, data: st.DataObject, speed: float) -> None:
        self.press(
            THROTTLE_WANTED,
            {
                "train": data.draw(self.trains()),
                "speed": speed,
                "throttle": data.draw(st.sampled_from(THROTTLES)),
            },
        )

    @rule(throttle=st.sampled_from(THROTTLES))
    def alive(self, throttle: str) -> None:
        self.press(THROTTLE_ALIVE, {"throttle": throttle})

    @rule(driving=st.sampled_from([AUTOMATIC, MANUAL]))
    def driving(self, driving: str) -> None:
        self.press(DRIVING_WANTED, {"driving": driving})

    # -- the hardware -----------------------------------------------------

    @rule(data=st.data(), level=st.sampled_from(["occupied", "clear", "unknown"]))
    def reading(self, data: st.DataObject, level: str) -> None:
        """A detector's level at any end, which no train need have caused."""
        end = data.draw(self.ends())
        self.press(SENSOR, {"addr": end, "occupancy": level})

    @precondition(
        lambda self: bool(self.app._crossing)  # pyright: ignore[reportPrivateUsage]
    )
    @rule(data=st.data())
    def train_moves(self, data: st.DataObject) -> None:
        """What a train `layout` holds as crossing reads next: its head in
        the entered block, its head at the far sensor, or its tail out of the
        block behind."""
        crossings = self.app._crossing  # pyright: ignore[reportPrivateUsage]
        block = data.draw(st.sampled_from(sorted(crossings)))
        crossing = crossings[block]
        near = f"{block}.A" if crossing.far.endswith(".B") else f"{block}.B"
        step = data.draw(st.sampled_from(["head", "in", "tail"]))
        if step == "tail":
            ends = [f"{crossing.origin}.A", f"{crossing.origin}.B"]
            level = "clear"
        else:
            ends = [near if step == "head" else crossing.far]
            level = "occupied"
        note(f"{crossing.train}: {step}")
        for end in ends:
            self.press(SENSOR, {"addr": end, "occupancy": level})

    @rule(addr=st.sampled_from(ADDRS), position=st.sampled_from(["closed", "thrown"]))
    def point_reports(self, addr: str, position: str) -> None:
        self.press(f"{DEVICE_POINT}/{addr}", {"addr": addr, "position": position})

    @rule(power=st.sampled_from(["on", "off"]))
    def track_reports(self, power: str) -> None:
        self.press(DEVICE_TRACK, {"power": power})

    @rule(link=st.sampled_from(LINKS), state=st.sampled_from(["up", "down"]))
    def link_reports(self, link: str, state: str) -> None:
        self.press(f"{DEVICE_LINK}/{link}", {"id": link, "link": state})

    # -- time -------------------------------------------------------------

    @rule(
        seconds=st.sampled_from(
            [
                CONFIRM_TIME_S / 2,
                CONFIRM_TIME_S,
                CLEAR_HOLD_S,
                THROTTLE_SILENCE_S,
                2 * THROTTLE_SILENCE_S,
            ]
        )
    )
    def time_passes(self, seconds: float) -> None:
        note(f"{seconds} s pass")
        settle(self.bus, self.app, self.clock, seconds)


# Hypothesis builds the class at run time, so it is untyped to pyright.
TestLayoutUnderTheAssembly = cast(
    type[unittest.TestCase],
    LayoutUnderTheAssembly.TestCase,  # pyright: ignore[reportUnknownMemberType]
)
