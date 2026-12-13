"""A short train stops centered in a `centered` block, with every app that has
a say in it on one bus (#1663, GLOSSARY.md, **Stop position**).

`layout`, the scheduler and the dispatcher on the line of
`test_far_sensor_stop.py`, `b` `centered`, with `tc49.lib.invariants` held
throughout. `freight` is one 600 mm locomotive, shorter than the 1000 mm
blocks, with maximum speed 30 km/h. The dispatcher ends a request when the
whole train is in its last block, and `layout` ends the move there too: the
train stops with its middle near the middle of `b`, short of `b.B`, and both
of `b`'s sensors read `clear`.
"""

from dataclasses import replace

from tc49.bench.runner import DEFAULT_K, NONCE
from tc49.dispatcher import Dispatcher, Incremental
from tc49.layout import LayoutInterface
from tc49.lib.bus import InProcessBus, Payload
from tc49.lib.clock import Clock
from tc49.lib.inventory import AUTOMATIC
from tc49.lib.layout import Layout
from tc49.lib.roster import Colour, Coupled, Roster, Train
from tc49.scheduler import Scheduler
from tests.invariants import checked
from tests.layout.railroad import (
    MOVING,
    POWER_WANTED,
    commanded,
    energised,
    heard,
    loco,
    reads,
    runs,
    settle,
    speeds,
    switches,
)
from tests.system.test_far_sensor_stop import MOVE_GRANTED, REQUEST_COMPLETED

BLOCKS = ("a", "b", "c", "d")
TRAIN = "freight"


def line() -> Layout:
    """The line, every block 1000 mm long, `b` `centered`."""
    return Layout.from_document(
        {
            "layout": "line",
            "blocks": {
                block: {"length": 1000}
                | ({"stop_position": "centered"} if block == "b" else {})
                for block in BLOCKS
            },
            "connections": {
                "ab": {"transits": {"t": ["a.B", "b.A"]}},
                "bc": {"transits": {"t": ["b.B", "c.A"]}},
                "cd": {"transits": {"t": ["c.B", "d.A"]}},
            },
        }
    )


class Railroad:
    """Every app on one bus, `freight` standing in `a` nose to `a.B`, live
    and in `automatic`."""

    def __init__(self) -> None:
        layout = line()
        engine = Coupled(replace(loco("3"), max_speed=30.0))
        roster = Roster("line", {TRAIN: Train((engine,), colour=Colour.ORANGE)})
        self.clock = Clock()
        self.bus = InProcessBus(self.clock)
        stood = {TRAIN: "a"}
        self.app = LayoutInterface(
            self.bus, layout, roster, self.clock, position=stood, sensor_silence_s=60.0
        )
        Scheduler(self.bus, layout, {TRAIN: "a.A-to-B"}, nonce=NONCE)
        Dispatcher(self.bus, layout, roster, stood, Incremental(layout, DEFAULT_K))
        checked(self.bus, layout, roster)
        switches(self.bus, AUTOMATIC)
        self.bus.publish(POWER_WANTED, {"power": "on"})
        energised(self.bus)
        for block in BLOCKS:
            reads(self.bus, f"{block}.A", "clear")
            reads(self.bus, f"{block}.B", "occupied" if block == "a" else "clear")
        settle(self.bus, self.app, self.clock)
        self.granted = heard(self.bus, MOVE_GRANTED)
        self.completed = heard(self.bus, REQUEST_COMPLETED)
        self.written: list[tuple[str, Payload]] = commanded(self.bus)
        self.bus.drain()
        self.written.clear()

    def read(self, end: str, level: str = "occupied") -> None:
        reads(self.bus, end, level)
        settle(self.bus, self.app, self.clock)

    def runs(self, seconds: float) -> None:
        runs(self.bus, self.app, self.clock, seconds)

    def requests(self, dest: str) -> None:
        self.bus.publish(
            "tc49/schedule/request_wanted", {"train": TRAIN, "dest": [dest]}
        )
        self.bus.drain()

    def kmh(self) -> float:
        """The last speed written, in scale km/h."""
        return round(speeds(self.written)[-1][1] * 250, 3)

    def level(self, end: str) -> object:
        return self.bus.last_values[f"tc49/layout/state/settled/sensor/{end}"][
            "occupancy"
        ]

    def moving(self) -> bool:
        return bool(self.bus.last_values[MOVING]["moving"])


def centered() -> Railroad:
    """`freight` asked into `b`, run in, and stopped centered."""
    railroad = Railroad()
    railroad.requests("b.A")
    railroad.runs(3.0)
    railroad.read("b.A")
    railroad.read("a.B", "clear")
    railroad.read("b.A", "clear")
    railroad.runs(30.0)
    return railroad


def test_a_short_trains_request_into_a_centered_block_ends_with_it_at_rest() -> None:
    railroad = centered()

    assert len(railroad.completed) == 1
    assert railroad.kmh() == 0.0
    assert railroad.level("b.A") == "clear"
    assert railroad.level("b.B") == "clear"
    assert railroad.moving() is False


def test_a_request_out_by_the_far_end_is_granted_and_the_train_arrives() -> None:
    railroad = centered()

    railroad.requests("c.A")
    railroad.runs(3.0)
    assert [payload["into"] for _topic, payload in railroad.granted] == ["b", "c"]
    assert railroad.kmh() > 0.0

    railroad.read("b.B")
    railroad.read("c.A")
    railroad.read("b.B", "clear")
    railroad.read("c.A", "clear")
    railroad.read("c.B")
    railroad.runs(2.0)

    assert len(railroad.completed) == 2
    assert railroad.kmh() == 0.0
    assert railroad.moving() is False
