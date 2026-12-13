"""What the simulator says about track power, and what it does under it (#702).

The simulator answers the band's power presses as the layout interface does
(ADR-0070). It comes up `off`, stated from its constructor so a joining
client is served a value rather than reading one out of an absence
(ADR-0032), and publishes on `state/power` the word each answered
`power_wanted` commanded, since it has no hardware to report one. `off` is
applied at once and `draining` holds until `state/moving` reads false
(ADR-0078), the rule being `lib.power`'s and the same one the layout keeps.

A `move` starts while the supply is on, so through a drain as well as at
`on`; one arriving while it is off is kept and started at ON if its train
still stands at the near end (#863). A transit under way follows the supply
(#832): through a drain it runs to its sensors, and at an `off` it waits and
goes on at ON with the time it had left.
"""

from collections.abc import Callable

from tc49.bench.runner import placement
from tc49.lib.bus import InProcessBus, Payload
from tc49.lib.clock import Clock
from tc49.simulator import Simulator
from tests.harness import build, events, load

POWER = "tc49/layout/state/power"
POWER_WANTED = "tc49/layout/power_wanted"
SETTLED = "tc49/layout/state/settled/sensor/#"

TRANSIT_S = 10.0
CLEAR_S = 5.0


def simulator() -> tuple[InProcessBus, Clock, Simulator]:
    """The binding under test on a bus of its own, its steel stood where the
    scenario document stands it."""
    layout, _roster, scenario = load("crossover-yard/meet")
    clock = Clock()
    bus = InProcessBus(clock)
    sim = Simulator(
        bus,
        layout,
        clock,
        placement(scenario.trains),
        transit_s=TRANSIT_S,
        clear_s=CLEAR_S,
    )
    bus.drain()
    return bus, clock, sim


def heard(bus: InProcessBus) -> list[str]:
    """Every word `state/power` says from now on."""
    seen: list[str] = []
    bus.subscribe(POWER, lambda topic, payload: seen.append(str(payload["power"])))
    return seen


def press(bus: InProcessBus, payload: Payload) -> None:
    bus.publish(POWER_WANTED, payload)
    bus.drain()


def stamped(bus: InProcessBus, clock: Clock) -> list[tuple[float, str, str]]:
    """The head reaching `dn_w.A` and the tail clearing `yard_w.B`, the readings
    of `move` that a supply going off delays, with the run clock's reading as
    each was published."""
    seen: list[tuple[float, str, str]] = []

    def kept(_topic: str, payload: Payload) -> None:
        reading = (str(payload["addr"]), str(payload["occupancy"]))
        if reading in (("dn_w.A", "occupied"), ("yard_w.B", "clear")):
            seen.append((clock.now, *reading))

    bus.subscribe(SETTLED, kept)
    return seen


def readings(bus: InProcessBus, clock: Clock) -> list[tuple[float, str, str]]:
    """Every settled reading with the run clock's reading as it was published."""
    seen: list[tuple[float, str, str]] = []
    bus.subscribe(
        SETTLED,
        lambda topic, payload: seen.append(
            (clock.now, str(payload["addr"]), str(payload["occupancy"]))
        ),
    )
    return seen


def move(bus: InProcessBus) -> None:
    """freight_1 out of the west yard onto the down line."""
    bus.publish(
        "tc49/layout/move",
        {
            "train": "freight_1",
            "connection": "west_ladder",
            "transit": "to_dn",
            "into": "dn_w",
            "last": True,
        },
    )
    bus.drain()


def test_each_answered_press_is_the_word_on_state_power() -> None:
    """No hardware reports the supply here, so the word commanded is the
    word stated: `on`, `off` and `draining` each appear as pressed, and the
    drain ends `off` once nothing moves."""
    bus, _clock, _sim = simulator()
    seen = heard(bus)
    bus.drain()
    for word in ("on", "off", "on", "draining"):
        press(bus, {"power": word})
    bus.publish("tc49/dispatch/state/moving", {"moving": False})
    bus.drain()
    assert seen == ["off", "on", "off", "on", "draining", "off"]


def test_a_transit_under_way_at_a_cut_goes_on_at_on_with_the_time_it_had_left() -> None:
    """Started at 0 with ten seconds to run, cut at 4 and powered again
    at 20: the head is six seconds out still, so it lands at 26 and the tail
    clears a clearing delay after (ADR-0070, decision 4). Driven live with
    the wait injected; each press lands in the wait that ends at its time."""
    bus, clock, sim = simulator()
    press(bus, {"power": "on"})
    seen = stamped(bus, clock)
    move(bus)

    presses = {4.0: "off", 20.0: "on"}

    def sleep(seconds: float) -> None:
        word = presses.pop(clock.now + seconds, None)
        if word is not None:
            bus.publish(POWER_WANTED, {"power": word})

    sim.run_live(2.0, sleep=sleep, stop=lambda: clock.now >= 40.0)

    assert seen == [
        (26.0, "dn_w.A", "occupied"),
        (26.0 + CLEAR_S, "yard_w.B", "clear"),
    ]


def test_a_cut_delays_each_reading_by_the_time_the_supply_was_off_in_order() -> None:
    """Started at 0 and cut from 4 to 20: the reading at the start has gone, and
    each after it lands sixteen seconds late, keeping its order (#832, #1170)."""
    bus, clock, sim = simulator()
    press(bus, {"power": "on"})
    seen = readings(bus, clock)
    move(bus)

    presses = {4.0: "off", 20.0: "on"}

    def sleep(seconds: float) -> None:
        word = presses.pop(clock.now + seconds, None)
        if word is not None:
            bus.publish(POWER_WANTED, {"power": word})

    sim.run_live(2.0, sleep=sleep, stop=lambda: clock.now >= 50.0)

    assert seen == [
        (0.0, "yard_w.B", "occupied"),
        (26.0, "dn_w.A", "occupied"),
        (26.0 + CLEAR_S, "yard_w.B", "clear"),
        (26.0 + 2 * CLEAR_S, "dn_w.A", "clear"),
        (26.0 + 2 * CLEAR_S, "dn_w.B", "occupied"),
    ]


def test_a_cut_as_a_move_starts_delays_its_first_reading_too() -> None:
    """Every reading is on the queue: one due at the moment of a cut waits for
    the supply with the rest (#832, #1170)."""
    bus, clock, sim = simulator()
    press(bus, {"power": "on"})
    seen = readings(bus, clock)
    move(bus)
    press(bus, {"power": "off"})
    sim.run()
    assert seen == []

    clock.advance(20.0)
    press(bus, {"power": "on"})
    sim.run()
    assert seen[0] == (20.0, "yard_w.B", "occupied")
    assert seen[1] == (20.0 + TRANSIT_S, "dn_w.A", "occupied")


def test_a_batch_run_ends_where_every_queued_event_is_waiting() -> None:
    """A batch run never cuts the power, so this is only for safety: a queue that
    cannot fire is not a queue to wait on."""
    bus, clock, sim = simulator()
    press(bus, {"power": "on"})
    seen = stamped(bus, clock)
    move(bus)
    press(bus, {"power": "off"})
    sim.run()
    assert seen == []
    assert clock.now == 0.0


def test_a_batch_run_says_off_then_on_and_nothing_after() -> None:
    """The bench presses ON after building the simulator and before the run
    (ADR-0070, decision 2), and nothing in the run moves the value again."""
    layout, roster, scenario = load("crossover-yard/meet")
    assembly = build(layout, roster, scenario)
    assembly.simulator.run()

    said = [line["power"] for line in events(assembly.trace, "power")]
    assert said == ["off", "on"]


def test_a_transit_under_way_at_a_drain_runs_to_its_sensors() -> None:
    """A drain keeps the supply on, so a train crossing at the press rolls on
    into the block it was granted, as it does on steel (ADR-0078 decision 4):
    started at 0 and drained at 4, its head lands at 10 and its tail clears
    at 15, the times it had with the power on throughout."""
    bus, clock, sim = simulator()
    press(bus, {"power": "on"})
    seen = stamped(bus, clock)
    move(bus)

    presses = {4.0: "draining"}

    def sleep(seconds: float) -> None:
        word = presses.pop(clock.now + seconds, None)
        if word is not None:
            bus.publish(POWER_WANTED, {"power": word})

    sim.run_live(2.0, sleep=sleep, stop=lambda: clock.now >= 40.0)

    assert seen == [
        (TRANSIT_S, "dn_w.A", "occupied"),
        (TRANSIT_S + CLEAR_S, "yard_w.B", "clear"),
    ]


def test_a_move_granted_while_draining_runs_to_its_sensors_and_the_drain_ends_off() -> (
    None
):
    """A drain keeps the supply on, so a `move` arriving while power reads
    `draining` starts as it does while `on` (#863): its head lands at 10 and
    its tail clears at 15, and `state/moving` reading false after it ends the
    drain in `off`."""
    bus, clock, sim = simulator()
    press(bus, {"power": "on"})
    press(bus, {"power": "draining"})
    said = heard(bus)
    seen = stamped(bus, clock)
    move(bus)
    sim.run()
    bus.publish("tc49/dispatch/state/moving", {"moving": False})
    bus.drain()

    assert seen == [
        (TRANSIT_S, "dn_w.A", "occupied"),
        (TRANSIT_S + CLEAR_S, "yard_w.B", "clear"),
    ]
    assert said == ["draining", "off"]


def drained_off(bus: InProcessBus) -> None:
    """On, drained, and the drain ended `off` with nothing moving."""
    press(bus, {"power": "on"})
    press(bus, {"power": "draining"})
    bus.publish("tc49/dispatch/state/moving", {"moving": False})
    bus.drain()


def test_a_move_granted_while_off_is_kept_and_runs_at_on() -> None:
    """A `move` the dispatcher granted as the drain ended arrives with the
    supply off: it is kept, not dropped, and nothing fires while off. At ON
    it starts, so the head lands a transit delay after the press (#863)."""
    bus, clock, sim = simulator()
    drained_off(bus)
    seen = stamped(bus, clock)
    move(bus)
    sim.run()
    assert seen == []

    clock.advance(20.0)
    press(bus, {"power": "on"})
    sim.run()
    assert seen == [
        (20.0 + TRANSIT_S, "dn_w.A", "occupied"),
        (20.0 + TRANSIT_S + CLEAR_S, "yard_w.B", "clear"),
    ]


def test_a_kept_move_whose_train_was_taken_off_is_dropped_at_on() -> None:
    """The kept move meets the near-end check again at ON: a train a hand
    lifted off meanwhile stands nowhere, so the move is dropped (#863)."""
    bus, clock, sim = simulator()
    drained_off(bus)
    seen = stamped(bus, clock)
    move(bus)
    bus.publish("tc49/dispatch/train_removed", {"train": "freight_1"})
    bus.drain()

    press(bus, {"power": "on"})
    sim.run()
    assert seen == []


def test_a_drain_ends_off_and_on_resumes_what_off_left() -> None:
    """Drained at 4 with the moving row still true, so the head lands at 10
    with the supply on; `state/moving` reading false at 12 ends the drain in
    `off` with the tail three seconds short. `on` at 20 lets it clear at 23."""
    bus, clock, sim = simulator()
    press(bus, {"power": "on"})
    said = heard(bus)
    seen = stamped(bus, clock)
    move(bus)

    def drained() -> None:
        bus.publish("tc49/dispatch/state/moving", {"moving": False})

    def pressed(word: str) -> Callable[[], None]:
        return lambda: bus.publish(POWER_WANTED, {"power": word})

    acts = {4.0: pressed("draining"), 12.0: drained, 20.0: pressed("on")}

    def sleep(seconds: float) -> None:
        act = acts.pop(clock.now + seconds, None)
        if act is not None:
            act()

    sim.run_live(1.0, sleep=sleep, stop=lambda: clock.now >= 40.0)

    assert said == ["on", "draining", "off", "on"]
    assert seen == [
        (TRANSIT_S, "dn_w.A", "occupied"),
        (23.0, "yard_w.B", "clear"),
    ]
