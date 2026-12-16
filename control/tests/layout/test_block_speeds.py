"""A train `layout` drives runs at the speed limit where its front is
(#1659, GLOSSARY.md, **Speed limit**).

Run on a line of four blocks, `a`, `b`, `c` and `d`, each entered at `.A` and
left at `.B`, whose document gives a block its passing speed and stopping
speed where a test says so. `express` is one locomotive at address `3` with
maximum speed 80 km/h, acceleration 10 and deceleration 15 km/h per second,
and a full-power speed of 40 km/h, half its maximum. No curve row is
published, so a speed is written as its part of the 250 km/h assumed at
full, and the tests read it back in km/h (`Rig.kmh`).
"""

from itertools import pairwise

import pytest
from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import AUTOMATIC

from tc49.layout import LayoutInterface
from tc49.lib.layout import Layout
from tc49.lib.roster import Car, Colour, Coupled, Roster, Train
from tests.layout.railroad import (
    ASPECTS,
    MOVE,
    NEVER_SILENT_S,
    align,
    commanded,
    energised,
    faces,
    gives,
    move,
    reads,
    runs,
    settle,
    speeds,
    stand,
    switches,
    takes,
    turns,
)

BLOCKS = ("a", "b", "c", "d")
TRAIN = "express"
Fields = dict[str, dict[str, float]]


def line(fields: Fields) -> Layout:
    """The line, every block 1000 mm long, each block with the passing speed
    and stopping speed `fields` gives it."""
    return Layout.from_document(
        {
            "layout": "line",
            "blocks": {
                block: {"length": 1000, **fields.get(block, {})} for block in BLOCKS
            },
            "connections": {
                "ab": {"transits": {"t": ["a.B", "b.A"]}},
                "bc": {"transits": {"t": ["b.B", "c.A"]}},
                "cd": {"transits": {"t": ["c.B", "d.A"]}},
            },
        }
    )


def roster() -> Roster:
    engine = Car(
        "express-80",
        "locomotive",
        600,
        addr="3",
        acceleration=10,
        deceleration=15,
        max_speed=80,
        full_power=50,
    )
    return Roster("line", {TRAIN: Train((Coupled(engine),), colour=Colour.ORANGE)})


class Rig:
    """The app on the line in `automatic`, live, every sensor reading
    `clear`, with `express` standing in `a`, its nose to `a.B`.

    `heard` is every traction write since the rig was built, or since a test
    took them out."""

    def __init__(self, **fields: dict[str, float]) -> None:
        self.clock = Clock()
        self.bus = InProcessBus(self.clock)
        self.app = LayoutInterface(
            self.bus,
            line(fields),
            roster(),
            self.clock,
            throttle_silence_s=NEVER_SILENT_S,
            point_gap=0.0,
            sensor_silence_s=NEVER_SILENT_S,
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
        self.heard: list[tuple[str, Payload]] = commanded(self.bus)
        self.bus.drain()
        self.heard.clear()

    def shows(self, **aspects: str) -> None:
        """The dispatcher's picture of the signals: the aspect at the `.B`
        end of each block named, and `stop` at every end not named."""
        self.bus.publish(
            ASPECTS,
            {"aspects": {f"{block}.B": aspect for block, aspect in aspects.items()}},
        )
        self.bus.drain()

    def moves(self, into: str) -> None:
        """The move into `into` from the block before it on the line, with
        the facing the scheduler says at its grant."""
        origin = BLOCKS[BLOCKS.index(into) - 1]
        faces(self.bus, **{TRAIN: f"{origin}.A-to-B"})
        align(self.bus, f"{origin}{into}", "t")
        move(self.bus, TRAIN, f"{origin}{into}", "t", into, last=True)

    def reads(self, end: str, level: str = "occupied") -> None:
        """One report from a sensor."""
        reads(self.bus, end, level)

    def runs(self, seconds: float) -> None:
        """Time passing as the loop makes it pass, a step at a time."""
        runs(self.bus, self.app, self.clock, seconds)

    def kmh(self) -> list[float]:
        """Each speed written to the locomotive since last asked, in scale
        km/h."""
        written = [round(speed * 250, 6) for _addr, speed in speeds(self.heard)]
        self.heard.clear()
        return written


def near(expected: list[float]) -> object:
    """`expected` as a write can carry it: a fraction of full to six places,
    which is 0.00025 km/h over the 250 km/h assumed at full."""
    return pytest.approx(expected, abs=0.001)


# -- a start from the block the train stands in --------------------------------


def test_a_train_placed_short_of_its_exit_sensor_starts_at_the_passing_speed() -> None:
    """The signal at `a.B` shows `clear`, so the limit in `a` is its passing
    speed: 0.5 km/h in the turn of the move, then 1 km/h a step, to 40."""
    rig = Rig(a={"passing_speed": 40})
    rig.shows(a="clear")

    rig.moves("b")
    rig.runs(0.2)
    assert rig.kmh() == [0.5, 1.5, 2.5]

    rig.runs(5.0)
    assert rig.kmh()[-1] == 40.0


def test_the_exit_sensors_occupied_report_takes_it_to_its_maximum_speed() -> None:
    """`b` gives no passing speed, so past `a.B` the limit is the train's
    maximum speed. From 40 km/h, its full-power speed:
    0.5 km/h in the turn of the report, then 400 ÷ `v` km/h per second, to
    80."""
    rig = Rig(a={"passing_speed": 40})
    rig.shows(a="clear")
    rig.moves("b")
    rig.runs(5.0)
    rig.kmh()

    rig.reads("a.B")
    rig.runs(0.2)
    assert rig.kmh() == near([40.5, 41.487654, 42.451797])

    rig.runs(7.0)
    assert rig.kmh()[-1] == 80.0


def test_a_train_over_its_exit_sensor_starts_at_its_maximum_speed() -> None:
    """`a.B` reads `occupied` when the move is acted on, so the front is
    past it: the start does not hold at the 40 km/h of `a`."""
    rig = Rig(a={"passing_speed": 40})
    rig.shows(a="clear")
    rig.reads("a.B")

    rig.moves("b")
    rig.runs(4.5)
    assert rig.kmh()[-1] > 40.0

    rig.runs(7.0)
    assert rig.kmh()[-1] == 80.0


def test_a_passing_speed_above_the_maximum_speed_is_held_to_it() -> None:
    rig = Rig(a={"passing_speed": 120})
    rig.shows(a="clear")

    rig.moves("b")
    rig.runs(12.0)

    written = rig.kmh()
    assert written[-1] == 80.0
    assert max(written) == 80.0


# -- between the far sensor and the next block's entry sensor ------------------


def test_leaving_for_a_block_with_the_same_passing_speed_it_holds_that_speed() -> None:
    """Past `a.B` the limit is the 40 km/h of `b`, so the train runs on at
    40 to `b.A` and through it."""
    rig = Rig(a={"passing_speed": 40}, b={"passing_speed": 40})
    rig.shows(a="clear", b="clear")
    rig.moves("b")
    rig.runs(5.0)
    assert rig.kmh()[-1] == 40.0

    rig.reads("a.B")
    rig.runs(7.0)
    rig.reads("b.A")
    rig.runs(2.0)

    assert rig.kmh() == []


def test_leaving_for_a_faster_block_it_runs_up_to_that_blocks_passing_speed() -> None:
    """From the 40 km/h of `a` to the 60 of `b`, at `a.B`, and no further."""
    rig = Rig(a={"passing_speed": 40}, b={"passing_speed": 60})
    rig.shows(a="clear")
    rig.moves("b")
    rig.runs(5.0)
    rig.kmh()

    rig.reads("a.B")
    rig.runs(7.0)

    written = rig.kmh()
    assert written[-1] == 60.0
    assert max(written) == 60.0


# -- at the entry sensor's first report ----------------------------------------


def at_maximum(**fields: dict[str, float]) -> Rig:
    """`express` moved into `b` and run up to its maximum speed, 80 km/h,
    in `a`, which gives no passing speed and whose far signal shows `clear`.
    Its front then reaches `a.B`, and the limit is that of `b`. The steps
    up to 80, and the one in the turn of that report, are taken out."""
    rig = Rig(**fields)
    rig.shows(a="clear")
    rig.moves("b")
    rig.runs(12.0)
    assert rig.kmh()[-1] == 80.0
    rig.reads("a.B")
    rig.kmh()
    return rig


@pytest.mark.parametrize("aspect", ["clear", "caution"])
def test_entering_a_block_it_slows_to_the_passing_speed_at_its_deceleration(
    aspect: str,
) -> None:
    """15 km/h per second from `a.B`, where the limit becomes the 40 km/h of
    `b`: 0.75 km/h in the turn of that report, then 1.5 km/h a step, a step
    each 0.1 s, and 40 km/h 2.7 s after the report. The entry sensor's first
    report, in the turn after, changes nothing."""
    rig = at_maximum(b={"passing_speed": 40})
    rig.shows(b=aspect)
    assert rig.kmh() == []

    rig.reads("b.A")
    assert rig.kmh() == []
    rig.runs(0.1)
    assert rig.kmh() == [77.75]
    rig.runs(0.1)
    assert rig.kmh() == [76.25]
    rig.runs(2.4)
    assert rig.kmh()[-1] == 40.25
    rig.runs(0.1)
    assert rig.kmh() == [40.0]

    rig.runs(1.0)
    assert rig.kmh() == []


def test_a_block_that_gives_no_passing_speed_sets_no_limit() -> None:
    rig = at_maximum()
    rig.shows(b="clear")

    rig.reads("b.A")
    rig.runs(2.0)

    assert rig.kmh() == []


def test_toward_a_far_signal_at_stop_it_is_held_to_the_passing_speed() -> None:
    """`state/aspects` names no end, so `b.B` reads `stop`. The train is
    brought to the 40 km/h of `b` at its deceleration, 2.7 s after the
    report, not to the stopping speed. Its next look, a step's run later
    and about 287 mm in, has it slow at one rate to creep speed at the creep
    point, 920 mm in: (69.444² − 17.361²) ÷ (2 × 632.9) = 3.572 mm/s², 2.06
    km/h per second, 0.103 km/h in that turn, which is half a step, then
    0.206 km/h a step."""
    rig = at_maximum(b={"stopping_speed": 25, "passing_speed": 40})

    rig.reads("b.A")
    rig.runs(2.7)
    assert rig.kmh()[-1] == 40.0
    rig.runs(1.3)

    written = rig.kmh()
    assert written == near([39.89725 - 0.20575 * n for n in range(13)])


def started_toward_80(seconds: float, **fields: dict[str, float]) -> Rig:
    """`express` `seconds` into its start toward 80 km/h, its front past
    `a.B`, then its front at `b.A`, `b.B` reading `stop`. The steps up to
    that report are taken out."""
    rig = Rig(**fields)
    rig.reads("a.B")
    rig.moves("b")
    rig.runs(seconds)
    rig.kmh()
    rig.reads("b.A")
    return rig


def test_entering_below_the_stopping_speed_it_rises_to_it_then_slows() -> None:
    """A second into its start the train runs at 10.5 km/h, above creep
    speed and below the 30 km/h stopping speed of `b`, which gives none. From
    the entry report it goes on up at 1 km/h a step, the next step taken when
    it was due, to 30, about 69 mm in. Its next look, a step's run later at
    about 75 mm, has it slow at one rate to creep speed at the creep point,
    920 mm in: (52.083² − 17.361²) ÷ (2 × 845) = 1.427 mm/s², 0.822 km/h per
    second, 0.0822 km/h a step (#1919)."""
    rig = started_toward_80(1.0)
    assert rig.kmh() == []
    rig.runs(40.0)

    written = rig.kmh()
    top = written.index(30.0)
    assert written[: top + 1] == [11.5 + n for n in range(19)] + [30.0]
    assert max(written) == 30.0
    falling = [before - after for before, after in pairwise(written[top:])][1:-1]
    assert falling == pytest.approx([0.0822] * len(falling), abs=0.001)
    assert written[-1] == 10.0


@pytest.mark.parametrize(("b", "top"), [({"stopping_speed": 20}, 20.5), ({}, 30.0)])
def test_the_speed_below_which_a_train_is_held_is_the_stopping_speed(
    b: dict[str, float], top: float
) -> None:
    """At 20.5 km/h, 2 s into its start, the train is above a stopping speed
    of 20 and slows from 20.5, and below the 30 of a block that gives none
    and goes on up to 30 first (#1919)."""
    rig = started_toward_80(2.0, b=b)
    rig.runs(40.0)

    written = rig.kmh()
    assert max([20.5, *written]) == top
    assert written[-1] == 10.0


def test_held_to_a_stopping_speed_of_20_it_rises_to_20_then_slows() -> None:
    """At 14.5 km/h, 1.4 s into its start, below the 20 km/h stopping speed
    of `b`, the train goes on up to 20 and slows from there (#1919)."""
    rig = started_toward_80(1.4, b={"stopping_speed": 20})
    rig.runs(40.0)

    written = rig.kmh()
    top = written.index(20.0)
    assert written[: top + 1] == [15.5 + n for n in range(5)] + [20.0]
    assert written[top + 1 :] == sorted(written[top + 1 :], reverse=True)
    assert max(written) == 20.0
    assert written[-1] == 10.0


@pytest.mark.parametrize("kmh", [30.0, 31.0])
def test_entering_at_or_just_above_the_stopping_speed_it_slows_at_one_rate(
    kmh: float,
) -> None:
    """At the 30 km/h stopping speed of `b`, which gives none, and at 31,
    the passing speed of `a` and `b`, the train slows from the entry report
    at one rate: half a step in the turn of the report, then the same each
    step, to creep speed. At 31 it is not first brought down to 30 at its
    deceleration (#1919)."""
    rig = Rig(a={"passing_speed": kmh}, b={"passing_speed": kmh})
    rig.shows(a="clear")
    rig.moves("b")
    rig.runs(5.0)
    assert rig.kmh()[-1] == kmh
    rig.reads("a.B")
    rig.reads("b.A")
    rig.runs(40.0)

    written = rig.kmh()
    falling = [before - after for before, after in pairwise([kmh, *written])]
    reached = written.index(10.0)
    assert falling[0] == pytest.approx(falling[1] / 2, abs=0.001)
    assert falling[1:reached] == pytest.approx([falling[1]] * (reached - 1), abs=0.001)
    assert written[reached:] == [10.0]


def test_entering_at_a_passing_speed_below_the_stopping_speed_it_slows_from_it() -> (
    None
):
    """`a` and `b` give a passing speed of 20 and `b` no stopping speed, 30.
    At 20 km/h the train is held to the lower of the two, 20: it never goes
    above 20, and slows from the entry report at one rate, half a step in the
    turn of the report and then the same each step, to creep speed (#1919)."""
    rig = Rig(a={"passing_speed": 20}, b={"passing_speed": 20})
    rig.shows(a="clear")
    rig.moves("b")
    rig.runs(5.0)
    assert rig.kmh()[-1] == 20.0
    rig.reads("a.B")
    rig.reads("b.A")
    rig.runs(40.0)

    written = rig.kmh()
    assert max(written) < 20.0
    falling = [before - after for before, after in pairwise([20.0, *written])]
    reached = written.index(10.0)
    assert falling[0] == pytest.approx(falling[1] / 2, abs=0.001)
    assert falling[1:reached] == pytest.approx([falling[1]] * (reached - 1), abs=0.001)
    assert written[reached:] == [10.0]


def test_entering_below_a_passing_speed_below_the_stopping_speed_it_rises_to_it() -> (
    None
):
    """`b` gives a passing speed of 20 and no stopping speed, 30. At 11.5
    km/h, 1.1 s into its start, the train goes on up to 20, not 30, and
    slows from there at one rate to creep speed (#1919)."""
    rig = started_toward_80(1.1, b={"passing_speed": 20})
    rig.runs(40.0)

    written = rig.kmh()
    top = written.index(20.0)
    assert written[: top + 1] == [12.5 + n for n in range(8)] + [20.0]
    assert max(written) == 20.0
    falling = [before - after for before, after in pairwise(written[top:])][1:-1]
    assert falling == pytest.approx([falling[0]] * len(falling), abs=0.001)
    assert written[-1] == 10.0


def test_entering_at_or_below_creep_speed_it_is_held_to_the_stopping_speed() -> None:
    """0.8 s into its start the train runs at 8.5 km/h, below creep speed.
    `b.B` reads `stop`: from the entry report its limit is the 25 km/h of
    `b`'s stopping speed, not the 60 of its passing speed. It goes on up at
    1 km/h a step to 25, about 52 mm in, then slows at one rate to creep
    speed at the creep point, 920 mm in: (43.403² − 17.361²) ÷ (2 × 868) =
    0.912 mm/s², 0.525 km/h per second, 0.0525 km/h a step."""
    rig = Rig(b={"passing_speed": 60, "stopping_speed": 25})
    rig.reads("a.B")
    rig.moves("b")
    rig.runs(0.8)
    assert rig.kmh()[-1] == 8.5

    rig.reads("b.A")
    rig.runs(40.0)

    written = rig.kmh()
    top = written.index(25.0)
    assert written[: top + 1] == [9.5 + n for n in range(16)] + [25.0]
    assert max(written) == 25.0
    falling = [before - after for before, after in pairwise(written[top:])][1:-1]
    assert falling == pytest.approx([0.0525] * len(falling), abs=0.001)
    assert written[-1] == 10.0


# -- at the far sensor's first report, with a further move ---------------------


def in_b(aspect: str, **fields: dict[str, float]) -> Rig:
    """`express` running in `b` at its limit there, its front short of
    `b.B`, whose signal shows `aspect`. The steps to that speed are taken
    out."""
    rig = at_maximum(**fields)
    rig.shows(b=aspect)
    rig.reads("b.A")
    rig.runs(4.0)
    rig.kmh()
    return rig


def test_with_a_further_move_it_runs_up_to_its_maximum_speed_from_the_far_sensor() -> (
    None
):
    """The move into `c` is acted on with the front short of `b.B`, so the
    limit is still the 40 km/h of `b` and nothing is written. That sensor's
    first report takes the train to 80: 0.5 km/h in that turn, then 400 ÷ `v`
    km/h per second above its full-power speed of 40."""
    rig = in_b("clear", b={"passing_speed": 40})

    rig.moves("c")
    rig.runs(1.0)
    assert rig.kmh() == []

    rig.reads("b.B")
    rig.runs(0.2)
    assert rig.kmh() == near([40.5, 41.487654, 42.451797])

    rig.runs(7.0)
    assert rig.kmh()[-1] == 80.0


def test_with_two_moves_acted_on_the_limit_follows_the_front_block_by_block() -> None:
    """Both moves are acted on with the train standing in `a`. It runs at
    the 20 km/h of `a` to `a.B`, at the 40 of `b` from there to `b.B` and at
    the 60 of `c` to `c.A`. From there it slows at one rate to creep speed
    at the creep point, `c.B` showing `stop`: 3.30 km/h per second, as
    `test_arrival.py` works out, so 33.416 km/h 8 s after the report."""
    rig = Rig(
        a={"passing_speed": 20},
        b={"passing_speed": 40},
        c={"passing_speed": 60, "stopping_speed": 25},
    )
    rig.shows(a="clear", b="caution")
    rig.moves("b")
    rig.moves("c")

    written: list[float] = []
    reached: list[float] = []
    for end in ("a.A", "a.B", "b.A", "b.B", "c.A"):
        rig.reads(end)
        rig.runs(8.0)
        written += rig.kmh()
        reached.append(written[-1])

    assert reached == near([20.0, 40.0, 40.0, 60.0, 33.41575])


def test_an_entry_reading_from_before_the_far_sensors_counts_once_it_has_stood() -> (
    None
):
    """`c.A` reports `occupied` with the front known to be short of `b.B`,
    which is not the train, and nothing is written. `b.B` then reports, so
    when the level at `c.A` has stood the front is in `c`: the train is
    asked the stopping speed of `c`."""
    rig = in_b("clear", c={"stopping_speed": 25})
    rig.moves("c")
    assert rig.kmh() == []

    rig.reads("c.A")
    assert rig.kmh() == []
    rig.reads("b.B")
    assert rig.kmh() == []

    rig.runs(5.0)
    assert rig.kmh()[-1] == 25.0


# -- a speed given back, and a move back out -----------------------------------


def test_a_speed_given_back_after_the_far_sensor_reads_clear_is_the_blocks() -> None:
    """The far sensor's `occupied` stood before the head came in, so the
    entry report stops the train at once. Once that sensor's `clear` has
    stood for the clear hold the train starts from standstill in `b`, whose
    far signal shows `stop`: it is held to the 30 km/h of `b`, its stopping
    speed, not to its maximum speed. It rises at 1 km/h a step, the first a
    half step, and at 30 km/h, about 78 mm in, slows at one rate to creep
    speed at the creep point, 920 mm in: about 0.83 km/h per second, 0.083
    km/h a step after the first, which is half."""
    rig = at_maximum()
    rig.shows(b="stop")
    rig.reads("b.B")
    rig.runs(0.4)
    assert rig.kmh() == []
    rig.reads("b.B", "clear")
    rig.reads("b.A")
    assert rig.kmh() == [0.0]

    rig.runs(5.0)

    written = rig.kmh()
    top = written.index(30.0)
    assert written[: top + 1] == [0.5 + n for n in range(30)] + [30.0]
    assert written[top + 1 :] == near([29.9585 - 0.083 * n for n in range(9)])


def test_a_move_back_out_is_held_to_the_blocks_limit_until_its_exit_sensor() -> None:
    """Arrived at `b.B`, the train is sent back into `a`, out by `b.A`,
    which reads `clear`: its front is short of that sensor, whose signal
    reads `stop`, so it backs at the stopping speed of `b`. From that
    sensor's report it backs at its maximum speed."""
    rig = in_b("stop", b={"stopping_speed": 25})
    rig.reads("b.A", "clear")
    rig.reads("b.B")
    rig.runs(2.0)
    assert rig.kmh()[-1] == 0.0

    faces(rig.bus, **{TRAIN: "b.A-to-B"})
    align(rig.bus, "ab", "t")
    move(rig.bus, TRAIN, "ab", "t", "a", last=True)
    rig.runs(4.0)
    assert rig.kmh()[-1] == -25.0

    rig.reads("b.A")
    rig.runs(8.0)
    assert rig.kmh()[-1] == -80.0


# -- at a change of the far signal ---------------------------------------------


def test_the_far_signal_leaving_stop_sends_it_to_the_passing_speed() -> None:
    """From the speed it has, 49.280 km/h 4 s into its slowing toward
    creep speed: up at its rate, 10 × 40 ÷ `v` km/h per second above its
    full-power speed of 40, from the next step, which comes when it was
    due."""
    rig = at_maximum(b={"passing_speed": 60, "stopping_speed": 25})
    rig.reads("b.A")
    rig.runs(4.0)
    assert rig.kmh()[-1:] == near([49.27975])

    rig.shows(b="clear")
    rig.runs(0.2)
    assert rig.kmh() == near([50.0915, 50.88997])

    rig.runs(5.0)
    assert rig.kmh()[-1] == 60.0


def test_the_far_signal_going_to_stop_slows_it_at_one_rate_from_where_it_is() -> None:
    """The count puts the front about 440 mm past `b.A`: 162 mm slowing
    from 80 to 60 km/h, then 2.67 s at 60. That is 480 mm short of the creep
    point, 920 mm in, so the train slows at (104.167² − 17.361²) ÷ (2 × 480)
    = 10.98 mm/s², 6.33 km/h per second: 0.316 km/h in the turn of the
    frame, which is half a step, then 0.633 km/h a step."""
    rig = in_b("clear", b={"passing_speed": 60, "stopping_speed": 25})

    rig.shows(b="stop")
    assert rig.kmh() == pytest.approx([59.684], abs=0.01)

    rig.runs(3.0)
    written = rig.kmh()
    assert [before - after for before, after in pairwise(written)] == pytest.approx(
        [0.633] * (len(written) - 1), abs=0.01
    )


def test_a_train_that_came_in_slowly_slows_at_one_rate_from_where_it_is_at_stop() -> (
    None
):
    """It came into `b` at 9.5 km/h with `b.B` showing `clear` and ran up
    to the 60 of `b`. The far signal going to `stop` slows it from 60 at one
    rate: half a step in the turn of the frame, then the same each step. It
    is not first brought down to the 30 km/h stopping speed (#1919)."""
    rig = Rig(b={"passing_speed": 60})
    rig.shows(b="clear")
    rig.reads("a.B")
    rig.moves("b")
    rig.runs(0.9)
    rig.reads("b.A")
    rig.runs(6.0)
    assert rig.kmh()[-1] == 60.0

    rig.shows(b="stop")
    rig.runs(3.0)

    written = rig.kmh()
    falling = [before - after for before, after in pairwise([60.0, *written])]
    assert falling[1] < 1.5
    assert falling[0] == pytest.approx(falling[1] / 2, abs=0.001)
    assert falling[1:] == pytest.approx([falling[1]] * (len(falling) - 1), abs=0.001)
    assert written[-1] > 30.0


def test_a_far_signal_that_clears_while_it_slows_takes_it_on_from_the_speed_it_has() -> (
    None
):
    """A second after the entry report the train has slowed to 64.25 km/h on
    its way to the stopping speed. It goes on down to the passing speed of
    60 and no further."""
    rig = at_maximum(b={"passing_speed": 60, "stopping_speed": 25})
    rig.reads("b.A")
    rig.runs(1.0)
    assert rig.kmh()[-1] == 64.25

    rig.shows(b="clear")
    rig.runs(1.0)

    assert rig.kmh() == [62.75, 61.25, 60.0]


def test_a_change_of_aspect_writes_nothing_to_a_train_that_stands() -> None:
    """Stopped at `b.B` with no further move: a move starts it, and an
    aspect does not."""
    rig = in_b("stop")
    rig.reads("b.B")
    rig.runs(2.0)
    assert rig.kmh()[-1] == 0.0

    rig.shows(b="clear")
    rig.runs(1.0)

    assert rig.kmh() == []


# -- what is no longer read ----------------------------------------------------


def started(**stated: float) -> list[float]:
    """What the first 3 s of a start out of `a` write, for a move that
    states `stated` beside its five fields."""
    rig = Rig()
    align(rig.bus, "ab", "t")
    rig.bus.publish(
        MOVE,
        {
            "train": TRAIN,
            "connection": "ab",
            "transit": "t",
            "into": "b",
            "last": True,
            **stated,
        },
    )
    rig.bus.drain()
    rig.runs(3.0)
    return rig.kmh()


def test_a_moves_speed_is_not_read() -> None:
    """`a.B` reads `stop`, so each start goes to the 30 km/h a block has
    where it gives no stopping speed."""
    with_none = started()

    assert with_none[-1] == 30.0
    assert started(speed=5) == with_none
    assert started(speed=250) == with_none


# -- a train a throttle holds --------------------------------------------------


def test_a_held_train_is_written_nothing_at_a_sensor_or_a_change_of_aspect() -> None:
    """The person's 50 km/h stands at the entry sensor's report, at each
    change of the far signal, and at the far sensor's report with a further
    move."""
    rig = Rig(b={"passing_speed": 40, "stopping_speed": 25})
    takes(rig.bus, TRAIN)
    rig.moves("b")
    turns(rig.bus, TRAIN, 50)
    rig.runs(6.0)
    assert rig.kmh()[-1] == 50.0

    rig.reads("a.B")
    rig.reads("b.A")
    rig.shows(b="clear")
    rig.shows(b="stop")
    rig.moves("c")
    rig.reads("b.B")
    rig.runs(1.0)

    assert rig.kmh() == []


# -- a release -----------------------------------------------------------------


def held_in_b(lever: float) -> Rig:
    """A throttle holding `express` on its move into `b`, the lever at
    `lever` km/h and the front in `b`, where the limit is 40: the passing
    speed, the far signal showing `clear`. The steps are taken out."""
    rig = Rig(b={"passing_speed": 40})
    rig.shows(a="clear", b="clear")
    takes(rig.bus, TRAIN)
    rig.moves("b")
    turns(rig.bus, TRAIN, lever)
    rig.runs(8.0)
    rig.reads("a.B")
    rig.reads("b.A")
    assert rig.kmh()[-1:] == [lever]
    return rig


def test_released_below_its_limit_it_keeps_the_persons_speed() -> None:
    rig = held_in_b(20)

    gives(rig.bus, TRAIN)
    rig.runs(2.0)

    assert rig.kmh() == []


def test_released_above_its_limit_it_falls_to_the_limit() -> None:
    rig = held_in_b(60)

    gives(rig.bus, TRAIN)
    assert rig.kmh() == [59.25]

    rig.runs(2.0)
    assert rig.kmh()[-1] == 40.0


def test_released_standing_it_is_given_its_limit() -> None:
    rig = Rig(b={"passing_speed": 40})
    rig.shows(a="clear", b="clear")
    takes(rig.bus, TRAIN)
    rig.moves("b")
    rig.reads("a.B")
    rig.reads("b.A")
    assert rig.kmh() == []

    gives(rig.bus, TRAIN)
    assert rig.kmh() == [0.5]

    rig.runs(5.0)
    assert rig.kmh()[-1] == 40.0


def test_a_frame_that_leaves_its_limit_as_it_was_does_not_raise_a_released_train() -> (
    None
):
    """Released at 20 km/h under a limit of 40. `state/aspects` says another
    signal changed, and `b.B` shows `clear` as before."""
    rig = held_in_b(20)
    gives(rig.bus, TRAIN)

    rig.shows(b="clear", c="clear")
    rig.runs(1.0)

    assert rig.kmh() == []


def test_a_released_train_is_asked_its_limit_at_the_next_sensor_it_reaches() -> None:
    """Released at 20 km/h between `a.B` and `b.A`, below the limit there,
    the 40 of `b`, it keeps the 20. The entry sensor of `b` asks the 40."""
    rig = Rig(b={"passing_speed": 40})
    rig.shows(a="clear", b="clear")
    takes(rig.bus, TRAIN)
    rig.moves("b")
    turns(rig.bus, TRAIN, 20)
    rig.runs(3.0)
    rig.reads("a.B")
    gives(rig.bus, TRAIN)
    rig.runs(1.0)
    assert rig.kmh()[-1] == 20.0

    rig.reads("b.A")
    rig.runs(3.0)

    assert rig.kmh()[-1] == 40.0
