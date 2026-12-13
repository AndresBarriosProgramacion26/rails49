"""The lock table, the questions asked of it and the transitions that change it
(#1315).

The transitions are tested here by building a table by hand, applying one
event and asserting on the table and the effects returned. The railroad is
`crossover-yard/meet`: `t` is sent from `yard_w` to `yard_e` over `dn_w` and
`dn_e`.
"""

import ast
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from typing import Any, cast

import pytest

import tc49.dispatcher.table
from tc49.dispatcher.routing import candidates
from tc49.dispatcher.table import (
    Active,
    ByMove,
    Disputed,
    Following,
    Granted,
    HeadIn,
    Move,
    MoveEnded,
    Opened,
    Placed,
    Released,
    Removed,
    Route,
    RunsEnded,
    Table,
    WithdrawWanted,
    adopting,
    arriving,
    broken,
    cancelling,
    committing,
    committing_whole,
    completing,
    granting,
    not_reporting,
    opening,
    placing,
    reading,
    releasing,
    removing,
    retiring,
    setting_without_sensors,
    withdrawing,
)
from tests.dispatcher.test_exhaustive import RAILROAD
from tests.harness import load
from tests.system.test_app_boundaries import tc49_imports

T1 = "west_ladder.to_dn"
T2 = "crossover.dn_straight"
T3 = "east_ladder.from_dn"


def test_the_table_imports_only_lib() -> None:
    """It holds the rules, and nothing of the dispatcher that does bus work,
    chooses routes, locks or checks safety."""
    source = Path(tc49.dispatcher.table.__file__).read_text()
    assert {
        name
        for name in tc49_imports(ast.parse(source))
        if not name.startswith("tc49.lib")
    } == set()


def test_tables_built_the_same_way_compare_and_hash_equal() -> None:
    """And one with a different lock does not compare equal (#1315)."""
    one, other = granted(), granted()

    assert one is not other
    assert one == other
    assert hash(one) == hash(other)
    assert one != replace(one, locks={**one.locks, "up_e": "t"})


def test_the_layout_is_left_out_of_equality_and_hashing() -> None:
    table, _ = a_route()
    layout, _roster, _ = load("single-track-meet/starvation")
    elsewhere = replace(table, layout=layout)

    assert elsewhere == table
    assert hash(elsewhere) == hash(table)


def test_a_table_is_not_changed_in_place() -> None:
    """Its fields, its maps, its lists and the records in them."""
    table = granted()

    with pytest.raises(FrozenInstanceError):
        cast(Any, table).locks = {}
    with pytest.raises(TypeError):
        cast(Any, table.locks)["up_e"] = "t"
    with pytest.raises(TypeError):
        del cast(Any, table.crossing)["t"]
    with pytest.raises(TypeError):
        cast(Any, table.block_of).update({"t": "dn_w"})
    with pytest.raises(TypeError):
        cast(Any, table.occupied["t"]).append("dn_w")
    with pytest.raises(TypeError):
        cast(Any, table.following["t"]).pop()
    with pytest.raises(AttributeError):
        cast(Any, table.residue).add("up_e")
    with pytest.raises(FrozenInstanceError):
        cast(Any, table.active["t"]).cur_index = 2
    with pytest.raises(FrozenInstanceError):
        cast(Any, table.following["t"][0]).head_in = True
    with pytest.raises(TypeError):
        cast(Any, table.following["t"][0].move.locked).append("up_e")
    assert table == granted()


def a_route() -> tuple[Table, Route]:
    """An empty table and `yard_w` to `yard_e` by the down line."""
    layout, _roster, _ = load("crossover-yard/meet")
    route = candidates(
        layout, "yard_w", "yard_w.B", ("yard_e.A",), 500, 4, frozenset()
    )[0]
    assert route.blocks == ("yard_w", "dn_w", "dn_e", "yard_e")
    assert route.transits == (T1, T2, T3)
    return Table(layout, {}, {}, {}), route


def granted() -> Table:
    """`t` granted its first move, out of `yard_w` by `yard_w.B` over T1 into
    `dn_w` by `dn_w.A`, with `dn_e` and T2 held ahead. Its tail is over
    `yard_w.B`, which reads occupied."""
    table, route = a_route()
    move = Move("yard_w", T1, "dn_w", [T1, "dn_w"], [T2, "dn_e"])
    return replace(
        table,
        locks=dict.fromkeys(["yard_w", T1, "dn_w", T2, "dn_e"], "t"),
        block_of={"t": "yard_w"},
        active={"t": Active("t-1", route, 1, move)},
        crossing={"t": T1},
        occupied={"t": ["yard_w", T1]},
        readings={"yard_w.B": True},
        following={
            "t": [Following(move, "yard_w.B", "dn_w.A", "dn_w.B", exit_read=True)]
        },
    )


def headed() -> Table:
    """`granted`, with `dn_w.A` read occupied: the head is in `dn_w`, which
    the move brought it into, the tail not yet seen out of `yard_w`."""
    table = granted()
    move = table.following["t"][0].move
    return replace(
        table,
        block_of={"t": "dn_w"},
        active={"t": replace(table.active["t"], outstanding=None)},
        crossing={},
        occupied={"t": ["yard_w", T1, "dn_w"]},
        readings={**table.readings, "dn_w.A": True},
        following={
            "t": [
                Following(
                    move, "yard_w.B", "dn_w.A", "dn_w.B", exit_read=True, head_in=True
                )
            ]
        },
        by_move={"t": [ByMove("dn_w.A", "dn_w.B")]},
    )


def test_a_repeated_reading_is_a_no_op() -> None:
    table = granted()
    new, effects = reading(table, "yard_w.B", True)
    assert new is table
    assert effects == []


def test_the_tail_out_releases_the_block_left() -> None:
    """The head is in `dn_w`, and `yard_w.B` reads clear after occupied."""
    new, effects = reading(headed(), "yard_w.B", False)

    assert effects == [Disputed(frozenset()), Released("t", ("yard_w",))]
    assert "yard_w" not in new.locks
    assert new.occupied["t"] == [T1, "dn_w"]
    assert new.block_of["t"] == "dn_w"


def test_the_head_in_records_the_train_in_the_entered_block() -> None:
    new, effects = reading(granted(), "dn_w.A", True)

    assert effects == [Disputed(frozenset()), HeadIn("t", "dn_w")]
    assert new.block_of["t"] == "dn_w"
    assert new.occupied["t"] == ["yard_w", T1, "dn_w"]
    assert new.active["t"].outstanding is None
    assert new.crossing == {}
    assert new.following["t"][0].head_in


def test_the_whole_train_in_releases_the_transit_and_what_is_behind_it() -> None:
    """The newest move has ended with it."""
    new, effects = reading(headed(), "dn_w.A", False)

    assert effects == [
        Disputed(frozenset()),
        Released("t", ("yard_w", T1)),
        MoveEnded("t"),
    ]
    assert new.occupied["t"] == ["dn_w"]
    assert set(new.locks) == {"dn_w", T2, "dn_e"}
    assert new.following["t"] == []


def test_the_whole_train_in_keeps_a_block_ahead_whose_transit_is_locked() -> None:
    """`t` still occupies `dn_e`, behind `yard_w` on its list, from an earlier
    run, and has since been granted back into it over T2. The older move's
    tail in releases `yard_w` and T1 and not `dn_e` (#1230). The newest move
    has not ended."""
    table = headed()
    second = Move("dn_w", T2, "dn_e", [T2, "dn_e"], [])
    table = replace(
        table,
        active={"t": replace(table.active["t"], cur_index=2, outstanding=second)},
        crossing={"t": T2},
        occupied={"t": ["dn_e", "yard_w", T1, "dn_w", T2]},
        following={
            "t": [
                *table.following["t"],
                Following(second, "dn_w.B", "dn_e.A", "dn_e.B"),
            ]
        },
    )

    new, effects = reading(table, "dn_w.A", False)

    assert effects == [Disputed(frozenset()), Released("t", ("yard_w", T1))]
    assert new.occupied["t"] == ["dn_e", "dn_w", T2]
    assert new.locks["dn_e"] == "t"
    assert [each.move for each in new.following["t"]] == [second]


def test_the_far_sensor_reading_occupied_ends_the_newest_move() -> None:
    new, effects = reading(headed(), "dn_w.B", True)

    assert effects == [Disputed(frozenset()), MoveEnded("t")]
    assert new.following["t"][0].at_far
    assert new.occupied["t"] == ["yard_w", T1, "dn_w"]


def test_the_far_sensor_says_the_head_is_in_where_the_entry_is_unknown() -> None:
    """The order of a move's sensors (#1492): the far sensor's reading alone
    brings the head in only where the entry sensor is on `unknown_sensors`.
    It is then the far sensor's reading since the head came in too."""
    table = replace(granted(), unknown_sensors=frozenset({"dn_w.A"}))

    new, effects = reading(table, "dn_w.B", True)

    assert effects == [Disputed(frozenset()), HeadIn("t", "dn_w"), MoveEnded("t")]
    assert new.block_of["t"] == "dn_w"
    assert new.by_move == {"t": [ByMove("dn_w.A", "dn_w.B", far_read=True)]}


def test_a_reading_ends_the_newer_of_two_equal_moves() -> None:
    """`t` has two equal moves on its list, each with its head at `dn_w.B`,
    which has read clear since. The sensor reading occupied again changes
    neither record, and ends the newer one, once."""
    table = headed()
    move = table.following["t"][0].move
    older, newer = (
        Following(
            move,
            "yard_w.B",
            "dn_w.A",
            "dn_w.B",
            exit_read=True,
            head_in=True,
            at_far=True,
        )
        for _ in range(2)
    )
    table = replace(
        table,
        readings={**table.readings, "dn_w.B": False},
        following={"t": [older, newer]},
    )

    new, effects = reading(table, "dn_w.B", True)

    assert effects == [Disputed(frozenset()), MoveEnded("t")]
    assert new.following["t"] == [older, newer]


def test_a_clear_reading_no_move_expects_changes_nothing() -> None:
    """A person backing a train at a platform: only the reading is recorded."""
    table = granted()
    new, effects = reading(table, "up_e.A", False)

    assert effects == [Disputed(frozenset())]
    assert new.readings == {**table.readings, "up_e.A": False}
    assert repr(replace(new, readings=table.readings)) == repr(table)


def test_an_occupied_reading_no_train_explains_is_disputed() -> None:
    _, effects = reading(granted(), "up_e.A", True)
    assert effects == [Disputed(frozenset({"up_e"}))]


# -- the order of a move's sensors (#1492, #1497) ------------------------------


def running_on(far_read: bool = False) -> Table:
    """`t` in `dn_w`, which a move brought it into by `dn_w.A`, its tail seen
    in, and granted its move on: out by `dn_w.B` over T2 into `dn_e` by
    `dn_e.A`, with `dn_e.B` the far sensor. `dn_w.B` has read `occupied`
    since the head came into `dn_w` or, by default, has not: the head is then
    known to be short of it. The four sensors last read `clear`."""
    table, route = a_route()
    move = Move("dn_w", T2, "dn_e", [T2, "dn_e"], [])
    return replace(
        table,
        locks=dict.fromkeys(["dn_w", T2, "dn_e"], "t"),
        block_of={"t": "dn_w"},
        active={"t": Active("t-1", route, 2, move)},
        crossing={"t": T2},
        occupied={"t": ["dn_w", T2]},
        readings=dict.fromkeys(["dn_w.A", "dn_w.B", "dn_e.A", "dn_e.B"], False),
        following={"t": [Following(move, "dn_w.B", "dn_e.A", "dn_e.B")]},
        by_move={"t": [ByMove("dn_w.A", "dn_w.B", tail_in=True, far_read=far_read)]},
    )


def read(table: Table, *readings: tuple[str, bool]) -> Table:
    """`table` after each of `readings` in turn."""
    for sensor, occupied in readings:
        table, _ = reading(table, sensor, occupied)
    return table


def test_the_fixture_of_a_train_running_on_breaks_no_rule() -> None:
    assert broken(running_on()) == []


def test_the_entry_sensor_gives_nothing_while_the_head_is_short_of_the_exit() -> None:
    """`dn_w.B`, which `t` leaves by, has not read `occupied` since its head
    came into `dn_w`, so the reading on `dn_e.A` is not `t`: no head in, and
    `dn_e` is disputed (#1490). The move is asked back (#1499)."""
    table = running_on()

    new, effects = reading(table, "dn_e.A", True)

    assert effects == [Disputed(frozenset({"dn_e"})), WithdrawWanted("t", T2, "dn_e")]
    assert new.unexplained == {"dn_e.A"}
    assert new.block_of["t"] == "dn_w"
    assert new.following == table.following
    assert new.active == table.active


def test_that_reading_going_releases_nothing_and_ends_the_dispute() -> None:
    table = read(running_on(), ("dn_e.A", True))

    new, effects = reading(table, "dn_e.A", False)

    assert effects == [Disputed(frozenset())]
    assert new.locks == table.locks
    assert new.following == table.following


def test_the_entry_sensor_counts_once_the_exit_sensor_has_read() -> None:
    """The reading out of order has gone, `dn_w.B` reads `occupied`, and
    `dn_e.A` reading `occupied` again is the head."""
    table = read(running_on(), ("dn_e.A", True), ("dn_e.A", False), ("dn_w.B", True))

    new, effects = reading(table, "dn_e.A", True)

    assert effects == [Disputed(frozenset()), HeadIn("t", "dn_e")]
    assert new.block_of["t"] == "dn_e"


def test_the_entry_sensor_counts_for_a_train_placed_in_its_block() -> None:
    """Nothing is known about where in `yard_w` the placed train stands, so
    it is not known to be short of `yard_w.B`."""
    table = read_clear(granted(), "yard_w.B", "dn_w.A")
    assert table.by_move == {}

    _, effects = reading(table, "dn_w.A", True)

    assert effects == [Disputed(frozenset()), HeadIn("t", "dn_w")]


def test_the_entry_sensor_counts_for_a_train_that_reached_its_far_sensor() -> None:
    """`dn_w.B` has read `occupied` since the head came into `dn_w`, and
    reads `clear` now: a train that stops at its far sensor can stand wholly
    past it."""
    _, effects = reading(running_on(far_read=True), "dn_e.A", True)

    assert effects == [Disputed(frozenset()), HeadIn("t", "dn_e")]


def test_the_entry_sensor_counts_where_the_exit_sensor_is_unknown() -> None:
    table = replace(running_on(), unknown_sensors=frozenset({"dn_w.B"}))

    _, effects = reading(table, "dn_e.A", True)

    assert effects == [Disputed(frozenset()), HeadIn("t", "dn_e")]


def test_a_reading_on_a_trains_far_sensor_is_kept_with_its_block() -> None:
    """Whatever made it: it is the far sensor of the move that brought `t`
    into `dn_w`, read `occupied` since the head came in."""
    new, _ = reading(came_in(tail_in=True), "dn_w.B", True)

    assert new.by_move == {
        "t": [ByMove("dn_w.A", "dn_w.B", tail_in=True, far_read=True)]
    }


def test_the_far_sensor_gives_nothing_before_the_head_is_in() -> None:
    """The entry sensor is known and has not read: no head in, the move has
    not ended, and `dn_e` is disputed."""
    table = running_on(far_read=True)

    new, effects = reading(table, "dn_e.B", True)

    assert effects == [Disputed(frozenset({"dn_e"}))]
    assert new.unexplained == {"dn_e.B"}
    assert new.block_of["t"] == "dn_w"
    assert new.following == table.following


def test_the_head_coming_in_under_that_reading_does_not_end_the_move() -> None:
    """`dn_e.B` still reads `occupied` as the head comes in by `dn_e.A`. Its
    reading stays unexplained until it reads `clear`, and counts for `t`
    once it has read `occupied` again. It is kept with `dn_e` all the same:
    `dn_e.B` has read `occupied` as the head came in, whatever made the
    reading."""
    table = read(running_on(far_read=True), ("dn_e.B", True))

    table, effects = reading(table, "dn_e.A", True)

    assert effects == [Disputed(frozenset({"dn_e"})), HeadIn("t", "dn_e")]
    assert not table.following["t"][0].at_far
    assert table.by_move["t"][-1] == ByMove("dn_e.A", "dn_e.B", far_read=True)

    table, effects = reading(table, "dn_e.B", False)

    assert effects == [Disputed(frozenset())]

    table, effects = reading(table, "dn_e.B", True)

    assert effects == [Disputed(frozenset()), MoveEnded("t")]


def test_the_far_sensor_brings_the_head_in_where_the_entry_is_unknown() -> None:
    table = replace(running_on(far_read=True), unknown_sensors=frozenset({"dn_e.A"}))

    _, effects = reading(table, "dn_e.B", True)

    assert effects == [Disputed(frozenset()), HeadIn("t", "dn_e"), MoveEnded("t")]


def test_the_far_sensor_ahead_of_a_train_short_of_its_exit_asks_the_move_back() -> None:
    """`dn_e.B`, the far sensor of the block `t` is running towards, reads
    `occupied` with the head known to be short of `dn_w.B` (#1499)."""
    new, effects = reading(running_on(), "dn_e.B", True)

    assert effects == [Disputed(frozenset({"dn_e"})), WithdrawWanted("t", T2, "dn_e")]
    assert new.unexplained == {"dn_e.B"}
    assert new.active == running_on().active


def test_each_unexplained_reading_ahead_asks_the_move_back_once() -> None:
    """A repeat of a reading asks nothing, and the block's other sensor
    reading `occupied` asks again."""
    table = read(running_on(), ("dn_e.A", True))

    assert reading(table, "dn_e.A", True) == (table, [])

    _, effects = reading(table, "dn_e.B", True)

    assert effects == [Disputed(frozenset({"dn_e"})), WithdrawWanted("t", T2, "dn_e")]


def test_no_move_is_asked_back_from_a_train_placed_in_its_block() -> None:
    """`t` was placed in `yard_w`, so it is not known to be short of
    `yard_w.B`. `dn_w.B` reading `occupied` before its head is in disputes
    `dn_w` and asks nothing."""
    table = read_clear(granted(), "yard_w.B", "dn_w.A", "dn_w.B")

    _, effects = reading(table, "dn_w.B", True)

    assert effects == [Disputed(frozenset({"dn_w"}))]


def test_no_move_is_asked_back_once_the_exit_sensor_has_read() -> None:
    """`dn_w.B` has read `occupied` since the head came into `dn_w`."""
    _, effects = reading(running_on(far_read=True), "dn_e.B", True)

    assert effects == [Disputed(frozenset({"dn_e"}))]


def test_no_move_is_asked_back_where_the_exit_sensor_is_unknown() -> None:
    table = replace(running_on(), unknown_sensors=frozenset({"dn_w.B"}))

    _, effects = reading(table, "dn_e.B", True)

    assert effects == [Disputed(frozenset({"dn_e"}))]


def came_in_under_a_reading() -> Table:
    """`t` run from `yard_w` into `dn_w` on its first move while `dn_w.B`,
    the far sensor, already read `occupied`: the first reading the table took
    for that sensor, which the move into `dn_w` explained. Its tail is in,
    and it is granted on over T2 into `dn_e`, whose sensors last read
    `clear`. `dn_w.B` has read `occupied` ever since, so `t` reaching it
    gives no new reading."""
    table = read_clear(granted(), "dn_w.A", "dn_e.A", "dn_e.B")
    table = read(
        table,
        ("dn_w.B", True),
        ("dn_w.A", True),
        ("yard_w.B", False),
        ("dn_w.A", False),
    )
    assert table.unexplained == frozenset()
    table, _ = granting(table, "t", Move("dn_w", T2, "dn_e", [T2, "dn_e"], []))
    return table


def test_a_far_sensor_reading_occupied_as_the_head_comes_in_has_read() -> None:
    """The head is known to be short of the exit sensor only while that
    sensor has not read `occupied` as the head came in or since (#1492).
    `dn_w.B` read `occupied` as the head of `t` came into `dn_w`, so `t` is
    not known to be short of it: `dn_e.B` reading `occupied` before the head
    is in `dn_e` disputes `dn_e` and asks no move back."""
    table = came_in_under_a_reading()

    assert broken(table) == []
    assert table.by_move == {
        "t": [ByMove("dn_w.A", "dn_w.B", tail_in=True, far_read=True)]
    }

    _, effects = reading(table, "dn_e.B", True)

    assert effects == [Disputed(frozenset({"dn_e"}))]


def test_the_entry_sensor_counts_for_a_train_that_came_in_under_a_reading() -> None:
    """`t` can stand on `dn_w.B`, which has read `occupied` since before its
    head came into `dn_w`, so `dn_e.A` reading `occupied` is its head."""
    new, effects = reading(came_in_under_a_reading(), "dn_e.A", True)

    assert effects == [Disputed(frozenset()), HeadIn("t", "dn_e")]
    assert new.block_of["t"] == "dn_e"


def test_the_exit_sensor_clearing_before_the_head_is_in_releases_nothing() -> None:
    """`yard_w.B` read `occupied` and reads `clear`, whatever made the
    reading: `t` keeps `yard_w` and is recorded there."""
    table = granted()

    new, effects = reading(table, "yard_w.B", False)

    assert effects == [Disputed(frozenset())]
    assert new.locks == table.locks
    assert new.occupied["t"] == ["yard_w", T1]
    assert new.block_of["t"] == "yard_w"


def test_the_head_in_releases_the_block_left_once_its_exit_has_cleared() -> None:
    table = read(read_clear(granted(), "dn_w.A"), ("yard_w.B", False))

    new, effects = reading(table, "dn_w.A", True)

    assert effects == [
        Disputed(frozenset()),
        HeadIn("t", "dn_w"),
        Released("t", ("yard_w",)),
    ]
    assert "yard_w" not in new.locks
    assert new.occupied["t"] == [T1, "dn_w"]


def test_the_block_left_is_kept_while_its_exit_reads_occupied_again() -> None:
    """`yard_w.B` read `occupied`, `clear` and `occupied` again, and the
    head comes in while it still does: `yard_w` goes when it reads `clear`."""
    table = read(
        read_clear(granted(), "dn_w.A"), ("yard_w.B", False), ("yard_w.B", True)
    )

    table, effects = reading(table, "dn_w.A", True)

    assert effects == [Disputed(frozenset()), HeadIn("t", "dn_w")]
    assert table.locks["yard_w"] == "t"

    _, effects = reading(table, "yard_w.B", False)

    assert effects == [Disputed(frozenset()), Released("t", ("yard_w",))]


# -- what explains a reading (#1492, #1494) -----------------------------------


def read_clear(table: Table, *sensors: str) -> Table:
    """`table` with each of `sensors` last read `clear`, so its next reading
    is not the first the table takes for it."""
    return replace(table, readings={**table.readings, **dict.fromkeys(sensors, False)})


def test_an_unexplained_reading_is_kept_until_the_sensor_reads_clear() -> None:
    """No train occupies `up_e` and no move expects `up_e.A`."""
    table = read_clear(granted(), "up_e.A")

    disputed, effects = reading(table, "up_e.A", True)

    assert effects == [Disputed(frozenset({"up_e"}))]
    assert disputed.unexplained == {"up_e.A"}
    assert disputed.disputed_blocks == {"up_e"}

    cleared, effects = reading(disputed, "up_e.A", False)

    assert effects == [Disputed(frozenset())]
    assert cleared.unexplained == frozenset()
    assert cleared.disputed_blocks == frozenset()


def test_a_dispute_ends_when_a_train_is_placed_in_the_block() -> None:
    """Both sensors of `up_e` read occupied with nothing there, and `up_w.A`
    too. Placing `u` in `up_e` explains what `up_e` reads and nothing else."""
    table = read_clear(granted(), "up_e.A", "up_e.B", "up_w.A")
    for sensor in ("up_e.A", "up_e.B", "up_w.A"):
        table, _ = reading(table, sensor, True)
    assert table.disputed_blocks == {"up_e", "up_w"}

    new, _ = placing(table, "u", "up_e")

    assert new.unexplained == {"up_w.A"}
    assert new.disputed_blocks == {"up_w"}


def test_a_reading_a_train_explained_disputes_its_block_once_the_train_left() -> None:
    """`yard_w.A` reads `occupied` under `t`, placed in `yard_w` (line 5),
    and still does when `t` has run on into `dn_w` and `yard_w` is released:
    no train occupies `yard_w` and no move enters it."""
    table, _ = reading(read_clear(granted(), "yard_w.A", "dn_w.A"), "yard_w.A", True)
    assert table.disputed_blocks == frozenset()

    new = read(table, ("dn_w.A", True), ("yard_w.B", False))

    assert "yard_w" not in new.locks
    assert new.disputed_blocks == {"yard_w"}


def test_a_reading_a_train_explained_disputes_its_block_once_it_is_placed_away() -> (
    None
):
    table, _ = placing(read_clear(a_route()[0], "dn_w.A"), "t", "dn_w")
    table, _ = reading(table, "dn_w.A", True)
    assert table.disputed_blocks == frozenset()

    new, _ = placing(table, "t", "dn_e")

    assert new.disputed_blocks == {"dn_w"}


def test_a_reading_under_a_run_without_sensors_is_judged_when_sensors_return() -> None:
    """`dn_w.A` reads `occupied` while `t` runs without sensors. `t` arrives
    in `yard_e`, and the railroad runs with sensors again: nothing explains
    `dn_w.A`."""
    table, route = a_route()
    table, _ = setting_without_sensors(table, True)
    table, _ = placing(table, "t", "yard_w")
    table, _ = committing_whole(
        table, "t", "t-1", route, [T1, "dn_w", T2, "dn_e", T3, "yard_e"]
    )
    table, _ = reading(table, "dn_w.A", True)
    table, _ = arriving(table, "t")

    new, _ = setting_without_sensors(table, False)

    assert new.disputed_blocks == {"dn_w"}


def test_a_removal_leaves_what_still_reads_occupied_explained_as_residue() -> None:
    table, _ = placing(read_clear(a_route()[0], "dn_w.A"), "t", "dn_w")
    table, _ = reading(table, "dn_w.A", True)

    new, _ = removing(table, "t")

    assert new.residue == {"dn_w"}
    assert new.disputed_blocks == frozenset()


def came_in(tail_in: bool) -> Table:
    """`t` in `dn_w`, which it came into by a move: by `dn_w.A`, with `dn_w.B`
    the far sensor. The move is followed no more, and both sensors last read
    `clear`."""
    table, _ = a_route()
    return replace(
        table,
        locks={"dn_w": "t"},
        block_of={"t": "dn_w"},
        occupied={"t": ["dn_w"]},
        readings={"dn_w.A": False, "dn_w.B": False},
        by_move={"t": [ByMove("dn_w.A", "dn_w.B", tail_in=tail_in)]},
    )


def test_the_entry_sensor_of_a_train_whose_tail_is_in_disputes_its_block() -> None:
    """No line of the rule holds: another train was driven into `dn_w` from
    the end away from `t` (#1441)."""
    new, effects = reading(came_in(tail_in=True), "dn_w.A", True)

    assert effects == [Disputed(frozenset({"dn_w"}))]
    assert new.disputed_blocks == {"dn_w"}


def test_a_followed_move_explains_its_sensors_in_their_order() -> None:
    """Line 1. `t` came into `yard_w` by `yard_w.B` with its tail seen in,
    so only its move back out by that end explains that sensor; it does not
    occupy `dn_w`, so only the move explains the two sensors there: the
    entry sensor, and the far sensor once the head is in."""
    table = read_clear(granted(), "yard_w.B", "dn_w.A", "dn_w.B")
    table = replace(table, by_move={"t": [ByMove("yard_w.B", "yard_w.A", True)]})

    for sensor in ("yard_w.B", "dn_w.A", "dn_w.B"):
        table, effects = reading(table, sensor, True)

        assert effects[0] == Disputed(frozenset()), sensor
        assert table.disputed_blocks == frozenset(), sensor


def test_a_followed_move_s_exit_sensor_explains_nothing_once_its_block_is_left() -> (
    None
):
    """Line 1 holds for the exit sensor only while the train occupies the
    block it leaves. `t` has left `dn_w`, which is released, and its move is
    still followed: `dn_w.B` reading `occupied` again disputes `dn_w`."""
    table = read(running_on(), ("dn_w.B", True), ("dn_e.A", True), ("dn_w.B", False))
    assert "dn_w" not in table.locks
    assert table.following["t"]

    new, effects = reading(table, "dn_w.B", True)

    assert effects == [Disputed(frozenset({"dn_w"}))]
    assert new.disputed_blocks == {"dn_w"}


@pytest.mark.parametrize("sensor", ["dn_w.A", "dn_w.B"])
def test_a_train_a_throttle_holds_explains_both_sensors_of_its_block(
    sensor: str,
) -> None:
    """Line 2: a person backing a train at a platform. Without the throttle
    its entry sensor would dispute the block, its tail having been seen in."""
    new, effects = reading(came_in(tail_in=True), sensor, True, frozenset({"t"}))

    assert effects == [Disputed(frozenset())]
    assert new.disputed_blocks == frozenset()


def test_a_train_explains_the_far_sensor_of_the_move_it_came_in_by() -> None:
    """Line 3: where it stands. The sensor reading `clear` and then
    `occupied` again disputes nothing."""
    table, _ = reading(came_in(tail_in=True), "dn_w.B", True)
    assert table.disputed_blocks == frozenset()
    table, _ = reading(table, "dn_w.B", False)

    new, effects = reading(table, "dn_w.B", True)

    assert effects == [Disputed(frozenset())]
    assert new.disputed_blocks == frozenset()


def test_a_train_whose_tail_is_not_seen_in_explains_its_entry_sensor() -> None:
    """Line 4."""
    new, effects = reading(came_in(tail_in=False), "dn_w.A", True)

    assert effects == [Disputed(frozenset())]
    assert new.disputed_blocks == frozenset()


@pytest.mark.parametrize("sensor", ["yard_w.A", "yard_w.B"])
def test_a_train_placed_in_a_block_explains_both_its_sensors(sensor: str) -> None:
    """Line 5: nothing is known about where in the block it stands."""
    table = read_clear(standing(False), "yard_w.A")

    new, effects = reading(table, sensor, True)

    assert effects == [Disputed(frozenset())]
    assert new.disputed_blocks == frozenset()


def test_residue_of_a_removal_explains_its_block() -> None:
    """Line 6. `t` was removed with `yard_w.B` reading occupied, and
    `yard_w.A` then reads occupied too."""
    table = read_clear(residue(), "yard_w.A")

    new, effects = reading(table, "yard_w.A", True)

    assert effects == [Disputed(frozenset())]
    assert new.disputed_blocks == frozenset()


@pytest.mark.parametrize("sensor", ["yard_w.A", "dn_w.B"])
def test_a_restored_crossing_explains_either_end_of_its_transit(sensor: str) -> None:
    """Line 6. `t` came back up crossing T1, between `yard_w` and `dn_w`,
    with no move behind the hint."""
    table = read_clear(crossing(standing(False)), "yard_w.A", "dn_w.B")

    new, effects = reading(table, sensor, True)

    assert effects == [Disputed(frozenset())]
    assert new.disputed_blocks == frozenset()


def test_a_sensors_first_reading_is_judged_by_the_wider_rule() -> None:
    """The dispatcher's start: any train that occupies the block explains the
    reading. `dn_w.A` has not read before, and the train's tail was seen in."""
    table = came_in(tail_in=True)
    table = replace(table, readings={"dn_w.B": False})

    new, effects = reading(table, "dn_w.A", True)

    assert effects == [Disputed(frozenset())]
    assert new.disputed_blocks == frozenset()


def test_a_sensor_returning_is_judged_by_the_wider_rule() -> None:
    """`dn_w.A` is on `unknown_sensors` as its reading comes: any train that
    occupies the block explains it, its tail seen in or not."""
    table = replace(came_in(tail_in=True), unknown_sensors=frozenset({"dn_w.A"}))

    new, effects = reading(table, "dn_w.A", True)

    assert effects == [Disputed(frozenset())]
    assert new.disputed_blocks == frozenset()


def test_the_move_into_a_block_explains_its_sensors_first_reading() -> None:
    """The wider rule: a train that has the move into the block explains it."""
    new, _ = reading(granted(), "dn_w.B", True)

    assert new.disputed_blocks == frozenset()


def test_a_clear_reading_disputes_nothing() -> None:
    """Nor does it leave `unexplained` holding a sensor that reads `clear`."""
    table, _ = reading(came_in(tail_in=True), "dn_w.A", True)
    assert table.unexplained == {"dn_w.A"}

    new, effects = reading(table, "dn_w.A", False)

    assert effects == [Disputed(frozenset())]
    assert new.unexplained == frozenset()


def test_no_block_is_disputed_while_the_railroad_runs_without_sensors() -> None:
    table, _ = reading(came_in(tail_in=True), "dn_w.A", True)

    assert replace(table, without_sensors=True).disputed_blocks == frozenset()


def test_the_head_in_records_the_move_that_brought_the_train_in() -> None:
    new, _ = reading(granted(), "dn_w.A", True)

    assert new.by_move == {"t": [ByMove("dn_w.A", "dn_w.B")]}


def test_the_whole_train_in_records_that_the_tail_was_seen_in() -> None:
    new, _ = reading(headed(), "dn_w.A", False)

    assert new.by_move == {"t": [ByMove("dn_w.A", "dn_w.B", tail_in=True)]}


def test_a_block_given_up_is_no_longer_one_a_move_brought_the_train_into() -> None:
    """`t` came into `yard_w` by a move too, and its tail now leaves it."""
    table = headed()
    table = replace(
        table,
        by_move={"t": [ByMove("yard_w.A", "yard_w.B", True), *table.by_move["t"]]},
    )

    new, effects = reading(table, "yard_w.B", False)

    assert effects == [Disputed(frozenset()), Released("t", ("yard_w",))]
    assert new.by_move == {"t": [ByMove("dn_w.A", "dn_w.B")]}


def test_a_train_run_into_a_block_disputes_it_at_its_entry_sensor_again() -> None:
    """`t` runs into `dn_w` on its move and its tail is seen in. Its entry
    sensor reading `occupied` again is not `t` (line 4), and its far sensor
    coming and going is (line 3)."""
    table = read_clear(granted(), "dn_w.A", "dn_w.B")
    for sensor, occupied in [
        ("dn_w.A", True),
        ("yard_w.B", False),
        ("dn_w.A", False),
        ("dn_w.B", True),
        ("dn_w.B", False),
        ("dn_w.B", True),
    ]:
        table, _ = reading(table, sensor, occupied)
        assert table.disputed_blocks == frozenset()

    new, effects = reading(table, "dn_w.A", True)

    assert effects == [Disputed(frozenset({"dn_w"}))]
    assert new.unexplained == {"dn_w.A"}


@pytest.mark.parametrize("sensor", ["dn_w.A", "dn_w.B"])
def test_a_train_placed_where_a_move_brought_it_explains_both_sensors(
    sensor: str,
) -> None:
    """A person has said where it is, so it counts as placed (line 5)."""
    table, effects = placing(came_in(tail_in=True), "t", "dn_w")
    assert effects == [Placed("t", "dn_w")]
    assert table.by_move == {}

    new, _ = reading(table, sensor, True)

    assert new.disputed_blocks == frozenset()


def test_a_removal_forgets_how_the_train_came_into_its_block() -> None:
    new, _ = removing(came_in(tail_in=True), "t")

    assert new.by_move == {}


def test_a_change_of_without_sensors_leaves_every_train_as_placed() -> None:
    new, _ = setting_without_sensors(came_in(tail_in=True), True)

    assert new.by_move == {}


def test_a_reading_leaves_the_table_it_was_given_unchanged() -> None:
    """The flags of each followed move included, so a search can branch from
    one table (#1315)."""
    table = granted()
    before = repr(table)

    after_head, _ = reading(table, "dn_w.A", True)
    reading(table, "yard_w.B", False)
    reading(after_head, "dn_w.A", False)

    assert repr(table) == before
    assert repr(after_head) != before


def test_a_new_list_of_sensors_not_reporting_is_held() -> None:
    table = granted()
    new, effects = not_reporting(table, frozenset({"dn_e.A"}))

    assert effects == []
    assert new.unknown_sensors == frozenset({"dn_e.A"})
    assert new.out_of_use == frozenset({"dn_e"})
    assert table.unknown_sensors == frozenset()


def test_an_unchanged_list_of_sensors_not_reporting_is_a_no_op() -> None:
    table = replace(granted(), unknown_sensors=frozenset({"dn_e.A"}))
    new, effects = not_reporting(table, frozenset({"dn_e.A"}))
    assert new is table
    assert effects == []


def test_a_release_gives_up_all_but_what_is_kept_and_the_residue() -> None:
    """In one `Released`, sorted."""
    table = granted()
    table = replace(table, locks={**table.locks, "up_e": "t"}, residue={"up_e"})

    new, effects = releasing(table, "t", ("yard_w", T1))

    assert effects == [Released("t", (T2, "dn_e", "dn_w"))]
    assert new.locks == {"yard_w": "t", T1: "t", "up_e": "t"}


def test_a_release_with_nothing_to_give_up_is_a_no_op() -> None:
    table = granted()
    new, effects = releasing(table, "t", list(table.locks))
    assert new is table
    assert effects == []


def test_a_retire_keeps_what_the_train_is_on_and_ends_its_run() -> None:
    """Its standing block and its `occupied` list; what it held ahead goes,
    and it is no longer active, crossing or departing."""
    table = replace(granted(), departure={"t": "yard_e.A"})

    new, effects = retiring(table, "t")

    assert effects == [Released("t", (T2, "dn_e", "dn_w"))]
    assert new.locks == {"yard_w": "t", T1: "t"}
    assert (new.active, new.crossing, new.departure) == ({}, {}, {})
    assert new.occupied["t"] == ["yard_w", T1]


def test_a_retire_keeps_what_it_is_told_to() -> None:
    new, effects = retiring(granted(), "t", {"yard_w"})
    assert effects == [Released("t", (T2, "dn_e", "dn_w", T1))]
    assert new.locks == {"yard_w": "t"}


def standing(occupied: bool) -> Table:
    """`t` at rest in `yard_w`, whose sensor at `B` reads `occupied`."""
    table, _ = a_route()
    return replace(
        table,
        locks={"yard_w": "t"},
        block_of={"t": "yard_w"},
        occupied={"t": ["yard_w"]},
        readings={"yard_w.B": occupied},
    )


def crossing(table: Table) -> Table:
    """`table` with `t`, standing in `yard_w`, restored as crossing T1 into
    `dn_w`, both locked to it."""
    return replace(
        table,
        locks={**table.locks, T1: "t", "dn_w": "t"},
        crossing={"t": T1},
        occupied={"t": ["yard_w", T1]},
    )


def test_removing_a_train_whose_block_reads_occupied_leaves_residue() -> None:
    """The block stays locked to the train until it reads clear (ADR-0069)."""
    new, effects = removing(standing(True), "t")

    assert effects == [Removed("t")]
    assert new.locks == {"yard_w": "t"}
    assert new.residue == {"yard_w"}
    assert (new.block_of, new.occupied) == ({}, {})
    assert broken(new) == []


def test_removing_a_train_whose_block_reads_clear_releases_it() -> None:
    new, effects = removing(standing(False), "t")

    assert effects == [Released("t", ("yard_w",)), Removed("t")]
    assert (new.locks, new.residue) == ({}, set())


def test_removing_a_crossing_train_keeps_the_transit_beside_an_occupied_block() -> None:
    """A restored hint: `t` over T1 with its tail in `yard_w`, which reads
    occupied. T1 is kept with `yard_w`; `dn_w` reads nothing and goes."""
    new, effects = removing(crossing(standing(True)), "t")

    assert effects == [Released("t", ("dn_w",)), Removed("t")]
    assert new.residue == {"yard_w", T1}
    assert new.crossing == {}
    assert broken(new) == []


def test_removing_a_train_off_the_layout_is_a_no_op() -> None:
    table, _ = a_route()
    new, effects = removing(table, "t")
    assert new is table
    assert effects == []


def residue() -> Table:
    """`t` removed over T1, with `yard_w.B` and `dn_w.A` reading occupied:
    both blocks and T1 are its residue."""
    table, _ = a_route()
    return replace(
        table,
        locks=dict.fromkeys(["yard_w", T1, "dn_w"], "t"),
        residue={"yard_w", T1, "dn_w"},
        readings={"yard_w.B": True, "dn_w.A": True},
    )


def test_residue_opens_on_the_clear_reading() -> None:
    """The hand has lifted the loco. T1 stays kept for `yard_w`."""
    table, _ = reading(residue(), "dn_w.A", False)

    new, effects = opening(table)

    assert effects == [Opened("t", ("dn_w",))]
    assert new.locks == {"yard_w": "t", T1: "t"}
    assert new.residue == {"yard_w", T1}
    assert broken(new) == []


def test_a_transit_kept_for_residue_opens_once_neither_block_is_residue() -> None:
    """With the last of its blocks, in one `Opened`, sorted."""
    table, _ = opening(reading(residue(), "dn_w.A", False)[0])
    table, _ = reading(table, "yard_w.B", False)

    new, effects = opening(table)

    assert effects == [Opened("t", (T1, "yard_w"))]
    assert (new.locks, new.residue) == ({}, set())


def test_residue_does_not_open_while_a_sensor_is_listed() -> None:
    """A sensor not reporting says nothing about the loco (#1152)."""
    table, _ = reading(residue(), "dn_w.A", False)
    table, _ = not_reporting(table, frozenset({"dn_w.B"}))

    new, effects = opening(table)

    assert new is table
    assert effects == []


def test_placing_a_train_back_on_its_own_residue() -> None:
    """The block is free to it and becomes its standing lock: the person is
    saying the loco never left (ADR-0069). T1, kept for that block alone,
    opens after the placement."""
    table, _ = opening(reading(residue(), "dn_w.A", False)[0])
    assert table.free("yard_w", "t")

    new, effects = placing(table, "t", "yard_w")

    assert effects == [Placed("t", "yard_w"), Opened("t", (T1,))]
    assert new.locks == {"yard_w": "t"}
    assert new.residue == set()
    assert (new.block_of, new.occupied) == ({"t": "yard_w"}, {"t": ["yard_w"]})
    assert broken(new) == []


def test_placing_a_train_moves_its_standing_lock_without_a_release() -> None:
    """`train_placed` is the ledger line for a placement."""
    new, effects = placing(standing(True), "t", "up_e")

    assert effects == [Placed("t", "up_e")]
    assert new.locks == {"up_e": "t"}
    assert new.block_of == {"t": "up_e"}


def test_placing_a_crossing_train_releases_what_it_occupied_behind_it() -> None:
    """A restored hint over T1: T1 goes in a `Released` before the placement,
    and the train is no longer crossing or followed."""
    table = replace(crossing(standing(True)), following={"t": []})

    new, effects = placing(table, "t", "dn_w")

    assert effects == [Released("t", (T1,)), Placed("t", "dn_w")]
    assert new.locks == {"dn_w": "t"}
    assert (new.crossing, new.following) == ({}, {})
    assert broken(new) == []


def test_committing_a_route_locks_what_the_strategy_said_and_makes_the_train_active() -> (
    None
):
    """At its first block with no move, leaving by `yard_e.A` once the route is
    done: `yard_e` is a terminal track."""
    table = standing(False)
    _, route = a_route()

    new, effects = committing(table, "t", "t-1", route, [T1, "dn_w"])

    assert effects == [Granted("t", (T1, "dn_w"))]
    assert new.locks == {"yard_w": "t", T1: "t", "dn_w": "t"}
    assert new.active == {"t": Active("t-1", route, 0, None)}
    assert new.departure == {"t": "yard_e.A"}
    assert broken(new) == []


def test_committing_a_whole_route_occupies_all_of_it() -> None:
    """Without sensors (#1314): a person drives the train, which may be anywhere
    on its route. A crossing hint a change of the setting left ends (#1324)."""
    table = replace(crossing(standing(False)), without_sensors=True)
    _, route = a_route()
    whole = route.crossing_order()

    new, effects = committing_whole(table, "t", "t-1", route, whole)

    assert effects == [Granted("t", tuple(whole))]
    assert new.occupied["t"] == ["yard_w", T1, "dn_w", T2, "dn_e", T3, "yard_e"]
    assert new.crossing == {}
    assert new.departure == {"t": "yard_e.A"}
    assert broken(new) == []


def committed(occupied: bool) -> Table:
    """`t` at rest in `yard_w`, committed to the down line with T1 and `dn_w`
    locked, as `Incremental` launches."""
    _, route = a_route()
    return committing(standing(occupied), "t", "t-1", route, [T1, "dn_w"])[0]


def test_granting_a_move_follows_it() -> None:
    """The move after a launch locks only what it holds ahead. The train is
    crossing T1, its transit at the head of what it occupies, and the move's
    readings are expected: the tail already over `yard_w.B` reads occupied."""
    move = Move("yard_w", T1, "dn_w", [], [T2, "dn_e"])

    new, effects = granting(committed(True), "t", move)

    assert effects == [Granted("t", (T2, "dn_e"))]
    assert new.locks == dict.fromkeys(["yard_w", T1, "dn_w", T2, "dn_e"], "t")
    assert (new.active["t"].cur_index, new.active["t"].outstanding) == (1, move)
    assert new.crossing == {"t": T1}
    assert new.occupied["t"] == ["yard_w", T1]
    assert new.following["t"] == [
        Following(move, "yard_w.B", "dn_w.A", "dn_w.B", exit_read=True)
    ]
    assert broken(new) == []


def test_granting_a_move_locks_its_increment_and_what_it_holds_ahead_apart() -> None:
    """Two `Granted`, not one of four (ADR-0029). The exit reads clear."""
    _, route = a_route()
    table = replace(standing(False), active={"t": Active("t-1", route, 0, None)})
    move = Move("yard_w", T1, "dn_w", [T1, "dn_w"], [T2, "dn_e"])

    new, effects = granting(table, "t", move)

    assert effects == [Granted("t", (T1, "dn_w")), Granted("t", (T2, "dn_e"))]
    assert not new.following["t"][0].exit_read


def test_granting_a_move_drops_an_older_one_at_its_far_sensor() -> None:
    """It expects nothing more; what it left on the list stays (#1171)."""
    table = headed()
    table = replace(
        table, following={"t": [replace(table.following["t"][0], at_far=True)]}
    )
    second = Move("dn_w", T2, "dn_e", [], [T3, "yard_e"])

    new, _ = granting(table, "t", second)

    assert [each.move for each in new.following["t"]] == [second]
    assert new.occupied["t"] == ["yard_w", T1, "dn_w", T2]


def test_cancelling_gives_up_what_the_train_holds_ahead() -> None:
    new, effects = cancelling(granted(), "t")

    assert effects == [Released("t", (T2, "dn_e", "dn_w"))]
    assert new.locks == {"yard_w": "t", T1: "t"}
    assert (new.active, new.crossing) == ({}, {})


def whole() -> Table:
    """`t` committed to the whole down line, without sensors."""
    _, route = a_route()
    table = replace(standing(False), without_sensors=True)
    return committing_whole(table, "t", "t-1", route, route.crossing_order())[0]


def test_cancelling_without_sensors_leaves_the_train_occupying_its_block() -> None:
    """It has not left it (#1314)."""
    new, effects = cancelling(whole(), "t")

    assert effects == [Released("t", (T2, "dn_e", "dn_w", T3, T1, "yard_e"))]
    assert new.locks == {"yard_w": "t"}
    assert new.occupied == {"t": ["yard_w"]}
    assert broken(new) == []


def test_withdrawing_puts_the_train_back_where_it_was_before_the_grant() -> None:
    """`layout` took the move back (#1068): the train stays active, one block
    back, with no move, and what the grant locked stays locked."""
    table = granted()

    new, effects = withdrawing(table, "t")

    assert effects == []
    assert (new.active["t"].cur_index, new.active["t"].outstanding) == (0, None)
    assert new.crossing == {}
    assert new.occupied["t"] == ["yard_w"]
    assert new.following["t"] == []
    assert new.locks == table.locks


def test_completing_ends_the_run_and_keeps_where_the_train_leaves_by() -> None:
    table = replace(headed(), departure={"t": "yard_e.A"})

    new, effects = completing(table, "t")

    assert effects == []
    assert new.active == {}
    assert new.departure == {"t": "yard_e.A"}
    assert new.locks == table.locks


def test_arriving_on_a_persons_word_stands_the_train_in_its_last_block() -> None:
    """Everything else it holds is released, and it is no longer active
    (#1314)."""
    new, effects = arriving(whole(), "t")

    assert effects == [Released("t", (T2, "dn_e", "dn_w", T3, T1, "yard_w"))]
    assert new.locks == {"yard_e": "t"}
    assert (new.block_of, new.occupied) == ({"t": "yard_e"}, {"t": ["yard_e"]})
    assert new.active == {}
    assert broken(new) == []


def test_arriving_ends_a_dispute_in_the_block_arrived_in() -> None:
    """The person's word places the train there (`train_placed`), so what
    `yard_e` reads is explained, and nothing else (#1492)."""
    table = replace(whole(), unexplained=frozenset({"yard_e.A", "up_e.A"}))

    new, _ = arriving(table, "t")

    assert new.unexplained == {"up_e.A"}


def test_adopting_a_kept_allocation_locks_what_each_train_occupies() -> None:
    """A restart: one `Granted` per train, in the order given, and the crossing
    hint taken with no move behind it (#123, #1171)."""
    table, _ = a_route()

    new, effects = adopting(
        table,
        {"t": "dn_w", "u": "up_e"},
        {"t": [T1, "dn_w"], "u": ["up_e"]},
        {"t": T1},
    )

    assert effects == [Granted("t", (T1, "dn_w")), Granted("u", ("up_e",))]
    assert new.locks == {T1: "t", "dn_w": "t", "up_e": "u"}
    assert new.block_of == {"t": "dn_w", "u": "up_e"}
    assert new.occupied == {"t": [T1, "dn_w"], "u": ["up_e"]}
    assert new.crossing == {"t": T1}
    assert broken(new) == []


def with_residue(table: Table) -> Table:
    """`table` with `gone`'s residue in `up_e`, which reads occupied."""
    return replace(
        table,
        locks={**table.locks, "up_e": "gone"},
        residue={*table.residue, "up_e"},
        readings={**table.readings, "up_e.A": True},
    )


def test_running_without_sensors_ends_every_run_and_opens_every_residue() -> None:
    """What each active train held ahead goes, one `Released` per train,
    before every request ends (`RunsEnded`); it keeps what it is on and its
    crossing (#1321). Then the residue opens, one `Opened` per train."""
    new, effects = setting_without_sensors(with_residue(granted()), True)

    assert effects == [
        Released("t", (T2, "dn_e", "dn_w")),
        RunsEnded(),
        Opened("gone", ("up_e",)),
    ]
    assert new.without_sensors
    assert (new.active, new.following, new.departure) == ({}, {}, {})
    assert new.locks == {"yard_w": "t", T1: "t"}
    assert new.crossing == {"t": T1}
    assert new.residue == set()


def test_running_by_sensors_again_ends_every_run_and_keeps_the_residue() -> None:
    table = replace(with_residue(granted()), without_sensors=True)

    new, effects = setting_without_sensors(table, False)

    assert effects == [Released("t", (T2, "dn_e", "dn_w")), RunsEnded()]
    assert not new.without_sensors
    assert new.residue == {"up_e"}


def test_an_unchanged_setting_is_a_no_op() -> None:
    table = granted()
    new, effects = setting_without_sensors(table, False)
    assert new is table
    assert effects == []


def test_commit_grant_cancel_and_the_without_sensors_events_leave_the_table_unchanged() -> (
    None
):
    """So a search can branch from one table (#1315)."""
    _, route = a_route()
    tables = [standing(True), committed(True), granted(), headed(), whole()]
    before = [repr(table) for table in tables]

    committing(tables[0], "t", "t-1", route, [T1, "dn_w"])
    committing_whole(tables[0], "t", "t-1", route, route.crossing_order())
    granting(tables[1], "t", Move("yard_w", T1, "dn_w", [], [T2, "dn_e"]))
    withdrawing(tables[2], "t")
    completing(tables[3], "t")
    arriving(tables[4], "t")
    adopting(tables[0], {"u": "up_e"}, {"u": ["up_e"]}, {})
    for table in tables[1:]:
        cancelling(table, "t")
    for table in tables:
        setting_without_sensors(table, not table.without_sensors)

    assert [repr(table) for table in tables] == before


def test_placement_removal_release_and_opening_leave_the_table_unchanged() -> None:
    """So a search can branch from one table (#1315)."""
    lifted, _ = reading(residue(), "dn_w.A", False)
    tables = [granted(), standing(True), lifted]
    before = [repr(table) for table in tables]

    retiring(tables[0], "t")
    for table in tables:
        releasing(table, "t", ())
        removing(table, "t")
        placing(table, "t", "up_e")
        placing(table, "t", "yard_w")
        opening(table)

    assert [repr(table) for table in tables] == before


def tail_on_the_turnout() -> Table:
    """A long train `l` on the railroad of `test_exhaustive`, run from `up`
    to `stub` until its head is on `stub.B`, its tail still on `up.A`. Then
    `stub.A` reads occupied with nothing there, which ends the move, and
    clear, and its run completes (#1504)."""
    table = placing(Table(RAILROAD, {}, {}, {}), "l", "up")[0]
    table = reading(table, "up.A", True)[0]
    route = Route(("up", "stub"), ("points.to_up",))
    table = committing(table, "l", "l-1", route, ["points.to_up", "stub"])[0]
    table = granting(table, "l", Move("up", "points.to_up", "stub", [], []))[0]
    for sensor, occupied in (("stub.B", True), ("stub.A", True), ("stub.A", False)):
        table = reading(table, sensor, occupied)[0]
    table = completing(table, "l")[0]
    assert table.block_of["l"] == "stub"
    assert table.occupied["l"] == ["up", "points.to_up", "stub"]
    return table


def long_train(standing: str, occupied: list[str], *reads_occupied: str) -> Table:
    """A long train `l` with no run, standing in a block and occupying what
    it stopped on, with those sensors reading occupied and `stub.B` read."""
    return Table(
        RAILROAD,
        dict.fromkeys(occupied, "l"),
        {"l": standing},
        {},
        occupied={"l": occupied},
        readings={"stub.B": False, **dict.fromkeys(reads_occupied, True)},
    )


def test_a_train_with_its_tail_on_the_sensor_of_the_block_it_left_is_refused_a_conflicting_transit() -> (
    None
):
    """The points would be thrown under it. The refusal names the block the
    tail is in, with no holder: what the train waits for is a sensor."""
    table = tail_on_the_turnout()

    assert table.obstacle("points.to_down", "l") == ("held", "up", "")


def test_a_train_with_its_tail_on_that_sensor_is_granted_what_moves_no_points_under_it() -> (
    None
):
    """The transit it stands on, and a transit of another connection."""
    table = tail_on_the_turnout()

    assert table.obstacle("points.to_up", "l") is None
    assert table.obstacle("loop.join", "l") is None


def test_a_sensor_reading_occupied_in_a_block_the_train_has_left_refuses_no_transit() -> (
    None
):
    """`up` is off the train's list, so the reading at `up.A` is not its
    tail."""
    table = long_train("stub", ["points.to_up", "stub"], "stub.B", "up.A")

    assert table.obstacle("points.to_down", "l") is None


def test_the_refusal_ends_when_the_sensor_under_the_tail_reads_clear() -> None:
    table, _ = reading(tail_on_the_turnout(), "up.A", False)

    assert table.obstacle("points.to_down", "l") is None


def test_a_train_with_its_tail_on_the_sensor_of_its_own_block_is_granted_a_conflicting_transit() -> (
    None
):
    """A train too long to fit between its block's sensors stops with its
    tail on the entry sensor, clear of the turnout (#1504)."""
    table = long_train("stub", ["points.to_up", "stub"], "stub.B")

    assert table.obstacle("points.to_down", "l") is None


def test_a_train_is_granted_the_transit_it_came_by_once_the_sensor_behind_it_reads_clear() -> (
    None
):
    """After two moves both transits of the turnout are on its list, with
    the block between them, and nothing of it is on the turnout (#1504)."""
    table = long_train(
        "down", ["points.to_up", "stub", "points.to_down", "down"], "down.A", "down.B"
    )

    assert table.obstacle("points.to_up", "l") is None
    assert table.obstacle("points.to_down", "l") is None


def test_a_tail_on_a_sensor_refuses_nothing_while_the_railroad_runs_without_sensors() -> (
    None
):
    table = replace(tail_on_the_turnout(), without_sensors=True)

    assert table.obstacle("points.to_down", "l") is None
