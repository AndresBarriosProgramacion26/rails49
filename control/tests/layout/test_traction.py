"""The traction write: which locomotive, how fast, which way (#296).

The last thing between the device vocabulary and a wheel turning. A `move`
states no speed: the magnitude is the speed limit where the
train's front is (#1659), and the sign is composed here out of two facts
neither of which is on the command: whether the move leaves the end the train
faces — `tc49/schedule/state/facing`, the scheduler's, there being nowhere
else facing lives (ADR-0045) — and which way round each car of the train is
coupled.

The bench railroad's `to_dn` runs `up_w.B` to `dn_e.A`, so a train standing in
`up_w` departs through `up_w.B`: facing `up_w.A-to-B` is nose-first over it
and `up_w.B-to-A` is the same move **propelled**, which is an ordinary
movement and not an error.

No block of the bench railroad gives a speed and these suites name no signal
unless they say so, so every end reads `stop` and a train started out of
`up_w` runs at 30 km/h, the stopping speed a block has where it gives none:
0.12 of the 250 km/h assumed at full, reached 3 s after the start.
"""

from dataclasses import replace

from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import AUTOMATIC

from tc49.bench.runner import DEFAULT_K, NONCE, facing, placement
from tc49.dispatcher import Dispatcher, Incremental
from tc49.layout import LayoutInterface
from tc49.lib.roster import Car, Colour, Coupled, Roster, Train
from tc49.lib.speed_curve import curve_topic
from tc49.scheduler import Scheduler
from tests.harness import load
from tests.invariants import checked
from tests.layout.railroad import (
    ASPECTS,
    FACING,
    NEVER_SILENT_S,
    POWER_WANTED,
    SENSOR,
    WANTED_POINT,
    WANTED_TRACTION,
    Unstamped,
    align,
    arrives,
    build,
    commanded,
    curve,
    energised,
    faces,
    fitted,
    heard,
    line,
    loco,
    move,
    railroad,
    reads,
    removed,
    report,
    runs,
    settle,
    speeds,
    stand,
    stock,
    switches,
    takes,
    turns,
    wired,
)

MOVE_GRANTED = "tc49/dispatch/move_granted"
REQUEST_COMPLETED = "tc49/dispatch/request_completed"


def quiet() -> tuple[InProcessBus, LayoutInterface, Clock]:
    """A fresh app with no sensor and no throttle going silent: under momentum
    a speed here takes longer to reach than the installation's silences, and
    a train is stopped for a block with both sensors unknown and let go of by
    a throttle not heard."""
    return wired(throttle_silence_s=NEVER_SILENT_S, sensor_silence_s=NEVER_SILENT_S)


def ready(train: str, facing: str) -> tuple[InProcessBus, LayoutInterface, Clock]:
    """A live railroad with `train` standing in `up_w` facing as stated, and
    the way over the crossover set."""
    bus, app, clock = quiet()
    energised(bus)
    stand(bus, train, "up_w")
    faces(bus, **{train: facing})
    align(bus, "crossover", "to_dn")
    return bus, app, clock


def test_a_nose_first_move_runs_the_locomotive_forward() -> None:
    """The train faces the end it departs through and the locomotive is
    coupled `forward`, so the speed goes out positive, at the fraction the
    limit's km/h is of the 250 assumed at full (rails49/.github#90)."""
    bus, app, clock = ready("single", "up_w.A-to-B")
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-1:] == [("3", 0.12)]
    assert app.position == {"single": "dn_e"}


def test_a_propelled_move_runs_the_same_locomotive_backwards() -> None:
    """The same train over the same transit, pushed out of the end its nose
    points away from: the same magnitude, negative."""
    bus, app, clock = ready("single", "up_w.B-to-A")
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-1:] == [("3", -0.12)]


def test_a_top_and_tail_set_runs_its_two_locomotives_opposite() -> None:
    """The whole reason orientation is a car's place in its train (ADR-0045):
    a `forward` locomotive at the head and a `reverse` one at the tail are
    told opposite signs by one move."""
    bus, app, clock = ready("topped", "up_w.A-to-B")
    written = commanded(bus)
    move(bus, "topped", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-2:] == [("8", 0.12), ("4", -0.12)]


def test_a_propelled_top_and_tail_set_swaps_both_signs() -> None:
    bus, app, clock = ready("topped", "up_w.B-to-A")
    written = commanded(bus)
    move(bus, "topped", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-2:] == [("8", -0.12), ("4", 0.12)]


def test_a_limit_past_the_top_speed_runs_the_train_at_its_top_speed() -> None:
    """The far signal of `up_w` shows `clear` and the block gives no passing
    speed, so the limit is the train's maximum speed, 500 km/h. A locomotive
    with no measurements is assumed to run 250 km/h at full, and a train
    asked for more runs at that (rails49/.github#90)."""
    bus, app, clock = ready("single", "up_w.A-to-B")
    bus.publish(ASPECTS, {"aspects": {"up_w.B": "clear"}})
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 25.0)

    assert speeds(written)[-1:] == [("3", 1.0)]


def test_a_car_with_no_address_is_not_commanded() -> None:
    """Nothing reads `kind`: the address is what says a car can be told a
    speed, so the van with no decoder is passed over and the locomotive in
    front of it is not."""
    bus, app, clock = ready("van", "up_w.A-to-B")
    written = commanded(bus)
    move(bus, "van", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-1:] == [("9", 0.12)]


def test_a_train_with_no_addressed_car_crosses_and_publishes_nothing() -> None:
    """Not a failure: the train still gets its `align`, its near-end check and
    its crossing record, and there is simply nothing to publish. It needs no
    facing either — there are no wheels here to turn the wrong way."""
    bus, app = build()
    energised(bus)
    stand(bus, "freight_1", "up_w")
    align(bus, "crossover", "to_dn")
    written = commanded(bus)
    move(bus, "freight_1", "crossover", "to_dn", "dn_e", last=True)

    assert speeds(written) == []
    assert app.position == {"freight_1": "dn_e"}


def test_a_train_the_roster_does_not_name_crosses_and_publishes_nothing() -> None:
    """A train off this railroad's roster is a train with no address, which is
    the same answer arrived at one step earlier."""
    bus, app = build()
    energised(bus)
    stand(bus, "stranger", "up_w")
    align(bus, "crossover", "to_dn")
    written = commanded(bus)
    move(bus, "stranger", "crossover", "to_dn", "dn_e", last=True)

    assert speeds(written) == []
    assert app.position == {"stranger": "dn_e"}


def test_the_arrival_writes_zero_to_exactly_the_addresses_commanded() -> None:
    """The train is in the block it was sent to, so every car this move
    commanded is told to stand — and no other. The arrival is the entered
    block's far sensor (#1169)."""
    bus, app, clock = quiet()
    energised(bus)
    stand(bus, "topped", "up_w")
    faces(bus, topped="up_w.A-to-B")
    align(bus, "crossover", "to_dn")
    written = commanded(bus)
    bus.publish(ASPECTS, {"aspects": {"dn_e.B": "clear"}})
    move(bus, "topped", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 25.0)

    reads(bus, "dn_e.A", "occupied")
    reads(bus, "dn_e.B", "occupied")
    settle(bus, app, clock)

    arrives(bus, app, clock, 6.0)
    assert speeds(written)[-2:] == [("8", 0.0), ("4", 0.0)]


def test_the_entry_sensor_stops_nothing_and_the_far_sensor_stops_each_car_once() -> (
    None
):
    """The train runs past its entry sensor, which starts its far stop: it
    slows from the stopping speed it started at, and the far sensor stops
    it, once however often it reads (#1169, #1885)."""
    bus, app, clock = quiet()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    align(bus, "crossover", "to_dn")
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 3.0)
    assert speeds(written)[-1:] == [("3", 0.12)]
    written.clear()

    reads(bus, "dn_e.A", "occupied")
    settle(bus, app, clock)
    assert all(0.0 < speed < 0.12 for _addr, speed in speeds(written))

    reads(bus, "dn_e.B", "occupied")
    settle(bus, app, clock)
    reads(bus, "dn_e.B", "occupied")
    settle(bus, app, clock)

    arrives(bus, app, clock)
    said = [speed for _addr, speed in speeds(written)]
    assert said[-1] == 0.0
    assert said.count(0.0) == 1


def test_a_move_for_a_train_with_no_published_facing_waits_for_one() -> None:
    """Guessing is a locomotive driven the wrong way down the track, so the
    move is held, the train standing where it is, until a facing naming the
    block it departs arrives (ADR-0095)."""
    bus, app, clock = quiet()
    energised(bus)
    stand(bus, "single", "up_w")
    align(bus, "crossover", "to_dn")
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)

    assert speeds(written) == []
    assert app.position == {"single": "up_w"}

    faces(bus, single="up_w.A-to-B")
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-1:] == [("3", 0.12)]
    assert app.position == {"single": "dn_e"}


def test_facing_arriving_after_the_move_runs_the_train_the_way_it_says() -> None:
    """The dispatcher's `move` and the scheduler's facing come from two writers,
    and the bus promises no order between them: the facing arriving second
    still runs the train, with the sign it gives."""
    bus, app, clock = quiet()
    energised(bus)
    stand(bus, "single", "up_w")
    align(bus, "crossover", "to_dn")
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    faces(bus, single="up_w.B-to-A")
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-1:] == [("3", -0.12)]
    assert app.position == {"single": "dn_e"}


def test_a_facing_naming_another_block_is_no_facing_for_this_move() -> None:
    """A facing is a run across one block. One that names a block the train is
    not departing says nothing about this move, and is not read as
    propelled: the move waits for one naming `up_w`."""
    bus, app, clock = ready("single", "up_e.A-to-B")
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)

    assert speeds(written) == []
    assert app.position == {"single": "up_w"}

    faces(bus, single="up_w.A-to-B")
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-1:] == [("3", 0.12)]
    assert app.position == {"single": "dn_e"}


def test_a_facing_outside_the_vocabulary_is_no_facing() -> None:
    """The `<block>.<A-to-B|B-to-A>` form is the vocabulary, and a bare end
    letter is outside it (#241): a value outside it is not guessed
    at, and the move waits for one it can read."""
    bus, app, clock = ready("single", "up_w.B")
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)

    assert speeds(written) == []
    assert app.position == {"single": "up_w"}

    faces(bus, single="up_w.A-to-B")
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-1:] == [("3", 0.12)]
    assert app.position == {"single": "dn_e"}


def test_a_move_held_for_its_facing_is_dropped_for_a_train_placed_elsewhere() -> None:
    """The held move meets every rule again when the facing arrives, and the
    near-end check is one: the train no longer stands at the end it would
    depart through."""
    bus, app = build()
    energised(bus)
    stand(bus, "single", "up_w")
    align(bus, "crossover", "to_dn")
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    stand(bus, "single", "up_e")
    faces(bus, single="up_w.A-to-B")

    assert speeds(written) == []
    assert app.position == {"single": "up_e"}


def test_a_move_held_for_its_facing_is_dropped_for_a_train_lifted_and_set_back() -> (
    None
):
    """A train lifted and set back where it stood is at the near end again,
    but the dispatcher cancelled its request and freed its route on the
    removal: the move held for the facing went with the train (#1056)."""
    bus, _app = build()
    energised(bus)
    stand(bus, "single", "up_w")
    align(bus, "crossover", "to_dn")
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    removed(bus, "single")
    stand(bus, "single", "up_w")
    written = commanded(bus)
    faces(bus, single="up_w.A-to-B")

    assert [speed for _addr, speed in speeds(written) if speed != 0.0] == []


def test_a_move_held_for_its_facing_is_dropped_for_a_train_placed_away_and_back() -> (
    None
):
    """The same with no removal between: a placement elsewhere drops the held
    move, and the placement back where it stood does not restore it (#1056)."""
    bus, _app = build()
    energised(bus)
    stand(bus, "single", "up_w")
    align(bus, "crossover", "to_dn")
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    stand(bus, "single", "up_e")
    stand(bus, "single", "up_w")
    written = commanded(bus)
    faces(bus, single="up_w.A-to-B")

    assert [speed for _addr, speed in speeds(written) if speed != 0.0] == []


def test_a_second_move_for_the_transit_replaces_the_one_held() -> None:
    """One move held per transit: the facing starts the train once, a write
    for each step of the one start."""
    bus, app, clock = quiet()
    energised(bus)
    stand(bus, "single", "up_w")
    align(bus, "crossover", "to_dn")
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    faces(bus, single="up_w.A-to-B")
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-1:] == [("3", 0.12)]
    assert len(written) == 31
    assert app.position == {"single": "dn_e"}


def test_an_unreadable_facing_leaves_the_facing_already_held_alone() -> None:
    """A state topic's value that cannot be read is no value: forgetting every
    train's facing on one bad frame would stop the railroad on a payload."""
    bus, app, clock = ready("single", "up_w.A-to-B")
    bus.publish(FACING, {"facing": "up_w.A-to-B"})
    bus.publish(FACING, {"trains": {"single": "up_w.B-to-A"}})
    bus.drain()
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-1:] == [("3", 0.12)]
    assert app.position == {"single": "dn_e"}


def test_a_train_missing_from_a_value_that_reads_has_no_facing() -> None:
    """The map is adopted whole, a state topic's last value being what facing
    *is*: a train the scheduler no longer names has none here, and its next
    move is held rather than run on a value that has moved on."""
    bus, app, _clock = ready("single", "up_w.A-to-B")
    faces(bus, topped="up_w.A-to-B")
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)

    assert speeds(written) == []
    assert app.position == {"single": "up_w"}


def test_the_facing_left_on_the_topic_is_there_at_startup() -> None:
    """A retained state topic, so the last value is handed over on subscribing
    and the scheduler need not be running for a train to move (ADR-0032)."""
    clock = Clock()
    bus = InProcessBus(clock)
    bus.publish(
        FACING, {"facing": {"single": "up_w.A-to-B"}, "leading": {"single": "head"}}
    )
    bus.drain()

    app = LayoutInterface(
        bus,
        railroad(),
        stock(),
        clock,
        point_gap=0.0,
        sensor_silence_s=NEVER_SILENT_S,
    )
    bus.drain()
    report(bus)
    settle(bus, app, clock)
    switches(bus, AUTOMATIC)
    energised(bus)
    stand(bus, "single", "up_w")
    align(bus, "crossover", "to_dn")
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-1:] == [("3", 0.12)]
    assert app.position == {"single": "dn_e"}


def test_an_older_facing_delivered_late_does_not_turn_a_train_round() -> None:
    """Stamp-guarded like every other state topic this app takes: two values
    of one topic delivered backwards would otherwise leave the older standing,
    which here is a locomotive run the wrong way (#240)."""
    clock = Clock()
    bus = Unstamped(clock)
    app = LayoutInterface(
        bus,
        railroad(),
        stock(),
        clock,
        point_gap=0.0,
        sensor_silence_s=NEVER_SILENT_S,
    )
    bus.drain()
    report(bus)
    settle(bus, app, clock)
    switches(bus, AUTOMATIC)
    energised(bus)
    stand(bus, "single", "up_w")
    align(bus, "crossover", "to_dn")
    head = {"single": "head"}
    bus.publish(
        FACING, {"at": 2.0, "facing": {"single": "up_w.A-to-B"}, "leading": head}
    )
    bus.publish(
        FACING, {"at": 1.0, "facing": {"single": "up_w.B-to-A"}, "leading": head}
    )
    bus.drain()
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-1:] == [("3", 0.12)]
    assert app.position == {"single": "dn_e"}


def test_a_move_held_for_its_align_is_signed_on_the_facing_it_acts_on() -> None:
    """A held command meets every rule at the moment it is acted on and not at
    the moment it arrived, and the sign is no exception: the train was turned
    round while it waited."""
    bus, app, clock = quiet()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    assert speeds(written) == []

    faces(bus, single="up_w.B-to-A")
    align(bus, "crossover", "to_dn")
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-1:] == [("3", -0.12)]
    assert app.position == {"single": "dn_e"}


def test_a_redelivered_move_commands_no_second_start() -> None:
    """The near-end check makes the redelivery a no-op on state alone, and a
    no-op writes no speed: the train has arrived and is not started again."""
    bus, app, clock = ready("single", "up_w.A-to-B")
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)

    # The one start, the first step of its speed.
    assert speeds(written) == [("3", 0.002)]
    runs(bus, app, clock, 3.0)
    assert speeds(written)[-1:] == [("3", 0.12)]
    assert len(written) == 31


def test_nothing_is_commanded_while_the_rails_are_dead() -> None:
    """The power rule bites before the sign is composed: a dead railroad
    turns no wheel and is told nothing."""
    bus, _app = build()
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    align(bus, "crossover", "to_dn")
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)

    assert speeds(written) == []


def test_an_unexplained_reading_stops_nobody() -> None:
    """A level no move explains publishes its own row and nothing else:
    there is no crossing to arrive, so no car is told to stand
    (#1154)."""
    bus, app, clock = wired()
    energised(bus)
    written = commanded(bus)
    bus.publish(SENSOR, {"addr": "dn_e.A", "occupancy": "occupied"})
    bus.drain()
    settle(bus, app, clock)

    assert speeds(written) == []


# -- the railroad comes up at rest -------------------------------------------


def test_a_speed_the_last_session_left_is_zeroed_at_startup() -> None:
    """A traction row is retained, so a bus that outlived the app hands the
    last session's speed straight back, and a translator subscribed to it
    sends that speed at the first connect: the locomotive rolls the moment
    somebody powers the rails, with no grant, the run still held, and nothing
    on the bus that says why (#333).

    So this app opens by wanting zero on every row it finds, the way it
    already opens by wanting the track off (ADR-0054)."""
    clock = Clock()
    bus = InProcessBus(clock)
    bus.publish(f"{WANTED_TRACTION}/10", {"addr": "10", "speed": 0.5})
    bus.drain()

    LayoutInterface(bus, railroad(), stock(), clock)
    bus.drain()

    assert bus.last_values[f"{WANTED_TRACTION}/10"] == {
        "at": 0.0,
        "addr": "10",
        "speed": 0.0,
    }


def test_the_zero_is_written_for_a_locomotive_this_session_never_hears_of() -> None:
    """Every row on the bus and not the ones this app has commanded: the row
    was written by the previous session's dispatcher, and this one's map of
    who is where is empty. A translator standing down cannot reach these
    either — it zeroes the addresses it commanded, and a fresh one has
    commanded none."""
    clock = Clock()
    bus = InProcessBus(clock)
    bus.publish(f"{WANTED_TRACTION}/10", {"addr": "10", "speed": 0.5})
    bus.publish(f"{WANTED_TRACTION}/11", {"addr": "11", "speed": -1.0})
    bus.drain()

    written = commanded(bus)
    LayoutInterface(bus, railroad(), stock(), clock)
    bus.drain()

    assert speeds(written)[-2:] == [("10", 0.0), ("11", 0.0)]


def test_a_point_the_last_session_left_thrown_replays_untouched() -> None:
    """The asymmetry, stated: traction has a resting value and a point has
    none — there is no neutral position to write into the row — so the
    retained belief about where the last session left the blades stands, and
    restoring the route picture is the only answer short of throwing every
    point at startup (#333, ADR-0054)."""
    clock = Clock()
    bus = InProcessBus(clock)
    bus.publish(f"{WANTED_POINT}/12", {"addr": "12", "position": "thrown"})
    bus.drain()

    LayoutInterface(bus, railroad(), stock(), clock)
    bus.drain()

    assert bus.last_values[f"{WANTED_POINT}/12"] == {
        "at": 0.0,
        "addr": "12",
        "position": "thrown",
    }


class FacingLast(InProcessBus):
    """A bus that hands `state/facing` on only once everything else queued
    has been delivered: the dispatcher's `move` reaches `layout` before the
    scheduler's facing for the same arrival, an order the bus allows between
    two writers (BUS.md, "Order from one publisher")."""

    def __init__(self, clock: Clock) -> None:
        super().__init__(clock)
        self._late: list[Payload] = []

    def publish(self, topic: str, payload: Payload) -> None:
        if topic != FACING:
            super().publish(topic, payload)
            return
        self._late.append(payload)

    def drain(self) -> None:
        super().drain()
        while self._late:
            late, self._late = self._late, []
            for payload in late:
                super().publish(FACING, payload)
            super().drain()


def test_a_train_reading_clear_behind_before_occupied_ahead_runs_every_move() -> None:
    """The real apps on one bus, and an addressed `freight_1` shorter than
    the gap to each next block's entry detector: every origin reads clear
    before the next block reads occupied (ADR-0077). Each move of the route
    still runs, because the allocation recording an arrival goes out before
    the grant it leads to, so the scheduler has moved the facing `layout`
    signs the next `move` on (#1038, #1025, ADR-0052)."""
    runs_every_move(InProcessBus)


def test_a_move_reaching_layout_before_its_facing_still_runs() -> None:
    """The same, with each `move` delivered before the facing the scheduler
    published for the same arrival: `layout` holds the move until the facing
    names the block departed, and every move still starts (ADR-0095)."""
    runs_every_move(FacingLast)


def runs_every_move(binding: type[InProcessBus]) -> None:
    """The route of `crossover-yard/meet` run by the real apps on a `binding`, each
    origin reading clear before the next block reads occupied. `layout` acts
    on every move as it is granted, and the train on address `3` runs from
    the first to the far sensor of the last."""
    layout, roster, scenario = load("crossover-yard/meet")
    addressed = replace(
        roster,
        trains={
            **roster.trains,
            "freight_1": Train((Coupled(loco("3")),), colour=Colour.ORANGE),
        },
    )
    clock = Clock()
    bus = binding(clock)
    stood = placement(scenario.trains)
    app = LayoutInterface(
        bus, layout, addressed, clock, position=stood, sensor_silence_s=60.0
    )
    Scheduler(bus, layout, facing(scenario.trains), nonce=NONCE)
    dispatcher = Dispatcher(
        bus, layout, addressed, stood, Incremental(layout, DEFAULT_K)
    )
    checked(bus, layout, addressed)
    switches(bus, AUTOMATIC)
    bus.publish(POWER_WANTED, {"power": "on"})
    energised(bus)
    granted = heard(bus, MOVE_GRANTED)
    completed = heard(bus, REQUEST_COMPLETED)
    written = commanded(bus)
    for block in layout.blocks:
        for end in (f"{block}.A", f"{block}.B"):
            reads(bus, end, "occupied" if block in stood.values() else "clear")
    settle(bus, app, clock)

    bus.publish(
        "tc49/schedule/request_wanted", {"train": "freight_1", "dest": ["yard_e.A"]}
    )
    bus.drain()
    answered = 0
    while len(granted) > answered:
        grant = granted[answered][1]
        answered += 1
        assert app.position["freight_1"] == grant["into"]
        origin = dispatcher.state.block_of["freight_1"]
        for end in (f"{origin}.A", f"{origin}.B"):
            reads(bus, end, "clear")
        settle(bus, app, clock)
        for end in (f"{grant['into']}.A", f"{grant['into']}.B"):
            reads(bus, end, "occupied")
            settle(bus, app, clock)
    arrives(bus, app, clock, 6.0)

    assert [p["into"] for _t, p in granted] == ["dn_w", "dn_e", "yard_e"]
    assert completed
    assert dispatcher.state.block_of["freight_1"] == "yard_e"
    # The train ran from its first move to the far sensor of its last: a
    # move `layout` dropped would have stopped it at the far sensor of the one
    # before. A further move at the speed it runs at writes nothing under
    # momentum, so the writes do not count the moves.
    on_3 = [speed for addr, speed in speeds(written) if addr == "3"]
    assert on_3[0] != 0.0, speeds(written)
    assert on_3.index(0.0) == len(on_3) - 1, speeds(written)


def test_two_locomotives_in_one_train_run_one_speed_on_their_own_curves() -> None:
    """Each car's fraction of the 30 km/h comes off the speed curve for its
    own address: car 4 is coupled `reverse`, so a nose-first move gives it
    the other sign (rails49/.github#90)."""
    bus, app, clock = ready("topped", "up_w.A-to-B")
    fitted(bus, "8", line(120))
    fitted(bus, "4", line(150))
    written = commanded(bus)
    move(bus, "topped", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-2:] == [("8", 0.25), ("4", -0.2)]


def test_a_propelled_train_turns_each_sign_and_keeps_each_fraction() -> None:
    """The same train pushed out: one curve each, whichever way a car runs
    (#1534)."""
    bus, app, clock = ready("topped", "up_w.B-to-A")
    fitted(bus, "8", line(120))
    fitted(bus, "4", line(150))
    written = commanded(bus)
    move(bus, "topped", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-2:] == [("8", -0.25), ("4", 0.2)]


def test_a_car_with_no_curve_row_runs_on_the_assumed_curve() -> None:
    """30 km/h of the 250 assumed at full."""
    bus, app, clock = ready("single", "up_w.A-to-B")
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-1:] == [("3", 0.12)]


def test_a_train_asked_above_its_top_speed_runs_at_it() -> None:
    """The top speed is the lowest of its locomotives' curves, 120 km/h here,
    and every car is given the fraction for it. The limit asked is the
    train's maximum speed, 500 km/h: the far signal of `up_w` shows `clear`
    and the block gives no passing speed."""
    bus, app, clock = ready("topped", "up_w.A-to-B")
    fitted(bus, "8", line(120))
    fitted(bus, "4", line(150))
    bus.publish(ASPECTS, {"aspects": {"up_w.B": "clear"}})
    written = commanded(bus)
    move(bus, "topped", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 12.0)

    assert speeds(written)[-2:] == [("8", 1.0), ("4", -0.8)]


def test_an_addressed_car_of_another_kind_runs_on_its_curve_and_sets_no_top() -> None:
    """A powered coach is written through the curve for its address, and the
    train's top speed is its locomotive's 120 km/h, not the coach's 40: under
    a far signal at `clear` the locomotive is taken to full."""
    powered = Roster(
        "bench",
        {
            "powered": Train(
                (
                    Coupled(loco("3")),
                    Coupled(Car("bench-coach", "passenger", 600, addr="13")),
                ),
                colour=Colour.ORANGE,
            )
        },
    )
    clock = Clock()
    bus = InProcessBus(clock)
    app = LayoutInterface(
        bus,
        railroad(),
        powered,
        clock,
        point_gap=0.0,
        sensor_silence_s=NEVER_SILENT_S,
    )
    bus.drain()
    report(bus)
    settle(bus, app, clock)
    switches(bus, AUTOMATIC)
    energised(bus)
    stand(bus, "powered", "up_w")
    faces(bus, powered="up_w.A-to-B")
    align(bus, "crossover", "to_dn")
    fitted(bus, "3", line(120))
    fitted(bus, "13", line(40))
    bus.publish(ASPECTS, {"aspects": {"up_w.B": "clear"}})
    written = commanded(bus)
    move(bus, "powered", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 12.0)

    assert speeds(written)[-2:] == [("3", 1.0), ("13", 1.0)]


def test_a_curve_row_holds_from_the_next_start_of_its_train() -> None:
    """A row arriving writes nothing, so a pass being timed keeps its speed.
    The next speed asked is still on the assumed curve the train started
    with, down to 30 km/h at 0.12. Once the train has stood, its next start
    is on the row: 30 km/h, a quarter of the 120 the row gives at full."""
    bus, app, clock = ready("single", "up_w.A-to-B")
    takes(bus, "single")
    written = commanded(bus)
    turns(bus, "single", 60)
    runs(bus, app, clock, 6.0)
    assert speeds(written)[-1:] == [("3", 0.24)]
    written.clear()

    fitted(bus, "3", line(120))
    assert speeds(written) == []

    turns(bus, "single", 30)
    assert speeds(written) == [("3", 0.239)]
    runs(bus, app, clock, 6.0)
    assert speeds(written)[-1:] == [("3", 0.12)]

    turns(bus, "single", 0)
    runs(bus, app, clock, 6.0)
    assert speeds(written)[-1:] == [("3", 0.0)]
    turns(bus, "single", 30)
    runs(bus, app, clock, 4.0)
    assert speeds(written)[-1:] == [("3", 0.25)]


def test_a_curve_row_that_comes_while_a_speed_changes_moves_no_step_of_it() -> None:
    """A second into a start to 60 km/h the row comes. The start goes on up
    the assumed curve, and so does each speed asked after it while the train
    runs."""
    bus, app, clock = ready("single", "up_w.A-to-B")
    takes(bus, "single")
    written = commanded(bus)
    turns(bus, "single", 60)
    runs(bus, app, clock, 1.0)
    assert speeds(written)[-1:] == [("3", 0.042)]

    fitted(bus, "3", line(120))
    runs(bus, app, clock, 0.1)
    assert speeds(written)[-1:] == [("3", 0.046)]
    turns(bus, "single", 50)
    runs(bus, app, clock, 4.0)
    assert speeds(written)[-1:] == [("3", 0.2)]

    turns(bus, "single", 30)
    assert speeds(written)[-1:] == [("3", 0.199)]


def test_a_speed_given_back_is_read_off_the_curve_held_then() -> None:
    """A train standing for its far sensor is given its speed back when the
    `clear` has stood, through the curve held at that write and not the one
    held when its move was acted on: the 30 km/h of `dn_e` is a quarter of
    the 120 the row gives at full. The train stands so where its head came
    in with the far sensor's `occupied` having stood (#1492)."""
    bus, app, clock = quiet()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    align(bus, "crossover", "to_dn")
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 1.0)
    reads(bus, "dn_e.B", "occupied")
    runs(bus, app, clock, 0.4)
    reads(bus, "dn_e.A", "occupied")
    assert speeds(written)[-1:] == [("3", 0.0)]

    fitted(bus, "3", line(120))
    reads(bus, "dn_e.B", "clear")
    settle(bus, app, clock)
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-1:] == [("3", 0.25)]


def test_a_curve_row_that_cannot_be_read_leaves_the_curve_held_standing() -> None:
    """Read and never trusted (BUS.md, rule 4): a row whose points do not end
    at fraction 1, one each way, and one whose `addr` is not its topic's
    address, are dropped, and neither address's curve moves (#1534)."""
    bus, app, clock = ready("topped", "up_w.A-to-B")
    fitted(bus, "8", line(120))
    fitted(bus, "4", line(120))
    bus.publish(curve_topic("8"), {**curve("8", line(240)), "points": [[0.5, 9.0]]})
    each_way = {"forward": [[1.0, 9.0]], "reverse": [[1.0, 9.0]]}
    bus.publish(
        curve_topic("8"), {"addr": "8", **each_way, "measurements": 0, "top": 9.0}
    )
    bus.publish(curve_topic("8"), curve("4", line(240)))
    bus.drain()
    written = commanded(bus)
    move(bus, "topped", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-2:] == [("8", 0.25), ("4", -0.25)]


def test_an_older_curve_row_delivered_late_is_ignored() -> None:
    """Stamp-guarded like every other state row this app reads (#240)."""
    clock = Clock()
    bus = Unstamped(clock)
    app = LayoutInterface(
        bus,
        railroad(),
        stock(),
        clock,
        point_gap=0.0,
        sensor_silence_s=NEVER_SILENT_S,
    )
    bus.drain()
    report(bus)
    settle(bus, app, clock)
    switches(bus, AUTOMATIC)
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    align(bus, "crossover", "to_dn")
    bus.publish(curve_topic("3"), {"at": 2.0, **curve("3", line(120))})
    bus.publish(curve_topic("3"), {"at": 1.0, **curve("3", line(240))})
    bus.drain()
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-1:] == [("3", 0.25)]
