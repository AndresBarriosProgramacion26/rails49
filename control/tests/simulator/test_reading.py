"""Every payload the layout interface is handed is read (#262).

Rule 4: the bus authenticates no publisher, so a leaf naming `layout` or
`dispatch` says which component answers for it and nothing about who published
this frame. The binding that runs the railroad may not be taken down by one —
a `move` and a placement today come from the dispatcher, and under
MQTT it is another container. What cannot be read is dropped, and the
next honest frame is acted on as if the drop had never happened.

Driven at the layout interface: a command in, sensor events out.
"""

from typing import cast

from tc49.bench.runner import placement
from tc49.lib.bus import InProcessBus, Payload
from tc49.lib.clock import Clock
from tc49.simulator import Simulator
from tests.harness import load
from tests.simulator.test_placement import MOVE, simulator, tick

HONEST: Payload = {
    "train": "freight_1",
    "connection": "west_ladder",
    "transit": "to_dn",
    "into": "dn_w",
    "last": True,
}
"""One command as the dispatcher publishes it: freight_1 stands in `yard_w`, and
`west_ladder.to_dn` joins `yard_w.B` to `dn_w.A`."""


def sensors(bus: InProcessBus) -> list[tuple[str, object]]:
    """Each settled reading from here on, the sensor and its level."""
    seen: list[tuple[str, object]] = []
    bus.subscribe(
        "tc49/layout/state/settled/sensor/#",
        lambda _topic, payload: seen.append(
            (str(payload["addr"]), payload["occupancy"])
        ),
    )
    return seen


def build() -> tuple[InProcessBus, Simulator]:
    layout, _roster, scenario = load("crossover-yard/meet")
    bus = InProcessBus(Clock())
    return bus, simulator(bus, layout, placement(scenario.trains))


def send(bus: InProcessBus, topic: str, payload: object) -> None:
    bus.publish(topic, cast(Payload, payload))
    bus.drain()


def test_a_command_carrying_a_field_the_binding_does_not_know_still_moves() -> None:
    """Unknown fields are ignored, which is what lets the inventory grow one
    without every binding being rebuilt (BUS.md)."""
    bus, sim = build()
    seen = sensors(bus)

    send(bus, MOVE, {**HONEST, "aspect": "clear", "id": "freight_1-1"})
    tick(sim)
    assert ("dn_w.A", "occupied") in seen


def test_a_placement_that_cannot_be_read_moves_no_steel() -> None:
    """`train_placed` is the one thing besides a `move` that moves a train,
    so a frame claiming to be one is a frame claiming to have lifted a
    locomotive. Where the steel stands is what none of these touches and the
    honest placement after them does, read off the block the next move
    leaves.

    A null block is dropped with the unreadable ones: the fact never carries
    one — a train off the layout is `train_removed` — so a null says nothing
    about where steel stands (ADR-0039).
    """
    bus, sim = build()

    unreadable: list[object] = [
        "freight_1 in up_w",
        {},
        {"train": "freight_1"},  # no block, which is not the same as a null one
        {"block": "up_w"},
        {"train": None, "block": "up_w"},
        {"train": "freight_1", "block": 7},
        {"train": "freight_1", "block": None},
    ]
    for payload in unreadable:
        send(bus, "tc49/dispatch/train_placed", payload)

    # Still standing where the document stood it, so this is the move it can
    # make and `yard_w` is the block it leaves.
    seen = sensors(bus)
    send(bus, MOVE, HONEST)
    tick(sim)
    assert ("yard_w.B", "clear") in seen

    send(bus, "tc49/dispatch/train_placed", {"train": "freight_1", "block": "up_w"})
    send(
        bus,
        MOVE,
        {
            "train": "freight_1",
            "connection": "crossover",
            "transit": "up_to_dn",
            "into": "dn_e",
            "last": True,
        },
    )
    tick(sim)
    assert ("up_w.B", "clear") in seen


def test_a_removal_that_cannot_be_read_takes_no_steel_away() -> None:
    """The other half: a frame that names no train names no steel to take
    off, so the railroad is left as it was and the train still moves."""
    bus, sim = build()

    for payload in ("freight_1", {}, {"train": None}, {"trains": ["freight_1"]}):
        send(bus, "tc49/dispatch/train_removed", payload)

    seen = sensors(bus)
    send(bus, MOVE, HONEST)
    tick(sim)
    assert ("yard_w.B", "clear") in seen


def test_an_align_carrying_anything_at_all_is_harmless() -> None:
    """The other command: a payload that cannot be read is dropped and lists
    no transit (#1425). The honest `move` behind it still crosses."""
    bus, sim = build()
    seen = sensors(bus)

    for payload in ("west_ladder.to_dn", {}, {"points": None}):
        send(bus, "tc49/layout/align", payload)
    send(bus, MOVE, HONEST)
    tick(sim)
    assert ("dn_w.A", "occupied") in seen
