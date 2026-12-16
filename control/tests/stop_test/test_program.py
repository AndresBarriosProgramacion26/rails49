"""The stop test on one bus with every app that has a say in a run
(rails49/.github#90).

`layout`, the scheduler and the dispatcher, assembled as
`tests/system/test_far_sensor_stop.py` assembles them, with
`tc49.lib.invariants` held throughout, in `manual` with the power on.
`StopTest` is on the same bus, with a stub of `Rows`. Time passes in steps of
0.1 s, each `layout.settle()`, `StopTest.settle()` and a drain, and the
sensors are told what the steel would make them read.

The railroad is two terminal blocks, `west` and `east`, `west.B` joined to
`east.A`, 1000 mm each. `freight`, one locomotive at address `3`, stands in
`west` nose to `west.B` unless a test places it the other way round. The
drawing names `east.B`'s sensor `cam/east_far`
and says nothing for the other ends.
"""

from collections.abc import Callable
from itertools import pairwise

import pytest
from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import AUTOMATIC, MANUAL

from tc49.bench.runner import DEFAULT_K, NONCE
from tc49.dispatcher import Dispatcher, Incremental
from tc49.layout import LayoutInterface
from tc49.layout.momentum import STEP_S
from tc49.lib.layout import Layout
from tc49.lib.roster import Car, Colour, Coupled, Roster, Train
from tc49.lib.settings import kmh
from tc49.scheduler import Scheduler
from tc49.stop_test.cli import sensor_name
from tc49.stop_test.occupancy import Row, RowFailed, RowPoint
from tc49.stop_test.plan import Plan
from tc49.stop_test.program import ALIVE_S, RUN_LIMIT_S, StopTest, refusal
from tests.invariants import checked
from tests.layout.railroad import (
    DEVICE_TRACK,
    POWER_WANTED,
    SENSOR,
    TAKE_WANTED,
    THROTTLE_ALIVE,
    THROTTLE_WANTED,
    energised,
    heard,
    loco,
    reads,
    switches,
    takes,
)

TRAIN = "freight"
THROTTLE = "stop-test-0badcafe"
TAKEN = "tc49/layout/state/taken"
REQUEST_WANTED = "tc49/schedule/request_wanted"
REVERSAL_WANTED = "tc49/schedule/reversal_wanted"
MOVE_GRANTED = "tc49/dispatch/move_granted"
TRACTION = "tc49/layout/state/wanted/traction/3"
SPEED_KMH = 30.0
FAR_ROW = Row(
    (RowPoint(0, 0.95, True), RowPoint(2, 0.9, True), RowPoint(4, 0.1, False)),
    "20261202T201405.123456Z.jpg",
)


def line(blocks: tuple[str, ...]) -> Layout:
    """`blocks` in a line, each 1000 mm, each `B` joined to the next one's
    `A`."""
    return Layout.from_document(
        {
            "layout": "line",
            "blocks": {block: {"length": 1000} for block in blocks},
            "connections": {
                f"{one}{two}": {"transits": {"t": [f"{one}.B", f"{two}.A"]}}
                for one, two in pairwise(blocks)
            },
        }
    )


def drawing(blocks: tuple[str, ...]) -> dict[str, object]:
    """The drawing, as the store serves it: `east.B`'s sensor named
    `cam/east_far`, every other end left to its own name."""
    return {
        "drawing": "line",
        "units": "mm",
        "symbols": {
            block: {"kind": "block", "length": 1000, "at": [10 * n, 0]}
            | ({"sensors": {"B": "cam/east_far"}} if block == "east" else {})
            for n, block in enumerate(blocks)
        },
    }


class Rows:
    """The stub of occupancy-service: each ask recorded, `FAR_ROW` answered,
    or `RowFailed` raised once `fails` is set."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, str]] = []
        self.fails = False

    def row(self, sensor: str, away_from: str) -> Row:
        self.asked.append((sensor, away_from))
        if self.fails:
            raise RowFailed("409 row/unscored drift")
        return FAR_ROW


class Railroad:
    """Every app on one bus, `freight` standing in the first block facing
    `facing`, the railroad live and in `manual`, and the stop test asked to
    run `runs` times between `between`."""

    def __init__(
        self,
        blocks: tuple[str, ...] = ("west", "east"),
        between: tuple[str, str] = ("west", "east"),
        runs: int = 2,
        cars: tuple[Car, ...] = (loco("3"),),
        start: bool = True,
        facing: str = "A-to-B",
    ) -> None:
        self.layout = line(blocks)
        roster = Roster(
            "line",
            {TRAIN: Train(tuple(Coupled(car) for car in cars), colour=Colour.ORANGE)},
        )
        self.clock = Clock()
        self.bus = InProcessBus(self.clock)
        self.program: StopTest | None = None
        first = blocks[0]
        stood = {TRAIN: first}
        self.app = LayoutInterface(
            self.bus,
            self.layout,
            roster,
            self.clock,
            position=stood,
            sensor_silence_s=600.0,
        )
        Scheduler(self.bus, self.layout, {TRAIN: f"{first}.{facing}"}, nonce=NONCE)
        Dispatcher(
            self.bus, self.layout, roster, stood, Incremental(self.layout, DEFAULT_K)
        )
        checked(self.bus, self.layout, roster)
        switches(self.bus, MANUAL)
        self.bus.publish(POWER_WANTED, {"power": "on"})
        energised(self.bus)
        for block in blocks:
            reads(self.bus, f"{block}.A", "clear")
            reads(self.bus, f"{block}.B", "occupied" if block == first else "clear")
        self.step(0.5)
        drawn = drawing(blocks)
        self.plan = Plan(
            railroad="line",
            train=TRAIN,
            roster=roster,
            blocks=between,
            speed_kmh=SPEED_KMH,
            runs=runs,
            layout=self.layout,
            sensors={
                f"{block}.{end}": sensor_name(drawn, f"{block}.{end}")
                for block in between
                for end in "AB"
            },
            scale="N",
        )
        self.rows = Rows()
        self.sent = {
            topic: heard(self.bus, topic)
            for topic in (
                TAKE_WANTED,
                THROTTLE_ALIVE,
                THROTTLE_WANTED,
                REQUEST_WANTED,
                REVERSAL_WANTED,
            )
        }
        self.order: list[tuple[float, str, Payload]] = []
        self.bus.subscribe(
            "tc49/#",
            lambda topic, payload: self.order.append((self.clock.now, topic, payload)),
        )
        if start:
            self.start()

    def start(self) -> StopTest:
        self.program = StopTest(self.bus, self.clock, self.plan, self.rows, THROTTLE)
        self.bus.drain()
        return self.program

    @property
    def test(self) -> StopTest:
        assert self.program is not None
        return self.program

    def step(self, seconds: float) -> None:
        """Time passing in steps of 0.1 s, as the loop makes it pass."""
        for _step in range(round(seconds / STEP_S)):
            # Rounded to six places: `StopTest.settle` compares the unrounded
            # reading with `stood + STAND_S`, and twenty unrounded steps can sum
            # short of it, which puts the lever back a step late in
            # `test_the_lever_goes_back_to_0_two_seconds_after_the_train_stands`.
            self.clock.advance(round(self.clock.now + STEP_S, 6))
            self.app.settle()
            if self.program is not None:
                self.program.settle()
            self.bus.drain()

    def until(self, done: Callable[[], bool], limit_s: float = 200.0) -> None:
        """Time passing until `done`, at most `limit_s`."""
        for _step in range(round(limit_s / STEP_S)):
            if done():
                return
            self.step(STEP_S)
        assert done(), f"not done within {limit_s} s"

    def read(self, end: str, level: str) -> None:
        reads(self.bus, end, level)

    def frames(self, topic: str) -> list[Payload]:
        return [payload for _topic, payload in self.sent[topic]]

    def levers(self) -> list[float]:
        return [
            payload["speed"]
            for payload in self.frames(THROTTLE_WANTED)
            if payload.get("throttle") == THROTTLE
        ]

    def lever_asked(self, count: int) -> Callable[[], bool]:
        return lambda: len(self.levers()) >= count

    def drives(
        self,
        stands: str,
        leaves: str,
        entry: str,
        far: str,
        through_s: float = 4.0,
        before_s: float = 4.0,
    ) -> None:
        """The steel under a train that stands at `stands`, leaves its block by
        `leaves` and runs into the next by `entry` to its far sensor `far`:
        its head at `entry` `before_s` after the lever was turned, and at
        `far` `through_s` later. Run once the lever has been turned."""
        self.step(1.0)
        if stands != leaves:
            self.read(stands, "clear")
            self.read(leaves, "occupied")
        self.step(before_s - 1.0)
        self.read(entry, "occupied")
        self.step(0.5)
        self.read(leaves, "clear")
        self.step(0.5)
        self.read(entry, "clear")
        self.step(through_s - 1.0)
        self.read(far, "occupied")

    def when(self, topic: str, matches: Callable[[Payload], bool]) -> list[float]:
        """The clock's reading at each frame on `topic` that `matches`."""
        return [
            at for at, said, payload in self.order if said == topic and matches(payload)
        ]

    def topics(self) -> list[str]:
        """Every topic published from the start of the test, in order."""
        return [topic for _at, topic, _payload in self.order]


def taken(railroad: Railroad) -> dict[str, str]:
    return railroad.bus.last_values.get(TAKEN, {}).get("taken", {})


def asked(railroad: Railroad) -> list[str]:
    """The requests and the turns the stop test sent, in order."""
    return [
        topic
        for topic in railroad.topics()
        if topic in (REQUEST_WANTED, REVERSAL_WANTED)
    ]


def written(railroad: Railroad, request: int) -> list[float]:
    """The speeds other than `0.0` written to the locomotive from the
    `request`th request on, counted from 1."""
    since = railroad.when(REQUEST_WANTED, lambda frame: True)[request - 1]
    return [
        payload["speed"]
        for at, topic, payload in railroad.order
        if topic == TRACTION and at >= since and payload["speed"] != 0.0
    ]


def directions(railroad: Railroad) -> list[str]:
    return [run.direction for run in railroad.test.runs]


# -- taking the train ---------------------------------------------------------


def test_the_train_is_taken_and_its_throttle_says_it_is_alive_once_a_second() -> None:
    railroad = Railroad()

    assert railroad.frames(TAKE_WANTED) == [{"train": TRAIN, "throttle": THROTTLE}]
    assert taken(railroad) == {TRAIN: THROTTLE}

    said = len(railroad.frames(THROTTLE_ALIVE))
    railroad.step(ALIVE_S * 3)
    alive = railroad.frames(THROTTLE_ALIVE)
    assert len(alive) - said == 3
    assert alive[-1] == {"throttle": THROTTLE}


# -- two runs -----------------------------------------------------------------


def there_and_back(railroad: Railroad) -> None:
    """The two runs, `west` to `east` and back, the steel under each."""
    railroad.until(railroad.lever_asked(1))
    railroad.drives(stands="west.B", leaves="west.B", entry="east.A", far="east.B")
    railroad.until(railroad.lever_asked(3))
    railroad.drives(stands="east.B", leaves="east.A", entry="west.B", far="west.A")
    railroad.until(lambda: railroad.test.done)


def test_two_runs_go_there_and_back_and_release_the_train() -> None:
    railroad = Railroad()
    there_and_back(railroad)

    assert [frame["dest"] for frame in railroad.frames(REQUEST_WANTED)] == [
        ["east"],
        ["west"],
    ]
    assert railroad.rows.asked == [("cam/east_far", "east.A"), ("west.A", "west.B")]
    # A train run nose-first into a terminal block faces the buffer, so it is
    # turned before the way back, and leaves by the end it faces.
    assert railroad.frames(REVERSAL_WANTED) == [{"train": TRAIN}]
    assert asked(railroad) == [REQUEST_WANTED, REVERSAL_WANTED, REQUEST_WANTED]
    assert railroad.levers() == [SPEED_KMH, 0, SPEED_KMH, 0]
    assert all(speed < 0 for speed in written(railroad, 2))
    assert railroad.frames(TAKE_WANTED)[-1] == {"train": TRAIN, "throttle": None}
    assert taken(railroad) == {}
    assert railroad.test.failed is None
    assert [
        (run.run, run.block, run.end, run.direction) for run in railroad.test.runs
    ] == [
        (1, "east", "east.B", "forward"),
        (2, "west", "west.A", "reverse"),
    ]

    assert railroad.test.runs[0].measured_kmh == pytest.approx(kmh(1000 / 4, "N"))
    assert railroad.test.runs[0].stop_mm == 2
    assert railroad.test.runs[0].frame == FAR_ROW.frame


def test_the_lever_is_turned_once_the_move_is_granted_and_not_before() -> None:
    """`east` reading occupied holds the request; once it reads clear, the
    move is granted and the lever turned."""
    railroad = Railroad(start=False)
    railroad.read("east.A", "occupied")
    railroad.step(1.0)
    railroad.start()
    railroad.step(10.0)
    assert railroad.frames(REQUEST_WANTED) == [{"train": TRAIN, "dest": ["east"]}]
    assert railroad.levers() == []

    railroad.read("east.A", "clear")
    railroad.step(2.0)

    assert railroad.levers() == [SPEED_KMH]
    topics = railroad.topics()
    assert topics.index(MOVE_GRANTED) < topics.index(THROTTLE_WANTED)


def lever_at_0(railroad: Railroad) -> float:
    return railroad.when(
        THROTTLE_WANTED, lambda frame: frame.get("throttle") == THROTTLE
    )[1]


def test_the_lever_goes_back_to_0_two_seconds_after_the_train_stands() -> None:
    railroad = Railroad()
    railroad.until(railroad.lever_asked(1))
    railroad.drives(stands="west.B", leaves="west.B", entry="east.A", far="east.B")
    far = railroad.when(SENSOR, lambda frame: frame["addr"] == "east.B")[0]
    railroad.until(railroad.lever_asked(2))

    # The far sensor stops the held train in the turn of its report.
    stood = railroad.when(TRACTION, lambda frame: frame["speed"] == 0.0)[-1]
    assert stood == pytest.approx(far)
    assert lever_at_0(railroad) == pytest.approx(stood + 2.0)


def test_a_far_sensor_reported_while_the_speed_changes_measures_nothing() -> None:
    railroad = Railroad(runs=1)
    railroad.until(railroad.lever_asked(1))
    railroad.drives(
        stands="west.B",
        leaves="west.B",
        entry="east.A",
        far="east.B",
        before_s=1.0,
        through_s=1.5,
    )
    railroad.until(lambda: railroad.test.done)

    assert railroad.test.failed is None
    assert [run.measured_kmh for run in railroad.test.runs] == [None]


def test_on_a_line_of_three_the_way_back_from_the_middle_turns_the_train_first() -> (
    None
):
    railroad = Railroad(blocks=("a", "b", "c"), between=("a", "b"))
    railroad.until(railroad.lever_asked(1))
    railroad.drives(stands="a.B", leaves="a.B", entry="b.A", far="b.B")
    railroad.until(railroad.lever_asked(3))
    railroad.drives(stands="b.B", leaves="b.A", entry="a.B", far="a.A")
    railroad.until(lambda: railroad.test.done)

    assert railroad.test.failed is None
    assert railroad.frames(REVERSAL_WANTED) == [{"train": TRAIN}]
    assert asked(railroad) == [REQUEST_WANTED, REVERSAL_WANTED, REQUEST_WANTED]
    assert railroad.levers() == [SPEED_KMH, 0, SPEED_KMH, 0]
    assert railroad.rows.asked == [("b.B", "b.A"), ("a.A", "a.B")]
    assert written(railroad, 2) != []
    assert all(speed < 0 for speed in written(railroad, 2))
    assert [run.block for run in railroad.test.runs] == ["b", "a"]
    assert directions(railroad) == ["forward", "reverse"]


def test_the_runs_end_from_the_first_block_on_a_line_of_three() -> None:
    """The first run, from the end block into the middle, needs no turn."""
    railroad = Railroad(blocks=("a", "b", "c"), between=("a", "b"), runs=1)
    railroad.until(railroad.lever_asked(1))
    railroad.drives(stands="a.B", leaves="a.B", entry="b.A", far="b.B")
    railroad.until(lambda: railroad.test.done)

    assert railroad.frames(REVERSAL_WANTED) == []
    assert railroad.test.failed is None


def test_a_train_facing_the_buffer_is_turned_before_the_first_run() -> None:
    railroad = Railroad(runs=1, facing="B-to-A")
    railroad.until(railroad.lever_asked(1))
    railroad.drives(stands="west.B", leaves="west.B", entry="east.A", far="east.B")
    railroad.until(lambda: railroad.test.done)

    assert railroad.test.failed is None
    assert asked(railroad) == [REVERSAL_WANTED, REQUEST_WANTED]
    assert railroad.levers() == [SPEED_KMH, 0]
    assert written(railroad, 1) != []
    assert all(speed < 0 for speed in written(railroad, 1))
    assert [run.block for run in railroad.test.runs] == ["east"]
    assert directions(railroad) == ["reverse"]


def test_the_next_run_waits_for_the_train_to_stand_in_the_target() -> None:
    """A far report with no entry report before it stops the train, and the
    row is read. Its tail leaves `west`, but its request stays in flight
    until the entry sensor's late reports have it wholly in `east`: only then
    is it turned and the next request sent. The entry sensor is unknown, or
    the far report would not be the train (#1492)."""
    railroad = Railroad()
    railroad.until(railroad.lever_asked(1))
    railroad.read("east.A", "unknown")
    railroad.step(4.0)
    railroad.read("east.B", "occupied")
    railroad.step(0.1)
    railroad.read("east.B", "clear")
    railroad.read("west.B", "clear")
    railroad.until(railroad.lever_asked(2))
    railroad.step(5.0)
    assert railroad.rows.asked == [("cam/east_far", "east.A")]
    assert len(railroad.frames(REQUEST_WANTED)) == 1

    railroad.read("east.A", "occupied")
    railroad.step(0.5)
    assert asked(railroad) == [REQUEST_WANTED]

    railroad.read("east.A", "clear")
    railroad.step(1.5)

    assert asked(railroad) == [REQUEST_WANTED, REVERSAL_WANTED, REQUEST_WANTED]
    assert [frame["dest"] for frame in railroad.frames(REQUEST_WANTED)] == [
        ["east"],
        ["west"],
    ]


# -- ending early -------------------------------------------------------------


def released(railroad: Railroad) -> bool:
    return (
        railroad.test.done
        and railroad.frames(TAKE_WANTED)[-1] == {"train": TRAIN, "throttle": None}
        and taken(railroad) == {}
    )


def test_a_train_that_does_not_arrive_within_120_s_ends_the_test() -> None:
    railroad = Railroad()
    railroad.until(railroad.lever_asked(1))
    asked = railroad.when(REQUEST_WANTED, lambda frame: True)[0]

    railroad.step(RUN_LIMIT_S - (railroad.clock.now - asked) - 0.5)
    assert not railroad.test.done
    railroad.step(1.0)

    assert released(railroad)
    assert railroad.test.failed is not None
    assert "120" in railroad.test.failed
    assert railroad.test.runs == []


def test_a_turn_the_scheduler_does_not_make_ends_the_test_at_the_run_limit() -> None:
    """Another page's request, held while `east` reads occupied, keeps the
    scheduler from turning the train: its facing does not change, and no
    request of the stop test's own goes out."""
    railroad = Railroad(start=False, facing="B-to-A")
    railroad.read("east.A", "occupied")
    railroad.bus.publish(REQUEST_WANTED, {"train": TRAIN, "dest": ["east"]})
    railroad.step(1.0)
    railroad.start()
    railroad.step(1.0)
    assert railroad.frames(REVERSAL_WANTED) == [{"train": TRAIN}]

    railroad.step(RUN_LIMIT_S - 2.0)
    assert not railroad.test.done
    railroad.step(2.0)

    assert released(railroad)
    assert railroad.test.failed is not None
    assert "120" in railroad.test.failed
    assert len(railroad.frames(REQUEST_WANTED)) == 1
    assert railroad.levers() == [0]
    assert railroad.test.runs == []


def test_a_row_the_service_cannot_give_ends_the_test() -> None:
    railroad = Railroad()
    railroad.rows.fails = True
    railroad.until(railroad.lever_asked(1))
    railroad.drives(stands="west.B", leaves="west.B", entry="east.A", far="east.B")
    railroad.until(lambda: railroad.test.done)

    assert released(railroad)
    assert railroad.test.failed is not None
    assert "drift" in railroad.test.failed
    assert railroad.test.runs == []


def test_stop_mid_run_releases_the_train_and_keeps_the_runs_made() -> None:
    railroad = Railroad(runs=3)
    railroad.until(railroad.lever_asked(1))
    railroad.drives(stands="west.B", leaves="west.B", entry="east.A", far="east.B")
    railroad.until(railroad.lever_asked(3))
    railroad.step(1.0)

    railroad.test.stop()
    railroad.bus.drain()

    assert released(railroad)
    assert railroad.test.failed is not None
    assert [run.run for run in railroad.test.runs] == [1]
    assert railroad.bus.last_values[TRACTION]["speed"] == 0.0


def test_a_switch_to_automatic_mid_run_ends_the_test_with_the_lever_at_0() -> None:
    railroad = Railroad()
    railroad.until(railroad.lever_asked(1))
    railroad.step(4.0)
    assert railroad.bus.last_values[TRACTION]["speed"] == 0.12

    switches(railroad.bus, AUTOMATIC)
    railroad.bus.drain()

    assert released(railroad)
    assert railroad.test.failed is not None
    assert "manual" in railroad.test.failed
    assert railroad.levers() == [SPEED_KMH, 0]
    sent = [
        topic for topic in railroad.topics() if topic in (THROTTLE_WANTED, TAKE_WANTED)
    ]
    assert sent[-2:] == [THROTTLE_WANTED, TAKE_WANTED]


def test_the_power_going_off_mid_run_ends_the_test_and_keeps_no_run() -> None:
    """A press of the power writes `0.0` mid-block. It is no stop at the far
    sensor: no row is asked for and no run is kept."""
    railroad = Railroad()
    railroad.until(railroad.lever_asked(1))
    railroad.step(4.0)

    railroad.bus.publish(POWER_WANTED, {"power": "off"})
    railroad.bus.drain()
    assert released(railroad)
    railroad.step(3.0)

    assert railroad.test.failed is not None
    assert "power" in railroad.test.failed
    assert railroad.rows.asked == []
    assert railroad.test.runs == []


def test_a_supply_the_hardware_reports_off_mid_run_ends_the_test() -> None:
    railroad = Railroad()
    railroad.until(railroad.lever_asked(1))
    railroad.step(4.0)

    railroad.bus.publish(DEVICE_TRACK, {"power": "off"})
    railroad.bus.drain()

    assert released(railroad)
    assert railroad.test.failed is not None
    assert "power" in railroad.test.failed
    assert railroad.bus.last_values[TRACTION]["speed"] == 0.0


def test_a_stop_the_train_does_not_arrive_from_is_no_run() -> None:
    """A false `occupied` at the far sensor stops the train mid-block and the
    row is read, but the train never stands in `east`: the test ends at the
    run's limit and the stop is not among its runs. The entry sensor is
    unknown, or the far report would not be the train (#1492)."""
    railroad = Railroad()
    railroad.until(railroad.lever_asked(1))
    railroad.read("east.A", "unknown")
    railroad.step(4.0)
    railroad.read("east.B", "occupied")
    railroad.step(0.1)
    railroad.read("east.B", "clear")
    railroad.until(railroad.lever_asked(2))
    assert railroad.rows.asked == [("cam/east_far", "east.A")]

    railroad.until(lambda: railroad.test.done)

    assert railroad.test.failed is not None
    assert "120" in railroad.test.failed
    assert railroad.test.runs == []


# -- refusal ------------------------------------------------------------------


def said(railroad: Railroad) -> str:
    """Why the stop test cannot start on `railroad`, which it can not."""
    reason = refusal(railroad.bus, railroad.plan)
    assert reason is not None
    return reason


def test_the_railroad_above_is_refused_nothing() -> None:
    railroad = Railroad(start=False)
    assert refusal(railroad.bus, railroad.plan) is None


def test_automatic_is_refused() -> None:
    railroad = Railroad(start=False)
    switches(railroad.bus, AUTOMATIC)
    assert "manual" in said(railroad)


def test_the_power_off_is_refused() -> None:
    railroad = Railroad(start=False)
    railroad.bus.publish(POWER_WANTED, {"power": "off"})
    railroad.bus.drain()
    assert "power" in said(railroad)


def test_a_train_with_two_addressed_locomotives_is_refused() -> None:
    railroad = Railroad(start=False, cars=(loco("3"), loco("4")))
    assert "2 locomotives" in said(railroad)


def test_a_train_with_no_addressed_locomotive_is_refused() -> None:
    railroad = Railroad(start=False, cars=(loco(None),))
    assert "0 locomotives" in said(railroad)


def test_blocks_no_transit_joins_are_refused() -> None:
    railroad = Railroad(start=False, blocks=("a", "b", "c"), between=("a", "c"))
    assert "no transit joins" in said(railroad)


def test_a_train_in_neither_block_is_refused() -> None:
    railroad = Railroad(start=False, blocks=("a", "b", "c"), between=("b", "c"))
    assert "does not stand in" in said(railroad)


def test_a_train_another_throttle_holds_is_refused() -> None:
    railroad = Railroad(start=False)
    takes(railroad.bus, TRAIN, "t-1")
    assert "'t-1' holds" in said(railroad)
