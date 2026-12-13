"""What a dispatcher coming back up takes from the run before it (#151).

A restart loses the lock table and no sensor can return it, sensors being
anonymous, so placement has to be seeded before the first sensor event. The
seed used to be the scenario document, which says where the railroad
*started*. Now the broker holds the last picture across the process
(BUS.md, the bus), and the dispatcher finds it waiting on its own state
topic and adopts it.

Adoption is **selective** (#123): placement and the crossing hint are taken,
`locks` and `requests` are not. The lock table is rebuilt one block per train
exactly as a cold start builds it, the queue comes back empty, and no request
id resumes — ADR-0033 is untouched.

It is also **per train** (#164): a collision costs the trains in it and no
others, and what it protects — one train to a block, and no train standing in
a block nothing holds — holds train by train.
"""

from dataclasses import replace
from pathlib import Path
from typing import Any

from tc49.bench.runner import DEFAULT_K, placement
from tc49.dispatcher import Dispatcher, FullRoute
from tc49.dispatcher.dispatch import (
    ALLOCATION,
    ASPECTS,
    Adopted,
    restored,
)
from tc49.lib.bus import InProcessBus, Payload
from tc49.lib.scenario import TrainSpec
from tests.harness import (
    Recording,
    load,
    retaining,
    subscribed_before_publishing,
    train,
)

POWER = "tc49/layout/state/power"
REQUESTS = "tc49/dispatch/request_submitted"

MOVED: dict[str, Any] = {
    "trains": {"express_2": "up_w", "freight_1": "dn_e"},
    "crossing": {},
    "occupied": {},
    "locks": {},
    "requests": [],
}
"""An evening's running: neither train is where the scenario placed it."""


def restarted(
    tmp_path: Path,
    picture: object | None,
    aspects: dict[str, str] | None = None,
    added: dict[str, str] | None = None,
) -> tuple[InProcessBus, Dispatcher, list[Payload]]:
    """A dispatcher on a bus whose file already holds that picture — and the
    aspects the last session left, where a test wants them —
    with everything published on it collected as it goes.

    No picture at all is the first session of all naming a path: a file that
    exists with nothing of the dispatcher's in it, which is a cold start. Any
    other value goes on the topic as it stands, well formed or not: what a
    broker hands back is not the app's to have vetted (#278).

    `added` is stock the scenario has gained since that picture was taken,
    train to starting block: a train no picture can name, which is where a
    collision comes from (#164).
    """
    kept: dict[str, Any] = {} if picture is None else {ALLOCATION: picture}
    if aspects is not None:
        kept[ASPECTS] = {"aspects": aspects}
    layout, roster, scenario = load("crossover-yard/meet")
    if added is not None:
        # Stock the scenario gained, which the railroad owns: on the roster,
        # and placed by the document (ADR-0039).
        roster = replace(
            roster,
            trains={
                **roster.trains,
                **{name: train(600) for name in added},
            },
        )
        scenario = replace(
            scenario,
            trains={
                **scenario.trains,
                **{
                    train: TrainSpec(at=at, facing="B-to-A")
                    for train, at in added.items()
                },
            },
        )
    bus = retaining(kept)
    dispatcher = Dispatcher(
        bus, layout, roster, placement(scenario.trains), FullRoute(layout, DEFAULT_K)
    )
    said: list[Payload] = []
    bus.subscribe(
        "tc49/#", lambda topic, payload: said.append({"event": topic, **payload})
    )
    bus.drain()
    return bus, dispatcher, said


def coherent(dispatcher: Dispatcher) -> None:
    """The invariant every adoption keeps, whatever it took from the picture:
    one train to a block, and the standing lock GLOSSARY.md says every parked
    train always has (#164). A train placed by neither holds nothing, which
    is off the layout and not a fault (ADR-0039)."""
    placed = dispatcher.state.block_of
    assert len(set(placed.values())) == len(placed), "two trains in one block"
    assert dispatcher.state.locks == {block: train for train, block in placed.items()}


def test_placement_is_adopted_in_place_of_the_scenario(tmp_path: Path) -> None:
    """The whole point: the railroad comes back up where it was standing, not
    where the scenario document says it started."""
    _, dispatcher, _ = restarted(tmp_path, MOVED)

    assert dispatcher.state.block_of == {"express_2": "up_w", "freight_1": "dn_e"}
    assert dispatcher.state.locks == {"up_w": "express_2", "dn_e": "freight_1"}


def test_the_standing_locks_are_published_at_the_adopted_blocks(
    tmp_path: Path,
) -> None:
    """One `lock_granted` per train, exactly as the cold start publishes —
    what changes is the block it names."""
    _, _, said = restarted(tmp_path, MOVED)

    granted = {
        line["train"]: line["resources"]
        for line in said
        if line["event"] == "tc49/dispatch/lock_granted"
    }
    assert granted == {"express_2": ["up_w"], "freight_1": ["dn_e"]}


def test_a_train_that_was_crossing_comes_back_crossing(tmp_path: Path) -> None:
    """The placement hint survives with no route behind it: the picture says
    the train is on a transit, and a person is sent to look (#123). Clearing
    it is #154's placement gesture."""
    crossing = {**MOVED, "crossing": {"freight_1": "crossover.dn_straight"}}
    _, dispatcher, said = restarted(tmp_path, crossing)

    assert dispatcher.state.crossing == {"freight_1": "crossover.dn_straight"}
    picture = [line for line in said if line["event"] == ALLOCATION][-1]
    assert picture["crossing"] == {"freight_1": "crossover.dn_straight"}
    assert picture["requests"] == []  # a hint, never a resumed move


def test_the_locks_and_the_queue_are_left_behind(tmp_path: Path) -> None:
    """Everything a restart does *not* restore, in one picture: a lock table
    mid-route and a request in flight. The lock table comes back one block
    per train and the queue comes back empty."""
    running = {
        **MOVED,
        "locks": {"dn_e": "freight_1", "east_ladder.from_dn": "freight_1"},
        "requests": [
            {
                "id": "freight_1-1",
                "train": "freight_1",
                "depart": "yard_w.B",
                "dest": ["yard_e.A"],
                "route": ["dn_e", "east_ladder.from_dn", "yard_e"],
            }
        ],
    }
    _, dispatcher, _ = restarted(tmp_path, running)

    assert dispatcher.state.locks == {"up_w": "express_2", "dn_e": "freight_1"}
    assert dispatcher.pending == ()
    assert dispatcher.state.active == {}


CANCELLED = "tc49/dispatch/request_cancelled"


def test_each_request_the_kept_row_lists_is_cancelled_revoked(
    tmp_path: Path,
) -> None:
    """The requests a restart drops are said to have ended, so whoever
    submitted them stops waiting on them (#1528): one `request_cancelled`
    `revoked` each, in the row's order, ahead of the first allocation row,
    which lists none of them."""
    running = {
        **MOVED,
        "requests": [
            {"id": "freight_1-1", "train": "freight_1", "dest": ["yard_e.A"]},
            {"id": "express_2-1", "train": "express_2", "dest": ["up_e.A"]},
        ],
    }
    _, _, said = restarted(tmp_path, running)

    told = [
        (line["event"], line.get("id"), line.get("reason"))
        for line in said
        if line["event"] in (CANCELLED, ALLOCATION)
    ]
    assert told[:3] == [
        (CANCELLED, "freight_1-1", "revoked"),
        (CANCELLED, "express_2-1", "revoked"),
        (ALLOCATION, None, None),
    ]
    picture = [line for line in said if line["event"] == ALLOCATION][-1]
    assert picture["requests"] == []


def test_a_request_chained_after_a_dropped_one_is_cancelled_too(
    tmp_path: Path,
) -> None:
    """A dropped request has ended as one revoked while it waited has: one
    submitted `after` it before its submitter heard is cancelled `revoked`,
    not rejected as naming no request."""
    running = {
        **MOVED,
        "trains": {"express_2": "up_w", "freight_1": "yard_w"},
        "requests": [
            {"id": "freight_1-1", "train": "freight_1", "dest": ["yard_e.A"]},
        ],
    }
    bus, _, said = restarted(tmp_path, running)
    said.clear()

    bus.publish(
        REQUESTS,
        {
            "id": "freight_1-2",
            "train": "freight_1",
            "depart": None,
            "after": "freight_1-1",
            "dest": ["yard_w.A"],
        },
    )
    bus.drain()

    ended = [
        (line["event"], line["reason"])
        for line in said
        if line.get("id") == "freight_1-2" and "reason" in line
    ]
    assert ended == [(CANCELLED, "revoked")]


def test_no_kept_row_or_no_listed_request_cancels_nothing(tmp_path: Path) -> None:
    """A cold start, and a kept row with no `requests`, have dropped no
    request, so none is cancelled."""
    unlisted = {key: value for key, value in MOVED.items() if key != "requests"}
    for picture in (None, MOVED, unlisted):
        _, _, said = restarted(tmp_path, picture)

        assert [line for line in said if line["event"] == CANCELLED] == [], picture


def test_an_id_the_last_dispatcher_saw_is_admitted_afresh(tmp_path: Path) -> None:
    """`_seen_ids` starts empty, so a scheduler that also restarted and
    re-minted `freight_1-1` is submitting a new request to a new dispatcher.
    ADR-0033 asks for uniqueness and nothing more, and the id is opaque."""
    running = {
        **MOVED,
        "trains": {"express_2": "up_w", "freight_1": "yard_w"},
        "requests": [
            {
                "id": "freight_1-1",
                "train": "freight_1",
                "depart": "yard_w.B",
                "dest": ["yard_e.A"],
            }
        ],
    }
    bus, _, said = restarted(tmp_path, running)
    said.clear()

    bus.publish(
        REQUESTS,
        {
            "id": "freight_1-1",
            "train": "freight_1",
            "depart": "yard_w.B",
            "dest": ["yard_e.A"],
        },
    )
    bus.drain()

    admitted = [
        line["id"] for line in said if line["event"] == "tc49/dispatch/request_admitted"
    ]
    assert admitted == ["freight_1-1"]


def test_a_train_the_scenario_does_not_carry_is_not_adopted(tmp_path: Path) -> None:
    """Stock is the scenario's, so the picture is read for the trains this
    session has and no others. A file left by another railroad names none of
    them and is simply not adopted, rather than half-adopted."""
    stranger = {**MOVED, "trains": {"north": "station_c_2", "freight_1": "dn_e"}}
    _, dispatcher, _ = restarted(tmp_path, stranger)

    assert dispatcher.state.block_of == {"express_2": "up_e", "freight_1": "dn_e"}


def test_a_train_the_scenario_gained_starts_where_the_document_says(
    tmp_path: Path,
) -> None:
    """A train added since the picture was taken is a cold start of one, and
    contests nothing while its block is free: the two trains the picture
    names keep their restored positions beside it."""
    _, dispatcher, _ = restarted(tmp_path, MOVED, added={"local_3": "dn_w"})

    assert dispatcher.state.block_of == {
        "express_2": "up_w",
        "freight_1": "dn_e",
        "local_3": "dn_w",
    }
    coherent(dispatcher)


def test_only_the_colliding_train_gives_up_its_restored_position(
    tmp_path: Path,
) -> None:
    """The picture is taken a train at a time (#164).

    `local_3` was added to the document since the last run, so no picture can
    name it and its starting block is the only answer it has — and that block
    is where the picture stands `freight_1`. The train with a second answer
    is the one that yields: `freight_1` falls back to its own starting block,
    and `express_2`, which the collision has nothing to do with, comes back up
    where the last session left it.
    """
    _, dispatcher, _ = restarted(tmp_path, MOVED, added={"local_3": "dn_e"})

    assert dispatcher.state.block_of == {
        "local_3": "dn_e",  # the document's, the only word for it
        "freight_1": "yard_w",  # the document's, its picture block taken
        "express_2": "up_w",  # the picture's, untouched by the collision
    }
    coherent(dispatcher)


def test_a_train_with_nowhere_left_is_placed_by_neither(tmp_path: Path) -> None:
    """Both answers taken, so the train comes up off the layout (ADR-0039).

    `local_3` takes the block the picture stands `freight_1` in, and the
    picture has meanwhile parked `express_2` in `freight_1`'s own starting
    block — a completed request, which is where the scenario sends it. There
    is nothing left to place `freight_1` in, and standing it in a block
    another train holds is the one thing adoption may not do. The rest of the
    railroad is restored around it, and #153 is what points a person at it.
    """
    parked = {**MOVED, "trains": {"express_2": "yard_w", "freight_1": "dn_e"}}
    _, dispatcher, _ = restarted(tmp_path, parked, added={"local_3": "dn_e"})

    assert dispatcher.state.block_of == {"local_3": "dn_e", "express_2": "yard_w"}
    assert "freight_1" not in dispatcher.state.locks.values()
    coherent(dispatcher)


def test_a_colliding_pair_that_is_the_whole_railroad_ends_at_the_document(
    tmp_path: Path,
) -> None:
    """The picture #151 refused whole, now refused a train at a time — and
    with only two trains on the railroad the answer is the same one.

    `express_2` is what the picture does not name, so its starting block is
    all it has, and the picture stands `freight_1` in exactly that block.
    `freight_1` falls back and there is no third train left holding a
    restored position. What changed is that this is now a consequence of the
    per-train rule rather than a rule of its own.
    """
    stacked = {**MOVED, "trains": {"freight_1": "up_e"}}  # express_2's own block
    _, dispatcher, _ = restarted(tmp_path, stacked)

    assert dispatcher.state.block_of == {"freight_1": "yard_w", "express_2": "up_e"}
    coherent(dispatcher)


def test_the_train_that_falls_back_leaves_its_crossing_hint_behind(
    tmp_path: Path,
) -> None:
    """The hint belongs to the placement it came with: it names the transit
    that placement was consistent with, so a train standing where the
    document says instead is not on it. The hint of a train that kept its
    restored position is untouched — the collision is not its business.
    """
    crossing = {
        **MOVED,
        "crossing": {
            "freight_1": "crossover.dn_straight",
            "express_2": "crossover.up_straight",
        },
    }
    _, dispatcher, _ = restarted(tmp_path, crossing, added={"local_3": "dn_e"})

    assert dispatcher.state.block_of["freight_1"] == "yard_w"
    assert dispatcher.state.crossing == {"express_2": "crossover.up_straight"}


def test_a_train_placed_by_neither_carries_no_crossing_hint(tmp_path: Path) -> None:
    """The same rule for the train nothing places at all: it is standing
    somewhere a person has to find, and naming a transit it was crossing
    would be the picture speaking for a placement that was refused."""
    parked = {
        **MOVED,
        "trains": {"express_2": "yard_w", "freight_1": "dn_e"},
        "crossing": {"freight_1": "crossover.dn_straight"},
    }
    _, dispatcher, _ = restarted(tmp_path, parked, added={"local_3": "dn_e"})

    assert "freight_1" not in dispatcher.state.block_of
    assert dispatcher.state.crossing == {}


def test_the_opening_statement_corrects_a_stale_aspect(tmp_path: Path) -> None:
    """Every state topic the dispatcher writes now has a previous value on
    it, and aspects is one of them.

    The last session was cut off mid-route, so the file shows a signal at
    `caution` for a route no longer restored. Left alone that value stands
    until the first grant phase — a whole boundary, ten seconds of a session
    the operator is reconnecting into — and the panel joining draws a train a
    clear road it has no lock on. So the opening statement says the aspects
    too, beside the standing locks and the picture.
    """
    _, _, said = restarted(tmp_path, MOVED, aspects={"dn_e.B": "caution"})

    shown = [line for line in said if line["event"] == ASPECTS]
    assert shown, "the opening statement said nothing about the signals"
    assert all(set(line["aspects"].values()) == {"stop"} for line in shown)


def test_a_restored_session_routes_nothing_until_the_power_is_on(
    tmp_path: Path,
) -> None:
    """A picture nobody has looked at is not a railroad anyone should be
    granting into: the steel is wherever the last session left it, and the
    file says where it *believed* it was (#154). The railroad comes up `off`
    (ADR-0078), so the dispatcher routes nothing until a person who has
    looked turns the power on, and then routes at once."""
    bus, dispatcher, said = restarted(tmp_path, MOVED)
    bus.publish(
        REQUESTS,
        {"id": "r-1", "train": "freight_1", "depart": "dn_e.A", "dest": ["dn_w.B"]},
    )
    bus.drain()

    assert dispatcher.state.power == "off"
    assert [line for line in said if line["event"].endswith("/request_admitted")]
    assert not [line for line in said if line["event"].endswith("/route_chosen")]

    bus.publish(POWER, {"power": "on"})
    bus.drain()

    assert [line for line in said if line["event"].endswith("/route_chosen")]


def test_a_retained_value_that_states_no_picture_is_a_cold_start(
    tmp_path: Path,
) -> None:
    """A retained value is a payload like any other and rule 4 exempts no
    payload for having once been the dispatcher's own: what is waiting on a
    broker that outlived the app can be hand-edited (#278). Every one of these raised an `AttributeError` out of the
    constructor while the picture was subscripted — not a dropped frame but
    an app that does not start at all, and at the moment this value exists
    for.

    So the dispatcher starts as a cold start does: every train where the
    document says, the lock table one block per train, the queue empty.
    Refusing to start recovers nothing and tells a person less.
    """
    unreadable: list[object] = [
        "nonsense",  # not an object at all
        ["up_w"],  # nor a list of anything
        {},  # nothing said about anything
        {**MOVED, "trains": "up_w"},  # a value where the map belongs
        {**MOVED, "trains": ["express_2"]},  # the trains without their blocks
        {**MOVED, "crossing": "crossover.dn_straight"},
        {**MOVED, "crossing": ["freight_1"]},
    ]
    for picture in unreadable:
        _, dispatcher, _ = restarted(tmp_path, picture)

        assert dispatcher.state.block_of == {
            "express_2": "up_e",
            "freight_1": "yard_w",
        }, picture
        assert dispatcher.state.crossing == {}, picture
        assert dispatcher.pending == (), picture
        coherent(dispatcher)


def test_a_train_the_picture_names_unreadably_loses_only_itself(
    tmp_path: Path,
) -> None:
    """Each map is read one train at a time, as the retained facing is: the
    whole of a session's placement is in this one value, and dropping all of
    it for one entry would cold-start every train the good entries name
    (#278). `freight_1` falls back to the document, `express_2` comes back up
    where the last session left it, and the same rule empties the crossing
    hint of the train whose own hint could not be read."""
    damaged = {
        **MOVED,
        "trains": {"express_2": "up_w", "freight_1": 7},
        "crossing": {"express_2": "crossover.up_straight", "freight_1": None},
    }
    _, dispatcher, _ = restarted(tmp_path, damaged)

    assert dispatcher.state.block_of == {"express_2": "up_w", "freight_1": "yard_w"}
    assert dispatcher.state.crossing == {"express_2": "crossover.up_straight"}
    coherent(dispatcher)


def test_it_subscribes_before_it_publishes_anything() -> None:
    """The opening rows go out with the subscriptions already live.

    `state/moving` is what a client waits for to learn the dispatcher is up,
    so a gesture — a request, a cancel, a placement — can arrive the instant after
    it. Over a broker a publish is asynchronous where a subscribe waits to be
    acknowledged, so publishing first opens a window a round trip wide in
    which that gesture is dropped, and an event is not retained so nothing
    replays it. In one process the window has no width, which is why the
    order went unnoticed until the apps ran against a real broker.
    """
    layout, roster, scenario = load("crossover-yard/meet")
    bus = Recording()
    Dispatcher(
        bus, layout, roster, placement(scenario.trains), FullRoute(layout, DEFAULT_K)
    )
    subscribed_before_publishing(bus)


# -- a picture kept through a rebuild under the same name (ADR-0071) ---------


def rebuilt(blocks: dict[str, int]) -> Adopted:
    """What a run an operator drives — no cold placement — takes from
    `MOVED` once the railroad is rebuilt with the drawing's blocks replaced
    by `blocks`: the picture was kept through the rebuild, and the drawing
    it was taken against may since have lost a block or shortened one."""
    layout, roster, _ = load("crossover-yard/meet")
    return restored(MOVED, replace(layout, blocks=blocks), roster, {})


def test_a_pictured_train_whose_block_exists_and_fits_is_placed() -> None:
    adopted = rebuilt({"up_w": 3200, "dn_e": 3200})

    assert adopted.standing == {"express_2": "up_w", "freight_1": "dn_e"}


def test_a_pictured_train_whose_block_is_gone_comes_up_off_the_layout() -> None:
    adopted = rebuilt({"up_w": 3200})

    assert adopted.standing == {"express_2": "up_w"}


def test_a_pictured_train_longer_than_its_block_comes_up_in_it() -> None:
    """`freight_1` is 1100 long and `dn_e` is cut to 1000: the picture says
    where the train stands, and length is not judged (#1597)."""
    adopted = rebuilt({"up_w": 3200, "dn_e": 1000})

    assert adopted.standing == {"express_2": "up_w", "freight_1": "dn_e"}
    assert adopted.unfit == {}


def test_a_restart_stands_a_train_in_a_block_shorter_than_it() -> None:
    layout, roster, _ = load("crossover-yard/meet")
    bus = retaining({ALLOCATION: MOVED})
    shortened = replace(layout, blocks={"up_w": 3200, "dn_e": 1000})

    dispatcher = Dispatcher(bus, shortened, roster, {}, FullRoute(shortened, DEFAULT_K))

    assert dispatcher.state.block_of == {"express_2": "up_w", "freight_1": "dn_e"}


def test_a_train_left_off_carries_no_crossing_hint() -> None:
    layout, roster, _ = load("crossover-yard/meet")
    crossing = {**MOVED, "crossing": {"freight_1": "crossover.dn_straight"}}

    adopted = restored(crossing, replace(layout, blocks={"up_w": 3200}), roster, {})

    assert adopted.crossing == {}


def test_a_pictured_train_the_roster_lacks_is_dropped_on_a_rebuild() -> None:
    layout, roster, _ = load("crossover-yard/meet")
    picture = {**MOVED, "trains": {**MOVED["trains"], "ghost": "up_e"}}

    adopted = restored(picture, layout, roster, {})

    assert adopted.standing == {"express_2": "up_w", "freight_1": "dn_e"}


def test_a_train_left_off_is_returned_with_its_block_and_why() -> None:
    """#709: what the dispatcher lists on `state/unfit`."""
    assert rebuilt({"up_w": 3200}).unfit == {"freight_1": ("dn_e", "gone")}


def test_a_train_its_cold_placement_stands_elsewhere_is_not_left_off() -> None:
    """The harness's batch loop falls back to the document, so nothing came
    off the layout for a person to place."""
    layout, roster, scenario = load("crossover-yard/meet")
    blocks = {block: at for block, at in layout.blocks.items() if block != "dn_e"}

    adopted = restored(
        MOVED, replace(layout, blocks=blocks), roster, placement(scenario.trains)
    )

    assert "freight_1" in adopted.standing
    assert adopted.unfit == {}
