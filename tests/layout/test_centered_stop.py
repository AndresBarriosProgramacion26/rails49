"""A train `layout` drives, shorter than a `centered` block, comes to rest
with its middle near the block's middle, and its move ends when the whole
train is in (#1663, GLOSSARY.md, **Stop position**), where the move says its
request ends in the block: `last` true, as every move here is unless a test
says otherwise. A move with `last` false takes the far stop (#1681).

Run in N on a line of three blocks, `a`, `b` and `c`, each entered at `.A`
and left at `.B`, `b` `centered`. `express` is one locomotive as long as a
test says, with maximum speed 80 km/h, acceleration 10 and deceleration 15
km/h per second, on the assumed curve, 250 km/h at full. It runs into `b`
at 80, its front past `a.B`, and `b.B` shows `stop` unless a test says
otherwise.

In N 1 km/h is 1.7361 mm/s. A 200 mm train in a 1000 mm block stops with
its front (1000 + 200) ÷ 2 = 600 mm past `b.A`. From the stopping speed, 30
km/h, 52.083 mm/s, it needs 52.083² ÷ (2 × 26.042) = 52.1 mm at its
deceleration, so it is asked 0 at about 548 mm, up to a step's run early,
and rests near 600 mm. A 100 mm train in a 300 mm block stops 200 mm past
`b.A`: from 80 km/h, 138.889 mm/s, it would need 370 mm at its
deceleration, so it slows from the entry report at 138.889² ÷ 400 = 48.23
mm/s², 27.8 km/h per second, and rests near 200 mm.
"""

from itertools import pairwise

import pytest

from tc49.layout import LayoutInterface
from tc49.lib.bus import InProcessBus, Payload
from tc49.lib.clock import Clock
from tc49.lib.inventory import AUTOMATIC
from tc49.lib.layout import Layout
from tc49.lib.roster import Car, Colour, Coupled, Roster, Train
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


def roster(train: int, deceleration: float = 15) -> Roster:
    """`express`, one locomotive `train` mm long, with this deceleration."""
    engine = Car(
        "express-80",
        "locomotive",
        train,
        addr="3",
        acceleration=10,
        deceleration=deceleration,
        max_speed=80,
        full_power=50,
    )
    return Roster("line", {TRAIN: Train((Coupled(engine),), colour=Colour.ORANGE)})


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
        **fields: float | str,
    ) -> None:
        self.train = train
        self.clock = Clock()
        self.bus = InProcessBus(self.clock)
        self.app = LayoutInterface(
            self.bus,
            line(length, fields),
            roster(train, deceleration),
            self.clock,
            throttle_silence_s=NEVER_SILENT_S,
            point_gap=0.0,
            sensor_silence_s=NEVER_SILENT_S,
            arrival_allowance_s=allowance,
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
        is the one of the correction (#1688)."""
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


# -- a 200 mm train in a 1000 mm block -----------------------------------------


def test_it_rests_with_its_front_between_500_and_700_mm_past_the_entry_sensor() -> None:
    rig = stopping()

    assert rig.kmh()[-1] == 0.0
    assert 500.0 <= rig.stopped_at() <= 700.0


def test_it_stops_from_the_stopping_speed_at_its_deceleration() -> None:
    """15 km/h per second: 0.75 km/h in the first step, which is half, then
    1.5 km/h a step, the last taking what is left above 0."""
    rig = stopping()
    kmh = rig.kmh()
    stop = steps(kmh[kmh.index(30.0) :])

    assert stop[0] == 0.75
    assert stop[1:-1] == pytest.approx([1.5] * len(stop[1:-1]))
    assert 0.0 < stop[-1] <= 1.5


# -- a 100 mm train in a 300 mm block ------------------------------------------


def short() -> Rig:
    """`express`, 100 mm, into a 300 mm `b` at 80 km/h, run until it
    stands."""
    rig = Rig(300, 100)
    rig.at_maximum()
    rig.enters()
    rig.runs(10.0)
    return rig


def test_from_80_in_a_300_mm_block_it_stops_at_about_28_km_h_per_second() -> None:
    """27.8 km/h per second from the entry report: 1.389 km/h in its turn,
    which is half a step, then 2.778 km/h a step, the last taking what is
    left above 0."""
    rig = short()
    kmh = rig.kmh()

    assert kmh[0] == pytest.approx(80.0 - 1.389, abs=0.001)
    assert steps(kmh)[:-1] == pytest.approx([2.778] * (len(kmh) - 2), abs=0.001)
    assert kmh[-1] == 0.0


def test_from_80_in_a_300_mm_block_it_rests_between_170_and_230_mm_in() -> None:
    assert 170.0 <= short().stopped_at() <= 230.0


# -- the arrival ---------------------------------------------------------------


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
    rig.at_maximum()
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
    rig.at_maximum()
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
    rig.at_maximum()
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


# -- the entry sensor's clear (#1688) ------------------------------------------
#
# At the `clear` that stands the count becomes the train's length, 200 mm,
# plus what it ran since that `clear`'s first report. A `clear` reported where
# the writes add up to `x` puts the count back by `x` − 200, so the train
# stops where the writes add up to its target plus that.


def test_a_clear_at_300_mm_that_stands_stops_it_with_the_writes_at_700_mm() -> None:
    """The count goes back by 100 mm: 600 + 100. It stops from the stopping
    speed at its deceleration, as in `stopping`."""
    rig = Rig(stopping_speed=30)
    rig.at_maximum()
    rig.enters()
    rig.clears(300.0)
    rig.stands()
    rig.runs(30.0)
    kmh = rig.kmh()
    stop = steps(kmh[kmh.index(30.0) :])

    assert kmh[-1] == 0.0
    assert 675.0 <= rig.stopped_at() <= 725.0
    assert stop[0] == 0.75
    assert stop[1:-1] == pytest.approx([1.5] * len(stop[1:-1]))
    assert 0.0 < stop[-1] <= 1.5


def test_a_clear_at_150_mm_that_stands_stops_it_with_the_writes_at_550_mm() -> None:
    """The count goes on by 50 mm: 600 − 50."""
    rig = Rig(stopping_speed=30)
    rig.at_maximum()
    rig.enters()
    rig.clears(150.0)
    rig.stands()
    rig.runs(30.0)

    assert rig.kmh()[-1] == 0.0
    assert 525.0 <= rig.stopped_at() <= 575.0


def test_a_clear_that_stands_as_it_brakes_has_it_run_on_to_the_corrected_target() -> (
    None
):
    """A 500 mm block: the target is 350 mm. From 80 km/h, 138.889 mm/s,
    it needs 370 mm at its deceleration, so it brakes from the entry report
    at 138.889² ÷ 700 = 27.56 mm/s². At 270 mm it runs at about 65 mm/s, and
    a second later it has run about 51 mm more and runs at about 37 mm/s. The
    count is then about 200 + 51 = 251 mm, 99 mm short of the target, more
    than the 26 mm it needs to stop: the braking ends, it is asked 30 km/h,
    and it is asked 0 again near the corrected target, the writes at 350 +
    70 = 420 mm."""
    rig = Rig(500, stopping_speed=30)
    rig.at_maximum()
    rig.enters()
    rig.clears(270.0)
    rig.stands()
    standing = len(rig.written)
    rig.runs(30.0)
    # From the write before the turn it stands: the braking until then.
    before = rig.written[standing - 3][1]
    after = [speed for _at, speed in rig.written[standing - 2 :]]

    assert after[0] < min(before, 30.0)
    assert any(later > before for before, later in pairwise(after))
    assert rig.kmh().count(0.0) == 1
    assert rig.kmh()[-1] == 0.0
    assert 395.0 <= rig.stopped_at() <= 445.0


def test_a_clear_that_stands_past_the_corrected_target_brakes_at_45_km_h_per_second() -> (
    None
):
    """A 300 mm block: the target is 250 mm. From 80 km/h it brakes from the
    entry report at 138.889² ÷ 500 = 38.58 mm/s², 22.2 km/h per second. At
    170 mm it runs at about 77 mm/s, and a second later the count is about
    200 + 58 = 258 mm, past the target: from that turn it slows at the final
    braking rate, 4.5 km/h a step, the last taking what is left above 0."""
    rig = Rig(300, stopping_speed=30)
    rig.at_maximum()
    rig.enters()
    rig.clears(170.0)
    rig.stands()
    standing = len(rig.written)
    rig.runs(10.0)
    # From the write before the turn it stands: that turn's step is the first.
    after = steps([speed for _at, speed in rig.written[standing - 2 :]])

    assert rig.speed == 0.0
    assert after[:-1] == pytest.approx([4.5] * (len(after) - 1))
    assert 0.0 < after[-1] <= 4.5


def test_a_clear_that_stands_after_its_0_writes_nothing_and_ends_the_move() -> None:
    """A move back out is acted on at once: nothing holds it."""
    rig = Rig(stopping_speed=30)
    rig.at_maximum()
    rig.enters()
    rig.runs(30.0)
    assert rig.speed == 0.0
    rig.written.clear()

    reads(rig.bus, "b.A", "clear")
    rig.stands()
    assert rig.written == []

    rig.backs()
    assert rig.app.position[TRAIN] == "a"


def test_a_clear_that_does_not_stand_corrects_nothing() -> None:
    """`b.A` reports `clear` at 300 mm and `occupied` half a second later:
    the train stops at the count's 600 mm."""
    rig = Rig(stopping_speed=30)
    rig.at_maximum()
    rig.enters()
    rig.clears(300.0)
    rig.runs(0.5)
    reads(rig.bus, "b.A", "occupied")
    rig.runs(30.0)

    assert rig.kmh()[-1] == 0.0
    assert 575.0 <= rig.stopped_at() <= 625.0


def test_a_clear_after_unknown_corrects_nothing() -> None:
    """`b.A`'s `occupied` stands, `b.A` goes `unknown` and the tail passes
    it then, about 200 mm in, and it comes back reading `clear` at 400 mm.
    That `clear` is not the tail passing: the train stops at the count's
    600 mm, not at 400 + 400 = 800 mm."""
    rig = Rig(stopping_speed=30)
    rig.at_maximum()
    rig.enters()
    rig.runs(0.5)
    reads(rig.bus, "b.A", "unknown")
    rig.clears(400.0)
    rig.stands()
    rig.runs(30.0)

    assert rig.kmh()[-1] == 0.0
    assert 575.0 <= rig.stopped_at() <= 625.0


def test_the_entry_sensors_clear_leaves_the_creep_point_of_a_move_that_goes_on() -> (
    None
):
    """`last` false: the far stop, whose count the `clear` at 300 mm does not
    touch. The creep point is 970 mm in, and slowing from 30 to 10 km/h at
    15 km/h per second takes 46.3 mm, so it is asked creep speed at 923.7
    mm, up to a step's run, 5.2 mm, early."""
    rig = Rig(stopping_speed=30)
    rig.at_maximum(last=False)
    rig.enters()
    rig.clears(300.0)
    rig.stands()
    rig.runs(30.0)
    at_thirty = rig.kmh().index(30.0)
    slows = next(at for at, speed in rig.written[at_thirty + 1 :] if speed < 30.0)

    assert 918.0 <= covered(rig.written, slows) <= 924.0


def test_a_held_train_is_written_nothing_at_the_correction() -> None:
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


@pytest.mark.parametrize("train", [1000, 1200])
def test_a_train_as_long_as_the_block_or_longer_creeps_to_the_far_sensor(
    train: int,
) -> None:
    """Creep speed, 10 km/h, and the far sensor's `occupied`, once it has
    stood, writes `0.0`."""
    rig = stopping(train=train)
    assert rig.kmh()[-1] == 10.0
    rig.written.clear()

    reads(rig.bus, "b.B", "occupied")
    rig.runs(0.3)

    assert rig.written == [(rig.clock.now, 0.0)]


def test_a_shorter_train_whose_request_goes_on_creeps_to_the_far_sensor() -> None:
    """A move with `last` false (#1681). The whole train in ends nothing:
    the train slows to creep speed, 10 km/h, and is written no `0.0` before
    the far sensor's `occupied` has stood."""
    rig = Rig(stopping_speed=30)
    rig.at_maximum(last=False)
    rig.enters()
    rig.whole_in()
    rig.runs(30.0)
    assert rig.kmh()[-1] == 10.0
    assert 0.0 not in rig.kmh()
    rig.written.clear()

    reads(rig.bus, "b.B", "occupied")
    rig.runs(0.3)

    assert rig.written == [(rig.clock.now, 0.0)]
