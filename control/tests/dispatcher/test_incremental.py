"""Incremental locking gated by safe(): issue #27's acceptance criteria."""

from tc49.dispatcher import Incremental
from tc49.dispatcher.dispatch import Request, State
from tc49.dispatcher.locking import Move
from tc49.dispatcher.routing import Route, candidates
from tc49.dispatcher.table import Active, Table
from tc49.lib.layout import Layout
from tc49.lib.scenario import RequestSpec, Scenario, TrainSpec
from tc49.store import AssetStore
from tests.harness import ASSETS, events, load, run, stock


def final_time(trace: str) -> float:
    return float(events(trace)[-1]["time"])


def held_spans(trace: str, resource: str) -> list[tuple[float, float]]:
    """[start, end) spans of simulated seconds during which `resource` was
    locked."""
    spans: list[tuple[float, float]] = []
    start: float | None = None
    for line in events(trace):
        if line["event"] == "lock_granted" and resource in line["resources"]:
            start = line["time"]
        if line["event"] == "lock_released" and resource in line["resources"]:
            assert start is not None
            spans.append((start, line["time"]))
            start = None
    return spans


def overlap(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> bool:
    return any(s1 < e2 and s2 < e1 for s1, e1 in a for s2, e2 in b)


def assert_no_conflicting_transits_overlap(trace: str, layout: Layout) -> None:
    """Trace-wide invariant: two same-connection transits are ever held at
    once only if the connection declares them concurrent."""
    transits = sorted(
        {
            resource
            for line in events(trace, "lock_granted")
            for resource in line["resources"]
            if "." in resource
        }
    )
    for i, a in enumerate(transits):
        for b in transits[i + 1 :]:
            if overlap(held_spans(trace, a), held_spans(trace, b)):
                assert not layout.conflicts(a, b), f"{a} and {b} held at once"


def test_facing_pair_refuses_a_launch_and_quiesces() -> None:
    layout = AssetStore(ASSETS).get("facing-pair")
    assert isinstance(layout, Layout)
    scenario = Scenario(
        "swap",
        "facing-pair",
        {"t_west": TrainSpec("west", "A-to-B"), "t_east": TrainSpec("east", "B-to-A")},
        (
            RequestSpec("t_west", "west.B", ("east.A",)),
            RequestSpec("t_east", "east.A", ("west.B",)),
        ),
    )
    # `run()` returning is quiescence.
    trace = run(layout, stock(t_west=500, t_east=500), scenario, Incremental)
    assert len(events(trace, "request_admitted")) == 2
    assert events(trace, "request_completed") == []
    assert events(trace, "move") == []  # never a collision, never movement
    refusals = events(trace, "grant_refused")
    assert refusals, "both launches must be refused, not deadlocked"
    assert {"resource": "east", "holder": "t_east"} in refusals[0]["obstacles"]


def test_meet_completes_under_incremental_in_no_more_time() -> None:
    layout, _roster, scenario = load("crossover-yard/meet")
    full = run(layout, _roster, scenario)
    incremental = run(layout, _roster, scenario, Incremental)
    completed = {line["id"] for line in events(incremental, "request_completed")}
    assert completed == {"freight_1-1", "express_2-1", "freight_1-2"}
    assert final_time(incremental) <= final_time(full)


def test_concurrent_pair_held_simultaneously_and_undeclared_pairs_never() -> None:
    layout, _roster, _ = load("crossover-yard/meet")
    straights = Scenario(
        "parallel",
        "crossover-yard",
        {"t_up": TrainSpec("up_w", "A-to-B"), "t_dn": TrainSpec("dn_w", "A-to-B")},
        (
            RequestSpec("t_up", "up_w.B", ("up_e.A",)),
            RequestSpec("t_dn", "dn_w.B", ("dn_e.A",)),
        ),
    )
    trace = run(layout, stock(t_up=600, t_dn=600), straights, Incremental)
    assert {line["id"] for line in events(trace, "request_completed")} == {
        "t_up-1",
        "t_dn-1",
    }
    # The declared concurrent pair is held at the same time.
    assert overlap(
        held_spans(trace, "crossover.up_straight"),
        held_spans(trace, "crossover.dn_straight"),
    )
    assert_no_conflicting_transits_overlap(trace, layout)

    crossing = Scenario(
        "crossing",
        "crossover-yard",
        {"t_up": TrainSpec("up_w", "A-to-B"), "t_dn": TrainSpec("dn_w", "A-to-B")},
        (
            RequestSpec("t_up", "up_w.B", ("dn_e.A",)),
            RequestSpec("t_dn", "dn_w.B", ("up_e.A",)),
        ),
    )
    trace = run(layout, stock(t_up=600, t_dn=600), crossing, Incremental)
    assert {line["id"] for line in events(trace, "request_completed")} == {
        "t_up-1",
        "t_dn-1",
    }
    # The undeclared (conflicting) pair is never held at the same time.
    assert not overlap(
        held_spans(trace, "crossover.up_to_dn"),
        held_spans(trace, "crossover.dn_to_up"),
    )
    assert_no_conflicting_transits_overlap(trace, layout)
    refused = events(trace, "grant_refused")
    assert {line["reason"] for line in refused} == {"transit_conflict"}


def test_shared_destination_refusal_names_the_committed_train() -> None:
    # SAFETY.md boundary condition: two active trains committed to the same
    # block can never both appear in a witness ordering, so the second
    # launch is refused unsafe — naming the block and the train already
    # committed to it, though nothing there is locked yet. On reversing-loops-v0 the
    # two trains approach station_a_1 over different connections (blue 2 and
    # the yellow), so nothing else refuses first.
    layout = AssetStore(ASSETS).get("reversing-loops-v0")
    assert isinstance(layout, Layout)
    scenario = Scenario(
        "collide",
        "reversing-loops-v0",
        {
            "t_blue": TrainSpec("station_c_1", "A-to-B"),
            "t_yellow": TrainSpec("station_c_3", "B-to-A"),
        },
        (
            RequestSpec("t_blue", "station_c_1.B", ("station_a_1.A",)),
            RequestSpec("t_yellow", "station_c_3.A", ("station_a_1.A",)),
        ),
    )
    trace = run(layout, stock(t_blue=900, t_yellow=900), scenario, Incremental)
    assert events(trace, "request_completed", rid="t_blue-1")
    refused = events(trace, "grant_refused", rid="t_yellow-1")
    assert refused[0]["reason"] == "unsafe"
    assert refused[0]["obstacles"][0] == {"resource": "station_a_1", "holder": "t_blue"}


def test_route_blindness_is_fixed_by_congestion_aware_costing() -> None:
    # The differential's committed counterexample (#28, property 3), shrunk by
    # Hypothesis: before congestion-aware costing (#33), `Incremental` was a
    # transit SLOWER here, because only `FullRoute`'s up-front locks let t2's
    # launch see t1 across its first candidate. Costing restores that signal
    # from committed routes, so both strategies now steer t2 to the up line
    # at the first candidate and finish together. See the scenario file.
    layout, _roster, scenario = load("crossover-yard/route-blindness")
    full = run(layout, _roster, scenario)
    incremental = run(layout, _roster, scenario, Incremental)
    assert {line["id"] for line in events(full, "request_completed")} == {
        "t1-1",
        "t2-1",
    }
    assert {line["id"] for line in events(incremental, "request_completed")} == {
        "t1-1",
        "t2-1",
    }
    # t1's route congests dn_e — locked under FullRoute, committed under
    # Incremental — so t2's candidate over the up line sorts first for both.
    assert [line["k_tried"] for line in events(full, "route_chosen")] == [1, 1]
    assert [line["k_tried"] for line in events(incremental, "route_chosen")] == [1, 1]
    # Two transits each, run in parallel, the second granted as the head is in:
    # at the default 30 s delays the last head is in 60 simulated seconds in,
    # and its entry sensor clears, and the far sensor reads, two clearing delays
    # after that.
    assert final_time(full) == 120.0
    assert final_time(incremental) == 120.0


def test_transits_are_never_held_across_a_wait() -> None:
    # Lemma 1 made observable: under Incremental every lock grant beyond the
    # startup standing locks is one transit with its far block, atomically,
    # and every release is a block the tail has left, or a transit with
    # whatever of the train is still behind it (#1171).
    layout, _roster, scenario = load("crossover-yard/meet")
    trace = run(layout, _roster, scenario, Incremental)
    for line in events(trace, "lock_granted"):
        resources = line["resources"]
        if line["time"] == 0.0 and len(resources) == 1:
            continue  # a standing lock seeded from the scenario
        assert len(resources) == 2
        assert "." in resources[0] and "." not in resources[1]
    for line in events(trace, "lock_released"):
        resources = line["resources"]
        assert resources == [resources[0]] or "." in resources[-1]


def a_state(layout: Layout, route: Route, locks: dict[str, str]) -> State:
    """One active train, `t`, standing at the head of `route`."""
    request = Request("t-1", "t", f"{route.blocks[0]}.B", (), 0)
    return State(
        layout,
        {"t": 500, "other": 500},
        Table(
            layout,
            dict(locks),
            {"t": route.blocks[0]},
            {"t": Active(request.id, route, 0, None)},
        ),
    )


def a_route(layout: Layout, train: str) -> Route:
    """The first candidate route of at least three blocks that `layout`
    offers from `train`'s standing block, so there is a second increment to
    reach for at all."""
    for block in sorted(layout.blocks):
        for end in ("A", "B"):
            for arrival in sorted(layout.blocks):
                if arrival == block:
                    continue
                for route in candidates(
                    layout,
                    block,
                    f"{block}.{end}",
                    (f"{arrival}.A",),
                    500,
                    4,
                    frozenset(),
                ):
                    if len(route.blocks) >= 3:
                        return route
    raise AssertionError("no route of three blocks in this layout")


def test_a_grant_reaches_one_increment_past_what_it_needs() -> None:
    """Depth two: the grant locks the increment it needs and then the one
    after it, so the train stands with two blocks locked ahead rather than
    one — which is the difference between `caution` and `clear`."""
    layout, _roster, _ = load("reversing-loops-v0/saturation")
    route = a_route(layout, "t")
    state = a_state(layout, route, {route.blocks[0]: "t"})

    move = Incremental(layout, 2).grant("t", state)
    assert isinstance(move, Move)
    assert move.locked == [route.transits[0], route.blocks[1]]
    assert move.ahead == [route.transits[1], route.blocks[2]]


def test_an_unavailable_second_increment_refuses_nothing() -> None:
    """The second increment is asked for, not required. With it held by
    another train the move is granted exactly as before, reporting nothing
    ahead — and reporting nothing ahead is what `caution` means, not an
    error the train has to wait on."""
    layout, _roster, _ = load("reversing-loops-v0/saturation")
    route = a_route(layout, "t")
    state = a_state(layout, route, {route.blocks[0]: "t", route.blocks[2]: "other"})

    move = Incremental(layout, 2).grant("t", state)
    assert isinstance(move, Move)
    assert move.locked == [route.transits[0], route.blocks[1]]
    assert move.ahead == []
    assert state.locks[route.blocks[2]] == "other"


def test_a_route_with_nothing_two_blocks_ahead_reaches_for_nothing() -> None:
    """The last grant of a route has no second increment to ask for, and
    that is not a failure either."""
    layout, _roster, _ = load("reversing-loops-v0/saturation")
    route = a_route(layout, "t")
    short = Route(route.blocks[:2], route.transits[:1])
    state = a_state(layout, short, {short.blocks[0]: "t"})

    move = Incremental(layout, 2).grant("t", state)
    assert isinstance(move, Move)
    assert move.ahead == []


def test_a_grant_over_a_transit_not_yet_locked_locks_it_and_waits_for_it() -> None:
    """`crosser` holds j1 while `mover`, in CE2 on its way from C4 to C2, is
    refused the transit through it, so `mover` holds nothing ahead. Once
    j1 is free, the grant locks that transit and A2 alone and sends no
    `move_granted`; the move, and the increment ahead with it, follow the
    `state/set` row that lists the transit (#1425)."""
    layout, _, _ = load("reversing-loops/positions")
    scenario = Scenario(
        "waits-for-its-points",
        "reversing-loops",
        {"crosser": TrainSpec("A1", "B-to-A"), "mover": TrainSpec("C4", "B-to-A")},
        (
            RequestSpec("crosser", "A1.A", ("CW.A",)),
            RequestSpec("mover", "C4.A", ("C2.A",)),
        ),
    )
    lines = events(run(layout, stock(crosser=250, mover=250), scenario, Incremental))
    transit = "j1.A2_A__CE2_B"

    def mover(event: str) -> list[int]:
        return [
            at
            for at, line in enumerate(lines)
            if line["event"] == event and line.get("train") == "mover"
        ]

    [locked] = [at for at in mover("lock_granted") if transit in lines[at]["resources"]]
    [granted] = [at for at in mover("move_granted") if lines[at]["transit"] == transit]
    listed = next(
        at
        for at, line in enumerate(lines)
        if line["event"] == "set" and transit in line["transits"]
    )

    ahead = [at for at in mover("lock_granted") if locked < at < granted]

    assert lines[locked]["resources"] == [transit, "A2"]
    assert locked < listed < granted
    assert [lines[at]["resources"] for at in ahead] == [["j1.A2_B__CE1_B", "CE1"]]
    assert listed < ahead[0]
