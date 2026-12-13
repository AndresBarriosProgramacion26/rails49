"""A train whose route goes on through a `centered` loop track does not stop
in it, with every app that has a say in it on one bus (#1681).

`layout`, the scheduler and the dispatcher on a line `a`, `b`, `c`, `d`, in
`automatic`, with `tc49.lib.invariants` held throughout, in N, on the assumed
speed curve. Every block is 1600 mm long, with 400 mm between the sensors
either side of a connection, and `b` is `centered`. `b` is a loop track: one
connection holds the transit into it and the transit out of it. The two
exclude each other and ask points 1 and 2 for opposite positions, so the
dispatcher sends the `align` of the transit out only once the train has
released the transit in, with its tail in `b` (#1430), and three points at a
point gap of 1.0 s follow.

`express` is one locomotive 1300 mm long, shorter than `b`. The test counts
where its front is from the speeds written, a step of `STEP_S` at a time, and
each sensor reads `occupied` while the train is over it.

A request that ends in `b` ends in a centered stop. A request that goes on
takes the far stop in `b`: the train runs on towards `b.B` while its points
are thrown, and is written no `0.0` there.
"""

from tc49.bench.runner import DEFAULT_K, NONCE
from tc49.dispatcher import Dispatcher, Incremental
from tc49.layout import LayoutInterface
from tc49.layout.interface import STEP_S
from tc49.lib.bus import InProcessBus, Payload
from tc49.lib.clock import Clock
from tc49.lib.inventory import AUTOMATIC
from tc49.lib.layout import Layout
from tc49.lib.roster import Car, Colour, Coupled, Roster, Train
from tc49.lib.settings import mm_per_s
from tc49.scheduler import Scheduler
from tests.invariants import checked
from tests.layout.railroad import (
    NEVER_SILENT_S,
    POWER_WANTED,
    commanded,
    elapse,
    energised,
    heard,
    reads,
    settle,
    speeds,
    switches,
)

BLOCKS = ("a", "b", "c", "d")
TRAIN = "express"
REQUEST_COMPLETED = "tc49/dispatch/request_completed"

BLOCK_MM = 1600
BETWEEN_MM = 400
"""Between the sensors either side of a connection."""
TRAIN_MM = 1300
ASSUMED_KMH = 250.0
"""The speed at full on the curve assumed where no row has come."""

SENSORS: dict[str, float] = {
    f"{block}.{end}": at * (BLOCK_MM + BETWEEN_MM) + (BLOCK_MM if end == "B" else 0)
    for at, block in enumerate(BLOCKS)
    for end in "AB"
}
"""Where each sensor is along the line, in mm from `a.A`."""


def line() -> Layout:
    """The line, `b` `centered`, with the transit into `b` and the transit
    out of it in one connection, not concurrent."""
    return Layout.from_document(
        {
            "layout": "line",
            "blocks": {
                block: {"length": BLOCK_MM}
                | ({"stop_position": "centered"} if block == "b" else {})
                for block in BLOCKS
            },
            "connections": {
                "loop": {
                    "transits": {"in": ["a.B", "b.A"], "out": ["b.B", "c.A"]},
                    "points": {
                        "in": [
                            {"addr": "1", "position": "closed"},
                            {"addr": "2", "position": "thrown"},
                        ],
                        "out": [
                            {"addr": "1", "position": "thrown"},
                            {"addr": "3", "position": "closed"},
                            {"addr": "2", "position": "closed"},
                        ],
                    },
                },
                "cd": {"transits": {"t": ["c.B", "d.A"]}},
            },
        }
    )


class Railroad:
    """Every app on one bus, `express` standing in `a` with its front at
    `a.B`, live and in `automatic`, the point gap 1.0 s."""

    def __init__(self) -> None:
        layout = line()
        engine = Car(
            "express-1300",
            "locomotive",
            TRAIN_MM,
            addr="3",
            acceleration=30.0,
            deceleration=45.0,
            max_speed=120.0,
            full_power=33.0,
        )
        roster = Roster(
            "line", {TRAIN: Train((Coupled(engine),), colour=Colour.ORANGE)}
        )
        self.clock = Clock()
        self.bus = InProcessBus(self.clock)
        stood = {TRAIN: "a"}
        self.app = LayoutInterface(
            self.bus,
            layout,
            roster,
            self.clock,
            position=stood,
            point_gap=1.0,
            sensor_silence_s=NEVER_SILENT_S,
            scale="N",
        )
        Scheduler(self.bus, layout, {TRAIN: "a.A-to-B"}, nonce=NONCE)
        Dispatcher(self.bus, layout, roster, stood, Incremental(layout, DEFAULT_K))
        checked(self.bus, layout, roster)
        switches(self.bus, AUTOMATIC)
        self.bus.publish(POWER_WANTED, {"power": "on"})
        energised(self.bus)
        self.front = SENSORS["a.B"]
        self.said: dict[str, str] = {}
        self.report()
        settle(self.bus, self.app, self.clock)
        self.completed = heard(self.bus, REQUEST_COMPLETED)
        self.written: list[tuple[str, Payload]] = commanded(self.bus)
        self.bus.drain()
        self.written.clear()

    def report(self) -> None:
        """Each sensor whose reading changed saying it: `occupied` while the
        train is over it, front to tail."""
        for end, at in SENSORS.items():
            over = self.front - TRAIN_MM <= at <= self.front
            level = "occupied" if over else "clear"
            if self.said.get(end) != level:
                self.said[end] = level
                reads(self.bus, end, level)

    def kmh(self) -> float:
        """The speed last written, in scale km/h, and 0 with none written."""
        written = speeds(self.written)
        return abs(written[-1][1]) * ASSUMED_KMH if written else 0.0

    def step(self) -> None:
        """A step of `STEP_S`: the front carried on at the speed last
        written, the sensors saying what they read, and the loop's turn."""
        elapse(self.clock, STEP_S)
        self.front += mm_per_s(self.kmh(), "N") * STEP_S
        self.report()
        self.app.settle()
        self.bus.drain()

    def runs(self, seconds: float) -> None:
        for _step in range(round(seconds / STEP_S)):
            self.step()

    def runs_to(self, end: str, within: float = 180.0) -> None:
        """Steps until the train's front reaches the sensor at `end`."""
        for _step in range(round(within / STEP_S)):
            if self.front >= SENSORS[end]:
                return
            self.step()
        raise AssertionError(f"the front is at {self.front:.0f} mm, short of {end}")

    def requests(self, dest: str) -> None:
        self.bus.publish(
            "tc49/schedule/request_wanted", {"train": TRAIN, "dest": [dest]}
        )
        self.bus.drain()

    def stops(self) -> int:
        """How many times the train has been written `0.0`."""
        return sum(speed == 0.0 for _addr, speed in speeds(self.written))

    def level(self, end: str) -> object:
        return self.bus.last_values[f"tc49/layout/state/settled/sensor/{end}"][
            "occupancy"
        ]


def test_a_train_whose_route_goes_on_is_written_no_stop_in_the_loop_track() -> None:
    railroad = Railroad()
    railroad.requests("d.A")

    railroad.runs_to("c.A")

    assert railroad.stops() == 0


def test_a_train_whose_request_ends_in_the_loop_track_rests_between_its_sensors() -> (
    None
):
    railroad = Railroad()
    railroad.requests("b.A")

    railroad.runs(60.0)

    assert len(railroad.completed) == 1
    assert railroad.kmh() == 0.0
    assert railroad.stops() == 1
    assert railroad.level("b.A") == "clear"
    assert railroad.level("b.B") == "clear"
