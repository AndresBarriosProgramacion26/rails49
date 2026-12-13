"""Golden numbers for the named scenarios (#31, docs/bench/BENCHMARKS.md).

Golden numbers are viable here, which they usually are not, for a specific
reason: every metric is in **simulated seconds** — the simulator's fixed
delays, never the wall clock — and the determinism property already
guarantees byte-identical traces. A makespan is exactly reproducible on any
machine, so a throughput regression fails CI with a readable diff instead of
going unnoticed.

The goldens were recorded from the first run made *after* the Hypothesis
properties (#28) and the boundary-condition tests (#29) passed, at the
default `k = 2`, and the comparison table was reviewed by the owner before
they were committed. Any later intentional change to a golden states its
reason in the commit.

To re-record after an intended change:

    TC49_REGEN_GOLDENS=1 uv run pytest tests/test_benchmarks.py

then read the diff before committing it.
"""

import json
import os
from pathlib import Path

import pytest

from tc49.bench.cli import bench
from tc49.bench.metrics import Metrics, metrics
from tc49.bench.runner import DEFAULT_K, STRATEGIES, run_scenario
from tc49.bench.sweep import ARRIVALS, station_of
from tc49.dispatcher import Incremental
from tc49.lib.layout import block_of
from tc49.lib.scenario import RequestSpec, Scenario
from tests.harness import ROOT, events, load

EXPECTED = ROOT / "benchmarks" / "expected"

# Both railroads. `reversing-loops` is the one on the bench and carries the claims
# below; `reversing-loops-v0` is frozen and carries only numbers, so that the evidence
# ADR-0006, ADR-0012 and ADR-0029 cite stays reproducible rather than merely
# archived (#161). If a v0 golden ever moves, the dispatcher changed — not the
# railroad.
NAMED_SCENARIOS = [
    "crossover-yard/meet",
    "reversing-loops/meet",
    "reversing-loops/saturation",
    "reversing-loops/obstacle",
    "reversing-loops/flexibility",
    "reversing-loops-v0/meet",
    "reversing-loops-v0/saturation",
    "reversing-loops-v0/obstacle",
    "reversing-loops-v0/flexibility",
]


def summary(m: Metrics) -> dict[str, object]:
    """The golden view of a run: throughput, and why it stopped if it stalled.

    Floats are rounded so the file diffs on a real change rather than on a
    repr, and the rounding is far finer than any regression worth catching.
    """
    return {
        "status": m.status,
        "makespan": m.makespan,
        "seconds": m.seconds,
        "completed": len(m.completed),
        "rejected": len(m.rejected),
        "mean_latency": None if m.mean_latency is None else round(m.mean_latency, 4),
        "max_latency": m.max_latency,
        "mean_utilization": round(m.mean_utilization, 4),
        "moves_per_minute": round(m.moves_per_minute, 4),
        "stalls": [
            {
                "id": s.id,
                "reason": s.reason,
                "resource": s.resource,
                "holder": s.holder,
                "candidates_blocked": s.candidates_blocked,
            }
            for s in m.stalls
        ],
    }


def record(scenario_id: str, k: int = DEFAULT_K) -> dict[str, object]:
    return {
        "scenario": scenario_id,
        "k": k,
        "strategies": {
            name: summary(m) for name, (_, m) in bench(scenario_id, k).items()
        },
    }


def golden_path(scenario_id: str) -> Path:
    return EXPECTED / f"{scenario_id.replace('/', '-')}.json"


@pytest.mark.parametrize("scenario_id", NAMED_SCENARIOS)
def test_named_scenario_matches_its_golden_numbers(scenario_id: str) -> None:
    measured = record(scenario_id)
    path = golden_path(scenario_id)
    if os.environ.get("TC49_REGEN_GOLDENS"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(measured, indent=2) + "\n")
    assert json.loads(path.read_text()) == measured


def test_batch_trace_is_pinned_byte_identical() -> None:
    """The batch loop is the research harness's ground truth: live mode (#69)
    and everything after must leave its traces byte-identical, so one full
    trace is pinned alongside the golden numbers. Regenerate like the goldens,
    with TC49_REGEN_GOLDENS=1, and read the diff before committing it."""
    layout, _roster, scenario = load("crossover-yard/meet")
    trace = run_scenario(layout, _roster, scenario)
    path = EXPECTED / "crossover-yard-meet.trace.jsonl"
    if os.environ.get("TC49_REGEN_GOLDENS"):
        path.write_text(trace)
    assert path.read_text() == trace


def test_incremental_grants_are_pinned_where_nothing_has_failed() -> None:
    """The batch trace above runs `FullRoute`, which never consults `safe()`.
    This pins what `Incremental` grants and refuses over the most contended
    scenario, recorded before `safety_view` learned to leave out a train that
    cannot finish (#1150): with no failure, every active train can finish and
    the search never runs, so not one grant may move. Recorded again when the
    lock table came to follow a train by its sensors (#1171), which moves the
    grants, the search still not running, and when a grant came to wait for
    its transit to be set (#1425). Regenerate like the goldens, with
    TC49_REGEN_GOLDENS=1, and read the diff before committing it."""
    layout, roster, scenario = load("reversing-loops/saturation")
    trace = run_scenario(layout, roster, scenario, Incremental, DEFAULT_K)
    grants = "".join(
        f"{json.dumps(line)}\n"
        for line in events(trace)
        if line["event"] in ("move_granted", "lock_granted", "grant_refused")
    )
    path = EXPECTED / "reversing-loops-saturation.grants.jsonl"
    if os.environ.get("TC49_REGEN_GOLDENS"):
        path.write_text(grants)
    assert path.read_text() == grants


def test_a_two_block_route_is_not_locked_whole_at_its_launch() -> None:
    """`reversing-loops/meet`'s routes are two blocks long: an increment plus
    the one asked for ahead of it (ADR-0029). `FullRoute` locks `south`'s
    whole route at its launch, and `north` is refused the station-A transit
    until `south` has arrived.

    `Incremental` asks for the increment ahead with the first grant, and the
    first grant waits for its transit to be set (#1425). So `north` launches
    in the same sweep as `south`, over a station-A transit that conflicts
    with `south`'s second, and `south` waits in CE1 while `north` crosses.
    The two runs overlap and `Incremental` finishes first.
    """
    results = {name: m for name, (_, m) in bench("reversing-loops/meet").items()}
    baseline, incremental = results["FullRoute"], results["Incremental"]
    assert incremental.makespan is not None and baseline.makespan is not None
    assert incremental.makespan < baseline.makespan


def test_incremental_drains_reversing_loops_saturation_faster() -> None:
    """The headline makespan gap: both strategies complete all eighteen
    workings, and `Incremental` does it in materially less simulated time.

    Re-derived on the railroad on the bench (#161), where the workload is six
    trains rather than five because the station tracks are seven rather than
    six. Under the grant boundary the gap widened with that move, from 24 vs
    20 boundaries on `reversing-loops-v0` to 25 vs 19; the goldens carry today's
    numbers in seconds.
    """
    results = {name: m for name, (_, m) in bench("reversing-loops/saturation").items()}
    for m in results.values():
        assert m.status == "ok"
        assert len(m.completed) == 18
    baseline, incremental = results["FullRoute"], results["Incremental"]
    assert incremental.makespan is not None and baseline.makespan is not None
    assert incremental.makespan < baseline.makespan
    assert incremental.max_latency is not None and baseline.max_latency is not None
    assert incremental.max_latency < baseline.max_latency


def test_saturation_widened_to_six_arrival_ends_leaves_one_working_to_order() -> None:
    """The `|dest| = 6, k = 2` criterion of #33 and #34, met in two steps and
    given back by ADR-0080.

    Before congestion-aware costing (#33) the widened workload stalled
    outright — every train tried `station_c_1` then `station_c_2`, both occupied,
    and the rotation never started (0 of 15 workings, dead at once).
    Costing started the rotation but left it at 11 of 15: the last station-A
    slots went to older trains parking there for good, because no candidate
    ordering can stop an older pending request from taking a free slot.
    That is queue order, and the aging rule (#34) finishes the job — the
    starved through-traffic outranks the fresher final parks once its
    refusals accumulate, and the workload drains under both strategies.
    The committed scenario stays at `|dest| = 2`, the column the sweep
    reads every other against.

    That account is `reversing-loops-v0`'s history and its counts are v0's.
    ADR-0080 retired the aging rule: the waiting requests are a list a person
    orders, and the person is the bound refusal counts were. A batch run has
    nobody to order it, so on the railroad on the bench the widened workload
    completes seventeen of its eighteen workings under both strategies, and
    `t1-3` is left waiting on `C3b`, where a later train parked for good. A
    stall and not a deadlock: no train is part-way along its route.

    Two of the eighteen workings are the track-3 shunt, `C3b` to `C3a`, which
    the rotation cannot avoid — station-C has four station tracks and station-A three,
    so a cycle through all seven has one station-C-to-station-C hop. A shunt has no
    `|dest|` axis: it arrives at `C3a.A`, an end that faces only the other half
    of track 3 and is not a station-to-station arrival end at all. Widening it
    would replace it with ends it cannot mean, turning the shunt into a line
    working and dissolving the rotation this test is about. So the sixteen line
    workings widen and the two shunts are left alone.
    """
    layout, _roster, scenario = load("reversing-loops/saturation")
    line_facing = {end for tracks in ARRIVALS.values() for t in tracks for end in t}

    def widen(req: RequestSpec) -> RequestSpec:
        resolved = {
            end
            for arrival in req.arrivals
            for end in (
                (arrival,) if "." in arrival else (f"{arrival}.A", f"{arrival}.B")
            )
        }
        if not resolved <= line_facing:
            return req  # a shunt; see above
        station = station_of(block_of(req.arrivals[0]))
        return RequestSpec(
            req.train,
            req.depart,
            tuple(end for t in ARRIVALS[station] for end in t),
        )

    widened = Scenario(
        scenario.name,
        scenario.layout,
        scenario.trains,
        tuple(widen(req) for req in scenario.requests),
    )
    assert sum(a is not b for a, b in zip(scenario.requests, widened.requests)) == 16
    for strategy in STRATEGIES.values():
        trace = run_scenario(layout, _roster, widened, strategy, DEFAULT_K)
        m = metrics(trace)
        assert m.status == "stalled"
        assert len(m.completed) == 17
        assert [(stall.id, stall.resource) for stall in m.stalls] == [("t1-3", "C3b")]


def test_the_obstacle_scenario_stalls_and_names_the_obstacle() -> None:
    """`stranded` departs `C3b.A`, which blue 1 alone serves, so the departure
    end fixes the line and the widest arrival set on the layout changes
    nothing. Both strategies stall, and both name the same block and the same
    train.

    Track 3's east end is `C3b.A` and there is no other: `C3a` has no east end,
    and from `C3a.B` the yellow is available, which would dissolve the premise.
    """
    for _, m in bench("reversing-loops/obstacle").values():
        assert m.status == "stalled"
        assert m.makespan is None  # excluded from makespan aggregates
        [stall] = m.stalls
        assert stall.id == "stranded-1"
        assert (stall.resource, stall.holder) == ("CE1", "stock")


def test_flexibility_is_the_difference_between_stalling_and_finishing() -> None:
    """Two station-A -> station-C workings against one obstruction, differing only in
    how many arrival ends each names."""
    for _, m in bench("reversing-loops/flexibility").values():
        assert m.status == "stalled"
        assert m.completed == ("flexible-1",)  # |dest| = 6 finishes
        [stall] = m.stalls
        assert stall.id == "fixed-1"  # |dest| = 1 does not
        assert (stall.resource, stall.holder) == ("C2", "resident")
