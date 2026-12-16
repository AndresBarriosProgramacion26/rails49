"""Reading a payload from outside, in the one place both apps read one (#127)."""

import json
from dataclasses import fields

import pytest
from bus.inventory import (
    AUTOMATIC,
    DRAINING,
    MANUAL,
    OFF,
    ON,
)

from tc49.lib.layout import Point
from tc49.lib.payload import (
    Alignment,
    Chosen,
    ClockSet,
    Command,
    EntryWanted,
    Gesture,
    Grant,
    KeptAllocation,
    Ordering,
    Placement,
    Reorder,
    SettingsWanted,
    Switch,
    Take,
    Throttle,
    TimedPass,
    TimetableWanted,
    Tuning,
    alignment,
    alive_throttle,
    awaited_turns,
    chosen,
    command,
    commanded_power,
    desired_aspect,
    desired_function,
    desired_position,
    desired_speed,
    detected,
    driving,
    gesture,
    grant,
    granted_aspect,
    kept_allocation,
    kept_facing,
    kept_leading,
    link_up,
    listed_requests,
    loaded_timetable,
    moving,
    named_train,
    observed_position,
    overdue,
    placement,
    positioning_requests,
    power,
    recorded_starts,
    rejected_for,
    reported_reason,
    reported_sensor,
    said_clock,
    said_point_gap,
    said_short_blocks,
    said_without_sensors,
    set_transits,
    settled_reading,
    shown_aspects,
    stamp,
    supply,
    taken,
    timed_pass,
    unknown_sensors,
    wanted_clock,
    wanted_driving,
    wanted_entry,
    wanted_function,
    wanted_momentum,
    wanted_power,
    wanted_record,
    wanted_rename,
    wanted_reorder,
    wanted_repeat,
    wanted_settings,
    wanted_start,
    wanted_stop,
    wanted_take,
    wanted_throttle,
    wanted_timetable,
)
from tc49.lib.rejection import Reason
from tc49.lib.timetable import Entry


def test_a_well_formed_payload_reads_as_the_gesture_it_names() -> None:
    """The two fields a gesture is: which train, and the arrival ends it is
    wanted at. A request carries them too, alongside what the scheduler adds."""
    assert gesture({"train": "freight_1", "dest": ["dn_e.A", "dn_e.B"]}) == Gesture(
        "freight_1", ("dn_e.A", "dn_e.B")
    )


def test_a_payload_naming_no_gesture_reads_as_none() -> None:
    """Every shape either app refuses today, refused in the one place both
    now read: the answer is None and never an exception (ADR-0034)."""
    refused: list[object] = [
        "freight_1 to yard_e",  # not an object at all
        ["freight_1", ["yard_e.A"]],  # nor a list of its fields
        {"dest": ["yard_e.A"]},  # no train
        {"train": "freight_1"},  # no arrival ends
        {"train": None, "dest": ["yard_e.A"]},  # a train that is not a name
        {"train": "freight_1", "dest": "yard_e.A"},  # one end, not a set of them
        {"train": "freight_1", "dest": ["yard_e.A", 7]},  # not all ends
    ]
    for payload in refused:
        assert gesture(payload) is None, payload


def test_a_reversal_reads_as_the_train_it_names() -> None:
    """A train is the whole payload: turning around at rest moves nothing, so
    there is no destination and no departure end to state (#124)."""
    assert named_train({"train": "freight_1"}) == "freight_1"
    assert named_train({"train": "freight_1", "dest": ["yard_e.A"]}) == "freight_1"


def test_a_payload_naming_no_reversal_reads_as_none() -> None:
    refused: list[object] = [
        "freight_1",  # not an object at all
        ["freight_1"],  # nor a list of its fields
        {},  # no train
        {"train": None},  # a train that is not a name
        {"train": 7},
    ]
    for payload in refused:
        assert named_train(payload) is None, payload


def test_a_granted_move_reads_as_the_train_the_transit_and_the_block() -> None:
    """The three fields a consumer of the grant acts on. The transit stays
    qualified: splitting it is the dispatcher's and reading the end it crosses is
    the layout's, and neither is a question about the payload."""
    assert grant(
        {
            "id": "freight_1-1",
            "train": "freight_1",
            "transit": "west_ladder.to_dn",
            "into": "dn_w",
            "aspect": "clear",
        }
    ) == Grant("freight_1", "west_ladder.to_dn", "dn_w")


def test_a_payload_naming_no_granted_move_reads_as_none() -> None:
    """An announcement is read exactly as a gesture is: the bus does not
    authenticate a publisher, so a frame claiming to be the dispatcher's is
    read and never trusted (BUS.md, rule 4)."""
    refused: list[object] = [
        "freight_1 into dn_w",  # not an object at all
        ["freight_1", "west_ladder.to_dn", "dn_w"],  # nor a list of its fields
        {"transit": "west_ladder.to_dn", "into": "dn_w"},  # no train
        {"train": "freight_1", "into": "dn_w"},  # no transit
        {"train": "freight_1", "transit": "west_ladder.to_dn"},  # no block entered
        {"train": "freight_1", "transit": None, "into": "dn_w"},
        {"train": "freight_1", "transit": "west_ladder.to_dn", "into": 7},
    ]
    for payload in refused:
        assert grant(payload) is None, payload


def test_the_aspect_a_grant_shows_reads_beside_the_move_it_authorises() -> None:
    """The field beside the three, read on its own so that a
    scheduler wanting only the facing is not made to care about it (#283).

    Every aspect reads, `stop` included: what a name is worth is the
    reader's and not this reading's, and a payload holds names.
    """
    granted = {
        "id": "freight_1-1",
        "train": "freight_1",
        "transit": "west_ladder.to_dn",
        "into": "dn_w",
    }
    for aspect in ("clear", "caution", "stop", "unheard_of"):
        assert granted_aspect({**granted, "aspect": aspect}) == aspect


def test_a_payload_showing_no_aspect_reads_as_none() -> None:
    """A grant is still a grant with an unreadable aspect — `grant` reads the
    three names off the last of these."""
    refused: list[object] = [
        "clear",  # not an object at all
        ["clear"],
        {},
        {"aspect": None},
        {"aspect": 1.0},
        {"aspect": ["clear"]},
        {"train": "freight_1", "transit": "west_ladder.to_dn", "into": "dn_w"},
    ]
    for payload in refused:
        assert granted_aspect(payload) is None, payload


def test_a_chosen_route_reads_as_the_id_and_the_names_in_order() -> None:
    """The alternating sequence, whole and unexamined: which of it a consumer
    needs is its own, and a single block is the degenerate already-there
    case."""
    assert chosen(
        {
            "id": "freight_1-1",
            "route": ["yard_w", "west_ladder.to_dn", "dn_w"],
            "k_tried": 2,
        }
    ) == Chosen("freight_1-1", ("yard_w", "west_ladder.to_dn", "dn_w"))
    assert chosen({"id": "freight_1-1", "route": ["yard_w"], "k_tried": 0}) == Chosen(
        "freight_1-1", ("yard_w",)
    )


def test_a_payload_naming_no_chosen_route_reads_as_none() -> None:
    """Whether the names name anything, and whether they alternate, are the
    layout's questions and the chooser's: a reader that asked them would be
    re-deriving the route rather than reading it."""
    refused: list[object] = [
        "yard_w",  # not an object at all
        {"route": ["yard_w"]},  # no id to correlate by
        {"id": "", "route": ["yard_w"]},  # nor an id that says anything
        {"id": "freight_1-1"},  # no route
        {"id": "freight_1-1", "route": "yard_w"},  # one name, not a sequence
        {"id": "freight_1-1", "route": ["yard_w", 7]},  # not all names
    ]
    for payload in refused:
        assert chosen(payload) is None, payload


def test_a_moving_row_reads_as_the_boolean_it_states() -> None:
    """`state/moving` is true while any train is crossing, and
    `layout` reads it to end a drain (ADR-0078)."""
    assert moving({"at": 1.0, "moving": True})
    assert not moving({"at": 1.0, "moving": False})
    assert not moving({"moving": False})


def test_a_moving_row_that_cannot_be_read_reads_as_moving() -> None:
    """A drain ends on nothing moving, so a row nobody can read must not end
    one: cutting the supply under a train strands it (ADR-0062, ADR-0078)."""
    unreadable: list[object] = [
        False,  # not an object at all
        {},  # no moving
        {"moving": None},
        {"moving": 0},  # the int a boolean is not
        {"moving": "false"},
    ]
    for payload in unreadable:
        assert moving(payload), payload


def test_a_power_payload_reads_as_the_value_the_layout_states() -> None:
    """The values of the topic, each read as itself: the dispatcher routes
    only on `on`, and the panel is where the others are told apart. `draining`
    is the supply still on while the moving trains stop (ADR-0078)."""
    assert power({"power": "on"}) == ON
    assert power({"power": "draining"}) == DRAINING
    assert power({"power": "off"}) == OFF


def test_a_power_payload_saying_stopped_reads_as_off() -> None:
    """`stopped`, the emergency stop with the track live, is retired: `off`
    is the emergency stop now (ADR-0078), and a frame still saying `stopped`
    is one this build cannot read, which is `off` (#834)."""
    assert power({"at": 1.0, "power": "stopped"}) == OFF


def test_a_power_payload_that_cannot_be_read_reads_as_off() -> None:
    """The opposite direction from every other reader here, and that is the
    point. A dropped gesture means doing nothing; a dropped power value
    would mean **not holding**, leaving the dispatcher committing over
    track whose state could not be read. So an unreadable payload is one of
    the "anything but `on`" cases the contract already has (DISPATCH.md),
    and `off` is which of them because the dispatcher does not tell them
    apart (#175)."""
    unreadable: list[object] = [
        "off",  # not an object at all
        ["off"],  # nor a list of its fields
        {},  # no power
        {"power": None},
        {"power": 42},  # not a string
        {"power": "sideways"},  # a value outside the closed set
    ]
    for payload in unreadable:
        assert power(payload) == OFF, payload


def test_the_supply_reads_the_two_values_the_hardware_can_report() -> None:
    """The observed row is `on` or `off` and nothing else: a drain leaves the
    rails live, so a publisher under one reports `on`, and that is the truth
    about the supply rather than a gap in what it can see (ADR-0063)."""
    assert supply({"power": "on"}) == ON
    assert supply({"power": "off"}) == OFF
    assert supply({"power": "off", "reason": "no route to host"}) == OFF


def test_the_supply_refuses_an_emergency_stop() -> None:
    """`stopped` is a word the desired half carries and this row does not, so
    a frame stating it states something no hardware can observe, and it is
    refused like any other value outside the closed set. It falls to `off`
    with them, which is the direction a supply that cannot be read must fail
    in (#181)."""
    assert supply({"power": "stopped"}) == OFF


def test_a_supply_payload_that_cannot_be_read_reads_as_off() -> None:
    """The same direction as `power`, and for the same reason: dropping the
    reading would leave the run committing over track whose state could not
    be read."""
    unreadable: list[object] = [
        "off",  # not an object at all
        ["off"],  # nor a list of its fields
        {},  # no power
        {"power": None},
        {"power": 42},  # not a string
        {"power": "sideways"},  # a value outside the closed set
    ]
    for payload in unreadable:
        assert supply(payload) == OFF, payload


def test_a_driving_mode_reads_as_the_value_the_layout_states() -> None:
    """The railroad's one driving mode, each value read as itself
    (ADR-0079)."""
    assert driving({"driving": "manual"}) == MANUAL
    assert driving({"driving": "automatic"}) == AUTOMATIC


def test_a_driving_mode_that_cannot_be_read_reads_as_manual() -> None:
    """The mode the railroad comes up in (ADR-0079). Reading `automatic`
    into a frame that could not be read would have `layout` drive trains
    nobody said it could; under `manual` a train no throttle holds stands."""
    unreadable: list[object] = [
        "automatic",  # not an object at all
        ["automatic"],  # nor a list of its fields
        {},  # no driving
        {"driving": None},
        {"driving": 1},  # not a string
        {"driving": "AUTOMATIC"},  # a value outside the closed set
    ]
    for payload in unreadable:
        assert driving(payload) == MANUAL, payload


def test_a_driving_gesture_reads_as_the_mode_it_asks_for() -> None:
    """The same closed set in the command direction, accepted at any
    power."""
    assert wanted_driving({"driving": "manual"}) == MANUAL
    assert wanted_driving({"driving": "automatic"}) == AUTOMATIC


def test_a_driving_gesture_that_cannot_be_read_is_dropped() -> None:
    """A gesture, so dropped like every other one: `layout` changes the
    mode only on a word a page actually wrote."""
    refused: list[object] = [
        "manual",  # not an object at all
        ["manual"],  # nor a list of its fields
        {},  # no driving
        {"driving": None},
        {"driving": 1},  # not a string
        {"driving": "Manual"},  # a value outside the closed set
        {"mode": "manual"},  # the per-train field, not this one
    ]
    for payload in refused:
        assert wanted_driving(payload) is None, payload


def test_a_clock_gesture_reads_as_the_time_and_speed_up_it_asks_for() -> None:
    """A time, a speed-up, or both (ADR-0090, decision 2); a field left out
    leaves that part of the clock as it is. A time has no upper limit."""
    assert wanted_clock({"time": 0}) == ClockSet(time=0, speed_up=None)
    assert wanted_clock({"time": 86399}) == ClockSet(time=86399, speed_up=None)
    assert wanted_clock({"time": 86400}) == ClockSet(time=86400, speed_up=None)
    assert wanted_clock({"time": 90000}) == ClockSet(time=90000, speed_up=None)
    assert wanted_clock({"speed_up": 8}) == ClockSet(time=None, speed_up=8.0)
    assert wanted_clock({"speed_up": 0.5}) == ClockSet(time=None, speed_up=0.5)
    assert wanted_clock({"time": 3600, "speed_up": 4}) == ClockSet(3600, 4.0)


def test_a_clock_gesture_that_cannot_be_read_is_dropped() -> None:
    """Neither field, or either out of range, and the whole gesture goes: a
    good time beside a bad speed-up is not half taken."""
    refused: list[object] = [
        "08:00",  # not an object at all
        {},  # neither field
        {"time": None},
        {"time": -1},  # before midnight of day 0
        {"time": 3600.5},  # not whole seconds
        {"time": "3600"},  # not a number
        {"time": True},  # a bool is not an integer here
        {"speed_up": 0},  # not greater than 0
        {"speed_up": -2},
        {"speed_up": float("nan")},
        {"speed_up": float("inf")},
        {"speed_up": "8"},
        {"speed_up": True},
        {"time": 3600, "speed_up": 0},  # one bad field fails both
        {"time": -1, "speed_up": 8},
    ]
    for payload in refused:
        assert wanted_clock(payload) is None, payload


def test_a_settings_gesture_reads_as_the_fields_it_sets() -> None:
    """The point gap, the throttle silence or any of them; a field left out
    keeps its value (#1131)."""
    assert wanted_settings({"point_gap": 1.5}) == SettingsWanted(point_gap=1.5)
    assert wanted_settings({"point_gap": 0}) == SettingsWanted(point_gap=0.0)
    assert wanted_settings({"throttle_silence": 2}) == SettingsWanted(
        throttle_silence=2.0
    )
    assert wanted_settings({"point_gap": 5, "throttle_silence": 60}) == SettingsWanted(
        point_gap=5.0, throttle_silence=60.0
    )
    assert wanted_settings({"sensor_silence": 2}) == SettingsWanted(sensor_silence=2.0)
    assert wanted_settings({"sensor_silence": 60}) == SettingsWanted(
        sensor_silence=60.0
    )
    assert wanted_settings({"arrival_allowance": 5}) == SettingsWanted(
        arrival_allowance=5.0
    )
    assert wanted_settings({"arrival_allowance": 600}) == SettingsWanted(
        arrival_allowance=600.0
    )
    assert wanted_settings({"confirm_time": 0}) == SettingsWanted(confirm_time=0.0)
    assert wanted_settings({"confirm_time": 5}) == SettingsWanted(confirm_time=5.0)
    assert wanted_settings({"clear_hold": 0}) == SettingsWanted(clear_hold=0.0)
    assert wanted_settings({"clear_hold": 5}) == SettingsWanted(clear_hold=5.0)
    assert wanted_settings({"confirm_time": 0.3, "clear_hold": 1}) == SettingsWanted(
        confirm_time=0.3, clear_hold=1.0
    )
    assert wanted_settings({"short_blocks": True}) == SettingsWanted(short_blocks=True)
    assert wanted_settings({"short_blocks": False}) == SettingsWanted(
        short_blocks=False
    )
    assert wanted_settings({"point_gap": 1, "short_blocks": True}) == SettingsWanted(
        point_gap=1.0, short_blocks=True
    )
    assert wanted_settings({"without_sensors": True}) == SettingsWanted(
        without_sensors=True
    )
    assert wanted_settings({"without_sensors": False}) == SettingsWanted(
        without_sensors=False
    )
    assert wanted_settings({"scale": "H0"}) == SettingsWanted(scale="H0")
    assert wanted_settings({"scale": "0"}) == SettingsWanted(scale="0")


def test_a_settings_gesture_that_cannot_be_read_is_dropped() -> None:
    """None of the nine fields, an unknown field, or any value out of
    range, and the whole gesture goes: a good gap beside a bad silence is
    not half taken (#1131)."""
    refused: list[object] = [
        [1],  # not an object at all
        {},  # none of the nine
        {"gap": 1},  # an unknown field alone
        {"point_gap": 1, "colour": "red"},  # an unknown field beside a good one
        {"point_gap": -0.5},
        {"point_gap": 5.5},
        {"point_gap": True},
        {"point_gap": None},
        {"speeds": {"clear": 60, "caution": 30}},  # no field since #1666
        {"point_gap": 1, "speeds": {"clear": 60}},  # beside a good one
        {"throttle_silence": 1},  # shorter than a throttle's heartbeat
        {"throttle_silence": 61},
        {"throttle_silence": float("inf")},
        {"throttle_silence": "5"},
        {"throttle_silence": False},
        {"point_gap": 1, "throttle_silence": 100},  # one bad field fails all
        {"sensor_silence": 1},  # one missed report is not a failure
        {"sensor_silence": 61},
        {"sensor_silence": float("nan")},
        {"sensor_silence": "3"},
        {"sensor_silence": True},
        {"sensor_silence": None},
        {"throttle_silence": 5, "sensor_silence": 100},  # one bad field fails all
        {"arrival_allowance": 4},  # shorter than any move
        {"arrival_allowance": 601},
        {"arrival_allowance": float("nan")},
        {"arrival_allowance": "60"},
        {"arrival_allowance": True},
        {"arrival_allowance": None},
        {"sensor_silence": 3, "arrival_allowance": 601},  # one bad field fails all
        {"confirm_time": -0.1},
        {"confirm_time": 5.1},
        {"confirm_time": True},
        {"confirm_time": "0.3"},
        {"confirm_time": float("nan")},
        {"clear_hold": -0.1},
        {"clear_hold": 5.1},
        {"clear_hold": True},
        {"clear_hold": "1"},
        {"clear_hold": float("nan")},
        {"point_gap": 1, "clear_hold": 5.1},  # one bad field fails all
        {"short_blocks": 0},  # a number is no bool
        {"short_blocks": 1},
        {"short_blocks": "true"},
        {"short_blocks": None},
        {"point_gap": 1, "short_blocks": 1},  # one bad field fails all
        {"without_sensors": 0},  # a number is no bool
        {"without_sensors": 1},
        {"without_sensors": "true"},
        {"without_sensors": None},
        {"point_gap": 1, "without_sensors": 1},  # one bad field fails all
        {"scale": 0},  # a number is no scale
        {"scale": 1},
        {"scale": "HO"},
        {"scale": None},
        {"scale": True},
        {"point_gap": 1, "scale": "HO"},  # one bad field fails all
    ]
    for payload in refused:
        assert wanted_settings(payload) is None, payload


def test_the_settings_row_reads_as_the_short_blocks_it_says() -> None:
    """`true` or `false`, and None for a row without the field or with one
    that is no bool (#1286)."""
    row = {"at": 3.0, "point_gap": 0.5}
    assert said_short_blocks({**row, "short_blocks": True}) is True
    assert said_short_blocks({**row, "short_blocks": False}) is False
    refused: list[object] = [
        "not a row",
        row,  # no short_blocks
        {**row, "short_blocks": 1},
        {**row, "short_blocks": 0},
        {**row, "short_blocks": "true"},
        {**row, "short_blocks": None},
    ]
    for payload in refused:
        assert said_short_blocks(payload) is None, payload


def test_the_settings_row_reads_as_the_without_sensors_it_says() -> None:
    """`true` or `false`, and None for a row without the field or with one
    that is no bool (#1316)."""
    row = {"at": 3.0, "point_gap": 0.5, "short_blocks": False}
    assert said_without_sensors({**row, "without_sensors": True}) is True
    assert said_without_sensors({**row, "without_sensors": False}) is False
    assert said_without_sensors(row) is None
    assert said_without_sensors({**row, "without_sensors": 1}) is None


def test_the_settings_row_reads_as_the_point_gap_it_says() -> None:
    """A gap from 0 to the longest a person may set, and None for a row
    without the field or with one that is no gap (#1427)."""
    row = {"at": 3.0, "short_blocks": False, "without_sensors": False}
    assert said_point_gap({**row, "point_gap": 0.5}) == 0.5
    assert said_point_gap({**row, "point_gap": 0}) == 0.0
    refused: list[object] = [
        "not a row",
        row,  # no point_gap
        {**row, "point_gap": -0.5},
        {**row, "point_gap": 60},
        {**row, "point_gap": True},
        {**row, "point_gap": "0.5"},
        {**row, "point_gap": float("nan")},
    ]
    for payload in refused:
        assert said_point_gap(payload) is None, payload


def test_the_wanted_supply_reads_as_the_value_it_asks_for() -> None:
    """`wanted/track` asks a translator for the supply on or off (ADR-0051):
    a drain keeps it on, so `draining` is never written there."""
    assert commanded_power({"power": "on"}) == ON
    assert commanded_power({"power": "off"}) == OFF


def test_a_power_gesture_that_cannot_be_read_is_dropped() -> None:
    """The other direction from the reading of the same axis, and the reason
    is which way a failure falls: an unreadable *reading* must hold the run,
    so it answers `off`, while an unreadable *command* answering `off` would
    cut the supply on a malformed frame — `layout` writing `off` of its own
    accord, which it never does (#287)."""
    refused: list[object] = [
        "on",  # not an object at all
        ["on"],  # nor a list of its fields
        {},  # no power
        {"power": None},
        {"power": 1},  # not a string
        {"power": "ON"},  # a value outside the closed set
        {"power": "stopped"},  # retired (ADR-0078, #834)
        {"power": "draining"},  # a person's word, not a translator's
    ]
    for payload in refused:
        assert commanded_power(payload) is None, payload


def test_a_power_press_reads_as_the_word_it_asks_for() -> None:
    """The three words of the one switch on `power_wanted` (ADR-0078): the
    supply on, a drain, and the supply removed at once."""
    assert wanted_power({"power": "on"}) == ON
    assert wanted_power({"power": "draining"}) == DRAINING
    assert wanted_power({"power": "off"}) == OFF


def test_a_power_press_that_cannot_be_read_is_dropped() -> None:
    """Dropped and never taken for `off`, for `commanded_power`'s reason, and
    `stopped` with the rest: the emergency stop with the track live is the
    word ADR-0078 retires, and `off` is the emergency stop now."""
    refused: list[object] = [
        "on",  # not an object at all
        {},  # no power
        {"power": None},
        {"power": 1},  # not a string
        {"power": "ON"},  # a value outside the closed set
        {"power": "stopped"},  # retired from the press (ADR-0078)
        {"run": "draining"},  # the run's field, not this one
    ]
    for payload in refused:
        assert wanted_power(payload) is None, payload


def test_a_throttle_gesture_reads_as_the_train_and_the_signed_speed() -> None:
    """Signed for the train and not for a locomotive: positive is the way the
    train points, and which decoder that reaches is `layout`'s."""
    assert wanted_throttle({"train": "freight_1", "speed": 100}) == Throttle(
        "freight_1", 100.0
    )
    assert wanted_throttle({"train": "freight_1", "speed": -60}) == Throttle(
        "freight_1", -60.0
    )


def test_a_throttle_gesture_reads_the_throttle_that_turns_it() -> None:
    """The id of the throttle turning the lever, which `layout` compares with
    the one holding the train (ADR-0079)."""
    assert wanted_throttle(
        {"train": "freight_1", "speed": 100, "throttle": "k3x9"}
    ) == Throttle("freight_1", 100.0, "k3x9")


def test_a_throttle_gesture_without_a_throttle_reads_as_naming_none() -> None:
    """`throttle` may be absent, and an unreadable one reads as absent: the
    reader keeps the train and the speed, and whether a frame naming no
    throttle is dropped is `layout`'s (#825)."""
    for payload in [
        {"train": "freight_1", "speed": 100},
        {"train": "freight_1", "speed": 100, "throttle": None},
        {"train": "freight_1", "speed": 100, "throttle": ""},
        {"train": "freight_1", "speed": 100, "throttle": 7},
    ]:
        assert wanted_throttle(payload) == Throttle("freight_1", 100.0), payload
    assert Throttle("freight_1", 100.0).throttle is None


def test_a_throttle_gesture_reads_at_once_false_where_absent() -> None:
    """`at_once` is optional, `false` where absent (#1851)."""
    assert wanted_throttle({"train": "freight_1", "speed": 0}) == Throttle(
        "freight_1", 0.0
    )
    assert Throttle("freight_1", 0.0).at_once is False
    assert wanted_throttle(
        {"train": "freight_1", "speed": 0, "at_once": True}
    ) == Throttle("freight_1", 0.0, at_once=True)
    assert wanted_throttle(
        {"train": "freight_1", "speed": 0, "at_once": False}
    ) == Throttle("freight_1", 0.0)


def test_a_throttle_gesture_whose_at_once_is_not_a_boolean_reads_as_none() -> None:
    for at_once in [None, 1, 0, "true", [True]]:
        payload = {"train": "freight_1", "speed": 0, "at_once": at_once}
        assert wanted_throttle(payload) is None, payload


def test_a_throttle_gesture_reads_braking_false_where_absent() -> None:
    """`braking` is optional, `false` where absent (#1913)."""
    frame = {"train": "freight_1", "speed": 40}
    braked = Throttle("freight_1", 40.0, braking=True)
    assert wanted_throttle(frame) == Throttle("freight_1", 40.0, braking=False)
    assert wanted_throttle({**frame, "braking": True}) == braked
    assert wanted_throttle({**frame, "braking": False}) == wanted_throttle(frame)


def test_a_throttle_gesture_whose_braking_is_not_a_boolean_reads_as_none() -> None:
    for braking in [None, 1, 0, "true", [True]]:
        payload = {"train": "freight_1", "speed": 40, "braking": braking}
        assert wanted_throttle(payload) is None, payload


def test_a_throttle_gesture_reads_shunting_false_where_absent() -> None:
    """`shunting` is optional, `false` where absent (#1914)."""
    frame = {"train": "freight_1", "speed": 20}
    shunted = Throttle("freight_1", 20.0, shunting=True)
    assert wanted_throttle(frame) == Throttle("freight_1", 20.0, shunting=False)
    assert wanted_throttle({**frame, "shunting": True}) == shunted
    assert wanted_throttle({**frame, "shunting": False}) == wanted_throttle(frame)


def test_a_throttle_gesture_whose_shunting_is_not_a_boolean_reads_as_none() -> None:
    for shunting in [None, 1, 0, "true", [True]]:
        payload = {"train": "freight_1", "speed": 20, "shunting": shunting}
        assert wanted_throttle(payload) is None, payload


def test_a_payload_turning_no_throttle_reads_as_none() -> None:
    """A throttle is a speed, so a frame that states none turns nothing and
    there is nothing left to act on."""
    refused: list[object] = [
        None,
        0.4,  # not an object
        {"speed": 0.4},  # no train
        {"train": "freight_1"},  # no speed
        {"train": "freight_1", "speed": None},
        {"train": "freight_1", "speed": True},  # a boolean is not a speed
        {"train": "freight_1", "speed": "0.4"},  # nor a string
    ]
    for payload in refused:
        assert wanted_throttle(payload) is None, payload


TUNED: dict[str, object] = {
    "train": "freight_1",
    "throttle": "k3x9",
    "acceleration": 10,
    "deceleration": 30,
    "full_power_speed": 40,
}
"""A tuning of all three values by the throttle holding `freight_1`."""


def test_a_tuning_reads_as_the_two_rates_and_the_full_power_speed() -> None:
    assert wanted_momentum(TUNED) == Tuning("freight_1", "k3x9", 10.0, 30.0, 40.0)


def test_a_tuning_without_a_good_full_power_speed_reads_as_none() -> None:
    """The full-power speed is required, a number above 0 and at most
    500 km/h, as the two rates are (#1577)."""
    without = {key: value for key, value in TUNED.items() if key != "full_power_speed"}
    refused: list[object] = [
        without,
        {**TUNED, "full_power_speed": 0},
        {**TUNED, "full_power_speed": 501},
        {**TUNED, "full_power_speed": True},
        {**TUNED, "full_power_speed": "40"},
    ]
    for payload in refused:
        assert wanted_momentum(payload) is None, payload


def test_a_take_reads_as_the_train_and_the_throttle_taking_it() -> None:
    """A throttle names itself by the id its page minted (ADR-0079)."""
    assert wanted_take({"train": "freight_1", "throttle": "k3x9"}) == Take(
        "freight_1", "k3x9"
    )


def test_a_take_naming_null_releases_the_train() -> None:
    """`null` is the release, whoever holds the train: the force release a
    panel makes is the same frame."""
    assert wanted_take({"train": "freight_1", "throttle": None}) == Take(
        "freight_1", None
    )


def test_a_take_that_cannot_be_read_is_dropped() -> None:
    """A **missing** `throttle` fails the read and an explicit `null`
    succeeds, the rule `wanted_mode` keeps on its `train`: releasing a train
    out of a person's hands is too much to read into a frame that lost a
    field on the way."""
    refused: list[object] = [
        None,
        "freight_1",  # not an object
        {"throttle": "k3x9"},  # no train
        {"train": None, "throttle": "k3x9"},  # no train either
        {"train": 1, "throttle": "k3x9"},  # not a name
        {"train": "freight_1"},  # no throttle: not a release
        {"train": "freight_1", "throttle": ""},  # an id is non-empty
        {"train": "freight_1", "throttle": 7},  # not a string
    ]
    for payload in refused:
        assert wanted_take(payload) is None, payload


def test_a_function_press_reads_as_the_train_throttle_name_and_bit() -> None:
    """A throttle switches one of its train's functions by the name the
    catalogue gives it (#849)."""
    assert wanted_function(
        {"train": "freight_1", "throttle": "k3x9", "function": "headlights", "on": True}
    ) == Switch("freight_1", "k3x9", "headlights", True)
    assert wanted_function(
        {"train": "freight_1", "throttle": "k3x9", "function": "horn", "on": False}
    ) == Switch("freight_1", "k3x9", "horn", False)


def test_a_function_press_that_cannot_be_read_is_dropped() -> None:
    """Every field is required: a press names the throttle holding the
    train, the function by a name, and the bit as a boolean."""
    whole: dict[str, object] = {
        "train": "freight_1",
        "throttle": "k3x9",
        "function": "headlights",
        "on": True,
    }

    def without(field: str) -> dict[str, object]:
        return {key: value for key, value in whole.items() if key != field}

    refused: list[object] = [
        None,
        "freight_1",  # not an object
        without("train"),
        {**whole, "train": 1},
        without("throttle"),
        {**whole, "throttle": None},
        {**whole, "throttle": ""},
        without("function"),
        {**whole, "function": ""},
        {**whole, "function": 0},  # a name, not a number
        without("on"),
        {**whole, "on": "on"},
        {**whole, "on": 1},
        {**whole, "on": None},
    ]
    for payload in refused:
        assert wanted_function(payload) is None, payload


def test_a_throttle_alive_reads_as_the_throttle_it_names() -> None:
    """Once a second from every throttle holding a train (ADR-0079)."""
    assert alive_throttle({"throttle": "k3x9"}) == "k3x9"


def test_a_throttle_alive_that_cannot_be_read_is_dropped() -> None:
    """Dropped, which costs the throttle nothing it can notice: the next one
    arrives a second later, well inside the 5 s `layout` waits."""
    refused: list[object] = [None, "k3x9", {}, {"throttle": None}, {"throttle": ""}]
    for payload in refused:
        assert alive_throttle(payload) is None, payload


def test_taken_reads_as_the_throttle_holding_each_train() -> None:
    """A map of train to throttle id: a train it does not name, no throttle
    holds."""
    assert taken({"at": 1.0, "taken": {"freight_1": "k3x9", "local": "p2"}}) == {
        "freight_1": "k3x9",
        "local": "p2",
    }
    assert taken({"at": 1.0, "taken": {}}) == {}


def test_taken_is_read_an_entry_at_a_time() -> None:
    """An unreadable entry costs its own train and nobody else's, and a
    payload that cannot be read at all holds nothing — what `layout` starts
    with."""
    assert taken(
        {"taken": {"freight_1": "k3x9", "local": None, "yard": "", "x": 7}}
    ) == {"freight_1": "k3x9"}
    for payload in [None, "k3x9", {}, {"taken": None}, {"taken": ["freight_1"]}]:
        assert taken(payload) == {}, payload


def test_a_sensor_report_reads_as_the_level_the_detector_states() -> None:
    """Presence is a level and a report states one of three words for it. What
    a block's two of them become is `layout`'s fold (#288)."""
    for level in ("occupied", "clear", "unknown"):
        assert detected({"addr": "up_w.B", "occupancy": level}) == level


def test_a_sensor_report_that_cannot_be_read_says_nothing_of_that_end() -> None:
    """The third reader that answers a value rather than None, falling the way
    its own axis does: `unknown` is what the contract calls no information, and
    a frame that cannot be read carries none (#181, #288)."""
    refused: list[object] = [
        None,  # no payload at all
        "occupied",  # not an object either
        ["occupied"],  # nor a list of its fields
        {},  # no occupancy
        {"addr": "up_w.B"},  # addressed and silent
        {"addr": "up_w.B", "occupancy": None},
        {"addr": "up_w.B", "occupancy": "OCCUPIED"},  # not the contract's word
        {"addr": "up_w.B", "occupancy": True},
    ]
    for payload in refused:
        assert detected(payload) == "unknown", payload


def test_a_report_names_a_sensor_or_it_is_about_nothing() -> None:
    """`<block>.<end>`, and a block has two ends. Whether this railroad has
    the block is not this reader's to ask."""
    assert reported_sensor({"addr": "up_w.B", "occupancy": "clear"}) == "up_w.B"
    refused: list[object] = [
        None,
        "up_w.B",
        {},
        {"addr": None},
        {"addr": 7},
        {"addr": ""},
        {"addr": "up_w"},
        {"addr": ".A"},
        {"addr": "up_w."},
        {"addr": "up_w.C"},
    ]
    for payload in refused:
        assert reported_sensor(payload) is None, payload


def test_the_unknown_sensors_row_reads_as_the_sensors_it_lists() -> None:
    """The reason and whether it ever reported are a person's, so only the
    sensor is read, and an entry that cannot be read is the whole row dropped:
    half a list would put a block back in use nobody heard from."""
    entry = {"sensor": "up_w.B", "reason": "no report since start", "reported": False}
    assert unknown_sensors({"at": 1.0, "sensors": [entry]}) == {"up_w.B"}
    assert unknown_sensors({"sensors": []}) == frozenset()
    refused: list[object] = [
        None,
        "up_w.B",
        {},
        {"sensors": None},
        {"sensors": "up_w.B"},
        {"sensors": ["up_w.B"]},
        {"sensors": [{}]},
        {"sensors": [{"sensor": 7}]},
        {"sensors": [{"sensor": "up_w"}]},
        {"sensors": [entry, {"sensor": "up_w.C"}]},
    ]
    for payload in refused:
        assert unknown_sensors(payload) is None, payload


def test_the_overdue_row_reads_as_the_trains_it_lists() -> None:
    """`into` and `reason` are the page's, so only the train is read, and an
    entry that names no train is the whole row dropped, as on
    `state/unknown_sensors` (#1189)."""
    entry = {"train": "freight_1", "into": "dn_e", "reason": "no arrival for 60 s"}
    assert overdue({"trains": [entry]}) == {"freight_1"}
    assert overdue({"trains": []}) == frozenset()
    refused: list[object] = [
        None,
        {},
        {"trains": None},
        {"trains": ["freight_1"]},
        {"trains": [{}]},
        {"trains": [{"train": 7}]},
        {"trains": [{"train": ""}]},
        {"trains": [entry, {"train": 7}]},
    ]
    for payload in refused:
        assert overdue(payload) is None, payload


def test_the_set_row_reads_as_the_transits_it_lists() -> None:
    """All of it or none, as `state/overdue` is: one entry that is not a
    transit id drops the whole row (#1425)."""
    listed = ["crossover.up_to_dn", "west_ladder.to_dn"]
    assert set_transits({"transits": listed}) == set(listed)
    assert set_transits({"transits": []}) == frozenset()
    refused: list[object] = [
        None,
        {},
        {"transits": None},
        {"transits": "crossover.up_to_dn"},
        {"transits": [*listed, ""]},
        {"transits": [*listed, 3]},
        {"transits": [*listed, None]},
    ]
    for payload in refused:
        assert set_transits(payload) is None, payload


def test_a_reason_is_read_where_one_is_given_and_never_demanded() -> None:
    """Free text for a person, optional, and only ever beside `unknown`:
    nothing branches on it, so a reason that is not a string is no reason."""
    assert reported_reason({"occupancy": "unknown", "reason": "not calibrated"}) == (
        "not calibrated"
    )
    for payload in (None, "why", {}, {"occupancy": "unknown"}, {"reason": 7}):
        assert reported_reason(payload) is None, payload


def test_a_placement_reads_as_the_train_and_the_block_it_names() -> None:
    """Where a train actually stands, said by the person who can see it. No
    facing: the gesture names a train and a block, and `reversal_wanted` is
    the correction if it lands the wrong way round (#152)."""
    assert placement({"train": "freight_1", "block": "up_w"}) == Placement(
        "freight_1", "up_w"
    )


def test_a_null_block_is_a_train_off_the_layout() -> None:
    """One gesture in two directions: nowhere is one of the places a train can
    be said to be, and an explicit `null` is how a page says it (ADR-0039)."""
    assert placement({"train": "freight_1", "block": None}) == Placement(
        "freight_1", None
    )


def test_a_payload_naming_no_placement_reads_as_none() -> None:
    refused: list[object] = [
        "freight_1 in up_w",  # not an object at all
        ["freight_1", "up_w"],  # nor a list of its fields
        {"block": "up_w"},  # no train
        # A frame that lost the key: not a train taken off the layout, which
        # is what makes the key's presence load-bearing here.
        {"train": "freight_1"},
        {"train": 7, "block": "up_w"},
        {"train": "freight_1", "block": ["up_w"]},
    ]
    for payload in refused:
        assert placement(payload) is None, payload


PASS: dict[str, object] = {
    "train": "freight",
    "block": "b",
    "entry": "b.A",
    "seconds": 4.25,
    "length": 1000,
    "cars": 4,
    "addr": "11",
    "fraction": -0.3,
}
"""A pass `layout` timed, as it publishes one (rails49/.github#90)."""


def test_a_pass_timed_reads_as_the_pass_it_states() -> None:
    """As published and as a broker hands it over. The fraction is signed as
    it was written to the locomotive, so a negative one reads negative."""
    read = TimedPass("freight", "b", "b.A", 4.25, 1000, 4, "11", -0.3)
    assert timed_pass(PASS) == read
    assert timed_pass(json.loads(json.dumps(PASS))) == read
    assert timed_pass({**PASS, "entry": "b.B", "fraction": 0.3}) == TimedPass(
        "freight", "b", "b.B", 4.25, 1000, 4, "11", 0.3
    )


@pytest.mark.parametrize(
    "payload",
    [
        "freight through b",  # not an object
        {**PASS, "train": ""},
        {**PASS, "entry": "c.A"},  # an end of another block
        {**PASS, "entry": "b.C"},  # no end of a block
        {**PASS, "seconds": 0},
        {**PASS, "seconds": -1},
        {**PASS, "seconds": float("nan")},
        {**PASS, "seconds": True},
        {**PASS, "length": 0},
        {**PASS, "length": 2.0},  # a whole number is written as one
        {**PASS, "length": True},
        {**PASS, "cars": 0},
        {**PASS, "fraction": 0},
        {**PASS, "fraction": 1.5},
        {**PASS, "fraction": -1.5},
        {**PASS, "fraction": True},
        {**PASS, "addr": 11},  # an address is a string
    ],
)
def test_a_payload_stating_no_pass_reads_as_none(payload: object) -> None:
    assert timed_pass(payload) is None


MOVE_INTO_DN_W: dict[str, object] = {
    "train": "freight_1",
    "connection": "west_ladder",
    "transit": "to_dn",
    "into": "dn_w",
    "last": False,
}
"""A `move` as the dispatcher publishes it, for a request that goes on past
`dn_w`."""


def test_a_command_reads_as_the_train_the_transit_and_the_block_entered() -> None:
    """The command's own shape, which is the grant's with the transit split:
    the connection stands beside a bare transit, and whether the two name
    anything on this railroad is the layout's question and not this one."""
    assert command(MOVE_INTO_DN_W) == Command(
        "freight_1", "west_ladder", "to_dn", "dn_w", False
    )


def test_a_command_reads_whether_the_request_ends_in_the_block_entered() -> None:
    """`last` is whether `into` is the last block of the route of the train's
    request (#1681)."""
    ending = command(MOVE_INTO_DN_W | {"last": True})
    going_on = command(MOVE_INTO_DN_W)

    assert ending is not None and ending.last is True
    assert going_on is not None and going_on.last is False


def test_a_command_names_its_transit_qualified() -> None:
    """The command states the transit bare beside its connection, and the
    layout names it `<connection>.<transit>`: `transit_id` is that name, so a
    binding asking the layout does not put the halves together itself."""
    read = command(MOVE_INTO_DN_W)
    assert read is not None
    assert read.transit_id == "west_ladder.to_dn"


def test_a_command_has_no_speed() -> None:
    """`layout` works out every speed itself (#1659), so a command carries
    the four names, whether the request ends there, and nothing else (#1664,
    #1681)."""
    assert [field.name for field in fields(Command)] == [
        "train",
        "connection",
        "transit",
        "into",
        "last",
    ]


def test_a_payload_commanding_no_move_reads_as_none() -> None:
    """A command is read exactly as an announcement is: `tc49/layout/move`
    names the layout interface because the interface responds to it, and
    anyone at all can publish a frame claiming to be the dispatcher's (BUS.md,
    rule 4). A frame with any of the five fields missing commands none,
    `last` as `into` (#1681)."""
    refused: list[object] = [
        "freight_1 into dn_w",  # not an object at all
        ["freight_1", "west_ladder", "to_dn", "dn_w", False],  # nor a list of fields
        *({**MOVE_INTO_DN_W, key: None} for key in MOVE_INTO_DN_W),
        MOVE_INTO_DN_W | {"connection": ["west_ladder"]},
        MOVE_INTO_DN_W | {"transit": 7},
    ]
    for payload in refused:
        assert command(payload) is None, payload
    for key in MOVE_INTO_DN_W:
        missing = {name: value for name, value in MOVE_INTO_DN_W.items() if name != key}
        assert command(missing) is None, missing


@pytest.mark.parametrize("last", ["true", "false", "", 1, 0, None])
def test_a_command_whose_last_is_not_a_boolean_reads_as_none(last: object) -> None:
    """A frame whose `last` is not a boolean is unreadable and dropped whole,
    as a frame with no `into` is (#1681)."""
    assert command(MOVE_INTO_DN_W | {"last": last}) is None


def test_an_alignment_reads_as_the_transit_it_names_and_the_points_it_carries() -> None:
    """The command that sets the route: a connection, a bare transit and the
    address-and-position pairs the transit's way needs (ADR-0031). The pairs
    are what was read off the layout, so they read back as what the layout
    holds."""
    assert alignment(
        {
            "connection": "crossover",
            "transit": "up_to_dn",
            "points": [
                {"addr": "dccex/12", "position": "thrown", "reported": True},
                {"addr": "dccex/13", "position": "closed", "reported": False},
            ],
        }
    ) == Alignment(
        "crossover",
        "up_to_dn",
        (Point("dccex/12", "thrown", True), Point("dccex/13", "closed")),
    )


def test_an_alignment_needing_nothing_thrown_carries_an_empty_list() -> None:
    """`points` is always stated, `[]` where the way crosses no point: the
    document is quiet and the wire explicit, so an absent list is a frame that
    lost a field rather than a way with nothing to throw."""
    assert alignment({"connection": "j", "transit": "ab", "points": []}) == Alignment(
        "j", "ab", ()
    )


def test_an_alignment_naming_no_transit_is_a_throw_by_hand() -> None:
    """`connection` and `transit` both `null`: the points a person asked for,
    which the dispatcher let through, and no transit to authorise
    (ADR-0068)."""
    assert alignment(
        {
            "connection": None,
            "transit": None,
            "points": [{"addr": "dccex/12", "position": "closed", "reported": False}],
        }
    ) == Alignment(None, None, (Point("dccex/12", "closed"),))


def test_an_alignment_names_its_transit_qualified_and_a_throw_by_hand_none() -> None:
    """The same qualified name `Command.transit_id` gives, and None for a
    throw by hand, which names no transit (ADR-0068)."""
    named = alignment({"connection": "crossover", "transit": "up_to_dn", "points": []})
    assert named is not None
    assert named.transit_id == "crossover.up_to_dn"
    by_hand = alignment(
        {
            "connection": None,
            "transit": None,
            "points": [{"addr": "dccex/12", "position": "closed", "reported": False}],
        }
    )
    assert by_hand is not None
    assert by_hand.transit_id is None


def test_a_pair_that_cannot_be_read_fails_the_whole_alignment() -> None:
    """Unlike a retained map, which is read an entry at a time: an alignment
    is one route, and throwing the points that read while dropping the ones
    that did not would set a way half over and let a `move` onto it."""
    half = {
        "connection": "crossover",
        "transit": "up_to_dn",
        "points": [
            {"addr": "dccex/12", "position": "thrown", "reported": False},
            {"addr": "dccex/13", "reported": False},
        ],
    }
    assert alignment(half) is None


def test_a_point_that_does_not_say_whether_it_is_reported_fails_the_alignment() -> None:
    """`reported` is on every point, `true` or `false` (ADR-0097, decision 5):
    `layout` holds no table of points to look it up in, so a point without
    it, or with one that is not a boolean, is unreadable like any other and
    fails the whole frame."""
    read = {"addr": "dccex/12", "position": "thrown", "reported": False}
    for unread in (
        {"addr": "dccex/13", "position": "thrown"},
        {"addr": "dccex/13", "position": "thrown", "reported": None},
        {"addr": "dccex/13", "position": "thrown", "reported": "true"},
        {"addr": "dccex/13", "position": "thrown", "reported": 1},
    ):
        frame = {"connection": "j", "transit": "ab", "points": [read, unread]}
        assert alignment(frame) is None, unread


def test_a_payload_setting_no_route_reads_as_none() -> None:
    refused: list[object] = [
        "crossover.up_to_dn",  # not an object at all
        ["crossover", "up_to_dn"],  # nor a list of its fields
        {"transit": "up_to_dn", "points": []},  # no connection
        {"connection": "crossover", "points": []},  # no transit
        {"connection": "crossover", "transit": "up_to_dn"},  # no points
        {"connection": "crossover", "transit": "up_to_dn", "points": {}},
        {"connection": "crossover", "transit": 7, "points": []},
        {"connection": None, "transit": "up_to_dn", "points": []},  # half
        {"connection": "crossover", "transit": None, "points": []},  # half
        {"connection": None, "transit": None},  # a throw with no points
        {"connection": "crossover", "transit": "up_to_dn", "points": ["dccex/12"]},
        {
            "connection": "crossover",
            "transit": "up_to_dn",
            "points": [{"addr": 12, "position": "thrown"}],
        },
        {
            "connection": "crossover",
            "transit": "up_to_dn",
            "points": [{"addr": "dccex/12", "position": None}],
        },
    ]
    for payload in refused:
        assert alignment(payload) is None, payload


def test_an_aspects_value_reads_as_the_ends_it_shows() -> None:
    """Every signalled end and what stands at it, the whole picture in one
    value: what a late subscriber is owed on connect."""
    assert shown_aspects(
        {"at": 0.0, "aspects": {"up_w.B": "clear", "dn_w.B": "stop"}}
    ) == {"up_w.B": "clear", "dn_w.B": "stop"}


def test_an_aspect_entry_that_cannot_be_read_loses_that_end_and_no_other() -> None:
    """Read an entry at a time, as a retained facing is: the value is one
    session's whole picture of the signals, so an unreadable entry costs that
    end its aspect and leaves the rest standing."""
    assert shown_aspects({"aspects": {"up_w.B": "clear", "dn_w.B": 3}}) == {
        "up_w.B": "clear"
    }


def test_a_value_showing_no_aspects_at_all_reads_as_none() -> None:
    refused: list[object] = [
        "clear",  # not an object at all
        {},  # no aspects
        {"aspects": None},
        {"aspects": ["up_w.B"]},  # not a map
    ]
    for payload in refused:
        assert shown_aspects(payload) is None, payload


def test_a_link_reads_as_up_only_when_it_says_so() -> None:
    """One question, so a boolean: the railroad has power only while every
    link ever seen is up (#287)."""
    assert link_up({"id": "the shed", "link": "up"})
    assert not link_up({"id": "the shed", "link": "down"})


def test_a_link_that_cannot_be_read_is_not_up() -> None:
    """`power`'s direction on the row beside it (#181): a link a consumer
    cannot read is not one it may call good."""
    unreadable: list[object] = [
        "up",  # not an object at all
        {},  # no link
        {"link": None},
        {"link": "UP"},  # a word from outside the pair
        {"id": "the shed"},
    ]
    for payload in unreadable:
        assert not link_up(payload), payload


def test_a_desired_speed_reads_as_the_fraction_it_states() -> None:
    """A fraction of that locomotive's maximum, signed for direction along
    the track, and an integer is a fraction like any other (#289)."""
    assert desired_speed({"addr": "3", "speed": 0.5}) == 0.5
    assert desired_speed({"addr": "3", "speed": -1.0}) == -1.0
    assert desired_speed({"addr": "3", "speed": 0}) == 0.0


def test_a_desired_speed_past_the_range_is_still_read() -> None:
    """The contract states −1.0 … 1.0 and this reader is about shape: what a
    fraction past a locomotive's maximum is worth is the translator's, there
    being nothing above a maximum to ask for."""
    assert desired_speed({"addr": "3", "speed": 4.0}) == 4.0


def test_a_boolean_is_not_a_speed() -> None:
    """Refused ahead of the numeric read, as a stamp is: JSON `true` is an
    `int` here and would otherwise be full speed forward."""
    assert desired_speed({"addr": "3", "speed": True}) is None
    assert desired_speed({"addr": "3", "speed": False}) is None


def test_a_desired_value_that_cannot_be_read_reads_as_none() -> None:
    """A translator answers nothing — it reports observations — so a frame it
    cannot read is dropped, and one that raised would be taken down by
    whatever published it (rule 4)."""
    unreadable: list[object] = [
        "0.5",  # not an object at all
        {},  # no field
        {"speed": None},
        {"speed": "fast"},
    ]
    for payload in unreadable:
        assert desired_speed(payload) is None, payload


def test_the_two_named_desired_values_read_as_the_names_they_carry() -> None:
    """A position and an aspect are read as names and nothing more: which
    names mean anything is the contract's for a position and a head's wiring
    for an aspect."""
    assert desired_position({"addr": "dccex/5", "position": "thrown"}) == "thrown"
    assert desired_aspect({"addr": "dccex/40", "aspect": "caution"}) == "caution"


def test_a_named_desired_value_that_is_no_name_reads_as_none() -> None:
    unreadable: list[object] = ["thrown", {}, {"position": None}, {"position": 5}]
    for payload in unreadable:
        assert desired_position(payload) is None, payload
    assert desired_aspect({"addr": "dccex/40"}) is None


def test_an_observed_position_is_one_a_point_can_be_in() -> None:
    """`layout` stops a train on a `device/point` naming another position
    (ADR-0097), so a word no way asks for is no report at all."""
    assert observed_position({"addr": "12", "position": "closed"}) == "closed"
    assert observed_position({"addr": "12", "position": "thrown"}) == "thrown"
    unreadable: list[object] = [
        "thrown",
        {},
        {"position": None},
        {"position": "reverse"},
    ]
    for payload in unreadable:
        assert observed_position(payload) is None, payload


def test_a_desired_function_is_a_boolean_and_a_word_is_no_value() -> None:
    """A function is one bit on the wire wherever it was checked, so the row
    carries the bit (ADR-0063). The strings `off` and `on` are read as
    nothing at all, here rather than at each translator."""
    assert desired_function({"addr": "3", "function": "2", "value": True}) is True
    assert desired_function({"addr": "3", "function": "2", "value": False}) is False
    unreadable: list[object] = [
        True,  # not an object at all
        {"addr": "3", "function": "2"},
        {"addr": "3", "function": "2", "value": "on"},
        {"addr": "3", "function": "2", "value": "off"},
        {"addr": "3", "function": "2", "value": 1},
        {"addr": "3", "function": "2", "value": None},
    ]
    for payload in unreadable:
        assert desired_function(payload) is None, payload


def test_a_retained_facing_reads_as_the_map_it_states() -> None:
    """The scheduler's own last value, handed back at construction by a bus
    binding that outlived it: train to the run it would make across its
    block (#277)."""
    assert kept_facing(
        {
            "facing": {"freight_1": "yard_w.A-to-B", "express_2": "up_e.B-to-A"},
            "leading": {"freight_1": "head", "express_2": "rear"},
        }
    ) == {"freight_1": "yard_w.A-to-B", "express_2": "up_e.B-to-A"}


def test_a_retained_facing_reads_each_trains_leading_end() -> None:
    """The second map of the row: which end of each train goes first when it
    runs the way it faces (GLOSSARY.md, **Leading end**; #1510)."""
    assert kept_leading(
        {
            "facing": {"freight_1": "yard_w.A-to-B", "express_2": "up_e.B-to-A"},
            "leading": {"freight_1": "head", "express_2": "rear"},
        }
    ) == {"freight_1": "head", "express_2": "rear"}


def test_a_train_the_two_maps_do_not_both_name_well_has_no_facing() -> None:
    """A train named in one map and not the other, or whose leading end is
    neither word, is left out of both readers' answers, and no other train is
    (#1510)."""
    payload = {
        "facing": {
            "freight_1": "yard_w.A-to-B",
            "only_facing": "up_e.B-to-A",
            "front": "dn_e.A-to-B",
            "three": "dn_w.A-to-B",
            "null": "yard_e.B-to-A",
        },
        "leading": {
            "freight_1": "rear",
            "only_leading": "head",
            "front": "front",
            "three": 3,
            "null": None,
        },
    }
    assert kept_facing(payload) == {"freight_1": "yard_w.A-to-B"}
    assert kept_leading(payload) == {"freight_1": "rear"}


def test_a_row_with_no_leading_map_gives_no_train_a_facing() -> None:
    """A value with a `facing` map and no `leading` map, as an older release
    wrote it, gives no train a facing (#1510)."""
    for payload in (
        {"facing": {"freight_1": "yard_w.A-to-B"}},
        {"facing": {"freight_1": "yard_w.A-to-B"}, "leading": None},
        {"facing": {"freight_1": "yard_w.A-to-B"}, "leading": ["freight_1"]},
    ):
        assert kept_facing(payload) == {}, payload
        assert kept_leading(payload) == {}, payload


def test_a_retained_value_stating_no_map_reads_as_none() -> None:
    """Rule 4 exempts no payload for having once been the reader's own: what
    is waiting on a broker can be hand-edited or written by another build, and
    every one of these carrying a value at all was an `AttributeError` out of
    the scheduler's constructor while it subscripted rather than read (#277)."""
    refused: list[object] = [
        None,  # nothing retained under the key
        "yard_w.A-to-B",  # not an object at all
        ["yard_w.A-to-B"],  # nor a list of its entries
        {},  # no facing
        {"facing": None},
        {"facing": "yard_w.A-to-B"},  # a value where a map belongs
        {"facing": ["freight_1"]},  # the trains without their facings
    ]
    for payload in refused:
        assert kept_facing(payload) is None, payload
        assert kept_leading(payload) is None, payload


def test_an_entry_that_cannot_be_read_loses_that_train_and_no_other() -> None:
    """A map is read one train at a time: the whole of a session's facing is
    in this one value, and dropping all of it for one bad entry would lose
    every train a good entry names. Whether a string spells a facing this
    build knows is the layout's question and not asked here — `dn_e.A` is a
    string and reads as one."""
    assert kept_facing(
        {
            "facing": {"freight_1": 7, "express_2": "up_e.B-to-A", "shunter": None},
            "leading": {"freight_1": "head", "express_2": "head", "shunter": "head"},
        }
    ) == {"express_2": "up_e.B-to-A"}


def test_a_retained_allocation_reads_as_the_two_maps_a_restart_takes() -> None:
    """The dispatcher's own last value, handed back at construction by a bus
    binding that outlived it: where each train stood, and which transit was
    taking it out of there (#278). `locks` and `requests` are in the payload
    and not in the answer — a restart rebuilds the table and comes up with an
    empty queue, so nothing adopts them."""
    assert kept_allocation(
        {
            "trains": {"express_2": "up_w", "freight_1": "dn_e"},
            "crossing": {"freight_1": "crossover.dn_straight"},
            "occupied": {},
            "locks": {"up_w": "express_2"},
            "requests": [{"id": "freight_1-1"}],
        }
    ) == KeptAllocation(
        {"express_2": "up_w", "freight_1": "dn_e"},
        {"freight_1": "crossover.dn_straight"},
    )


def test_an_allocation_that_states_three_empty_maps_is_still_an_allocation() -> None:
    """An idle railroad nothing has placed a train on: the allocation states
    three maps and all are empty, which is an allocation and not the absence of
    one. The dispatcher does the same with it either way, and the reader still
    has to tell them apart — a value that says nothing about where the trains
    are is not the same claim as one that says nowhere."""
    assert kept_allocation(
        {"trains": {}, "crossing": {}, "occupied": {}, "locks": {}, "requests": []}
    ) == KeptAllocation({}, {})


def test_a_value_stating_no_allocation_reads_as_none() -> None:
    """Rule 4 exempts no payload for having once been the reader's own, and
    the moment this one is read is the recovery after a power cut. Every one
    of these was an `AttributeError` out of the dispatcher's constructor
    while it subscripted rather than read (#278) — an app that does not start
    at all, which is worse than a dropped frame.

    The three maps have to be maps: they are one statement about where the
    railroad stood, and a value carrying part of it was written by something
    other than the contract."""
    refused: list[object] = [
        None,  # nothing retained under the topic
        "up_w",  # not an object at all
        [{"express_2": "up_w"}],  # nor a list of its entries
        {},  # nothing said about anything
        {"crossing": {}},  # no trains
        {"trains": {"express_2": "up_w"}},  # no crossing
        {"trains": None, "crossing": {}},
        {"trains": "up_w", "crossing": {}},  # a value where a map belongs
        {"trains": ["express_2"], "crossing": {}},  # trains without blocks
        {"trains": {}, "crossing": ["freight_1"]},  # trains without transits
        {"trains": {}, "crossing": {}},  # no occupied
        {"trains": {}, "crossing": {}, "occupied": ["freight_1"]},
    ]
    for payload in refused:
        assert kept_allocation(payload) is None, payload


def test_a_train_an_allocation_names_unreadably_loses_itself_and_no_other() -> None:
    """Each map is read one train at a time, as a retained facing is: the
    whole of a session's placement is in this one value, and dropping all of
    it for one bad entry would cold-start every train a good entry names.
    Whether `station_c_2` is a block on this railroad is not asked here — it is a
    string and reads as one, and the dispatcher answers that of its own
    roster and layout."""
    assert kept_allocation(
        {
            "trains": {"express_2": "up_w", "freight_1": 7, "local_3": "station_c_2"},
            "crossing": {"express_2": None, "local_3": "crossover.up_straight"},
            "occupied": {},
        }
    ) == KeptAllocation(
        {"express_2": "up_w", "local_3": "station_c_2"},
        {"local_3": "crossover.up_straight"},
    )


# --- the stamp, and the order two values of one topic are kept in (#240) -----

POWER = "tc49/layout/state/power"
SENSOR = "tc49/layout/sensor"


def test_a_state_payload_states_the_instant_it_was_published_at() -> None:
    """Seconds since the session started, the run clock's own reading. An
    integer reads as one: JSON has one number type and a stamp at a whole
    second is a whole number on the wire."""
    assert stamp({"at": 12.5, "power": ON}) == 12.5
    assert stamp({"at": 3, "power": ON}) == 3.0


def test_a_payload_stating_no_readable_stamp_reads_as_unstamped() -> None:
    """None and never an exception, as every other reader here: the value
    arrives from another process and a reader that subscripted it would be
    taken down by whatever wrote it (rule 4)."""
    refused: list[object] = [
        "on",  # not an object at all
        {"power": ON},  # no stamp
        {"at": None, "power": ON},
        {"at": "12.5", "power": ON},  # a number said in words
        {"at": [12.5], "power": ON},
        {"at": True, "power": ON},  # a boolean is not a stamp
    ]
    for payload in refused:
        assert stamp(payload) is None, payload


def test_a_boolean_stamp_is_unreadable_rather_than_one_second() -> None:
    """The one shape refused ahead of the numeric read. JSON `true` is an
    `int` in Python, so it would otherwise be taken for `1.0` — a real
    instant in a session's first second, and one that would go on refusing
    everything published before it."""
    ordering = Ordering()
    assert ordering.accepts(POWER, {"at": 4.0, "power": ON})
    assert ordering.accepts(POWER, {"at": True, "power": OFF})
    # Unreadable, so unstamped: the value is taken and the held stamp goes
    # with it, rather than `1.0` sitting there refusing the next report.
    assert ordering.accepts(POWER, {"at": 2.0, "power": ON})


def test_the_later_of_two_values_is_the_one_kept() -> None:
    """Whichever order they arrive in, which is the whole point: MQTT
    promises no more than order from one publisher on one topic, and not
    across a reconnect or a retransmission (ADR-0008)."""
    ordering = Ordering()
    assert ordering.accepts(POWER, {"at": 9.0, "power": OFF})
    assert not ordering.accepts(POWER, {"at": 4.0, "power": ON})


def test_an_equal_stamp_replaces() -> None:
    """Two values of one instant are the publisher's own order, which the bus
    has already kept: the second is the later statement and is taken."""
    ordering = Ordering()
    assert ordering.accepts(POWER, {"at": 4.0, "power": ON})
    assert ordering.accepts(POWER, {"at": 4.0, "power": OFF})


def test_an_earlier_stamp_is_ignored_and_nothing_is_raised() -> None:
    """The case the guard exists for is not a fault to report: a value the
    wire handed over late is refused quietly, and the topic goes on."""
    ordering = Ordering()
    assert ordering.accepts(POWER, {"at": 9.0, "power": OFF})
    for _ in range(3):
        assert not ordering.accepts(POWER, {"at": 1.0, "power": ON})
    assert ordering.accepts(POWER, {"at": 9.5, "power": ON})


def test_an_unstamped_value_is_accepted_and_clears_the_held_stamp() -> None:
    """The publisher owns the value, so one carrying no stamp — a
    hand-edited file — is taken. Ordering then restarts from the
    next stamped value: keeping the old stamp would leave it refusing values
    whose own stamp is gone."""
    ordering = Ordering()
    assert ordering.accepts(POWER, {"at": 9.0, "power": OFF})
    assert ordering.accepts(POWER, {"power": ON})
    assert ordering.accepts(POWER, {"at": 1.0, "power": OFF})


def test_each_state_topic_is_ordered_against_itself_alone() -> None:
    """The bus promises no ordering between one topic and another, so there
    is a stamp held per topic and never one for the consumer."""
    ordering = Ordering()
    assert ordering.accepts(POWER, {"at": 9.0, "power": OFF})
    assert ordering.accepts("tc49/dispatch/state/moving", {"at": 1.0, "moving": False})


def test_an_event_topic_is_not_ordered_at_all() -> None:
    """Gated on the topic being a state topic and never on what a payload
    happens to carry (BUS.md, rule 2). An event topic reports something
    that happened and is never replayed, so there is no held value for a late
    one to lose to — and a repeated sensor reading must go on arriving."""
    ordering = Ordering()
    for _ in range(3):
        assert ordering.accepts(SENSOR, {"addr": "up_w.A"})
    # Even one carrying something that would read as a stamp.
    assert ordering.accepts(SENSOR, {"at": 9.0, "addr": "up_w.A"})
    assert ordering.accepts(SENSOR, {"at": 1.0, "addr": "up_w.A"})


# --- reorder_wanted ----------------------------------------------------------


def test_a_reorder_names_the_request_it_goes_in_front_of() -> None:
    """A person moves one request in front of another (ADR-0080)."""
    assert wanted_reorder({"id": "r2", "before": "r1"}) == Reorder("r2", "r1")


def test_a_reorder_to_null_goes_to_the_end_of_the_list() -> None:
    assert wanted_reorder({"id": "r1", "before": None}) == Reorder("r1", None)


def test_a_reorder_that_cannot_be_read_is_dropped() -> None:
    """A missing `before` fails the read and an explicit `null` succeeds: the
    end of the list is a place a person chose, too much to read into a frame
    that lost a field on the way."""
    for payload in (
        {"id": "r1"},
        {"before": "r2"},
        {"id": "", "before": "r2"},
        {"id": "r1", "before": ""},
        {"id": 7, "before": "r2"},
        {"id": "r1", "before": 7},
        ["r1", "r2"],
        None,
    ):
        assert wanted_reorder(payload) is None, payload


@pytest.mark.parametrize(
    "payload, expected",
    [
        ({"addr": "dn_w.A", "occupancy": "occupied"}, ("dn_w.A", True)),
        ({"addr": "dn_w.B", "occupancy": "clear"}, ("dn_w.B", False)),
        ({"addr": "dn_w.A", "occupancy": "unknown"}, None),
        ({"addr": "dn_w.A"}, None),
        ({"addr": "dn_w", "occupancy": "occupied"}, None),
        ({"addr": 3, "occupancy": "occupied"}, None),
        ("dn_w.A", None),
        (None, None),
    ],
)
def test_a_settled_reading_is_read_or_dropped(
    payload: object, expected: tuple[str, bool] | None
) -> None:
    assert settled_reading(payload) == expected


def test_an_allocation_reads_what_each_train_occupies_an_entry_at_a_time() -> None:
    kept = kept_allocation(
        {
            "trains": {},
            "crossing": {},
            "occupied": {"a": ["x", 3, "y"], "b": "x", 4: ["z"]},
        }
    )
    assert kept is not None
    assert kept.occupied == {"a": ("x", "y")}


def test_an_allocation_with_no_occupied_map_states_no_allocation() -> None:
    for stated in ({}, {"occupied": "x"}):
        assert kept_allocation({"trains": {}, "crossing": {}, **stated}) is None


def test_a_timetable_gesture_names_one_to_load_or_a_new_one() -> None:
    """`new` is left out or `true` (#1345)."""
    assert wanted_timetable({"timetable": "evening"}) == TimetableWanted(
        "evening", new=False
    )
    assert wanted_timetable({"timetable": "evening", "new": True}) == TimetableWanted(
        "evening", new=True
    )


@pytest.mark.parametrize(
    "payload",
    [
        "evening",
        {},
        {"new": True},
        {"timetable": ""},
        {"timetable": 7, "new": True},
        {"timetable": None},
        {"timetable": "evening", "new": False},
        {"timetable": "evening", "new": "yes"},
        {"timetable": "evening", "new": 1},
    ],
)
def test_a_timetable_gesture_that_cannot_be_read_is_dropped(payload: object) -> None:
    assert wanted_timetable(payload) is None


@pytest.mark.parametrize(
    ("payload", "record"),
    [
        ({"record": True}, True),
        ({"record": False}, False),
        ({"record": 1}, None),
        ({"record": "on"}, None),
        ({}, None),
        ("on", None),
    ],
)
def test_a_record_gesture_is_a_boolean_or_dropped(
    payload: object, record: bool | None
) -> None:
    assert wanted_record(payload) is record


FREIGHT = {"at": "06:02", "train": "freight_1", "to": ["dn_e", "up_e"]}


def test_an_entry_gesture_names_an_entry_and_what_it_becomes() -> None:
    """`was` and `now` are entries of the timetable document, and `now` is
    `null` to delete (#1354). A `dwell` of 0 reads as one left out."""
    was = Entry(6 * 3600 + 120, "freight_1", ("dn_e", "up_e"))
    now = {
        "at": "06:10",
        "train": "freight_1",
        "turn": True,
        "description": "runs round",
    }

    assert wanted_entry({"was": FREIGHT | {"dwell": 0}, "now": now}) == EntryWanted(
        was, Entry(6 * 3600 + 600, "freight_1", description="runs round")
    )
    assert wanted_entry({"at": 3.0, "was": FREIGHT, "now": None}) == EntryWanted(
        was, None
    )


@pytest.mark.parametrize(
    "payload",
    [
        "freight_1",
        {},
        {"was": FREIGHT},
        {"now": FREIGHT},
        {"was": None, "now": None},
        {"was": FREIGHT | {"state": "later"}, "now": None},
        {"was": FREIGHT | {"request": "freight_1-ab-1"}, "now": None},
        {"was": FREIGHT, "now": FREIGHT | {"ended": 240}},
        {"was": FREIGHT, "now": FREIGHT | {"at": "6:02"}},
        {"was": FREIGHT, "now": FREIGHT | {"at": 21720}},
        {"was": FREIGHT, "now": FREIGHT | {"dwell": -1}},
        {"was": FREIGHT, "now": FREIGHT | {"dwell": True}},
        {"was": FREIGHT, "now": FREIGHT | {"to": []}},
        {"was": FREIGHT, "now": FREIGHT | {"to": "dn_e"}},
        {"was": FREIGHT, "now": FREIGHT | {"turn": True}},
        {"was": FREIGHT, "now": {"at": "06:02", "train": "freight_1"}},
        {"was": FREIGHT, "now": [FREIGHT]},
        {"was": FREIGHT, "now": False},
    ],
)
def test_an_entry_gesture_that_cannot_be_read_is_dropped(payload: object) -> None:
    """One with no `now` among them: a delete is asked for with `null`."""
    assert wanted_entry(payload) is None


@pytest.mark.parametrize(
    ("payload", "to"),
    [
        ({"to": "evening"}, "evening"),
        ({"at": 3.0, "to": "a/b"}, "a/b"),
        ({"to": ""}, None),
        ({"to": 7}, None),
        ({"to": None}, None),
        ({"timetable": "evening"}, None),
        ({}, None),
        ("evening", None),
    ],
)
def test_a_rename_gesture_gives_a_name_or_is_dropped(
    payload: object, to: str | None
) -> None:
    """Whether the name is one a timetable document takes is not asked
    here."""
    assert wanted_rename(payload) == to


@pytest.mark.parametrize(
    ("payload", "repeat"),
    [
        ({"repeat": "03:00"}, 3 * 3600),
        ({"at": 3.0, "repeat": "1d00:00"}, 86400),
        ({"repeat": "00:00"}, None),
        ({"repeat": "0d00:00"}, None),
        ({"repeat": "3:00"}, None),
        ({"repeat": "03:60"}, None),
        ({"repeat": 10800}, None),
        ({"repeat": None}, None),
        ({}, None),
        ("03:00", None),
    ],
)
def test_a_repeat_gesture_gives_a_length_greater_than_0_or_is_dropped(
    payload: object, repeat: int | None
) -> None:
    """A length in the time form, in seconds (#1368)."""
    assert wanted_repeat(payload) == repeat


@pytest.mark.parametrize(
    ("payload", "start"),
    [({}, True), ({"at": 3}, True), (None, False), ("start", False), ([], False)],
)
def test_a_start_gesture_is_any_mapping(payload: object, start: bool) -> None:
    """It has no fields (#1353)."""
    assert wanted_start(payload) is start


@pytest.mark.parametrize("payload", [{}, {"at": 3}, None, "stop", [], 0])
def test_a_stop_gesture_is_read_as_a_start_gesture_is(payload: object) -> None:
    """It has no fields: `{}` is the gesture, and what `wanted_start` drops
    it drops (#1673)."""
    assert wanted_stop(payload) is wanted_start(payload)


@pytest.mark.parametrize(
    ("payload", "reason"),
    [
        ({"id": "freight_1-1", "reason": "unreachable"}, Reason.UNREACHABLE),
        ({"id": "freight_1-1", "reason": "no_fit"}, Reason.NO_FIT),
        ({"id": "freight_1-1", "reason": "tired"}, None),
        ({"id": "freight_1-1", "reason": 7}, None),
        ({"id": "freight_1-1"}, None),
        ("unreachable", None),
    ],
)
def test_a_rejection_names_one_of_the_dispatchers_reasons_or_none(
    payload: object, reason: Reason | None
) -> None:
    """The scheduler reads `unreachable` off it (#1353)."""
    assert rejected_for(payload) == reason


@pytest.mark.parametrize(
    ("payload", "name"),
    [
        ({"at": 3.0, "timetable": "evening", "phase": "running"}, "evening"),
        ({"at": 3.0, "timetable": None}, None),
        ({"timetable": ""}, None),
        ({"timetable": 7}, None),
        ({}, None),
        ("evening", None),
    ],
)
def test_a_timetable_row_names_the_one_loaded_or_none(
    payload: object, name: str | None
) -> None:
    assert loaded_timetable(payload) == name


def test_a_running_timetable_row_lists_the_trains_with_a_turn_round_to_come() -> None:
    """One entry at a time: an entry that is no turn-round, was applied or
    cannot be read is passed over."""
    row = {
        "at": 3.0,
        "timetable": "evening",
        "phase": "running",
        "entries": [
            {"at": "06:02", "train": "freight_1", "to": ["dn_e"], "state": "later"},
            {"at": "06:04", "train": "freight_1", "turn": True, "state": "later"},
            {"at": "06:05", "train": "express_2", "turn": True, "state": "held"},
            {"at": "06:06", "train": "local", "turn": True, "state": "ended"},
            {"at": "06:07", "train": "shunter", "turn": "yes", "state": "later"},
            {"at": "06:08", "train": 7, "turn": True, "state": "later"},
            "06:09",
        ],
    }
    assert awaited_turns(row) == {"freight_1", "express_2"}
    assert awaited_turns(row | {"phase": "starting"}) == frozenset()


@pytest.mark.parametrize(
    "payload",
    ["evening", {}, {"timetable": None}, {"phase": "running", "entries": "none"}],
)
def test_a_timetable_row_that_cannot_be_read_lists_no_turn_round(
    payload: object,
) -> None:
    assert awaited_turns(payload) == frozenset()


def test_a_timetable_row_gives_each_train_the_facing_its_start_records() -> None:
    """One train at a time: an entry with no `at` or no `facing`, or one that
    is no map, is passed over."""
    row = {
        "at": 3.0,
        "timetable": "evening",
        "phase": "starting",
        "trains": {
            "freight_1": {"at": "up_w", "facing": "A-to-B"},
            "express_2": {"at": "dn_e", "facing": "B-to-A"},
            "local": {"facing": "A-to-B"},
            "shunter": {"at": "up_e"},
            "railcar": {"at": 7, "facing": "A-to-B"},
            "works": "up_w.A-to-B",
        },
    }
    assert recorded_starts(row) == {
        "freight_1": "up_w.A-to-B",
        "express_2": "dn_e.B-to-A",
    }


@pytest.mark.parametrize(
    "payload",
    [
        "evening",
        {},
        {"timetable": None},
        {"timetable": None, "trains": {"local": {"at": "up_w", "facing": "A-to-B"}}},
        {"timetable": "evening"},
        {"timetable": "evening", "trains": ["local"]},
    ],
)
def test_a_timetable_row_that_cannot_be_read_records_no_start(
    payload: object,
) -> None:
    assert recorded_starts(payload) == {}


STARTS_TO_A_STOP = {
    "timetable": "evening",
    "trains": {
        "freight_1": {"at": "up_w", "facing": "A-to-B"},
        "express_2": {"at": "dn_e", "facing": "B-to-A"},
    },
}


def test_a_timetable_row_with_a_stop_gives_each_train_its_place_at_the_stop() -> None:
    """Where the row has `stop`, a train's start block is where `stop.trains`
    puts it. A train only the row's `trains` names has none (#1672)."""
    row = STARTS_TO_A_STOP | {
        "stop": {
            "at": "0d06:12",
            "trains": {
                "freight_1": {"at": "dn_w", "facing": "B-to-A"},
                "local": {"at": "up_e", "facing": "A-to-B"},
            },
        }
    }
    assert recorded_starts(row) == {
        "freight_1": "dn_w.B-to-A",
        "local": "up_e.A-to-B",
    }


@pytest.mark.parametrize(
    "stop",
    ["0d06:12", ["freight_1"], {"at": "0d06:12"}, {"at": "0d06:12", "trains": []}],
    ids=["text", "a list", "no trains", "trains no map"],
)
def test_a_stop_that_cannot_be_read_records_no_start(stop: object) -> None:
    assert recorded_starts(STARTS_TO_A_STOP | {"stop": stop}) == {}


def test_a_timetable_row_lists_the_requests_to_start_blocks() -> None:
    """An id that is no text is passed over (#1672)."""
    row = {"timetable": "evening", "positioning": ["r1", 7, "r2"]}
    assert positioning_requests(row) == {"r1", "r2"}


@pytest.mark.parametrize(
    "payload",
    [
        "evening",
        {"timetable": None, "positioning": ["r1"]},
        {"timetable": "evening"},
        {"timetable": "evening", "positioning": "r1"},
    ],
)
def test_a_timetable_row_that_cannot_be_read_lists_no_request(
    payload: object,
) -> None:
    assert positioning_requests(payload) == frozenset()


def test_a_clock_row_says_the_time_and_the_speed_up() -> None:
    assert said_clock({"at": 12.5, "time": 21630, "speed_up": 8}) == (21630, 8.0)
    assert said_clock({"time": 2 * 86400 + 21630, "speed_up": 8}) == (
        2 * 86400 + 21630,
        8.0,
    )


@pytest.mark.parametrize(
    "payload",
    [
        "06:00",
        {},
        {"time": 21630},
        {"speed_up": 8.0},
        {"time": -1, "speed_up": 8.0},
        {"time": 21630, "speed_up": 0},
        {"time": True, "speed_up": 8.0},
    ],
)
def test_a_clock_row_that_cannot_be_read_says_nothing(payload: object) -> None:
    assert said_clock(payload) is None


def test_an_allocation_lists_each_request_with_its_train() -> None:
    """One entry at a time: an entry with no id or no train loses itself."""
    assert listed_requests(
        {
            "trains": {},
            "requests": [
                {"id": "freight_1-ab-1", "train": "freight_1", "dest": ["dn_e.A"]},
                {"id": "express_2-ab-1", "train": "express_2", "depart": None},
                {"id": "", "train": "local"},
                {"id": "local-1"},
                {"train": "local"},
                "local-2",
            ],
        }
    ) == {"freight_1-ab-1": "freight_1", "express_2-ab-1": "express_2"}
    assert listed_requests({"requests": []}) == {}


@pytest.mark.parametrize("payload", ["nonsense", {}, {"requests": {}}, None])
def test_an_allocation_with_no_request_list_lists_none(payload: object) -> None:
    assert listed_requests(payload) is None
