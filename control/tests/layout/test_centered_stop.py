"""A train `layout` drives, shorter than a `centered` block, comes to rest
with its middle near the block's middle, and its move ends when the whole
train is in (#1663, GLOSSARY.md, **Stop position**), where the move says its
request ends in the block: `last` true, as every move here is unless a test
says otherwise. A move with `last` false takes the far stop (#1681).

Run in N on a line of three blocks, `a`, `b` and `c`, each entered at `.A`
and left at `.B`, `b` `centered`. `express` is one locomotive as long as a
test says, with maximum speed 80 km/h, acceleration 10 and deceleration 15
km/h per second, on the assumed curve, 250 km/h at full. It runs into `b`
at 80, its front past `a.B`, or at `b`'s passing speed where a test gives
one, and `b.B` shows `stop` unless a test says otherwise.

In N 1 km/h is 1.7361 mm/s. A 200 mm train in a 1000 mm block stops with
its front (1000 + 200) ÷ 2 = 600 mm past `b.A`. From the stopping speed, 30
km/h, 52.083 mm/s, it needs 52.083² ÷ (2 × 26.042) = 52.1 mm at its
deceleration, so it is asked 0 at about 548 mm, up to a step's run early,
and rests near 600 mm.
"""

from itertools import pairwise

import pytest
from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import AUTOMATIC

from tc49.layout import LayoutInterface
from tc49.lib.layout import Layout
from tests.layout.momentum_rig import centered_roster
from tests.layout.railroad import (
    ASPECTS,
    NEVER_SILENT_S,
    OVERDUE,
    SETTLED_SENSOR,
    WANTED_TRACTION,
    align,
    covered,
    energised,
    faces,
    heard,
    move,
    reads,
    runs,
    settle,
    stand,
    switches,
    takes,
    turns,
)
from tests.layout.test_arrival import MOVE_WITHDRAWN, WITHDRAW_WANTED

BLOCKS = ("a", "b", "c")
TRAIN = "express"


def line(length: int, fields: dict[str, float | str]) -> Layout:
    """The line, `b` `length` mm long and `centered` with the block fields
    `fields`, the others 1000 mm."""
    return Layout.from_document(
        {
            "layout": "line",
            "blocks": {
                "a": {"length": 1000},
                "b": {"length": length, "stop_position": "centered", **fields},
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
    the train had at that report (`enters`)."""

    def __init__(
        self,
        length: int = 1000,
        train: int = 200,
        allowance: float = 600.0,
        deceleration: float = 15,
        report_delay: float = 0.0,
        **fields: float | str,
    ) -> None:
        self.train = train
        self.clock = Clock()
        self.bus = InProcessBus(self.clock)
        self.app = LayoutInterface(
            self.bus,
            line(length, fields),
            centered_roster(train, deceleration),
            self.clock,
            throttle_silence_s=NEVER_SILENT_S,
            point_gap=0.0,
            sensor_silence_s=NEVER_SILENT_S,
            arrival_allowance_s=allowance,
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
        self.bus.subscribe(WANTED_TRACTION + "/#", self._wrote)
        self.bus.drain()

    def _wrote(self, _topic: str, payload: Payload) -> None:
        self.speed = round(float(payload["speed"]) * 250, 6)
        self.written.append((self.clock.now, self.speed))

    def shows(self, **aspects: str) -> None:
        """The aspect at the `.B` end of each block named, `stop` at every
        end not named."""
        self.bus.publish(
            ASPECTS,
            {"aspects": {f"{block}.B": aspect for block, aspect in aspects.items()}},
        )
        self.bus.drain()

    def moves(self, into: str, last: bool = True) -> None:
        origin = BLOCKS[BLOCKS.index(into) - 1]
        faces(self.bus, **{TRAIN: f"{origin}.A-to-B"})
        align(self.bus, f"{origin}{into}", "t")
        move(self.bus, TRAIN, f"{origin}{into}", "t", into, last=last)

    def backs(self) -> None:
        """The move out of `b` by `b.A`, the end it came in at, into `a`."""
        faces(self.bus, **{TRAIN: "b.B-to-A"})
        align(self.bus, "ab", "t")
        move(self.bus, TRAIN, "ab", "t", "a", last=True)

    def at_maximum(self, last: bool = True) -> None:
        """`express` moved into `b`, by a move whose `last` is as given, and
        running at 80 km/h, its front past `a.B`."""
        reads(self.bus, "a.B", "occupied")
        self.moves("b", last)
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

    def whole_in(self) -> None:
        """`b.A` reading `clear` where the writes add up to the train's
        length, and that `clear` standing: the whole train is in."""
        self.clears(self.train)
        self.stands()

    def clears(self, mm: float) -> None:
        """`b.A` reporting `clear` at the first turn the writes since
        `enters` add up to `mm` or more."""
        while covered(self.written, self.clock.now) < mm:
            self.runs(0.1)
        reads(self.bus, "b.A", "clear")

    def stands(self) -> None:
        """Time passing until `b.A`'s `clear` has stood: the last turn run
        is the one the centered stop begins in (#1847)."""
        while self.bus.last_values[f"{SETTLED_SENSOR}/b.A"]["occupancy"] != "clear":
            self.runs(0.1)

    def runs(self, seconds: float) -> None:
        runs(self.bus, self.app, self.clock, seconds)

    def kmh(self) -> list[float]:
        """The speeds written since `enters`, the one at the report left out."""
        return [speed for _at, speed in self.written[1:]]

    def stopped_at(self) -> float:
        """How far past `b.A` the train was at the `0.0`, in mm."""
        at = next(at for at, speed in self.written[1:] if speed == 0.0)
        return covered(self.written, at)

    def overdue(self) -> list[Payload]:
        return list(self.bus.last_values[OVERDUE]["trains"])


def steps(kmh: list[float]) -> list[float]:
    """How much each write took off the one before, in km/h."""
    return [round(before - after, 6) for before, after in pairwise(kmh)]


def stopping(train: int = 200) -> Rig:
    """`express`, `train` mm long, in a 1000 mm `b` whose stopping speed is
    30, run until it stands."""
    built = Rig(train=train, stopping_speed=30)
    built.at_maximum()
    built.enters()
    built.runs(30.0)
    return built


# -- the arrival ---------------------------------------------------------------


def test_it_slows_to_the_stopping_speed_at_its_deceleration_and_brakes_from_it() -> (
    None
):
    """From 80 km/h at the entry report down to `b`'s stopping speed, 30, at
    15 km/h per second, the first step a half one; from 30 it brakes for its
    target, 600 mm, at the same rate, asked 0 at about 548 mm, and stands at
    603 mm."""
    rig = Rig(stopping_speed=30)
    rig.at_maximum()
    rig.enters()
    rig.whole_in()
    rig.runs(30.0)
    kmh = rig.kmh()
    at_thirty = kmh.index(30.0)

    assert kmh[:at_thirty] == pytest.approx([79.25 - 1.5 * n for n in range(33)])
    assert steps(kmh[at_thirty:]) == pytest.approx([0.75] + [1.5] * 19 + [0.75])
    assert rig.stopped_at() == pytest.approx(603.0, abs=0.1)


def test_with_the_whole_train_in_it_is_not_overdue_as_it_brakes_or_stands() -> None:
    """The allowance, 20 s from the move, passes 20.5 s in, while the train
    brakes: it started to stop about 8 s after the entry report, 12 s in."""
    rig = Rig(stopping_speed=30, allowance=20.0)
    rig.at_maximum()
    rig.enters()
    rig.whole_in()
    rig.runs(20.5 - rig.clock.now)
    assert 0.0 < rig.speed < 30.0
    assert rig.overdue() == []

    rig.runs(20.0)

    assert rig.speed == 0.0
    assert rig.overdue() == []


def test_a_move_back_out_published_as_it_brakes_waits_for_the_0() -> None:
    rig = Rig(stopping_speed=30)
    rig.at_maximum()
    rig.enters()
    rig.whole_in()
    while rig.speed == 0.0 or rig.speed >= 30.0:
        rig.runs(0.1)
    rig.backs()
    assert rig.app.position[TRAIN] == "b"
    assert rig.speed > 0.0

    while rig.app.position[TRAIN] == "b":
        rig.runs(0.1)
    assert rig.kmh()[-2:] == [0.0, 0.5]
    assert 0.0 not in rig.kmh()[:-2]


def test_a_move_back_out_published_before_it_brakes_waits_for_the_0() -> None:
    """The whole train is in and the move over, the train still running at
    the stopping speed towards its target."""
    rig = Rig(stopping_speed=30)
    rig.at_maximum()
    rig.enters()
    rig.whole_in()
    rig.runs(4.0)
    assert rig.speed == 30.0
    rig.backs()
    assert rig.app.position[TRAIN] == "b"

    while rig.app.position[TRAIN] == "b":
        rig.runs(0.1)

    assert rig.kmh()[-2:] == [0.0, 0.5]
    assert 500.0 <= rig.stopped_at() <= 700.0


def test_a_move_back_asked_back_is_answered_at_the_0_and_stops_nothing_sooner() -> None:
    """The move back out is held from before the arrival, and the dispatcher
    asks for it back. The arrival with the whole train in answers nothing and
    writes nothing: the train stops at its target, and the `0.0` that ends
    that braking answers the ask."""
    rig = Rig(stopping_speed=30)
    rig.at_maximum()
    rig.enters()
    rig.backs()
    answered = heard(rig.bus, MOVE_WITHDRAWN)
    back = {"train": TRAIN, "transit": "ab.t", "into": "a"}
    rig.bus.publish(WITHDRAW_WANTED, back)
    rig.bus.drain()

    rig.whole_in()
    assert answered == []
    assert rig.speed > 0.0

    rig.runs(30.0)
    assert [payload for _topic, payload in answered] == [back]
    kmh = rig.kmh()
    assert set(kmh[kmh.index(0.0) :]) == {0.0}
    assert 500.0 <= rig.stopped_at() <= 700.0


def test_the_far_sensor_stops_it_as_it_runs_and_ends_the_move() -> None:
    """At 30 km/h, before the whole train is in: the report writes nothing,
    and the `occupied` that stands writes `0.0` and ends the move, so a move
    back out is acted on then."""
    rig = Rig(stopping_speed=30)
    rig.at_maximum()
    rig.enters()
    rig.runs(5.0)
    assert rig.speed == 30.0
    rig.written.clear()

    reads(rig.bus, "b.B", "occupied")
    assert rig.written == []
    rig.runs(0.3)
    assert rig.written == [(rig.clock.now, 0.0)]

    rig.backs()
    assert rig.app.position[TRAIN] == "a"


def braking_for_its_target(deceleration: float = 15) -> Rig:
    """`express` in `stopping`'s block with the whole train in, braking for
    its target below 29 km/h, with this deceleration."""
    rig = Rig(deceleration=deceleration, stopping_speed=30)
    rig.at_maximum()
    rig.enters()
    rig.whole_in()
    while rig.speed == 0.0 or rig.speed >= 29.0:
        rig.runs(0.1)
    return rig


def test_a_far_report_that_does_not_stand_writes_nothing_as_it_brakes_for_its_target() -> (
    None
):
    """The braking goes on as in the same run with `b.B` reading `clear`
    throughout."""
    quiet, reporting = braking_for_its_target(), braking_for_its_target()

    reads(reporting.bus, "b.B", "occupied")
    for rig in (quiet, reporting):
        rig.runs(0.1)
    reads(reporting.bus, "b.B", "clear")
    for rig in (quiet, reporting):
        rig.runs(30.0)

    assert reporting.written == quiet.written


def test_a_far_report_that_stands_stops_a_train_braking_for_its_target_at_once() -> (
    None
):
    """`0.0` in the turn the confirm time ends, the braking's steps before
    it."""
    rig = braking_for_its_target()
    rig.written.clear()

    reads(rig.bus, "b.B", "occupied")
    rig.runs(0.3)

    kmh = [speed for _at, speed in rig.written]
    assert len(kmh) == 3
    assert 0.0 < kmh[1] < kmh[0]
    assert rig.written[-1] == (rig.clock.now, 0.0)


def test_the_far_signal_leaving_stop_as_it_brakes_sends_it_to_the_passing_speed() -> (
    None
):
    """From the speed it has, at its acceleration, 10 km/h per second: its
    speed is changing, so 1 km/h at each step when it is due."""
    rig = Rig(passing_speed=60, stopping_speed=30)
    rig.at_passing_speed(60)
    rig.enters()
    rig.whole_in()
    while rig.speed == 0.0 or rig.speed >= 29.0:
        rig.runs(0.1)
    before = rig.speed
    rig.written.clear()

    rig.shows(b="clear")
    rig.runs(0.2)
    assert [speed for _at, speed in rig.written] == pytest.approx(
        [before + 1.0, before + 2.0]
    )

    rig.runs(10.0)
    assert rig.speed == 60.0


def test_the_far_signal_leaving_stop_as_it_brakes_sends_it_to_an_equal_passing_speed() -> (
    None
):
    """Passing and stopping speed both 30: the limit is the same under
    `stop` and `clear`, and the train still leaves its braking for 30."""
    rig = Rig(passing_speed=30, stopping_speed=30)
    rig.at_passing_speed(30)
    rig.enters()
    rig.whole_in()
    while rig.speed == 0.0 or rig.speed >= 29.0:
        rig.runs(0.1)
    before = rig.speed
    rig.written.clear()

    rig.shows(b="clear")
    rig.runs(0.2)
    assert [speed for _at, speed in rig.written] == pytest.approx(
        [before + 1.0, before + 2.0]
    )

    rig.runs(10.0)
    assert rig.speed == 30.0


def test_a_move_on_from_rest_runs_at_the_passing_speed_to_the_far_sensor() -> None:
    """The front stands short of `b.B`: `c.A` reading `occupied` first is
    not the train and writes nothing, and `b.B`'s report gives it its
    maximum speed."""
    rig = Rig(passing_speed=60, stopping_speed=30)
    rig.at_passing_speed(60)
    rig.enters()
    rig.whole_in()
    rig.runs(30.0)
    assert rig.speed == 0.0

    rig.shows(b="clear")
    reads(rig.bus, "b.B", "clear")
    rig.moves("c")
    rig.runs(10.0)
    assert rig.speed == 60.0
    rig.written.clear()

    reads(rig.bus, "c.A", "occupied")
    rig.runs(0.5)
    assert rig.written == []

    reads(rig.bus, "b.B", "occupied")
    rig.runs(5.0)
    assert rig.speed == 80.0


def test_a_held_train_is_written_nothing_at_its_target_and_the_far_sensor_stops_it() -> (
    None
):
    """The person drives on at 30 km/h after the arrival with the whole
    train in: the far sensor's first report writes `0.0` in that turn, and no
    step follows."""
    rig = Rig(stopping_speed=30)
    takes(rig.bus, TRAIN)
    reads(rig.bus, "a.B", "occupied")
    rig.moves("b")
    turns(rig.bus, TRAIN, 30)
    rig.runs(5.0)
    assert rig.speed == 30.0

    rig.enters()
    rig.whole_in()
    rig.runs(30.0)
    assert rig.kmh() == []

    reads(rig.bus, "b.B", "occupied")
    assert rig.kmh() == [0.0]

    rig.runs(1.0)
    assert rig.kmh() == [0.0]


# -- the measured length (#1847) ----------------------------------------------
#
# Until the entry sensor's `clear` stands the train runs as in a far stop. The
# count at that `clear`'s first report is the train's measured length, and the
# target is (block length + measured length) ÷ 2 past `b.A`, less the run at
# the speed held then over the report delay. The roster's length is not read.


@pytest.mark.parametrize(
    ("roster", "clear", "target"),
    [(200, 300.0, 650.0), (200, 150.0, 575.0), (0, 200.0, 600.0)],
)
def test_a_train_stops_with_its_middle_at_the_blocks_middle_whatever_the_roster_says(
    roster: int, clear: float, target: float
) -> None:
    """The roster says `roster` mm and `b.A` reports `clear` where the writes
    add up to `clear`: the train stops with its front (1000 + `clear`) ÷ 2
    past `b.A`, from the stopping speed at its deceleration, as in
    `stopping`."""
    rig = Rig(train=roster, stopping_speed=30)
    rig.at_maximum()
    rig.enters()
    rig.clears(clear)
    rig.stands()
    rig.runs(30.0)
    kmh = rig.kmh()
    stop = steps(kmh[kmh.index(30.0) :])

    assert kmh[-1] == 0.0
    assert rig.stopped_at() == pytest.approx(target, abs=5.2)
    assert stop[0] == 0.75
    assert stop[1:-1] == pytest.approx([1.5] * len(stop[1:-1]))
    assert 0.0 < stop[-1] <= 1.5


def test_the_measured_length_is_the_count_through_a_change_of_speed() -> None:
    """From 80 km/h the train slows to 30 in about 318 mm, so between the
    entry report and a `clear` at 400 mm its speed changes: the target is
    (1000 + 400) ÷ 2 = 700 mm."""
    rig = Rig(stopping_speed=30)
    rig.at_maximum()
    rig.enters()
    while covered(rig.written, rig.clock.now) < 250.0:
        rig.runs(0.1)
    assert 30.0 < rig.speed < 80.0
    rig.clears(400.0)
    rig.stands()
    rig.runs(30.0)

    assert rig.stopped_at() == pytest.approx(700.0, abs=5.2)


def test_the_target_moves_back_by_the_run_over_the_report_delay() -> None:
    """A report delay of 0.5 s at 30 km/h, 52.083 mm/s: 26.0 mm short of
    the 700 mm of no delay, within a step's run, 5.2 mm."""
    stopped: list[float] = []
    for delay in (0.0, 0.5):
        rig = Rig(stopping_speed=30, report_delay=delay)
        rig.at_maximum()
        rig.enters()
        rig.clears(400.0)
        assert rig.speed == 30.0
        rig.stands()
        rig.runs(30.0)
        stopped.append(rig.stopped_at())

    assert stopped[0] - stopped[1] == pytest.approx(26.0, abs=5.2)


def test_a_target_the_braking_cannot_reach_is_passed_at_the_final_braking_rate() -> (
    None
):
    """A 300 mm block, `b.A` reporting `clear` at 100 mm: the target is
    (300 + 100) ÷ 2 = 200 mm. From 80 km/h the train slows to creep speed by
    the creep point, 270 mm, and is past the target when the `clear` has
    stood: it slows from there at the final braking rate, 4.5 km/h a step,
    the last taking what is left above 0, and stops past the target."""
    rig = Rig(300, stopping_speed=30)
    rig.at_maximum()
    rig.enters()
    rig.clears(100.0)
    rig.stands()
    standing = len(rig.written)
    assert covered(rig.written, rig.clock.now) > 200.0
    rig.runs(10.0)
    # From the write before the turn it stands: that turn's step is the first.
    after = steps([speed for _at, speed in rig.written[standing - 1 :]])

    assert rig.speed == 0.0
    assert after[:-1] == pytest.approx([4.5] * (len(after) - 1))
    assert 0.0 < after[-1] <= 4.5
    assert 200.0 < rig.stopped_at() < 300.0


def creeps_from_the_stopping_speed(rig: Rig) -> float:
    """The train, never measured, slows from 80 km/h at the entry report to
    `b`'s stopping speed, 30, and runs at it with no one rate. From 30 it
    needs 46.3 mm to reach creep speed at its deceleration, 1.5 km/h a step
    after a first half one, and is asked creep speed at the first step where
    that reaches the distance left to the creep point less a step's run at
    30, 5.2 mm. It reaches 10 km/h within 6 mm of the creep point: that
    step's run, and the 0.6 mm its steps run short of a steady slowing.

    How far past `b.A` it was when 10 km/h was written, in mm."""
    kmh = rig.kmh()
    at_thirty = kmh.index(30.0)
    assert kmh[:at_thirty] == pytest.approx([79.25 - 1.5 * n for n in range(33)])
    assert steps(kmh[at_thirty:]) == pytest.approx([0.75] + [1.5] * 12 + [1.25])
    creeps = next(at for at, speed in rig.written if speed == 10.0)
    return covered(rig.written, creeps)


def test_a_train_whose_entry_sensor_never_clears_creeps_to_the_far_sensor() -> None:
    """The roster says 200 mm, and `b.A` never reads `clear`, as for a train
    longer than the block: the train runs at the stopping speed and creeps
    from the creep point, 920 mm in, as in a far stop, to `b.B`, whose
    `occupied`, once it has stood, writes `0.0`."""
    rig = stopping()
    assert creeps_from_the_stopping_speed(rig) == pytest.approx(920.0, abs=6.0)
    rig.written.clear()

    reads(rig.bus, "b.B", "occupied")
    rig.runs(0.3)

    assert rig.written == [(rig.clock.now, 0.0)]


def test_a_clear_that_does_not_stand_measures_nothing() -> None:
    """`b.A` reports `clear` at 300 mm and `occupied` half a second later:
    the train runs on at the stopping speed and creeps from the creep point,
    920 mm in, as in a far stop."""
    rig = Rig(stopping_speed=30)
    rig.at_maximum()
    rig.enters()
    rig.clears(300.0)
    rig.runs(0.5)
    reads(rig.bus, "b.A", "occupied")
    rig.runs(30.0)

    assert creeps_from_the_stopping_speed(rig) == pytest.approx(920.0, abs=6.0)


def test_a_clear_after_unknown_measures_nothing() -> None:
    """`b.A`'s `occupied` stands, `b.A` goes `unknown` and the tail passes
    it then, and it comes back reading `clear` at 400 mm. That `clear` is
    not the tail passing: the move is over with the whole train in, and the
    train runs on at the stopping speed and creeps from the creep point,
    920 mm in, as in a far stop."""
    rig = Rig(stopping_speed=30)
    rig.at_maximum()
    rig.enters()
    rig.runs(0.5)
    reads(rig.bus, "b.A", "unknown")
    rig.clears(400.0)
    rig.stands()
    rig.runs(30.0)

    assert creeps_from_the_stopping_speed(rig) == pytest.approx(920.0, abs=6.0)


def test_the_creep_point_of_a_train_never_measured_counts_the_report_delay() -> None:
    """A report delay of 0.5 s at 80 km/h, the speed held at `b.A`'s report,
    138.889 mm/s: the train reaches creep speed 69.4 mm sooner past `b.A`
    than with no delay, as in a far stop, within a step's run at 30, 5.2
    mm."""
    reached: list[float] = []
    for delay in (0.0, 0.5):
        rig = Rig(stopping_speed=30, report_delay=delay)
        rig.at_maximum()
        rig.enters()
        rig.runs(30.0)
        reached.append(creeps_from_the_stopping_speed(rig))

    assert reached[0] - reached[1] == pytest.approx(69.4, abs=5.2)


def test_the_entry_sensors_clear_leaves_the_creep_point_of_a_move_that_goes_on() -> (
    None
):
    """`last` false: the far stop, whose count the `clear` at 300 mm does not
    touch. From 80 km/h the train slows at one rate, 0.594 km/h a step, and
    reaches creep speed at the creep point, 920 mm in, within a step's run
    at 10.6 km/h, the most it runs at in the step before, 1.84 mm."""
    rig = Rig(stopping_speed=30)
    rig.at_maximum(last=False)
    rig.enters()
    rig.clears(300.0)
    rig.stands()
    rig.runs(30.0)
    creeps = next(at for at, speed in rig.written if speed == 10.0)

    assert covered(rig.written, creeps) == pytest.approx(920.0, abs=1.84)


def test_a_held_train_is_written_nothing_at_the_clear() -> None:
    """The person drives at 30 km/h, and `b.A` reports `clear` at 300 mm:
    the `clear` that stands writes nothing."""
    rig = Rig(stopping_speed=30)
    takes(rig.bus, TRAIN)
    reads(rig.bus, "a.B", "occupied")
    rig.moves("b")
    turns(rig.bus, TRAIN, 30)
    rig.runs(5.0)
    rig.enters()
    rig.clears(300.0)
    rig.stands()
    rig.runs(1.0)

    assert rig.kmh() == []


# -- the far stop --------------------------------------------------------------


def slows_at_one_rate_to_the_creep_point(rig: Rig) -> None:
    """In a 1000 mm block the creep point is 1000 − 30 − 5 % × 1000 = 920 mm
    past `b.A`. From 80 km/h, 138.889 mm/s, to creep speed, 10 km/h, 17.361
    mm/s, in 920 mm is (138.889² − 17.361²) ÷ (2 × 920) = 10.320 mm/s², or
    5.944 km/h per second: 0.5944 km/h a step of 0.1 s. The first step is a
    half one, 117 whole ones fit in the rest of the 70 km/h, and the last
    takes what is left above 10. 10 km/h is first written at the creep point,
    within a step's run at 10.6 km/h, the most the train runs at in the step
    before, 1.84 mm."""
    kmh = rig.kmh()
    slowing = steps([80.0, *kmh[: kmh.index(10.0) + 1]])
    creeps = next(at for at, speed in rig.written if speed == 10.0)

    assert slowing[0] == pytest.approx(0.2972, abs=0.001)
    assert slowing[1:-1] == pytest.approx([0.5944] * 117, abs=0.001)
    assert 0.0 < slowing[-1] <= 0.5944
    assert covered(rig.written, creeps) == pytest.approx(920.0, abs=1.84)


@pytest.mark.parametrize("train", [1000, 1200])
def test_a_train_as_long_as_the_block_or_longer_creeps_to_the_far_sensor(
    train: int,
) -> None:
    """It slows at one rate to creep speed, 10 km/h, at the creep point, and
    the far sensor's `occupied`, once it has stood, writes `0.0`."""
    rig = stopping(train=train)
    slows_at_one_rate_to_the_creep_point(rig)
    assert rig.kmh()[-1] == 10.0
    rig.written.clear()

    reads(rig.bus, "b.B", "occupied")
    rig.runs(0.3)

    assert rig.written == [(rig.clock.now, 0.0)]


def test_a_shorter_train_whose_request_goes_on_creeps_to_the_far_sensor() -> None:
    """A move with `last` false (#1681). The whole train in ends nothing:
    the train slows at one rate to creep speed, 10 km/h, at the creep point,
    and is written no `0.0` before the far sensor's `occupied` has stood."""
    rig = Rig(stopping_speed=30)
    rig.at_maximum(last=False)
    rig.enters()
    rig.whole_in()
    rig.runs(30.0)
    slows_at_one_rate_to_the_creep_point(rig)
    assert rig.kmh()[-1] == 10.0
    assert 0.0 not in rig.kmh()
    rig.written.clear()

    reads(rig.bus, "b.B", "occupied")
    rig.runs(0.3)

    assert rig.written == [(rig.clock.now, 0.0)]
