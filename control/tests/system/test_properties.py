"""The five properties of ARCHITECTURE.md, over the real assembly.

Every generated case wires scheduler, dispatcher and simulator on
one in-process bus and interacts only by publishing and observing events, so
the bus contract gets thousands of adversarial runs for free. The layouts are
the fixed library of `tests/generate.py`; what varies is the workload. Each
also checks the invariants over what the bus shows (`tests/invariants.py`,
ADR-0096).
"""

from typing import Any

import pytest
import yaml
from hypothesis import given, note, settings
from hypothesis import strategies as st

from tc49.dispatcher import FullRoute, Incremental
from tc49.dispatcher.dispatch import Request, State, effective_departure
from tc49.dispatcher.locking import congested, state_view
from tc49.dispatcher.routing import candidates
from tc49.dispatcher.safety import safe
from tc49.dispatcher.table import broken
from tc49.lib.bus import Payload
from tc49.store import AssetStore
from tests.generate import fixture_yaml, scenarios
from tests.harness import ASSETS, Assembly, build, events, run
from tests.interleaving import InterleavingBus
from tests.invariants import check as check_invariants

K = 2  # the default candidate budget; the k axis is swept by `tc49 sweep`
TICK_LIMIT = 100  # a backstop against live-lock, never the normal stop

EXAMPLES = settings(deadline=None, max_examples=200)


def first_requests(pending: tuple[Request, ...]) -> list[Request]:
    """The first waiting request of each train in list order — the only ones
    the dispatcher can act on, since a train's requests run in list order."""
    seen: set[str] = set()
    oldest: list[Request] = []
    for req in pending:
        if req.train not in seen:
            seen.add(req.train)
            oldest.append(req)
    return oldest


def obstructed_blocks(
    route_blocks: tuple[str, ...], state: State, train: str
) -> list[str]:
    """The blocks of a route, beyond its origin, held by some other train."""
    return [
        block
        for block in route_blocks[1:]
        if state.locks.get(block) not in (None, train)
    ]


@given(scenarios())
@EXAMPLES
def test_safety_invariant_holds_after_every_grant(
    case: tuple[dict[str, Any], Any, Any, Any],
) -> None:
    """Property 1. The bus drives, the assertion peeks: after each grant the
    library `safe()` is re-evaluated on the dispatcher's live state, so a
    violation fails at the grant that broke it rather than at the deadlock
    much later."""
    doc, layout, roster, scenario = case
    note(fixture_yaml(doc))
    assembly = build(layout, roster, scenario, Incremental, K)
    check_invariants(assembly, Incremental)

    def check(topic: str, payload: Payload) -> None:
        assert safe(
            *state_view(assembly.dispatcher.state)
        ), f"unsafe state after granting {payload}"

    assembly.bus.subscribe("tc49/dispatch/move_granted", check)
    assembly.simulator.run(TICK_LIMIT)
    assert safe(*state_view(assembly.dispatcher.state))


@pytest.mark.parametrize("strategy", [Incremental, FullRoute])
@given(scenarios())
@EXAMPLES
def test_the_lock_table_keeps_its_rules_after_every_event(
    strategy: type[Incremental | FullRoute],
    case: tuple[dict[str, Any], Any, Any, Any],
) -> None:
    """The lock table's rules (#761) hold between events under both
    strategies: the bus delivers one event at a time, so a subscriber to
    every topic reads the state each handler left behind, never one caught
    mid-handler."""
    doc, layout, roster, scenario = case
    note(fixture_yaml(doc))
    assembly = build(layout, roster, scenario, strategy, K)
    check_invariants(assembly, strategy)

    def check(topic: str, payload: Payload) -> None:
        assert broken(assembly.dispatcher.state.table) == [], f"after {topic} {payload}"

    assembly.bus.subscribe("#", check)
    assembly.simulator.run(TICK_LIMIT)
    assert broken(assembly.dispatcher.state.table) == []


def assert_quiescence_is_a_permanent_obstacle(assembly: Assembly) -> None:
    """The oracle of property 2, applied to a quiesced assembly.

    A circular wait is a cycle of trains stuck part-way through their routes,
    so the first half is that no train is active at all; the second is that
    every candidate route the dispatcher was allowed to try crosses a block
    held by another train — necessarily idle at quiescence, hence a permanent
    obstacle. Anything else is a policy bug.
    """
    state = assembly.dispatcher.state
    assert not state.active, "quiesced with a train part-way through its route"

    for req in first_requests(assembly.dispatcher.pending):
        note(f"pending: {req}")
        assert events(
            assembly.trace, "grant_refused", rid=req.id
        ), f"{req.id} is pending but was never refused"
        # A train's first waiting request follows none still in the list.
        assert req.depart is not None, f"{req.id} is first and waits on another"
        origin = state.block_of[req.train]
        depart = effective_departure(origin, req.depart, state.departure.get(req.train))
        assert depart is not None, f"{req.id} is pending though its end is stale"
        routes = candidates(
            assembly.layout,
            origin,
            depart,
            req.arrivals,
            state.roster[req.train],
            assembly.k,
            congested(state, req.train),
        )
        for route in routes:
            assert obstructed_blocks(
                route.blocks, state, req.train
            ), f"{req.id} is pending though {route.blocks} was clear"


@given(scenarios())
@EXAMPLES
def test_quiescence_is_always_a_permanent_obstacle(
    case: tuple[dict[str, Any], Any, Any, Any],
) -> None:
    """Property 2, under the research core."""
    doc, layout, roster, scenario = case
    note(fixture_yaml(doc))
    assembly = build(layout, roster, scenario, Incremental, K)
    check_invariants(assembly, Incremental)
    assembly.simulator.run(TICK_LIMIT)
    assert_quiescence_is_a_permanent_obstacle(assembly)


@given(scenarios())
@EXAMPLES
def test_differential_against_the_baseline(
    case: tuple[dict[str, Any], Any, Any, Any],
) -> None:
    """Property 3. The same harness run twice with the locking strategy
    swapped, so the baseline gets the same oracle the research core does:
    both quiesce, and whatever either leaves behind is a permanent obstacle
    rather than a wedge.

    ARCHITECTURE.md states this property with a second, stronger half —
    "`Incremental` completes every request set `FullRoute` completes, in no
    more boundaries" — and that half is **false**, which is what this suite
    exists to find out. Every form of it falls to adversarial search: the completed
    sets can be incomparable, the counts can favour either side, and even
    when both strategies complete exactly the same set `Incremental` can be
    slower. `bench/scenarios/crossover-yard/route-blindness.scenario.yaml` is the
    shrunk counterexample, kept as the regression fixture for the
    congestion-aware costing (#33) that removed its mechanism; the write-up
    is in the scenario file. The dominance claim stays withdrawn: the
    throughput claim belongs to the measured benchmark workloads
    (BENCHMARKS.md), not to arbitrary ones.
    """
    doc, layout, roster, scenario = case
    note(fixture_yaml(doc))
    for strategy in (FullRoute, Incremental):
        assembly = build(layout, roster, scenario, strategy, K)
        check_invariants(assembly, strategy)
        assembly.simulator.run(TICK_LIMIT)
        assert_quiescence_is_a_permanent_obstacle(assembly)


@given(scenarios())
@EXAMPLES
def test_traces_are_byte_identical_across_runs(
    case: tuple[dict[str, Any], Any, Any, Any],
) -> None:
    """Property 4. Each case run twice, the two trace byte streams identical
    in memory — the tie-break, grant-order and canonical-serialization
    promises. No trace files are committed; the goldens are metrics numbers
    and scenario YAML. The second run checks the invariants, so it also shows
    that checking them changes nothing on the bus."""
    doc, layout, roster, scenario = case
    note(fixture_yaml(doc))
    for strategy in (FullRoute, Incremental):
        first = run(layout, roster, scenario, strategy, K, TICK_LIMIT)
        checked = build(layout, roster, scenario, strategy, K)
        check_invariants(checked, strategy)
        checked.simulator.run(TICK_LIMIT)
        assert first == checked.trace


@given(scenarios(), st.data())
@EXAMPLES
def test_the_rules_hold_in_any_order_mqtt_delivers(
    case: tuple[dict[str, Any], Any, Any, Any], data: st.DataObject
) -> None:
    """Property 5. The assembly on a bus that keeps only the order BUS.md
    promises ("Order from one publisher") and draws every other: what one app
    sends on one topic to one subscriber stays in order, and nothing else
    does. The lock table's rules and `safe()` hold after every message the
    dispatcher is handed, the invariants hold, and quiescence is still a permanent
    obstacle. A drawn index of 0 is the oldest message, so a counterexample
    shrinks to the fewest delivered out of order (#1043)."""
    doc, layout, roster, scenario = case
    note(fixture_yaml(doc))
    built: list[Assembly] = []

    def after(subscriber: object, topic: str, payload: Payload) -> None:
        # Here rather than on a subscriber to `move_granted`: that one's copy
        # of a grant can arrive several dispatcher steps late, and `safe()`
        # would then read a later state than the grant's (#1047).
        if built and subscriber is built[0].dispatcher:
            state = built[0].dispatcher.state
            assert broken(state.table) == [], f"after {topic} {payload}"
            assert safe(*state_view(state)), f"unsafe state after {topic} {payload}"

    def choose(n: int) -> int:
        return data.draw(st.integers(0, n - 1))

    assembly = build(
        layout,
        roster,
        scenario,
        Incremental,
        K,
        make_bus=lambda clock: InterleavingBus(clock, choose, after),
    )
    built.append(assembly)
    check_invariants(assembly, Incremental)
    assembly.simulator.run(TICK_LIMIT)
    assert broken(assembly.dispatcher.state.table) == []
    assert_quiescence_is_a_permanent_obstacle(assembly)


@given(scenarios())
@settings(deadline=None, max_examples=25)
def test_generated_documents_are_committable_fixtures(
    case: tuple[dict[str, Any], Any, Any, Any],
) -> None:
    """The shrink output is a scenario file: rendered as YAML text it passes
    the same asset-store validation a committed file gets, unchanged."""
    doc, _, _roster, scenario = case
    store = AssetStore(ASSETS)
    assert store.validate_scenario(yaml.safe_load(fixture_yaml(doc))) == scenario
