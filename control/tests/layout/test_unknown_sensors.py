"""A sensor not reporting reads unknown, and a train this app drives does not
run into a block with both its sensors reading so (#1151, #1169).

The bench railroad's `straight` runs `up_w.B` to `up_e.A`, so a train crossing
into `up_e` comes in at `up_e.A`, the entry sensor, and is fully in at `up_e.B`,
the far one.
"""

from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import AUTOMATIC, MANUAL

from tc49.layout import LayoutInterface
from tc49.layout.interface import SENSOR_SILENCE_S
from tc49.lib.settings import CLEAR_HOLD_S, CONFIRM_TIME_S
from tests.layout.railroad import (
    NEVER_SILENT_S,
    POWER,
    POWER_WANTED,
    SETTINGS_WANTED,
    UNKNOWN_SENSORS,
    align,
    alive,
    arrives,
    commanded,
    drains,
    elapse,
    energised,
    faces,
    gives,
    heard,
    levels,
    move,
    moves,
    reads,
    report,
    runs,
    sensors,
    settle,
    speeds,
    stand,
    switches,
    takes,
    turns,
    wired,
)

ENTRY = "up_e.A"
FAR = "up_e.B"
GRANTED = 0.12
"""What a train these moves run writes once its speed is reached: no block
of the bench gives a speed and every end reads `stop`, so its limit is 30
km/h in each block, the stopping speed of a block that gives none, over the
250 km/h assumed at full (#1659, rails49/.github#90)."""
TO_GRANTED_S = 3.0
"""How long that speed takes to reach from rest under momentum, at 10 km/h
per second."""


def listed(bus: InProcessBus) -> dict[str, tuple[str, bool]]:
    """What the row says now: each sensor's reason and whether it reported."""
    row = bus.last_values[UNKNOWN_SENSORS]["sensors"]
    return {entry["sensor"]: (entry["reason"], entry["reported"]) for entry in row}


def row_from_here_on(bus: InProcessBus) -> list[tuple[str, Payload]]:
    """Every value of the row from here on, the retained one handed over."""
    rows = heard(bus, UNKNOWN_SENSORS)
    bus.drain()
    rows.clear()
    return rows


def went_silent(
    bus: InProcessBus, app: LayoutInterface, clock: Clock, end: str
) -> None:
    """`end` going unheard for the silence while every other sensor reports
    `clear`, as they all have."""
    elapse(clock, SENSOR_SILENCE_S / 2)
    report(bus, but=(end,))
    elapse(clock, SENSOR_SILENCE_S / 2)
    report(bus, but=(end,))
    app.settle()
    bus.drain()


def crossing(
    driving: str = AUTOMATIC,
    train: str = "single",
    sensor_silence_s: float = NEVER_SILENT_S,
) -> tuple[InProcessBus, LayoutInterface, Clock, list[tuple[str, Payload]]]:
    """A live railroad with `train` granted `up_w` to `up_e` and running at
    its speed limit, and every traction write from that speed on.

    The steps up to the speed are taken out, every sensor is heard once a
    second on the way, and the clock is back at zero with every sensor heard
    there. No sensor goes silent afterwards unless a test gives the silence,
    so a speed given back can be read after its steps (`runs`)."""
    bus, app, clock = wired(driving=driving, sensor_silence_s=sensor_silence_s)
    energised(bus)
    stand(bus, train, "up_w")
    faces(bus, **{train: "up_w.A-to-B"})
    align(bus, "crossover", "straight")
    written = commanded(bus)
    move(bus, train, "crossover", "straight", "up_e", last=True)
    for _second in range(13):
        runs(bus, app, clock, 1.0)
        report(bus)
    clock.now = 0.0
    report(bus)
    del written[:-1]
    return bus, app, clock, written


def goes_unknown(
    bus: InProcessBus, app: LayoutInterface, clock: Clock, end: str
) -> None:
    """A report of `unknown` that stands for the confirm time."""
    reads(bus, end, "unknown", "no model")
    settle(bus, app, clock)


def blinded(bus: InProcessBus, app: LayoutInterface, clock: Clock) -> None:
    """Both sensors of `up_e` listed: nothing there could end a move."""
    goes_unknown(bus, app, clock, ENTRY)
    goes_unknown(bus, app, clock, FAR)


def comes_back(
    bus: InProcessBus, app: LayoutInterface, clock: Clock, end: str, level: str
) -> None:
    """A report of a level that stands for its time."""
    reads(bus, end, level)
    settle(bus, app, clock)


# -- every sensor starts unknown ----------------------------------------------


def test_a_new_layout_lists_every_sensor_and_says_nothing_of_any_block() -> None:
    bus, app, clock = wired(reporting=False)
    seen = levels(bus)
    assert listed(bus) == {end: ("no report since start", False) for end in sensors()}
    row = bus.last_values[UNKNOWN_SENSORS]["sensors"]
    assert [entry["sensor"] for entry in row] == sensors()
    settle(bus, app, clock)
    assert seen == []


def test_a_sensor_not_on_the_drawing_is_never_listed() -> None:
    bus, app, clock = wired()
    reads(bus, "elsewhere.A", "unknown", "no model")
    settle(bus, app, clock)
    assert "elsewhere.A" not in listed(bus)


# -- one timer per sensor -----------------------------------------------------


def test_a_sensor_silent_for_the_limit_is_listed_having_reported() -> None:
    bus, app, clock = wired()
    went_silent(bus, app, clock, ENTRY)
    assert listed(bus) == {ENTRY: ("no report for 3 s", True)}


def test_silence_just_under_the_limit_lists_nothing() -> None:
    bus, app, clock = wired()
    elapse(clock, SENSOR_SILENCE_S - 0.01)
    app.settle()
    bus.drain()
    assert listed(bus) == {}


def test_a_report_of_any_kind_restarts_the_timer() -> None:
    bus, app, clock = wired()
    elapse(clock, SENSOR_SILENCE_S - 0.01)
    report(bus)
    elapse(clock, SENSOR_SILENCE_S - 0.01)
    app.settle()
    bus.drain()
    assert listed(bus) == {}


def test_the_limit_is_the_one_the_app_was_given() -> None:
    bus, app, clock = wired(sensor_silence_s=10.0)
    elapse(clock, 9.9)
    report(bus, but=(ENTRY,))
    elapse(clock, 0.1)
    app.settle()
    bus.drain()
    assert listed(bus) == {ENTRY: ("no report for 10 s", True)}


def test_a_limit_a_person_sets_holds_from_the_next_check() -> None:
    bus, app, clock = wired()
    bus.publish(SETTINGS_WANTED, {"sensor_silence": 10.0})
    bus.drain()
    elapse(clock, SENSOR_SILENCE_S)
    app.settle()
    bus.drain()
    assert listed(bus) == {}
    elapse(clock, 10.0 - SENSOR_SILENCE_S)
    app.settle()
    bus.drain()
    assert listed(bus)[ENTRY] == ("no report for 10 s", True)


# -- a reported unknown -------------------------------------------------------


def test_a_reported_unknown_is_listed_at_the_confirm_time_and_not_before() -> None:
    bus, app, clock = wired(confirm_time_s=0.5)
    reads(bus, ENTRY, "unknown", "no model")
    settle(bus, app, clock, 0.4375)
    assert listed(bus) == {}
    settle(bus, app, clock, 0.0625)
    assert listed(bus) == {ENTRY: ("no model", True)}


def test_a_reported_unknown_that_stands_is_listed_with_its_reason() -> None:
    bus, app, clock = wired()
    goes_unknown(bus, app, clock, ENTRY)
    assert listed(bus) == {ENTRY: ("no model", True)}


def test_a_reported_unknown_with_no_reason_says_so() -> None:
    bus, app, clock = wired()
    reads(bus, ENTRY, "unknown")
    settle(bus, app, clock)
    assert listed(bus) == {ENTRY: ("no reason given", True)}


def test_a_level_within_the_confirm_time_cancels_a_reported_unknown() -> None:
    bus, app, clock = wired()
    reads(bus, ENTRY, "unknown", "no model")
    settle(bus, app, clock, CONFIRM_TIME_S / 2)
    reads(bus, ENTRY, "clear")
    settle(bus, app, clock)
    assert listed(bus) == {}


def test_a_reported_unknown_does_not_cancel_a_level_that_is_waiting() -> None:
    bus, app, clock = wired()
    seen = levels(bus)
    reads(bus, ENTRY, "occupied")
    settle(bus, app, clock, CONFIRM_TIME_S / 2)
    reads(bus, ENTRY, "unknown", "no model")
    settle(bus, app, clock, CONFIRM_TIME_S / 2)
    assert seen == [(ENTRY, "occupied")]
    assert listed(bus) == {}


def test_a_listed_sensor_says_the_reason_it_last_gave() -> None:
    bus, app, clock = wired()
    went_silent(bus, app, clock, ENTRY)
    goes_unknown(bus, app, clock, ENTRY)
    assert listed(bus) == {ENTRY: ("no model", True)}


# -- coming back --------------------------------------------------------------


def test_a_never_heard_sensor_coming_back_is_taken_off_having_reported() -> None:
    bus, app, clock = wired(reporting=False)
    reads(bus, ENTRY, "clear")
    settle(bus, app, clock)
    assert ENTRY not in listed(bus)
    elapse(clock, SENSOR_SILENCE_S)
    app.settle()
    bus.drain()
    assert listed(bus)[ENTRY] == ("no report for 3 s", True)
    assert listed(bus)[FAR] == ("no report since start", False)


def test_a_level_equal_to_the_one_held_takes_a_sensor_off_once_it_stands() -> None:
    bus, app, clock = wired()
    went_silent(bus, app, clock, ENTRY)
    reads(bus, ENTRY, "clear")
    settle(bus, app, clock, CLEAR_HOLD_S / 2)
    assert ENTRY in listed(bus)
    settle(bus, app, clock, CLEAR_HOLD_S / 2)
    assert listed(bus) == {}


def test_coming_off_the_list_publishes_the_row_once() -> None:
    bus, app, clock = wired()
    went_silent(bus, app, clock, ENTRY)
    rows = row_from_here_on(bus)
    reads(bus, ENTRY, "clear")
    reads(bus, ENTRY, "clear")
    settle(bus, app, clock)
    reads(bus, ENTRY, "clear")
    settle(bus, app, clock)
    assert [payload["sensors"] for _topic, payload in rows] == [[]]


def test_a_turn_with_nothing_changed_publishes_no_row() -> None:
    bus, app, clock = wired()
    rows = row_from_here_on(bus)
    report(bus)
    settle(bus, app, clock)
    assert rows == []


def test_every_sensor_coming_back_in_one_turn_is_one_row() -> None:
    bus, app, clock = wired(reporting=False)
    rows = row_from_here_on(bus)
    report(bus)
    settle(bus, app, clock)
    assert [payload["sensors"] for _topic, payload in rows] == [[]]


# -- the level held stands, and unknown creates no rows ------------------------


def test_going_unknown_publishes_no_reading() -> None:
    bus, app, clock = wired()
    seen = levels(bus)
    went_silent(bus, app, clock, "up_w.A")
    goes_unknown(bus, app, clock, "up_e.A")
    assert seen == []


def test_occupied_from_a_sensor_publishes_with_the_other_unknown() -> None:
    bus, app, clock = wired(reporting=False)
    seen = levels(bus)
    reads(bus, "up_e.A", "occupied")
    settle(bus, app, clock)
    assert seen == [("up_e.A", "occupied")]


# -- the train stops ----------------------------------------------------------


def test_both_sensors_going_unknown_stops_the_train() -> None:
    bus, app, clock, written = crossing()
    assert speeds(written) == [("3", GRANTED)]
    blinded(bus, app, clock)
    assert speeds(written) == [("3", GRANTED), ("3", 0.0)]


def test_the_other_order_stops_the_train_too() -> None:
    bus, app, clock, written = crossing()
    goes_unknown(bus, app, clock, FAR)
    goes_unknown(bus, app, clock, ENTRY)
    assert speeds(written) == [("3", GRANTED), ("3", 0.0)]


def test_the_entry_sensor_going_unknown_alone_stops_nothing() -> None:
    """The far sensor still stops the train (#1169)."""
    bus, app, clock, written = crossing()
    goes_unknown(bus, app, clock, ENTRY)
    assert speeds(written) == [("3", GRANTED)]
    comes_back(bus, app, clock, FAR, "occupied")
    arrives(bus, app, clock, 3.0)
    assert speeds(written) == [("3", GRANTED), ("3", 0.0)]


def test_the_sensors_going_silent_stop_the_train() -> None:
    bus, app, clock, written = crossing(sensor_silence_s=SENSOR_SILENCE_S)
    went_silent(bus, app, clock, ENTRY)
    assert speeds(written) == [("3", GRANTED)]
    goes_unknown(bus, app, clock, FAR)
    assert speeds(written) == [("3", GRANTED), ("3", 0.0)]


def test_a_reason_changing_while_listed_writes_nothing_more() -> None:
    bus, app, clock, written = crossing()
    blinded(bus, app, clock)
    goes_unknown(bus, app, clock, ENTRY)
    assert speeds(written) == [("3", GRANTED), ("3", 0.0)]


def test_a_move_acted_on_with_both_sensors_unknown_writes_no_speed() -> None:
    bus, app, clock = wired()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    blinded(bus, app, clock)
    align(bus, "crossover", "straight")
    written = commanded(bus)
    move(bus, "single", "crossover", "straight", "up_e", last=True)
    assert written == []
    assert app.position["single"] == "up_e"


def test_with_the_far_sensor_unknown_the_entry_sensor_stops_the_train() -> None:
    """Occupied writes no stop: it starts the far stop its far signal asks,
    a slowing toward creep speed, and then clear does (#1169, #1885)."""
    bus, app, clock, written = crossing()
    goes_unknown(bus, app, clock, FAR)
    assert speeds(written) == [("3", GRANTED)]
    comes_back(bus, app, clock, ENTRY, "occupied")
    runs(bus, app, clock, 7.0)
    assert 0.04 < speeds(written)[-1][1] < GRANTED
    assert ("3", 0.0) not in speeds(written)
    written.clear()
    comes_back(bus, app, clock, ENTRY, "clear")
    assert speeds(written) == [("3", 0.0)]


def test_the_far_sensor_going_unknown_with_the_tail_in_stops_the_train_at_once() -> (
    None
):
    """The tail is in, and there is nothing left that would say the train has
    reached its far sensor (#1169)."""
    bus, app, clock, written = crossing()
    comes_back(bus, app, clock, ENTRY, "occupied")
    comes_back(bus, app, clock, ENTRY, "clear")
    written.clear()
    goes_unknown(bus, app, clock, FAR)
    assert speeds(written) == [("3", 0.0)]


def test_a_cut_and_on_gives_no_speed_while_both_sensors_are_unknown() -> None:
    bus, app, clock, written = crossing()
    blinded(bus, app, clock)
    bus.publish(POWER_WANTED, {"power": "off"})
    bus.drain()
    written.clear()
    bus.publish(POWER_WANTED, {"power": "on"})
    bus.drain()
    assert all(speed == 0.0 for _addr, speed in speeds(written))


def test_a_switch_to_automatic_gives_no_speed_while_both_sensors_are_unknown() -> None:
    bus, app, clock, written = crossing(driving=MANUAL)
    blinded(bus, app, clock)
    switches(bus, AUTOMATIC)
    assert written == []


def test_a_release_in_automatic_stops_a_running_train_over_the_unknown() -> None:
    bus, app, clock, written = crossing()
    takes(bus, "single")
    turns(bus, "single", 50)
    blinded(bus, app, clock)
    written.clear()
    gives(bus, "single")
    assert speeds(written) == [("3", 0.0)]


def test_a_release_in_automatic_gives_a_standing_train_no_speed() -> None:
    bus, app, clock, written = crossing()
    blinded(bus, app, clock)
    takes(bus, "single")
    written.clear()
    gives(bus, "single")
    assert written == []


# -- it carries on ------------------------------------------------------------


def test_the_entry_sensor_returning_clear_gives_the_granted_speed() -> None:
    bus, app, clock, written = crossing()
    blinded(bus, app, clock)
    written.clear()
    comes_back(bus, app, clock, ENTRY, "clear")
    runs(bus, app, clock, TO_GRANTED_S)
    assert speeds(written)[-1] == ("3", GRANTED)


def test_a_repeat_after_the_return_writes_nothing_more() -> None:
    bus, app, clock, written = crossing()
    blinded(bus, app, clock)
    comes_back(bus, app, clock, ENTRY, "clear")
    runs(bus, app, clock, TO_GRANTED_S)
    written.clear()
    comes_back(bus, app, clock, ENTRY, "clear")
    assert written == []


def test_a_move_acted_on_while_unknown_is_given_its_speed_on_the_return() -> None:
    bus, app, clock = wired(sensor_silence_s=NEVER_SILENT_S)
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    blinded(bus, app, clock)
    align(bus, "crossover", "straight")
    written = commanded(bus)
    move(bus, "single", "crossover", "straight", "up_e", last=True)
    comes_back(bus, app, clock, ENTRY, "clear")
    runs(bus, app, clock, TO_GRANTED_S)
    assert speeds(written)[-1] == ("3", GRANTED)


def test_the_entry_sensor_returning_occupied_gives_its_speed_back() -> None:
    """The head is in with the far sensor still unknown, so the train carries
    on, at the stopping speed for its far signal, and is stopped when the tail clears the
    entry sensor. No speed after that: its move gives none any more (#1169)."""
    bus, app, clock, written = crossing()
    blinded(bus, app, clock)
    written.clear()
    comes_back(bus, app, clock, ENTRY, "occupied")
    runs(bus, app, clock, 3.0)
    assert speeds(written)[-1] == ("3", GRANTED)
    written.clear()
    comes_back(bus, app, clock, ENTRY, "clear")
    assert speeds(written) == [("3", 0.0)]


def test_the_return_carries_on_through_a_drain() -> None:
    bus, app, clock, written = crossing()
    blinded(bus, app, clock)
    drains(bus)
    moves(bus, True)
    written.clear()
    comes_back(bus, app, clock, ENTRY, "clear")
    runs(bus, app, clock, TO_GRANTED_S)
    assert speeds(written)[-1] == ("3", GRANTED)


def test_under_off_the_return_writes_nothing_and_on_resumes() -> None:
    bus, app, clock, written = crossing()
    blinded(bus, app, clock)
    bus.publish(POWER_WANTED, {"power": "off"})
    bus.drain()
    written.clear()
    comes_back(bus, app, clock, ENTRY, "clear")
    assert written == []
    bus.publish(POWER_WANTED, {"power": "on"})
    bus.drain()
    runs(bus, app, clock, TO_GRANTED_S)
    assert speeds(written)[-1] == ("3", GRANTED)


def test_in_manual_a_returning_sensor_writes_nothing() -> None:
    bus, app, clock, written = crossing(driving=MANUAL)
    blinded(bus, app, clock)
    comes_back(bus, app, clock, ENTRY, "clear")
    assert written == []


def test_a_train_stopped_then_switched_to_manual_stays_until_automatic() -> None:
    bus, app, clock, written = crossing()
    blinded(bus, app, clock)
    switches(bus, MANUAL)
    written.clear()
    comes_back(bus, app, clock, ENTRY, "clear")
    assert written == []
    switches(bus, AUTOMATIC)
    runs(bus, app, clock, TO_GRANTED_S)
    assert speeds(written)[-1] == ("3", GRANTED)


# -- a train a throttle holds --------------------------------------------------


def test_a_train_a_throttle_holds_keeps_its_speed_through_all_of_it() -> None:
    bus, app, clock, written = crossing(sensor_silence_s=SENSOR_SILENCE_S)
    takes(bus, "single")
    turns(bus, "single", 50)
    # Down to the lever's 50 km/h, the sensors and the throttle heard on the
    # way.
    for _second in range(5):
        runs(bus, app, clock, 1.0)
        report(bus)
        alive(bus)
    assert speeds(written)[-1] == ("3", 0.2)
    written.clear()
    went_silent(bus, app, clock, ENTRY)
    alive(bus)
    blinded(bus, app, clock)
    goes_unknown(bus, app, clock, FAR)
    comes_back(bus, app, clock, ENTRY, "clear")
    assert written == []


# -- the power ----------------------------------------------------------------


def test_the_power_row_is_untouched_and_on_is_accepted_with_all_unknown() -> None:
    bus, app, clock = wired(reporting=False)
    powers = heard(bus, POWER)
    bus.drain()
    powers.clear()
    elapse(clock, SENSOR_SILENCE_S * 2)
    app.settle()
    bus.drain()
    assert powers == []
    bus.publish(POWER_WANTED, {"power": "on"})
    energised(bus)
    assert [payload["power"] for _topic, payload in powers] == ["on"]
    assert len(listed(bus)) == len(sensors())
