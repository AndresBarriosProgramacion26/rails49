"""A train `layout` drives to a stop at a far sensor slows to creep speed a
few centimetres before the sensor, and the sensor's `occupied`, once it has
stood for the confirm time, stops it at once (#1662, #1687, GLOSSARY.md,
**Creep speed**). The confirm time is 0.3 s and the clear hold 1 s.

Run in N on a line of three blocks, `a`, `b` and `c`, each entered at `.A`
and left at `.B`. `express` is the locomotive of `test_block_speeds.py`:
maximum speed 80 km/h, acceleration 10 and deceleration 15 km/h per second,
on the assumed curve, 250 km/h at full. It runs into `b` at 80, its front
past `a.B`, or at `b`'s passing speed where a test gives one, and `b.B` shows
`stop` unless a test says otherwise.

In N 1 km/h is 1.7361 mm/s. The creep point of a 1000 mm block is 30 mm and
5 % of 1000 mm before the far sensor, 920 mm past `b.A`. From the entry
report a train slows at one rate from the speed it has to 10 km/h there.
"""

import pytest
from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import AUTOMATIC

from tc49.layout import LayoutInterface
from tc49.layout.momentum import STEP_S
from tc49.lib.layout import Layout
from tc49.lib.settings import CONFIRM_TIME_S
from tests.layout.railroad import (
    ASPECTS,
    NEVER_SILENT_S,
    SETTLED_SENSOR,
    WANTED_TRACTION,
    align,
    covered,
    energised,
    faces,
    gives,
    move,
    reads,
    runs,
    settle,
    stand,
    switches,
    takes,
    turns,
)
from tests.layout.test_block_speeds import TRAIN, roster

BLOCKS = ("a", "b", "c")


def line(length: int, fields: dict[str, float]) -> Layout:
    """The line, `b` `length` mm long with the block fields `fields`, the
    others 1000 mm."""
    return Layout.from_document(
        {
            "layout": "line",
            "blocks": {
                "a": {"length": 1000},
                "b": {"length": length, **fields},
                "c": {"length": 1000},
            },
            "connections": {
                "ab": {"transits": {"t": ["a.B", "b.A"]}},
                "bc": {"transits": {"t": ["b.B", "c.A"]}},
            },
        }
    )


class Rig:
    """The app on the line in `automatic`, live, every sensor reading
    `clear`, with `express` standing in `a`, its nose to `a.B`.

    `written` is each traction write from the entry report of `b` on, as the
    run-clock reading and the speed in scale km/h, the first being the speed
    the train had at that report (`enters`). `said` is each traction write,
    as its speed, and each `state/settled/sensor` row, as the sensor and its
    level, in the order they went out."""

    def __init__(
        self,
        length: int = 1000,
        confirm_time_s: float = CONFIRM_TIME_S,
        report_delay: float = 0.0,
        **fields: float,
    ) -> None:
        self.clock = Clock()
        self.bus = InProcessBus(self.clock)
        self.app = LayoutInterface(
            self.bus,
            line(length, fields),
            roster(),
            self.clock,
            throttle_silence_s=NEVER_SILENT_S,
            point_gap=0.0,
            sensor_silence_s=NEVER_SILENT_S,
            confirm_time_s=confirm_time_s,
            report_delay_s=report_delay,
        )
        self.bus.drain()
        for block in BLOCKS:
            reads(self.bus, f"{block}.A", "clear")
            reads(self.bus, f"{block}.B", "clear")
        settle(self.bus, self.app, self.clock)
        self.clock.now = 0.0
        switches(self.bus, AUTOMATIC)
        energised(self.bus)
        stand(self.bus, TRAIN, "a")
        faces(self.bus, **{TRAIN: "a.A-to-B"})
        self.speed = 0.0
        self.written: list[tuple[float, float]] = []
        self.said: list[float | tuple[object, object]] = []
        self.bus.subscribe(WANTED_TRACTION + "/#", self._wrote)
        self.bus.subscribe(SETTLED_SENSOR + "/#", self._settled)
        self.bus.drain()

    def _wrote(self, _topic: str, payload: Payload) -> None:
        self.speed = round(float(payload["speed"]) * 250, 6)
        self.written.append((self.clock.now, self.speed))
        self.said.append(self.speed)

    def _settled(self, _topic: str, payload: Payload) -> None:
        self.said.append((payload["addr"], payload["occupancy"]))

    def shows(self, **aspects: str) -> None:
        """The aspect at the `.B` end of each block named, `stop` at every
        end not named."""
        self.bus.publish(
            ASPECTS,
            {"aspects": {f"{block}.B": aspect for block, aspect in aspects.items()}},
        )
        self.bus.drain()

    def moves(self, into: str) -> None:
        origin = BLOCKS[BLOCKS.index(into) - 1]
        faces(self.bus, **{TRAIN: f"{origin}.A-to-B"})
        align(self.bus, f"{origin}{into}", "t")
        move(self.bus, TRAIN, f"{origin}{into}", "t", into, last=True)

    def at_maximum(self) -> None:
        """`express` moved into `b` and running at 80 km/h, its front past
        `a.B`."""
        reads(self.bus, "a.B", "occupied")
        self.moves("b")
        self.runs(12.0)
        assert self.speed == 80.0

    def at_passing_speed(self, kmh: float) -> None:
        """`express` moved into `b` and running at `kmh`, the passing speed
        `b` gives, its front past `a.B` (#1884)."""
        reads(self.bus, "a.B", "occupied")
        self.moves("b")
        self.runs(12.0)
        assert self.speed == kmh

    def enters(self) -> None:
        """`b.A`'s first `occupied` report: `written` starts here."""
        self.written = [(self.clock.now, self.speed)]
        reads(self.bus, "b.A", "occupied")

    def runs(self, seconds: float) -> None:
        runs(self.bus, self.app, self.clock, seconds)

    def kmh(self) -> list[float]:
        """The speeds written since `enters`, the one at the report left out."""
        return [speed for _at, speed in self.written[1:]]


# -- a 1000 mm block -----------------------------------------------------------


def creeping(confirm_time_s: float = CONFIRM_TIME_S) -> Rig:
    """`express` in a 1000 mm `b` whose stopping speed is 30, run until it
    creeps."""
    rig = Rig(confirm_time_s=confirm_time_s, stopping_speed=30)
    rig.at_maximum()
    rig.enters()
    rig.runs(30.0)
    return rig


def crept() -> Rig:
    """`creeping`, with nothing written or said since it creeps."""
    rig = creeping()
    rig.written.clear()
    rig.said.clear()
    return rig


def test_a_train_reaching_a_steady_speed_short_of_the_creep_point_is_due_a_check() -> (
    None
):
    """Stopped at `b.A` for `b.B`, whose `occupied` has stood, and given its
    speed back when that sensor's `clear` has stood: it starts from
    standstill in `b` and rises to the stopping speed, 30 km/h. The step
    that reaches it leaves the train due a check a step later, which slows
    it toward creep speed."""
    rig = Rig(stopping_speed=30)
    rig.at_maximum()
    reads(rig.bus, "b.B", "occupied")
    rig.runs(0.4)
    reads(rig.bus, "b.B", "clear")
    rig.enters()
    rig.runs(1.1)
    for _step in range(40):
        if rig.speed == 30.0:
            break
        rig.runs(STEP_S)
    assert rig.speed == 30.0

    due = rig.app.due()
    assert due is not None
    assert due <= round(rig.clock.now + STEP_S, 6)

    rig.runs(STEP_S)
    assert rig.speed < 30.0


def test_the_count_adds_the_run_over_the_report_delay_at_the_entry_speed() -> None:
    """A report delay of 0.5 s at 80 km/h, the speed held at `b.A`'s report,
    138.889 mm/s: the train reaches creep speed 69.4 mm sooner past `b.A`
    than with no delay, within a step's run at 30, 5.2 mm."""
    reached: list[float] = []
    for delay in (0.0, 0.5):
        rig = Rig(stopping_speed=30, report_delay=delay)
        rig.at_maximum()
        rig.enters()
        rig.runs(30.0)
        at = next(at for at, speed in rig.written if speed == 10.0)
        reached.append(covered(rig.written, at))

    assert reached[0] - reached[1] == pytest.approx(69.4, abs=5.2)


# -- the far sensor's report ---------------------------------------------------


def flickers(rig: Rig, seconds: int) -> None:
    """`b.B` reporting `occupied` and `clear` again 0.1 s later, once a
    second for `seconds` seconds."""
    for _second in range(seconds):
        reads(rig.bus, "b.B", "occupied")
        rig.runs(0.1)
        reads(rig.bus, "b.B", "clear")
        rig.runs(0.9)


def test_a_far_report_that_does_not_stand_writes_nothing_to_a_creeping_train() -> None:
    """No row goes out for `b.B`, and the move stays outstanding: an
    `occupied` that stands later is its arrival."""
    rig = crept()

    flickers(rig, 2)
    assert rig.said == []

    reads(rig.bus, "b.B", "occupied")
    rig.runs(0.3)
    assert rig.said == [("b.B", "occupied"), 0.0]


def test_a_far_sensor_reporting_until_the_train_creeps_changes_no_speed() -> None:
    """`b.B` reports `occupied` for 0.1 s once a second from the entry report
    on: the speeds written are those of the same run with `b.B` reading
    `clear` throughout."""
    quiet, reporting = Rig(stopping_speed=30), Rig(stopping_speed=30)
    for rig in (quiet, reporting):
        rig.at_maximum()
        rig.enters()
    seconds = 0
    while quiet.speed != 10.0 and seconds < 60:
        quiet.runs(1.0)
        seconds += 1
    assert quiet.speed == 10.0

    flickers(reporting, seconds)

    assert reporting.written == quiet.written


def test_a_far_report_that_stands_stops_a_creeping_train_at_once() -> None:
    """`0.0` is the one write, in the turn the confirm time ends, after the
    settled row, and the move ends: the sensor's next `occupied` that stands
    writes nothing."""
    rig = crept()

    reads(rig.bus, "b.B", "occupied")
    rig.runs(0.2)
    assert rig.said == []
    rig.runs(0.1)
    assert rig.said == [("b.B", "occupied"), 0.0]
    assert rig.written == [(rig.clock.now, 0.0)]

    reads(rig.bus, "b.B", "clear")
    rig.runs(1.0)
    reads(rig.bus, "b.B", "occupied")
    rig.runs(0.3)
    assert rig.written == [(pytest.approx(rig.clock.now - 1.3), 0.0)]


def test_a_far_report_that_stands_stops_a_train_at_30_at_once() -> None:
    """`b.B` shows `clear`, so the train runs at the 30 km/h of `b`, and the
    move ends in `b`. No braking: `0.0` in the turn the confirm time ends,
    with no step between."""
    rig = Rig(passing_speed=30)
    rig.shows(b="clear")
    rig.at_passing_speed(30)
    rig.enters()
    rig.runs(8.0)
    assert rig.speed == 30.0
    rig.written.clear()
    rig.said.clear()

    reads(rig.bus, "b.B", "occupied")
    rig.runs(0.3)

    assert rig.said == [("b.B", "occupied"), 0.0]
    assert rig.written == [(rig.clock.now, 0.0)]


def test_with_a_confirm_time_of_0_the_stop_comes_at_the_next_settle() -> None:
    rig = creeping(confirm_time_s=0.0)
    rig.written.clear()

    reads(rig.bus, "b.B", "occupied")
    assert rig.written == []

    rig.app.settle()
    rig.bus.drain()
    assert rig.written == [(rig.clock.now, 0.0)]


def test_a_train_a_throttle_holds_is_stopped_from_the_far_sensors_first_report() -> (
    None
):
    rig = Rig(stopping_speed=30)
    takes(rig.bus, TRAIN)
    reads(rig.bus, "a.B", "occupied")
    rig.moves("b")
    turns(rig.bus, TRAIN, 30)
    rig.runs(5.0)
    rig.enters()
    rig.runs(30.0)
    assert rig.kmh() == []

    reads(rig.bus, "b.B", "occupied")

    assert rig.kmh() == [0.0]


# -- the head coming in --------------------------------------------------------


def until(rig: Rig, row: tuple[str, str]) -> None:
    """Time passing a step at a time until `state/settled/sensor` says `row`,
    within a second."""
    for _step in range(10):
        if row in rig.said:
            return
        rig.runs(0.1)
    assert row in rig.said


def head_in_with_the_far_count_running(rig: Rig) -> None:
    """`express` at 80 km/h, its entry report, and `b.B`'s `occupied` report
    0.1 s later, inside the entry's confirm time: the entry level stands, and
    the head is in, while the far count runs."""
    rig.at_maximum()
    rig.enters()
    rig.runs(0.1)
    reads(rig.bus, "b.B", "occupied")
    until(rig, ("b.A", "occupied"))


def test_a_head_coming_in_while_a_far_count_runs_is_not_stopped() -> None:
    rig = Rig(stopping_speed=30)

    head_in_with_the_far_count_running(rig)

    assert ("b.B", "occupied") not in rig.said
    assert 0.0 not in rig.said


def test_where_that_count_stands_the_train_is_stopped_and_its_move_ends() -> None:
    rig = Rig(stopping_speed=30)
    head_in_with_the_far_count_running(rig)

    until(rig, ("b.B", "occupied"))
    assert rig.said[-2:] == [("b.B", "occupied"), 0.0]
    assert rig.written[-1] == (rig.clock.now, 0.0)

    # The move has ended: the sensor reading `clear` and `occupied` again
    # gives nothing back and stops nothing more.
    reads(rig.bus, "b.B", "clear")
    rig.runs(1.2)
    reads(rig.bus, "b.B", "occupied")
    rig.runs(0.4)
    assert rig.kmh()[-1:] == [0.0]
    assert rig.kmh().count(0.0) == 1


def test_where_the_sensor_goes_clear_first_the_train_runs_on() -> None:
    """Nothing written but what the same run writes with `b.B` reading
    `clear` throughout."""
    quiet, reporting = Rig(stopping_speed=30), Rig(stopping_speed=30)
    for rig in (quiet, reporting):
        rig.at_maximum()
        rig.enters()
        rig.runs(0.1)
    reads(reporting.bus, "b.B", "occupied")
    for rig in (quiet, reporting):
        rig.runs(0.1)
    reads(reporting.bus, "b.B", "clear")
    for rig in (quiet, reporting):
        rig.runs(5.0)

    assert reporting.written == quiet.written
    assert 0.0 not in reporting.kmh()


def test_a_far_count_that_stands_after_an_entry_report_stops_the_train_there() -> None:
    """`b.B` reports first and the entry sensor 0.1 s later, while that count
    runs. The entry's first report stops nothing. `b.B`'s level stands before
    the entry level, so it is no arrival, the head not being in: the train
    is stopped in that turn and stands for `b.B`. The clear hold gives it its
    speed back, from 0, and the move is still outstanding: the next
    `occupied` that stands is its arrival."""
    rig = Rig(stopping_speed=30)
    rig.at_maximum()
    reads(rig.bus, "b.B", "occupied")
    rig.runs(0.1)

    rig.enters()
    assert 0.0 not in rig.kmh()
    until(rig, ("b.B", "occupied"))
    assert ("b.A", "occupied") not in rig.said
    assert rig.said[-2:] == [("b.B", "occupied"), 0.0]
    stopped = len(rig.kmh())

    reads(rig.bus, "b.B", "clear")
    rig.runs(0.9)
    assert len(rig.kmh()) == stopped
    rig.runs(0.2)
    assert rig.kmh()[stopped] == 0.5

    reads(rig.bus, "b.B", "occupied")
    rig.runs(0.4)
    assert rig.kmh()[-1] == 0.0


def test_a_head_coming_in_while_the_far_level_is_occupied_is_stopped_at_once() -> None:
    """`b.B`'s `occupied` has stood before the head came in, and it reports
    `clear` just before: the level that has stood is what counts. The train
    is given its speed back from 0 when that `clear` has stood for the clear
    hold, 1 s: 0.5 km/h in that turn, half a step at its acceleration."""
    rig = Rig(stopping_speed=30)
    rig.at_maximum()
    reads(rig.bus, "b.B", "occupied")
    rig.runs(0.4)
    reads(rig.bus, "b.B", "clear")

    rig.enters()
    assert rig.kmh() == [0.0]

    rig.runs(0.9)
    assert rig.kmh() == [0.0]
    rig.runs(0.2)
    assert rig.kmh()[:2] == [0.0, 0.5]


def test_a_move_acted_on_while_the_far_count_runs_gives_the_train_its_speed() -> None:
    """Its first step, 0.5 km/h, in the turn of the move."""
    rig = Rig(stopping_speed=30)
    reads(rig.bus, "a.B", "occupied")
    reads(rig.bus, "b.B", "occupied")

    rig.moves("b")

    assert rig.speed == 0.5


# -- no creep ------------------------------------------------------------------


def test_the_far_signal_leaving_stop_sends_a_creeping_train_to_the_passing_speed() -> (
    None
):
    """From 10 km/h: 0.5 in the turn of the frame, then 1 km/h a step."""
    rig = Rig(passing_speed=60, stopping_speed=30)
    rig.at_passing_speed(60)
    rig.enters()
    rig.runs(30.0)
    assert rig.speed == 10.0
    rig.written.clear()

    rig.shows(b="clear")
    rig.runs(0.2)
    assert [speed for _at, speed in rig.written] == [10.5, 11.5, 12.5]

    rig.runs(8.0)
    assert rig.speed == 60.0


def test_the_far_signal_leaving_stop_sends_a_creeping_train_to_an_equal_passing_speed() -> (
    None
):
    """Passing and stopping speed both 30: the limit is the same under
    `stop` and `clear`, and the train still leaves creep speed for 30."""
    rig = Rig(passing_speed=30, stopping_speed=30)
    rig.at_passing_speed(30)
    rig.enters()
    rig.runs(30.0)
    assert rig.speed == 10.0
    rig.written.clear()

    rig.shows(b="clear")
    rig.runs(0.2)
    assert [speed for _at, speed in rig.written] == [10.5, 11.5, 12.5]

    rig.runs(8.0)
    assert rig.speed == 30.0


def test_a_held_train_is_written_nothing_at_the_creep_point() -> None:
    rig = Rig(stopping_speed=30)
    takes(rig.bus, TRAIN)
    reads(rig.bus, "a.B", "occupied")
    rig.moves("b")
    turns(rig.bus, TRAIN, 30)
    rig.runs(5.0)
    assert rig.speed == 30.0

    rig.enters()
    rig.runs(30.0)

    assert rig.kmh() == []


def test_a_train_released_in_its_far_stop_creeps_the_same_after_shunting() -> None:
    """A far stop is `layout`'s, and the release ends shunting first (#1914)."""

    def released(shunting: bool) -> Rig:
        rig = Rig(stopping_speed=30)
        takes(rig.bus, TRAIN)
        reads(rig.bus, "a.B", "occupied")
        rig.moves("b")
        turns(rig.bus, TRAIN, 30, shunting=shunting)
        rig.runs(5.0)
        rig.enters()
        rig.runs(0.5)
        gives(rig.bus, TRAIN)
        rig.runs(30.0)
        return rig

    plain, shunted = released(False), released(True)

    assert shunted.speed == 10.0
    assert shunted.kmh() == plain.kmh()


def test_with_the_entry_sensor_unknown_no_speed_changes_before_the_far_sensor() -> None:
    """`b.A` reports `unknown` and it stands: no report of the train's
    front, so no count. It runs on at 80 until `b.B`'s `occupied` has stood,
    and is then written `0.0`."""
    rig = Rig(stopping_speed=30)
    reads(rig.bus, "b.A", "unknown")
    settle(rig.bus, rig.app, rig.clock, after=1.0)
    rig.at_maximum()
    rig.written.clear()

    rig.runs(30.0)
    assert rig.written == []

    reads(rig.bus, "b.B", "occupied")
    assert rig.written == []
    rig.runs(0.3)
    assert [speed for _at, speed in rig.written] == [0.0]
