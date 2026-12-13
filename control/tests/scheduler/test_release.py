"""The timetable's release rule: what the scheduler is told in, the entries to
release and the state row out (#1345, #1351).

A state is built by hand, told events, and asked what is due. Nothing here
has a bus. The timetable starts at 06:00 unless a test says otherwise, and
`at("06:02")` is that time of day in seconds.
"""

import ast
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

import tc49.scheduler.release
from tc49.lib.fast_clock import DAY_S
from tc49.lib.timetable import Entry, Timetable, TrainStart, read_time
from tc49.scheduler.release import (
    CANCELLED,
    COMPLETED,
    ENDED,
    HELD,
    LATER,
    OUT,
    REJECTED,
    RUNNING,
    SKIPPED,
    STARTING,
    STOPPED,
    Progress,
    Release,
    State,
    announced,
    changed,
    clocked,
    dragged,
    due,
    ended,
    listed,
    loads,
    located,
    made,
    new,
    placed,
    positioned,
    powered,
    recording,
    released,
    renamed,
    repeated,
    restarted,
    resumed,
    resumes,
    row,
    start_blocks,
    started,
    starts,
    stops,
    turned,
    turned_round,
    untitled,
)
from tc49.scheduler.release import loaded as release_loaded
from tc49.scheduler.release import stopped as release_stopped
from tests.system.test_app_boundaries import tc49_imports


def test_the_release_rule_imports_only_lib() -> None:
    """It has no bus: nothing of `bus.bus`, and no app."""
    source = Path(tc49.scheduler.release.__file__).read_text()
    tree = ast.parse(source)
    names = tc49_imports(tree)
    modules = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}

    assert names
    assert all(name.startswith("tc49.lib.") for name in names)
    assert "bus.bus" not in modules


def at(time: str) -> int:
    """A time in the time form, `HH:MM` or `1d05:58`, as seconds since
    midnight of day 0."""
    return read_time(time, "a time")


def running(*entries: Entry, start: str = "06:00", repeat: str = "1d00:00") -> State:
    """A timetable of `entries` that has just started, the clock at its
    start, with its trains on the layout and power on."""
    timetable = Timetable(
        "evening", "crossover-yard", at(start), at(repeat), {}, entries
    )
    return State(
        timetable,
        RUNNING,
        clock=at(start),
        power="on",
        placed=frozenset(entry.train for entry in entries),
    )


def loaded(*entries: Entry, positioning: tuple[str, ...] = ()) -> State:
    """A timetable of `entries` just loaded, with power off and its trains on
    the layout, where the trains stand told, and a request to a start block
    out under each id in `positioning`."""
    return State(
        running(*entries).timetable,
        STARTING,
        positioning=positioning,
        placed=frozenset(entry.train for entry in entries),
        in_flight=dict.fromkeys(positioning, "freight"),
        standing={},
    )


def states(state: State) -> list[str]:
    """Each entry's state, in order."""
    return [progress.state for progress in state.progress]


def rounds(state: State) -> list[tuple[str, int]]:
    """Each entry's state and the round it is for, in order."""
    return [(progress.state, progress.round) for progress in state.progress]


def test_an_entry_is_released_when_the_clock_reaches_its_time() -> None:
    entry = Entry(at("06:02"), "freight", ("dn_e", "up_e"))
    state = clocked(running(entry), at("06:01") + 59, 1)

    assert due(state) == ()

    state = clocked(state, at("06:02"), 1)

    assert due(state) == (Release(0, entry),)


def test_an_entry_after_midnight_is_due_on_day_1_and_not_on_day_0() -> None:
    entry = Entry(at("1d01:00"), "freight", ("dn_e",))
    state = running(entry, start="22:00")

    assert due(clocked(state, at("01:00"), 1)) == ()
    assert due(clocked(state, at("1d00:59") + 59, 1)) == ()
    assert due(clocked(state, at("1d01:00"), 1)) == (Release(0, entry),)


def test_with_a_repeat_of_3_hours_an_entry_is_due_every_3_hours() -> None:
    """At 06:10, 09:10 and 12:10, in rounds 0, 1 and 2."""
    entry = Entry(at("06:10"), "freight", ("dn_e",))
    state = running(entry, repeat="03:00")

    for number, time in enumerate(("06:10", "09:10", "12:10")):
        state = clocked(state, at(time) - 1, 1)

        assert due(state) == ()
        assert rounds(state) == [(LATER, number)]

        state = clocked(state, at(time), 1)

        assert due(state) == (Release(0, entry),)

        state = ended(released(state, 0, f"f-{number}"), f"f-{number}", COMPLETED)

        assert rounds(state) == [(ENDED, number)]


def test_a_train_late_into_the_next_round_runs_late_and_nothing_is_dropped() -> None:
    """Its round-0 entries go out before its first round-1 entry."""
    first = Entry(at("06:10"), "freight", ("dn_e",))
    second = Entry(at("08:50"), "freight", ("yard_w",))
    state = running(first, second, repeat="03:00")
    state = released(clocked(state, at("06:10"), 1), 0, "f-1")

    state = clocked(state, at("09:20"), 1)

    assert rounds(state) == [(OUT, 0), (HELD, 0)]
    assert due(state) == ()

    state = ended(state, "f-1", COMPLETED)

    assert rounds(state) == [(HELD, 1), (HELD, 0)]
    assert due(state) == (Release(1, second),)

    state = ended(released(state, 1, "f-2"), "f-2", COMPLETED)

    assert rounds(state) == [(HELD, 1), (LATER, 1)]
    assert due(state) == (Release(0, first),)


def test_a_trains_first_entry_of_a_round_waits_for_its_last_of_the_round_before() -> (
    None
):
    """And for its dwell, though the next round has begun."""
    first = Entry(at("06:10"), "freight", ("dn_e",))
    last = Entry(at("08:50"), "freight", ("yard_w",), dwell=5)
    state = running(first, last, repeat="03:00")
    state = ended(released(clocked(state, at("06:10"), 1), 0, "f-1"), "f-1", COMPLETED)
    state = released(clocked(state, at("08:50"), 1), 1, "f-2")

    state = ended(clocked(state, at("09:12"), 1), "f-2", COMPLETED)

    assert rounds(state) == [(HELD, 1), (LATER, 1)]
    assert due(clocked(state, at("09:16") + 59, 1)) == ()
    assert due(clocked(state, at("09:17"), 1)) == (Release(0, first),)


def test_a_clock_set_forward_over_three_entries_releases_them_in_order() -> None:
    entries = [
        Entry(at(time), "freight", (to,))
        for time, to in (("06:10", "dn_e"), ("06:20", "yard_e"), ("06:30", "up_w"))
    ]
    state = clocked(running(*entries), at("06:05"), 1)

    state = clocked(state, at("07:00"), 1)

    for index, entry in enumerate(entries):
        assert due(state) == (Release(index, entry),)

        state = ended(released(state, index, f"f-{index}"), f"f-{index}", COMPLETED)

    assert due(state) == ()


def test_an_entry_the_scheduler_released_is_not_due_again() -> None:
    entry = Entry(at("06:02"), "freight", ("dn_e",))
    state = clocked(running(entry), at("06:02"), 1)

    state = released(state, 0, "freight-ab-1")

    assert due(state) == ()
    assert due(clocked(state, at("06:03"), 1)) == ()


def test_an_entry_is_later_until_it_is_due_and_then_held_or_out() -> None:
    first = Entry(at("06:02"), "freight", ("dn_e",))
    second = Entry(at("06:05"), "freight", ("yard_w",))
    state = clocked(running(first, second), at("06:01"), 1)

    assert states(state) == [LATER, LATER]

    state = released(clocked(state, at("06:06"), 1), 0, "freight-ab-1")

    assert states(state) == [OUT, HELD]
    assert state.progress[0].request == "freight-ab-1"


def test_a_late_trains_next_entry_leaves_as_soon_as_the_one_before_ends() -> None:
    first = Entry(at("06:02"), "freight", ("dn_e",))
    second = Entry(at("06:05"), "freight", ("yard_w",))
    state = clocked(running(first, second), at("06:02"), 1)
    state = released(state, 0, "freight-ab-1")

    state = clocked(state, at("06:09"), 1)

    assert due(state) == ()

    state = ended(state, "freight-ab-1", COMPLETED)

    assert due(state) == (Release(1, second),)
    assert state.progress[0] == Progress(ENDED, "freight-ab-1", at("06:09"))


def test_two_trains_entries_do_not_wait_on_each_other() -> None:
    freight = Entry(at("06:02"), "freight", ("dn_e",))
    express = Entry(at("06:02"), "express", ("up_w",))
    express_on = Entry(at("06:03"), "express", ("yard_e",))
    freight_on = Entry(at("06:03"), "freight", ("yard_w",))
    state = running(freight, express, express_on, freight_on)
    state = clocked(state, at("06:04"), 1)

    assert due(state) == (Release(0, freight), Release(1, express))

    state = released(state, 0, "freight-ab-1")

    assert due(state) == (Release(1, express),)

    state = released(state, 1, "express-ab-1")
    state = ended(state, "express-ab-1", COMPLETED)

    assert due(state) == (Release(2, express_on),)


def test_a_dwell_holds_the_trains_next_entry_back_from_the_arrival() -> None:
    first = Entry(at("06:02"), "freight", ("dn_e",), dwell=2)
    second = Entry(at("06:05"), "freight", ("yard_w",))
    state = released(clocked(running(first, second), at("06:02"), 1), 0, "f-1")
    state = ended(clocked(state, at("06:10"), 1), "f-1", COMPLETED)

    assert due(state) == ()
    assert states(state) == [ENDED, HELD]
    assert due(clocked(state, at("06:11") + 59, 1)) == ()
    assert due(clocked(state, at("06:12"), 1)) == (Release(1, second),)


@pytest.mark.parametrize(
    ("how", "became"), [(REJECTED, REJECTED), (CANCELLED, CANCELLED)]
)
def test_a_rejected_or_cancelled_entry_is_not_retried_and_has_no_dwell(
    how: str, became: str
) -> None:
    """The train's later entries are still released."""
    first = Entry(at("06:02"), "freight", ("dn_e",), dwell=5)
    second = Entry(at("06:02"), "freight", ("yard_w",))
    state = released(clocked(running(first, second), at("06:02"), 1), 0, "f-1")

    state = ended(state, "f-1", how)

    assert state.progress[0] == Progress(became, "f-1")
    assert due(state) == (Release(1, second),)


def test_a_train_off_the_layout_has_its_entry_skipped_and_runs_once_placed() -> None:
    first = Entry(at("06:02"), "freight", ("dn_e",), dwell=5)
    second = Entry(at("06:05"), "freight", ("yard_w",))
    state = placed(running(first, second), frozenset())

    state = clocked(state, at("06:02"), 1)

    assert due(state) == ()
    assert states(state) == [SKIPPED, LATER]

    state = clocked(placed(state, frozenset({"freight"})), at("06:05"), 1)

    assert states(state) == [SKIPPED, HELD]
    assert due(state) == (Release(1, second),)


def test_an_entry_is_not_skipped_for_a_train_whose_entry_before_is_out() -> None:
    """It is skipped when it would be released, not when it is due."""
    first = Entry(at("06:02"), "freight", ("dn_e",))
    second = Entry(at("06:03"), "freight", ("yard_w",))
    state = released(clocked(running(first, second), at("06:02"), 1), 0, "f-1")

    state = clocked(placed(state, frozenset()), at("06:04"), 1)

    assert states(state) == [OUT, HELD]

    state = ended(state, "f-1", CANCELLED)

    assert states(state) == [CANCELLED, SKIPPED]


def test_nothing_is_released_or_skipped_before_the_trains_placed_are_told() -> None:
    entry = Entry(at("06:02"), "freight", ("dn_e",))
    state = State(running(entry).timetable, RUNNING, clock=at("06:00"))

    state = clocked(state, at("06:02"), 1)

    assert due(state) == ()
    assert states(state) == [HELD]
    assert due(placed(state, frozenset({"freight"}))) == (Release(0, entry),)


def test_a_turn_round_waits_while_its_train_has_a_request_in_flight() -> None:
    """Whoever submitted it. The entry after the turn-round leaves at once."""
    turn = Entry(at("06:02"), "freight")
    onward = Entry(at("06:02"), "freight", ("yard_w",))
    state = announced(running(turn, onward), "freight-9", "freight")

    state = clocked(state, at("06:03"), 1)

    assert due(state) == ()
    assert states(state) == [HELD, HELD]

    state = ended(state, "freight-9", COMPLETED)

    assert due(state) == (Release(0, turn),)

    state = turned(state, 0)

    assert state.progress[0] == Progress(ENDED)
    assert due(state) == (Release(1, onward),)


def test_an_entry_with_to_does_not_wait_for_a_persons_request() -> None:
    entry = Entry(at("06:02"), "freight", ("dn_e",))
    state = announced(running(entry), "freight-9", "freight")

    assert due(clocked(state, at("06:02"), 1)) == (Release(0, entry),)


def test_a_turn_round_waits_for_a_request_of_another_entry_of_its_train() -> None:
    """A person's drag recorded after it: the entry is out and later in the
    list."""
    turn = Entry(at("06:02"), "freight")
    dragged = Entry(at("06:01"), "freight", ("dn_e",), dwell=3)
    state = released(clocked(running(dragged, turn), at("06:01"), 1), 0, "f-1")
    state = ended(state, "f-1", COMPLETED)
    recorded = Entry(at("06:03"), "freight", ("up_e",))
    assert state.timetable is not None
    state = replace(
        state,
        timetable=state.timetable.added(recorded),
        progress=(*state.progress, Progress(OUT, "f-2")),
        in_flight={"f-2": "freight"},
    )

    state = clocked(state, at("06:04"), 1)

    assert states(state) == [ENDED, HELD, OUT]
    assert due(state) == ()
    assert due(ended(state, "f-2", REJECTED)) == (Release(1, turn),)


def test_a_clock_set_forward_makes_the_entries_passed_over_due_in_order() -> None:
    first = Entry(at("06:10"), "freight", ("dn_e",))
    express = Entry(at("07:00"), "express", ("up_w",))
    second = Entry(at("07:30"), "freight", ("yard_w",))
    beyond = Entry(at("08:30"), "express", ("yard_e",))
    state = clocked(running(first, express, second, beyond), at("06:05"), 1)

    state = clocked(state, at("08:05"), 1)

    assert due(state) == (Release(0, first), Release(1, express))

    state = ended(released(state, 0, "f-1"), "f-1", COMPLETED)

    assert due(state) == (Release(1, express), Release(2, second))


def test_a_clock_set_back_makes_the_entries_not_yet_out_wait_again() -> None:
    """And releases nothing twice."""
    first = Entry(at("06:02"), "freight", ("dn_e",))
    second = Entry(at("06:10"), "freight", ("yard_w",))
    third = Entry(at("06:12"), "express", ("up_w",))
    state = released(clocked(running(first, second, third), at("06:02"), 1), 0, "f-1")
    state = clocked(ended(state, "f-1", CANCELLED), at("06:11"), 1)
    assert states(state) == [CANCELLED, HELD, LATER]

    for time in (at("05:50"), at("06:02"), at("06:09") + 59):
        state = clocked(state, time, 1)

        assert due(state) == ()
        assert states(state) == [CANCELLED, LATER, LATER]

    state = clocked(state, at("06:10"), 1)

    assert due(state) == (Release(1, second),)


def test_a_clock_set_back_across_a_round_start_releases_nothing_twice() -> None:
    first = Entry(at("06:10"), "freight", ("dn_e",))
    second = Entry(at("06:20"), "express", ("up_w",))
    state = running(first, second, repeat="03:00")
    state = ended(released(clocked(state, at("06:10"), 1), 0, "f-1"), "f-1", COMPLETED)
    state = ended(released(clocked(state, at("06:20"), 1), 1, "e-1"), "e-1", COMPLETED)
    state = released(clocked(state, at("09:10"), 1), 0, "f-2")
    assert rounds(state) == [(OUT, 1), (LATER, 1)]

    state = clocked(state, at("08:00"), 1)

    assert due(state) == ()
    assert rounds(state) == [(OUT, 1), (LATER, 1)]

    state = ended(state, "f-2", COMPLETED)
    state = clocked(state, at("09:15"), 1)

    assert due(state) == ()
    assert rounds(state) == [(ENDED, 1), (LATER, 1)]
    assert due(clocked(state, at("09:20"), 1)) == (Release(1, second),)


def test_a_dwell_from_an_arrival_before_midnight_ends_on_day_1() -> None:
    first = Entry(at("23:50"), "freight", ("dn_e",), dwell=5)
    second = Entry(at("23:56"), "freight", ("yard_w",))
    state = running(first, second, start="22:00")
    state = released(clocked(state, at("23:50"), 1), 0, "f-1")

    state = ended(clocked(state, at("23:58"), 1), "f-1", COMPLETED)

    assert state.progress[0] == Progress(ENDED, "f-1", at("23:58"))
    assert due(clocked(state, at("1d00:02") + 59, 1)) == ()
    assert due(clocked(state, at("1d00:03"), 1)) == (Release(1, second),)


def test_a_skipped_entry_is_later_in_the_next_round_and_runs_once_placed() -> None:
    entry = Entry(at("06:10"), "freight", ("dn_e",))
    state = placed(running(entry, repeat="03:00"), frozenset())

    state = clocked(state, at("06:10"), 1)

    assert rounds(state) == [(SKIPPED, 0)]

    state = clocked(placed(state, frozenset({"freight"})), at("09:00"), 1)

    assert rounds(state) == [(LATER, 1)]
    assert due(clocked(state, at("09:10"), 1)) == (Release(0, entry),)


def test_a_train_off_the_layout_has_each_round_passed_over_skipped() -> None:
    entry = Entry(at("06:10"), "freight", ("dn_e",))
    state = placed(running(entry, repeat="03:00"), frozenset())

    state = clocked(state, at("12:15"), 1)

    assert rounds(state) == [(SKIPPED, 2)]


def test_a_timetable_whose_entries_have_all_ended_runs_them_in_the_next_round() -> None:
    entry = Entry(at("06:02"), "freight", ("dn_e",))
    state = released(clocked(running(entry), at("06:02"), 1), 0, "f-1")

    state = clocked(ended(state, "f-1", COMPLETED), at("1d06:01"), 1)

    assert state.phase == RUNNING
    assert rounds(state) == [(LATER, 1)]
    assert due(clocked(state, at("1d06:02"), 1)) == (Release(0, entry),)


def test_a_loaded_timetable_starts_when_its_requests_to_start_blocks_have_ended() -> (
    None
):
    """However they ended, and only with power on."""
    state = powered(loaded(positioning=("f-8", "f-9")), "on")

    state = ended(state, "f-8", COMPLETED)

    assert state.positioning == ("f-9",)
    assert not starts(state)

    state = ended(state, "f-9", REJECTED)

    assert state.positioning == ()
    assert starts(state)


@pytest.mark.parametrize("reads", ["off", "draining"])
def test_a_loaded_timetable_does_not_start_until_power_reads_on(reads: str) -> None:
    state = powered(loaded(), reads)

    assert not starts(state)
    assert starts(powered(state, "on"))


def test_a_loaded_timetable_starts_when_a_person_asks() -> None:
    """With a request to a start block still out and power off."""
    state = loaded(positioning=("f-9",))

    assert not starts(state)
    assert starts(state, asked=True)

    state = started(state)

    assert state.phase == RUNNING
    assert state.positioning == ("f-9",)
    assert ended(state, "f-9", COMPLETED).positioning == ()


def test_only_a_loaded_timetable_starts() -> None:
    entry = Entry(at("06:02"), "freight", ("dn_e",))

    for state in (State(power="on"), running(entry)):
        assert not starts(state)
        assert not starts(state, asked=True)


def test_a_loaded_timetable_releases_nothing_and_its_entries_read_later() -> None:
    entry = Entry(at("06:00"), "freight", ("dn_e",))
    state = clocked(powered(loaded(entry, positioning=("f-9",)), "on"), at("09:30"), 1)

    assert due(state) == ()
    assert states(state) == [LATER]


def test_a_timetable_is_loaded_only_with_power_off_and_the_trains_told() -> None:
    assert not loads(State())
    assert loads(placed(State(), frozenset()))
    assert not loads(powered(placed(State(), frozenset()), "on"))
    assert not loads(powered(placed(State(), frozenset()), "draining"))


def test_a_load_replaces_the_timetable_loaded_with_record_off() -> None:
    """What the state was told of the railroad is kept, and so are the
    requests in flight, the entries' of the timetable before among them."""
    entry = Entry(at("06:00"), "freight", ("dn_e",))
    before = powered(released(running(entry), 0, "freight-ab-1"), "off")
    before = clocked(replace(before, record=True), at("06:05"), 1)
    later = Timetable(
        "morning",
        "crossover-yard",
        at("09:00"),
        DAY_S,
        {"freight": TrainStart("yard_w", "A-to-B")},
        (Entry(at("09:00"), "freight", ("up_e",)),),
    )

    state = release_loaded(before, later)

    assert row(state) == {
        "timetable": "morning",
        "phase": "starting",
        "record": False,
        "start": "09:00",
        "repeat": "1d00:00",
        "trains": {"freight": {"at": "yard_w", "facing": "A-to-B"}},
        "positioning": [],
        "entries": [
            {
                "at": "09:00",
                "train": "freight",
                "to": ["up_e"],
                "state": "later",
                "round": 0,
            }
        ],
    }
    assert (state.clock, state.power) == (at("06:05"), "off")
    assert state.placed == frozenset({"freight"})
    assert state.in_flight == {"freight-ab-1": "freight"}


def test_a_request_to_a_start_block_is_listed_until_it_ends() -> None:
    state = positioned(positioned(powered(loaded(), "on"), "f-8"), "f-9")

    assert row(state)["positioning"] == ["f-8", "f-9"]
    assert not starts(state)

    state = ended(ended(state, "f-8", CANCELLED), "f-9", COMPLETED)

    assert row(state)["positioning"] == []
    assert starts(state)


def test_after_a_restart_a_request_to_a_start_block_not_listed_has_ended() -> None:
    before = loaded(positioning=("f-8", "f-9"))
    assert before.timetable is not None
    state = restarted(row(before), before.timetable)
    assert state is not None
    state = standing_in(powered(state, "on"), {})

    assert state.positioning == ("f-8", "f-9")
    assert not starts(state)

    state = listed(state, {"f-9": "freight"})

    assert state.positioning == ("f-9",)
    assert starts(listed(state, {}))


STARTS = {
    "freight": TrainStart("yard_w", "A-to-B"),
    "express": TrainStart("platform", "B-to-A"),
}

IN_PLACE = {"freight": "yard_w", "express": "platform"}


def standing_in(
    state: State, standing: dict[str, str], crossing: frozenset[str] = frozenset()
) -> State:
    """`state` told that each train stands in the block `standing` names,
    and that the trains `crossing` names cross a transit."""
    return located(state, {}, standing, crossing)


def waiting() -> State:
    """A timetable that starts `freight` in `yard_w` and `express` in
    `platform`, just loaded, with power on and no request to a start block
    out."""
    state = loaded()
    assert state.timetable is not None
    return powered(
        replace(state, timetable=replace(state.timetable, trains=STARTS)), "on"
    )


def test_a_starting_timetable_waits_for_a_train_in_another_block() -> None:
    elsewhere = {"freight": "dn_e", "express": "platform"}

    assert not starts(standing_in(waiting(), elsewhere))
    assert starts(standing_in(waiting(), IN_PLACE))


def test_a_starting_timetable_waits_for_a_train_crossing_a_transit() -> None:
    """A train crossing out of its start block stands in no block."""
    assert not starts(standing_in(waiting(), IN_PLACE, frozenset({"freight"})))


def test_off_the_layout_unnamed_or_facing_the_other_way_does_not_hold_the_start() -> (
    None
):
    """`express` is off the layout, `goods` is not named and crosses a
    transit, and `freight` faces the other way than recorded."""
    state = located(
        waiting(),
        {"freight": TrainStart("yard_w", "B-to-A")},
        {"freight": "yard_w", "goods": "dn_e"},
        frozenset({"goods"}),
    )

    assert starts(state)


def test_a_train_the_scheduler_holds_no_facing_for_stands_where_it_stands() -> None:
    """Where a train stands is the allocation's, told whatever facing the
    scheduler holds."""
    state = located(waiting(), {}, {"freight": "dn_e"}, frozenset())

    assert not starts(state)


def test_a_person_asking_starts_with_a_train_out_of_place_and_power_off() -> None:
    state = standing_in(
        powered(waiting(), "off"), {"freight": "dn_e"}, frozenset({"freight"})
    )

    assert not starts(state)
    assert starts(state, asked=True)


def test_after_a_restart_a_starting_timetable_waits_for_its_trains() -> None:
    before = waiting()
    assert before.timetable is not None
    state = restarted(row(before), before.timetable)
    assert state is not None
    state = powered(state, "on")

    assert state.phase == STARTING
    assert not starts(standing_in(state, {"freight": "dn_e"}))
    assert starts(standing_in(state, IN_PLACE))


def test_a_restart_the_rule_was_not_told_where_trains_stand_does_not_start() -> None:
    """Until it is told, no train is in place. A person asking starts it."""
    before = waiting()
    assert before.timetable is not None
    state = restarted(row(before), before.timetable)
    assert state is not None
    state = powered(state, "on")

    assert not starts(state)
    assert starts(state, asked=True)


def test_a_restart_from_a_row_that_reads_loaded_has_no_timetable() -> None:
    before = waiting()
    assert before.timetable is not None

    assert restarted(row(before) | {"phase": "loaded"}, before.timetable) is None


def test_after_a_start_the_run_begins_at_the_row_that_reads_the_start_time() -> None:
    """A row said before the clock was set reads the old time and moves
    nothing. An entry at the start time is due at the start."""
    first = Entry(at("06:00"), "freight", ("dn_e",))
    second = Entry(at("06:02"), "express", ("up_w",))
    state = clocked(powered(loaded(first, second), "on"), at("2d09:30"), 1)

    state = started(state)

    assert state.clock == at("06:00")
    assert due(state) == (Release(0, first),)

    state = clocked(state, at("2d09:30") + 1, 1)

    assert state.clock == at("06:00")
    assert due(state) == (Release(0, first),)

    state = clocked(clocked(state, at("06:00"), 1), at("06:02"), 1)

    assert state.clock == at("06:02")
    assert due(state) == (Release(0, first), Release(1, second))


@pytest.mark.parametrize(
    ("past", "speed_up", "taken"),
    [(2, 1, True), (3, 1, False), (120, 60, True), (121, 60, False), (-1, 1, False)],
)
def test_after_a_start_a_row_up_to_two_beats_past_the_start_time_begins_the_run(
    past: int, speed_up: float, taken: bool
) -> None:
    state = started(powered(loaded(), "on"))

    state = clocked(state, at("06:00") + past, speed_up)

    assert state.clock == at("06:00") + past if taken else at("06:00")
    assert state.clock_awaited is not taken


def every_state() -> State:
    """A timetable 20 minutes into its run with an entry in each of the seven
    states. `local` is off the layout, and a person started it with the
    request that takes `local` to its start block still out."""
    timetable = Timetable(
        "evening",
        "crossover-yard",
        at("06:00"),
        DAY_S,
        {"freight": TrainStart("yard_w", "A-to-B")},
        (
            Entry(at("06:01"), "freight", ("dn_e", "up_e"), 2, "meets the express"),
            Entry(at("06:02"), "express", ("up_w",)),
            Entry(at("06:03"), "express", ("yard_e.A",)),
            Entry(at("06:04"), "local", ("dn_w",)),
            Entry(at("06:05"), "freight"),
            Entry(at("06:06"), "freight", ("yard_w.B",)),
            Entry(at("06:07"), "freight", ("dn_e",)),
            Entry(at("06:30"), "express", ("up_e",)),
        ),
    )
    return State(
        timetable,
        RUNNING,
        record=True,
        clock=at("06:20"),
        positioning=("local-ab-1",),
        progress=(
            Progress(ENDED, "freight-ab-1", at("06:05")),
            Progress(REJECTED, "express-ab-1"),
            Progress(CANCELLED, "express-ab-2"),
            Progress(SKIPPED),
            Progress(ENDED),
            Progress(OUT, "freight-ab-2"),
            Progress(),
            Progress(),
        ),
        power="on",
        placed=frozenset({"freight", "express"}),
        in_flight={"local-ab-1": "local", "freight-ab-2": "freight"},
    )


def test_the_state_row_has_the_timetable_and_each_entrys_state() -> None:
    """The fields #1345 lists under "The bus". `request` is on an entry that
    went out as a request, and `ended` on one that ended by arrival, the
    clock's time at the arrival."""
    said = row(every_state())

    assert said == {
        "timetable": "evening",
        "phase": "running",
        "record": True,
        "start": "06:00",
        "repeat": "1d00:00",
        "trains": {"freight": {"at": "yard_w", "facing": "A-to-B"}},
        "positioning": ["local-ab-1"],
        "entries": [
            {
                "at": "06:01",
                "train": "freight",
                "to": ["dn_e", "up_e"],
                "dwell": 2,
                "description": "meets the express",
                "state": "ended",
                "round": 0,
                "request": "freight-ab-1",
                "ended": at("06:05"),
            },
            {
                "at": "06:02",
                "train": "express",
                "to": ["up_w"],
                "state": "rejected",
                "round": 0,
                "request": "express-ab-1",
            },
            {
                "at": "06:03",
                "train": "express",
                "to": ["yard_e.A"],
                "state": "cancelled",
                "round": 0,
                "request": "express-ab-2",
            },
            {
                "at": "06:04",
                "train": "local",
                "to": ["dn_w"],
                "state": "skipped",
                "round": 0,
            },
            {
                "at": "06:05",
                "train": "freight",
                "turn": True,
                "state": "ended",
                "round": 0,
            },
            {
                "at": "06:06",
                "train": "freight",
                "to": ["yard_w.B"],
                "state": "out",
                "round": 0,
                "request": "freight-ab-2",
            },
            {
                "at": "06:07",
                "train": "freight",
                "to": ["dn_e"],
                "state": "held",
                "round": 0,
            },
            {
                "at": "06:30",
                "train": "express",
                "to": ["up_e"],
                "state": "later",
                "round": 0,
            },
        ],
    }
    assert json.loads(json.dumps(said)) == said


def test_the_state_row_with_no_timetable_loaded_has_the_name_null_alone() -> None:
    """The state keeps what it is told for the timetable loaded next."""
    state = clocked(powered(State(), "on"), at("06:00") + 30, 1)
    state = announced(placed(state, frozenset({"freight"})), "freight-9", "freight")

    assert row(state) == {"timetable": None}
    assert due(state) == ()
    assert not starts(state)
    assert (state.clock, state.power) == (at("06:00") + 30, "on")
    assert state.placed == {"freight"}
    assert ended(state, "freight-9", COMPLETED).in_flight == {}


def test_a_state_takes_one_progress_for_each_entry() -> None:
    timetable = running(Entry(at("06:02"), "freight", ("dn_e",))).timetable

    with pytest.raises(ValueError, match="2 for 1 entries"):
        State(timetable, RUNNING, progress=(Progress(), Progress()))


def test_a_restart_releases_nothing_the_row_says_has_gone_out() -> None:
    """The state is built from the row and the document, and takes the
    clock's time from the first clock row."""
    before = every_state()
    assert before.timetable is not None

    state = restarted(json.loads(json.dumps(row(before))), before.timetable)

    assert state is not None
    assert state.timetable == before.timetable
    assert (state.phase, state.record, state.clock) == (RUNNING, True, None)
    assert state.positioning == ("local-ab-1",)
    assert state.progress[:6] == before.progress[:6]
    assert states(state)[6:] == [LATER, LATER]

    state = placed(state, frozenset({"freight", "express"}))
    state = clocked(state, at("06:29"), 1)

    assert states(state) == states(before)
    assert due(state) == ()
    assert due(clocked(state, at("06:30"), 1)) == (
        Release(7, before.timetable.entries[7]),
    )


def test_a_restart_resumes_each_entrys_round_and_state_from_the_row() -> None:
    """Nothing goes out twice: an entry out in round 1 is not released, and
    one that ended in round 1 runs again in round 2."""
    first = Entry(at("06:10"), "freight", ("dn_e",))
    second = Entry(at("06:20"), "express", ("up_w",))
    before = running(first, second, repeat="03:00")
    before = ended(
        released(clocked(before, at("06:10"), 1), 0, "f-1"), "f-1", COMPLETED
    )
    before = ended(
        released(clocked(before, at("06:20"), 1), 1, "e-1"), "e-1", COMPLETED
    )
    before = released(clocked(before, at("09:10"), 1), 0, "f-2")
    before = ended(
        released(clocked(before, at("09:20"), 1), 1, "e-2"), "e-2", COMPLETED
    )
    assert before.timetable is not None
    assert [one["round"] for one in row(before)["entries"]] == [1, 1]

    state = restarted(json.loads(json.dumps(row(before))), before.timetable)

    assert state is not None
    assert rounds(state) == [(OUT, 1), (ENDED, 1)]

    state = placed(listed(state, {"f-2": "freight"}), frozenset({"freight", "express"}))
    state = clocked(state, at("09:30"), 1)

    assert due(state) == ()
    assert rounds(state) == [(OUT, 1), (ENDED, 1)]

    state = clocked(state, at("12:20"), 1)

    assert rounds(state) == [(OUT, 1), (HELD, 2)]
    assert due(state) == (Release(1, second),)


def test_a_restart_keeps_the_rows_entries_where_the_documents_differ() -> None:
    """And the document's railroad, which the row does not say."""
    before = every_state()
    assert before.timetable is not None
    document = Timetable("evening", "crossover-yard", at("07:00"), DAY_S, {}, ())

    state = restarted(row(before), document)

    assert state is not None
    assert state.timetable == before.timetable


def test_a_restart_puts_a_rows_entries_in_order_with_their_progress() -> None:
    before = every_state()
    assert before.timetable is not None
    said = row(before)
    said["entries"].reverse()

    state = restarted(said, before.timetable)

    assert state is not None
    assert state.timetable == before.timetable
    assert state.progress[:6] == before.progress[:6]


def _with(**fields: object) -> dict[str, Any]:
    return row(every_state()) | fields


def _without(field: str) -> dict[str, Any]:
    said = row(every_state())
    del said[field]
    return said


def _with_entry(**fields: object) -> dict[str, Any]:
    said = row(every_state())
    said["entries"][0] |= fields
    return said


def _without_round() -> dict[str, Any]:
    said = row(every_state())
    del said["entries"][0]["round"]
    return said


@pytest.mark.parametrize(
    "said",
    [
        None,
        "evening",
        {"timetable": None},
        _with(timetable="morning"),
        _with(phase="paused"),
        _with(phase="over"),
        _with(record="yes"),
        _with(start=360),
        _with(trains=[]),
        _with(positioning="local-ab-1"),
        _with(positioning=[7]),
        _with(entries={}),
        _with(entries=["06:01"]),
        _without("phase"),
        _without("entries"),
        _with_entry(state="late"),
        _with_entry(round=-1),
        _with_entry(round=True),
        _with_entry(round="1"),
        _with_entry(round=None),
        _without_round(),
        _with_entry(request=7),
        _with_entry(ended="06:05"),
        _with_entry(ended=True),
        _with_entry(at="6:01"),
        _with_entry(turn=True),
    ],
)
def test_a_row_that_cannot_be_read_restarts_no_timetable(said: object) -> None:
    document = every_state().timetable
    assert document is not None

    assert restarted(said, document) is None


YARD = {"freight": TrainStart("yard_w", "A-to-B")}


def told(time: int, power: str = "on") -> State:
    """No timetable loaded, a clock row at `time`, power as given and
    `freight` on the layout."""
    state = clocked(powered(State(), power), time, 1)
    return placed(state, frozenset({"freight"}))


def test_untitled_is_made_with_power_on_a_clock_row_and_the_trains_told() -> None:
    assert untitled(told(at("06:00") + 30))
    assert not untitled(told(at("06:00") + 30, "off"))
    assert not untitled(told(at("06:00") + 30, "draining"))
    assert not untitled(placed(powered(State(), "on"), frozenset({"freight"})))
    assert not untitled(clocked(powered(State(), "on"), at("06:00"), 1))
    assert not untitled(powered(running(), "on"))


def test_a_new_timetable_starts_at_the_clocks_minute_and_is_running() -> None:
    before = announced(told(at("06:00") + 30), "freight-9", "freight")

    state = made(before, "untitled", "crossover-yard", YARD)

    assert row(state) == {
        "timetable": "untitled",
        "phase": "running",
        "record": True,
        "start": "06:00",
        "repeat": "1d00:00",
        "trains": {"freight": {"at": "yard_w", "facing": "A-to-B"}},
        "positioning": [],
        "entries": [],
    }
    assert state.timetable is not None
    assert state.timetable.layout == "crossover-yard"
    assert (state.clock, state.power) == (before.clock, "on")
    assert (state.placed, state.in_flight) == (before.placed, before.in_flight)


def test_a_new_timetable_made_on_day_1_puts_the_clock_on_day_0() -> None:
    """At the same time of day to the second, so the face does not move."""
    state = made(told(at("1d06:00") + 30), "untitled", "crossover-yard", YARD)

    assert row(state)["start"] == "06:00"
    assert row(state)["phase"] == "running"
    assert state.clock == at("06:00") + 30


def test_a_new_timetable_replaces_the_one_loaded() -> None:
    before = clocked(every_state(), at("09:15") + 59, 1)

    state = made(before, "morning", "crossover-yard", {})

    assert row(state)["timetable"] == "morning"
    assert row(state)["start"] == "09:15"
    assert (state.positioning, state.progress) == ((), ())
    assert state.clock == at("09:15") + 59


def test_a_new_timetable_takes_a_name_the_document_takes() -> None:
    with pytest.raises(ValueError, match="a name is not empty"):
        made(told(at("06:00")), "a/b", "crossover-yard", {})


def test_a_new_timetable_by_name_is_made_only_with_power_off() -> None:
    assert new(told(at("06:00"), "off"))
    assert not new(told(at("06:00"), "on"))
    assert not new(told(at("06:00"), "draining"))
    assert not new(placed(State(), frozenset({"freight"})))
    assert not new(clocked(State(), at("06:00"), 1))
    assert new(powered(clocked(every_state(), at("06:20"), 1), "off"))


def recording_from(hh_mm: str) -> State:
    """`untitled`, made when the clock read `hh_mm`, with `freight` on the
    layout and power on."""
    return made(told(at(hh_mm)), "untitled", "crossover-yard", YARD)


def test_a_drag_is_recorded_as_an_entry_that_is_out_and_follows_its_request() -> None:
    state = clocked(recording_from("06:00"), at("06:02") + 10, 1)

    state = dragged(state, "freight", ("dn_e", "up_e"), "freight-ab-1")

    assert row(state)["entries"] == [
        {
            "at": "06:02",
            "train": "freight",
            "to": ["dn_e", "up_e"],
            "state": "out",
            "round": 0,
            "request": "freight-ab-1",
        }
    ]
    assert state.in_flight == {"freight-ab-1": "freight"}
    assert due(state) == ()

    state = ended(clocked(state, at("06:05"), 1), "freight-ab-1", COMPLETED)

    assert row(state)["entries"][0] | {"at": "", "to": []} == {
        "at": "",
        "train": "freight",
        "to": [],
        "state": "ended",
        "round": 0,
        "request": "freight-ab-1",
        "ended": at("06:05"),
    }
    assert state.in_flight == {}


@pytest.mark.parametrize("how", [REJECTED, CANCELLED])
def test_a_recorded_entry_whose_request_is_refused_stays_in_the_timetable(
    how: str,
) -> None:
    state = dragged(recording_from("06:00"), "freight", ("dn_e",), "freight-ab-1")

    state = ended(state, "freight-ab-1", how)

    assert row(state)["entries"] == [
        {
            "at": "06:00",
            "train": "freight",
            "to": ["dn_e"],
            "state": how,
            "round": 0,
            "request": "freight-ab-1",
        }
    ]


def test_a_recorded_entry_goes_after_the_last_entry_at_or_before_its_time() -> None:
    """The clock set back to 06:03 puts the third drag before the two made
    at 06:05, which keep the order they were made in."""
    state = replace(recording_from("06:00"), clock=at("06:05"))
    state = dragged(state, "freight", ("dn_e",), "freight-ab-1")
    state = dragged(state, "express", ("up_e",), "express-ab-1")
    state = clocked(state, at("06:03") + 59, 1)

    state = dragged(state, "local", ("dn_w",), "local-ab-1")

    assert [(one["at"], one["request"]) for one in row(state)["entries"]] == [
        ("06:03", "local-ab-1"),
        ("06:05", "freight-ab-1"),
        ("06:05", "express-ab-1"),
    ]
    assert states(state) == [OUT, OUT, OUT]


def test_a_turn_round_is_recorded_as_an_entry_that_has_ended() -> None:
    state = clocked(recording_from("06:00"), at("06:10") + 5, 1)
    state = dragged(state, "freight", ("dn_e",), "freight-ab-1")

    state = turned_round(state, "express")

    assert row(state)["entries"][1] == {
        "at": "06:10",
        "train": "express",
        "turn": True,
        "state": "ended",
        "round": 0,
    }
    assert states(state) == [OUT, ENDED]


def test_with_record_off_a_drag_is_a_request_and_a_turn_round_nothing() -> None:
    state = recording(recording_from("06:00"), False)

    assert row(state)["record"] is False

    state = turned_round(dragged(state, "freight", ("dn_e",), "freight-ab-1"), "local")

    assert row(state)["entries"] == []
    assert state.in_flight == {"freight-ab-1": "freight"}

    state = dragged(recording(state, True), "freight", ("up_e",), "freight-ab-2")

    assert [one["request"] for one in row(state)["entries"]] == ["freight-ab-2"]


def test_a_drag_to_no_arrival_end_is_not_recorded_as_a_turn_round() -> None:
    """An entry with no arrival ends is a turn-round, which this is not."""
    state = dragged(recording_from("06:00"), "freight", (), "freight-ab-1")

    assert row(state)["entries"] == []
    assert state.in_flight == {"freight-ab-1": "freight"}


def test_record_is_no_ones_to_switch_with_no_timetable_loaded() -> None:
    assert recording(State(), True) == State()


def test_a_drag_in_round_1_is_stored_within_the_repeat_and_is_out_in_round_1() -> None:
    state = running(start="06:00", repeat="03:00")
    state = replace(state, record=True, clock=at("09:20") + 30)
    state = placed(state, frozenset({"freight"}))

    state = dragged(state, "freight", ("dn_e",), "freight-ab-1")
    state = turned_round(state, "freight")

    assert row(state)["entries"] == [
        {
            "at": "06:20",
            "train": "freight",
            "to": ["dn_e"],
            "state": "out",
            "round": 1,
            "request": "freight-ab-1",
        },
        {
            "at": "06:20",
            "train": "freight",
            "turn": True,
            "state": "ended",
            "round": 1,
        },
    ]


def test_nothing_is_recorded_in_a_timetable_that_has_not_started() -> None:
    state = replace(loaded(), record=True, clock=at("06:00"))

    state = turned_round(dragged(state, "freight", ("dn_e",), "freight-ab-1"), "local")

    assert row(state)["entries"] == []


def test_nothing_is_recorded_after_a_restart_until_a_clock_row() -> None:
    """An entry takes its time from the clock, and the state has none yet."""
    before = recording_from("06:00")
    assert before.timetable is not None
    state = restarted(row(before), before.timetable)
    assert state is not None

    state = dragged(state, "freight", ("dn_e",), "freight-ab-1")

    assert row(state)["entries"] == []
    assert state.in_flight == {"freight-ab-1": "freight"}


def released_on_load(state: State) -> tuple[Release, ...]:
    """What is due once the timetable `state` recorded is loaded from its
    document and started, with `freight` on the layout and power on."""
    assert state.timetable is not None
    told = placed(powered(State(), "on"), frozenset({"freight"}))
    return due(started(release_loaded(told, state.timetable)))


def test_a_clock_set_back_before_the_first_entry_moves_the_start() -> None:
    """Made with the clock at 18:51, then set to 10:00."""
    state = clocked(recording_from("18:51"), at("10:00") + 20, 1)

    assert row(state)["start"] == "10:00"
    assert state.clock == at("10:00") + 20

    state = dragged(clocked(state, at("10:00") + 21, 1), "freight", ("dn_e",), "f-1")

    assert row(state)["entries"][0]["at"] == "10:00"
    assert released_on_load(state) == (
        Release(0, Entry(at("10:00"), "freight", ("dn_e",))),
    )


def test_a_clock_set_forward_before_the_first_entry_moves_the_start() -> None:
    state = clocked(recording_from("06:00"), at("1d09:30") + 15, 60)

    assert row(state)["start"] == "09:30"
    assert state.clock == at("09:30") + 15

    state = dragged(state, "freight", ("dn_e",), "f-1")

    first = row(state)["entries"][0]
    assert (first["at"], first["round"]) == ("09:30", 0)
    assert released_on_load(state) == (
        Release(0, Entry(at("09:30"), "freight", ("dn_e",))),
    )


@pytest.mark.parametrize("ahead", [0, 60, 120])
def test_rows_up_to_two_beats_apart_leave_the_start(ahead: int) -> None:
    """The clock running at 60, from 06:00:30."""
    state = made(told(at("06:00") + 30), "untitled", "crossover-yard", YARD)

    state = clocked(state, at("06:00") + 30 + ahead, 60)

    assert row(state)["start"] == "06:00"
    assert state.clock == at("06:00") + 30 + ahead


def test_rows_of_the_clock_running_on_leave_the_start() -> None:
    state = made(told(at("06:00") + 30), "untitled", "crossover-yard", YARD)

    for beat in range(1, 4):
        state = clocked(state, at("06:00") + 30 + 60 * beat, 60)

    assert row(state)["start"] == "06:00"
    assert state.clock == at("06:03") + 30


@pytest.mark.parametrize("time", [at("05:00"), at("09:00")])
def test_a_clock_set_after_the_first_entry_leaves_the_start(time: int) -> None:
    state = dragged(recording_from("06:00"), "freight", ("dn_e",), "f-1")

    state = clocked(state, time, 1)

    assert row(state)["start"] == "06:00"
    assert state.clock == time


@pytest.mark.parametrize("time", [at("05:00"), at("09:00")])
def test_a_clock_set_with_record_off_or_loaded_leaves_the_start(time: int) -> None:
    off = clocked(recording(recording_from("06:00"), False), time, 1)
    waiting = clocked(replace(loaded(), record=True, clock=at("06:00")), time, 1)

    assert (row(off)["start"], off.clock) == ("06:00", time)
    assert (row(waiting)["start"], waiting.clock) == ("06:00", time)


def test_the_first_row_after_a_restart_leaves_the_start() -> None:
    before = recording_from("06:00")
    assert before.timetable is not None
    state = restarted(row(before), before.timetable)
    assert state is not None

    state = clocked(state, at("10:00"), 1)

    assert row(state)["start"] == "06:00"
    assert state.clock == at("10:00")


def test_after_a_restart_an_entry_out_whose_request_is_not_listed_has_ended() -> None:
    """The request ended while the scheduler was down, so the entry has no
    time of arrival, whether or not a clock row came first."""
    before = dragged(recording_from("06:00"), "freight", ("dn_e",), "freight-ab-1")
    before = dragged(before, "express", ("up_e",), "express-ab-1")
    assert before.timetable is not None
    state = restarted(row(before), before.timetable)
    assert state is not None
    state = clocked(state, at("06:09"), 1)

    state = listed(state, {"express-ab-1": "express", "local-9": "local"})

    assert row(state)["entries"] == [
        {
            "at": "06:00",
            "train": "freight",
            "to": ["dn_e"],
            "state": "ended",
            "round": 0,
            "request": "freight-ab-1",
        },
        {
            "at": "06:00",
            "train": "express",
            "to": ["up_e"],
            "state": "out",
            "round": 0,
            "request": "express-ab-1",
        },
    ]
    assert state.in_flight == {"express-ab-1": "express", "local-9": "local"}


def test_an_entry_moved_to_later_than_the_clock_is_released_at_the_new_time() -> None:
    """And not at the old one."""
    entry = Entry(at("06:05"), "freight", ("dn_e",))
    moved = replace(entry, at=at("06:10"))
    state = clocked(running(entry), at("06:02"), 1)

    state = changed(state, entry, moved)
    state = clocked(state, at("06:05"), 1)

    assert due(state) == ()
    assert states(state) == [LATER]

    state = clocked(state, at("06:09") + 59, 1)

    assert due(state) == ()

    state = clocked(state, at("06:10"), 1)

    assert due(state) == (Release(0, moved),)


def test_an_entry_held_for_its_train_is_later_again_once_moved_past_the_clock() -> None:
    first = Entry(at("06:02"), "freight", ("dn_e",))
    second = Entry(at("06:03"), "freight", ("yard_w",))
    state = released(clocked(running(first, second), at("06:04"), 1), 0, "freight-ab-1")
    assert states(state) == [OUT, HELD]

    state = changed(state, second, replace(second, at=at("06:08")))
    state = ended(state, "freight-ab-1", COMPLETED)

    assert states(state) == [ENDED, LATER]
    assert due(state) == ()
    assert [one.index for one in due(clocked(state, at("06:08"), 1))] == [1]


def test_an_entry_moved_to_a_time_the_clock_has_passed_is_due_at_once() -> None:
    entry = Entry(at("06:30"), "freight", ("dn_e",))
    moved = replace(entry, at=at("06:01"))
    state = clocked(running(entry), at("06:02"), 1)

    assert due(changed(state, entry, moved)) == (Release(0, moved),)


def test_a_moved_entry_takes_its_state_request_and_ending_with_it() -> None:
    """Each entry's progress stays with its entry, moved later or earlier."""
    first = Entry(at("06:02"), "freight", ("dn_e",))
    second = Entry(at("06:03"), "express", ("up_e",))
    third = Entry(at("06:20"), "local", ("dn_w",))
    state = clocked(running(first, second, third), at("06:03"), 1)
    state = released(released(state, 0, "freight-ab-1"), 1, "express-ab-1")
    state = ended(clocked(state, at("06:04"), 1), "freight-ab-1", COMPLETED)
    arrived = Progress(ENDED, "freight-ab-1", at("06:04"))

    later = changed(state, first, replace(first, at=at("06:25")))

    assert later.timetable is not None
    assert [entry.train for entry in later.timetable.entries] == [
        "express",
        "local",
        "freight",
    ]
    assert later.progress == (Progress(OUT, "express-ab-1"), Progress(), arrived)

    earlier = changed(later, third, replace(third, at=at("06:01")))

    assert earlier.progress == (Progress(HELD), Progress(OUT, "express-ab-1"), arrived)
    assert due(earlier) == (Release(0, replace(third, at=at("06:01"))),)


def test_a_moved_entry_keeps_its_round() -> None:
    entry = Entry(at("06:10"), "freight", ("dn_e",))
    moved = replace(entry, at=at("08:00"))
    state = running(entry, repeat="03:00")
    state = ended(released(clocked(state, at("06:10"), 1), 0, "f-1"), "f-1", COMPLETED)
    state = clocked(state, at("09:30"), 1)
    assert rounds(state) == [(HELD, 1)]

    state = changed(state, entry, moved)

    assert rounds(state) == [(LATER, 1)]
    assert due(clocked(state, at("11:00"), 1)) == (Release(0, moved),)


def test_a_deleted_entry_takes_its_progress_and_leaves_its_request_in_flight() -> None:
    first = Entry(at("06:02"), "freight", ("dn_e",))
    second = Entry(at("06:05"), "express", ("up_e",))
    state = released(clocked(running(first, second), at("06:02"), 1), 0, "freight-ab-1")

    state = changed(state, first, None)

    assert state.timetable is not None
    assert state.timetable.entries == (second,)
    assert state.progress == (Progress(),)
    assert state.in_flight == {"freight-ab-1": "freight"}

    state = ended(state, "freight-ab-1", COMPLETED)

    assert state.progress == (Progress(),)
    assert state.in_flight == {}


def test_a_change_names_the_first_entry_equal_to_it_or_none() -> None:
    entry = Entry(at("06:02"), "freight", ("dn_e",))
    state = clocked(running(entry, entry), at("06:02"), 1)
    state = released(state, 0, "freight-ab-1")
    described = replace(entry, description="the first of two")

    assert changed(state, replace(entry, dwell=1), None) == state
    assert changed(State(), entry, described) == State()

    state = changed(state, entry, described)

    assert state.timetable is not None
    assert state.timetable.entries == (described, entry)
    assert state.progress == (Progress(OUT, "freight-ab-1"), Progress(HELD))


def test_a_change_to_a_time_outside_the_repeat_is_not_taken() -> None:
    """Before the start, or at the start plus the repeat or after."""
    entry = Entry(at("06:05"), "freight", ("dn_e",))
    state = running(entry, repeat="03:00")

    for outside in ("05:59", "09:00", "1d06:02"):
        assert changed(state, entry, replace(entry, at=at(outside))) == state
    assert changed(state, entry, replace(entry, at=at("08:59"))) != state


EARLY = Entry(at("06:02"), "freight", ("dn_e",))
EXPRESS = Entry(at("06:05"), "express", ("up_e",))
LATE = Entry(at("08:00"), "freight", ("dn_w",))


def stopped(state: State, time: str, *progress: Progress) -> State:
    """`state` with power off, the clock at `time` and each entry's
    `progress`."""
    return replace(state, power="off", clock=at(time), progress=progress)


def test_a_shorter_repeat_moves_every_entry_to_the_clocks_round() -> None:
    """The clock at 1d07:00 is in round 1 of a day and round 8 of 3 hours.
    Only the entries of round 8 whose time has passed go out (#1373)."""
    state = running(EARLY, EXPRESS, LATE)
    state = stopped(state, "1d07:00", *(Progress(round=1),) * 3)

    state = repeated(state, at("03:00"))

    assert rounds(state) == [(HELD, 8), (HELD, 8), (LATER, 8)]
    state = powered(state, "on")
    assert due(state) == (Release(0, EARLY), Release(1, EXPRESS))


def test_a_longer_repeat_moves_every_entry_to_the_clocks_round() -> None:
    """The clock at 1d07:00 is in round 8 of 3 hours and round 1 of a day.
    An entry whose time in round 1 has passed goes out (#1373)."""
    state = running(EARLY, EXPRESS, LATE, repeat="03:00")
    state = stopped(state, "1d07:00", *(Progress(round=8),) * 3)

    state = repeated(state, DAY_S)

    assert rounds(state) == [(HELD, 1), (HELD, 1), (LATER, 1)]
    state = powered(state, "on")
    assert due(state) == (Release(0, EARLY), Release(1, EXPRESS))


def test_a_train_a_round_behind_stays_a_round_behind() -> None:
    """The freight is still out in round 0 when the clock is in round 1, and
    its 08:00 entry waits for it in round 7 of 3 hours as it did in round 0
    of a day (#1373)."""
    state = running(EARLY, EXPRESS, LATE)
    state = stopped(
        state, "1d07:00", Progress(OUT, "f-1"), Progress(round=1), Progress()
    )

    state = repeated(state, at("03:00"))

    assert rounds(state) == [(OUT, 7), (HELD, 8), (HELD, 7)]
    state = powered(state, "on")
    assert due(state) == (Release(1, EXPRESS),)
    state = released(state, 1, "e-1")
    assert due(ended(state, "f-1", COMPLETED)) == (Release(2, LATE),)


def test_a_shift_below_round_0_puts_the_lowest_entry_in_round_0() -> None:
    """From round 8 of 3 hours to round 1 of a day is 7 rounds back, which
    would put the freight, 2 rounds behind, in round -1. Every entry moves 6
    rounds back instead, and the freight's 08:00 entry still waits for its
    06:02 one (#1373)."""
    state = running(EARLY, EXPRESS, LATE, repeat="03:00")
    state = stopped(
        state,
        "1d07:00",
        Progress(OUT, "f-1", round=6),
        Progress(ENDED, "e-1", round=8),
        Progress(round=6),
    )

    state = repeated(state, DAY_S)

    assert rounds(state) == [(OUT, 0), (ENDED, 2), (HELD, 0)]
    state = powered(state, "on")
    assert due(state) == ()
    assert due(ended(state, "f-1", COMPLETED)) == (Release(2, LATE),)


def test_in_starting_a_repeat_leaves_every_round_as_it_was() -> None:
    state = replace(running(EARLY, EXPRESS, LATE), phase=STARTING)
    state = stopped(state, "1d07:00", *(Progress(round=1),) * 3)

    state = repeated(state, at("03:00"))

    assert state.timetable is not None
    assert state.timetable.repeat == at("03:00")
    assert rounds(state) == [(LATER, 1)] * 3


def test_with_no_clock_told_a_repeat_leaves_every_round_as_it_was() -> None:
    """As after a restart, until the first clock row."""
    state = running(EARLY, EXPRESS, LATE)
    state = replace(state, power="off", clock=None, progress=(Progress(round=1),) * 3)

    state = repeated(state, at("03:00"))

    assert rounds(state) == [(LATER, 1)] * 3


def test_a_rename_changes_the_name_and_nothing_else() -> None:
    state = every_state()

    assert row(renamed(state, "morning")) == row(state) | {"timetable": "morning"}
    assert renamed(State(), "morning") == State()
    for name in ("a/b", ".hidden", ""):
        with pytest.raises(ValueError):
            renamed(state, name)


def halted(
    state: State, time: str, trains: dict[str, TrainStart] | None = None
) -> State:
    """`state` with the clock at `time` and then stopped, told that the
    trains stand as `trains` says."""
    state = clocked(state, at(time), 1)
    assert stops(state)
    return release_stopped(state, trains or {})


def test_a_stop_notes_the_clocks_minute_and_releases_nothing_after() -> None:
    """The 06:10 entry is held at the stop, and no entry is due then or
    after later clock rows (#1673)."""
    first = Entry(at("06:10"), "freight", ("dn_e",))
    second = Entry(at("06:30"), "express", ("up_w",))
    state = running(first, second)
    state = clocked(state, at("06:10") + 30, 1)
    assert due(state) == (Release(0, first),)

    state = release_stopped(state, {})

    assert state.phase == STOPPED
    assert state.stop is not None
    assert state.stop.at == at("06:10")
    assert due(state) == ()
    for time in ("06:30", "1d06:10", "1d06:30"):
        assert due(clocked(state, at(time), 1)) == ()


def test_a_clock_row_while_stopped_changes_no_entrys_state_or_round() -> None:
    """A row past the start of round 1 included."""
    first = Entry(at("06:10"), "freight", ("dn_e",))
    second = Entry(at("07:00"), "express", ("up_w",))
    state = running(first, second, repeat="03:00")
    state = ended(released(clocked(state, at("06:10"), 1), 0, "f-1"), "f-1", COMPLETED)
    state = halted(state, "06:20")
    before = rounds(state)

    for time in ("07:00", "09:10", "1d09:10"):
        assert rounds(clocked(state, at(time), 1)) == before
    assert before == [(ENDED, 0), (LATER, 0)]


def test_an_entry_out_at_the_stop_that_arrives_ends_at_the_stop() -> None:
    """Its train's dwell then runs from where the timetable goes on."""
    entry = Entry(at("06:10"), "freight", ("dn_e",))
    state = released(clocked(running(entry), at("06:10"), 1), 0, "f-1")
    state = halted(state, "06:12")

    state = ended(clocked(state, at("06:40"), 1), "f-1", COMPLETED)

    assert state.progress[0].state == ENDED
    assert state.progress[0].ended == at("06:12")


STOP_STARTS = {
    "freight": TrainStart("yard_w", "A-to-B"),
    "express": TrainStart("platform", "B-to-A"),
    "local": TrainStart("dn_w", "A-to-B"),
}


def named(*entries: Entry) -> State:
    """`running` with a timetable whose `trains` are `STOP_STARTS`."""
    state = running(*entries)
    assert state.timetable is not None
    return replace(state, timetable=replace(state.timetable, trains=STOP_STARTS))


def test_a_stop_notes_where_each_named_train_at_rest_on_the_layout_stands() -> None:
    """`freight` is at rest, `express` has a request in flight, `local` is
    off the layout and `goods` is not named (#1673)."""
    state = announced(named(), "e-1", "express")
    stands = {
        "freight": TrainStart("dn_e", "B-to-A"),
        "express": TrainStart("platform", "A-to-B"),
        "goods": TrainStart("up_e", "A-to-B"),
    }

    state = halted(state, "06:05", stands)

    assert state.stop is not None
    assert state.stop.trains == {"freight": TrainStart("dn_e", "B-to-A")}


def test_a_train_is_noted_when_the_last_request_it_had_at_the_stop_ends() -> None:
    """Not when the first ends, and a request announced after the stop does
    not hold it back. It takes where it stands then (#1673)."""
    state = announced(announced(named(), "e-1", "express"), "e-2", "express")
    state = halted(state, "06:05", {"express": TrainStart("platform", "A-to-B")})
    state = announced(state, "e-3", "express")

    state = ended(state, "e-1", COMPLETED, TrainStart("dn_e", "A-to-B"))

    assert state.stop is not None
    assert state.stop.trains == {}

    state = ended(state, "e-2", CANCELLED, TrainStart("up_e", "B-to-A"))

    assert state.stop is not None
    assert state.stop.trains == {"express": TrainStart("up_e", "B-to-A")}
    assert state.in_flight == {"e-3": "express"}


def test_a_train_whose_request_ends_off_the_layout_is_not_noted() -> None:
    stands = {"express": TrainStart("platform", "A-to-B")}
    state = halted(announced(named(), "e-1", "express"), "06:05", stands)

    state = ended(state, "e-1", CANCELLED)

    assert state.stop is not None
    assert state.stop.trains == {}


def test_in_stopped_a_repeat_moves_the_rounds_by_the_time_of_the_stop() -> None:
    """Stopped at 1d07:00, in round 1 of a day and round 8 of 3 hours. The
    clock has run on to 2d10:00, round 17 of 3 hours, which is not read."""
    state = running(EARLY, EXPRESS, LATE)
    state = replace(state, progress=(Progress(round=1),) * 3)
    state = halted(state, "1d07:00")
    state = powered(clocked(state, at("2d10:00"), 1), "off")

    assert rounds(repeated(state, at("03:00"))) == [(HELD, 8), (HELD, 8), (LATER, 8)]
    assert rounds(repeated(powered(state, "on"), at("03:00"))) == [
        (HELD, 1),
        (HELD, 1),
        (LATER, 1),
    ]


def test_a_load_and_a_new_timetable_over_a_stopped_one_have_no_stop() -> None:
    state = powered(halted(named(EARLY), "06:05"), "off")
    later = Timetable("morning", "crossover-yard", at("09:00"), DAY_S, {}, ())

    for after in (release_loaded(state, later), made(state, "night", "yard", {})):
        assert after.stop is None
        assert "stop" not in row(after)


def test_the_row_has_stop_in_stopped_and_none_in_running_or_after_a_load() -> None:
    """`stop.at` in the time form, day included, and `stop.trains` as
    `trains` has them."""
    state = named(EARLY)
    loaded_state = loaded(EARLY)

    assert "stop" not in row(state)
    assert "stop" not in row(loaded_state)

    said = row(halted(state, "1d06:05", {"freight": TrainStart("dn_e", "B-to-A")}))

    assert said["phase"] == "stopped"
    assert said["stop"] == {
        "at": "1d06:05",
        "trains": {"freight": {"at": "dn_e", "facing": "B-to-A"}},
    }


def stopped_row() -> tuple[dict[str, Any], Timetable]:
    """The row of a timetable stopped at 06:05 with `freight` noted in
    `dn_e`, its 06:02 entry ended and its 08:00 one later, and the
    document."""
    state = named(EARLY, EXPRESS, LATE)
    state = ended(released(clocked(state, at("06:02"), 1), 0, "f-1"), "f-1", COMPLETED)
    state = halted(state, "06:05", {"freight": TrainStart("dn_e", "B-to-A")})
    assert state.timetable is not None
    return json.loads(json.dumps(row(state))), state.timetable


def test_a_restart_from_a_stopped_row_stays_stopped_and_releases_nothing() -> None:
    said, document = stopped_row()

    state = restarted(said, document)

    assert state is not None
    assert state.phase == STOPPED
    assert state.stop is not None
    assert state.stop.at == at("06:05")
    assert state.stop.trains == {"freight": TrainStart("dn_e", "B-to-A")}
    assert row(state) == said

    state = placed(powered(state, "on"), frozenset({"freight", "express"}))
    for time in ("06:05", "08:00", "1d06:05"):
        state = clocked(state, at(time), 1)
        assert due(state) == ()
        assert not starts(state)


def _stop_with(**fields: object) -> dict[str, Any]:
    said, _ = stopped_row()
    said["stop"] |= fields
    return said


def _stopped_without_stop() -> dict[str, Any]:
    said, _ = stopped_row()
    del said["stop"]
    return said


@pytest.mark.parametrize(
    "said",
    [
        _stopped_without_stop(),
        stopped_row()[0] | {"phase": "running"},
        _stop_with(at="6:05"),
        _stop_with(at=None),
        _stop_with(trains=[]),
        _stop_with(trains={"freight": {"at": "dn_e", "facing": "up"}}),
        stopped_row()[0] | {"stop": "06:05"},
    ],
)
def test_a_stop_that_cannot_be_read_restarts_no_timetable(said: object) -> None:
    """A `stopped` row with no `stop`, a `running` one with one, and a
    `stop` whose `at` or `trains` does not read."""
    assert restarted(said, stopped_row()[1]) is None


def test_an_entry_held_at_the_stop_reads_held_while_stopped() -> None:
    """The 06:05 entry waits on the 06:02 one, which is out. A stop changes
    its state in no way, and nor do later clock rows (#1673)."""
    first = Entry(at("06:02"), "freight", ("dn_e",))
    second = Entry(at("06:05"), "freight", ("dn_w",))
    state = released(clocked(running(first, second), at("06:02"), 1), 0, "f-1")
    state = clocked(state, at("06:06") + 30, 1)
    assert states(state) == [OUT, HELD]

    state = release_stopped(state, {})

    assert states(state) == [OUT, HELD]
    for time in ("06:30", "1d06:10"):
        assert states(clocked(state, at(time), 1)) == [OUT, HELD]


def test_an_entry_held_on_a_request_that_ends_while_stopped_stays_held() -> None:
    """It is due at `stop.at`, and only the stop keeps it back (#1673)."""
    first = Entry(at("06:02"), "freight", ("dn_e",))
    second = Entry(at("06:05"), "freight", ("dn_w",))
    state = released(clocked(running(first, second), at("06:02"), 1), 0, "f-1")
    state = halted(state, "06:06")

    state = ended(clocked(state, at("06:30"), 1), "f-1", COMPLETED)

    assert states(state) == [ENDED, HELD]
    assert due(state) == ()


def test_an_entry_after_the_stop_reads_later_whatever_the_clock_says() -> None:
    entry = Entry(at("06:10"), "freight", ("dn_e",))
    state = halted(running(entry), "06:05")

    for time in ("06:10", "07:00", "1d06:10"):
        assert states(clocked(state, at(time), 1)) == [LATER]


# -- a person starts a stopped timetable, and it goes on (#1674) ---------------


def put_back(state: State) -> State:
    """`state` started again by a person after a stop: `starting`."""
    assert resumes(state)
    return resumed(state)


def test_only_a_stopped_timetable_is_put_back_to_starting() -> None:
    """`stop` stays. A running and a starting timetable, and none, are not
    put back."""
    state = halted(named(EARLY), "06:05")

    state = put_back(state)

    assert state.phase == STARTING
    assert state.stop is not None
    assert row(state)["stop"]["at"] == "06:05"
    assert not resumes(state)
    assert not resumes(named(EARLY))
    assert not resumes(State())


def after_a_stop(standing: dict[str, str]) -> State:
    """A timetable stopped at 06:05 with `freight` noted in `dn_e` and
    `express` in `platform`, put back to `starting` with power on, told
    that the trains stand as `standing` says."""
    stands = {
        "freight": TrainStart("dn_e", "B-to-A"),
        "express": TrainStart("platform", "A-to-B"),
    }
    state = put_back(powered(halted(named(), "06:05", stands), "on"))
    return standing_in(state, standing)


AT_STOP = {"freight": "dn_e", "express": "platform"}


def test_after_a_stop_a_train_out_of_the_block_it_stood_in_holds_the_start() -> None:
    """The block `stop.trains` names, not the one the timetable's `trains`
    names, and a train crossing a transit stands in no block."""
    assert starts(after_a_stop(AT_STOP))
    assert not starts(after_a_stop({"freight": "yard_w", "express": "platform"}))
    assert not starts(
        standing_in(after_a_stop(AT_STOP), AT_STOP, frozenset({"freight"}))
    )


def test_after_a_stop_off_the_layout_unnamed_or_turned_does_not_hold_the_start() -> (
    None
):
    """`express` is off the layout, `local` is named by the timetable and
    not by `stop.trains`, and `freight` faces the other way than noted."""
    state = located(
        after_a_stop({}),
        {"freight": TrainStart("dn_e", "A-to-B")},
        {"freight": "dn_e", "local": "yard_e"},
        frozenset({"local"}),
    )

    assert starts(state)


def test_going_on_after_a_stop_sets_the_clock_to_the_stop_and_keeps_the_entries() -> (
    None
):
    """The 06:02 entry is out, the 06:05 one held on it, the 07:00 one
    later. The clock has run on to 06:40. Rows before 06:05, and more than
    two beats past it, are passed over."""
    first = Entry(at("06:02"), "freight", ("dn_e",))
    second = Entry(at("06:05"), "freight", ("dn_w",))
    third = Entry(at("07:00"), "express", ("up_e",))
    state = released(clocked(named(first, second, third), at("06:02"), 1), 0, "f-1")
    state = clocked(state, at("06:05") + 30, 1)
    before = row(state)["entries"]
    state = halted(state, "06:05")
    assert row(state)["entries"] == before
    state = put_back(clocked(state, at("06:40"), 1))
    assert row(state)["entries"] == before

    state = started(state)

    assert (state.phase, state.clock, state.stop) == (RUNNING, at("06:05"), None)
    assert "stop" not in row(state)
    assert row(state)["entries"] == before
    for time in (at("06:40"), at("06:04"), at("06:05") + 3):
        moved = clocked(state, time, 1)
        assert (moved.clock, moved.clock_awaited) == (at("06:05"), True)

    state = clocked(state, at("06:05") + 2, 1)

    assert (state.clock, state.clock_awaited) == (at("06:05") + 2, False)
    assert row(state)["entries"] == before


def test_an_entry_five_minutes_after_the_stop_is_due_five_minutes_after_going_on() -> (
    None
):
    entry = Entry(at("06:10"), "freight", ("dn_e",))
    state = put_back(clocked(halted(named(entry), "06:05"), at("07:30"), 1))

    state = clocked(started(state), at("06:05"), 1)

    assert due(state) == ()
    assert due(clocked(state, at("06:09") + 59, 1)) == ()
    assert due(clocked(state, at("06:10"), 1)) == (Release(0, entry),)


def test_a_train_that_arrived_in_the_break_stands_its_dwell_after_going_on() -> None:
    """It arrived at 06:30, with the stop at 06:05 and a dwell of 4 minutes.
    Its next entry is due at 06:06 and waits to 06:09."""
    first = Entry(at("06:02"), "freight", ("dn_e",), dwell=4)
    second = Entry(at("06:06"), "freight", ("dn_w",))
    state = released(clocked(named(first, second), at("06:02"), 1), 0, "f-1")
    state = halted(state, "06:05")
    state = ended(clocked(state, at("06:30"), 1), "f-1", COMPLETED)
    state = put_back(state)

    state = clocked(started(state), at("06:05"), 1)

    for time in ("06:06", "06:08"):
        assert due(clocked(state, at(time) + 59, 1)) == ()
    assert due(clocked(state, at("06:09"), 1)) == (Release(1, second),)


def test_in_the_starting_after_a_stop_a_repeat_reads_the_stop_for_the_clock() -> None:
    """Stopped at 1d07:00: round 8 of 3 hours. The clock has run on to
    2d10:00, which is not read."""
    state = running(EARLY, EXPRESS, LATE)
    state = replace(state, progress=(Progress(round=1),) * 3)
    state = put_back(halted(state, "1d07:00"))
    state = powered(clocked(state, at("2d10:00"), 1), "off")

    assert rounds(repeated(state, at("03:00"))) == [(HELD, 8), (HELD, 8), (LATER, 8)]


def test_in_the_starting_after_a_stop_nothing_is_released_or_recorded() -> None:
    """A clock row past an entry, a drag with Record on, and the arrival of
    the entry that was out at the stop, which ends at the stop."""
    first = Entry(at("06:02"), "express", ("up_e",))
    second = Entry(at("06:10"), "freight", ("dn_e",))
    state = recording(named(first, second), True)
    state = released(clocked(state, at("06:02"), 1), 0, "e-1")
    state = put_back(halted(state, "06:05"))

    state = clocked(state, at("06:30"), 1)
    state = dragged(state, "freight", ("up_w",), "f-2")

    assert due(state) == ()
    assert states(state) == [OUT, LATER]

    state = ended(state, "e-1", COMPLETED)

    assert (state.progress[0].state, state.progress[0].ended) == (ENDED, at("06:05"))
    assert due(state) == ()


def test_going_on_after_a_stop_lists_no_request_to_a_start_block() -> None:
    """The request stays in flight. After a load it stays listed."""
    state = positioned(announced(after_a_stop(AT_STOP), "f-9", "freight"), "f-9")

    state = started(state)

    assert state.positioning == ()
    assert state.in_flight == {"f-9": "freight"}
    assert started(loaded(positioning=("f-9",))).positioning == ("f-9",)


def test_a_stop_lists_no_request_to_a_start_block() -> None:
    """After a load and a person's start with `f-9` still out. It stays in
    flight, and its train is noted where it stands when it ends."""
    state = replace(named(), phase=STARTING)
    state = started(positioned(announced(state, "f-9", "freight"), "f-9"))
    state = clocked(state, at("06:00"), 1)
    assert (state.phase, state.positioning) == (RUNNING, ("f-9",))
    express = {"express": TrainStart("platform", "B-to-A")}
    stands = express | {"freight": TrainStart("dn_w", "A-to-B")}

    state = halted(state, "06:05", stands)

    assert (state.phase, state.positioning) == (STOPPED, ())
    assert state.in_flight == {"f-9": "freight"}
    assert state.stop is not None
    assert state.stop.trains == express

    state = ended(state, "f-9", REJECTED, TrainStart("dn_w", "A-to-B"))

    assert state.stop is not None
    assert state.stop.trains == stands


def test_a_train_not_yet_noted_at_the_stop_is_not_added_when_it_goes_on() -> None:
    """`express` is under way at the stop, and its request ends after the
    timetable went on."""
    state = announced(named(), "e-1", "express")
    state = put_back(halted(state, "06:05"))
    state = started(state)

    state = ended(state, "e-1", COMPLETED, TrainStart("up_e", "B-to-A"))

    assert state.stop is None
    assert start_blocks(state) == STOP_STARTS


def test_a_start_is_not_taken_until_the_trains_on_the_layout_were_told() -> None:
    """After a restart from a `stopped` row."""
    said, document = stopped_row()
    state = restarted(said, document)
    assert state is not None

    assert not resumes(state)
    assert resumes(placed(state, frozenset({"freight"})))


def test_a_stop_is_not_taken_until_the_trains_on_the_layout_were_told() -> None:
    """After a restart from a `running` row, with a clock row read (#1670)."""
    state = named(EARLY)
    assert state.timetable is not None
    restart = restarted(json.loads(json.dumps(row(state))), state.timetable)
    assert restart is not None
    state = clocked(restart, at("06:05"), 1)

    assert not stops(state)
    assert stops(placed(state, frozenset({"freight"})))


def starting_row() -> tuple[dict[str, Any], Timetable]:
    """The row of a timetable stopped at 06:05 with `freight` noted in
    `dn_e`, put back to `starting`, with the request `f-9` that sends
    `freight` there listed in `positioning`, and the document."""
    state = halted(named(EARLY), "06:05", {"freight": TrainStart("dn_e", "B-to-A")})
    state = positioned(put_back(state), "f-9")
    assert state.timetable is not None
    return json.loads(json.dumps(row(state))), state.timetable


def test_a_restart_in_the_starting_after_a_stop_waits_for_its_request() -> None:
    """It goes on once the request has ended with `freight` in `dn_e`."""
    said, document = starting_row()

    state = restarted(said, document)

    assert state is not None
    assert (state.phase, state.positioning) == (STARTING, ("f-9",))
    assert state.stop is not None
    assert row(state) == said
    state = powered(listed(state, {"f-9": "freight"}), "on")
    state = standing_in(state, {"freight": "yard_w"})
    assert not starts(state)
    state = standing_in(ended(state, "f-9", COMPLETED), {"freight": "yard_w"})
    assert not starts(state)

    state = standing_in(state, {"freight": "dn_e"})

    assert starts(state)
    assert started(state).clock == at("06:05")
