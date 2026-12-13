"""A scenario run as a replay, not as a seed (#171).

A run is built from a railroad and a person places its trains, so the harness
keeps its file format by standing where the person stands: it publishes one
`tc49/dispatch/placement_wanted` per train, turns the ones the document faces the
other way, presses ON, and feeds the requests in the file's order — every
one of them a topic a browser writes.

What is asserted here is the two halves of AC 5: that the trains arrive
through the gesture and not through a constructor, and that the run the
replay produces is the run the same scenario produced when the apps were
handed the document.
"""

from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest

from tc49.bench.replay import Replay, arrival_ends
from tc49.bench.runner import Assembly, assemble, assemble_live
from tc49.dispatcher import Incremental
from tc49.lib.scenario import TrainSpec
from tests.harness import events, load

SCENARIO = "crossover-yard/meet"


def tick_until(assembly: Assembly, done: Callable[[], bool], limit: int = 60) -> None:
    """The live loop, no waiting, until `done` or the tick limit."""
    ticks = 0

    def stop() -> bool:
        nonlocal ticks
        ticks += 1
        return done() or ticks > limit

    assembly.simulator.run_live(3600.0, sleep=lambda _: None, stop=stop)


def replayed() -> Assembly:
    """A live run over `crossover-yard` — a railroad, its roster, and nothing
    else — with the scenario replayed onto it and run to quiescence."""
    layout, roster, scenario = load(SCENARIO)
    assembly = assemble_live(layout, roster)
    Replay(assembly.bus, scenario)
    tick_until(
        assembly,
        lambda: len(events(assembly.trace, "request_completed")) == 3,
    )
    return assembly


def placement(assembly: Assembly) -> dict[str, Any]:
    return dict(events(assembly.trace, "allocation")[-1]["trains"])


def stable_ids(assembly: Assembly) -> dict[Any, str]:
    """Every id the run minted, keyed to that id with the nonce taken out.

    A replay feeds the file as drags, and a drag's id carries the minting
    process's nonce where the id of one of the scenario's requests does not
    (ADR-0033) — so a replayed run and the document run it is compared against
    here differ in every id by construction, the way they differ in the
    departure end. The train and the ordinal either side of the nonce are what
    the two have to agree on.

    This is not what makes a benchmark reproducible: the harness states its
    nonce (`bench/runner.py`), so two runs of one document already agree id
    for id. It is what lets a run fed as drags be compared with the same run
    fed as the scenario's requests.
    """
    return {
        line["id"]: f"{line['train']}-{str(line['id']).rsplit('-', 1)[-1]}"
        for line in events(assembly.trace, "request_submitted")
    }


def requests(assembly: Assembly) -> list[tuple[Any, ...]]:
    """Each submission minus its departure end: the one field a gesture
    cannot state. A drag on a moving train is composed from facing as it
    stands mid-run, the file states the end its author knew, and the launch
    corrects both to the same origin (#135) — so the ends differ on the wire
    while the runs agree. And minus the nonce, which `stable_ids` says."""
    stable = stable_ids(assembly)
    return [
        (stable[line["id"]], line["train"], tuple(line["dest"]))
        for line in events(assembly.trace, "request_submitted")
    ]


def completions(assembly: Assembly) -> list[str]:
    """The requests that completed, in order, each named as `requests` names
    it."""
    stable = stable_ids(assembly)
    return [stable[line["id"]] for line in events(assembly.trace, "request_completed")]


def test_a_bare_block_becomes_both_of_its_ends() -> None:
    """A page computes its arrival ends from where the drop landed, so a
    gesture always carries ends; the file is allowed to write a block, and the
    expansion happens where the browser's own would."""
    assert arrival_ends(("yard_e",)) == ["yard_e.A", "yard_e.B"]
    assert arrival_ends(("yard_e.A", "dn_w")) == ["yard_e.A", "dn_w.A", "dn_w.B"]


def test_the_replay_places_every_train_through_the_gesture() -> None:
    """Through `placement_wanted`, and not through a constructor: the run
    opens with an empty layout, and each train arrives as a gesture the
    dispatcher answers with `train_placed`."""
    layout, roster, scenario = load(SCENARIO)
    assembly = assemble_live(layout, roster)
    assembly.bus.drain()
    opening = events(assembly.trace, "allocation")[-1]
    assert opening["trains"] == {} and opening["locks"] == {}

    Replay(assembly.bus, scenario)

    wanted = [line["train"] for line in events(assembly.trace, "placement_wanted")]
    assert wanted == list(scenario.trains)
    placed = {
        line["train"]: line["block"] for line in events(assembly.trace, "train_placed")
    }
    assert placed == {train: spec.at for train, spec in scenario.trains.items()}


def test_the_replay_faces_each_train_the_way_the_document_does() -> None:
    """A placement carries no facing — the scheduler gives a train that was
    off the layout `B-to-A` — so a document facing the other way is a
    `reversal_wanted`, which is the correction a person would make (ADR-0019).

    Asserted at the moment the railroad is laid out: the facing in force
    when the first request goes in, the drags after it moving facing as any
    run does.
    """
    layout, roster, scenario = load(SCENARIO)
    assembly = assemble_live(layout, roster)
    Replay(assembly.bus, scenario)

    lines = events(assembly.trace)
    first = next(
        i for i, line in enumerate(lines) if line["event"] == "request_submitted"
    )
    laid_out = [line for line in lines[:first] if line["event"] == "facing"][-1]
    assert laid_out["facing"] == {
        "express_2": "up_e.B-to-A",
        "freight_1": "yard_w.A-to-B",
    }


def test_the_replayed_run_is_the_one_the_document_produced() -> None:
    """The same three requests, minted with the same ids, and the railroad
    ends up standing the same way — against the batch assembly, which is the
    run the scenario produced when the apps were handed the document.

    The departure end is the one thing a gesture cannot state, so it is the
    one field left out of the comparison. That is the difference a browser
    has too.

    The document assembly is given `Incremental` because that is what a live
    run locks with (#165), and the difference under test is how the trains
    arrived — through a gesture or through a constructor — not which locking
    discipline they then ran under. `assemble`'s own default stays the
    `FullRoute` baseline.
    """
    layout, roster, scenario = load(SCENARIO)
    document = assemble(layout, roster, scenario, Incremental)
    document.simulator.run()

    replay = replayed()

    assert requests(replay) == requests(document)
    assert placement(replay) == placement(document)
    assert completions(replay) == completions(document)


def test_a_placement_the_dispatcher_refuses_stops_the_replay() -> None:
    """Dropped in silence is right for a person and wrong for a document
    (ADR-0034): the train would be left off the layout and every request for
    it answered `no_origin`, a run silently unlike the file. The harness says
    so instead."""
    layout, roster, scenario = load(SCENARIO)
    doubled = replace(
        scenario,
        trains={train: TrainSpec("yard_w", "A-to-B") for train in scenario.trains},
    )
    assembly = assemble_live(layout, roster)

    with pytest.raises(ValueError, match="would not stand"):
        Replay(assembly.bus, doubled)
