"""The scheduler seam: submission, ids, expansion, exhaustion, facing, gestures."""

from typing import cast

from tc49.bench.runner import facing as seed
from tc49.lib.bus import InProcessBus, Payload
from tc49.lib.clock import Clock
from tc49.lib.layout import FACINGS, Layout
from tc49.lib.scenario import RequestSpec, TrainSpec
from tc49.scheduler import Scheduler
from tests.harness import Recording, load, retaining, subscribed_before_publishing

NONCE = "n0nce"  # what this suite's schedulers mint drag ids from


def yard() -> Layout:
    """crossover-yard, the railroad the trains below stand on: the
    scheduler reads a layout to keep facing, and nothing else."""
    layout, _roster, _ = load("crossover-yard/meet")
    return layout


def reversing_loops() -> Layout:
    """The railroad on the bench, which the yard is not: it is the one drawn
    here with a reversing loop, and facing out and back through one is a
    question only it can be asked."""
    layout, _roster, _ = load("reversing-loops/meet")
    return layout


TWO_TRAINS = {
    "freight_1": TrainSpec("yard_w", "A-to-B"),
    "express_2": TrainSpec("up_e", "B-to-A"),
}
"""Where a document stands the two trains. The scheduler is never handed the
document: the harness reads a scenario into a facing seed and its requests, and
those two are all that reaches here (bench/runner.py, ADR-0036)."""

REQUESTS = (
    RequestSpec("freight_1", "yard_w.B", ("yard_e",)),
    RequestSpec("express_2", "up_e.A", ("yard_w.B",)),
    RequestSpec("freight_1", "yard_e.A", ("yard_w",)),
)


def seeded(trains: dict[str, TrainSpec] | None = None) -> dict[str, str]:
    """That placement as the facing seed the scheduler takes."""
    return seed(TWO_TRAINS if trains is None else trains)


def collect(bus: InProcessBus, topic_filter: str) -> list[tuple[str, Payload]]:
    """Each frame on the filter, in order. A facing row the scheduler
    publishes is checked as it arrives: its two maps name the same trains
    (#1510). The row a test left retained is not the scheduler's."""
    seen: list[tuple[str, Payload]] = []
    retained = bus.last_values.get(FACING)

    def heard(topic: str, payload: Payload) -> None:
        if topic == FACING and payload is not retained:
            assert set(payload["facing"]) == set(payload["leading"]), payload
        seen.append((topic, payload))

    bus.subscribe(topic_filter, heard)
    return seen


def test_submits_the_scenarios_requests_in_order_with_deterministic_ids() -> None:
    bus = InProcessBus(Clock())
    seen = collect(bus, "tc49/dispatch/request_submitted")
    Scheduler(bus, yard(), seeded(), requests=REQUESTS)

    bus.drain()
    assert [p for _, p in seen] == [
        {
            "id": "freight_1-1",
            "train": "freight_1",
            "depart": "yard_w.B",
            "dest": ["yard_e.A", "yard_e.B"],
        },
        {
            "id": "express_2-1",
            "train": "express_2",
            "depart": "up_e.A",
            "dest": ["yard_w.B"],
        },
        {
            "id": "freight_1-2",
            "train": "freight_1",
            "depart": "yard_e.A",
            "dest": ["yard_w.A", "yard_w.B"],
        },
    ]


def test_exhausted_set_when_the_last_request_is_out() -> None:
    bus = InProcessBus(Clock())
    seen = collect(bus, "tc49/schedule/state/exhausted")
    Scheduler(bus, yard(), seeded(), REQUESTS)

    bus.drain()
    # Stamped by the binding that published it, the run clock reading zero
    # here: every state payload carries `at` and no event payload does (#240).
    assert [p for _, p in seen] == [{"at": 0.0, "exhausted": True}]
    bus.drain()
    assert len(seen) == 1  # set once, not republished


def test_a_scheduler_given_no_requests_is_exhausted_at_once() -> None:
    bus = InProcessBus(Clock())
    seen = collect(bus, "tc49/schedule/state/exhausted")
    Scheduler(bus, yard(), seeded())

    bus.drain()
    assert [p for _, p in seen] == [{"at": 0.0, "exhausted": True}]


def test_a_run_given_no_requests_submits_nothing() -> None:
    """Which sources a run has is configuration (ADR-0036): a run an
    operator drives has the same scheduler with no requests from a scenario
    at all, and the first gesture's id is still `<train>-1`."""
    bus = InProcessBus(Clock())
    seen = collect(bus, "tc49/dispatch/request_submitted")
    Scheduler(bus, yard(), seeded())

    bus.drain()
    assert seen == []


FACING = "tc49/schedule/state/facing"


def test_the_documents_placement_is_the_first_facing() -> None:
    """A train that has never moved has no other source for a direction
    arrow, which is why the topic survives the scheduler leaving the browser
    (ADR-0036)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded(), REQUESTS)
    bus.drain()
    assert [p["facing"] for _, p in seen] == [
        {"express_2": "up_e.B-to-A", "freight_1": "yard_w.A-to-B"}
    ]


def test_a_retained_facing_is_adopted_in_place_of_the_placement() -> None:
    """A restart: the scheduler finds its own state topic already carrying
    facing, held for it by the broker, and takes it (#123). The document's
    placement is the cold start's seed and nothing more."""
    bus = retaining(
        {
            FACING: {
                "facing": {"freight_1": "dn_e.B-to-A"},
                "leading": {"freight_1": "head"},
            }
        }
    )
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded(), REQUESTS)
    bus.drain()

    # `express_2` is not in the retained map, so it falls back to its
    # placement: a train added to the document since the last run is a cold
    # start of one.
    assert seen[-1][1]["facing"] == {
        "express_2": "up_e.B-to-A",
        "freight_1": "dn_e.B-to-A",
    }


def test_a_facing_that_is_a_bare_end_letter_is_refused() -> None:
    """A retained row carrying `dn_e.A` names an end and no run at all
    (#241). It is dropped rather than guessed at — reading it as `A-to-B`
    would turn the train round — and `freight_1` falls back to the placement
    the document gives it."""
    bus = retaining(
        {FACING: {"facing": {"freight_1": "dn_e.A"}, "leading": {"freight_1": "head"}}}
    )
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded(), REQUESTS)
    bus.drain()

    assert facing(seen) == {
        "express_2": "up_e.B-to-A",
        "freight_1": "yard_w.A-to-B",
    }


def test_a_retained_value_that_states_no_facing_map_is_a_cold_start() -> None:
    """A retained value is a payload like any other, and rule 4 exempts no
    payload for having once been the scheduler's own: what is waiting on a
    broker that outlived the app can be hand-edited (#277). The first three
    raised out of the constructor while the value was subscripted, which is
    worse than a dropped frame — the app did not start at all. The scheduler starts as a cold start does instead,
    holding the seed its constructor was given, because a value it cannot
    read tells it nothing and refusing to start tells a person even less."""
    unreadable: list[object] = [
        "nonsense",  # not an object at all
        {"facing": "nonsense"},  # a value where the map belongs
        {"facing": ["freight_1"]},  # the trains without their facings
        {},  # nothing said about facing
    ]
    for retained in unreadable:
        bus = retaining({FACING: cast(Payload, retained)})
        seen = collect(bus, FACING)
        Scheduler(bus, yard(), seeded(), REQUESTS)
        bus.drain()

        assert facing(seen) == {
            "express_2": "up_e.B-to-A",
            "freight_1": "yard_w.A-to-B",
        }, retained


def test_a_train_the_retained_map_states_unreadably_loses_only_itself() -> None:
    """The map is read one train at a time: the whole run's facing is in
    this one value, so dropping all of it for one entry would cold-start
    every train the good entries name (#277). `freight_1` falls back to its
    placement, and `express_2` is adopted as it always was."""
    bus = retaining(
        {
            FACING: {
                "facing": {"freight_1": 7, "express_2": "dn_e.A-to-B"},
                "leading": {"freight_1": "head", "express_2": "head"},
            }
        }
    )
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded(), REQUESTS)
    bus.drain()

    assert facing(seen) == {
        "express_2": "dn_e.A-to-B",
        "freight_1": "yard_w.A-to-B",
    }


def test_a_train_only_the_old_spelling_names_comes_up_with_no_facing() -> None:
    """The same refusal where there is no placement under it: a train a hand
    put on the rails last run is not held at all this one, and its drags
    are uncomposable until it is placed again (SYSTEM.md, ADR-0039). A
    guessed facing would send it the wrong way the first time it is asked to
    move."""
    bus = retaining(
        {FACING: {"facing": {"shunter": "up_w.B"}, "leading": {"shunter": "head"}}}
    )
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())
    bus.drain()

    assert "shunter" not in facing(seen)

    placed(bus, {"train": "shunter", "block": "up_w"})
    assert facing(seen)["shunter"] == "up_w.B-to-A"


ALLOCATION = "tc49/dispatch/state/allocation"


def recorded(
    bus: InProcessBus, train: str, block: str, crossing: str | None = None
) -> None:
    """The dispatcher's allocation naming `train` in `block`, and crossing
    `crossing` out of it where one is given."""
    bus.publish(
        ALLOCATION,
        {
            "trains": {train: block},
            "crossing": {} if crossing is None else {train: crossing},
            "occupied": {},
            "locks": {},
            "requests": [],
        },
    )
    bus.drain()


def test_a_granted_move_turns_the_train_away_from_the_end_it_entered() -> None:
    """`move_granted` carries the transit and the block entered, never the
    end entered through, so the layout is what says which ends the transit
    joins: `to_dn` joins dn_w.A to yard_w.B, so a train granted into dn_w
    comes in through A and faces A-to-B."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded(), REQUESTS)
    bus.publish(
        "tc49/dispatch/move_granted",
        {
            "id": "freight_1-1",
            "train": "freight_1",
            "transit": "west_ladder.to_dn",
            "into": "dn_w",
            "aspect": "clear",
        },
    )
    recorded(bus, "freight_1", "dn_w")
    assert seen[-1][1]["facing"]["freight_1"] == "dn_w.A-to-B"


def test_a_train_seeded_into_a_terminal_block_keeps_the_run_it_was_given() -> None:
    """`yard_w.A` is the buffer. A train seeded facing B-to-A there has its
    nose at the buffer, and the seed says so unchanged (#1489)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(
        bus, yard(), seeded(TWO_TRAINS | {"freight_1": TrainSpec("yard_w", "B-to-A")})
    )
    bus.drain()
    assert seen[-1][1]["facing"]["freight_1"] == "yard_w.B-to-A"


def test_a_granted_move_nose_first_into_a_terminal_block_faces_the_buffer() -> None:
    """`to_dn` joins dn_w.A to yard_w.B, so a train granted nose-first into
    yard_w comes in through B and its nose points at `yard_w.A`, the buffer:
    B-to-A (#1489)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())
    bus.publish(
        "tc49/dispatch/move_granted",
        {
            "id": "express_2-1",
            "train": "express_2",
            "transit": "west_ladder.to_dn",
            "into": "yard_w",
            "aspect": "clear",
        },
    )
    recorded(bus, "express_2", "yard_w")
    assert seen[-1][1]["facing"]["express_2"] == "yard_w.B-to-A"


def chose(bus: InProcessBus, request: str, route: list[str]) -> None:
    bus.publish(
        "tc49/dispatch/route_chosen", {"id": request, "route": route, "k_tried": 1}
    )
    bus.drain()


def granted(bus: InProcessBus, train: str, transit: str, into: str) -> None:
    bus.publish(
        "tc49/dispatch/move_granted",
        {
            "id": f"{train}-1",
            "train": train,
            "transit": transit,
            "into": into,
            "aspect": "clear",
        },
    )
    bus.drain()


def arrived(bus: InProcessBus, train: str, transit: str, into: str) -> None:
    """A grant, and the allocation that records the train in the block it
    entered: the whole of a move as the scheduler reads one (#1025)."""
    granted(bus, train, transit, into)
    recorded(bus, train, into)


def test_a_route_out_of_the_end_the_train_faces_moves_the_arrow_on_arrival() -> None:
    """Committing to a route is a plan; facing is a fact about the stock, and
    it moves when the train does (ADR-0019, #295). `express_2` stands in
    `up_e` facing B-to-A and its request departs by A, the end it faces: the
    arrow stays where it is until the move lands, and the move is what turns
    it away from the end entered."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded(), REQUESTS)
    bus.drain()  # express_2-1 goes out, so the scheduler knows whose route it is
    published = len(seen)

    chose(bus, "express_2-1", ["up_e", "crossover.up_straight", "up_w"])
    assert len(seen) == published
    assert seen[-1][1]["facing"]["express_2"] == "up_e.B-to-A"

    arrived(bus, "express_2", "crossover.up_straight", "up_w")
    assert seen[-1][1]["facing"]["express_2"] == "up_w.B-to-A"


def test_a_route_out_of_the_other_end_moves_no_arrow() -> None:
    """The bug this closes before it can bite (#295). A request may depart
    against facing — ADR-0019 makes facing a scheduler discipline, not a
    system invariant — and `up_e.B` is the end `express_2`'s tail stands at.
    Recording that departure would say the train turned around while nothing
    touched it, which is a train driven backwards down the track once
    `layout` reads the same value."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded(), REQUESTS)
    bus.drain()
    published = len(seen)

    chose(bus, "express_2-1", ["up_e", "east_ladder.from_up", "yard_e"])
    assert len(seen) == published
    assert seen[-1][1]["facing"]["express_2"] == "up_e.B-to-A"


def test_a_propelled_train_faces_the_end_it_entered_through() -> None:
    """A train pushed out of the end its nose points away from enters the
    next block tail-first, so its nose points *at* the end it came in by.

    `shunter` stands in `up_w` facing B-to-A — nose at `up_w.A` — and is
    propelled out of `up_w.B` over the crossover into `up_e`, entering
    through `up_e.A`. Faced away from that end it would read `up_e.A-to-B`,
    a train that turned around in a strict pass-through (ADR-0001)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded({"shunter": TrainSpec("up_w", "B-to-A")}))

    arrived(bus, "shunter", "crossover.up_straight", "up_e")
    assert seen[-1][1]["facing"]["shunter"] == "up_e.B-to-A"


def test_a_propelled_train_keeps_its_nose_direction_across_two_blocks() -> None:
    """Routes are strict pass-throughs, so the answer is the same for every
    move of one route and nothing has to be remembered between them: each
    arrival is read against the facing the one before it left (#295).

    `shunter` is pushed west to east the whole way — `up_w`, `up_e`, then the
    yard — and its nose points at the `A` end of each block it stands in."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded({"shunter": TrainSpec("up_w", "B-to-A")}))

    arrived(bus, "shunter", "crossover.up_straight", "up_e")
    assert seen[-1][1]["facing"]["shunter"] == "up_e.B-to-A"
    arrived(bus, "shunter", "east_ladder.from_up", "yard_e")
    assert seen[-1][1]["facing"]["shunter"] == "yard_e.B-to-A"


def test_a_propelled_train_into_a_terminal_block_faces_the_end_it_entered() -> None:
    """`shunter` is propelled out of `dn_w.A` into `yard_w` through
    `yard_w.B`, tail first, so its nose points at `yard_w.B`."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded({"shunter": TrainSpec("dn_w", "A-to-B")}))

    arrived(bus, "shunter", "west_ladder.to_dn", "yard_w")
    assert seen[-1][1]["facing"]["shunter"] == "yard_w.A-to-B"


def test_a_route_out_and_back_through_a_reversing_loop_turns_the_train() -> None:
    """station-A's `CW.A` joins both `A1.A` and `A1.B` — a reversing loop's
    signature — so a train that runs out of `CW` and back into it comes home
    the other way round. Nose-first both moves, and the pass-through rule
    alone gives the reversal: nothing about #295 touches it."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(
        bus,
        reversing_loops(),
        seed({"shunter": TrainSpec("CW", "B-to-A")}),
    )

    arrived(bus, "shunter", "j1.A1_A__CW_A", "A1")
    assert seen[-1][1]["facing"]["shunter"] == "A1.A-to-B"
    arrived(bus, "shunter", "j1.A1_B__CW_A", "CW")
    assert seen[-1][1]["facing"]["shunter"] == "CW.A-to-B"


def test_a_grant_moves_no_arrow_until_the_allocation_records_the_arrival() -> None:
    """A grant is permission, and the train is still where it was: its nose
    is at the signal the grant cleared, and the throttle reads that signal off
    the facing (#1025). The facing moves when the dispatcher records the
    train in the block it entered, and not while the allocation goes on
    naming it in the block it is crossing out of (ADR-0019)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded(), REQUESTS)
    bus.drain()
    published = len(seen)

    granted(bus, "freight_1", "west_ladder.to_dn", "dn_w")
    recorded(bus, "freight_1", "yard_w", crossing="west_ladder.to_dn")
    assert len(seen) == published
    assert facing(seen)["freight_1"] == "yard_w.A-to-B"

    recorded(bus, "freight_1", "dn_w", crossing="west_ladder.to_dn")
    assert facing(seen)["freight_1"] == "dn_w.A-to-B"


def test_a_grant_ahead_of_the_arrival_before_it_is_read_from_that_arrival() -> None:
    """A move that ends on its arrival grants the next one in the same sweep,
    and the grant is published before the allocation that records the
    arrival. The second move starts from where the first ends, so it is read
    against the facing the first was kept, and each is taken up as the
    allocation names the train in its block. `shunter` is propelled the whole
    way, its nose at the `A` end of each block."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded({"shunter": TrainSpec("up_w", "B-to-A")}))

    granted(bus, "shunter", "crossover.up_straight", "up_e")
    granted(bus, "shunter", "east_ladder.from_up", "yard_e")
    assert facing(seen)["shunter"] == "up_w.B-to-A"

    recorded(bus, "shunter", "up_e", crossing="east_ladder.from_up")
    assert facing(seen)["shunter"] == "up_e.B-to-A"
    recorded(bus, "shunter", "yard_e")
    assert facing(seen)["shunter"] == "yard_e.B-to-A"


def test_a_kept_facing_is_dropped_when_the_train_is_taken_off() -> None:
    """A train taken off the layout mid-move makes no arrival: placed again
    where the move was going, it faces the way the placement says and not the
    way the move would have left it."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())

    granted(bus, "freight_1", "west_ladder.to_dn", "dn_w")
    announce(bus, "train_removed", {"train": "freight_1"})
    placed(bus, {"train": "freight_1", "block": "dn_w"})
    assert facing(seen)["freight_1"] == "dn_w.B-to-A"

    recorded(bus, "freight_1", "dn_w")
    assert facing(seen)["freight_1"] == "dn_w.B-to-A"


def test_a_kept_facing_is_dropped_when_the_train_is_placed() -> None:
    """The same for a train a person places again without taking it off: the
    placement is where it stands, and the move it was granted is over."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())

    granted(bus, "freight_1", "west_ladder.to_dn", "dn_w")
    placed(bus, {"train": "freight_1", "block": "dn_w"})
    assert facing(seen)["freight_1"] == "dn_w.A-to-B"
    reversal(bus, {"train": "freight_1"})
    assert facing(seen)["freight_1"] == "dn_w.B-to-A"

    recorded(bus, "freight_1", "dn_w")
    assert facing(seen)["freight_1"] == "dn_w.B-to-A"


def test_a_reversal_is_dropped_under_a_move_not_yet_taken_up() -> None:
    """Between the grant and the arrival the train is moving whether or not a
    request is still in flight, and the kept facing would land over the
    flip."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())

    granted(bus, "freight_1", "west_ladder.to_dn", "dn_w")
    reversal(bus, {"train": "freight_1"})
    assert facing(seen)["freight_1"] == "yard_w.A-to-B"

    recorded(bus, "freight_1", "dn_w")
    reversal(bus, {"train": "freight_1"})
    assert facing(seen)["freight_1"] == "dn_w.B-to-A"


def test_a_restart_reads_the_kept_facing_off_a_retained_crossing() -> None:
    """The grant went by before this process existed, so a restart has no
    kept facing: it reads one off the transit the retained allocation says
    the train is crossing, against the facing it adopted, by the rule a grant
    is read by (#1025)."""
    bus = retaining(
        {
            FACING: {
                "facing": {"freight_1": "yard_w.A-to-B"},
                "leading": {"freight_1": "head"},
            },
            ALLOCATION: {
                "trains": {"freight_1": "yard_w"},
                "crossing": {"freight_1": "west_ladder.to_dn"},
                "occupied": {},
                "locks": {},
                "requests": [],
            },
        }
    )
    seen = collect(bus, FACING)
    Scheduler(bus, yard())
    bus.drain()
    assert facing(seen)["freight_1"] == "yard_w.A-to-B"

    recorded(bus, "freight_1", "dn_w")
    assert facing(seen)["freight_1"] == "dn_w.A-to-B"


def test_an_allocation_that_cannot_be_read_keeps_the_facing_kept() -> None:
    """Read through `lib.payload` like every frame on the filter (#259): one
    that states no allocation records no arrival, and the next honest one
    still does."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())

    granted(bus, "freight_1", "west_ladder.to_dn", "dn_w")
    unreadable: list[object] = [
        "dn_w",  # not an object at all
        {"trains": {"freight_1": "dn_w"}},  # no crossing
        {"crossing": {}},  # no trains
    ]
    for payload in unreadable:
        announce(bus, "state/allocation", payload)
    assert facing(seen)["freight_1"] == "yard_w.A-to-B"

    recorded(bus, "freight_1", "dn_w")
    assert facing(seen)["freight_1"] == "dn_w.A-to-B"


def test_facing_is_published_only_when_it_moves() -> None:
    """Last-value-wins, and every view redraws on it: republishing the same
    map on every dispatch event would be a line in the trace per grant."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded(), REQUESTS)
    bus.drain()
    bus.publish("tc49/dispatch/request_admitted", {"id": "freight_1-1", "dest": []})
    bus.publish(
        "tc49/dispatch/route_chosen",
        {"id": "freight_1-1", "route": ["yard_w"], "k_tried": 0},
    )
    bus.drain()
    assert len(seen) == 1


LOOP_ROUTE = ["CW", "j1.A1_A__CW_A", "A1", "j1.A1_B__CE1_B", "CE1"]
"""Two transits on the bench railroad: out of `CW.A` into `A1.A`, then out of
`A1.B` into `CE1.B`. Both blocks entered have a second end, so a train that
ran nose-first and one that was propelled come to face opposite ways."""


def without_sensors(
    bus: InProcessBus, request: str, train: str, route: list[str]
) -> None:
    """A request run on a railroad without sensors, as the scheduler reads
    it: announced, its route chosen, and completed when a person says the
    train has arrived. No move is granted and no allocation names the train
    anywhere (#1314)."""
    announce(bus, "request_submitted", {"id": request, "train": train})
    chose(bus, request, route)
    announce(bus, "request_completed", {"id": request})


def test_a_request_completed_with_no_move_faces_away_from_the_end_entered() -> None:
    """`shunter` stands in `CW` facing B-to-A, nose at `CW.A`, and leaves by
    that end. Nose-first the whole way, it enters `CE1` through `CE1.B` and
    faces away from it (#1317)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(
        bus,
        reversing_loops(),
        seed({"shunter": TrainSpec("CW", "B-to-A")}),
    )

    without_sensors(bus, "shunter-1", "shunter", LOOP_ROUTE)
    assert facing(seen)["shunter"] == "CE1.B-to-A"


def test_a_request_completed_with_no_move_propelled_faces_the_end_entered() -> None:
    """The same route with `shunter` facing A-to-B, so it leaves `CW` by the
    end its tail stands at. Propelled the whole way, it enters `CE1` through
    `CE1.B` tail-first and its nose points at that end."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(
        bus,
        reversing_loops(),
        seed({"shunter": TrainSpec("CW", "A-to-B")}),
    )

    without_sensors(bus, "shunter-1", "shunter", LOOP_ROUTE)
    assert facing(seen)["shunter"] == "CE1.A-to-B"


def test_a_request_completed_with_no_move_into_a_terminal_block() -> None:
    """`express_2` leaves `up_e` nose-first by `up_e.A`, through `up_w` and
    into `yard_w` through `yard_w.B`, so its nose points at `yard_w.A`, the
    buffer (#1489)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())

    without_sensors(
        bus,
        "express_2-1",
        "express_2",
        ["up_e", "crossover.up_straight", "up_w", "west_ladder.to_up", "yard_w"],
    )
    assert facing(seen)["express_2"] == "yard_w.B-to-A"


def test_a_route_chosen_alone_publishes_no_facing() -> None:
    """Committing to a route is a plan (ADR-0019): only the request's
    completion says the train ran it."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(
        bus,
        reversing_loops(),
        seed({"shunter": TrainSpec("CW", "B-to-A")}),
    )
    bus.drain()
    published = len(seen)

    announce(bus, "request_submitted", {"id": "shunter-1", "train": "shunter"})
    chose(bus, "shunter-1", LOOP_ROUTE)
    assert len(seen) == published


def test_a_request_completed_after_its_moves_publishes_no_facing() -> None:
    """A run followed by sensors: each move granted and taken up when the
    allocation names the train in the block entered. The facing already
    names the route's last block when the request completes. Propelled, so
    running the route again from there would turn the train round."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(
        bus,
        reversing_loops(),
        seed({"shunter": TrainSpec("CW", "A-to-B")}),
    )
    announce(bus, "request_submitted", {"id": "shunter-1", "train": "shunter"})
    chose(bus, "shunter-1", LOOP_ROUTE)
    arrived(bus, "shunter", "j1.A1_A__CW_A", "A1")
    arrived(bus, "shunter", "j1.A1_B__CE1_B", "CE1")
    assert facing(seen)["shunter"] == "CE1.A-to-B"
    published = len(seen)

    announce(bus, "request_completed", {"id": "shunter-1"})
    assert len(seen) == published


def test_the_placement_after_a_request_completed_with_no_move_publishes_nothing() -> (
    None
):
    """On a railroad run without sensors the dispatcher follows the
    completion with `train_placed` naming the same block. Its run letter is
    carried into that block and nothing moves, propelled or into a terminal
    block alike."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(
        bus,
        reversing_loops(),
        seed({"shunter": TrainSpec("CW", "A-to-B")}),
    )
    without_sensors(bus, "shunter-1", "shunter", LOOP_ROUTE)
    published = len(seen)

    placed(bus, {"train": "shunter", "block": "CE1"})
    assert len(seen) == published

    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())
    without_sensors(
        bus,
        "express_2-1",
        "express_2",
        ["up_e", "crossover.up_straight", "up_w", "west_ladder.to_up", "yard_w"],
    )
    published = len(seen)

    placed(bus, {"train": "express_2", "block": "yard_w"})
    assert len(seen) == published


def test_a_request_cancelled_or_rejected_drops_its_route() -> None:
    """The route is the request's and goes when the request ends. The id is
    announced again after the end, so the train is known once more, and the
    completion that follows still moves no arrow."""
    for ended in ("request_cancelled", "request_rejected"):
        bus = InProcessBus(Clock())
        seen = collect(bus, FACING)
        Scheduler(
            bus,
            reversing_loops(),
            seed({"shunter": TrainSpec("CW", "B-to-A")}),
        )
        announce(bus, "request_submitted", {"id": "shunter-1", "train": "shunter"})
        chose(bus, "shunter-1", LOOP_ROUTE)
        announce(bus, ended, {"id": "shunter-1", "reason": "revoked"})
        published = len(seen)

        announce(bus, "request_submitted", {"id": "shunter-1", "train": "shunter"})
        announce(bus, "request_completed", {"id": "shunter-1"})
        assert len(seen) == published, ended


def test_a_request_completed_over_a_route_of_one_block_changes_nothing() -> None:
    """A train already in its destination block is sent nowhere."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(
        bus,
        reversing_loops(),
        seed({"shunter": TrainSpec("CW", "B-to-A")}),
    )
    bus.drain()
    published = len(seen)

    without_sensors(bus, "shunter-1", "shunter", ["CW"])
    assert len(seen) == published


WANTED = "tc49/schedule/request_wanted"


def gesture(bus: InProcessBus, payload: object) -> None:
    bus.publish(WANTED, cast(Payload, payload))
    bus.drain()


def test_a_gesture_is_composed_into_the_request_it_asks_for() -> None:
    """The two fields a gesture omits are the two the scheduler owns: the id
    it mints and the departure end it holds as facing (ADR-0036)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, "tc49/dispatch/request_submitted")
    Scheduler(bus, yard(), seeded(), nonce=NONCE)

    gesture(bus, {"train": "freight_1", "dest": ["dn_e.A", "dn_e.B"]})
    assert [p for _, p in seen] == [
        {
            "id": f"freight_1-{NONCE}-1",
            "train": "freight_1",
            "depart": "yard_w.B",
            "dest": ["dn_e.A", "dn_e.B"],
        }
    ]


def test_a_gesture_naming_a_bare_block_submits_both_of_its_ends() -> None:
    """A bare block in a gesture's `dest` means either end (BUS.md), and a
    request's `dest` is arrival ends only: the dispatcher rejected the bare
    block as `no_entry` (#1353). Each entry is expanded in its place."""
    bus = InProcessBus(Clock())
    seen = collect(bus, "tc49/dispatch/request_submitted")
    Scheduler(bus, yard(), seeded(), nonce=NONCE)

    gesture(bus, {"train": "freight_1", "dest": ["dn_e", "up_e.A"]})
    assert [p["dest"] for _, p in seen] == [["dn_e.A", "dn_e.B", "up_e.A"]]


def test_a_drag_out_of_a_terminal_block_departs_by_its_connected_end() -> None:
    """`yard_w.B` is the one end of `yard_w` a connection holds. A train with
    its nose at it departs by it, and so does a train with its nose at the
    buffer (#1489), which is turned when the move out is granted (#1518)."""
    for run in FACINGS:
        bus = InProcessBus(Clock())
        seen = collect(bus, "tc49/dispatch/request_submitted")
        Scheduler(
            bus, yard(), seeded(TWO_TRAINS | {"freight_1": TrainSpec("yard_w", run)})
        )

        gesture(bus, {"train": "freight_1", "dest": ["dn_e.A"]})
        assert seen[-1][1]["depart"] == "yard_w.B", run


def test_a_train_facing_the_buffer_is_turned_when_its_move_out_is_granted() -> None:
    """`yard_w.A` is the buffer. A train facing it is turned at the grant of a
    move out, its facing and its leading end in one row, and leaves
    nose-first: in `dn_w` it faces away from `dn_w.A`, the end it came in by,
    and keeps the leading end the turn gave (#1509)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seed({"shunter": TrainSpec("yard_w", "B-to-A")}))
    gesture(bus, {"train": "shunter", "dest": ["dn_e.A"]})
    published = len(seen)

    granted(bus, "shunter", "west_ladder.to_dn", "dn_w")
    assert len(seen) == published + 1
    assert facing(seen) == {"shunter": "yard_w.A-to-B"}
    assert leading(seen) == {"shunter": "rear"}

    recorded(bus, "shunter", "dn_w")
    assert facing(seen) == {"shunter": "dn_w.A-to-B"}
    assert leading(seen) == {"shunter": "rear"}


def test_a_train_facing_the_connected_end_is_not_turned_at_its_grant() -> None:
    """A train in a terminal block whose nose is at the connected end leaves
    nose-first as it stands: the grant publishes no row."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seed({"shunter": TrainSpec("yard_w", "A-to-B")}))
    gesture(bus, {"train": "shunter", "dest": ["dn_e.A"]})
    published = len(seen)

    granted(bus, "shunter", "west_ladder.to_dn", "dn_w")
    assert len(seen) == published


def test_a_train_run_into_a_terminal_block_keeps_its_nose_at_the_buffer() -> None:
    """A train is not turned on arrival. `shunter` runs nose-first from `dn_w`
    into `yard_w` and faces the buffer there, and no row follows until a move
    out of `yard_w` is granted."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seed({"shunter": TrainSpec("dn_w", "B-to-A")}), nonce=NONCE)
    gesture(bus, {"train": "shunter", "dest": ["yard_w.B"]})
    arrived(bus, "shunter", "west_ladder.to_dn", "yard_w")
    assert facing(seen) == {"shunter": "yard_w.B-to-A"}
    assert leading(seen) == {"shunter": "head"}
    published = len(seen)

    announce(bus, "request_completed", {"id": f"shunter-{NONCE}-1"})
    gesture(bus, {"train": "shunter", "dest": ["dn_e.A"]})
    assert len(seen) == published

    granted(bus, "shunter", "west_ladder.to_dn", "dn_w")
    assert len(seen) == published + 1
    assert facing(seen) == {"shunter": "yard_w.A-to-B"}
    assert leading(seen) == {"shunter": "rear"}


def test_a_chained_move_out_of_a_terminal_block_turns_the_train_on_arrival() -> None:
    """A drag chained after one that ends in `yard_w`, its grant read before
    the allocation that names the train in `yard_w`. The facing is still
    kept, so the turn waits for it to be taken up: the first row names
    `yard_w` with the nose at the buffer, the next turns the train, and in
    `dn_w` it faces away from `yard_w`."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seed({"shunter": TrainSpec("dn_w", "B-to-A")}), nonce=NONCE)
    gesture(bus, {"train": "shunter", "dest": ["yard_w.B"]})
    gesture(bus, {"train": "shunter", "dest": ["dn_e.A"]})
    published = len(seen)

    granted(bus, "shunter", "west_ladder.to_dn", "yard_w")
    granted(bus, "shunter", "west_ladder.to_dn", "dn_w")
    assert len(seen) == published

    recorded(bus, "shunter", "yard_w", crossing="west_ladder.to_dn")
    assert [row["facing"] for _, row in seen[published:]] == [
        {"shunter": "yard_w.B-to-A"},
        {"shunter": "yard_w.A-to-B"},
    ]
    assert [row["leading"] for _, row in seen[published:]] == [
        {"shunter": "head"},
        {"shunter": "rear"},
    ]

    recorded(bus, "shunter", "dn_w")
    assert facing(seen) == {"shunter": "dn_w.A-to-B"}
    assert leading(seen) == {"shunter": "rear"}


def test_a_move_out_another_writer_asked_for_turns_the_train_at_its_grant() -> None:
    """The turn reads the grant, whoever wrote the request: here a page
    submitted it on the dispatcher's request topic (BUS.md, rule 1)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seed({"shunter": TrainSpec("yard_w", "B-to-A")}))
    announce(
        bus,
        "request_submitted",
        {"id": "page-7", "train": "shunter", "depart": "yard_w.B", "dest": ["dn_e.A"]},
    )
    published = len(seen)

    granted(bus, "shunter", "west_ladder.to_dn", "dn_w")
    assert len(seen) == published + 1
    assert facing(seen) == {"shunter": "yard_w.A-to-B"}
    assert leading(seen) == {"shunter": "rear"}


def test_a_grant_over_a_transit_this_layout_does_not_hold_turns_nothing() -> None:
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seed({"shunter": TrainSpec("yard_w", "B-to-A")}))
    bus.drain()
    published = len(seen)

    granted(bus, "shunter", "west_ladder.to_nowhere", "dn_w")
    granted(bus, "shunter", "crossover.up_straight", "dn_w")
    assert len(seen) == published


def test_a_restart_while_crossing_out_of_a_terminal_block_arrives_nose_first() -> None:
    """The retained row holds the facing turned at the grant, and the
    crossing is read against it: the train arrives in `dn_w` facing away
    from the end it came in by, its rear leading."""
    bus = retaining(
        {
            FACING: {
                "facing": {"shunter": "yard_w.A-to-B"},
                "leading": {"shunter": "rear"},
            },
            ALLOCATION: {
                "trains": {"shunter": "yard_w"},
                "crossing": {"shunter": "west_ladder.to_dn"},
                "occupied": {},
                "locks": {},
                "requests": [],
            },
        }
    )
    seen = collect(bus, FACING)
    Scheduler(bus, yard())
    bus.drain()

    recorded(bus, "shunter", "dn_w")
    assert facing(seen) == {"shunter": "dn_w.A-to-B"}
    assert leading(seen) == {"shunter": "rear"}


def test_gestures_and_the_scenarios_requests_share_one_undivided_counter() -> None:
    """One counter for both sources (ADR-0036): a person's drag simply takes
    the next number, and the nonce beside it is what makes the drag's id its
    own rather than which source minted it."""
    bus = InProcessBus(Clock())
    seen = collect(bus, "tc49/dispatch/request_submitted")
    Scheduler(bus, yard(), seeded(), REQUESTS, nonce=NONCE)

    bus.drain()  # the scenario's requests all go out
    gesture(bus, {"train": "freight_1", "dest": ["dn_e.A"]})
    ordinal = seen[-1][1]["id"].rsplit("-", 1)[-1]
    assert ordinal == "3"  # -2 is the scenario's return working
    assert seen[-1][1]["id"] == f"freight_1-{NONCE}-3"


def test_two_schedulers_mint_the_same_ids_for_the_same_requests() -> None:
    """The ids of the scenario's requests are untouched by the nonce, which is
    the whole of what replay rests on (ADR-0033): the same document, minted
    twice, gives the same ids in the same order."""
    minted: list[list[str]] = []
    for _ in range(2):
        bus = InProcessBus(Clock())
        seen = collect(bus, "tc49/dispatch/request_submitted")
        Scheduler(bus, yard(), seeded(), REQUESTS)
        bus.drain()
        minted.append([p["id"] for _, p in seen])

    assert minted[0] == minted[1] == ["freight_1-1", "express_2-1", "freight_1-2"]


def test_two_schedulers_mint_different_ids_for_the_same_drag() -> None:
    """What the nonce is for: restart the scheduler with the dispatcher still
    up, and the first drag must not mint an id the dispatcher is still
    holding — it drops a duplicate at the top of admission, before any check
    runs, and answers nothing (#73, ADR-0033)."""
    minted: list[str] = []
    for _ in range(2):
        bus = InProcessBus(Clock())
        seen = collect(bus, "tc49/dispatch/request_submitted")
        Scheduler(bus, yard(), seeded(), REQUESTS)
        bus.drain()
        gesture(bus, {"train": "freight_1", "dest": ["dn_e.A"]})
        minted.append(seen[-1][1]["id"])

    assert minted[0] != minted[1]


def test_a_drags_id_carries_the_nonce_between_the_train_and_the_ordinal() -> None:
    """Three parts, and the middle one is the process's nonce rather than the
    ordinal: the ordinal is still the last part, so the counter is the same
    undivided one the scenario's requests draw from."""
    bus = InProcessBus(Clock())
    seen = collect(bus, "tc49/dispatch/request_submitted")
    Scheduler(bus, yard(), seeded(), nonce=NONCE)

    gesture(bus, {"train": "freight_1", "dest": ["dn_e.A"]})
    gesture(bus, {"train": "freight_1", "dest": ["dn_e.B"]})

    assert [p["id"] for _, p in seen] == [
        f"freight_1-{NONCE}-1",
        f"freight_1-{NONCE}-2",
    ]
    assert seen[-1][1]["id"].split("-") == ["freight_1", NONCE, "2"]


def test_a_gesture_departs_from_where_facing_has_moved_to() -> None:
    """Facing is not the document's for long: the drag names no departure
    end, so what the scheduler has carried forward is what the request
    states."""
    bus = InProcessBus(Clock())
    seen = collect(bus, "tc49/dispatch/request_submitted")
    Scheduler(bus, yard(), seeded())
    bus.publish(
        "tc49/dispatch/move_granted",
        {
            "id": "freight_1-1",
            "train": "freight_1",
            "transit": "west_ladder.to_dn",
            "into": "dn_w",
            "aspect": "clear",
        },
    )
    recorded(bus, "freight_1", "dn_w")
    gesture(bus, {"train": "freight_1", "dest": ["dn_e.A"]})
    assert seen[-1][1]["depart"] == "dn_w.B"


def test_a_gesture_that_cannot_be_read_is_dropped() -> None:
    """Anything at all can be published where a person's page writes, and
    none of it raises out of the handler (ADR-0034): what cannot be composed
    leaves no request behind, and the next honest drag still composes."""
    bus = InProcessBus(Clock())
    seen = collect(bus, "tc49/dispatch/request_submitted")
    Scheduler(bus, yard(), seeded(), nonce=NONCE)

    for payload in [
        "freight_1 to dn_e",  # not an object at all
        {"dest": ["dn_e.A"]},  # no train
        {"train": "freight_1"},  # no arrival ends
        {"train": "freight_1", "dest": "dn_e.A"},  # one end, not a set of them
        {"train": "freight_1", "dest": ["dn_e.A", 7]},  # not all ends
        {"train": "ghost", "dest": ["dn_e.A"]},  # a train this session lacks
    ]:
        gesture(bus, payload)
    assert seen == []

    gesture(bus, {"train": "freight_1", "dest": ["dn_e.A"]})
    assert [p["id"] for _, p in seen] == [f"freight_1-{NONCE}-1"]


# -- a drag after a drag chains (ADR-0080, #827) ----------------------------


def test_a_first_drag_departs_by_the_facing_and_follows_nothing() -> None:
    """A train with nothing in flight composes as it always has: the
    departure end off the facing, and no `after`."""
    bus = InProcessBus(Clock())
    seen = collect(bus, "tc49/dispatch/request_submitted")
    Scheduler(bus, yard(), seeded(), nonce=NONCE)

    gesture(bus, {"train": "freight_1", "dest": ["dn_e.A"]})
    assert seen[-1][1]["depart"] == "yard_w.B"
    assert "after" not in seen[-1][1]


def test_a_second_and_a_third_drag_chain_in_order() -> None:
    """Where the train has a request in flight, the facing says where the
    train stands now and not where it will stand once that request arrives,
    so a drag follows the latest one in flight and leaves the departure end
    to the dispatcher (BUS.md, ADR-0080): each drag after the one before."""
    bus = InProcessBus(Clock())
    seen = collect(bus, "tc49/dispatch/request_submitted")
    Scheduler(bus, yard(), seeded(), nonce=NONCE)

    gesture(bus, {"train": "freight_1", "dest": ["dn_e.A"]})
    gesture(bus, {"train": "freight_1", "dest": ["yard_e.A"]})
    gesture(bus, {"train": "freight_1", "dest": ["up_e.B"]})
    assert [p for _, p in seen] == [
        {
            "id": f"freight_1-{NONCE}-1",
            "train": "freight_1",
            "depart": "yard_w.B",
            "dest": ["dn_e.A"],
        },
        {
            "id": f"freight_1-{NONCE}-2",
            "train": "freight_1",
            "depart": None,
            "dest": ["yard_e.A"],
            "after": f"freight_1-{NONCE}-1",
        },
        {
            "id": f"freight_1-{NONCE}-3",
            "train": "freight_1",
            "depart": None,
            "dest": ["up_e.B"],
            "after": f"freight_1-{NONCE}-2",
        },
    ]


def test_a_chain_is_per_train() -> None:
    """Another train's request in flight is nothing to follow."""
    bus = InProcessBus(Clock())
    seen = collect(bus, "tc49/dispatch/request_submitted")
    Scheduler(bus, yard(), seeded(), nonce=NONCE)

    gesture(bus, {"train": "freight_1", "dest": ["dn_e.A"]})
    gesture(bus, {"train": "express_2", "dest": ["dn_e.A"]})
    assert seen[-1][1]["depart"] == "up_e.A"
    assert "after" not in seen[-1][1]


def test_a_drag_after_the_earlier_request_completes_follows_nothing() -> None:
    """Once the request has arrived the facing has caught up with it, so the
    next drag departs by the end the facing names, with no `after`."""
    bus = InProcessBus(Clock())
    seen = collect(bus, "tc49/dispatch/request_submitted")
    Scheduler(bus, yard(), seeded(), nonce=NONCE)

    gesture(bus, {"train": "freight_1", "dest": ["dn_e.A"]})
    first = seen[-1][1]["id"]
    announce(bus, "request_completed", {"id": first})

    gesture(bus, {"train": "freight_1", "dest": ["yard_e.A"]})
    assert seen[-1][1]["depart"] == "yard_w.B"
    assert "after" not in seen[-1][1]


def test_a_drag_chains_after_a_request_somebody_else_submitted() -> None:
    """In flight is every request the dispatcher has announced for the train,
    whoever wrote it (BUS.md, rule 1), so a drag follows a page's request
    exactly as it follows one of the scheduler's own (#439)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, "tc49/dispatch/request_submitted")
    Scheduler(bus, yard(), seeded(), nonce=NONCE)
    announce(
        bus,
        "request_submitted",
        {
            "id": "page-7",
            "train": "freight_1",
            "depart": "yard_w.B",
            "dest": ["dn_e.A"],
        },
    )

    gesture(bus, {"train": "freight_1", "dest": ["yard_e.A"]})
    assert seen[-1][1]["after"] == "page-7"
    assert seen[-1][1]["depart"] is None


REVERSAL = "tc49/schedule/reversal_wanted"


def reversal(bus: InProcessBus, payload: object) -> None:
    bus.publish(REVERSAL, cast(Payload, payload))
    bus.drain()


def test_a_reversal_turns_the_train_around_where_it_stands() -> None:
    """Turn around is the little arrow in the block the train stands in
    (#124): the facing becomes the other run across the same block, and the
    leading end the other value, in one row (#1515). Nothing is lifted, so
    the end the decoder's forward points at stays where it is. A second one
    puts both back, and the other train stays.

    `express_2` stands in `up_e`, a through block, which is where the flip
    has two ends to choose between at all."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())
    bus.drain()
    published = len(seen)

    reversal(bus, {"train": "express_2"})
    assert len(seen) == published + 1
    assert facing(seen) == {"express_2": "up_e.A-to-B", "freight_1": "yard_w.A-to-B"}
    assert leading(seen) == {"express_2": "rear", "freight_1": "head"}

    reversal(bus, {"train": "express_2"})
    assert len(seen) == published + 2
    assert facing(seen) == {"express_2": "up_e.B-to-A", "freight_1": "yard_w.A-to-B"}
    assert leading(seen) == {"express_2": "head", "freight_1": "head"}


def test_a_reversal_on_a_terminal_block_turns_the_train_either_way() -> None:
    """`freight_1` stands in `yard_w`, whose `A` end is the buffer. Turned
    around, its nose points at the buffer (#1489) and its rear leads; turned
    again, it faces the connected end and its head leads (#1515)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())
    bus.drain()
    published = len(seen)

    reversal(bus, {"train": "freight_1"})
    assert len(seen) == published + 1
    assert facing(seen) == {"express_2": "up_e.B-to-A", "freight_1": "yard_w.B-to-A"}
    assert leading(seen) == {"express_2": "head", "freight_1": "rear"}

    reversal(bus, {"train": "freight_1"})
    assert len(seen) == published + 2
    assert facing(seen) == {"express_2": "up_e.B-to-A", "freight_1": "yard_w.A-to-B"}
    assert leading(seen) == {"express_2": "head", "freight_1": "head"}


def test_a_dropped_reversal_publishes_no_row() -> None:
    """Dropped, with neither fact changed and no row published, for a train
    the scheduler holds no facing for, for a train with a request in flight,
    and for a train with a granted move it has not yet been recorded at the
    end of (#1515)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())
    bus.drain()
    published = len(seen)

    reversal(bus, {"train": "ghost"})
    assert len(seen) == published

    gesture(bus, {"train": "express_2", "dest": ["dn_e.A"]})
    reversal(bus, {"train": "express_2"})
    assert len(seen) == published

    granted(bus, "freight_1", "west_ladder.to_dn", "dn_w")
    reversal(bus, {"train": "freight_1"})
    assert len(seen) == published
    assert facing(seen) == {"express_2": "up_e.B-to-A", "freight_1": "yard_w.A-to-B"}
    assert leading(seen) == {"express_2": "head", "freight_1": "head"}


def test_a_reversal_composes_no_request_and_tells_the_dispatcher_nothing() -> None:
    """Nothing moves, so there is nothing to ask for: the dispatcher never
    learns the gesture happened."""
    bus = InProcessBus(Clock())
    seen = collect(bus, "tc49/dispatch/request_submitted")
    Scheduler(bus, yard(), seeded())

    reversal(bus, {"train": "freight_1"})
    assert seen == []


def test_a_reversal_is_dropped_while_the_train_has_a_request_in_flight() -> None:
    """Flipping the arrow under a queued request produces a lie: the request
    still departs the end the facing named when it was composed, so the train
    the arrow now points one way would leave the other. So the rule is any
    request from submit to completion — and dropping the gesture is the whole
    of the protection now that nothing takes it back (#295)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())
    gesture(bus, {"train": "express_2", "dest": ["dn_e.A"]})
    published = len(seen)

    reversal(bus, {"train": "express_2"})
    assert len(seen) == published
    assert seen[-1][1]["facing"]["express_2"] == "up_e.B-to-A"


def test_a_reversal_lands_once_the_request_is_answered() -> None:
    """A rejected request leaves the train idle — its marker is still on
    screen but the scheduler has dropped it — and that is precisely when you
    want to turn around."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    submitted = collect(bus, "tc49/dispatch/request_submitted")
    Scheduler(bus, yard(), seeded())
    gesture(bus, {"train": "express_2", "dest": ["dn_e.A"]})
    bus.publish(
        "tc49/dispatch/request_rejected",
        # The id the drag was minted with: it carries this process's nonce,
        # so nothing outside the scheduler can spell it out (ADR-0033).
        {"id": submitted[-1][1]["id"], "reason": "no_entry"},
    )
    bus.drain()

    reversal(bus, {"train": "express_2"})
    assert seen[-1][1]["facing"]["express_2"] == "up_e.A-to-B"


def test_a_reversal_is_dropped_under_a_request_somebody_else_submitted() -> None:
    """A request topic has one responder and any number of writers (BUS.md,
    rule 1), so a page may submit for a train this scheduler holds the facing
    of. The guard is the same guard: the queued request departs the end the
    facing named when it was composed, and whose request it is changes
    nothing about the lie flipping the arrow under it would tell (#439).

    The scheduler minted nothing here — the id is not one of its — and read
    against its own memory the gesture would have landed."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())
    bus.drain()
    published = len(seen)

    announce(
        bus,
        "request_submitted",
        {
            "id": "panel-7",
            "train": "express_2",
            "depart": "up_e.A",
            "dest": ["dn_e.A"],
        },
    )
    reversal(bus, {"train": "express_2"})
    assert len(seen) == published
    assert seen[-1][1]["facing"]["express_2"] == "up_e.B-to-A"


def test_a_reversal_lands_once_the_foreign_request_is_answered() -> None:
    """The entry goes by **id** on the dispatcher's answer, exactly as one
    this scheduler minted does: what the bus branch adds is remembered the
    same way and freed the same way, whoever asked for it (#439)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())
    announce(
        bus,
        "request_submitted",
        {
            "id": "panel-7",
            "train": "express_2",
            "depart": "up_e.A",
            "dest": ["dn_e.A"],
        },
    )

    announce(bus, "request_completed", {"id": "panel-7"})
    reversal(bus, {"train": "express_2"})
    assert seen[-1][1]["facing"]["express_2"] == "up_e.A-to-B"


LEADING_END = "tc49/schedule/leading_end_wanted"


def leading_end(bus: InProcessBus, payload: object) -> None:
    bus.publish(LEADING_END, cast(Payload, payload))
    bus.drain()


def test_front_at_other_end_changes_the_leading_end_and_leaves_the_facing() -> None:
    """`leading_end_wanted` is for a train put on the track the other way
    round (#1511): its leading end becomes the other value, in one row, and
    its facing and every other train stay. A second one puts it back."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())
    bus.drain()
    before = facing(seen)
    published = len(seen)

    leading_end(bus, {"train": "freight_1"})
    assert len(seen) == published + 1
    assert facing(seen) == before
    assert leading(seen) == {"express_2": "head", "freight_1": "rear"}

    leading_end(bus, {"train": "freight_1"})
    assert len(seen) == published + 2
    assert facing(seen) == before
    assert leading(seen) == {"express_2": "head", "freight_1": "head"}


def test_front_at_other_end_is_dropped_where_a_reversal_is() -> None:
    """Dropped, with no row published, for a payload that names no train, for
    a train the scheduler holds no facing for, for a train with a request in
    flight, and for a train with a granted move it has not yet been recorded
    at the end of (#1511)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())
    bus.drain()
    published = len(seen)

    for payload in ["freight_1", {}, {"train": 7}, {"train": "ghost"}]:
        leading_end(bus, payload)
    assert len(seen) == published

    gesture(bus, {"train": "express_2", "dest": ["dn_e.A"]})
    leading_end(bus, {"train": "express_2"})
    assert len(seen) == published

    granted(bus, "freight_1", "west_ladder.to_dn", "dn_w")
    leading_end(bus, {"train": "freight_1"})
    assert len(seen) == published
    assert leading(seen) == {"express_2": "head", "freight_1": "head"}


def test_front_at_other_end_is_dropped_under_a_request_somebody_else_submitted() -> (
    None
):
    """The request in flight may be one a page submitted, and the gesture
    lands once the dispatcher has answered it (#439)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())
    bus.drain()
    published = len(seen)

    announce(
        bus,
        "request_submitted",
        {
            "id": "panel-7",
            "train": "express_2",
            "depart": "up_e.A",
            "dest": ["dn_e.A"],
        },
    )
    leading_end(bus, {"train": "express_2"})
    assert len(seen) == published

    announce(bus, "request_completed", {"id": "panel-7"})
    leading_end(bus, {"train": "express_2"})
    assert leading(seen) == {"express_2": "rear", "freight_1": "head"}


def test_a_submission_that_cannot_be_read_is_dropped() -> None:
    """A frame with no readable id could never be answered and so never
    dropped again, and one naming no train says nothing about the train the
    guard asks about. Either half missing and the frame leaves nothing
    behind, silently and to the trace, as everything else on this filter does
    (BUS.md, rule 4)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())

    for payload in [
        "express_2 to dn_e.A",  # not an object at all
        {"train": "express_2", "depart": "up_e.A", "dest": ["dn_e.A"]},  # no id
        {"id": 7, "train": "express_2"},  # an id that is not a name
        {"id": "panel-7", "depart": "up_e.A", "dest": ["dn_e.A"]},  # no train
        {"id": "panel-7", "train": 7},  # a train that is not a name
    ]:
        announce(bus, "request_submitted", payload)
    reversal(bus, {"train": "express_2"})
    assert seen[-1][1]["facing"]["express_2"] == "up_e.A-to-B"


def test_the_guard_holds_before_the_scheduler_own_frame_comes_back() -> None:
    """`_submit` records the request as it sends it, and that write is what
    covers this app's own requests until the frame returns. Over a broker it
    returns a round trip later, and a reversal arriving inside that window
    would otherwise slip past a guard that is about to be correct — so the
    bus branch adds every other submitter and takes nothing away (#439).

    Both gestures are published before either is delivered, which is that
    window said in one process: the reversal is handled while the scheduler's
    own `request_submitted` is still queued behind it."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())
    bus.drain()
    published = len(seen)

    bus.publish(WANTED, {"train": "express_2", "dest": ["dn_e.A"]})
    bus.publish(REVERSAL, {"train": "express_2"})
    bus.drain()
    assert len(seen) == published
    assert seen[-1][1]["facing"]["express_2"] == "up_e.B-to-A"


def test_a_cancelled_request_is_dropped_and_never_re_submitted() -> None:
    """A request ends by arrival, by rejection, or by cancellation
    (ADR-0049), and the scheduler treats the third like the other two: the
    request and its destination go, the train is idle again — a reversal
    lands, which is what says the scheduler has let go — and nothing is
    composed in its place.

    A destination that is still wanted is asked for again with
    `request_wanted`. Re-submitting here would put back the very work a
    person's gesture just ended.
    """
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    submitted = collect(bus, "tc49/dispatch/request_submitted")
    Scheduler(bus, yard(), seeded())
    gesture(bus, {"train": "express_2", "dest": ["dn_e.A"]})
    assert len(submitted) == 1

    announce(
        bus,
        "request_cancelled",
        {"id": submitted[-1][1]["id"], "reason": "revoked"},
    )

    assert len(submitted) == 1
    reversal(bus, {"train": "express_2"})
    assert seen[-1][1]["facing"]["express_2"] == "up_e.A-to-B"


def test_a_cancellation_needs_no_facing_case_of_its_own() -> None:
    """`removed` is followed by `train_removed`, which already pops the
    facing, and `displaced` by `train_placed`, which already recomputes it.
    The cancellation itself moves no arrow: the train is where it was until
    one of those two says otherwise."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    submitted = collect(bus, "tc49/dispatch/request_submitted")
    Scheduler(bus, yard(), seeded())
    gesture(bus, {"train": "express_2", "dest": ["dn_e.A"]})
    published = len(seen)

    announce(
        bus,
        "request_cancelled",
        {"id": submitted[-1][1]["id"], "reason": "removed"},
    )
    assert len(seen) == published

    announce(bus, "train_removed", {"train": "express_2"})
    assert "express_2" not in seen[-1][1]["facing"]


def test_a_reversal_that_cannot_be_read_is_dropped() -> None:
    """A gesture carries no id, so there is nothing to address an answer to
    and a broadcast refusal would be uncorrelatable (ADR-0034): what cannot
    be read leaves nothing behind, and the trace is its only record."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())
    bus.drain()  # the placement facing, so what follows is the answer
    published = len(seen)

    for payload in [
        "freight_1",  # not an object at all
        {},  # no train
        {"train": 7},  # a train that is not a name
        {"train": "ghost"},  # a train this session holds no facing for
    ]:
        reversal(bus, payload)
    assert len(seen) == published


PLACED = "tc49/dispatch/train_placed"
PLACEMENT_WANTED = "tc49/dispatch/placement_wanted"


def placed(bus: InProcessBus, payload: Payload) -> None:
    bus.publish(PLACED, payload)
    bus.drain()


def facing(seen: list[tuple[str, Payload]]) -> dict[str, str]:
    """The facing map as the scheduler last published it."""
    return cast(dict[str, str], seen[-1][1]["facing"])


def leading(seen: list[tuple[str, Payload]]) -> dict[str, str]:
    """The leading ends as the scheduler last published them."""
    return cast(dict[str, str], seen[-1][1]["leading"])


def test_facing_follows_a_train_the_dispatcher_has_accepted_as_placed() -> None:
    """The facing is carried into the new block (#152). Arbitrary,
    because the layout is topological and there is nothing better to derive
    from; `reversal_wanted` is the correction where it lands the train the
    wrong way round, which is the shape the eventual roster drag wants
    anyway."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())

    placed(bus, {"train": "freight_1", "block": "up_w"})
    assert seen[-1][1]["facing"] == {
        "express_2": "up_e.B-to-A",
        "freight_1": "up_w.A-to-B",
    }


def test_a_train_placed_into_a_terminal_block_keeps_its_run() -> None:
    """`yard_e.B` is the buffer stop. `freight_1` faces A-to-B and is placed
    there with its nose at the buffer (#1489)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())

    placed(bus, {"train": "freight_1", "block": "yard_e"})
    assert seen[-1][1]["facing"]["freight_1"] == "yard_e.A-to-B"


def test_the_scheduler_never_reads_the_placement_gesture() -> None:
    """One gesture, one authority (ADR-0037). Whether the block is free is
    knowledge only the dispatcher has, so the scheduler follows the fact it
    publishes and not the gesture — two apps reading one payload would have
    to agree on every precondition, and the picture would split exactly where
    a real operator works."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())
    bus.drain()
    published = len(seen)

    bus.publish(PLACEMENT_WANTED, {"train": "freight_1", "block": "up_w"})
    bus.drain()
    assert len(seen) == published


def test_a_train_nothing_placed_gains_a_facing_when_it_is_placed() -> None:
    """A train off the layout has no facing, there being no block for one to
    be an end of. Placing it is where its facing begins: `train_placed` is the
    dispatcher having accepted the train as known, so the scheduler carries
    nothing across and starts from `B-to-A`, which `reversal_wanted` corrects
    (ADR-0019, ADR-0039)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())
    bus.drain()
    assert "shunter" not in facing(seen)

    placed(bus, {"train": "shunter", "block": "up_w"})
    assert facing(seen)["shunter"] == "up_w.B-to-A"


def test_a_train_placed_from_off_the_layout_leads_with_its_head() -> None:
    """A train placed from off the layout gets `B-to-A` and `head`, stated in
    one message (#1510)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())
    bus.drain()
    published = len(seen)

    placed(bus, {"train": "shunter", "block": "up_w"})
    assert len(seen) == published + 1
    assert facing(seen)["shunter"] == "up_w.B-to-A"
    assert leading(seen)["shunter"] == "head"


def test_a_seeded_train_leads_with_its_head() -> None:
    """A train the constructor's seed places starts with `head` (#1510)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())
    bus.drain()

    assert leading(seen) == {"express_2": "head", "freight_1": "head"}


def test_a_retained_leading_end_survives_a_move_and_a_placement() -> None:
    """A restart takes each train's leading end off the retained row. A move
    changes the facing and never the leading end, and a placement of a train
    already on the layout keeps it (#1510)."""
    bus = retaining(
        {
            FACING: {
                "facing": {"freight_1": "yard_w.A-to-B"},
                "leading": {"freight_1": "rear"},
            }
        }
    )
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())
    bus.drain()
    assert leading(seen)["freight_1"] == "rear"

    granted(bus, "freight_1", "west_ladder.to_dn", "dn_w")
    recorded(bus, "freight_1", "dn_w")
    assert facing(seen)["freight_1"] == "dn_w.A-to-B"
    assert leading(seen)["freight_1"] == "rear"

    placed(bus, {"train": "freight_1", "block": "up_w"})
    assert facing(seen)["freight_1"] == "up_w.A-to-B"
    assert leading(seen)["freight_1"] == "rear"


def test_a_train_the_retained_row_names_in_one_map_only_has_no_facing() -> None:
    """A train named in one map of the retained row and not the other has no
    facing, so a drag of it has no departure end and submits nothing
    (#1510)."""
    bus = retaining(
        {
            FACING: {
                "facing": {"shunter": "up_w.A-to-B", "freight_1": "yard_w.A-to-B"},
                "leading": {"freight_1": "rear", "express_2": "head"},
            }
        }
    )
    seen = collect(bus, FACING)
    submitted = collect(bus, "tc49/dispatch/request_submitted")
    Scheduler(bus, yard(), nonce=NONCE)
    bus.drain()

    assert facing(seen) == {"freight_1": "yard_w.A-to-B"}
    assert leading(seen) == {"freight_1": "rear"}
    gesture(bus, {"train": "shunter", "dest": ["up_e.A", "up_e.B"]})
    gesture(bus, {"train": "express_2", "dest": ["yard_w.B"]})
    assert submitted == []


def test_a_restart_keeps_the_facing_of_a_train_no_document_places() -> None:
    """A train a hand put on the rails has a facing and no placement in any
    document (ADR-0039). Dropping it on a restart would leave every drag of
    that train uncomposable — the departure end is read off facing — and the
    operator would find one train on the railroad that can be sent
    nowhere."""
    bus = retaining(
        {
            FACING: {
                "facing": {"shunter": "up_w.A-to-B"},
                "leading": {"shunter": "head"},
            }
        }
    )
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())
    bus.drain()

    assert facing(seen)["shunter"] == "up_w.A-to-B"


def test_a_train_taken_off_the_layout_loses_its_facing() -> None:
    """The other direction of the same gesture: no block, no facing to hold
    (ADR-0039)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded())
    bus.drain()
    assert "freight_1" in facing(seen)

    bus.publish("tc49/dispatch/train_removed", {"train": "freight_1"})
    bus.drain()
    assert "freight_1" not in facing(seen)
    assert "freight_1" not in leading(seen)


# -- what the dispatcher announces, read and never trusted (#259) -----------


def announce(bus: InProcessBus, leaf: str, payload: object) -> None:
    bus.publish(f"tc49/dispatch/{leaf}", cast(Payload, payload))
    bus.drain()


def test_an_announcement_that_cannot_be_read_leaves_facing_where_it_was() -> None:
    """A leaf under `dispatch` names the component that emits it and not the
    process that published this frame: the bus authenticates nobody, so an
    announcement is read exactly as a gesture is (BUS.md, rule 4). None of
    these raises out of the handler, none moves an arrow, and the honest
    grant after them still lands.

    Two of the shapes are the layout's rather than the payload's — a transit
    no connection here holds, and one that crosses neither end of the block
    named — and are dropped for the same reason: there is no end to face away
    from. That second one is the shared rule and not this reader's own
    (SYSTEM.md, #276): the layout interface drops the `move` of the same shape
    rather than run a train over track the layout does not have.
    """
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded(), REQUESTS)
    bus.drain()
    published, settled = len(seen), facing(seen)

    unreadable: list[tuple[str, object]] = [
        ("move_granted", "freight_1 into dn_w"),  # not an object at all
        ("move_granted", {"train": "freight_1", "into": "dn_w"}),  # no transit
        ("move_granted", {"train": "freight_1", "transit": "west_ladder.to_dn"}),
        ("move_granted", {"train": 7, "transit": "west_ladder.to_dn", "into": "dn_w"}),
        ("move_granted", {"train": "f", "transit": "ghost.to_dn", "into": "dn_w"}),
        (
            "move_granted",
            {"train": "f", "transit": "west_ladder.to_dn", "into": "up_e"},
        ),
        ("train_placed", {"train": "freight_1"}),  # no block
        ("train_placed", {"train": "freight_1", "block": None}),  # removal's word
        ("train_removed", {}),  # no train
        ("train_removed", {"train": 7}),
        ("request_completed", {}),  # no id
        ("request_rejected", {"id": 7, "reason": "malformed"}),
    ]
    for leaf, payload in unreadable:
        announce(bus, leaf, payload)
    assert len(seen) == published
    assert facing(seen) == settled

    announce(
        bus,
        "move_granted",
        {
            "id": "freight_1-1",
            "train": "freight_1",
            "transit": "west_ladder.to_dn",
            "into": "dn_w",
            "aspect": "clear",
        },
    )
    recorded(bus, "freight_1", "dn_w")
    assert facing(seen)["freight_1"] == "dn_w.A-to-B"


def test_a_leaf_the_scheduler_does_not_act_on_is_ignored() -> None:
    """Rule 3 hands the scheduler the whole of `dispatch`, so every
    announcement it does not follow comes back past it. Ignoring one is rule
    4 doing its ordinary work — including a leaf that did not exist when this
    scheduler was built, which is what leaves the inventory open
    (BUS.md)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded(), REQUESTS)
    bus.drain()
    published, settled = len(seen), facing(seen)

    announce(  # a plan, and facing is a fact about the stock (#295)
        bus,
        "route_chosen",
        {
            "id": "express_2-1",
            "route": ["up_e", "east_ladder.from_up", "yard_e"],
            "k_tried": 1,
        },
    )
    announce(bus, "lock_granted", {"train": "freight_1", "resources": ["dn_w"]})
    announce(bus, "throttle_moved", {"train": "freight_1", "speed": 40})  # not yet
    assert len(seen) == published
    assert facing(seen) == settled


def test_an_answer_that_cannot_be_read_leaves_the_request_in_flight() -> None:
    """The two answers are what free a train to be turned around at rest: an
    id the scheduler cannot read frees nothing, so the reversal stays dropped
    and the request stays the scheduler's to remember (#124)."""
    bus = InProcessBus(Clock())
    seen = collect(bus, FACING)
    Scheduler(bus, yard(), seeded(), REQUESTS)
    bus.drain()
    settled = facing(seen)

    announce(bus, "request_completed", {})  # no id at all
    announce(bus, "request_rejected", {"id": 7, "reason": "malformed"})
    reversal(bus, {"train": "express_2"})
    assert facing(seen) == settled

    announce(bus, "request_completed", {"id": "express_2-1"})
    reversal(bus, {"train": "express_2"})
    assert facing(seen)["express_2"] == "up_e.A-to-B"


def test_it_subscribes_before_it_publishes_anything() -> None:
    """The opening rows go out with the subscriptions already live.

    `exhausted` is what a client waits for to learn the app is up, so a
    gesture may arrive the instant after it. Over a broker a publish is
    asynchronous where a subscribe waits to be acknowledged, so publishing
    first opens a window a round trip wide in which that gesture is dropped —
    and an event is not retained, so nothing replays it. In one process the
    window has no width, which is why the order went unnoticed until the
    scheduler ran against a real broker.
    """
    bus = Recording()
    Scheduler(bus, yard(), seeded(), REQUESTS)
    subscribed_before_publishing(bus)
