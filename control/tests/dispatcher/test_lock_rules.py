"""The lock table's rules, checked at every sweep (#761, ADR-0076).

`broken` is a pure function of `State` and is tested on its own: a valid
state breaks nothing, and each rule broken alone gives one line naming what
broke it. Then the dispatcher at the bus, over a table broken by hand — no
path the railroad produces is known to break it (ADR-0077) — where the newly
broken rule asks `layout` for a drain once, and a person turning the power on
again is honoured (ADR-0078, #811).
"""

from dataclasses import replace

import pytest

from tc49.bench.runner import DEFAULT_K, placement
from tc49.dispatcher import Dispatcher, FullRoute, Incremental
from tc49.dispatcher.dispatch import Request, State
from tc49.dispatcher.locking import Move, Refused
from tc49.dispatcher.routing import Route, candidates
from tc49.dispatcher.table import Active, Table, broken
from tc49.lib.bus import InProcessBus, Payload
from tc49.lib.clock import Clock
from tc49.lib.inventory import DRAINING, ON
from tc49.lib.layout import Layout
from tests.harness import POWER, POWER_WANTED, load

REQUEST_SUBMITTED = "tc49/dispatch/request_submitted"
SET = "tc49/layout/state/set"
UNREADABLE_READING = "tc49/layout/state/settled/sensor/up_e.A"
"""With no sensor in the payload it changes nothing, and the check every event
ends in is what finds the table broken, ahead of the request behind it."""


def a_route(layout: Layout) -> Route:
    """`yard_w` to `yard_e` by the down line: four blocks, three transits."""
    route = candidates(
        layout, "yard_w", "yard_w.B", ("yard_e.A",), 500, 4, frozenset()
    )[0]
    assert route.blocks == ("yard_w", "dn_w", "dn_e", "yard_e")
    return route


def a_state() -> Table:
    """`t` moving out of `yard_w` into `dn_w`, the move outstanding, and
    `idle` standing in `up_e`: every rule kept."""
    layout, _roster, _ = load("crossover-yard/meet")
    route = a_route(layout)
    request = Request("t-1", "t", "yard_w.B", ("yard_e.A",), 0)
    move = Move("yard_w", route.transits[0], "dn_w", [], [])
    return Table(
        layout,
        {
            "yard_w": "t",
            route.transits[0]: "t",
            "dn_w": "t",
            "up_e": "idle",
        },
        {"t": "yard_w", "idle": "up_e"},
        {"t": Active(request.id, route, 1, move)},
        crossing={"t": route.transits[0]},
    )


def with_residue(state: Table) -> Table:
    """`gone`, taken off the layout while crossing `up_straight` with `up_w`
    reading occupied: the block and the transit kept as residue."""
    return replace(
        state,
        locks={**state.locks, "up_w": "gone", "crossover.up_straight": "gone"},
        residue={*state.residue, "up_w", "crossover.up_straight"},
        readings={**state.readings, "up_w.A": True},
    )


def unlocked(state: Table, *resources: str) -> Table:
    """`state` with the locks on `resources` gone."""
    return replace(
        state, locks={r: h for r, h in state.locks.items() if r not in resources}
    )


def locked(state: Table, **holders: str) -> Table:
    """`state` with each resource named locked to the train given."""
    return replace(state, locks={**state.locks, **holders})


def test_a_valid_state_breaks_no_rule() -> None:
    assert broken(a_state()) == []
    assert broken(with_residue(a_state())) == []


def test_a_placed_train_holds_the_lock_on_its_block() -> None:
    state = unlocked(a_state(), "up_e")
    assert broken(state) == ["idle stands in up_e, which is locked to nobody"]


def test_every_lock_is_a_placed_trains_or_residue() -> None:
    state = locked(a_state(), up_w="gone")
    assert broken(state) == ["up_w is locked to gone, which is not placed"]


def test_an_idle_train_holds_its_block_and_its_residue() -> None:
    state = locked(a_state(), up_w="idle")
    assert broken(state) == ["idle is idle and holds up_w"]


def test_residue_is_locked() -> None:
    state = unlocked(with_residue(a_state()), "crossover.up_straight")
    assert broken(state) == ["crossover.up_straight is residue and not locked"]


def test_a_residue_block_reads_occupied() -> None:
    state = with_residue(a_state())
    state = replace(state, readings={**state.readings, "up_w.A": False})
    assert broken(state) == ["up_w is gone's residue and not read occupied"]


def test_a_residue_transit_keeps_one_of_its_blocks() -> None:
    state = unlocked(with_residue(a_state()), "up_w")
    state = replace(state, residue=state.residue - {"up_w"})
    assert broken(state) == [
        "crossover.up_straight is gone's residue with neither block kept"
    ]


def test_a_residue_block_is_not_where_its_holder_stands() -> None:
    state = replace(a_state(), residue={"up_e"}, readings={"up_e.A": True})
    assert broken(state) == ["up_e is idle's residue and it stands there"]


def test_an_active_train_holds_its_move() -> None:
    state = unlocked(a_state(), "dn_w")
    assert broken(state) == ["t is moving through dn_w and not holding it"]


def test_an_active_train_is_crossing_its_move() -> None:
    state = replace(a_state(), crossing={})
    assert broken(state) == [
        "t is moving through west_ladder.to_dn and not crossing it"
    ]


def test_an_active_train_with_no_move_is_not_crossing() -> None:
    state = a_state()
    state = replace(state, active={"t": replace(state.active["t"], outstanding=None)})
    assert broken(state) == ["t has no move and is crossing"]


def test_an_active_train_is_placed() -> None:
    state = a_state()
    state = replace(
        state,
        locks={r: h for r, h in state.locks.items() if h != "t"},
        block_of={"idle": "up_e"},
        active={"t": replace(state.active["t"], outstanding=None)},
        crossing={},
    )
    assert broken(state) == ["t is active and not placed"]


def test_a_crossing_train_is_placed() -> None:
    state = a_state()
    state = replace(state, crossing={**state.crossing, "gone": "crossover.up_straight"})
    assert broken(state) == ["gone is crossing and not placed"]


def test_no_two_trains_lock_conflicting_transits() -> None:
    state = a_state()
    # `up_to_dn` crosses `dn_straight` at the crossover.
    state = locked(
        state,
        **{"crossover.up_to_dn": "idle", "crossover.dn_straight": "idle2"},
        dn_e="idle2",
    )
    # Both active, so neither is an idle train holding a transit.
    state = replace(
        state,
        block_of={**state.block_of, "idle2": "dn_e"},
        active={
            **state.active,
            **{
                train: Active(f"{train}-1", a_route(state.layout), 0, None)
                for train in ("idle", "idle2")
            },
        },
    )
    assert state.layout.conflicts("crossover.up_to_dn", "crossover.dn_straight")
    line = "crossover.dn_straight locked to idle2 conflicts with crossover.up_to_dn"
    assert broken(state) == [f"{line} of idle"]


def test_equal_states_give_equal_lists() -> None:
    one, other = (unlocked(a_state(), "up_e", "dn_w") for _ in range(2))
    assert broken(one) == broken(other) == sorted(broken(one))
    assert len(broken(one)) == 2


@pytest.mark.parametrize("strategy", [Incremental, FullRoute])
def test_a_strategy_writes_nothing(strategy: type[Incremental | FullRoute]) -> None:
    """The dispatcher locks what a strategy returns; the strategy locks
    nothing itself (#761)."""
    layout, _roster, _ = load("crossover-yard/meet")
    route = a_route(layout)
    request = Request("t-1", "t", "yard_w.B", ("yard_e.A",), 0)
    state = State(
        layout, {"t": 500}, Table(layout, {"yard_w": "t"}, {"t": "yard_w"}, {})
    )
    before = dict(state.locks)

    launched = strategy(layout, 2).launch(request, "yard_w", "yard_w.B", state)
    assert launched is not None and not isinstance(launched, Refused)
    assert state.locks == before

    state.table = replace(state.table, active={"t": Active(request.id, route, 0, None)})
    strategy(layout, 2).grant("t", state)
    assert state.locks == before


# -- at the bus --------------------------------------------------------------


def a_bus_dispatcher(
    strategy: type[Incremental | FullRoute] = Incremental,
) -> tuple[InProcessBus, Dispatcher, list[tuple[str, Payload]]]:
    """A dispatcher on a bus of its own over `crossover-yard/meet`, with the
    power on, every transit set as if no point ever moved (#1425), and
    everything it publishes: its own topics, and every drain it asks
    `layout` for."""
    layout, roster, scenario = load("crossover-yard/meet")
    bus = InProcessBus(Clock())
    said: list[tuple[str, Payload]] = []
    dispatcher = Dispatcher(
        bus,
        layout,
        roster,
        placement(scenario.trains),
        strategy(layout, DEFAULT_K),
    )
    for topic in ("tc49/dispatch/#", POWER_WANTED):
        bus.subscribe(topic, lambda topic, payload: said.append((topic, payload)))
    deliver(bus, POWER, {"power": ON})
    deliver(bus, SET, {"transits": every_transit(layout)})
    return bus, dispatcher, said


def every_transit(layout: Layout) -> list[str]:
    """Every transit of `layout`, as `state/set` lists them."""
    return sorted(
        f"{name}.{transit}"
        for name, connection in layout.connections.items()
        for transit in connection.transits
    )


def deliver(bus: InProcessBus, topic: str, payload: Payload) -> None:
    bus.publish(topic, payload)
    bus.drain()


def drains(said: list[tuple[str, Payload]]) -> list[object]:
    """The powers the dispatcher has asked `layout` for."""
    return [payload["power"] for topic, payload in said if topic == POWER_WANTED]


def test_a_newly_broken_rule_drains_the_railroad_once(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The table broken by hand — `express_2` standing in `up_e` with the
    lock on it gone — and an event delivered: the dispatcher asks `layout`
    for a drain, as a person's press would, grants nothing in the sweep that
    found it, and the line names the train."""
    bus, dispatcher, said = a_bus_dispatcher()
    capsys.readouterr()

    dispatcher.state.table = unlocked(dispatcher.state.table, "up_e")
    deliver(
        bus,
        REQUEST_SUBMITTED,
        {"id": "r-1", "train": "freight_1", "depart": "yard_w.B", "dest": ["dn_w.A"]},
    )

    assert drains(said) == [DRAINING]
    assert dispatcher.state.crossing == {}
    errors = capsys.readouterr().err
    assert any(
        line.startswith("dispatcher: lock table:") and "express_2" in line
        for line in errors.splitlines()
    ), errors

    power_on_is_honoured(bus, dispatcher, said)


def test_nothing_is_granted_between_asking_for_a_drain_and_the_answer() -> None:
    """The dispatcher reads `on` until `layout` answers the drain it asked
    for, and a request arriving in that window is not granted: the table it
    would be granted from is the one just found wrong (#1087). A person
    pressing `on` ends a drain nobody answered, which acknowledges the fault
    (ADR-0078, decision 7)."""
    bus, dispatcher, said = a_bus_dispatcher()
    dispatcher.state.table = unlocked(dispatcher.state.table, "up_e")
    request: Payload = {
        "id": "r-1",
        "train": "freight_1",
        "depart": "yard_w.B",
        "dest": ["dn_w.A"],
    }
    bus.publish(UNREADABLE_READING, {})
    bus.publish(REQUEST_SUBMITTED, request)
    bus.drain()

    assert drains(said) == [DRAINING]
    assert dispatcher.state.crossing == {}

    deliver(bus, POWER_WANTED, {"power": ON})

    assert dispatcher.state.crossing == {"freight_1": "west_ladder.to_dn"}


def power_on_is_honoured(
    bus: InProcessBus, dispatcher: Dispatcher, said: list[tuple[str, Payload]]
) -> None:
    """The drain answered, and power turned on again over the same broken
    rule: the dispatcher routes through the next sweep, because a rule still
    broken from the last check does not drain again (#811)."""
    deliver(bus, POWER, {"power": DRAINING})
    deliver(bus, POWER, {"power": ON})
    assert broken(dispatcher.state.table)  # still broken, and not drained for it
    deliver(
        bus,
        REQUEST_SUBMITTED,
        {"id": "r-2", "train": "express_2", "depart": "up_e.A", "dest": ["up_w.B"]},
    )
    assert dispatcher.state.crossing["express_2"] == "crossover.up_straight"
    assert broken(dispatcher.state.table)
    assert drains(said) == [DRAINING]


BROKEN = "tc49/dispatch/state/broken"


def rules(said: list[tuple[str, Payload]]) -> list[object]:
    """Each `state/broken` row the dispatcher has published, its `rules`."""
    return [payload["rules"] for topic, payload in said if topic == BROKEN]


def test_the_broken_rules_are_published_and_cleared(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The rules found broken go on `state/broken`, the same lines stderr
    gets, so the run view can say why the railroad drained (#1118). A rule
    still broken from the last check publishes nothing new, and the tables
    agreeing again publishes `rules: []`."""
    bus, dispatcher, said = a_bus_dispatcher()
    assert rules(said) and all(each == [] for each in rules(said))
    del said[:]
    capsys.readouterr()

    dispatcher.state.table = unlocked(dispatcher.state.table, "up_e")
    deliver(
        bus,
        REQUEST_SUBMITTED,
        {"id": "r-1", "train": "freight_1", "depart": "yard_w.B", "dest": ["dn_w.A"]},
    )
    lines = broken(dispatcher.state.table)
    assert lines and rules(said) == [lines]
    assert capsys.readouterr().err.splitlines() == [
        f"dispatcher: lock table: {line}" for line in lines
    ]

    deliver(bus, POWER, {"power": DRAINING})
    assert rules(said) == [lines]

    dispatcher.state.table = locked(dispatcher.state.table, up_e="express_2")
    deliver(bus, POWER, {"power": ON})
    assert rules(said) == [lines, []]


def test_the_dispatcher_opens_with_no_rule_broken() -> None:
    """`state/broken` is published from the constructor with `rules: []`, so
    a joining client is served a value and the last session's list does not
    stand (ADR-0032)."""
    layout, roster, scenario = load("crossover-yard/meet")
    bus = InProcessBus(Clock())
    Dispatcher(bus, layout, roster, placement(scenario.trains), Incremental(layout, 2))
    assert bus.last_values[BROKEN]["rules"] == []
