"""A sensor reading no granted move accounts for (ADR-0048, #260, #1154).

Occupancy is anonymous, so the dispatcher recovers the train from its own lock
table. It judges each reading as it changes to `occupied`, by the six lines of
the rule for what explains a reading (`tc49.dispatcher.table.reading`, #1492),
and keeps the answer until the sensor reads `clear` or a train is placed in
the block. The tests below name the line each asserts. Line 1 holds only for
a reading in the order the train reaches its move's sensors: the sensor it
leaves by, the next block's entry sensor, then that block's far sensor. A
reading the table
does not explain — a hand putting a locomotive on a detected block, a train
driven into a block behind the one standing there, a detector asserting on
dirt — is a failure where it happens, and **the rest keeps running**: the
reading is named on `state/disputed` for a person and no train is sent into a
block that reads occupied. A clear reading disputes nothing, since a short
train stands between its block's two sensors (#1164). It does not raise: the
frame is well formed, and a handler that raised would take the app off the
bus for an ordinary act of a person's hand (BUS.md, rule 4).

Driven at the bus, on a railroad standing still with no requests from a
scenario at all — which is exactly the railroad a hand reaches onto.
"""

import pytest

from tc49.bench.runner import Assembly, assemble_live
from tc49.dispatcher import FullRoute, Incremental
from tc49.lib.bus import Payload
from tc49.lib.inventory import AT, DRAINING, OFF, ON
from tc49.lib.scenario import TrainSpec
from tests.harness import POWER, drains, events, load, power, press, run, settled
from tests.invariants import check

OCCUPIED = True
VACATED = False
PLACEMENT_WANTED = "tc49/dispatch/placement_wanted"
REQUEST_WANTED = "tc49/schedule/request_wanted"
DISPUTED = "tc49/dispatch/state/disputed"
TAKEN = "tc49/layout/state/taken"
ASPECTS = "tc49/dispatch/state/aspects"
ALLOCATION = "tc49/dispatch/state/allocation"
MOVE_WITHDRAWN = "tc49/layout/move_withdrawn"
STOP = "stop"

STOOD = {
    "freight_1": TrainSpec("yard_w", "A-to-B"),
    "express_2": TrainSpec("up_e", "B-to-A"),
}
"""Two trains standing where a document put them, and nothing to do: `up_w`
and `dn_w` are free, and `shunter` is on the roster and off the layout — the
locomotive a hand is about to put down (ADR-0039)."""


@pytest.fixture
def standing() -> Assembly:
    """A railroad with the power on and nothing moving on it. No request is
    minted into it, so every reading that arrives is one no grant
    explains."""
    layout, roster, _ = load("crossover-yard/meet")
    return assemble_live(layout, roster, STOOD)


def reading(assembly: Assembly, occupied: bool, block: str) -> None:
    """The reading of one sensor of the block, as a layout binding that reads one
    reports it."""
    press(assembly, *settled(f"{block}.A", occupied))


def disputed(assembly: Assembly) -> Payload:
    """The last value of the topic, which is what the panel points a person
    at (ADR-0032), without the stamp the binding put on it (#240)."""
    return {
        key: value
        for key, value in assembly.bus.last_values[DISPUTED].items()
        if key != AT
    }


def ask(assembly: Assembly, train: str, dest: str) -> None:
    press(assembly, REQUEST_WANTED, {"train": train, "dest": [dest]})


def granted(assembly: Assembly) -> list[tuple[str, str]]:
    """Each move granted so far: the train and the block it was sent into."""
    return [
        (line["train"], line["into"]) for line in events(assembly.trace, "move_granted")
    ]


def test_a_block_no_grant_accounts_for_is_named_and_others_run(
    standing: Assembly,
) -> None:
    """A hand puts a locomotive on a detected block with the power on: no
    line of the rule holds. No drain is asked and a person is told. A train
    elsewhere is granted, and a train whose way lies through that block is
    not sent into it."""
    reading(standing, OCCUPIED, "up_w")

    assert drains(standing) == []
    assert standing.bus.last_values[POWER]["power"] == ON
    assert disputed(standing) == {"blocks": ["up_w"]}

    ask(standing, "freight_1", "dn_w.A")
    assert granted(standing) == [("freight_1", "dn_w")]

    ask(standing, "express_2", "up_w.B")
    assert ("express_2", "up_w") not in granted(standing)


def test_the_block_opens_when_it_reads_clear(standing: Assembly) -> None:
    """The reading goes as it came, and the train waiting on it goes: a sweep
    runs for it, with no person's hand needed."""
    reading(standing, OCCUPIED, "up_w")
    ask(standing, "express_2", "up_w.B")
    assert granted(standing) == []

    reading(standing, VACATED, "up_w")

    assert disputed(standing) == {"blocks": []}
    assert granted(standing) == [("express_2", "up_w")]


@pytest.mark.parametrize("strategy", [Incremental, FullRoute])
def test_a_train_in_a_block_reading_clear_is_granted(
    strategy: type[Incremental | FullRoute],
) -> None:
    """A short train stands between its block's two sensors, and both read
    clear. It is where the lock table says, so nothing is disputed (#1164)."""
    layout, roster, _ = load("crossover-yard/meet")
    assembly = assemble_live(layout, roster, STOOD, strategy)

    reading(assembly, VACATED, "yard_w")
    ask(assembly, "freight_1", "dn_w.A")

    assert drains(assembly) == []
    assert disputed(assembly) == {"blocks": []}
    assert granted(assembly) == [("freight_1", "dn_w")]


def test_a_move_out_of_a_block_reading_clear_ends_on_its_entry_sensor(
    standing: Assembly,
) -> None:
    """A train placed beyond its exit sensor never reads occupied on it, so the
    entry sensor clearing is the last reading the move hears, and it releases the
    origin with the transit (#1164, #1171)."""
    reading(standing, VACATED, "yard_w")
    ask(standing, "freight_1", "dn_w.A")

    reading(standing, OCCUPIED, "dn_w")

    state = standing.dispatcher.state
    assert "freight_1" not in state.crossing
    assert state.locks["yard_w"] == "freight_1"

    reading(standing, VACATED, "dn_w")

    assert state.locks.get("yard_w") is None


def test_a_short_train_passing_its_exit_sensor_ends_the_move_when_it_clears(
    standing: Assembly,
) -> None:
    """On the way out the short train crosses the sensor at its block's far end:
    occupied, which its move explains as its exit sensor (line 1), and still
    occupied as the nose reaches the next block. The tail is still on the
    sensor, so the origin stays held until it clears (ADR-0077, #1164)."""
    press(standing, *settled("yard_w.B", False))
    ask(standing, "freight_1", "dn_w.A")

    press(standing, *settled("yard_w.B"))
    assert disputed(standing) == {"blocks": []}
    reading(standing, OCCUPIED, "dn_w")

    state = standing.dispatcher.state
    assert state.locks["yard_w"] == "freight_1"

    press(standing, *settled("yard_w.B", False))

    assert state.locks.get("yard_w") is None


def test_a_placement_leaves_a_clear_reading_where_it_is(standing: Assembly) -> None:
    """A clear reading disputes nothing, so the person's word has nothing to
    forget, and the detector has stated its level: the train lifted and put
    back runs (#1164)."""
    reading(standing, VACATED, "yard_w")

    press(standing, PLACEMENT_WANTED, {"train": "freight_1", "block": None})
    press(standing, PLACEMENT_WANTED, {"train": "freight_1", "block": "yard_w"})

    assert standing.dispatcher.state.readings["yard_w.A"] is False
    assert disputed(standing) == {"blocks": []}
    ask(standing, "freight_1", "dn_w.A")
    assert granted(standing) == [("freight_1", "dn_w")]


def test_a_placement_on_the_stray_block_resolves_it(standing: Assembly) -> None:
    """The person walks to the block, sees the locomotive somebody put there,
    and says so: a dispute ends when a train is placed in the block. The
    dispatcher places nothing itself: occupancy is anonymous, so it has no
    train to place (#153)."""
    reading(standing, OCCUPIED, "up_w")

    press(standing, PLACEMENT_WANTED, {"train": "shunter", "block": "up_w"})

    assert disputed(standing) == {"blocks": []}


@pytest.mark.parametrize("strategy", [Incremental, FullRoute])
def test_an_active_train_whose_block_reads_clear_goes_on(
    strategy: type[Incremental | FullRoute],
) -> None:
    """Partway along a route, stopped in a block by a drain, its detector drops
    out. Power on again grants its next move (#1164)."""
    layout, roster, _ = load("crossover-yard/meet")
    assembly = assemble_live(layout, roster, STOOD, strategy)
    ask(assembly, "freight_1", "yard_e.A")
    press(assembly, *power(DRAINING))
    reading(assembly, OCCUPIED, "dn_w")
    state = assembly.dispatcher.state
    assert state.block_of["freight_1"] == "dn_w"
    assert "freight_1" not in state.crossing
    assert "freight_1" in state.active

    reading(assembly, VACATED, "dn_w")
    press(assembly, *power(ON))

    assert granted(assembly) == [("freight_1", "dn_w"), ("freight_1", "dn_e")]
    assert disputed(assembly) == {"blocks": []}


@pytest.mark.parametrize("strategy", [Incremental, FullRoute])
def test_a_block_held_ahead_reading_occupied_is_disputed(
    strategy: type[Incremental | FullRoute],
) -> None:
    """A hand puts a locomotive on a block `freight_1` holds ahead. A lock
    explains nothing and no line of the rule holds, so the block is named, its
    holder is told nobody's train stands there, and its signal shows `stop`.
    It goes when the block reads clear (#1164)."""
    layout, roster, _ = load("crossover-yard/meet")
    assembly = assemble_live(layout, roster, STOOD, strategy)
    ask(assembly, "freight_1", "yard_e.A")
    assert assembly.dispatcher.state.locks["dn_e"] == "freight_1"

    reading(assembly, OCCUPIED, "dn_e")

    assert disputed(assembly) == {"blocks": ["dn_e"]}

    reading(assembly, OCCUPIED, "dn_w")
    reading(assembly, VACATED, "yard_w")

    assert events(assembly.trace, "grant_refused")[-1]["obstacles"] == [
        {"resource": "dn_e", "holder": ""}
    ]
    assert assembly.bus.last_values[ASPECTS]["aspects"]["dn_w.B"] == STOP
    assert granted(assembly) == [("freight_1", "dn_w")]
    assert assembly.dispatcher.state.locks["dn_e"] == "freight_1"

    reading(assembly, VACATED, "dn_e")

    assert disputed(assembly) == {"blocks": []}
    assert granted(assembly) == [("freight_1", "dn_w"), ("freight_1", "dn_e")]


def test_the_origin_and_the_arrival_of_a_move_are_explained(
    standing: Assembly,
) -> None:
    """Both blocks of the move outstanding read occupied, and neither is
    disputed. `yard_w.A` is explained by line 5: the train was placed in
    `yard_w` and occupies it still. `dn_w.A` is explained by line 1: it is the
    move's entry sensor."""
    reading(standing, VACATED, "dn_w")
    ask(standing, "freight_1", "dn_w.A")
    reading(standing, VACATED, "yard_w")
    reading(standing, OCCUPIED, "yard_w")
    assert disputed(standing) == {"blocks": []}

    reading(standing, OCCUPIED, "dn_w")

    assert standing.dispatcher.state.block_of["freight_1"] == "dn_w"
    assert disputed(standing) == {"blocks": []}


@pytest.mark.parametrize("end", ["A", "B"])
def test_a_train_placed_in_a_block_explains_both_its_sensors(
    standing: Assembly, end: str
) -> None:
    """Line 5: nothing is known about where in the block it stands."""
    press(standing, *settled(f"yard_w.{end}", False))

    press(standing, *settled(f"yard_w.{end}"))

    assert disputed(standing) == {"blocks": []}


def test_a_sensors_first_reading_is_explained_by_any_train_in_its_block(
    standing: Assembly,
) -> None:
    """The dispatcher's start: `yard_w.A` has not read before."""
    reading(standing, OCCUPIED, "yard_w")

    assert disputed(standing) == {"blocks": []}


def run_in() -> Assembly:
    """`freight_1` run from `yard_w` into `dn_w` on a granted move, by
    `dn_w.A`, its tail seen in, with the invariants checked from the start.
    `dn_w.B`, its far sensor, has read clear."""
    layout, roster, _ = load("crossover-yard/meet")
    assembly = assemble_live(layout, roster, STOOD)
    check(assembly)
    press(assembly, *settled("dn_w.B", False))
    ask(assembly, "freight_1", "dn_w.A")
    press(assembly, *settled("dn_w.A"))
    press(assembly, *settled("dn_w.A", False))
    assert assembly.dispatcher.state.occupied["freight_1"] == ["dn_w"]
    return assembly


def test_a_train_driven_in_behind_a_standing_train_disputes_its_block() -> None:
    """`freight_1` stands in `dn_w` with its tail seen in, and its entry
    sensor reads occupied again: another train was driven in from the end
    away from it, and no line of the rule holds (#1441). The dispute ends
    when that sensor reads clear."""
    assembly = run_in()

    press(assembly, *settled("dn_w.A"))

    assert disputed(assembly) == {"blocks": ["dn_w"]}
    assert drains(assembly) == []

    press(assembly, *settled("dn_w.A", False))

    assert disputed(assembly) == {"blocks": []}


def test_a_train_at_its_far_sensor_whose_reading_comes_and_goes_disputes_nothing() -> (
    None
):
    """Line 3: the far sensor of the move that brought it in is where the
    train stands."""
    assembly = run_in()

    for occupied in (True, False, True):
        press(assembly, *settled("dn_w.B", occupied))

        assert disputed(assembly) == {"blocks": []}


def running_on() -> Assembly:
    """`freight_1` run from `yard_w` into `dn_w` on a granted move, by
    `dn_w.A`, and granted its move on into `dn_e`, with the invariants checked
    from the start. `dn_w.B`, which it leaves `dn_w` by, has not read occupied
    since its head came in, and the sensors of `dn_e` have read clear."""
    layout, roster, _ = load("crossover-yard/meet")
    assembly = assemble_live(layout, roster, STOOD)
    check(assembly)
    for sensor in ("dn_w.B", "dn_e.A", "dn_e.B"):
        press(assembly, *settled(sensor, False))
    ask(assembly, "freight_1", "yard_e.A")
    press(assembly, *settled("dn_w.A"))
    assert granted(assembly) == [("freight_1", "dn_w"), ("freight_1", "dn_e")]
    return assembly


def test_a_reading_ahead_of_a_train_short_of_its_exit_sensor_is_not_the_train() -> None:
    """Line 1, the order: something is set on the entry sensor of the block
    `freight_1` is running towards, before its head has reached the sensor it
    leaves its own block by (#1490). The train is not recorded in that block,
    the block is disputed, and nothing is released behind the train. When the
    sensor reads clear the dispute ends, and the train's own arrival counts
    once the sensor it leaves by has read. `layout` does not answer the ask
    for the move back, so the move stays outstanding throughout (#1499)."""
    assembly = running_on()
    state = assembly.dispatcher.state
    held = dict(state.locks)
    move = state.active["freight_1"].outstanding
    assert move is not None

    press(assembly, *settled("dn_e.A"))

    assert disputed(assembly) == {"blocks": ["dn_e"]}
    assert state.block_of["freight_1"] == "dn_w"
    assert state.locks == held
    assert drains(assembly) == []
    assert state.active["freight_1"].outstanding == move

    press(assembly, *settled("dn_e.A", False))

    assert disputed(assembly) == {"blocks": []}
    assert state.block_of["freight_1"] == "dn_w"
    assert state.locks == held
    assert state.active["freight_1"].outstanding == move
    assert granted(assembly) == [("freight_1", "dn_w"), ("freight_1", "dn_e")]

    press(assembly, *settled("dn_w.B"))
    press(assembly, *settled("dn_e.A"))

    assert disputed(assembly) == {"blocks": []}
    assert state.block_of["freight_1"] == "dn_e"


def asked_back(assembly: Assembly) -> list[Payload]:
    """Each `withdraw_wanted` so far: the train, the transit and the block."""
    return [
        {key: line[key] for key in ("train", "transit", "into")}
        for line in events(assembly.trace, "withdraw_wanted")
    ]


INTO_DN_E: Payload = {
    "train": "freight_1",
    "transit": "crossover.dn_straight",
    "into": "dn_e",
}
"""The move `running_on` leaves `freight_1` with, as `withdraw_wanted` and
`move_withdrawn` name it."""


def allocated(assembly: Assembly) -> Payload:
    return assembly.bus.last_values[ALLOCATION]


def test_a_reading_ahead_of_a_train_short_of_its_exit_sensor_asks_its_move_back() -> (
    None
):
    """`dn_e.A`, the entry sensor of the block `freight_1` is running
    towards, reads occupied with its head short of `dn_w.B`: the dispatcher
    asks `layout` for the move back, once. `dn_e.B`, the far sensor, reading
    occupied before `layout` answers asks nothing more (#1499)."""
    assembly = running_on()

    press(assembly, *settled("dn_e.A"))

    assert asked_back(assembly) == [INTO_DN_E]

    press(assembly, *settled("dn_e.A"))
    press(assembly, *settled("dn_e.B"))

    assert asked_back(assembly) == [INTO_DN_E]


def test_no_move_is_asked_back_once_the_exit_sensor_has_read() -> None:
    """The head is not known to be short of `dn_w.B`, so a hand over the far
    sensor ahead disputes the block and asks nothing."""
    assembly = running_on()
    press(assembly, *settled("dn_w.B"))

    press(assembly, *settled("dn_e.B"))

    assert disputed(assembly) == {"blocks": ["dn_e"]}
    assert asked_back(assembly) == []


def test_a_move_taken_back_leaves_the_train_in_its_block_with_its_run() -> None:
    """`layout` answers the ask: `freight_1` is recorded in `dn_w` with no
    move, its request still listed with its route and not cancelled, and
    every lock it held still held (#1499)."""
    assembly = running_on()
    request = events(assembly.trace, "move_granted")[-1]["id"]
    press(assembly, *settled("dn_e.A"))
    held = dict(allocated(assembly)["locks"])

    press(assembly, MOVE_WITHDRAWN, INTO_DN_E)

    picture = allocated(assembly)
    assert picture["trains"]["freight_1"] == "dn_w"
    assert "freight_1" not in picture["crossing"]
    assert picture["occupied"]["freight_1"][-1] == "dn_w"
    assert picture["locks"] == held
    [listed] = [each for each in picture["requests"] if each["id"] == request]
    assert listed["route"][-1] == "yard_e"
    assert "cancelling" not in listed
    assert events(assembly.trace, "request_cancelled") == []
    state = assembly.dispatcher.state
    assert state.active["freight_1"].outstanding is None


def test_a_move_taken_back_is_granted_again_when_the_sensor_reads_clear() -> None:
    """No move is granted into `dn_e` while it is disputed. The sweep that
    follows the sensor reading clear grants the move again, with no press
    (#1499)."""
    assembly = running_on()
    press(assembly, *settled("dn_e.A"))
    press(assembly, MOVE_WITHDRAWN, INTO_DN_E)

    assert granted(assembly) == [("freight_1", "dn_w"), ("freight_1", "dn_e")]
    assert events(assembly.trace, "grant_refused")[-1]["obstacles"] == [
        {"resource": "dn_e", "holder": ""}
    ]
    assert assembly.bus.last_values[ASPECTS]["aspects"]["dn_w.B"] == STOP

    press(assembly, *settled("dn_e.A", False))

    assert granted(assembly) == [
        ("freight_1", "dn_w"),
        ("freight_1", "dn_e"),
        ("freight_1", "dn_e"),
    ]
    assert disputed(assembly) == {"blocks": []}

    press(assembly, *settled("dn_w.B"))
    press(assembly, *settled("dn_e.A"))

    assert assembly.dispatcher.state.block_of["freight_1"] == "dn_e"


def test_the_move_granted_again_locks_nothing_a_second_time() -> None:
    """`freight_1` kept every lock, the increment it held ahead among them,
    so the second grant publishes no `lock_granted`."""
    assembly = running_on()
    press(assembly, *settled("dn_e.A"))
    press(assembly, MOVE_WITHDRAWN, INTO_DN_E)
    before = len(assembly.trace.splitlines())

    press(assembly, *settled("dn_e.A", False))

    after = events(assembly.trace)[before:]
    assert [line["event"] for line in after if line["event"] == "move_granted"]
    assert [line for line in after if line["event"] == "lock_granted"] == []
    assert assembly.bus.last_values[ASPECTS]["aspects"]["dn_w.B"] == "clear"


def aligned(assembly: Assembly, transit: str) -> int:
    """How many `align`s have named `transit` so far."""
    return sum(
        f"{line['connection']}.{line['transit']}" == transit
        for line in events(assembly.trace, "align")
    )


def test_the_move_granted_again_sends_its_transits_align_again_once() -> None:
    """The first grant spent the `align` sent when the transit was locked,
    and `freight_1` kept the lock. The second grant sends one more, before
    its `move_granted`, and the rest of the run sends none (#1499)."""
    assembly = running_on()
    press(assembly, *settled("dn_e.A"))
    press(assembly, MOVE_WITHDRAWN, INTO_DN_E)
    assert aligned(assembly, INTO_DN_E["transit"]) == 1
    before = len(assembly.trace.splitlines())

    press(assembly, *settled("dn_e.A", False))

    after = [
        line["event"]
        for line in events(assembly.trace)[before:]
        if line["event"] in ("align", "move_granted")
    ]
    assert after == ["align", "move_granted"]
    assert aligned(assembly, INTO_DN_E["transit"]) == 2

    press(assembly, *settled("dn_w.B"))
    press(assembly, *settled("dn_e.A"))

    assert assembly.dispatcher.state.block_of["freight_1"] == "dn_e"
    assert aligned(assembly, INTO_DN_E["transit"]) == 2


def test_a_move_layout_did_not_take_back_sends_no_second_align() -> None:
    """With no answer to the ask the move stands, and nothing is granted
    again."""
    assembly = running_on()

    press(assembly, *settled("dn_e.A"))
    press(assembly, *settled("dn_e.A", False))
    press(assembly, *settled("dn_w.B"))
    press(assembly, *settled("dn_e.A"))

    assert assembly.dispatcher.state.block_of["freight_1"] == "dn_e"
    assert aligned(assembly, INTO_DN_E["transit"]) == 1


def test_an_answer_that_comes_after_the_dispute_ended_is_taken() -> None:
    """The sensor reads clear before `layout`'s answer arrives. `layout` has
    dropped the move, so the dispatcher takes it back and grants it again at
    once."""
    assembly = running_on()
    press(assembly, *settled("dn_e.A"))
    press(assembly, *settled("dn_e.A", False))

    press(assembly, MOVE_WITHDRAWN, INTO_DN_E)

    assert granted(assembly) == [
        ("freight_1", "dn_w"),
        ("freight_1", "dn_e"),
        ("freight_1", "dn_e"),
    ]


def test_a_second_answer_for_a_move_asked_back_once_is_dropped() -> None:
    """The move granted again was not asked back."""
    assembly = running_on()
    press(assembly, *settled("dn_e.A"))
    press(assembly, MOVE_WITHDRAWN, INTO_DN_E)
    press(assembly, *settled("dn_e.A", False))
    before = len(assembly.trace.splitlines())

    press(assembly, MOVE_WITHDRAWN, INTO_DN_E)

    assert [line["event"] for line in events(assembly.trace)[before:]] == [
        "move_withdrawn"
    ]
    assert assembly.dispatcher.state.active["freight_1"].outstanding is not None


def test_a_reading_on_the_far_sensor_ahead_of_a_train_is_not_the_train() -> None:
    """Line 1, the order: a hand over the far sensor of the block
    `freight_1` is running towards, its head not yet in. The block is
    disputed and the train is not recorded there. Its head comes in under the
    hand: the block stays disputed until that sensor reads clear."""
    assembly = running_on()
    state = assembly.dispatcher.state
    press(assembly, *settled("dn_w.B"))

    press(assembly, *settled("dn_e.B"))

    assert disputed(assembly) == {"blocks": ["dn_e"]}
    assert state.block_of["freight_1"] == "dn_w"

    press(assembly, *settled("dn_e.A"))

    assert disputed(assembly) == {"blocks": ["dn_e"]}
    assert state.block_of["freight_1"] == "dn_e"

    press(assembly, *settled("dn_e.B", False))

    assert disputed(assembly) == {"blocks": []}


def test_a_hand_over_the_far_sensor_of_a_trains_last_block_ends_no_request(
    standing: Assembly,
) -> None:
    """Line 1, the order: the far sensor of the last block of `freight_1`'s
    route reads occupied with the train still short of that block. Its
    request does not complete, and the block is disputed."""
    check(standing)
    press(standing, *settled("dn_w.B", False))
    ask(standing, "freight_1", "dn_w.A")

    press(standing, *settled("dn_w.B"))

    assert events(standing.trace, "request_completed") == []
    assert disputed(standing) == {"blocks": ["dn_w"]}
    assert standing.dispatcher.state.block_of["freight_1"] == "yard_w"


def test_a_reading_on_the_sensor_a_train_leaves_by_releases_nothing(
    standing: Assembly,
) -> None:
    """The order: the block a train leaves is released only once its head is
    in the next. A hand over `yard_w.B`, which `freight_1` leaves by, comes
    and goes with the train still in `yard_w`."""
    check(standing)
    press(standing, *settled("yard_w.B", False))
    ask(standing, "freight_1", "dn_w.A")
    state = standing.dispatcher.state

    press(standing, *settled("yard_w.B"))
    press(standing, *settled("yard_w.B", False))

    assert events(standing.trace, "lock_released") == []
    assert state.locks["yard_w"] == "freight_1"
    assert state.block_of["freight_1"] == "yard_w"

    press(standing, *settled("dn_w.A"))

    assert [line["resources"] for line in events(standing.trace, "lock_released")] == [
        ["yard_w"]
    ]
    assert state.block_of["freight_1"] == "dn_w"


@pytest.mark.parametrize("end", ["A", "B"])
def test_a_train_a_throttle_holds_disputes_nothing_in_its_block(end: str) -> None:
    """Line 2: a person backing a train at a platform. The dispatcher tells
    the table who `state/taken` names."""
    assembly = run_in()
    press(assembly, TAKEN, {"taken": {"freight_1": "a-throttle"}})

    press(assembly, *settled(f"dn_w.{end}"))

    assert disputed(assembly) == {"blocks": []}


def test_a_train_let_go_of_no_longer_explains_its_entry_sensor() -> None:
    """Who holds a train is read as each reading comes."""
    assembly = run_in()
    press(assembly, TAKEN, {"taken": {"freight_1": "a-throttle"}})
    press(assembly, TAKEN, {"taken": {}})

    press(assembly, *settled("dn_w.A"))

    assert disputed(assembly) == {"blocks": ["dn_w"]}


def test_a_dispute_under_a_train_ends_when_the_train_is_placed_again() -> None:
    """The train was pushed by hand onto the sensor behind it. A placement in
    the block it stands in is refused, so the person takes it off and places
    it: the removal leaves the block disputed, and the placement ends it."""
    assembly = run_in()
    press(assembly, *settled("dn_w.A"))
    assert disputed(assembly) == {"blocks": ["dn_w"]}

    press(assembly, PLACEMENT_WANTED, {"train": "freight_1", "block": None})
    assert disputed(assembly) == {"blocks": ["dn_w"]}
    press(assembly, PLACEMENT_WANTED, {"train": "freight_1", "block": "dn_w"})

    assert disputed(assembly) == {"blocks": []}
    assert assembly.dispatcher.state.block_of["freight_1"] == "dn_w"


def test_a_block_a_train_explains_keeps_its_holder_in_a_refusal(
    standing: Assembly,
) -> None:
    """The reading is `express_2`'s, in the block it stands in, so that is who
    `freight_1` waits for (#1164)."""
    reading(standing, OCCUPIED, "up_e")

    obstacle = standing.dispatcher.state.obstacle("up_e", "freight_1")

    assert obstacle == ("held", "up_e", "express_2")


def test_residue_of_a_removal_is_explained(standing: Assembly) -> None:
    """The block a removed train still holds reads occupied until the hand has
    lifted it (ADR-0069, #1164). Its other sensor reading occupied then is
    explained by line 6."""
    press(standing, *settled("yard_w.B", False))
    reading(standing, OCCUPIED, "yard_w")

    press(standing, PLACEMENT_WANTED, {"train": "freight_1", "block": None})

    assert standing.dispatcher.state.residue == {"yard_w"}
    assert disputed(standing) == {"blocks": []}

    press(standing, *settled("yard_w.B"))

    assert disputed(standing) == {"blocks": []}


def test_a_crossing_train_whose_origin_reads_clear_is_not_disputed(
    standing: Assembly,
) -> None:
    """The ordinary railroad: a train that has left its block and not yet read
    occupied in the next is what the picture already says, with the power on."""
    ask(standing, "freight_1", "dn_w.A")

    reading(standing, VACATED, "yard_w")

    assert "freight_1" in standing.dispatcher.state.crossing
    assert disputed(standing) == {"blocks": []}


def test_a_detector_restating_its_level_changes_nothing(standing: Assembly) -> None:
    """A reading is a level, so a repeat is an at-least-once redelivery and a
    no-op (ADR-0047)."""
    reading(standing, OCCUPIED, "up_w")
    before = len(events(standing.trace, "disputed"))

    reading(standing, OCCUPIED, "up_w")

    assert len(events(standing.trace, "disputed")) == before
    assert drains(standing) == []


@pytest.mark.parametrize("value", [DRAINING, OFF])
def test_a_reading_with_the_power_not_on_is_named_too(
    standing: Assembly, value: str
) -> None:
    press(standing, *power(value))

    reading(standing, OCCUPIED, "up_w")

    assert drains(standing) == []
    assert disputed(standing) == {"blocks": ["up_w"]}


def test_the_readings_a_granted_move_explains_ask_for_nothing() -> None:
    """The ordinary railroad, untouched: every reading a scenario produces
    reports on a move the dispatcher granted, so nothing is disputed and the
    requests complete."""
    trace = run(*load("crossover-yard/meet"))

    assert [line["power"] for line in events(trace, "power_wanted")] == [ON]
    assert len(events(trace, "request_completed")) == 3
    assert all(not line["blocks"] for line in events(trace, "disputed"))
