"""Each invariant of `tc49.lib.invariants` over literal rows: one view where it
holds and one where it is breached, on a railroad of the library; and each
history invariant over a literal message sequence, one where it holds and one
where it is breached (ADR-0096). The rules over `layout`'s rows run on the
bench railroad of `tests/layout/railroad.py`, which has points and addressed
locomotives where the library's railroads have neither."""

from collections.abc import Callable
from copy import deepcopy
from typing import Any, cast

import pytest
from bus.bus import Payload

from tc49.lib.invariants import (
    ALIGN,
    ALLOCATION,
    ASPECTS,
    BLOCK_LENGTHS,
    CANCEL_WANTED,
    DEVICE_LINK,
    DEVICE_POINT,
    DEVICE_TRACK,
    DISPUTED,
    DRIVING,
    FACING,
    HISTORY_INVARIANTS,
    INVARIANTS,
    LEADING_END_WANTED,
    LOCK_GRANTED,
    LOCK_RELEASED,
    MOVE,
    MOVE_GRANTED,
    MOVING,
    OVERDUE,
    PLACEMENT_REFUSED,
    PLACEMENT_WANTED,
    POWER,
    POWER_WANTED,
    QUIET,
    RAILROAD,
    REQUEST_CANCELLED,
    REQUEST_COMPLETED,
    REQUEST_REJECTED,
    REQUEST_SUBMITTED,
    ROUTE_CHOSEN,
    SET,
    SETTINGS,
    TAKEN,
    TIMETABLE,
    TRAIN_PLACED,
    TRAIN_REMOVED,
    UNFIT,
    UNKNOWN_SENSORS,
    WANTED_POINT,
    WANTED_TRACK,
    WANTED_TRACTION,
    WITHDRAW_WANTED,
    Record,
    View,
    adr_0001_pass_through,
    adr_0002_route_is_fixed,
    adr_0006_no_conflicting_transits,
    adr_0007_route_ends_at_an_arrival,
    adr_0019_facing_and_leading_name_the_same_trains,
    adr_0019_facing_turns_on_a_move,
    adr_0019_leading_end_changes_only_with_a_turn,
    adr_0022_points_set_for_the_crossing,
    adr_0025_grant_shows_its_aspect,
    adr_0025_move_follows_its_grant,
    adr_0026_two_blocks_ahead,
    adr_0029_block_with_its_transit,
    adr_0031_no_traction_before_align,
    adr_0039_unplaced_has_no_facing,
    adr_0047_no_grant_while_crossing,
    adr_0047_traction_from_the_near_end,
    adr_0048_disputed_lists_contradictions,
    adr_0049_no_grant_after_cancel,
    adr_0049_placed_has_no_request,
    adr_0052_no_traction_without_facing,
    adr_0052_sign_composed,
    adr_0054_traction_zeroed_at_start,
    adr_0060_new_railroad_only_while_off,
    adr_0062_drain_ends_at_a_stand,
    adr_0062_moving_to_the_tail,
    adr_0062_moving_while_crossing,
    adr_0063_power_follows_the_hardware,
    adr_0069_removed_is_stopped,
    adr_0071_placed_in_the_drawing,
    adr_0071_unfit_is_not_placed,
    adr_0074_comes_up_off,
    adr_0076_crossing_is_placed,
    adr_0076_occupied_is_locked,
    adr_0076_placed_holds_its_block,
    adr_0077_not_into_occupied,
    adr_0077_placement_releases_its_own,
    adr_0077_released_on_the_tail,
    adr_0078_cut_leaves_the_railroad_at_rest,
    adr_0078_nothing_commits_without_power,
    adr_0079_holder_changes_by_release,
    adr_0079_manual_untaken_stands,
    adr_0080_after_follows,
    adr_0080_listed_by_priority,
    adr_0080_placed_into_a_free_block,
    adr_0081_arrival_stops_the_train,
    adr_0081_release_in_automatic,
    adr_0084_sign_changes_through_zero,
    adr_0089_one_train_a_throttle,
    adr_0093_aspects_along_the_locks,
    adr_0093_points_asked_for_a_proceed,
    adr_0093_points_had_their_gap,
    adr_0093_stop_without_power,
    adr_0097_no_departure_before_the_report,
    adr_0098_a_far_report_that_has_not_stood_stops_nothing,
    cross_app,
)
from tc49.lib.layout import Layout
from tests.generate import LAYOUTS, ROSTERS
from tests.layout.railroad import document, railroad, stock

MEET = "single-track-meet"
YARD = "crossover-yard"
BENCH = "bench"
REPORTING = "bench-reporting"


def reporting() -> Layout:
    """The bench railroad with point 12 reported (ADR-0097)."""
    drawn = deepcopy(document())
    for way in drawn["connections"]["crossover"]["points"].values():
        for entry in way:
            if entry["addr"] == "12":
                entry["reported"] = True
    return Layout.from_document(drawn)


RAILROADS = {**LAYOUTS, BENCH: railroad(), REPORTING: reporting()}
STOCK = {**ROSTERS, BENCH: stock(), REPORTING: stock()}

# single-track-meet, terminal to terminal across the loop: west_1, w_main,
# loop_up, e_main, east_1, arriving by east_1.A.
ROUTE = [
    "west_1",
    "west_throat.from_1",
    "w_main",
    "west_switch.to_up",
    "loop_up",
    "east_switch.from_up",
    "e_main",
    "east_throat.to_1",
    "east_1",
]

Rows = dict[str, Payload]

ROUTE_SET: Rows = {SET: {"transits": sorted(e for e in ROUTE if "." in e)}}
"""Every transit of ROUTE set (#1425)."""


def allocation(
    trains: dict[str, str] | None = None,
    crossing: dict[str, str] | None = None,
    locks: dict[str, str] | None = None,
    requests: list[dict[str, Any]] | None = None,
) -> Payload:
    return {
        "trains": trains or {},
        "crossing": crossing or {},
        "occupied": {},
        "locks": locks or {},
        "requests": requests or [],
    }


def request(
    rid: str = "r1",
    train: str = "t1",
    route: list[str] | None = None,
    dest: list[str] | None = None,
    after: str | None = None,
) -> dict[str, Any]:
    return {
        "id": rid,
        "train": train,
        "depart": None if after else "west_1.B",
        "dest": dest or ["east_1.A"],
        **({} if after is None else {"after": after}),
        **({} if route is None else {"route": route}),
    }


def started(
    locks: dict[str, str],
    route: list[str] | None = None,
    dest: list[str] | None = None,
) -> Rows:
    """t1 in west_1 on ROUTE, or `route`, holding `locks`, with every
    transit of ROUTE set."""
    return {
        ALLOCATION: allocation(
            {"t1": "west_1"},
            locks=locks,
            requests=[request(route=route or ROUTE, dest=dest)],
        )
    } | ROUTE_SET


AHEAD_TWO = {
    "west_1": "t1",
    "west_throat.from_1": "t1",
    "w_main": "t1",
    "west_switch.to_up": "t1",
    "loop_up": "t1",
}


def traction(addr: str) -> str:
    return f"{WANTED_TRACTION}/{addr}"


def point(addr: str) -> str:
    return f"{WANTED_POINT}/{addr}"


def report(addr: str) -> str:
    return f"{DEVICE_POINT}/{addr}"


# The bench railroad: `single`, one locomotive on address 3, standing in up_w
# and crossing to dn_e over `crossover.to_dn`, which throws points 12 and 13.
CROSSING: Rows = {
    ALLOCATION: allocation(
        {"single": "up_w"},
        crossing={"single": "crossover.to_dn"},
        locks={"up_w": "single", "crossover.to_dn": "single", "dn_e": "single"},
    )
}

TO_DN_LOCKED: Rows = {
    ALLOCATION: allocation(
        {"single": "up_w"},
        locks={"up_w": "single", "crossover.to_dn": "single", "dn_e": "single"},
        requests=[
            request(
                train="single",
                route=["up_w", "crossover.to_dn", "dn_e"],
                dest=["dn_e.A"],
            )
        ],
    )
}
"""`single` standing in up_w with the way over the crossover to dn_e locked
to it, on the bench railroad."""

PROCEEDING: Rows = TO_DN_LOCKED | {
    ASPECTS: {"aspects": {"up_w.B": "caution"}},
    point("12"): {"addr": "12", "position": "thrown"},
    point("13"): {"addr": "13", "position": "thrown"},
    report("12"): {"addr": "12", "position": "thrown"},
}
"""up_w.B at `caution` over `crossover.to_dn`, both its points wanted
thrown and the reported one, 12, reporting thrown."""

CASES: list[tuple[Callable[[View], list[str]], str, Rows, Rows]] = [
    (
        adr_0001_pass_through,
        MEET,
        started(AHEAD_TWO),
        # Into w_main by A and back out by A, to west_2.
        started(
            AHEAD_TWO,
            route=["west_1", "west_throat.from_1", "w_main", "west_throat.from_2"]
            + ["west_2"],
        ),
    ),
    (
        adr_0006_no_conflicting_transits,
        YARD,
        # `dn_straight` and `up_straight` are listed concurrent.
        {
            ALLOCATION: allocation(
                locks={"crossover.dn_straight": "a", "crossover.up_straight": "b"}
            )
        },
        {
            ALLOCATION: allocation(
                locks={"crossover.dn_straight": "a", "crossover.dn_to_up": "b"}
            )
        },
    ),
    (
        adr_0007_route_ends_at_an_arrival,
        MEET,
        started(AHEAD_TWO),
        started(AHEAD_TWO, dest=["east_2.A", "east_1.B"]),
    ),
    (
        adr_0019_facing_and_leading_name_the_same_trains,
        MEET,
        {FACING: {"facing": {"t1": "w_main.A-to-B"}, "leading": {"t1": "head"}}},
        {FACING: {"facing": {"t1": "w_main.A-to-B"}, "leading": {}}},
    ),
    (
        adr_0022_points_set_for_the_crossing,
        BENCH,
        CROSSING
        | {
            point("12"): {"addr": "12", "position": "thrown"},
            point("13"): {"addr": "13", "position": "thrown"},
        },
        CROSSING
        | {
            point("12"): {"addr": "12", "position": "thrown"},
            point("13"): {"addr": "13", "position": "closed"},
        },
    ),
    (
        adr_0026_two_blocks_ahead,
        MEET,
        started(AHEAD_TWO),
        started(AHEAD_TWO | {"east_switch.from_up": "t1", "e_main": "t1"}),
    ),
    (
        adr_0029_block_with_its_transit,
        MEET,
        started(AHEAD_TWO),
        started({k: v for k, v in AHEAD_TWO.items() if k != "west_switch.to_up"}),
    ),
    (
        adr_0039_unplaced_has_no_facing,
        MEET,
        {
            ALLOCATION: allocation({"t1": "w_main"}),
            FACING: {"facing": {"t1": "w_main.A-to-B"}, "leading": {"t1": "head"}},
        },
        {
            ALLOCATION: allocation(),
            FACING: {"facing": {"t1": "w_main.A-to-B"}, "leading": {"t1": "head"}},
        },
    ),
    (
        adr_0062_moving_while_crossing,
        MEET,
        {
            ALLOCATION: allocation(
                {"t1": "west_1"}, crossing={"t1": "west_throat.from_1"}
            ),
            MOVING: {"moving": True},
        },
        {
            ALLOCATION: allocation(
                {"t1": "west_1"}, crossing={"t1": "west_throat.from_1"}
            ),
            MOVING: {"moving": False},
        },
    ),
    (
        adr_0063_power_follows_the_hardware,
        BENCH,
        {
            POWER: {"power": "on"},
            DEVICE_TRACK: {"power": "on"},
            f"{DEVICE_LINK}/dccex": {"id": "dccex", "link": "up"},
        },
        {
            POWER: {"power": "on"},
            DEVICE_TRACK: {"power": "on"},
            f"{DEVICE_LINK}/dccex": {"id": "dccex", "link": "down"},
        },
    ),
    (
        adr_0071_placed_in_the_drawing,
        BENCH,
        # `lit` is 1800 long and up_w 1000: a train longer than its block, as
        # one routed in while the settings say `short_blocks`, holds (#1287).
        {ALLOCATION: allocation({"lit": "up_w", "single": "up_e"})},
        {ALLOCATION: allocation({"lit": "up_w", "single": "nowhere"})},
    ),
    (
        adr_0071_unfit_is_not_placed,
        MEET,
        {
            ALLOCATION: allocation({"t1": "w_main"}),
            UNFIT: {"trains": [{"train": "t2", "block": "gone", "why": "gone"}]},
        },
        {
            ALLOCATION: allocation({"t2": "w_main"}),
            UNFIT: {"trains": [{"train": "t2", "block": "gone", "why": "gone"}]},
        },
    ),
    (
        adr_0076_placed_holds_its_block,
        MEET,
        {ALLOCATION: allocation({"t1": "w_main"}, locks={"w_main": "t1"})},
        {ALLOCATION: allocation({"t1": "w_main"}, locks={"w_main": "t2"})},
    ),
    (
        adr_0076_crossing_is_placed,
        MEET,
        {
            ALLOCATION: allocation(
                {"t1": "west_1"}, crossing={"t1": "west_throat.from_1"}
            )
        },
        {ALLOCATION: allocation(crossing={"t1": "west_throat.from_1"})},
    ),
    (
        adr_0076_occupied_is_locked,
        MEET,
        {
            ALLOCATION: {
                **allocation({"t1": "w_main"}, locks={"w_main": "t1"}),
                "occupied": {"t1": ["w_main"]},
            }
        },
        {
            ALLOCATION: {
                **allocation({"t1": "w_main"}, locks={"w_main": "t1"}),
                "occupied": {"t1": ["w_main", "loop_up"]},
            }
        },
    ),
    (
        adr_0080_after_follows,
        MEET,
        {ALLOCATION: allocation(requests=[request("r1"), request("r2", after="r1")])},
        {ALLOCATION: allocation(requests=[request("r2", after="r1"), request("r1")])},
    ),
    (
        adr_0089_one_train_a_throttle,
        BENCH,
        {TAKEN: {"taken": {"single": "t-1", "topped": "t-2"}}},
        {TAKEN: {"taken": {"single": "t-1", "topped": "t-1"}}},
    ),
    (
        adr_0093_stop_without_power,
        MEET,
        {
            POWER: {"power": "draining"},
            ASPECTS: {"aspects": {"west_1.B": "stop", "w_main.B": "stop"}},
        },
        {
            POWER: {"power": "off"},
            ASPECTS: {"aspects": {"west_1.B": "clear", "w_main.B": "stop"}},
        },
    ),
    (
        adr_0093_points_asked_for_a_proceed,
        REPORTING,
        PROCEEDING,
        {k: v for k, v in PROCEEDING.items() if k != point("13")},
    ),
]


def view(layout_id: str, rows: Rows) -> View:
    """`rows` with `without_sensors` as a `Record` started from them holds it."""
    layout, roster = RAILROADS[layout_id], STOCK[layout_id]
    return View(rows, layout, roster, Record(layout, rows, roster).without_sensors)


@pytest.mark.parametrize(
    "breaches, layout_id, holds, breached",
    CASES,
    ids=[case[0].__name__ for case in CASES],
)
def test_an_invariant_holds_and_is_breached(
    breaches: Callable[[View], list[str]], layout_id: str, holds: Rows, breached: Rows
) -> None:
    assert breaches(view(layout_id, holds)) == []
    assert len(breaches(view(layout_id, breached))) == 1


@pytest.mark.parametrize(
    ("row", "line"),
    [
        (
            {"facing": {"t1": "w_main.A-to-B"}},
            "t1 has a facing and no leading end",
        ),
        (
            {"facing": {}, "leading": {"t1": "rear"}},
            "t1 has a leading end and no facing",
        ),
        (
            {"facing": {"t1": "w_main.A-to-B"}, "leading": {"t1": "front"}},
            "t1 has the leading end 'front'",
        ),
    ],
    ids=["in facing only", "in leading only", "a leading end of front"],
)
def test_a_train_the_two_maps_of_the_facing_row_disagree_on_is_a_breach(
    row: Payload, line: str
) -> None:
    """The row's two maps are read as they are. `kept_facing` leaves such a
    train out, so no other rule reads it (#1510)."""
    found = adr_0019_facing_and_leading_name_the_same_trains(view(MEET, {FACING: row}))
    assert found == [line]


def test_a_facing_row_naming_no_train_and_no_facing_row_hold() -> None:
    held = adr_0019_facing_and_leading_name_the_same_trains
    assert held(view(MEET, {FACING: {"facing": {}, "leading": {}}})) == []
    assert held(view(MEET, {})) == []


def test_every_invariant_has_its_cases() -> None:
    assert [invariant.breaches for invariant in INVARIANTS] == [
        case[0] for case in CASES
    ]


def test_each_function_is_named_for_its_adr() -> None:
    for invariant in INVARIANTS:
        assert invariant.breaches.__name__.startswith(f"adr_{invariant.adr}_")


def test_an_unreadable_row_breaks_no_reader() -> None:
    topics = (ALLOCATION, ASPECTS, FACING, MOVING, POWER, UNFIT, DRIVING, TAKEN)
    rows: Rows = {
        topic: {"trains": 7, "locks": "x", "requests": [None, {"route": 3}]}
        for topic in (*topics, DEVICE_TRACK, f"{DEVICE_LINK}/x", traction("3"))
    }
    for invariant in INVARIANTS:
        invariant.breaches(view(MEET, rows))
        invariant.breaches(view(BENCH, rows))


def test_a_crossing_with_both_sensors_unknown_is_not_moving() -> None:
    """`layout` stopped it, so the row reads false with the crossing still on
    the picture. Only with both sensors listed, and only for a move a route says
    (#1152, #1171)."""
    rows = started({"west_1": "t1", "west_throat.from_1": "t1", "w_main": "t1"}) | {
        MOVING: {"moving": False}
    }
    rows[ALLOCATION] = {**rows[ALLOCATION], "crossing": {"t1": "west_throat.from_1"}}
    listed = {
        UNKNOWN_SENSORS: {"sensors": [{"sensor": "w_main.A"}, {"sensor": "w_main.B"}]}
    }
    entry = {UNKNOWN_SENSORS: {"sensors": [{"sensor": "w_main.A"}]}}
    far = {UNKNOWN_SENSORS: {"sensors": [{"sensor": "w_main.B"}]}}

    assert adr_0062_moving_while_crossing(view(MEET, rows | listed)) == []
    assert adr_0062_moving_while_crossing(view(MEET, rows | entry))
    assert adr_0062_moving_while_crossing(view(MEET, rows | far))
    assert adr_0062_moving_while_crossing(view(MEET, rows))


def test_a_crossing_train_listed_overdue_is_not_moving() -> None:
    """`layout` stopped it for not arriving within the allowance, and only a
    person can end its move (#1191)."""
    rows = started({"west_1": "t1", "west_throat.from_1": "t1", "w_main": "t1"}) | {
        MOVING: {"moving": False}
    }
    rows[ALLOCATION] = {**rows[ALLOCATION], "crossing": {"t1": "west_throat.from_1"}}
    late = {OVERDUE: {"trains": [{"train": "t1", "into": "w_main", "reason": "x"}]}}

    assert adr_0062_moving_while_crossing(view(MEET, rows | late)) == []
    assert adr_0062_moving_while_crossing(view(MEET, rows))


def test_a_held_crossing_with_both_sensors_unknown_is_moving() -> None:
    """`layout` stops no train a throttle holds, so it runs on between two
    unknown sensors and `moving` is owed (#1187)."""
    rows = started({"west_1": "t1", "west_throat.from_1": "t1", "w_main": "t1"}) | {
        MOVING: {"moving": False},
        UNKNOWN_SENSORS: {"sensors": [{"sensor": "w_main.A"}, {"sensor": "w_main.B"}]},
    }
    rows[ALLOCATION] = {**rows[ALLOCATION], "crossing": {"t1": "west_throat.from_1"}}
    held = {TAKEN: {"taken": {"t1": "throttle-1"}}}

    assert adr_0062_moving_while_crossing(view(MEET, rows | held))
    assert adr_0062_moving_while_crossing(view(MEET, rows)) == []


def test_depth_counts_up_to_a_block_out_of_use_in_the_aspects() -> None:
    """Two ahead locked from west_1, but the second is out of use: `caution`
    there, and `stop` at the signal over the move into it (#1152)."""
    rows = started(AHEAD_TWO) | {
        POWER: {"power": "on"},
        ASPECTS: {"aspects": {"west_1.B": "caution", "w_main.B": "stop"}},
    }
    listed = {UNKNOWN_SENSORS: {"sensors": [{"sensor": "loop_up.A"}]}}

    assert (
        breaches_over(adr_0093_aspects_along_the_locks, MEET, rows | listed, []) == []
    )
    assert breaches_over(adr_0093_aspects_along_the_locks, MEET, rows, [])


def test_depth_counts_up_to_a_block_reading_occupied_in_the_aspects() -> None:
    """Two ahead locked from west_1, and a locomotive on the second: `caution`
    there, and `stop` at the signal over the move into it (#1160)."""
    rows = started(AHEAD_TWO) | {
        POWER: {"power": "on"},
        ASPECTS: {"aspects": {"west_1.B": "caution", "w_main.B": "stop"}},
    }
    stray = [read("loop_up")]

    assert breaches_over(adr_0093_aspects_along_the_locks, MEET, rows, stray) == []
    assert breaches_over(adr_0093_aspects_along_the_locks, MEET, rows, [])


def test_a_clear_reading_under_a_train_leaves_its_aspects_lit() -> None:
    """A clear reading disputes nothing, so the signals along its route show
    what its locks say (#1164)."""
    rows = started(AHEAD_TWO) | {POWER: {"power": "on"}}
    lit = {ASPECTS: {"aspects": {"west_1.B": "clear", "w_main.B": "caution"}}}

    assert (
        breaches_over(
            adr_0093_aspects_along_the_locks, MEET, rows | lit, [read("west_1", False)]
        )
        == []
    )


def test_depth_counts_past_a_block_a_train_explains_in_the_aspects() -> None:
    """The block ahead reads occupied and is the residue of the train's own
    removal, so it is explained and depth counts on through it (#1164)."""
    rows = started(AHEAD_TWO) | {POWER: {"power": "on"}}
    lit = {ASPECTS: {"aspects": {"west_1.B": "clear", "w_main.B": "caution"}}}
    lifted = [
        (TRAIN_REMOVED, {"train": "t1"}),
        placed("t1", "west_1"),
        read("loop_up"),
    ]

    assert (
        breaches_over(adr_0093_aspects_along_the_locks, MEET, rows | lit, lifted) == []
    )


AHEAD_ONE = {k: v for k, v in AHEAD_TWO.items() if k != "west_switch.to_up"}
"""One ahead, and loop_up locked without the transit into it."""


def test_a_block_the_train_occupies_is_not_held_ahead() -> None:
    """loop_up is on t1's route and locked to it without the transit into it.
    On its `occupied` list it is a block t1 occupies, not one it holds ahead
    (#1230)."""
    locked = started(AHEAD_ONE)
    occupies = {
        ALLOCATION: {
            **locked[ALLOCATION],
            "occupied": {"t1": ["west_1", "loop_up"]},
        }
    }

    assert adr_0029_block_with_its_transit(view(MEET, occupies)) == []
    assert adr_0029_block_with_its_transit(view(MEET, locked))


def test_blocks_its_own_cars_hold_are_not_counted_two_ahead() -> None:
    """Three blocks of t1's route locked to it past the one it stands in.
    With two of them on its `occupied` list, a route back through the blocks
    its tail still covers, one is held ahead and not three (#1230)."""
    locked = started(AHEAD_TWO | {"east_switch.from_up": "t1", "e_main": "t1"})
    cars = {
        ALLOCATION: {
            **locked[ALLOCATION],
            "occupied": {"t1": ["west_1", "loop_up", "e_main"]},
        }
    }

    assert adr_0026_two_blocks_ahead(view(MEET, cars)) == []
    assert adr_0026_two_blocks_ahead(view(MEET, locked))


def test_depth_counts_only_through_set_transits_in_the_aspects() -> None:
    """Two ahead locked from west_1, and the transit into loop_up not set:
    `caution` at west_1, and `stop` over the move into loop_up (#1425)."""
    rows = started(AHEAD_TWO) | {POWER: {"power": "on"}}
    rows[SET] = {"transits": ["west_throat.from_1"]}
    caution = {ASPECTS: {"aspects": {"west_1.B": "caution", "w_main.B": "stop"}}}
    clear = {ASPECTS: {"aspects": {"west_1.B": "clear", "w_main.B": "caution"}}}

    assert (
        breaches_over(adr_0093_aspects_along_the_locks, MEET, rows | caution, []) == []
    )
    assert breaches_over(adr_0093_aspects_along_the_locks, MEET, rows | clear, [])


def test_depth_counts_a_block_only_with_its_transit_in_the_aspects() -> None:
    """loop_up is locked to t1 and the transit into it is not, so the depth
    from west_1 is one: `caution` there, `stop` over the move into loop_up
    (#1230)."""
    rows = started(AHEAD_ONE) | {POWER: {"power": "on"}}
    caution = {ASPECTS: {"aspects": {"west_1.B": "caution", "w_main.B": "stop"}}}
    clear = {ASPECTS: {"aspects": {"west_1.B": "clear", "w_main.B": "caution"}}}

    assert (
        breaches_over(adr_0093_aspects_along_the_locks, MEET, rows | caution, []) == []
    )
    assert breaches_over(adr_0093_aspects_along_the_locks, MEET, rows | clear, [])


def test_a_train_refused_its_next_move_lights_nothing_in_the_aspects() -> None:
    """Two ahead locked, and refused the move into the first of them: `stop`
    along its route is the right answer, and only with the refusal on its
    request (#1160)."""
    rows = started(AHEAD_TWO) | {POWER: {"power": "on"}}
    refused = {
        ALLOCATION: allocation(
            {"t1": "west_1"},
            locks=AHEAD_TWO,
            requests=[
                request(route=ROUTE)
                | {
                    "refused": {
                        "reason": "unsafe",
                        "obstacles": [{"resource": "e_main", "holder": ""}],
                    }
                }
            ],
        )
    }
    stopped = {ASPECTS: {"aspects": {"west_1.B": "stop", "w_main.B": "stop"}}}
    lit = {ASPECTS: {"aspects": {"west_1.B": "clear", "w_main.B": "caution"}}}

    assert (
        breaches_over(
            adr_0093_aspects_along_the_locks, MEET, rows | refused | stopped, []
        )
        == []
    )
    assert breaches_over(
        adr_0093_aspects_along_the_locks, MEET, rows | refused | lit, []
    )
    assert breaches_over(adr_0093_aspects_along_the_locks, MEET, rows | stopped, [])


@pytest.mark.parametrize(
    "rows",
    [
        PROCEEDING | {point("12"): {"addr": "12", "position": "closed"}},
        PROCEEDING | {report("12"): {"addr": "12", "position": "closed"}},
        {k: v for k, v in PROCEEDING.items() if k != report("12")},
    ],
    ids=["wanted elsewhere", "reported elsewhere", "not reported"],
)
def test_a_point_not_set_under_a_proceed_is_a_breach(rows: Rows) -> None:
    """Point 12 wanted at the other position, reporting the other position,
    or not reporting at all: each is one breach (#1427)."""
    assert len(adr_0093_points_asked_for_a_proceed(view(REPORTING, rows))) == 1


def test_a_point_at_stop_or_unreported_asks_nothing() -> None:
    """At `stop` nothing is asked of the points past the end, and on a railroad
    whose points report nothing no `device/point` is asked for (#1427)."""
    stopped = TO_DN_LOCKED | {ASPECTS: {"aspects": {"up_w.B": "stop"}}}
    unreported = {k: v for k, v in PROCEEDING.items() if k != report("12")}

    assert adr_0093_points_asked_for_a_proceed(view(REPORTING, stopped)) == []
    assert adr_0093_points_asked_for_a_proceed(view(BENCH, unreported)) == []


def test_an_invariant_over_one_apps_topics_is_not_cross_app() -> None:
    by_name = {invariant.breaches.__name__: invariant for invariant in INVARIANTS}
    assert not cross_app(by_name["adr_0076_placed_holds_its_block"])
    assert cross_app(by_name["adr_0062_moving_while_crossing"])
    assert cross_app(by_name["adr_0039_unplaced_has_no_facing"])
    assert not cross_app(by_name["adr_0019_facing_and_leading_name_the_same_trains"])
    assert cross_app(by_name["adr_0093_stop_without_power"])
    assert not cross_app(by_name["adr_0089_one_train_a_throttle"])
    assert cross_app(by_name["adr_0022_points_set_for_the_crossing"])
    assert cross_app(by_name["adr_0093_points_asked_for_a_proceed"])


# -- the history invariants ---------------------------------------------------

Messages = list[tuple[str, Payload]]
Breaches = Callable[[Record, View, str, Payload], list[str]]

ON: Rows = {POWER: {"power": "on"}}
PLACED: Rows = {ALLOCATION: allocation({"t1": "west_1"}, locks={"west_1": "t1"})}
GRANT: tuple[str, Payload] = (
    MOVE_GRANTED,
    {
        "id": "r1",
        "train": "t1",
        "transit": "west_throat.from_1",
        "into": "w_main",
        "aspect": "caution",
    },
)
ONWARD: tuple[str, Payload] = (
    MOVE_GRANTED,
    {
        "id": "r1",
        "train": "t1",
        "transit": "west_switch.to_up",
        "into": "loop_up",
        "aspect": "caution",
    },
)
LEFT: tuple[str, Payload] = (
    LOCK_RELEASED,
    {"train": "t1", "resources": ["west_1", "west_throat.from_1"]},
)
CHOSEN: tuple[str, Payload] = (ROUTE_CHOSEN, {"id": "r1", "route": ROUTE})
FRONT_AT_OTHER_END: tuple[str, Payload] = (LEADING_END_WANTED, {"train": "t1"})


def faced(run: str, leading: str) -> tuple[str, Payload]:
    """A facing row naming t1 alone, facing `run` and led by its `leading`."""
    return (FACING, {"facing": {"t1": run}, "leading": {"t1": leading}})


def sensor(end: str, occupied: bool = True) -> tuple[str, Payload]:
    """A sensor's settled level (#1168)."""
    return (
        f"tc49/layout/state/settled/sensor/{end}",
        {"addr": end, "occupancy": "occupied" if occupied else "clear"},
    )


def reported(end: str, occupied: bool = True) -> tuple[str, Payload]:
    """A sensor's report, before its level has stood."""
    return (
        "tc49/layout/sensor",
        {"addr": end, "occupancy": "occupied" if occupied else "clear"},
    )


def read(block: str, occupied: bool = True) -> tuple[str, Payload]:
    """The level of the sensor at the block's `A` end, for a rule about the
    block and not about which end."""
    return sensor(f"{block}.A", occupied)


def listing(*ends: str) -> tuple[str, Payload]:
    """`state/unknown_sensors`, naming these."""
    return (
        "tc49/layout/state/unknown_sensors",
        {"sensors": [{"sensor": end, "reason": "x", "reported": True} for end in ends]},
    )


def placed(train: str, block: str) -> tuple[str, Payload]:
    return (TRAIN_PLACED, {"train": train, "block": block})


STANDING: Rows = {
    ALLOCATION: allocation({"single": "up_w"}, locks={"up_w": "single"}),
    FACING: {"facing": {"single": "up_w.A-to-B"}, "leading": {"single": "head"}},
    POWER: {"power": "on"},
    DRIVING: {"driving": "automatic"},
    TAKEN: {"taken": {}},
}
"""`single` standing in up_w, nose to its B end, on a live railroad in
`automatic`."""

TO_DN: tuple[str, Payload] = (
    MOVE_GRANTED,
    {
        "id": "r1",
        "train": "single",
        "transit": "crossover.to_dn",
        "into": "dn_e",
        "aspect": "caution",
    },
)
ALIGNED: tuple[str, Payload] = (
    ALIGN,
    {
        "connection": "crossover",
        "transit": "to_dn",
        "points": [
            {"addr": "12", "position": "thrown", "reported": False},
            {"addr": "13", "position": "thrown", "reported": False},
        ],
    },
)


def moved(last: bool = True) -> tuple[str, Payload]:
    """The `move` of `TO_DN`, its request ending in dn_e unless `last` says
    it goes on (#1681)."""
    return (
        MOVE,
        {
            "train": "single",
            "connection": "crossover",
            "transit": "to_dn",
            "into": "dn_e",
            "last": last,
        },
    )


def wrote(addr: str, speed: float) -> tuple[str, Payload]:
    return (traction(addr), {"addr": addr, "speed": speed})


REPORTED: tuple[str, Payload] = (
    ALIGN,
    {
        "connection": "crossover",
        "transit": "to_dn",
        "points": [
            {"addr": "12", "position": "thrown", "reported": True},
            {"addr": "13", "position": "thrown", "reported": False},
        ],
    },
)
"""The same way with point 12 reported (ADR-0097)."""


def lies(addr: str, position: str) -> tuple[str, Payload]:
    return (
        f"tc49/layout/state/device/point/{addr}",
        {"addr": addr, "position": position},
    )


def faces(facing: str, leading: str) -> Rows:
    """The facing row with `single` facing `facing`, led by its `leading`."""
    return {FACING: {"facing": {"single": facing}, "leading": {"single": leading}}}


RUNNING: Rows = STANDING | {traction("3"): {"addr": "3", "speed": 0.3}}
STARTED: Messages = [TO_DN, ALIGNED, moved(), wrote("3", 0.3)]

GAPPED: Rows = TO_DN_LOCKED | {
    SETTINGS: {"point_gap": 0.5},
    ASPECTS: {"aspects": {"up_w.B": "stop"}},
}
"""The way to dn_e locked to `single` with up_w.B at `stop`, and a point gap
of half a second."""


def thrown(addr: str, at: float, position: str = "thrown") -> tuple[str, Payload]:
    """`layout` writing a point, stamped `at`."""
    return (point(addr), {"at": at, "addr": addr, "position": position})


def proceed(at: float) -> tuple[str, Payload]:
    """up_w.B leaving `stop`, stamped `at`."""
    return (ASPECTS, {"at": at, "aspects": {"up_w.B": "caution"}})


HISTORY_CASES: list[tuple[Breaches, str, Rows, Messages, Messages]] = [
    (
        adr_0002_route_is_fixed,
        MEET,
        {},
        [CHOSEN, (ALLOCATION, allocation(requests=[request(route=ROUTE)]))],
        [CHOSEN, (ALLOCATION, allocation(requests=[request(route=ROUTE[:3])]))],
    ),
    (
        adr_0019_facing_turns_on_a_move,
        MEET,
        {FACING: {"facing": {"t1": "west_1.A-to-B"}, "leading": {"t1": "head"}}},
        [
            GRANT,
            (FACING, {"facing": {"t1": "w_main.A-to-B"}, "leading": {"t1": "head"}}),
        ],
        [
            CHOSEN,
            (FACING, {"facing": {"t1": "w_main.A-to-B"}, "leading": {"t1": "head"}}),
        ],
    ),
    (
        adr_0019_leading_end_changes_only_with_a_turn,
        MEET,
        {FACING: {"facing": {"t1": "west_1.A-to-B"}, "leading": {"t1": "head"}}},
        [FRONT_AT_OTHER_END, faced("west_1.A-to-B", "rear")],
        [
            FRONT_AT_OTHER_END,
            faced("west_1.A-to-B", "rear"),
            faced("west_1.A-to-B", "head"),
        ],
    ),
    (
        adr_0025_grant_shows_its_aspect,
        MEET,
        ON,
        [GRANT, (ASPECTS, {"aspects": {"west_1.B": "caution"}})],
        [GRANT, (ASPECTS, {"aspects": {"west_1.B": "clear"}})],
    ),
    (
        adr_0025_move_follows_its_grant,
        BENCH,
        STANDING,
        [TO_DN, moved(), TO_DN, moved()],
        [TO_DN, moved(), moved()],
    ),
    (
        adr_0031_no_traction_before_align,
        BENCH,
        STANDING,
        [moved(), ALIGNED, wrote("3", 0.3)],
        [moved(), wrote("3", 0.3)],
    ),
    (
        adr_0097_no_departure_before_the_report,
        BENCH,
        STANDING,
        [REPORTED, moved(), lies("12", "thrown"), wrote("3", 0.3)],
        [REPORTED, moved(), lies("12", "closed"), wrote("3", 0.3)],
    ),
    (
        adr_0047_no_grant_while_crossing,
        MEET,
        PLACED,
        [GRANT, LEFT, ONWARD],
        [GRANT, ONWARD],
    ),
    (
        adr_0047_traction_from_the_near_end,
        BENCH,
        STANDING,
        STARTED,
        [placed("single", "up_e"), *STARTED],
    ),
    (
        adr_0048_disputed_lists_contradictions,
        MEET,
        ON | {DISPUTED: {"blocks": []}} | PLACED,
        [
            read("west_1", False),
            read("loop_up"),
            (DISPUTED, {"blocks": ["loop_up"]}),
        ],
        [read("west_1", False), read("loop_up")],
    ),
    (
        adr_0049_placed_has_no_request,
        MEET,
        {ALLOCATION: allocation({"t1": "west_1"}, requests=[request()])},
        [
            (REQUEST_CANCELLED, {"id": "r1", "reason": "displaced"}),
            placed("t1", "w_main"),
        ],
        [placed("t1", "w_main")],
    ),
    (
        adr_0049_no_grant_after_cancel,
        MEET,
        PLACED,
        [GRANT, LEFT, ONWARD, (CANCEL_WANTED, {"id": "r1"})],
        [GRANT, (CANCEL_WANTED, {"id": "r1"}), LEFT, ONWARD],
    ),
    (
        adr_0052_sign_composed,
        BENCH,
        STANDING | faces("up_w.A-to-B", "rear"),
        [TO_DN, ALIGNED, moved(), wrote("3", -0.3)],
        [TO_DN, ALIGNED, moved(), wrote("3", 0.3)],
    ),
    (
        adr_0052_no_traction_without_facing,
        BENCH,
        STANDING,
        STARTED,
        [
            (
                FACING,
                {"facing": {"single": "dn_e.A-to-B"}, "leading": {"single": "head"}},
            ),
            *STARTED,
        ],
    ),
    (
        adr_0054_traction_zeroed_at_start,
        BENCH,
        {traction("3"): {"addr": "3", "speed": 0.3}},
        [(RAILROAD, {"name": "bench", "built": True}), wrote("3", 0.0), moved()],
        [(RAILROAD, {"name": "bench", "built": True}), moved()],
    ),
    (
        adr_0060_new_railroad_only_while_off,
        BENCH,
        {RAILROAD: {"name": "bench", "built": True}, POWER: {"power": "on"}},
        [(POWER, {"power": "off"}), (RAILROAD, {"name": "yard", "built": True})],
        [(RAILROAD, {"name": "yard", "built": True})],
    ),
    (
        adr_0062_moving_to_the_tail,
        MEET,
        PLACED | {MOVING: {"moving": True}},
        [GRANT, sensor("w_main.A"), (MOVING, {"moving": True})],
        [GRANT, sensor("w_main.A"), (MOVING, {"moving": False})],
    ),
    (
        adr_0062_drain_ends_at_a_stand,
        MEET,
        {POWER: {"power": "draining"}, MOVING: {"moving": True}},
        [(MOVING, {"moving": False}), (WANTED_TRACK, {"power": "off"})],
        [(WANTED_TRACK, {"power": "off"})],
    ),
    (
        adr_0069_removed_is_stopped,
        BENCH,
        RUNNING,
        [(TRAIN_REMOVED, {"train": "single"}), wrote("3", 0.0)],
        [(TRAIN_REMOVED, {"train": "single"})],
    ),
    (
        adr_0074_comes_up_off,
        BENCH,
        {},
        [
            (RAILROAD, {"name": "bench", "built": True}),
            (WANTED_TRACK, {"power": "off"}),
            (POWER, {"power": "off"}),
        ],
        [
            (RAILROAD, {"name": "bench", "built": True}),
            (WANTED_TRACK, {"power": "off"}),
            (POWER, {"power": "on"}),
        ],
    ),
    (
        adr_0077_not_into_occupied,
        MEET,
        PLACED,
        # The first: a reading still in flight when the grant was made.
        [read("w_main"), GRANT],
        [read("w_main"), (QUIET, {}), GRANT],
    ),
    (
        adr_0077_released_on_the_tail,
        MEET,
        PLACED,
        # The transit with the block never seen to clear: a train placed beyond
        # its exit sensor.
        [GRANT, sensor("w_main.A"), sensor("w_main.A", False), LEFT],
        # The transit at the head in, which is what this replaced.
        [
            GRANT,
            sensor("w_main.A"),
            (LOCK_RELEASED, {"train": "t1", "resources": ["west_throat.from_1"]}),
        ],
    ),
    (
        adr_0077_placement_releases_its_own,
        MEET,
        # A broken table: t1 stands in a block t2 holds.
        {ALLOCATION: allocation({"t1": "west_1"}, locks={"west_1": "t2"})},
        [
            placed("t1", "w_main"),
            (
                ALLOCATION,
                allocation({"t1": "w_main"}, locks={"west_1": "t2", "w_main": "t1"}),
            ),
        ],
        [
            placed("t1", "w_main"),
            (ALLOCATION, allocation({"t1": "w_main"}, locks={"w_main": "t1"})),
        ],
    ),
    (
        adr_0078_nothing_commits_without_power,
        MEET,
        {POWER: {"power": "off"}} | PLACED,
        [(POWER, {"power": "on"}), GRANT],
        [GRANT],
    ),
    (
        adr_0078_cut_leaves_the_railroad_at_rest,
        BENCH,
        RUNNING | {WANTED_TRACK: {"power": "on"}},
        [
            (POWER_WANTED, {"power": "off"}),
            wrote("3", 0.0),
            (WANTED_TRACK, {"power": "off"}),
            (POWER, {"power": "off"}),
        ],
        [
            (POWER_WANTED, {"power": "off"}),
            (WANTED_TRACK, {"power": "off"}),
            (POWER, {"power": "off"}),
        ],
    ),
    (
        adr_0079_manual_untaken_stands,
        BENCH,
        STANDING
        | {
            DRIVING: {"driving": "manual"},
            traction("3"): {"addr": "3", "speed": 0.3},
        },
        [TO_DN],
        [TO_DN, sensor("dn_e.A"), sensor("dn_e.B")],
    ),
    (
        adr_0079_holder_changes_by_release,
        BENCH,
        {TAKEN: {"taken": {"single": "t-1"}}},
        [(TAKEN, {"taken": {}}), (TAKEN, {"taken": {"single": "t-2"}})],
        [(TAKEN, {"taken": {"single": "t-2"}})],
    ),
    (
        adr_0080_listed_by_priority,
        MEET,
        # Every train of the library roster has the same priority.
        {ALLOCATION: allocation(requests=[request("r1")])},
        [
            (
                ALLOCATION,
                allocation(requests=[request("r1"), request("r2", train="t2")]),
            )
        ],
        [
            (
                ALLOCATION,
                allocation(requests=[request("r2", train="t2"), request("r1")]),
            )
        ],
    ),
    (
        adr_0080_placed_into_a_free_block,
        MEET,
        {
            ALLOCATION: allocation(
                {"t1": "west_1", "t2": "east_1"},
                locks={"west_1": "t1", "east_1": "t2"},
            )
        },
        # The block t1 stands in is its own (#1440).
        [placed("t1", "west_1"), placed("t1", "w_main")],
        [placed("t1", "east_1")],
    ),
    (
        adr_0081_arrival_stops_the_train,
        BENCH,
        STANDING,
        [*STARTED, sensor("dn_e.A"), sensor("dn_e.B"), wrote("3", 0.0)],
        [*STARTED, sensor("dn_e.A"), sensor("dn_e.B")],
    ),
    (
        adr_0081_release_in_automatic,
        BENCH,
        RUNNING | {TAKEN: {"taken": {"single": "t-1"}}},
        # No move outstanding: the train stops.
        [(TAKEN, {"taken": {}}), wrote("3", 0.0)],
        [(TAKEN, {"taken": {}})],
    ),
    (
        adr_0084_sign_changes_through_zero,
        BENCH,
        {},
        [wrote("3", 0.3), wrote("3", 0.0), wrote("3", -0.3)],
        [wrote("3", 0.3), wrote("3", -0.3)],
    ),
    (
        adr_0093_aspects_along_the_locks,
        MEET,
        # Two ahead from west_1, one from w_main, none from loop_up.
        started(AHEAD_TWO) | ON,
        [(ASPECTS, {"aspects": {"west_1.B": "clear", "w_main.B": "caution"}})],
        [(ASPECTS, {"aspects": {"west_1.B": "clear", "w_main.B": "clear"}})],
    ),
    (
        adr_0093_points_had_their_gap,
        BENCH,
        GAPPED,
        # 13 was written last, at 1.5, so up_w.B may leave `stop` from 2.0.
        [thrown("12", 1.0), thrown("13", 1.5), proceed(2.0)],
        [thrown("12", 1.0), thrown("13", 1.5), proceed(1.8)],
    ),
    (
        adr_0098_a_far_report_that_has_not_stood_stops_nothing,
        BENCH,
        STANDING,
        [*STARTED, sensor("dn_e.A"), reported("dn_e.B"), sensor("dn_e.B")]
        + [wrote("3", 0.0)],
        [*STARTED, sensor("dn_e.A"), reported("dn_e.B"), wrote("3", 0.0)],
    ),
]


def breaches_over(
    breaches: Breaches, layout_id: str, rows: Rows, messages: Messages
) -> list[str]:
    """What `breaches` finds over `messages` from `rows`, as the helper runs
    it: each message before the record observes it, then `QUIET`."""
    record = Record(RAILROADS[layout_id], rows, STOCK[layout_id])
    found: list[str] = []
    for topic, payload in [*messages, (QUIET, {})]:
        seen = View(record.rows, record.layout, record.roster, record.without_sensors)
        found += breaches(record, seen, topic, payload)
        record.observe(topic, payload)
    return found


@pytest.mark.parametrize(
    "breaches, layout_id, rows, holds, breached",
    HISTORY_CASES,
    ids=[case[0].__name__ for case in HISTORY_CASES],
)
def test_a_history_invariant_holds_and_is_breached(
    breaches: Breaches, layout_id: str, rows: Rows, holds: Messages, breached: Messages
) -> None:
    assert breaches_over(breaches, layout_id, rows, holds) == []
    assert len(breaches_over(breaches, layout_id, rows, breached)) == 1


def test_a_move_after_a_grant_at_stop_breaks_the_move_invariant() -> None:
    """A grant at `stop` is no permission to move, so no `move` follows it
    (#1664)."""
    at_stop = (TO_DN[0], {**TO_DN[1], "aspect": "stop"})
    assert breaches_over(
        adr_0025_move_follows_its_grant, BENCH, STANDING, [at_stop, moved()]
    ) == ["single moves over crossover.to_dn on a grant at stop"]


def test_a_move_for_another_transit_than_its_grant_breaks_the_move_invariant() -> None:
    """The `move` names the train and the transit its grant named (#1664)."""
    other = (MOVE, {**moved()[1], "connection": "west_ladder", "transit": "to_dn"})
    assert (
        len(
            breaches_over(
                adr_0025_move_follows_its_grant, BENCH, STANDING, [TO_DN, other]
            )
        )
        == 1
    )


def test_a_released_train_stopped_overdue_is_not_reported() -> None:
    """A train `layout` stopped for not arriving within the allowance is
    listed on `state/overdue` before its `0.0`, and the release invariant
    leaves it out; one the row does not list is still reported (#1190)."""
    held = STANDING | {TAKEN: {"taken": {"single": "t-1"}}}
    released: Messages = [*STARTED, (TAKEN, {"taken": {}})]
    listed: tuple[str, Payload] = (
        OVERDUE,
        {"trains": [{"train": "single", "into": "dn_e", "reason": "no arrival"}]},
    )
    late: Messages = [*released, listed, wrote("3", 0.0)]
    assert breaches_over(adr_0081_release_in_automatic, BENCH, held, late) == []
    stopped: Messages = [*released, wrote("3", 0.0)]
    assert breaches_over(adr_0081_release_in_automatic, BENCH, held, stopped) == [
        "single released mid-move and stopped"
    ]


@pytest.mark.parametrize("drain", ["under way", "pressed"])
@pytest.mark.parametrize(
    "moving, breached",
    [(False, []), (True, ["single released mid-move and stopped"])],
)
def test_a_released_train_stopped_by_the_cut_that_ends_a_drain_is_not_reported(
    drain: str, moving: bool, breached: list[str]
) -> None:
    """With a drain under way or just pressed and nothing moving, the drain
    ends: `layout` writes 0 on every car before `state/power: off`, and the
    release invariant reads that 0 as dead rails. A drain pressed with nothing
    moving goes `off` at once, and `state/power` never reads `draining`. With
    a train still moving the drain goes on, and the same 0 is a train stopped
    mid-move (#1413)."""
    held = STANDING | {TAKEN: {"taken": {"single": "t-1"}}}
    draining: tuple[str, Payload] = (
        (POWER, {"power": "draining"})
        if drain == "under way"
        else (POWER_WANTED, {"power": "draining"})
    )
    cut: Messages = [
        *STARTED,
        (TAKEN, {"taken": {}}),
        (MOVING, {"moving": moving}),
        draining,
        wrote("3", 0.0),
    ]
    assert breaches_over(adr_0081_release_in_automatic, BENCH, held, cut) == breached


@pytest.mark.parametrize(
    "powers, breached",
    [
        (["off"], []),
        (["off", "on"], ["single released mid-move and stopped"]),
        (["off", "draining"], ["single released mid-move and stopped"]),
    ],
)
def test_a_released_train_is_stopped_only_while_the_rails_are_dead(
    powers: list[str], breached: list[str]
) -> None:
    """A train released mid-move over live rails may be written 0 while
    `state/power` reads `off`, though nobody pressed for it. Once the rails
    are live again with its move outstanding, the train still has the speed
    the person left, and the same 0 is a train stopped mid-move (ADR-0081,
    decision 6, #1968)."""
    stopped: Messages = [
        *STARTED,
        LET_GO,
        *[(POWER, {"power": power}) for power in powers],
        wrote("3", 0.0),
    ]
    assert breaches_over(adr_0081_release_in_automatic, BENCH, HELD, stopped) == (
        breached
    )


def test_a_train_stopped_on_its_far_sensors_first_report_owes_no_0() -> None:
    """`layout` may write the `0.0` when the far sensor first reports
    `occupied`, before the level has stood: nothing is owed once it has. A
    speed after that `0.0` with no settled row is a reading that did not
    stand, and breaches nothing."""
    early: Messages = [
        *STARTED,
        reported("dn_e.B"),
        wrote("3", 0.0),
        sensor("dn_e.B"),
    ]
    assert breaches_over(adr_0081_arrival_stops_the_train, BENCH, STANDING, early) == []
    back: Messages = [*STARTED, reported("dn_e.B"), wrote("3", 0.0), wrote("3", 0.3)]
    assert breaches_over(adr_0081_arrival_stops_the_train, BENCH, STANDING, back) == []


def test_a_train_running_once_its_far_sensors_level_has_stood_is_owed_a_0() -> None:
    """A car at a nonzero speed when the far sensor's settled row arrives is
    owed a `0`, whatever was written before the row: another speed breaches,
    and so does the car left running."""
    arrived: Messages = [
        *STARTED,
        sensor("dn_e.A"),
        reported("dn_e.B"),
        wrote("3", 0.0),
        wrote("3", 0.3),
        sensor("dn_e.B"),
    ]
    assert breaches_over(
        adr_0081_arrival_stops_the_train, BENCH, STANDING, [*arrived, wrote("3", 0.2)]
    ) == ["single's car 3 written 0.2 at its far sensor"]
    assert breaches_over(
        adr_0081_arrival_stops_the_train, BENCH, STANDING, arrived
    ) == ["single reached its far sensor and ['3'] were never written 0"]


HELD: Rows = STANDING | {TAKEN: {"taken": {"single": "t-1"}}}
LET_GO: tuple[str, Payload] = (TAKEN, {"taken": {}})
INSIDE: Messages = [TO_DN, ALIGNED, moved(), wrote("3", 0.3), sensor("dn_e.A")]
"""From `HELD`: a throttle has driven `single` into dn_e, its head past the
entry sensor and short of the far one, dn_e.B."""


def test_a_released_train_stopped_on_its_far_sensors_first_report_is_reported() -> None:
    """A train released mid-move runs on until its far sensor's `occupied`
    has stood. A `0.0` on that sensor's first report is a train stopped
    mid-move (#1687)."""
    stopped: Messages = [*INSIDE, LET_GO, reported("dn_e.B"), wrote("3", 0.0)]
    assert breaches_over(adr_0081_release_in_automatic, BENCH, HELD, stopped) == [
        "single released mid-move and stopped"
    ]


def test_a_released_train_whose_head_comes_in_on_an_occupied_far_sensor_stands() -> (
    None
):
    """The far sensor's `occupied` stood before the head came in, so it is
    not the train: `layout` stops the train as its head comes in, and it
    stands until that sensor's `clear` has stood. That `0.0` is no train
    stopped mid-move, and the train standing there is not one left standing.
    With the far sensor's `occupied` not stood, the same `0.0` is one
    (#1492, #1687)."""
    released: Messages = [*STARTED, TAKES, LET_GO]
    blocked: Messages = [
        *released,
        reported("dn_e.B"),
        sensor("dn_e.B"),
        reported("dn_e.A"),
        wrote("3", 0.0),
    ]
    assert breaches_over(adr_0081_release_in_automatic, BENCH, STANDING, blocked) == []
    not_stood: Messages = [
        *released,
        reported("dn_e.B"),
        reported("dn_e.B", False),
        reported("dn_e.A"),
        wrote("3", 0.0),
    ]
    assert breaches_over(adr_0081_release_in_automatic, BENCH, STANDING, not_stood) == [
        "single released mid-move and stopped"
    ]


def test_a_train_taken_before_its_head_comes_in_on_an_occupied_far_report_stands() -> (
    None
):
    """Released mid-move, its far sensor reports `occupied`, and a throttle
    takes it before the head comes in. `layout` reads the last level that
    sensor reported for a held train, so it stops the train as the head
    comes in with that `occupied` not stood. Let go there, the train stands
    for its far sensor and is not one left standing (#1492, #1687)."""
    taken_late: Messages = [
        *STARTED,
        TAKES,
        LET_GO,
        reported("dn_e.B"),
        TAKES,
        reported("dn_e.A"),
        wrote("3", 0.0),
        LET_GO,
    ]
    assert (
        breaches_over(adr_0081_release_in_automatic, BENCH, STANDING, taken_late) == []
    )


def test_a_never_held_train_stopped_on_a_far_report_that_has_not_stood_is_reported() -> (
    None
):
    """A train `layout` drives that no throttle ever held runs on through its
    far sensor's first `occupied` report: a `0.0` while that report has not
    stood is a stop mid-move. At the arrival, the level having stood, it is
    not, and neither is the stop of a train the overdue row lists, nor one
    with the supply off (#1687)."""
    breach = breaches_over(
        adr_0098_a_far_report_that_has_not_stood_stops_nothing,
        BENCH,
        STANDING,
        [*INSIDE, reported("dn_e.B"), wrote("3", 0.0)],
    )
    assert breach == ["single stopped on a far report that has not stood"]
    listed: tuple[str, Payload] = (
        OVERDUE,
        {"trains": [{"train": "single", "into": "dn_e", "reason": "no arrival"}]},
    )
    for fine in (
        [*INSIDE, reported("dn_e.B"), sensor("dn_e.B"), wrote("3", 0.0)],
        [*INSIDE, reported("dn_e.B"), listed, wrote("3", 0.0)],
        [*INSIDE, reported("dn_e.B"), (POWER, {"power": "off"}), wrote("3", 0.0)],
        [*INSIDE, reported("dn_e.B"), reported("dn_e.B", False), wrote("3", 0.3)],
    ):
        assert (
            breaches_over(
                adr_0098_a_far_report_that_has_not_stood_stops_nothing,
                BENCH,
                STANDING,
                fine,
            )
            == []
        )
    held = breaches_over(
        adr_0098_a_far_report_that_has_not_stood_stops_nothing,
        BENCH,
        HELD,
        [*INSIDE, reported("dn_e.B"), wrote("3", 0.0)],
    )
    assert held == []


REPORTED_INSIDE: Messages = [
    TO_DN,
    REPORTED,
    moved(),
    lies("12", "thrown"),
    wrote("3", 0.3),
    sensor("dn_e.A"),
]
"""From `STANDING`: `layout` has driven `single` into dn_e over a transit
whose point 12 is reported, its head past the entry sensor and short of the
far one, dn_e.B."""


@pytest.mark.parametrize(
    "stop",
    [lies("12", "closed"), (POWER_WANTED, {"power": "off"})],
    ids=["wrong report", "off pressed"],
)
def test_a_train_stopped_for_a_wrong_report_or_power_off_on_a_far_report_is_not_reported(
    stop: tuple[str, Payload],
) -> None:
    """A reported point of the transit saying another position than its
    `align` asked stops the train (ADR-0097, decision 7), and so does
    `power_wanted: off` before `state/power` answers (ADR-0078). Neither
    `0.0` is a stop on a far report that has not stood (#1730)."""
    assert (
        breaches_over(
            adr_0098_a_far_report_that_has_not_stood_stops_nothing,
            BENCH,
            STANDING,
            [*REPORTED_INSIDE, reported("dn_e.B"), stop, wrote("3", 0.0)],
        )
        == []
    )


def test_a_halted_train_driven_again_on_a_new_move_is_held_to_the_far_report_rule() -> (
    None
):
    """A train a wrong report stopped is exempt until a new `move` for it is
    heard. Begun again, a `0.0` on its far report that has not stood is a
    stop mid-move (#1730)."""
    again: Messages = [
        TO_DN,
        REPORTED,
        moved(),
        lies("12", "thrown"),
        wrote("3", 0.3),
        lies("12", "closed"),
        wrote("3", 0.0),
        moved(),
        lies("12", "thrown"),
        wrote("3", 0.3),
        sensor("dn_e.A"),
        reported("dn_e.B"),
        wrote("3", 0.0),
    ]
    assert breaches_over(
        adr_0098_a_far_report_that_has_not_stood_stops_nothing,
        BENCH,
        STANDING,
        again,
    ) == ["single stopped on a far report that has not stood"]


@pytest.mark.parametrize(
    ("asked", "breach"), [(0.0, []), (125.0, ["single released mid-move and stopped"])]
)
def test_a_halted_train_released_running_may_be_stopped_only_with_its_lever_at_0(
    asked: float, breach: list[str]
) -> None:
    """A wrong report stopped the train, its throttle drove it on, and it is
    let go while it still runs. Slowing to the lever's `0` it is taken up as a
    standing train is, and otherwise keeps its speed (ADR-0081, decision 6,
    #1909)."""
    turned: Payload = {"train": "single", "speed": asked, "throttle": "t-1"}
    released: Messages = [
        *REPORTED_INSIDE,
        lies("12", "closed"),
        wrote("3", 0.0),
        TAKES,
        wrote("3", 0.3),
        ("tc49/layout/throttle_wanted", turned),
        LET_GO,
        wrote("3", 0.0),
    ]
    assert (
        breaches_over(adr_0081_release_in_automatic, BENCH, STANDING, released)
        == breach
    )


@pytest.mark.parametrize("released", [False, True])
def test_a_train_stopped_as_its_far_level_stands_after_an_entry_report_is_not_reported(
    released: bool,
) -> None:
    """The far sensor reports, the entry sensor reports while that count
    runs, and the far level stands before the entry level: no arrival, and
    `layout` stops the train in that turn. So does a far level settled
    `occupied` when the entry report comes. Neither `0.0` is a stop on a far
    report that has not stood or a stop mid-move, and the train standing
    there is not one left standing (#1492, #1687)."""
    let_go: Messages = [TAKES, LET_GO] if released else []
    orders: list[Messages] = [
        [reported("dn_e.B"), reported("dn_e.A"), sensor("dn_e.B"), wrote("3", 0.0)],
        [reported("dn_e.B"), sensor("dn_e.B"), reported("dn_e.A"), wrote("3", 0.0)],
    ]
    for order in orders:
        messages: Messages = [*STARTED, *let_go, *order]
        for rule in (
            adr_0098_a_far_report_that_has_not_stood_stops_nothing,
            adr_0081_release_in_automatic,
        ):
            assert breaches_over(rule, BENCH, STANDING, messages) == []


def test_a_train_released_standing_at_its_far_sensor_is_not_reported() -> None:
    """A train a throttle holds is stopped after its far sensor's first
    `occupied` report and then released. It stands until the level has stood
    or `layout` gives it a speed, and is not one left standing."""
    standing: Messages = [*INSIDE, reported("dn_e.B"), wrote("3", 0.0), LET_GO]
    assert breaches_over(adr_0081_release_in_automatic, BENCH, HELD, standing) == []


def test_a_speed_written_after_the_far_sensors_report_ends_the_standing() -> None:
    """The next nonzero speed `layout` gives the train ends its standing at
    the far sensor, once that sensor has said `clear`: with no further
    `occupied` report from it, a `0.0` after that speed is a train stopped
    mid-move, and a train released at `0` is left standing."""
    cleared = reported("dn_e.B", False)
    standing: Messages = [*INSIDE, reported("dn_e.B"), wrote("3", 0.0), cleared]
    stopped: Messages = [*standing, LET_GO, wrote("3", 0.3), wrote("3", 0.0)]
    assert breaches_over(adr_0081_release_in_automatic, BENCH, HELD, stopped) == [
        "single released mid-move and stopped"
    ]
    left: Messages = [
        *standing,
        LET_GO,
        wrote("3", 0.3),
        TAKES,
        wrote("3", 0.0),
        LET_GO,
    ]
    assert breaches_over(adr_0081_release_in_automatic, BENCH, HELD, left) == [
        "single released mid-move and left standing"
    ]
    again: Messages = [
        *INSIDE,
        reported("dn_e.B"),
        wrote("3", 0.0),
        LET_GO,
        cleared,
        wrote("3", 0.3),
        wrote("3", 0.0),
    ]
    assert breaches_over(adr_0081_release_in_automatic, BENCH, HELD, again) == [
        "single released mid-move and stopped"
    ]


def test_a_speed_the_throttle_wrote_leaves_the_train_standing_at_its_far_sensor() -> (
    None
):
    """A person drives the held train on after its stop, the far sensor says
    `clear`, and they stop and release it. `layout` gives it no speed until
    the `clear` has stood for the clear hold, so it is not one left
    standing."""
    driven_on: Messages = [
        *INSIDE,
        reported("dn_e.B"),
        wrote("3", 0.0),
        wrote("3", 0.3),
        reported("dn_e.B", False),
        wrote("3", 0.0),
        LET_GO,
    ]
    assert breaches_over(adr_0081_release_in_automatic, BENCH, HELD, driven_on) == []


def test_a_held_train_driven_on_after_its_far_sensor_stop_is_owed_no_second_0() -> None:
    """A held train is stopped once for its far sensor. A car at `0` since
    that sensor's first `occupied` report, which its throttle then drove on,
    is owed nothing when the level has stood. A train a throttle takes only
    after its `move` is heard was not stopped for that report, and owes its
    `0` (#1687)."""
    stopped: Messages = [*INSIDE, reported("dn_e.B"), wrote("3", 0.0)]
    driven_on: Messages = [*stopped, wrote("3", 0.3), sensor("dn_e.B")]
    assert breaches_over(adr_0081_arrival_stops_the_train, BENCH, HELD, driven_on) == []
    at_0_already: Messages = [
        TO_DN,
        ALIGNED,
        moved(),
        sensor("dn_e.A"),
        reported("dn_e.B"),
        wrote("3", 0.3),
        sensor("dn_e.B"),
    ]
    assert (
        breaches_over(adr_0081_arrival_stops_the_train, BENCH, HELD, at_0_already) == []
    )
    from_the_start: Messages = [
        reported("dn_e.B"),
        TO_DN,
        ALIGNED,
        TAKES,
        moved(),
        wrote("3", 0.3),
        sensor("dn_e.A"),
        sensor("dn_e.B"),
    ]
    assert (
        breaches_over(adr_0081_arrival_stops_the_train, BENCH, STANDING, from_the_start)
        == []
    )
    taken_later: Messages = [
        reported("dn_e.B"),
        TO_DN,
        ALIGNED,
        moved(),
        TAKES,
        wrote("3", 0.3),
        sensor("dn_e.A"),
        sensor("dn_e.B"),
    ]
    assert breaches_over(
        adr_0081_arrival_stops_the_train, BENCH, STANDING, taken_later
    ) == ["single reached its far sensor and ['3'] were never written 0"]


def test_a_held_train_never_at_0_since_its_far_sensors_report_is_owed_a_0() -> None:
    """Running through the report with no `0.0`, or given a speed by `layout`
    after its release, the train is owed its `0` when the level has stood."""
    owed = ["single reached its far sensor and ['3'] were never written 0"]
    ran_through: Messages = [*INSIDE, reported("dn_e.B"), sensor("dn_e.B")]
    assert (
        breaches_over(adr_0081_arrival_stops_the_train, BENCH, HELD, ran_through)
        == owed
    )
    given_back: Messages = [
        *INSIDE,
        reported("dn_e.B"),
        wrote("3", 0.0),
        LET_GO,
        wrote("3", 0.3),
        sensor("dn_e.B"),
    ]
    assert (
        breaches_over(adr_0081_arrival_stops_the_train, BENCH, HELD, given_back) == owed
    )


def test_a_train_stands_while_its_far_sensors_occupied_has_not_stood() -> None:
    """The far sensor's last report is `occupied` and its level has not stood,
    so `layout` gives the train no speed, whatever speed its throttle wrote
    it since that report: released at `0`, it is not one left standing."""
    driven_on: Messages = [
        *INSIDE,
        reported("dn_e.B"),
        wrote("3", 0.0),
        wrote("3", 0.3),
        wrote("3", 0.0),
        LET_GO,
    ]
    assert breaches_over(adr_0081_release_in_automatic, BENCH, HELD, driven_on) == []


def test_a_train_that_arrived_standing_is_not_reported_on_its_next_grant() -> None:
    """A released train standing at its far sensor arrives when the level has
    stood, with no further `0.0`. Its move is over, so it is not one left
    standing when it is granted its next move."""
    back: tuple[str, Payload] = (
        MOVE_GRANTED,
        {
            "id": "r2",
            "train": "single",
            "transit": "crossover.to_dn",
            "into": "up_w",
            "aspect": "caution",
        },
    )
    standing: Messages = [*INSIDE, reported("dn_e.B"), wrote("3", 0.0), LET_GO]
    arrived: Messages = [*standing, sensor("dn_e.B"), back]
    assert breaches_over(adr_0081_release_in_automatic, BENCH, HELD, arrived) == []


OTHER_REPORTS: Messages = [
    reported("dn_e.A"),
    reported("dn_e.B", False),
    ("tc49/layout/sensor", {"addr": "dn_e.B", "occupancy": "unknown", "reason": "x"}),
]
"""Reports that put no train at dn_e.B: the entry sensor's, and the far
sensor's `clear` and `unknown`."""


@pytest.mark.parametrize("reports", [[], OTHER_REPORTS], ids=["none", "other"])
def test_a_released_train_with_no_far_report_is_reported_as_before(
    reports: Messages,
) -> None:
    """With no `occupied` report from the far sensor, a train released
    mid-move and written `0.0` is one stopped, and a train released at `0`
    with its move outstanding is one left standing."""
    stopped: Messages = [*INSIDE, LET_GO, *reports, wrote("3", 0.0)]
    assert breaches_over(adr_0081_release_in_automatic, BENCH, HELD, stopped) == [
        "single released mid-move and stopped"
    ]
    left: Messages = [*INSIDE, *reports, wrote("3", 0.0), LET_GO]
    assert breaches_over(adr_0081_release_in_automatic, BENCH, HELD, left) == [
        "single released mid-move and left standing"
    ]


TAKES: tuple[str, Payload] = (TAKEN, {"taken": {"single": "t-1"}})


def test_a_short_train_whole_in_a_centered_block_has_arrived() -> None:
    """`single`, 600 mm, is driven into dn_e, 1000 mm. Where dn_e is
    `centered`, its move ends with the whole train in, the entry sensor
    having read `occupied` and then `clear`: released there, it has no move
    outstanding and its `0.0` is no stop mid-move. Where dn_e stops at its far
    sensor, the move goes on to that sensor (#1663)."""
    whole_in: Messages = [*INSIDE, sensor("dn_e.A", False), LET_GO, wrote("3", 0.0)]
    drawn = deepcopy(document())
    drawn["blocks"]["dn_e"]["stop_position"] = "centered"
    centered = Record(Layout.from_document(drawn), HELD, stock())
    far = Record(railroad(), HELD, stock())

    found: dict[str, list[str]] = {}
    for name, record in (("centered", centered), ("far", far)):
        found[name] = []
        for topic, payload in [*whole_in, (QUIET, {})]:
            seen = View(record.rows, record.layout, record.roster)
            found[name] += adr_0081_release_in_automatic(record, seen, topic, payload)
            record.observe(topic, payload)

    assert found == {
        "centered": [],
        "far": ["single released mid-move and stopped"],
    }


@pytest.mark.parametrize(
    ("drawn_mm", "published_mm", "breaches"),
    [
        (500, 1000, []),
        (1000, 500, ["single released mid-move and stopped"]),
    ],
    ids=["longer", "shorter"],
)
def test_a_published_length_decides_whether_a_move_ends_with_the_whole_train_in(
    drawn_mm: int, published_mm: int, breaches: list[str]
) -> None:
    """dn_e is `centered`, and `tc49/occupancy/state/block_lengths` gives it a
    length other than the drawing's before the move. `single`, 600 mm, is
    shorter than the block by the published length and not by the drawn one,
    or the other way round: the published length decides whether its move
    ends with the whole train in, as it does for `layout` (#1899)."""
    drawn = deepcopy(document())
    drawn["blocks"]["dn_e"]["stop_position"] = "centered"
    drawn["blocks"]["dn_e"]["length"] = drawn_mm
    record = Record(Layout.from_document(drawn), HELD, stock())
    lengths: tuple[str, Payload] = (BLOCK_LENGTHS, {"lengths": {"dn_e": published_mm}})
    whole_in: Messages = [
        lengths,
        *INSIDE,
        sensor("dn_e.A", False),
        LET_GO,
        wrote("3", 0.0),
    ]

    found: list[str] = []
    for topic, payload in [*whole_in, (QUIET, {})]:
        seen = View(record.rows, record.layout, record.roster)
        found += adr_0081_release_in_automatic(record, seen, topic, payload)
        record.observe(topic, payload)

    assert found == breaches


def test_a_row_with_no_block_gives_back_the_drawings_length() -> None:
    """dn_e is `centered` and drawn 1000 mm. A row gives it 500, and a row
    with no block follows it: `single`, 600 mm, is shorter than the drawn
    block, so its move ends with the whole train in (#1899)."""
    drawn = deepcopy(document())
    drawn["blocks"]["dn_e"]["stop_position"] = "centered"
    record = Record(Layout.from_document(drawn), HELD, stock())
    whole_in: Messages = [
        (BLOCK_LENGTHS, {"lengths": {"dn_e": 500}}),
        (BLOCK_LENGTHS, {"lengths": {}}),
        *INSIDE,
        sensor("dn_e.A", False),
        LET_GO,
        wrote("3", 0.0),
    ]

    found: list[str] = []
    for topic, payload in [*whole_in, (QUIET, {})]:
        seen = View(record.rows, record.layout, record.roster)
        found += adr_0081_release_in_automatic(record, seen, topic, payload)
        record.observe(topic, payload)

    assert found == []


def test_a_move_whose_request_goes_on_ends_at_the_far_sensor_of_a_centered_block() -> (
    None
):
    """dn_e is `centered` and `single`, 600 mm, is shorter than it. A move
    with `last` false goes on to dn_e.B: released with the whole train in and
    written `0.0` short of that sensor, the train was stopped mid-move. The
    same trace with `last` true ended with the whole train in (#1681)."""
    drawn = deepcopy(document())
    drawn["blocks"]["dn_e"]["stop_position"] = "centered"
    centered = Layout.from_document(drawn)

    found: dict[bool, list[str]] = {}
    for last in (False, True):
        record = Record(centered, HELD, stock())
        at_rest: Messages = [
            TO_DN,
            ALIGNED,
            moved(last),
            wrote("3", 0.3),
            sensor("dn_e.A"),
            sensor("dn_e.A", False),
            LET_GO,
            wrote("3", 0.0),
        ]
        found[last] = []
        for topic, payload in [*at_rest, (QUIET, {})]:
            seen = View(record.rows, record.layout, record.roster)
            found[last] += adr_0081_release_in_automatic(record, seen, topic, payload)
            record.observe(topic, payload)

    assert found == {False: ["single released mid-move and stopped"], True: []}


def test_a_train_held_from_the_start_and_released_is_not_reported() -> None:
    """The far sensor's last report is `occupied` and has not stood when the
    `move` is heard for a train a throttle holds, so the train stands for that
    sensor. Released, it still stands, and is not one left standing. A train
    a throttle takes only after its `move` is heard is given its speed while
    the count runs, so one released standing is left standing (#1687)."""
    from_the_start: Messages = [
        reported("dn_e.B"),
        TO_DN,
        ALIGNED,
        TAKES,
        moved(),
        LET_GO,
    ]
    assert (
        breaches_over(adr_0081_release_in_automatic, BENCH, STANDING, from_the_start)
        == []
    )
    taken_later: Messages = [
        reported("dn_e.B"),
        TO_DN,
        ALIGNED,
        moved(),
        TAKES,
        LET_GO,
    ]
    assert breaches_over(
        adr_0081_release_in_automatic, BENCH, STANDING, taken_later
    ) == ["single released mid-move and left standing"]


def test_a_far_report_before_the_trains_first_speed_counts_too() -> None:
    """A throttle holds the train and its `move` has been given no speed by
    `layout`. The far sensor reports `occupied`, and the train released
    standing is not one left standing, with its head in or not."""
    not_begun: Messages = [TO_DN, ALIGNED, moved(), reported("dn_e.B"), LET_GO]
    assert breaches_over(adr_0081_release_in_automatic, BENCH, HELD, not_begun) == []
    head_in: Messages = [
        TO_DN,
        ALIGNED,
        moved(),
        reported("dn_e.B"),
        sensor("dn_e.A"),
        LET_GO,
    ]
    assert breaches_over(adr_0081_release_in_automatic, BENCH, HELD, head_in) == []


@pytest.mark.parametrize(
    "before",
    [
        [reported("dn_e.B"), reported("dn_e.B", False)],
        [reported("dn_e.B"), sensor("dn_e.B"), sensor("dn_e.B", False)],
        [reported("dn_e.B"), sensor("dn_e.B")],
        [reported("dn_e.B"), sensor("dn_e.B"), reported("dn_e.B")],
    ],
    ids=["clear again", "stood and cleared", "stood", "stood, then a repeat"],
)
def test_a_far_report_no_longer_counting_when_the_move_is_heard_does_not_count(
    before: Messages,
) -> None:
    """The far sensor said `clear` after its `occupied`, or its level has
    stood, which a repeat `occupied` report does not undo: `layout` gives that
    train its speed, so one released standing is left standing."""
    left: Messages = [*before, TO_DN, ALIGNED, TAKES, moved(), LET_GO]
    assert breaches_over(adr_0081_release_in_automatic, BENCH, STANDING, left) == [
        "single released mid-move and left standing"
    ]


def test_a_repeat_of_a_level_that_has_stood_puts_no_train_at_its_far_sensor() -> None:
    """The far sensor's `occupied` stood before the `move` was heard, and the
    sensor goes on repeating it about once a second. No count runs for it, so
    a train a throttle holds is not stopped for it, and one released standing
    is left standing. Bar a sensor `state/unknown_sensors` lists, whose equal
    level counts like a new one."""
    stood: Messages = [reported("dn_e.B"), sensor("dn_e.B")]
    left: Messages = [
        *stood,
        TO_DN,
        ALIGNED,
        moved(),
        TAKES,
        reported("dn_e.B"),
        LET_GO,
    ]
    assert breaches_over(adr_0081_release_in_automatic, BENCH, STANDING, left) == [
        "single released mid-move and left standing"
    ]
    listed: Messages = [
        *stood,
        listing("dn_e.B"),
        TO_DN,
        ALIGNED,
        moved(),
        TAKES,
        reported("dn_e.B"),
        LET_GO,
    ]
    assert breaches_over(adr_0081_release_in_automatic, BENCH, STANDING, listed) == []


def test_a_speed_written_ends_the_standing_from_the_start() -> None:
    """The far sensor says `clear`, and `layout` gives the released train its
    speed once that has stood."""
    given: Messages = [
        reported("dn_e.B"),
        TO_DN,
        ALIGNED,
        TAKES,
        moved(),
        LET_GO,
        reported("dn_e.B", False),
        wrote("3", 0.3),
        TAKES,
        wrote("3", 0.0),
        LET_GO,
    ]
    assert breaches_over(adr_0081_release_in_automatic, BENCH, STANDING, given) == [
        "single released mid-move and left standing"
    ]


# -- momentum: a speed changing in steps (rails49/.github#90, #1471) ----------

STRAIGHT: tuple[str, Payload] = (
    MOVE,
    {
        "train": "single",
        "connection": "crossover",
        "transit": "straight",
        "into": "up_e",
        "last": True,
    },
)
"""A further `move` for `single`, over `crossover.straight`, with no `align`
naming that transit."""

OVER_A_START: list[Breaches] = [
    adr_0031_no_traction_before_align,
    adr_0097_no_departure_before_the_report,
    adr_0047_traction_from_the_near_end,
    adr_0052_sign_composed,
    adr_0052_no_traction_without_facing,
]
"""The rules read off the moves a speed starts."""


@pytest.mark.parametrize(
    "breaches", OVER_A_START, ids=[each.__name__ for each in OVER_A_START]
)
def test_a_start_from_rest_in_steps_breaches_no_rule_over_a_start(
    breaches: Breaches,
) -> None:
    """Under momentum `layout` brings a train up to its speed limit in steps.
    The first leaves rest and is the start; the others start nothing."""
    stepped: Messages = [
        TO_DN,
        ALIGNED,
        moved(),
        wrote("3", 0.1),
        wrote("3", 0.2),
        wrote("3", 0.3),
    ]
    assert breaches_over(breaches, BENCH, STANDING, stepped) == []


def test_a_step_of_a_running_train_starts_no_move() -> None:
    """A `move` heard while the train runs is not started by the train's next
    step: `layout` has not acted on it. With the car at rest, the same speed
    is that move's start, and owes its `align`."""
    running: Messages = [*STARTED, STRAIGHT, wrote("3", 0.2)]
    assert (
        breaches_over(adr_0031_no_traction_before_align, BENCH, STANDING, running) == []
    )
    at_rest: Messages = [*STARTED, wrote("3", 0.0), STRAIGHT, wrote("3", 0.2)]
    assert breaches_over(
        adr_0031_no_traction_before_align, BENCH, STANDING, at_rest
    ) == ["single driven over crossover.straight before an align named it"]


# -- a train slowed at its far sensor (#1687) ---------------------------------

SLOWED: Messages = [
    *STARTED,
    sensor("dn_e.A"),
    reported("dn_e.B"),
    wrote("3", 0.2),
    wrote("3", 0.1),
    sensor("dn_e.B"),
]
"""From `STANDING`: `single` is slowed after its far sensor's first `occupied`
report, and that level has stood with the train at 0.1."""

OWED = ["single reached its far sensor and ['3'] were never written 0"]


@pytest.mark.parametrize(
    "report", [[reported("dn_e.B")], []], ids=["far report", "no far report"]
)
def test_a_train_slowed_short_of_its_arrival_is_owed_its_0(report: Messages) -> None:
    """A train no throttle holds is owed its `0` when its far sensor's level
    has stood, whatever lower speeds it was written after that sensor's first
    `occupied` report or before it."""
    slowed: Messages = [
        *STARTED,
        sensor("dn_e.A"),
        *report,
        wrote("3", 0.2),
        wrote("3", 0.1),
        sensor("dn_e.B"),
    ]
    assert (
        breaches_over(adr_0081_arrival_stops_the_train, BENCH, STANDING, slowed) == OWED
    )


@pytest.mark.parametrize(
    "speed", [0.05, 0.15, -0.05], ids=["lower", "higher", "the other sign"]
)
def test_a_speed_after_the_arrival_breaches_at_the_far_sensor(speed: float) -> None:
    """Once the far sensor's level has stood, any nonzero speed before the
    `0` breaches, a lower one included."""
    faster: Messages = [*SLOWED, wrote("3", speed)]
    assert breaches_over(adr_0081_arrival_stops_the_train, BENCH, STANDING, faster) == [
        f"single's car 3 written {speed} at its far sensor"
    ]


def test_a_move_heard_ends_what_the_far_sensor_was_owed() -> None:
    """A further `move` is heard for a train at its far sensor. `layout`
    gives the train its speed limit from the speed it has, and the sensor is
    owed no `0`."""
    on: Messages = [
        *STARTED,
        reported("dn_e.B"),
        wrote("3", 0.2),
        sensor("dn_e.B"),
        STRAIGHT,
        wrote("3", 0.3),
    ]
    assert breaches_over(adr_0081_arrival_stops_the_train, BENCH, STANDING, on) == []


def test_a_train_running_where_its_move_ended_is_one_standing_in_manual() -> None:
    """In `manual`, a train no throttle holds that is still running when its
    far sensor's level has stood and its move is over is reported, at its
    speed or at a lower one."""
    manual = STANDING | {DRIVING: {"driving": "manual"}}
    slowed: Messages = [
        *STARTED,
        sensor("dn_e.A"),
        reported("dn_e.B"),
        wrote("3", 0.2),
        sensor("dn_e.B"),
    ]
    assert breaches_over(adr_0079_manual_untaken_stands, BENCH, manual, slowed) == [
        "single stands in manual with no throttle at {'3': 0.2}"
    ]
    running: Messages = [
        *STARTED,
        sensor("dn_e.A"),
        reported("dn_e.B"),
        sensor("dn_e.B"),
    ]
    assert breaches_over(adr_0079_manual_untaken_stands, BENCH, manual, running) == [
        "single stands in manual with no throttle at {'3': 0.3}"
    ]


def test_the_manual_invariant_reads_the_sensor_report_and_the_move() -> None:
    """It follows a move under way from the `move` heard and the sensors'
    reports, an `occupied` report saying the head is no longer short of the
    sensor that sent it (#1471, #1492)."""
    by_name = {
        invariant.breaches.__name__: invariant for invariant in HISTORY_INVARIANTS
    }
    manual = by_name["adr_0079_manual_untaken_stands"]
    assert "tc49/layout/sensor" in manual.reads
    assert "tc49/layout/move" in manual.reads
    assert cross_app(manual)


IN_DN: Messages = [
    TO_DN,
    ALIGNED,
    moved(),
    wrote("3", 0.3),
    (FACING, {"facing": {"single": "dn_e.A-to-B"}, "leading": {"single": "head"}}),
    sensor("dn_e.A"),
]
"""From `STANDING`: `layout` has driven `single` into dn_e, its head past the
entry sensor, and its facing names dn_e."""
BACK_OUT: Messages = [
    (
        MOVE_GRANTED,
        {
            "id": "r2",
            "train": "single",
            "transit": "crossover.to_dn",
            "into": "up_w",
            "aspect": "caution",
        },
    ),
    ALIGNED,
    (
        MOVE,
        {
            "train": "single",
            "connection": "crossover",
            "transit": "to_dn",
            "into": "up_w",
            "last": True,
        },
    ),
]
"""The move back out through dn_e.A, the end `single` came in at: propelled,
so the other sign."""


def test_a_move_back_out_starts_at_once_for_a_train_standing_at_its_far_sensor() -> (
    None
):
    """`layout` holds a move back out by the entry end until the arrival, bar
    a train a throttle held at its far sensor's first `occupied` report and
    standing since: that move is acted on at once. Its speed is the move's own
    sign, and the far sensor the train stood for owes it no `0` once its
    level has stood."""
    back: Messages = [
        *IN_DN,
        TAKES,
        reported("dn_e.B"),
        wrote("3", 0.0),
        LET_GO,
        *BACK_OUT,
        wrote("3", -0.3),
    ]
    assert breaches_over(adr_0052_sign_composed, BENCH, STANDING, back) == []
    stood: Messages = [*back, sensor("dn_e.B")]
    assert breaches_over(adr_0081_arrival_stops_the_train, BENCH, STANDING, stood) == []


def test_a_move_back_out_starts_at_once_while_the_far_occupied_has_not_stood() -> None:
    """A throttle holds the train at its far sensor's first `occupied`
    report, and the person drives it on, stops it and lets it go. The far
    sensor's `occupied` has not stood, so it still stands for that sensor,
    and the move back out is acted on at once."""
    back: Messages = [
        *IN_DN,
        TAKES,
        reported("dn_e.B"),
        wrote("3", 0.2),
        wrote("3", 0.0),
        LET_GO,
        *BACK_OUT,
        wrote("3", -0.3),
        sensor("dn_e.B"),
    ]
    assert breaches_over(adr_0081_arrival_stops_the_train, BENCH, STANDING, back) == []


def test_a_move_back_out_is_held_for_a_train_with_no_far_report() -> None:
    """With no `occupied` report from its far sensor the train runs on, the
    move back out is held, and a speed of that move's sign is not its start."""
    back: Messages = [*IN_DN, wrote("3", 0.0), *BACK_OUT, wrote("3", -0.3)]
    assert breaches_over(adr_0052_sign_composed, BENCH, STANDING, back) == [
        "single's car 3 is written -0.3, the move gives it +1"
    ]


def test_a_move_back_out_heard_while_the_train_ran_stays_held_after_a_stop() -> None:
    """`layout` holds a move back out heard while the train ran until the
    arrival. A throttle takes the train, the far sensor's `occupied` stops it
    and does not stand, and once released the speed given back is the move
    under way's, not the start of the one held (#1515)."""
    back: Messages = [
        *IN_DN,
        *BACK_OUT,
        TAKES,
        reported("dn_e.B"),
        wrote("3", 0.0),
        LET_GO,
        reported("dn_e.B", occupied=False),
        wrote("3", 0.3),
    ]
    assert breaches_over(adr_0052_sign_composed, BENCH, STANDING, back) == []


@pytest.mark.parametrize(
    ("facing", "leading", "speed"),
    [
        ("up_w.A-to-B", "head", 0.3),
        ("up_w.B-to-A", "head", -0.3),
        ("up_w.B-to-A", "rear", 0.3),
    ],
    ids=[
        "nose-first, led by its head",
        "propelled, led by its head",
        "propelled, led by its rear",
    ],
)
def test_the_sign_of_a_move_reads_the_leading_end(
    facing: str, leading: str, speed: float
) -> None:
    """`single` leaves up_w by its B end, and its one car is `forward`. The
    movement is head first where the move is nose-first and the train is led
    by its head, or propelled and led by its rear, and the car is then written
    a positive speed (#1509). The fourth combination is the case in
    `HISTORY_CASES`."""
    rows = STANDING | faces(facing, leading)
    given: Messages = [TO_DN, ALIGNED, moved(), wrote("3", speed)]
    assert breaches_over(adr_0052_sign_composed, BENCH, rows, given) == []
    other: Messages = [TO_DN, ALIGNED, moved(), wrote("3", -speed)]
    assert len(breaches_over(adr_0052_sign_composed, BENCH, rows, other)) == 1


FACES: Rows = {FACING: {"facing": {"t1": "west_1.A-to-B"}, "leading": {"t1": "head"}}}
TURNED: tuple[str, Payload] = (
    FACING,
    {"facing": {"t1": "west_1.B-to-A"}, "leading": {"t1": "head"}},
)
WITH_NO_MOVE = ["t1 turned from west_1.A-to-B to west_1.B-to-A with no move"]


def turn_round(
    train: str = "t1", state: str = "later", phase: str = "running"
) -> Payload:
    """A timetable row whose one entry is a turn-round of `train`."""
    return {
        "timetable": "evening",
        "phase": phase,
        "record": False,
        "start": "06:00",
        "repeat": "1d00:00",
        "trains": {},
        "positioning": [],
        "entries": [{"at": "06:08", "train": train, "turn": True, "state": state}],
    }


@pytest.mark.parametrize("state", ["later", "held"])
def test_a_train_a_running_timetable_has_a_turn_round_for_may_be_turned(
    state: str,
) -> None:
    """The scheduler applies a timetable's turn-round with no gesture, so the
    row that lists the entry as not yet applied is what allows the facing to
    change (#1353). The row is read as a retained value and as a message."""
    row = turn_round(state=state)
    retained = FACES | {TIMETABLE: row}
    assert (
        breaches_over(adr_0019_facing_turns_on_a_move, MEET, retained, [TURNED]) == []
    )
    said: Messages = [(TIMETABLE, row), TURNED]
    assert breaches_over(adr_0019_facing_turns_on_a_move, MEET, FACES, said) == []


@pytest.mark.parametrize(
    "row",
    [
        {"timetable": None},
        turn_round(train="t2"),
        turn_round(state="ended"),
        turn_round(phase="starting"),
        turn_round()
        | {
            "entries": [
                {"at": "06:08", "train": "t1", "to": ["e_main"], "state": "later"}
            ]
        },
    ],
    ids=[
        "no timetable loaded",
        "the turn-round is another train's",
        "the turn-round was applied",
        "the timetable is loaded and not started",
        "the entry is no turn-round",
    ],
)
def test_a_turn_no_turn_round_entry_allows_is_reported(row: Payload) -> None:
    retained = FACES | {TIMETABLE: row}
    found = breaches_over(adr_0019_facing_turns_on_a_move, MEET, retained, [TURNED])
    assert found == WITH_NO_MOVE


def test_the_facing_invariant_reads_state_timetable() -> None:
    """It allows a turn the timetable row lists, so it names the topic among
    its reads. The scheduler writes it, so the classification is unchanged
    (#1353)."""
    by_name = {
        invariant.breaches.__name__: invariant for invariant in HISTORY_INVARIANTS
    }
    facing = by_name["adr_0019_facing_turns_on_a_move"]
    assert TIMETABLE in facing.reads
    assert cross_app(facing)


AT_THE_BUFFER: Rows = {FACING: faced("west_1.B-to-A", "head")[1]}
"""t1 in the terminal block west_1 with its nose at the buffer, west_1.A."""


def test_a_train_facing_a_buffer_is_turned_at_rest_when_its_move_out_is_granted() -> (
    None
):
    """The scheduler turns a train that faces the buffer of a terminal block
    once a move out is granted: the facing names the same block and the other
    run, and the leading end changes with it (#1509). The grant still owes the
    facing change of the arrival."""
    out: Messages = [
        GRANT,
        faced("west_1.A-to-B", "rear"),
        faced("w_main.A-to-B", "rear"),
    ]
    found = breaches_over(adr_0019_facing_turns_on_a_move, MEET, AT_THE_BUFFER, out)
    assert found == []


@pytest.mark.parametrize(
    ("rows", "messages", "line"),
    [
        (
            AT_THE_BUFFER,
            [GRANT, faced("west_1.A-to-B", "head"), faced("w_main.A-to-B", "head")],
            "t1 turned from west_1.A-to-B to w_main.A-to-B with no move",
        ),
        (
            {FACING: faced("west_1.A-to-B", "head")[1]},
            [GRANT, faced("west_1.B-to-A", "rear"), faced("w_main.B-to-A", "rear")],
            "t1 turned from west_1.B-to-A to w_main.B-to-A with no move",
        ),
        (
            {FACING: faced("w_main.B-to-A", "head")[1]},
            [ONWARD, faced("w_main.A-to-B", "rear"), faced("loop_up.A-to-B", "rear")],
            "t1 turned from w_main.A-to-B to loop_up.A-to-B with no move",
        ),
    ],
    ids=[
        "the leading end did not change",
        "the nose was not at the buffer",
        "the block has two connected ends",
    ],
)
def test_one_grant_allows_one_facing_change_bar_a_turn_out_of_a_terminal_block(
    rows: Rows, messages: Messages, line: str
) -> None:
    """A first change that is no turn at rest out of a terminal block is the
    one the grant allows, so the change on arrival is reported."""
    found = breaches_over(adr_0019_facing_turns_on_a_move, MEET, rows, messages)
    assert found == [line]


def test_a_train_facing_a_buffer_is_not_turned_with_no_move_granted() -> None:
    turn: Messages = [faced("west_1.A-to-B", "rear")]
    found = breaches_over(adr_0019_facing_turns_on_a_move, MEET, AT_THE_BUFFER, turn)
    assert found == ["t1 turned from west_1.B-to-A to west_1.A-to-B with no move"]


def test_a_train_facing_a_buffer_is_not_turned_on_arrival() -> None:
    """The grant outstanding is the move into the terminal block, not one out
    of it (#1518): t1 is recorded in west_1 with its nose at the buffer and
    then turned before its far sensor settles."""
    into = (
        MOVE_GRANTED,
        {
            "id": "r1",
            "train": "t1",
            "transit": "west_throat.from_1",
            "into": "west_1",
            "aspect": "caution",
        },
    )
    rows: Rows = {FACING: faced("w_main.B-to-A", "head")[1]}
    arrival: Messages = [
        into,
        faced("west_1.B-to-A", "head"),
        faced("west_1.A-to-B", "rear"),
    ]
    found = breaches_over(adr_0019_facing_turns_on_a_move, MEET, rows, arrival)
    assert found == ["t1 turned from west_1.B-to-A to west_1.A-to-B with no move"]


def starting(at: str = "west_1", run: str = "B-to-A") -> Payload:
    """A loaded timetable's row recording that t1 starts in `at` facing
    `run`."""
    return {
        "timetable": "evening",
        "phase": "starting",
        "record": False,
        "start": "06:00",
        "repeat": "1d00:00",
        "trains": {"t1": {"at": at, "facing": run}},
        "positioning": [],
        "entries": [],
    }


TO_ITS_START = faced("west_1.B-to-A", "rear")
"""From `FACES`: t1 turned at rest in west_1."""


def test_a_train_in_its_timetable_start_block_is_turned_to_the_recorded_facing() -> (
    None
):
    """The scheduler turns a train that stands in its start block facing the
    other way than the timetable records, with no gesture and no grant
    (#1509). The row is read as a retained value and as a message."""
    retained = FACES | {TIMETABLE: starting()}
    assert (
        breaches_over(adr_0019_facing_turns_on_a_move, MEET, retained, [TO_ITS_START])
        == []
    )
    said: Messages = [(TIMETABLE, starting()), TO_ITS_START]
    assert breaches_over(adr_0019_facing_turns_on_a_move, MEET, FACES, said) == []


@pytest.mark.parametrize(
    ("row", "turn"),
    [
        (starting(run="A-to-B"), TO_ITS_START),
        (starting(at="w_main"), TO_ITS_START),
        (starting(), TURNED),
    ],
    ids=[
        "the row records the other facing",
        "the row names another start block",
        "the leading end did not change",
    ],
)
def test_a_turn_the_recorded_start_does_not_allow_is_reported(
    row: Payload, turn: tuple[str, Payload]
) -> None:
    retained = FACES | {TIMETABLE: row}
    found = breaches_over(adr_0019_facing_turns_on_a_move, MEET, retained, [turn])
    assert found == WITH_NO_MOVE


def stopped_at(at: str = "west_1", run: str = "B-to-A", train: str = "t1") -> Payload:
    """`starting()` with a `stop` that puts `train` in `at` facing `run`."""
    return starting() | {
        "stop": {"at": "0d06:12", "trains": {train: {"at": at, "facing": run}}}
    }


@pytest.mark.parametrize(
    "row",
    [
        stopped_at() | {"phase": "stopped"},
        stopped_at(),
    ],
    ids=["stopped", "starting"],
)
def test_a_train_is_turned_to_the_facing_it_had_at_the_stop(row: Payload) -> None:
    """With `stop` in the row a train's start block is the block and facing
    `stop.trains` gives it (#1672)."""
    retained: Rows = FACES | {TIMETABLE: row | {"trains": {}}}
    found = breaches_over(
        adr_0019_facing_turns_on_a_move, MEET, retained, [TO_ITS_START]
    )
    assert found == []


@pytest.mark.parametrize(
    "row",
    [
        stopped_at(run="A-to-B"),
        stopped_at(at="w_main"),
        stopped_at(train="t2"),
    ],
    ids=[
        "the stop records the other facing",
        "the stop records another block",
        "the stop does not name the train",
    ],
)
def test_with_a_stop_the_row_s_trains_allow_no_turn(row: Payload) -> None:
    """The row's `trains` records the turn, and `stop.trains` does not."""
    retained = FACES | {TIMETABLE: row}
    found = breaches_over(
        adr_0019_facing_turns_on_a_move, MEET, retained, [TO_ITS_START]
    )
    assert found == WITH_NO_MOVE


def positioning(*ids: str, trains: Payload | None = None) -> tuple[str, Payload]:
    """`starting()` listing `ids` in `positioning`, with `trains` as its
    start blocks, none by default."""
    return (TIMETABLE, starting() | {"trains": trains or {}, "positioning": [*ids]})


def submitted(rid: str, train: str = "t1") -> tuple[str, Payload]:
    return (REQUEST_SUBMITTED, {"id": rid, "train": train, "to": ["west_1.A"]})


def rejected(rid: str, reason: str = "unreachable") -> tuple[str, Payload]:
    return (REQUEST_REJECTED, {"id": rid, "reason": reason})


TURNED_BACK = faced("west_1.A-to-B", "head")
"""From `TO_ITS_START`: t1 turned at rest back to how `FACES` has it."""

BACK_WITH_NO_MOVE = ["t1 turned from west_1.B-to-A to west_1.A-to-B with no move"]


def test_an_unreachable_start_request_allows_one_turn_at_rest() -> None:
    """The scheduler turns a train whose request to its start block was
    rejected `unreachable`, and sends it there backwards (#1672). One
    rejection allows one turn."""
    once: Messages = [submitted("r1"), positioning("r1"), rejected("r1"), TO_ITS_START]
    assert breaches_over(adr_0019_facing_turns_on_a_move, MEET, FACES, once) == []
    twice: Messages = [*once, TURNED_BACK]
    found = breaches_over(adr_0019_facing_turns_on_a_move, MEET, FACES, twice)
    assert found == BACK_WITH_NO_MOVE


@pytest.mark.parametrize(
    "heard",
    [
        [submitted("r1"), positioning("r1")],
        [submitted("r1"), positioning("r1"), rejected("r1", "no_fit")],
        [submitted("r1"), positioning("r1"), (REQUEST_CANCELLED, {"id": "r1"})],
        [submitted("r1"), positioning("r2"), rejected("r1")],
        [submitted("r1", "t2"), positioning("r1"), rejected("r1")],
        [submitted("r1"), positioning("r1"), rejected("r1"), submitted("r2")],
    ],
    ids=[
        "no rejection",
        "a rejection for another reason",
        "a cancel",
        "the row does not list the request",
        "the request is another train's",
        "a request submitted since",
    ],
)
def test_a_turn_no_unreachable_start_request_allows_is_reported(
    heard: Messages,
) -> None:
    said: Messages = [*heard, TO_ITS_START]
    found = breaches_over(adr_0019_facing_turns_on_a_move, MEET, FACES, said)
    assert found == WITH_NO_MOVE


@pytest.mark.parametrize(
    ("turn", "line"),
    [
        (TURNED, WITH_NO_MOVE),
        (
            faced("w_main.A-to-B", "rear"),
            ["t1 turned from west_1.A-to-B to w_main.A-to-B with no move"],
        ),
    ],
    ids=["the leading end did not change", "another block"],
)
def test_an_unreachable_start_request_allows_no_other_facing_change(
    turn: tuple[str, Payload], line: list[str]
) -> None:
    said: Messages = [submitted("r1"), positioning("r1"), rejected("r1"), turn]
    found = breaches_over(adr_0019_facing_turns_on_a_move, MEET, FACES, said)
    assert found == line


def test_a_train_backed_into_its_start_block_is_turned_as_the_scheduler_does() -> None:
    """Two rejections, a turn and a third request (#1670). Where the third is
    rejected too, the scheduler turns the train back. Where it completes,
    the turn in the start block is to the facing the row records."""

    def tried(trains: Payload | None = None) -> Messages:
        return [
            submitted("r1"),
            positioning("r1", trains=trains),
            rejected("r1"),
            positioning(trains=trains),
            submitted("r2"),
            positioning("r2", trains=trains),
            rejected("r2"),
            positioning(trains=trains),
            TO_ITS_START,
            submitted("r3"),
            positioning("r3", trains=trains),
        ]

    given_up: Messages = [*tried(), rejected("r3"), positioning(), TURNED_BACK]
    assert breaches_over(adr_0019_facing_turns_on_a_move, MEET, FACES, given_up) == []
    recorded = {"t1": {"at": "west_1", "facing": "A-to-B"}}
    arrived: Messages = [
        *tried(recorded),
        (REQUEST_COMPLETED, {"id": "r3"}),
        positioning(trains=recorded),
        TURNED_BACK,
    ]
    assert breaches_over(adr_0019_facing_turns_on_a_move, MEET, FACES, arrived) == []


def test_a_leading_end_changes_in_a_turn_at_rest() -> None:
    """The facing names the same block and the other run in the same message.
    Whether the turn is allowed is the facing rule's question."""
    turn: Messages = [faced("west_1.B-to-A", "rear")]
    found = breaches_over(
        adr_0019_leading_end_changes_only_with_a_turn, MEET, FACES, turn
    )
    assert found == []


def test_a_leading_end_changed_with_no_turn_and_no_gesture_is_reported() -> None:
    changed: Messages = [faced("west_1.A-to-B", "rear")]
    found = breaches_over(
        adr_0019_leading_end_changes_only_with_a_turn, MEET, FACES, changed
    )
    assert found == [
        (
            "t1's leading end changed from head to rear with no turn at rest and"
            " no leading_end_wanted"
        )
    ]


@pytest.mark.parametrize(
    "heard", [[], [FRONT_AT_OTHER_END]], ids=["no gesture", "a leading_end_wanted"]
)
def test_a_leading_end_never_changes_on_a_move(heard: Messages) -> None:
    """A message that moves the facing to another block and changes the
    leading end is a breach, whatever was heard."""
    moved_on: Messages = [*heard, GRANT, faced("w_main.A-to-B", "rear")]
    found = breaches_over(
        adr_0019_leading_end_changes_only_with_a_turn, MEET, FACES, moved_on
    )
    assert found == [
        (
            "t1's leading end changed from head to rear as its facing moved from"
            " west_1.A-to-B to w_main.A-to-B"
        )
    ]


@pytest.mark.parametrize(
    "rows",
    [
        {},
        {FACING: {"facing": {}, "leading": {}}},
        {FACING: {"facing": {"t1": "west_1.A-to-B"}}},
    ],
    ids=["no facing row", "a row naming no train", "a row with no leading end for it"],
)
def test_a_train_the_facing_row_did_not_name_gains_a_leading_end_unjudged(
    rows: Rows,
) -> None:
    """A train placed from off the layout, or given a facing as its granted
    move is recorded, gains both facts. That is no change of a leading end."""
    gained: Messages = [faced("west_1.A-to-B", "rear")]
    found = breaches_over(
        adr_0019_leading_end_changes_only_with_a_turn, MEET, rows, gained
    )
    assert found == []


def test_a_reading_crossing_a_grant_counts_for_its_move() -> None:
    """The readings on the bus when the grant was made: the dispatcher hears
    them after it, so they are the ones the move ends on (#1154). The exit
    sensor's clear among them releases the block once the head is in
    (#1492)."""
    crossed = [sensor("w_main.A"), sensor("w_main.A", False), GRANT, LEFT]
    assert breaches_over(adr_0077_released_on_the_tail, MEET, PLACED, crossed) == []
    released = (LOCK_RELEASED, ONLY_THE_BLOCK)
    out = [sensor("west_1.B", False), GRANT, sensor("w_main.A"), released]
    assert breaches_over(adr_0077_released_on_the_tail, MEET, PLACED, out) == []
    both = [sensor("west_1.B", False), sensor("w_main.A"), GRANT, released]
    assert breaches_over(adr_0077_released_on_the_tail, MEET, PLACED, both) == []
    short = [sensor("west_1.B", False), GRANT, released]
    assert breaches_over(adr_0077_released_on_the_tail, MEET, PLACED, short)


ONLY_THE_BLOCK: Payload = {"train": "t1", "resources": ["west_1"]}
ONLY_THE_TRANSIT: Payload = {"train": "t1", "resources": ["west_throat.from_1"]}


OUT = [sensor("west_1.B"), sensor("west_1.B", False)]
"""The exit sensor of `GRANT` reading occupied and then clear."""


@pytest.mark.parametrize(
    "readings",
    [
        [*OUT, sensor("w_main.A")],
        [sensor("west_1.B"), sensor("w_main.A"), sensor("west_1.B", False)],
        [*OUT, sensor("west_1.B"), sensor("w_main.A"), sensor("west_1.B", False)],
    ],
    ids=[
        "the head in comes last",
        "the exit sensor's clear comes last",
        "the exit sensor reads occupied again as the head comes in, then clear",
    ],
)
def test_a_block_is_released_once_its_exit_has_cleared_and_the_head_is_in(
    readings: Messages,
) -> None:
    """The order of a move's sensors (#1492): at whichever comes last."""
    released = (LOCK_RELEASED, ONLY_THE_BLOCK)
    assert (
        breaches_over(
            adr_0077_released_on_the_tail, MEET, PLACED, [GRANT, *readings, released]
        )
        == []
    )


@pytest.mark.parametrize(
    "readings",
    [
        OUT,
        [sensor("west_1.B"), sensor("w_main.A")],
        [*OUT, sensor("west_1.B"), sensor("w_main.A")],
        [sensor("west_1.B", False), sensor("w_main.A")],
    ],
    ids=[
        "the head not in: the rule before #1492",
        "the exit sensor still occupied",
        "the exit sensor occupied again as the head comes in",
        "the exit sensor never occupied",
    ],
)
def test_a_block_released_before_that_is_a_breach(readings: Messages) -> None:
    """A dispatcher that releases the block at its exit sensor's clear alone
    releases it under a train whose head is still in it."""
    released = (LOCK_RELEASED, ONLY_THE_BLOCK)
    assert breaches_over(
        adr_0077_released_on_the_tail, MEET, PLACED, [GRANT, *readings, released]
    ) == ["t1 gave up west_1 before west_1.B cleared with its head in w_main"]


def test_a_block_left_by_an_older_move_goes_at_a_later_moves_entry_clear() -> None:
    """The later move's sensors read in the order the train reaches them:
    w_main.B, which it leaves by, then loop_up.A (#1492)."""
    later = [
        GRANT,
        sensor("w_main.A"),
        ONWARD,
        sensor("w_main.B"),
        sensor("loop_up.A"),
    ]
    released = (
        LOCK_RELEASED,
        {"train": "t1", "resources": ["west_1", "west_throat.from_1"]},
    )
    assert (
        breaches_over(
            adr_0077_released_on_the_tail,
            MEET,
            PLACED,
            [*later, sensor("loop_up.A", False), released],
        )
        == []
    )
    assert (
        len(
            breaches_over(
                adr_0077_released_on_the_tail, MEET, PLACED, [*later, released]
            )
        )
        == 2
    )


def test_a_transit_is_not_released_at_a_later_moves_exit_clear() -> None:
    assert breaches_over(
        adr_0077_released_on_the_tail,
        MEET,
        PLACED,
        [
            GRANT,
            sensor("w_main.A"),
            ONWARD,
            sensor("w_main.B"),
            sensor("w_main.B", False),
            (LOCK_RELEASED, ONLY_THE_TRANSIT),
        ],
    )


def test_a_request_completes_at_its_entry_clear_or_its_far_sensor() -> None:
    """The far sensor's reading counts in its order (#1492): once the head is
    in, or with the entry sensor on `state/unknown_sensors`. A reading there
    that came before the head was in completes nothing, and it does not
    count once the head is in under it."""
    completed = (REQUEST_COMPLETED, {"id": "r1"})
    listed = PLACED | {UNKNOWN_SENSORS: {"sensors": [{"sensor": "w_main.A"}]}}
    for rows, end in (
        (PLACED, [sensor("w_main.A"), sensor("w_main.A", False)]),
        (PLACED, [sensor("w_main.A"), sensor("w_main.B")]),
        (listed, [sensor("w_main.B")]),
    ):
        assert (
            breaches_over(
                adr_0077_released_on_the_tail, MEET, rows, [GRANT, *end, completed]
            )
            == []
        )
    for end in (
        [sensor("w_main.A")],
        [sensor("w_main.B")],
        [sensor("w_main.B"), sensor("w_main.A")],
    ):
        assert breaches_over(
            adr_0077_released_on_the_tail, MEET, PLACED, [GRANT, *end, completed]
        ) == ["r1 of t1 completed before w_main.A cleared or w_main.B read occupied"]


def test_a_placement_and_a_withdrawal_are_outside_the_release_rule() -> None:
    wanted = (PLACEMENT_WANTED, {"train": "t1", "block": "up_e"})
    assert (
        breaches_over(
            adr_0077_released_on_the_tail, MEET, PLACED, [GRANT, wanted, LEFT]
        )
        == []
    )
    assert (
        breaches_over(
            adr_0077_released_on_the_tail,
            MEET,
            PLACED,
            [
                GRANT,
                (CANCEL_WANTED, {"id": "r1"}),
                (
                    "tc49/layout/move_withdrawn",
                    {"train": "t1", "transit": "west_throat.from_1", "into": "w_main"},
                ),
                (LOCK_RELEASED, ONLY_THE_TRANSIT),
            ],
        )
        == []
    )


def test_a_reading_between_a_placement_and_its_refusal_counts_for_the_move() -> None:
    """The dispatcher refuses the placement and keeps t1's move, which has
    taken the head coming into w_main. west_1.B clearing then gives west_1
    up."""
    wanted = (PLACEMENT_WANTED, {"train": "t1", "block": "up_e"})
    refused = (
        PLACEMENT_REFUSED,
        {"train": "t1", "block": "up_e", "reason": "not_free"},
    )
    trace = [
        GRANT,
        AT_QUIET,
        sensor("west_1.B"),
        wanted,
        sensor("w_main.A"),
        refused,
        sensor("west_1.B", False),
        (LOCK_RELEASED, ONLY_THE_BLOCK),
    ]

    assert breaches_over(adr_0077_released_on_the_tail, MEET, PLACED, trace) == []


def test_a_move_whose_head_is_in_is_not_taken_back() -> None:
    """The dispatcher drops a `move_withdrawn` once t1's head is in w_main:
    the move goes on and sees t1's tail in, so w_main.A reading occupied
    again disputes w_main (line 4 does not hold)."""
    trace = [
        GRANT,
        AT_QUIET,
        sensor("west_1.B"),
        ASKED_BACK,
        sensor("w_main.A"),
        TAKEN_BACK,
        sensor("west_1.B", False),
        sensor("w_main.A", False),
        LEFT,
        sensor("w_main.A"),
        (DISPUTED, {"blocks": ["w_main"]}),
    ]

    assert (
        breaches_over(adr_0048_disputed_lists_contradictions, MEET, DISPUTES, trace)
        == []
    )


def test_a_reading_after_a_release_in_one_delivery_is_judged_after_it() -> None:
    """west_1.B clearing gives west_1 up, and the dispatcher hears west_1.A
    after that, though its `lock_released` comes after both readings: no
    train occupies west_1 then, so west_1 is disputed."""
    ends = ("west_1.A", "west_1.B", "w_main.A", "w_main.B")
    clears = [sensor(end, False) for end in ends]
    head_in = allocation(
        {"t1": "w_main"},
        locks={"west_1": "t1", "west_throat.from_1": "t1", "w_main": "t1"},
    ) | {"occupied": {"t1": ["west_1", "west_throat.from_1", "w_main"]}}
    after = allocation(
        {"t1": "w_main"}, locks={"west_throat.from_1": "t1", "w_main": "t1"}
    ) | {"occupied": {"t1": ["west_throat.from_1", "w_main"]}}
    trace = [
        *clears,
        AT_QUIET,
        GRANT,
        AT_QUIET,
        sensor("west_1.B"),
        AT_QUIET,
        sensor("w_main.A"),
        (ALLOCATION, head_in),
        AT_QUIET,
        sensor("west_1.B", False),
        sensor("west_1.A"),
        (LOCK_RELEASED, ONLY_THE_BLOCK),
        (DISPUTED, {"blocks": ["west_1"]}),
        (ALLOCATION, after),
        AT_QUIET,
    ]

    assert (
        breaches_over(adr_0048_disputed_lists_contradictions, MEET, DISPUTES, trace)
        == []
    )


def test_moving_is_owed_until_the_end_of_the_move_and_not_past_it() -> None:
    """The far sensor ends the move in its order (#1492): once the head is
    in, or with the entry sensor listed. Its reading alone, the entry sensor
    known, is not the train, and the move is still under way."""
    falls = (MOVING, {"moving": False})
    rows = PLACED | {MOVING: {"moving": True}}
    for end in (
        [sensor("w_main.A"), sensor("w_main.A", False)],
        [sensor("w_main.A"), sensor("w_main.B")],
        [listing("w_main.A"), sensor("w_main.B")],
        [listing("w_main.A", "w_main.B")],
    ):
        assert (
            breaches_over(adr_0062_moving_to_the_tail, MEET, rows, [GRANT, *end, falls])
            == []
        )
    assert breaches_over(
        adr_0062_moving_to_the_tail, MEET, rows, [GRANT, listing("w_main.A"), falls]
    )
    assert breaches_over(
        adr_0062_moving_to_the_tail, MEET, rows, [GRANT, sensor("w_main.B"), falls]
    )


def test_moving_is_owed_for_no_move_of_a_train_listed_overdue() -> None:
    """A train `state/overdue` lists owes no `moving`, whatever its move's
    sensors read (#1191)."""
    falls = (MOVING, {"moving": False})
    rows = PLACED | {MOVING: {"moving": True}}
    late = (OVERDUE, {"trains": [{"train": "t1", "into": "w_main", "reason": "x"}]})

    assert (
        breaches_over(adr_0062_moving_to_the_tail, MEET, rows, [GRANT, late, falls])
        == []
    )
    assert breaches_over(adr_0062_moving_to_the_tail, MEET, rows, [GRANT, falls])


def test_moving_is_owed_for_a_held_move_between_both_sensors_listed() -> None:
    """A train a throttle holds runs on between two unknown sensors (#1187)."""
    falls = (MOVING, {"moving": False})
    rows = PLACED | {MOVING: {"moving": True}}
    held = (TAKEN, {"taken": {"t1": "throttle-1"}})
    listed = listing("w_main.A", "w_main.B")

    assert breaches_over(
        adr_0062_moving_to_the_tail, MEET, rows, [GRANT, held, listed, falls]
    )
    assert (
        breaches_over(adr_0062_moving_to_the_tail, MEET, rows, [GRANT, listed, falls])
        == []
    )


def test_the_entry_sensor_owes_no_stop() -> None:
    """A train stops at its far sensor, so one running past its entry sensor
    breaks nothing, even with its block's own event out (#1169)."""
    run = [*STARTED, read("dn_e"), sensor("dn_e.A"), sensor("dn_e.A", False)]

    assert breaches_over(adr_0081_arrival_stops_the_train, BENCH, STANDING, run) == []


def _carried_into_loop_up() -> Record:
    """A record of `single` driven out of west_1 into w_main and on into
    loop_up, its head short of w_main.B."""
    rows: Rows = {
        ALLOCATION: allocation({"single": "west_1"}),
        FACING: {"facing": {"single": "west_1.A-to-B"}, "leading": {"single": "head"}},
    }
    record = Record(RAILROADS[MEET], rows, STOCK[BENCH])
    onward: Messages = [
        (
            MOVE,
            {
                "train": "single",
                "connection": "west_throat",
                "transit": "from_1",
                "into": "w_main",
                "last": False,
            },
        ),
        wrote("3", 0.3),
        (
            FACING,
            {"facing": {"single": "w_main.A-to-B"}, "leading": {"single": "head"}},
        ),
        (
            MOVE,
            {
                "train": "single",
                "connection": "west_switch",
                "transit": "to_up",
                "into": "loop_up",
                "last": True,
            },
        ),
        wrote("3", 0.3),
    ]
    for topic, payload in onward:
        record.observe(topic, payload)
    return record


def test_a_further_move_owes_nothing_for_the_block_it_passed() -> None:
    """A further move replaces what was started, so the far sensor it passes
    owes no stop; the block it now enters does (#1169)."""
    record = _carried_into_loop_up()
    record.observe(*sensor("w_main.B"))

    assert record.arrived == {}
    record.observe(*sensor("loop_up.A"))
    record.observe(*sensor("loop_up.B"))
    assert record.arrived == {"3": "single"}


def test_the_entry_sensor_with_the_head_short_of_the_exit_is_not_the_train() -> None:
    """Nor is the far sensor after it: the head is not in (#1492). Once the
    exit sensor reports, the head may come in."""
    record = _carried_into_loop_up()
    for end in ("loop_up.A", "loop_up.B"):
        record.observe(*sensor(end))
    assert record.arrived == {}

    record.observe(*reported("w_main.B"))
    for end in ("loop_up.B", "loop_up.A"):
        record.observe(*sensor(end, False))
    for end in ("loop_up.A", "loop_up.B"):
        record.observe(*sensor(end))
    assert record.arrived == {"3": "single"}


def test_the_far_sensor_before_the_head_is_in_is_not_the_arrival() -> None:
    """Nothing is owed for it (#1492). With the entry sensor listed, the far
    sensor's reading is the arrival."""
    early: Messages = [*STARTED, sensor("dn_e.B")]
    assert breaches_over(adr_0081_arrival_stops_the_train, BENCH, STANDING, early) == []
    listed: Messages = [*STARTED, listing("dn_e.A"), sensor("dn_e.B")]
    assert (
        breaches_over(adr_0081_arrival_stops_the_train, BENCH, STANDING, listed) == OWED
    )


def _heard(*messages: tuple[str, Payload]) -> Record:
    """A record of `single` on the bench, having heard these."""
    record = Record(RAILROADS[BENCH], STANDING, STOCK[BENCH])
    for topic, payload in messages:
        record.observe(topic, payload)
    return record


def test_a_move_is_under_way_from_the_grant_to_its_far_sensor() -> None:
    """Rule 11: past the entry sensor and past the tail it is still going.
    The far sensor ends it only once the head is in: before that, its
    reading is not the train (#1492)."""
    assert not _heard().under_way("single")
    assert _heard(TO_DN).under_way("single")
    assert _heard(TO_DN, sensor("dn_e.A")).under_way("single")
    assert _heard(TO_DN, sensor("dn_e.A"), sensor("dn_e.A", False)).under_way("single")
    assert _heard(TO_DN, sensor("dn_e.A", False)).under_way("single")
    assert _heard(TO_DN, sensor("dn_e.B")).under_way("single")
    assert not _heard(TO_DN, sensor("dn_e.A"), sensor("dn_e.B")).under_way("single")


def test_a_move_reading_nothing_at_its_far_sensor_ends_on_its_entry_sensor() -> None:
    """With the far sensor listed the tail clearing is the arrival, whichever
    comes first; with it listed and the tail not in, it goes on."""
    head = sensor("dn_e.A")
    tail = sensor("dn_e.A", False)
    gone = listing("dn_e.B")

    assert _heard(TO_DN, gone, head).under_way("single")
    assert not _heard(TO_DN, gone, head, tail).under_way("single")
    assert not _heard(TO_DN, head, tail, gone).under_way("single")
    assert _heard(TO_DN, gone, tail).under_way("single")
    assert _heard(TO_DN, head, tail, listing("dn_e.A")).under_way("single")


def test_a_move_stops_being_under_way_on_a_placement_or_a_removal() -> None:
    assert not _heard(TO_DN, placed("single", "up_e")).under_way("single")
    assert not _heard(TO_DN, (TRAIN_REMOVED, {"train": "single"})).under_way("single")


BACK: tuple[str, Payload] = (
    MOVE,
    {
        "train": "single",
        "connection": "crossover",
        "transit": "to_dn",
        "into": "up_w",
        "last": True,
    },
)
"""`single` asked back out by the end it came into dn_e at."""


def test_a_move_held_for_reversing_is_not_started_by_a_change_at_the_entry_sensor() -> (
    None
):
    """A speed written with it held is a change to the speed limit at the
    entry sensor, on the move under way: only
    the arrival lets the held move start, from the train's `0` there
    (#1169)."""
    record = _heard(*STARTED, sensor("dn_e.A"), BACK)

    assert record.starts("3") == []
    record.observe(*wrote("3", 0.3))
    assert "single" in record.commanded

    record.observe(*sensor("dn_e.B"))
    record.observe(*wrote("3", 0.0))
    assert [train for train, _commanded in record.starts("3")] == ["single"]


def test_a_move_out_through_the_far_end_is_not_held() -> None:
    onward: tuple[str, Payload] = (
        MOVE,
        {
            "train": "single",
            "connection": "crossover",
            "transit": "straight",
            "into": "up_e",
            "last": True,
        },
    )
    at_rest = _heard(*STARTED, wrote("3", 0.0), onward)
    assert [train for train, _ in at_rest.starts("3")] == ["single"]


def test_reported_points_are_checked_until_the_tail_is_in() -> None:
    """Its entry sensor occupied then clear, and the train is past the points
    whatever the block behind says (ADR-0097, #1169)."""
    aligned: tuple[str, Payload] = (
        ALIGN,
        {
            "connection": "crossover",
            "transit": "to_dn",
            "points": [{"addr": "12", "position": "thrown", "reported": True}],
        },
    )
    at_point: tuple[str, Payload] = (
        "tc49/layout/state/device/point/12",
        {"addr": "12", "position": "thrown"},
    )
    run = [TO_DN, aligned, at_point, moved(), wrote("3", 0.3)]
    assert _heard(*run, sensor("dn_e.A")).started["single"].reported == (
        ("12", "thrown"),
    )
    assert (
        _heard(*run, sensor("dn_e.A"), sensor("dn_e.A", False))
        .started["single"]
        .reported
        == ()
    )


def test_a_move_a_person_ran_past_its_entry_sensor_has_no_start_left() -> None:
    """Released after its head is in, the train has left its near end, so the
    speed it is given next is no start from there (#1169)."""
    moving = [TO_DN, ALIGNED, (TAKEN, {"taken": {"single": "t-1"}}), moved()]
    record = _heard(*moving, sensor("dn_e.A"))

    assert record.commanded == {}
    assert record.started["single"].far == "dn_e.B"


def test_a_move_held_for_a_reported_point_has_not_begun_at_its_entry_sensor() -> None:
    """A person ran the train in while `layout` holds the move for a point not
    yet reported (ADR-0097, decision 6): released then it is owed a 0, the move
    having not started, until the point says where it lies (#1170)."""
    aligned: tuple[str, Payload] = (
        ALIGN,
        {
            "connection": "crossover",
            "transit": "to_dn",
            "points": [{"addr": "12", "position": "thrown", "reported": True}],
        },
    )
    moving = [TO_DN, aligned, (TAKEN, {"taken": {"single": "t-1"}}), moved()]
    record = _heard(*moving, sensor("dn_e.A"))

    assert record.started == {}
    assert record.waits("single")
    assert record.under_way("single")


THROTTLED: Rows = RUNNING | {TAKEN: {"taken": {"single": "t-1"}}}
"""`single` running under a person's throttle."""


def test_a_person_running_past_the_entry_sensor_begins_the_move_at_the_report() -> None:
    """Head in first and the point after: nothing else begins the move, a
    throttle-held train getting no speed from `layout`, which still writes the
    `0.0` at the far sensor (#1179)."""
    run = [TO_DN, REPORTED, moved(), sensor("dn_e.A"), lies("12", "thrown")]
    far = sensor("dn_e.B")

    assert breaches_over(
        adr_0081_arrival_stops_the_train, BENCH, THROTTLED, [*run, far]
    )
    assert (
        breaches_over(
            adr_0081_arrival_stops_the_train,
            BENCH,
            THROTTLED,
            [*run, far, wrote("3", 0.0)],
        )
        == []
    )


def test_the_point_reporting_first_begins_the_move_at_the_entry_sensor() -> None:
    run = [TO_DN, REPORTED, moved(), lies("12", "thrown"), sensor("dn_e.A")]
    far = sensor("dn_e.B")

    assert breaches_over(
        adr_0081_arrival_stops_the_train, BENCH, THROTTLED, [*run, far]
    )
    assert (
        breaches_over(
            adr_0081_arrival_stops_the_train,
            BENCH,
            THROTTLED,
            [*run, far, wrote("3", 0.0)],
        )
        == []
    )


def test_a_report_begins_nothing_for_a_train_no_throttle_holds() -> None:
    """This app drives it, so its speed write is what begins the move."""
    record = _heard(TO_DN, REPORTED, moved(), sensor("dn_e.A"), lies("12", "thrown"))

    assert record.started == {}
    assert "single" in record.commanded


def test_a_report_begins_no_move_held_for_reversing() -> None:
    """The move under way goes on owing its stop at its own far sensor."""
    record = Record(RAILROADS[BENCH], THROTTLED, STOCK[BENCH])
    for topic, payload in [
        TO_DN,
        ALIGNED,
        moved(),
        sensor("dn_e.A"),
        REPORTED,
        BACK,
        sensor("up_w.B"),
        lies("12", "thrown"),
    ]:
        record.observe(topic, payload)

    assert record.started["single"].far == "dn_e.B"
    assert "single" in record.commanded


def test_a_report_of_another_position_begins_nothing() -> None:
    """The move still waits for the position its `align` asked."""
    record = Record(RAILROADS[BENCH], THROTTLED, STOCK[BENCH])
    for topic, payload in [
        TO_DN,
        REPORTED,
        moved(),
        sensor("dn_e.A"),
        lies("12", "closed"),
    ]:
        record.observe(topic, payload)

    assert record.started == {}
    assert record.waits("single")


def test_a_report_begins_nothing_before_the_head_is_in() -> None:
    record = Record(RAILROADS[BENCH], THROTTLED, STOCK[BENCH])
    for topic, payload in [TO_DN, REPORTED, moved(), lies("12", "thrown")]:
        record.observe(topic, payload)

    assert record.started == {}
    assert "single" in record.commanded


def test_a_write_of_the_position_a_point_has_starts_no_gap() -> None:
    """12 is written thrown again a moment before up_w.B leaves `stop`. It
    moves nothing, so the gap runs from its first write (#1427)."""
    again = [thrown("12", 1.0), thrown("13", 1.0), thrown("12", 1.9), proceed(2.0)]
    moved = [thrown("12", 1.0), thrown("13", 1.0), thrown("12", 1.9, "closed")]

    assert breaches_over(adr_0093_points_had_their_gap, BENCH, GAPPED, again) == []
    assert breaches_over(
        adr_0093_points_had_their_gap,
        BENCH,
        GAPPED,
        [*moved, thrown("12", 1.95), proceed(2.0)],
    )


def test_every_history_invariant_has_its_cases() -> None:
    assert [invariant.breaches for invariant in HISTORY_INVARIANTS] == [
        case[0] for case in HISTORY_CASES
    ]


def test_each_history_function_is_named_for_its_adr() -> None:
    for invariant in HISTORY_INVARIANTS:
        assert invariant.breaches.__name__.startswith(f"adr_{invariant.adr}_")


def test_an_unreadable_message_breaks_no_history_reader() -> None:
    junk: list[Payload] = [
        {"trains": 7, "locks": "x", "requests": [None, {"route": 3}]},
        {"id": 3, "train": None, "resources": "x", "block": 4, "route": 5},
    ]
    topics = {topic for invariant in HISTORY_INVARIANTS for topic in invariant.reads}
    for invariant in HISTORY_INVARIANTS:
        for payload in junk:
            for layout_id in (MEET, BENCH):
                breaches_over(
                    invariant.breaches,
                    layout_id,
                    {topic: payload for topic in topics if "/state/" in topic},
                    [(topic, payload) for topic in sorted(topics)],
                )


def test_which_history_invariants_are_cross_app() -> None:
    by_name = {
        invariant.breaches.__name__: invariant for invariant in HISTORY_INVARIANTS
    }
    assert not cross_app(by_name["adr_0002_route_is_fixed"])
    assert not cross_app(by_name["adr_0080_placed_into_a_free_block"])
    assert cross_app(by_name["adr_0048_disputed_lists_contradictions"])
    assert cross_app(by_name["adr_0019_facing_turns_on_a_move"])
    assert not cross_app(by_name["adr_0019_leading_end_changes_only_with_a_turn"])
    assert not cross_app(by_name["adr_0084_sign_changes_through_zero"])
    assert not cross_app(by_name["adr_0078_cut_leaves_the_railroad_at_rest"])
    assert cross_app(by_name["adr_0069_removed_is_stopped"])
    assert cross_app(by_name["adr_0093_points_had_their_gap"])


def test_the_release_invariant_reads_state_overdue() -> None:
    """It leaves out a train `state/overdue` lists, so it names the topic
    among its reads; `layout` writes it, so the classification is unchanged
    (#1197)."""
    by_name = {
        invariant.breaches.__name__: invariant for invariant in HISTORY_INVARIANTS
    }
    release = by_name["adr_0081_release_in_automatic"]
    assert OVERDUE in release.reads
    assert cross_app(release)


def test_the_release_invariant_reads_the_sensor_report() -> None:
    """It leaves out a train standing since its far sensor's first `occupied`
    report, so it names `tc49/layout/sensor` among its reads (#1458)."""
    by_name = {
        invariant.breaches.__name__: invariant for invariant in HISTORY_INVARIANTS
    }
    release = by_name["adr_0081_release_in_automatic"]
    assert "tc49/layout/sensor" in release.reads
    assert cross_app(release)


def test_the_sign_and_arrival_invariants_read_the_sensor_report() -> None:
    """A move back out is acted on at once for a train standing since its far
    sensor's first `occupied` report, so the rules that read which move a
    speed starts name `tc49/layout/sensor` among their reads."""
    by_name = {
        invariant.breaches.__name__: invariant for invariant in HISTORY_INVARIANTS
    }
    for name in ("adr_0052_sign_composed", "adr_0081_arrival_stops_the_train"):
        assert "tc49/layout/sensor" in by_name[name].reads


def test_the_moving_invariants_read_state_taken() -> None:
    """Both count a train `state/taken` names as moving between two unknown
    sensors, so each names the topic among its reads and in its rule; the
    classification is unchanged (#1201)."""
    by_name = {
        invariant.breaches.__name__: invariant
        for invariant in (*INVARIANTS, *HISTORY_INVARIANTS)
    }
    for name in ("adr_0062_moving_while_crossing", "adr_0062_moving_to_the_tail"):
        invariant = by_name[name]
        assert TAKEN in invariant.reads
        assert "`state/taken`" in invariant.states
        assert cross_app(invariant)


def test_a_retained_railroad_handed_again_is_no_start() -> None:
    """A late subscriber on `#` is handed `state/railroad` and then
    `state/power` as they stand, which is not `layout` coming up."""
    rows: Rows = {
        RAILROAD: {"name": "bench", "built": True},
        POWER: {"power": "on"},
        traction("3"): {"addr": "3", "speed": 0.3},
    }
    replayed: Messages = [
        (RAILROAD, {"name": "bench", "built": True}),
        (POWER, {"power": "on"}),
    ]
    for breaches in (adr_0074_comes_up_off, adr_0054_traction_zeroed_at_start):
        assert breaches_over(breaches, BENCH, rows, [*replayed, moved()]) == []


WITHDRAWN: Messages = [
    TO_DN,
    (CANCEL_WANTED, {"id": "r1"}),
    (
        "tc49/layout/move_withdrawn",
        {"train": "single", "transit": "crossover.to_dn", "into": "dn_e"},
    ),
]
"""`single`'s move granted, cancelled, and taken back before its `move`
came (#1080)."""


def test_a_move_withdrawn_before_it_came_is_dropped_when_it_does() -> None:
    """`layout` drops the late `move`, so it starts nothing: a later write to
    the train's address is no move's, and no sign is checked against it."""
    late: Messages = [*WITHDRAWN, ALIGNED, moved(), wrote("3", -0.3)]

    assert breaches_over(adr_0052_sign_composed, BENCH, STANDING, late) == []


def test_a_placement_clears_a_withdrawal_waiting_for_its_move() -> None:
    record = Record(RAILROADS[BENCH], STANDING, STOCK[BENCH])
    for topic, payload in [*WITHDRAWN, placed("single", "up_w"), moved()]:
        record.observe(topic, payload)

    assert list(record.commanded) == ["single"]


INTO_W_MAIN: Payload = {
    "train": "t1",
    "transit": "west_throat.from_1",
    "into": "w_main",
}
ASKED_BACK: tuple[str, Payload] = (WITHDRAW_WANTED, INTO_W_MAIN)
TAKEN_BACK: tuple[str, Payload] = ("tc49/layout/move_withdrawn", INTO_W_MAIN)
"""The dispatcher's ask for the move `GRANT` grants, and `layout`'s answer."""


def test_a_move_the_dispatcher_asked_back_ends_at_its_move_withdrawn() -> None:
    """The request is not cancelled: the move was asked back for an
    unexplained reading ahead of the train (#1499). Its train is no longer
    crossing, so the move is granted again, and `moving` reads false while
    the train waits."""
    falls = (MOVING, {"moving": False})
    rows = PLACED | {MOVING: {"moving": True}}

    assert (
        breaches_over(
            adr_0047_no_grant_while_crossing,
            MEET,
            PLACED,
            [GRANT, ASKED_BACK, TAKEN_BACK, GRANT],
        )
        == []
    )
    assert (
        breaches_over(
            adr_0062_moving_to_the_tail,
            MEET,
            rows,
            [GRANT, ASKED_BACK, TAKEN_BACK, falls],
        )
        == []
    )


def test_a_move_withdrawn_that_nobody_asked_for_leaves_the_move_standing() -> None:
    """The dispatcher drops such an answer, and so does the record: with no
    ask, and with an ask that names another block."""
    falls = (MOVING, {"moving": False})
    rows = PLACED | {MOVING: {"moving": True}}
    elsewhere = (WITHDRAW_WANTED, INTO_W_MAIN | {"into": "west_1"})

    for asked in ([], [elsewhere]):
        assert breaches_over(
            adr_0047_no_grant_while_crossing,
            MEET,
            PLACED,
            [GRANT, *asked, TAKEN_BACK, GRANT],
        )
        assert breaches_over(
            adr_0062_moving_to_the_tail,
            MEET,
            rows,
            [GRANT, *asked, TAKEN_BACK, falls],
        )


def test_the_invariants_a_move_taken_back_changes_read_both_topics() -> None:
    """Each reads what the record keeps of a train's moves, which a
    `withdraw_wanted` and the `move_withdrawn` that answers it change."""
    by_name = {
        invariant.breaches.__name__: invariant for invariant in HISTORY_INVARIANTS
    }
    for name in (
        "adr_0047_no_grant_while_crossing",
        "adr_0048_disputed_lists_contradictions",
        "adr_0062_moving_to_the_tail",
        "adr_0077_released_on_the_tail",
        "adr_0079_manual_untaken_stands",
    ):
        assert WITHDRAW_WANTED in by_name[name].reads, name
        assert "tc49/layout/move_withdrawn" in by_name[name].reads, name


def on_the_meet(driving: str) -> Rows:
    """`single`, one locomotive at address 3, standing in west_1 of the meet
    railroad, nose to west_1.B."""
    return {
        ALLOCATION: allocation({"single": "west_1"}, locks={"west_1": "single"}),
        FACING: {"facing": {"single": "west_1.A-to-B"}, "leading": {"single": "head"}},
        POWER: {"power": "on"},
        DRIVING: {"driving": driving},
        TAKEN: {"taken": {}},
    }


def single_on_the_meet(
    breaches: Breaches, driving: str, messages: Messages
) -> list[str]:
    """`breaches_over` for `single` on the meet railroad."""
    record = Record(RAILROADS[MEET], on_the_meet(driving), STOCK[BENCH])
    found: list[str] = []
    for topic, payload in [*messages, (QUIET, {})]:
        seen = View(record.rows, record.layout, record.roster, record.without_sensors)
        found += breaches(record, seen, topic, payload)
        record.observe(topic, payload)
    return found


def granted_single(transit: str, into: str) -> tuple[str, Payload]:
    return (
        MOVE_GRANTED,
        {
            "id": "r1",
            "train": "single",
            "transit": transit,
            "into": into,
            "aspect": "caution",
        },
    )


def single_moved(transit: str, into: str) -> list[tuple[str, Payload]]:
    """The `align` and `move` of a grant to `single`."""
    connection, _, name = transit.partition(".")
    return [
        (ALIGN, {"connection": connection, "transit": name, "points": []}),
        (
            MOVE,
            {
                "train": "single",
                "connection": connection,
                "transit": name,
                "into": into,
                "last": True,
            },
        ),
    ]


ON_INTO_LOOP_UP: Payload = {
    "train": "single",
    "transit": "west_switch.to_up",
    "into": "loop_up",
}
TAKEN_BACK_RUNNING: Messages = [
    granted_single("west_throat.from_1", "w_main"),
    *single_moved("west_throat.from_1", "w_main"),
    wrote("3", 0.3),
    sensor("w_main.A"),
    granted_single("west_switch.to_up", "loop_up"),
    *single_moved("west_switch.to_up", "loop_up"),
    (WITHDRAW_WANTED, ON_INTO_LOOP_UP),
    ("tc49/layout/move_withdrawn", ON_INTO_LOOP_UP),
    reported("w_main.B"),
    sensor("w_main.B"),
]
"""`single` run into w_main and carried on into loop_up, its move on taken
back while it runs short of w_main.B, and then at w_main.B (#1495)."""


def test_a_train_whose_move_was_taken_back_owes_its_stop_at_its_far_sensor() -> None:
    """Still running at 0.3 at w_main.B, as with no take-back."""
    assert single_on_the_meet(
        adr_0081_arrival_stops_the_train, "automatic", TAKEN_BACK_RUNNING
    ) == ["single reached its far sensor and ['3'] were never written 0"]
    assert (
        single_on_the_meet(
            adr_0081_arrival_stops_the_train,
            "automatic",
            [*TAKEN_BACK_RUNNING, wrote("3", 0.0)],
        )
        == []
    )


def test_a_released_train_carried_on_towards_an_occupied_far_sensor_runs_on() -> None:
    """`single` is released running in w_main. Its move on into loop_up comes
    while loop_up.B reports `occupied` and that level has not stood: `layout`
    carries the train on, and a `0.0` then is a train stopped mid-move, as is
    one with no move on (#1658, #1687)."""
    released: Messages = [
        granted_single("west_throat.from_1", "w_main"),
        *single_moved("west_throat.from_1", "w_main"),
        wrote("3", 0.3),
        TAKES,
        LET_GO,
        sensor("w_main.A"),
    ]
    carried_on: Messages = [
        *released,
        reported("loop_up.B"),
        granted_single("west_switch.to_up", "loop_up"),
        *single_moved("west_switch.to_up", "loop_up"),
        wrote("3", 0.0),
    ]
    stopped: Messages = [*released, wrote("3", 0.0)]

    for messages in (carried_on, stopped):
        assert single_on_the_meet(
            adr_0081_release_in_automatic, "automatic", messages
        ) == ["single released mid-move and stopped"]


def test_the_move_taken_back_and_granted_again_carries_the_train_on() -> None:
    """The `move` of the second grant is the one `layout` drives: `single`
    runs on through w_main.B into loop_up and owes no stop at w_main.B."""
    again = [
        *TAKEN_BACK_RUNNING[:-2],
        granted_single("west_switch.to_up", "loop_up"),
        *single_moved("west_switch.to_up", "loop_up"),
        *TAKEN_BACK_RUNNING[-2:],
    ]

    assert (
        single_on_the_meet(adr_0081_arrival_stops_the_train, "automatic", again) == []
    )


def test_a_train_whose_move_was_taken_back_stands_in_manual_at_its_far_sensor() -> None:
    assert single_on_the_meet(
        adr_0079_manual_untaken_stands, "manual", TAKEN_BACK_RUNNING
    ) == ["single stands in manual with no throttle at {'3': 0.3}"]


NONE_DISPUTED: Payload = {"blocks": []}
DISPUTES: Rows = {DISPUTED: NONE_DISPUTED} | PLACED
AT_QUIET: tuple[str, Payload] = (QUIET, {})
"""Nothing left to deliver: a reading heard after it did not cross a grant
heard before it."""
RUN_IN: Messages = [
    GRANT,
    sensor("w_main.A"),
    sensor("w_main.A", False),
    LEFT,
    AT_QUIET,
]
"""From `DISPUTES`: t1 run from west_1 into w_main on its move, by w_main.A
with w_main.B the far sensor, its tail seen in and what it left released."""


def test_a_row_with_a_trains_key_is_a_breach_of_disputed() -> None:
    """The row is blocks only (#1164), whatever else it gets right."""
    assert breaches_over(
        adr_0048_disputed_lists_contradictions,
        MEET,
        DISPUTES,
        [(DISPUTED, {"trains": [], "blocks": []})],
    ) == ["disputed cannot be read"]


def test_a_block_held_ahead_is_named_and_missing_it_is_a_breach() -> None:
    """A lock explains nothing, so a reading on a block held ahead is on the
    row, and a row without it is breached (#1164)."""
    rows = started(AHEAD_TWO) | {DISPUTED: NONE_DISPUTED}
    stray = read("loop_up")

    assert breaches_over(adr_0048_disputed_lists_contradictions, MEET, rows, [stray])
    assert (
        breaches_over(
            adr_0048_disputed_lists_contradictions,
            MEET,
            rows,
            [stray, (DISPUTED, {"blocks": ["loop_up"]})],
        )
        == []
    )


@pytest.mark.parametrize(
    ("rows", "messages"),
    [
        pytest.param(
            DISPUTES,
            [read("west_1", False), read("west_1")],
            id="line 5: placed in the block, in the rows",
        ),
        pytest.param(
            {
                DISPUTED: NONE_DISPUTED,
                ALLOCATION: {
                    **allocation({"t1": "west_1"}, locks={"west_1": "t1"}),
                    "occupied": {"t1": ["west_1", "west_throat.from_1"]},
                },
            },
            [read("west_1", False), GRANT, AT_QUIET, read("west_1")],
            id="line 5: placed in the block it occupies behind its move",
        ),
        pytest.param(
            DISPUTES,
            [read("w_main", False), GRANT, AT_QUIET, read("w_main")],
            id="line 1: the entry sensor of a followed move",
        ),
        pytest.param(
            DISPUTES,
            [GRANT, AT_QUIET, sensor("w_main.A"), sensor("w_main.B")],
            id="line 1: the far sensor of a followed move, the head in",
        ),
        pytest.param(
            DISPUTES,
            [listing("w_main.A"), GRANT, AT_QUIET, sensor("w_main.B")],
            id="line 1: the far sensor of a followed move, the entry unknown",
        ),
        pytest.param(
            DISPUTES,
            [*RUN_IN, ONWARD, AT_QUIET, sensor("w_main.B"), sensor("loop_up.A")],
            id="line 1: the entry sensor, the exit sensor read since the head came in",
        ),
        pytest.param(
            DISPUTES,
            [*RUN_IN, listing("w_main.B"), ONWARD, AT_QUIET, sensor("loop_up.A")],
            id="line 1: the entry sensor, the exit sensor unknown",
        ),
        pytest.param(
            {
                DISPUTED: {"blocks": []},
                ALLOCATION: allocation(locks={"w_main": "t1"}),
            },
            [read("w_main", False), read("w_main")],
            id="line 6: residue in the rows",
        ),
        pytest.param(
            {
                DISPUTED: {"blocks": []},
                ALLOCATION: allocation(
                    {"t1": "west_1"}, locks={"west_1": "t1", "w_main": "t1"}
                ),
            },
            [read("w_main", False), (TRAIN_REMOVED, {"train": "t1"}), read("w_main")],
            id="line 6: residue of a removal",
        ),
        pytest.param(
            {
                DISPUTED: {"blocks": []},
                ALLOCATION: allocation(
                    {"t1": "w_main"},
                    {"t1": "west_throat.from_1"},
                    locks={"w_main": "t1"},
                ),
            },
            [read("west_1", False), read("west_1")],
            id="line 6: a restored crossing",
        ),
        pytest.param(
            DISPUTES,
            [*RUN_IN, (TAKEN, {"taken": {"t1": "a-throttle"}}), sensor("w_main.A")],
            id="line 2: a throttle holds the train",
        ),
        pytest.param(
            DISPUTES,
            [
                *RUN_IN,
                sensor("w_main.B"),
                sensor("w_main.B", False),
                sensor("w_main.B"),
            ],
            id="line 3: the far sensor of the move that brought it in",
        ),
        pytest.param(
            DISPUTES,
            [
                GRANT,
                sensor("w_main.A"),
                sensor("w_main.B"),
                ONWARD,
                AT_QUIET,
                sensor("w_main.A", False),
                sensor("w_main.A"),
            ],
            id="line 4: the entry sensor, the tail not seen in",
        ),
        pytest.param(
            DISPUTES,
            [*RUN_IN, placed("t1", "w_main"), sensor("w_main.A")],
            id="line 5: placed where a move brought it",
        ),
        pytest.param(
            DISPUTES,
            [*RUN_IN, listing("w_main.A"), sensor("w_main.A")],
            id="a sensor returning: any train that occupies the block",
        ),
    ],
)
def test_a_block_a_train_explains_is_no_dispute(rows: Rows, messages: Messages) -> None:
    """Each line of the rule for what explains a reading (`Record.explains`,
    #1492), and a sensor returning: an empty row holds, and one listing the
    block is breached. For line 4 the move into w_main is followed no more
    when its entry sensor reads again: it reached its far sensor, and the
    grant onward ended the following of it."""
    block = cast(dict[str, str], messages[-1][1])["addr"].partition(".")[0]
    assert (
        breaches_over(adr_0048_disputed_lists_contradictions, MEET, rows, messages)
        == []
    )
    assert breaches_over(
        adr_0048_disputed_lists_contradictions,
        MEET,
        rows,
        [*messages, (DISPUTED, {"blocks": [block]})],
    )


def test_the_entry_sensor_of_a_train_whose_tail_is_in_is_a_dispute() -> None:
    """No line holds: another train was driven into w_main behind t1 (#1441).
    By the rule before #1492 t1 explained the reading, since it occupies the
    block, and a dispatcher that lists nothing by that rule is breached."""
    behind = [*RUN_IN, sensor("w_main.A")]

    assert breaches_over(
        adr_0048_disputed_lists_contradictions, MEET, DISPUTES, behind
    ) == ["disputed lists [], not ['w_main']"]
    assert (
        breaches_over(
            adr_0048_disputed_lists_contradictions,
            MEET,
            DISPUTES,
            [*behind, (DISPUTED, {"blocks": ["w_main"]})],
        )
        == []
    )


def test_the_exit_sensor_of_a_block_the_train_has_left_is_a_dispute() -> None:
    """Line 1 holds for a move's exit sensor only while its train occupies the
    block it leaves. t1 is a long train: its head is at w_main.B and its tail
    on w_main.A, so its move is still followed, and west_1 is released. A
    dispatcher that lists nothing when west_1.B reads again is breached."""
    left = [
        GRANT,
        AT_QUIET,
        sensor("west_1.B"),
        sensor("w_main.A"),
        (
            ALLOCATION,
            allocation(
                {"t1": "w_main"},
                {"t1": "west_throat.from_1"},
                dict.fromkeys(["west_1", "west_throat.from_1", "w_main"], "t1"),
            ),
        ),
        sensor("west_1.B", False),
        (LOCK_RELEASED, {"train": "t1", "resources": ["west_1"]}),
        sensor("w_main.B"),
        AT_QUIET,
        sensor("west_1.B"),
    ]

    assert breaches_over(
        adr_0048_disputed_lists_contradictions, MEET, DISPUTES, left
    ) == ["disputed lists [], not ['west_1']"]
    assert (
        breaches_over(
            adr_0048_disputed_lists_contradictions,
            MEET,
            DISPUTES,
            [*left, (DISPUTED, {"blocks": ["west_1"]})],
        )
        == []
    )


def test_the_entry_sensor_ahead_of_a_train_short_of_its_exit_is_a_dispute() -> None:
    """Line 1, the order (#1492): t1 came into w_main by its move and was
    granted on into loop_up. w_main.B, which it leaves by, has not read
    since its head came in, so loop_up.A reading occupied is not t1 (#1490).
    By the rule before #1497 the move explained the reading, and a dispatcher
    that lists nothing by that rule is breached. The dispute ends when the
    sensor reads clear, and its next reading, after w_main.B has read, is
    the train."""
    ahead = [
        sensor("loop_up.A", False),
        *RUN_IN,
        ONWARD,
        AT_QUIET,
        sensor("loop_up.A"),
    ]
    named = (DISPUTED, {"blocks": ["loop_up"]})

    assert breaches_over(
        adr_0048_disputed_lists_contradictions, MEET, DISPUTES, ahead
    ) == ["disputed lists [], not ['loop_up']"]
    assert (
        breaches_over(
            adr_0048_disputed_lists_contradictions, MEET, DISPUTES, [*ahead, named]
        )
        == []
    )
    assert (
        breaches_over(
            adr_0048_disputed_lists_contradictions,
            MEET,
            DISPUTES,
            [
                *ahead,
                sensor("loop_up.A", False),
                sensor("w_main.B"),
                sensor("loop_up.A"),
            ],
        )
        == []
    )


def test_the_entry_sensor_ahead_of_a_train_that_came_in_under_a_reading() -> None:
    """Line 1, the order (#1492): w_main.B already read occupied as t1's
    head came into w_main, its first reading, which the move into w_main
    explained. It has read occupied ever since, so t1 reaching it gives no
    new reading and t1 is not known to be short of it: loop_up.A reading
    occupied is the train. An empty row holds, and a dispatcher that lists
    loop_up is breached."""
    under = [
        sensor("loop_up.A", False),
        GRANT,
        AT_QUIET,
        sensor("w_main.B"),
        sensor("w_main.A"),
        sensor("w_main.A", False),
        LEFT,
        ONWARD,
        AT_QUIET,
        sensor("loop_up.A"),
    ]

    assert (
        breaches_over(adr_0048_disputed_lists_contradictions, MEET, DISPUTES, under)
        == []
    )
    assert breaches_over(
        adr_0048_disputed_lists_contradictions,
        MEET,
        DISPUTES,
        [*under, (DISPUTED, {"blocks": ["loop_up"]})],
    ) == ["disputed lists ['loop_up'], not []"]


def test_the_far_sensor_ahead_of_a_train_whose_head_is_not_in_is_a_dispute() -> None:
    """Line 1, the order (#1492): w_main.B reads occupied before t1's head is
    in w_main, with w_main.A known. A dispatcher that lists nothing, by the
    rule before #1497, is breached. The reading stays unexplained when the
    head comes in under it, until the sensor reads clear."""
    ahead = [sensor("w_main.B", False), GRANT, AT_QUIET, sensor("w_main.B")]
    named = (DISPUTED, {"blocks": ["w_main"]})

    assert breaches_over(
        adr_0048_disputed_lists_contradictions, MEET, DISPUTES, ahead
    ) == ["disputed lists [], not ['w_main']"]
    assert (
        breaches_over(
            adr_0048_disputed_lists_contradictions,
            MEET,
            DISPUTES,
            [*ahead, named, sensor("w_main.A")],
        )
        == []
    )
    assert (
        breaches_over(
            adr_0048_disputed_lists_contradictions,
            MEET,
            DISPUTES,
            [*ahead, sensor("w_main.A"), sensor("w_main.B", False)],
        )
        == []
    )


def test_a_reading_out_of_order_heard_before_its_grant_stays_a_dispute() -> None:
    """A reading heard before a grant with no quiet between is one the
    dispatcher took after the grant (#1154), in the order of that move's
    sensors: the far sensor with the head not in is not the train."""
    crossed = [sensor("w_main.B", False), AT_QUIET, sensor("w_main.B"), GRANT]

    assert breaches_over(
        adr_0048_disputed_lists_contradictions, MEET, DISPUTES, crossed
    ) == ["disputed lists [], not ['w_main']"]


@pytest.mark.parametrize(
    "first",
    [
        pytest.param([GRANT, AT_QUIET, sensor("w_main.B")], id="after the grant"),
        pytest.param([sensor("w_main.B"), GRANT], id="crossing the grant"),
    ],
)
def test_a_sensors_first_reading_is_explained_by_the_move_into_its_block(
    first: Messages,
) -> None:
    """The wider rule (#1492): the first reading heard for a sensor is judged
    as one already there at the dispatcher's start, so the move into w_main
    explains w_main.B out of the order of its sensors too. A dispatcher that
    lists the block is breached."""
    assert (
        breaches_over(adr_0048_disputed_lists_contradictions, MEET, DISPUTES, first)
        == []
    )
    assert breaches_over(
        adr_0048_disputed_lists_contradictions,
        MEET,
        DISPUTES,
        [*first, (DISPUTED, {"blocks": ["w_main"]})],
    ) == ["disputed lists ['w_main'], not []"]


BEHIND: Messages = [
    *RUN_IN,
    sensor("w_main.A"),
    (DISPUTED, {"blocks": ["w_main"]}),
]
"""`RUN_IN`, then the entry sensor behind t1 reading occupied, and the row
that lists its block."""


def test_a_dispute_ends_when_the_sensor_reads_clear() -> None:
    clear = [*BEHIND, sensor("w_main.A", False)]

    assert breaches_over(
        adr_0048_disputed_lists_contradictions, MEET, DISPUTES, clear
    ) == ["disputed lists ['w_main'], not []"]
    assert (
        breaches_over(
            adr_0048_disputed_lists_contradictions,
            MEET,
            DISPUTES,
            [*clear, (DISPUTED, NONE_DISPUTED)],
        )
        == []
    )


def test_a_dispute_outlasts_the_removal_of_the_train_in_its_block() -> None:
    """Only the sensor reading `clear`, or a placement in the block, ends it."""
    removed = [*BEHIND, (TRAIN_REMOVED, {"train": "t1"})]

    assert (
        breaches_over(adr_0048_disputed_lists_contradictions, MEET, DISPUTES, removed)
        == []
    )
    assert breaches_over(
        adr_0048_disputed_lists_contradictions,
        MEET,
        DISPUTES,
        [*removed, (DISPUTED, NONE_DISPUTED)],
    ) == ["disputed lists [], not ['w_main']"]


def test_a_dispute_ends_when_a_train_is_placed_in_the_block() -> None:
    """Both sensors of loop_up read occupied with nothing there, and
    e_main.A too. Placing t2 in loop_up ends what loop_up disputes."""
    stray = [
        *(sensor(end, False) for end in ("loop_up.A", "loop_up.B", "e_main.A")),
        *(sensor(end) for end in ("loop_up.A", "loop_up.B", "e_main.A")),
        (DISPUTED, {"blocks": ["e_main", "loop_up"]}),
    ]
    put = [*stray, placed("t2", "loop_up")]

    assert (
        breaches_over(adr_0048_disputed_lists_contradictions, MEET, DISPUTES, stray)
        == []
    )
    assert breaches_over(
        adr_0048_disputed_lists_contradictions, MEET, DISPUTES, put
    ) == ["disputed lists ['e_main', 'loop_up'], not ['e_main']"]


def test_a_reading_a_train_explained_is_a_dispute_once_it_is_placed_away() -> None:
    """west_1.A reads occupied under t1, placed in west_1 (line 5). t1 is
    then placed in w_main and west_1.A still reads occupied: no train
    occupies west_1 and no move enters it, so a dispatcher that lists
    nothing is breached."""
    away = [read("west_1", False), read("west_1"), placed("t1", "w_main")]

    assert breaches_over(
        adr_0048_disputed_lists_contradictions, MEET, DISPUTES, away
    ) == ["disputed lists [], not ['west_1']"]
    assert (
        breaches_over(
            adr_0048_disputed_lists_contradictions,
            MEET,
            DISPUTES,
            [*away, (DISPUTED, {"blocks": ["west_1"]})],
        )
        == []
    )


def test_no_signal_shows_proceed_out_of_a_disputed_block() -> None:
    """t1 stands in w_main holding loop_up ahead, and a train driven in
    behind it disputes w_main (`BEHIND`). The exit of w_main shows `stop`, and
    `caution` there is a breach (#1496). Undisputed, `caution` holds."""
    ahead = {
        ALLOCATION: allocation(
            {"t1": "w_main"},
            locks={"w_main": "t1", "west_switch.to_up": "t1", "loop_up": "t1"},
            requests=[request(route=ROUTE)],
        )
    }
    on = [
        (ALLOCATION, ahead[ALLOCATION]),
        (SET, ROUTE_SET[SET]),
        (POWER, {"power": "on"}),
    ]
    stop = (ASPECTS, {"aspects": {"w_main.B": "stop"}})
    caution = (ASPECTS, {"aspects": {"w_main.B": "caution"}})

    assert (
        breaches_over(
            adr_0093_aspects_along_the_locks, MEET, DISPUTES, [*BEHIND, *on, stop]
        )
        == []
    )
    assert breaches_over(
        adr_0093_aspects_along_the_locks, MEET, DISPUTES, [*BEHIND, *on, caution]
    ) == ["w_main.B shows caution, not stop"]
    assert (
        breaches_over(
            adr_0093_aspects_along_the_locks, MEET, DISPUTES, [*RUN_IN, *on, caution]
        )
        == []
    )


def test_a_reading_heard_before_a_grant_is_one_its_move_explains() -> None:
    """w_main.A reads occupied and the grant into w_main follows with no
    quiet between: the dispatcher made the grant first, so it took the
    reading for the move's head (#1154). With a quiet between, the reading
    came first and stays unexplained."""
    crossed = [read("w_main", False), read("w_main"), GRANT]
    before = [
        read("w_main", False),
        read("w_main"),
        (DISPUTED, {"blocks": ["w_main"]}),
        AT_QUIET,
        GRANT,
    ]

    assert (
        breaches_over(adr_0048_disputed_lists_contradictions, MEET, DISPUTES, crossed)
        == []
    )
    assert (
        breaches_over(adr_0048_disputed_lists_contradictions, MEET, DISPUTES, before)
        == []
    )


def test_a_move_whose_tail_is_in_explains_nothing_before_its_release_is_heard() -> None:
    """The entry sensor reads occupied, clear and occupied again in one
    delivery. The dispatcher follows the move no more from the clear reading,
    though its `lock_released` is heard only after the third."""
    again = [
        GRANT,
        AT_QUIET,
        sensor("w_main.A"),
        sensor("w_main.A", False),
        sensor("w_main.A"),
        LEFT,
    ]

    assert breaches_over(
        adr_0048_disputed_lists_contradictions, MEET, DISPUTES, again
    ) == ["disputed lists [], not ['w_main']"]


def test_the_disputed_invariant_reads_who_holds_a_train_and_the_sensors_listed() -> (
    None
):
    by_name = {
        invariant.breaches.__name__: invariant for invariant in HISTORY_INVARIANTS
    }
    reads = by_name["adr_0048_disputed_lists_contradictions"].reads

    assert {TAKEN, UNKNOWN_SENSORS} <= set(reads)


def test_a_clear_reading_is_no_dispute() -> None:
    """Not on the row at any power value, and a row naming it is breached
    (#1164)."""
    clear = read("west_1", False)
    assert (
        breaches_over(adr_0048_disputed_lists_contradictions, MEET, DISPUTES, [clear])
        == []
    )
    assert breaches_over(
        adr_0048_disputed_lists_contradictions,
        MEET,
        DISPUTES,
        [clear, (DISPUTED, {"blocks": ["west_1"]})],
    )


# -- a railroad run without sensors (#1314) -----------------------------------

WITHOUT: Rows = {SETTINGS: {"short_blocks": False, "without_sensors": True}}
WITH: Rows = {SETTINGS: {"short_blocks": False, "without_sensors": False}}


def test_a_crossing_train_reads_not_moving_without_sensors() -> None:
    """The dispatcher follows no move, so `moving` reads false whatever the
    allocation says is crossing; true is a breach (#1318)."""
    crossing = {
        ALLOCATION: allocation({"t1": "west_1"}, crossing={"t1": "west_throat.from_1"})
    }
    still = crossing | {MOVING: {"moving": False}}
    going = crossing | {MOVING: {"moving": True}}

    assert adr_0062_moving_while_crossing(view(MEET, still | WITHOUT)) == []
    assert adr_0062_moving_while_crossing(view(MEET, still | WITH))
    assert adr_0062_moving_while_crossing(view(MEET, still))
    assert adr_0062_moving_while_crossing(view(MEET, going | WITHOUT))
    assert adr_0062_moving_while_crossing(view(MEET, crossing | WITHOUT)) == []


def test_a_crossing_train_reads_not_moving_after_a_setting_that_does_not_read() -> None:
    """A `without_sensors` that does not read leaves the `true` the record
    holds, and the view carries that value (#1314)."""
    still = {
        ALLOCATION: allocation({"t1": "west_1"}, crossing={"t1": "west_throat.from_1"}),
        MOVING: {"moving": False},
    }
    record = Record(RAILROADS[MEET], still | WITHOUT, STOCK[MEET])
    record.observe(*UNREADABLE)
    seen = View(record.rows, record.layout, record.roster, record.without_sensors)

    assert record.rows[SETTINGS] == UNREADABLE[1]
    assert adr_0062_moving_while_crossing(seen) == []


def test_a_reading_no_train_explains_is_no_dispute_without_sensors() -> None:
    """Readings are ignored, so `disputed` lists nothing whatever the sensors
    read (#1318)."""
    stray = [read("west_1", False), read("loop_up")]
    named = [*stray, (DISPUTED, {"blocks": ["loop_up"]})]
    over = ON | DISPUTES

    assert (
        breaches_over(
            adr_0048_disputed_lists_contradictions, MEET, over | WITHOUT, stray
        )
        == []
    )
    assert breaches_over(
        adr_0048_disputed_lists_contradictions, MEET, over | WITH, stray
    )
    assert breaches_over(adr_0048_disputed_lists_contradictions, MEET, over, stray)
    assert breaches_over(
        adr_0048_disputed_lists_contradictions, MEET, over | WITHOUT, named
    )


def test_the_setting_heard_on_the_bus_ends_the_disputes() -> None:
    stray = [read("west_1", False), read("loop_up")]
    turned = [(SETTINGS, WITHOUT[SETTINGS]), *stray]

    assert (
        breaches_over(adr_0048_disputed_lists_contradictions, MEET, DISPUTES, turned)
        == []
    )


UNREADABLE: tuple[str, Payload] = (SETTINGS, {"without_sensors": "yes"})
"""A `state/settings` whose `without_sensors` does not read."""


@pytest.mark.parametrize(
    ("rows", "change"),
    [
        pytest.param(WITH, WITHOUT, id="turned on"),
        pytest.param(WITHOUT, WITH, id="turned off"),
    ],
)
def test_a_change_of_the_setting_ends_every_move_followed(
    rows: Rows, change: Rows
) -> None:
    """The dispatcher follows no move after it, so none is owed `moving` and
    none is released on its readings (#1318)."""
    turned = (SETTINGS, change[SETTINGS])
    falls = (MOVING, {"moving": False})
    dropped = (LOCK_RELEASED, ONLY_THE_TRANSIT)
    over = PLACED | {MOVING: {"moving": True}} | rows

    for breaches, ended in (
        (adr_0062_moving_to_the_tail, falls),
        (adr_0077_released_on_the_tail, dropped),
    ):
        assert breaches_over(breaches, MEET, over, [GRANT, turned, ended]) == []
        assert breaches_over(breaches, MEET, over, [GRANT, ended])
        assert breaches_over(breaches, MEET, over, [GRANT, UNREADABLE, ended])
        assert breaches_over(
            breaches, MEET, over, [GRANT, (SETTINGS, rows[SETTINGS]), ended]
        )


def test_a_lock_into_a_block_reading_occupied_holds_without_sensors() -> None:
    """A block reading occupied is no obstacle when readings are ignored
    (#1318)."""
    locked: tuple[str, Payload] = (
        LOCK_GRANTED,
        {"train": "t1", "resources": ["west_throat.from_1", "w_main"]},
    )
    heard: Messages = [read("w_main"), (QUIET, {}), locked]

    assert (
        breaches_over(adr_0077_not_into_occupied, MEET, PLACED | WITHOUT, heard) == []
    )
    assert breaches_over(adr_0077_not_into_occupied, MEET, PLACED | WITH, heard)
    assert breaches_over(adr_0077_not_into_occupied, MEET, PLACED, heard)


WHOLE: Rows = {
    ALLOCATION: {
        **allocation(
            {"t1": "west_1"},
            locks=dict.fromkeys(ROUTE, "t1"),
            requests=[request(route=ROUTE)],
        ),
        "occupied": {"t1": ROUTE},
    }
} | ROUTE_SET
"""t1 in west_1 holding the whole of ROUTE, every block and transit of it on
its `occupied` list and set: a run under way on a railroad run without
sensors."""

LIT: Rows = {
    ASPECTS: {
        "aspects": {
            "west_1.B": "clear",
            "w_main.B": "clear",
            "loop_up.B": "clear",
            "e_main.B": "caution",
        }
    }
}
"""The signals along WHOLE: four blocks ahead of west_1, one of e_main."""


def test_no_block_is_out_of_use_in_the_aspects_without_sensors() -> None:
    """A sensor of w_main listed not reporting puts no block out of use when
    readings are ignored (#1318)."""
    listed = {UNKNOWN_SENSORS: {"sensors": [{"sensor": "w_main.A"}]}}
    rows = WHOLE | ON | LIT | listed

    assert (
        breaches_over(adr_0093_aspects_along_the_locks, MEET, rows | WITHOUT, []) == []
    )
    assert breaches_over(adr_0093_aspects_along_the_locks, MEET, rows | WITH, [])
    assert breaches_over(adr_0093_aspects_along_the_locks, MEET, rows, [])


def arrival_rows(chained: dict[str, Any]) -> Rows:
    """t1 in west_1 on WHOLE, r1 under way on ROUTE and `chained` listed
    after it."""
    return {
        ALLOCATION: {
            **WHOLE[ALLOCATION],
            "requests": [request(route=ROUTE), chained],
        }
    }


CHAINED = request("r2", after="r1", dest=["w_main.B"])
"""r2 of t1, chained after r1 and not started."""

COMPLETED: tuple[str, Payload] = (REQUEST_COMPLETED, {"id": "r1"})


def test_a_train_placed_at_its_arrival_keeps_its_chained_request() -> None:
    """ "Arrived" completes r1 and places t1 in the route's last block while r2
    is still listed, with no route; only that placement is excepted (#1318)."""
    rows = arrival_rows(CHAINED)
    arrived = [COMPLETED, placed("t1", "east_1")]

    assert (
        breaches_over(adr_0049_placed_has_no_request, MEET, rows | WITHOUT, arrived)
        == []
    )
    assert breaches_over(
        adr_0049_placed_has_no_request,
        MEET,
        rows | WITHOUT,
        [COMPLETED, placed("t1", "e_main")],
    )
    assert breaches_over(
        adr_0049_placed_has_no_request,
        MEET,
        arrival_rows(CHAINED | {"route": ["east_1", "east_throat.to_1", "e_main"]})
        | WITHOUT,
        arrived,
    )
    assert breaches_over(
        adr_0049_placed_has_no_request,
        MEET,
        rows | WITHOUT,
        [COMPLETED, (ALLOCATION, arrival_rows(CHAINED)[ALLOCATION]), arrived[1]],
    )
    assert breaches_over(
        adr_0049_placed_has_no_request, MEET, rows | WITHOUT, arrived[1:]
    )
    assert breaches_over(adr_0049_placed_has_no_request, MEET, rows | WITH, arrived)
    assert breaches_over(adr_0049_placed_has_no_request, MEET, rows, arrived)


QUIETLY: Rows = {
    MOVING: {"moving": False},
    DISPUTED: NONE_DISPUTED,
    UNKNOWN_SENSORS: {"sensors": [{"sensor": "w_main.A"}, {"sensor": "e_main.B"}]},
}
"""What the dispatcher says of the sensors on a railroad run without them,
whatever `state/unknown_sensors` lists."""


def test_a_run_holding_its_whole_route_breaches_no_invariant() -> None:
    """The picture of a run under way without sensors, `Incremental`'s two
    blocks ahead and the transit with each block included (#1318)."""
    rows = WHOLE | ON | LIT | QUIETLY | WITHOUT

    assert {
        invariant.breaches.__name__: invariant.breaches(view(MEET, rows))
        for invariant in INVARIANTS
    } == {invariant.breaches.__name__: [] for invariant in INVARIANTS}


def test_a_launch_and_its_arrival_breach_no_history_invariant() -> None:
    """r1 is launched over the whole of ROUTE with no move and ended by
    "arrived", r2 chained after it still listed (#1318)."""
    standing: Rows = {
        ALLOCATION: {
            **allocation(
                {"t1": "west_1"},
                locks={"west_1": "t1"},
                requests=[request(), CHAINED],
            ),
            "occupied": {"t1": ["west_1"]},
        },
        ASPECTS: {"aspects": {}},
    }
    rows = standing | ON | QUIETLY | WITHOUT | ROUTE_SET
    launch: Messages = [
        CHOSEN,
        (LOCK_GRANTED, {"train": "t1", "resources": ROUTE[1:]}),
        (ALIGN, {"connection": None, "transit": None, "points": []}),
        *LIT.items(),
        (ALLOCATION, arrival_rows(CHAINED)[ALLOCATION]),
        (QUIET, {}),
    ]
    arrived: Messages = [
        (LOCK_RELEASED, {"train": "t1", "resources": ROUTE[:-1]}),
        COMPLETED,
        placed("t1", "east_1"),
        (ASPECTS, {"aspects": {}}),
        (
            ALLOCATION,
            {
                **allocation(
                    {"t1": "east_1"}, locks={"east_1": "t1"}, requests=[CHAINED]
                ),
                "occupied": {"t1": ["east_1"]},
            },
        ),
    ]

    assert {
        invariant.breaches.__name__: breaches_over(
            invariant.breaches, MEET, rows, [*launch, *arrived]
        )
        for invariant in HISTORY_INVARIANTS
    } == {invariant.breaches.__name__: [] for invariant in HISTORY_INVARIANTS}


def test_the_invariants_a_run_without_sensors_changes_read_the_setting() -> None:
    """Each names `state/settings` among its reads, and so each is checked
    only where every subscriber sees one order (#1318)."""
    by_name = {
        invariant.breaches.__name__: invariant
        for invariant in (*INVARIANTS, *HISTORY_INVARIANTS)
    }
    for name in (
        "adr_0062_moving_while_crossing",
        "adr_0048_disputed_lists_contradictions",
        "adr_0077_not_into_occupied",
        "adr_0093_aspects_along_the_locks",
        "adr_0049_placed_has_no_request",
        "adr_0062_moving_to_the_tail",
        "adr_0077_released_on_the_tail",
    ):
        assert SETTINGS in by_name[name].reads, name
        assert "without sensors" in by_name[name].states, name
        assert cross_app(by_name[name]), name


def test_a_setting_that_does_not_read_leaves_the_one_held() -> None:
    stray = [read("west_1", False), read("loop_up")]

    assert (
        breaches_over(
            adr_0048_disputed_lists_contradictions,
            MEET,
            DISPUTES | WITHOUT,
            [UNREADABLE, *stray],
        )
        == []
    )
