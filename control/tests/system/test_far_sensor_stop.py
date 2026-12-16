"""A train with no further grant stops at its block's far sensor, with every app
that has a say in it on one bus (#1169).

`layout`, the scheduler and the dispatcher on a line of four blocks,
in `automatic`, with `tc49.lib.invariants` held throughout. The sensors are told
what the steel would make them read. What this measures is the case that was
stranded when the first sensor stopped the train: with its tail still on the
last exit sensor as its head reached the next block's entry, the train stopped
and its move never ended.

The far sensor's first `occupied` report writes nothing to a train `layout`
drives. The arrival is when that reading has stood for the confirm time, and
writes the train `0.0`. A train whose head comes in with its far sensor
reading `occupied` is stopped at once, and a `clear` that stands for the
clear hold gives it its speed back (rails49/.github#88, #1687). A train a
throttle holds is stopped at the far sensor's first report.

A speed is reached under momentum, in steps (`test_momentum.py`,
rails49/.github#90): a test here lets the steps pass (`steps`) and reads the
speed reached.

The train's maximum speed is 30 km/h unless a test gives another, and no
block gives a passing or stopping speed unless a test gives one, so the
train runs at 30 km/h wherever its front is (#1659).
"""

from dataclasses import replace

from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import AUTOMATIC

from tc49.bench.runner import DEFAULT_K, NONCE
from tc49.dispatcher import Dispatcher, Incremental
from tc49.layout import LayoutInterface
from tc49.lib.layout import Layout
from tc49.lib.roster import FORWARD, Colour, Coupled, Roster, Train
from tc49.scheduler import Scheduler
from tests.invariants import checked
from tests.layout.railroad import (
    BENCH_MAX_KMH,
    MOVING,
    POWER_WANTED,
    alive,
    arrives,
    commanded,
    energised,
    gives,
    heard,
    levels,
    loco,
    reads,
    runs,
    settle,
    speeds,
    switches,
    takes,
    turns,
)

BLOCKS = ("a", "b", "c", "d")
TRAIN = "freight"
REQUEST_COMPLETED = "tc49/dispatch/request_completed"
MOVE_GRANTED = "tc49/dispatch/move_granted"


Fields = dict[str, dict[str, float]]
MAXIMUM_KMH = 30.0
"""The train's maximum speed unless a test gives another, in scale km/h."""


def line(fields: Fields | None = None) -> Layout:
    """The line, every block 1000 mm long, each block with the passing speed
    and stopping speed `fields` gives it."""
    given = fields or {}
    return Layout.from_document(
        {
            "layout": "line",
            "blocks": {
                block: {"length": 1000, **given.get(block, {})} for block in BLOCKS
            },
            "connections": {
                "ab": {"transits": {"t": ["a.B", "b.A"]}},
                "bc": {"transits": {"t": ["b.B", "c.A"]}},
                "cd": {"transits": {"t": ["c.B", "d.A"]}},
            },
        }
    )


class Railroad:
    """Every app on one bus, `freight` standing in `a` nose to `a.B`, with its
    whole length at that end and the railroad live and in `automatic`. Its
    one locomotive is coupled `orientation`, `forward` unless given, and has
    maximum speed `maximum`. The blocks have the speeds `fields` gives."""

    def __init__(
        self,
        orientation: str = FORWARD,
        fields: Fields | None = None,
        maximum: float = MAXIMUM_KMH,
    ) -> None:
        layout = line(fields)
        engine = Coupled(replace(loco("3"), max_speed=maximum), orientation)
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
        self.settle()
        self.granted = heard(self.bus, MOVE_GRANTED)
        self.completed = heard(self.bus, REQUEST_COMPLETED)
        self.written: list[tuple[str, Payload]] = commanded(self.bus)
        self.bus.drain()
        self.written.clear()

    def settle(self) -> None:
        settle(self.bus, self.app, self.clock)

    def read(self, end: str, level: str = "occupied") -> None:
        reads(self.bus, end, level)
        self.settle()

    def arrives(self) -> None:
        """Time passing until a far sensor's `occupied` has stood (`arrives`)."""
        arrives(self.bus, self.app, self.clock)

    def requests(self, dest: str) -> None:
        self.bus.publish(
            "tc49/schedule/request_wanted", {"train": TRAIN, "dest": [dest]}
        )
        self.bus.drain()

    def stops(self) -> int:
        """How many times the train has been written `0.0`."""
        return sum(speed == 0.0 for _addr, speed in speeds(self.written))

    def moving(self) -> bool:
        return bool(self.bus.last_values[MOVING]["moving"])


def test_a_train_with_its_tail_on_the_exit_sensor_runs_on_to_its_far_sensor() -> None:
    railroad = Railroad()
    railroad.requests("b.A")
    assert railroad.written, "the train was given no speed"
    assert railroad.stops() == 0

    # The head reaches the next block's entry with the tail on the last exit
    # sensor: both blocks read occupied, and the train runs on.
    railroad.read("b.A")
    assert railroad.stops() == 0
    assert railroad.completed == []

    # The tail clears, and the tail clears the entry sensor behind it.
    railroad.read("a.B", "clear")
    assert railroad.stops() == 0
    railroad.read("b.A", "clear")
    assert railroad.stops() == 0

    # The far sensor stops it, standing at its signal.
    railroad.read("b.B")
    railroad.arrives()
    assert speeds(railroad.written)[-1] == ("3", 0.0)
    assert railroad.stops() == 1
    assert len(railroad.completed) == 1
    assert railroad.moving() is False


def test_a_train_with_its_next_move_granted_before_the_far_sensor_runs_through() -> (
    None
):
    railroad = Railroad()
    railroad.requests("c.A")

    railroad.read("b.A")
    railroad.read("a.B", "clear")
    # Its first move ended on those two, so its second is granted with the
    # train between the sensors of `b`.
    assert [payload["into"] for _topic, payload in railroad.granted] == ["b", "c"]
    railroad.read("b.A", "clear")
    railroad.read("b.B")
    assert railroad.stops() == 0

    railroad.read("c.A")
    assert railroad.stops() == 0
    railroad.read("b.B", "clear")
    assert railroad.stops() == 0
    railroad.read("c.A", "clear")
    assert railroad.stops() == 0

    railroad.read("c.B")
    railroad.arrives()
    assert speeds(railroad.written)[-1] == ("3", 0.0)
    assert railroad.stops() == 1
    assert len(railroad.completed) == 1
    assert railroad.moving() is False


def test_a_held_train_with_its_next_move_granted_runs_through_on_the_lever() -> None:
    """A person drives the train through `b` on the move into `c`. The far
    sensor of `b` owes no stop, and the far sensor of `c` stops the train."""
    railroad = Railroad()
    railroad.requests("c.A")
    takes(railroad.bus, TRAIN)
    turns(railroad.bus, TRAIN, 50)

    railroad.read("b.A")
    railroad.read("a.B", "clear")
    assert [payload["into"] for _topic, payload in railroad.granted] == ["b", "c"]
    railroad.read("b.A", "clear")
    railroad.read("b.B")
    assert railroad.stops() == 0

    railroad.read("c.A")
    railroad.read("b.B", "clear")
    railroad.read("c.A", "clear")
    assert railroad.stops() == 0

    railroad.read("c.B")
    railroad.arrives()
    assert speeds(railroad.written)[-1] == ("3", 0.0)
    assert railroad.stops() == 1
    assert len(railroad.completed) == 1
    assert railroad.moving() is False


# -- the far sensor's report and the arrival (rails49/.github#88, #1687) -----

GRANTED = 0.12
"""What a move on this line writes once its speed is reached: 30 km/h, the
train's maximum speed and the stopping speed of a block that gives none, so
its limit wherever its front is, over the 250 km/h assumed at full (#1659,
rails49/.github#90)."""
FIRST_STEP = 0.002
"""What the first step of a start writes, in the turn the speed is given: 0.5
km/h."""
TO_GRANTED_S = 3.0
"""How long the speed limit takes to reach from rest, at 10 km/h per
second."""
CREEP = 0.04
"""What creep speed writes: 10 km/h. A train that enters `b`, whose far
signal shows `stop`, slows to it at the creep point (#1885)."""
TO_CREEP_S = 30.0
"""How long a train that comes into `b` from rest takes to reach creep
speed: about 3 s up to its speed limit, then 24 s down to creep speed."""
STOPPED = ("3", 0.0)


def passes(railroad: Railroad, seconds: float) -> None:
    settle(railroad.bus, railroad.app, railroad.clock, after=seconds)


def steps(railroad: Railroad, seconds: float) -> None:
    """Time passing as the loop makes it pass, a tenth of a second at a time,
    while a speed is reached under momentum."""
    runs(railroad.bus, railroad.app, railroad.clock, seconds)


def running_into_b() -> Railroad:
    """The train granted into `b` and running at creep speed short of
    `b.B`, its head in the block and its tail still on the entry sensor, so
    only the far sensor ends its move. The steps up to its speed limit and
    down to creep speed are taken out of `written`, which reads the speed
    reached and what follows."""
    railroad = Railroad()
    railroad.requests("b.A")
    railroad.read("b.A")
    railroad.read("a.B", "clear")
    steps(railroad, TO_CREEP_S)
    del railroad.written[:-1]
    assert speeds(railroad.written) == [("3", CREEP)]
    assert railroad.moving() is True
    return railroad


def standing_in_b(fields: Fields | None = None) -> Railroad:
    """The train granted into `b` and running at its speed limit, and `b.B`
    reading `occupied` before its head comes in. That reading stands, and the
    entry report stops the train: it stands until `b.B` reads `clear` and
    that has stood (#1492). The steps up to the speed limit are taken out of
    `written`."""
    railroad = Railroad(fields=fields)
    railroad.requests("b.A")
    steps(railroad, TO_GRANTED_S)
    del railroad.written[:-1]
    railroad.read("b.B")
    assert railroad.completed == []
    reads(railroad.bus, "b.A", "occupied")
    assert speeds(railroad.written)[-1] == STOPPED
    del railroad.written[:]
    return railroad


def test_the_far_sensors_first_occupied_report_writes_nothing() -> None:
    railroad = running_into_b()

    reads(railroad.bus, "b.B", "occupied")

    assert speeds(railroad.written) == [("3", CREEP)]
    assert railroad.completed == []
    assert railroad.moving() is True


def test_the_move_ends_and_the_train_stops_at_the_confirm_time() -> None:
    railroad = running_into_b()
    settled = levels(railroad.bus)

    reads(railroad.bus, "b.B", "occupied")
    passes(railroad, 0.25)
    assert railroad.completed == []
    assert railroad.moving() is True
    assert settled == []
    assert railroad.stops() == 0

    passes(railroad, 0.05)
    assert settled == [("b.B", "occupied")]
    assert len(railroad.completed) == 1
    assert railroad.moving() is False
    assert speeds(railroad.written) == [("3", CREEP), STOPPED]

    steps(railroad, 1.0)
    assert speeds(railroad.written) == [("3", CREEP), STOPPED]


def test_a_clear_before_the_confirm_time_leaves_the_train_running() -> None:
    railroad = running_into_b()
    reads(railroad.bus, "b.B", "occupied")
    steps(railroad, 0.2)

    reads(railroad.bus, "b.B", "clear")
    steps(railroad, 1.5)

    assert speeds(railroad.written) == [("3", CREEP)]
    assert railroad.completed == []
    assert railroad.moving() is True


def test_an_occupied_report_inside_the_clear_hold_starts_both_counts_again() -> None:
    railroad = running_into_b()
    reads(railroad.bus, "b.B", "occupied")
    passes(railroad, 0.2)
    reads(railroad.bus, "b.B", "clear")
    passes(railroad, 0.9)

    # The clear hold starts again: 0.9 s of the first `clear` count for nothing.
    reads(railroad.bus, "b.B", "occupied")
    passes(railroad, 0.2)
    reads(railroad.bus, "b.B", "clear")
    passes(railroad, 0.95)
    assert speeds(railroad.written) == [("3", CREEP)]
    assert railroad.completed == []

    # And so does the confirm time: 0.2 s of the first `occupied` count and
    # 0.25 s of the third do not add up to an arrival.
    reads(railroad.bus, "b.B", "occupied")
    passes(railroad, 0.25)
    assert railroad.completed == []
    assert speeds(railroad.written) == [("3", CREEP)]
    passes(railroad, 0.05)
    assert len(railroad.completed) == 1
    assert speeds(railroad.written) == [("3", CREEP), STOPPED]


def test_unknown_after_the_first_report_does_not_change_the_count() -> None:
    railroad = running_into_b()
    reads(railroad.bus, "b.B", "occupied")
    steps(railroad, 0.1)

    reads(railroad.bus, "b.B", "unknown", "a test")
    passes(railroad, 0.15)
    assert speeds(railroad.written) == [("3", CREEP)]
    assert railroad.completed == []

    # The count ran on from the first report: 0.3 s after it, not after the
    # `unknown`.
    passes(railroad, 0.05)
    assert len(railroad.completed) == 1
    steps(railroad, 1.0)
    assert speeds(railroad.written) == [("3", CREEP), STOPPED]


def test_a_clear_that_stands_for_the_clear_hold_gives_the_speed_back() -> None:
    railroad = standing_in_b()

    # The first `clear` report gives nothing, and neither does most of the
    # clear hold.
    reads(railroad.bus, "b.B", "clear")
    passes(railroad, 0.95)
    assert speeds(railroad.written) == []

    passes(railroad, 0.05)
    assert speeds(railroad.written) == [("3", FIRST_STEP)]
    steps(railroad, TO_GRANTED_S)
    assert speeds(railroad.written)[-1] == ("3", GRANTED)


def test_unknown_inside_the_clear_hold_does_not_start_it_again() -> None:
    railroad = standing_in_b()
    reads(railroad.bus, "b.B", "clear")
    passes(railroad, 0.6)

    reads(railroad.bus, "b.B", "unknown", "a test")
    passes(railroad, 0.35)
    assert speeds(railroad.written) == []

    passes(railroad, 0.1)
    assert speeds(railroad.written) == [("3", FIRST_STEP)]
    steps(railroad, TO_GRANTED_S)
    assert speeds(railroad.written)[-1] == ("3", GRANTED)


def test_the_speed_given_back_is_the_blocks_where_the_head_is_in() -> None:
    """The entry sensor has reported, so the front is in `b`, short of
    `b.B`, whose signal shows `stop`: the train is given back the 20 km/h
    stopping speed of `b`, not its maximum speed. Running steady at it, it
    slows toward creep speed (#1885)."""
    railroad = standing_in_b(fields={"b": {"stopping_speed": 20}})

    reads(railroad.bus, "b.B", "clear")
    railroad.settle()
    steps(railroad, TO_GRANTED_S)

    given_back = speeds(railroad.written)
    assert max(given_back) == ("3", 0.08)
    assert CREEP < given_back[-1][1] < 0.08


def test_the_speed_given_back_is_the_maximum_where_the_head_is_not_known_in() -> None:
    """No report from the entry sensor, so the front counts as past `a.B`,
    which read `occupied` when the move was acted on, and short of `b.A`:
    no block's limit holds, and the train is given back its maximum speed,
    not the 20 km/h of `b`. A throttle holds it at the far sensor's first
    report, which stops it at once, and lets it go: the entry sensor is
    unknown, so that report counts (#1492), and the train stands for it."""
    railroad = Railroad(fields={"b": {"stopping_speed": 20}})
    railroad.requests("b.A")
    takes(railroad.bus, TRAIN)
    turns(railroad.bus, TRAIN, MAXIMUM_KMH)
    gives(railroad.bus, TRAIN)
    steps(railroad, 5.0)
    assert speeds(railroad.written)[-1] == ("3", GRANTED)
    reads(railroad.bus, "b.A", "unknown", "a test")
    railroad.settle()
    takes(railroad.bus, TRAIN)
    alive(railroad.bus)
    reads(railroad.bus, "b.B", "occupied")
    assert speeds(railroad.written)[-1] == STOPPED
    passes(railroad, 0.2)
    gives(railroad.bus, TRAIN)

    reads(railroad.bus, "b.B", "clear")
    railroad.settle()
    steps(railroad, TO_GRANTED_S)

    assert speeds(railroad.written)[-1] == ("3", GRANTED)
    assert railroad.stops() == 1


def test_a_far_occupied_just_before_the_head_comes_in_stops_it_and_the_move_ends_later() -> (
    None
):
    """A hand over `b.B` just before the train enters: `b.B` reports, `b.A`
    0.1 s later, and `b.B`'s `occupied` stands first. That is no arrival for
    either app, so the train is stopped in that turn and stands. The clear
    hold gives it its speed back, and the move completes when the train's
    own `occupied` at `b.B` stands. The entry report starts the slowing
    toward creep speed (#1885)."""
    railroad = Railroad()
    railroad.requests("b.A")
    steps(railroad, TO_GRANTED_S)
    del railroad.written[:-1]

    reads(railroad.bus, "b.B", "occupied")
    passes(railroad, 0.1)
    reads(railroad.bus, "b.A", "occupied")
    slowing = speeds(railroad.written)
    assert slowing[0] == ("3", GRANTED)
    assert all(CREEP < speed < GRANTED for _addr, speed in slowing[1:])
    passes(railroad, 0.2)
    assert speeds(railroad.written)[-1] == STOPPED
    assert railroad.stops() == 1
    assert railroad.completed == []
    assert railroad.moving() is True

    stood = len(railroad.written)
    reads(railroad.bus, "b.B", "clear")
    railroad.settle()
    railroad.read("a.B", "clear")
    steps(railroad, TO_GRANTED_S)
    assert speeds(railroad.written)[stood] == ("3", FIRST_STEP)
    assert max(speeds(railroad.written)[stood:]) == ("3", GRANTED)
    assert railroad.completed == []

    railroad.read("b.B")
    assert len(railroad.completed) == 1
    assert railroad.moving() is False
    assert speeds(railroad.written)[-1] == STOPPED


def test_an_occupied_that_did_not_stand_publishes_no_row_and_ends_no_move() -> None:
    railroad = running_into_b()
    settled = levels(railroad.bus)

    reads(railroad.bus, "b.B", "occupied")
    passes(railroad, 0.25)
    reads(railroad.bus, "b.B", "clear")
    railroad.settle()
    steps(railroad, TO_GRANTED_S)

    assert settled == []
    assert railroad.completed == []
    assert railroad.moving() is True
    assert speeds(railroad.written) == [("3", CREEP)]

    # The move is still outstanding: the far sensor ends it later.
    railroad.read("b.B")
    assert settled == [("b.B", "occupied")]
    assert len(railroad.completed) == 1
    assert railroad.moving() is False
    railroad.arrives()
    assert speeds(railroad.written) == [("3", CREEP), STOPPED]


def test_a_standing_train_stands_through_a_take_and_a_release() -> None:
    """Released by a throttle, it is this app's again and still stands."""
    railroad = standing_in_b()

    takes(railroad.bus, TRAIN)
    gives(railroad.bus, TRAIN)
    assert speeds(railroad.written) == []

    reads(railroad.bus, "b.B", "clear")
    railroad.settle()
    assert speeds(railroad.written) == [("3", FIRST_STEP)]
    steps(railroad, TO_GRANTED_S)
    assert speeds(railroad.written)[-1] == ("3", GRANTED)


def driven_to(railroad: Railroad, kmh: float = 50) -> int:
    """The person's lever at `kmh`, and the train run up to it, the throttle
    saying it is there on the way. How many speeds were written by then, the
    last of them that speed."""
    alive(railroad.bus)
    turns(railroad.bus, TRAIN, kmh)
    steps(railroad, 4.0)
    alive(railroad.bus)
    steps(railroad, 1.0)
    alive(railroad.bus)
    assert speeds(railroad.written)[-1] == ("3", kmh / 250)
    return len(railroad.written)


def test_a_train_a_throttle_holds_is_stopped_on_the_first_report_and_waits_for_0() -> (
    None
):
    """A person drives the train into `b` at 50 km/h. The far sensor's first
    `occupied` report writes it `0.0` at once, and it stands until the lever
    is back at `0`. That reading does not stand, and nothing is given back:
    the person drives on. The next one stands, and the move ends at the
    confirm time."""
    railroad = Railroad(maximum=BENCH_MAX_KMH)
    railroad.requests("b.A")
    takes(railroad.bus, TRAIN)
    ran = driven_to(railroad)
    railroad.read("b.A")
    railroad.read("a.B", "clear")
    assert len(railroad.written) == ran

    reads(railroad.bus, "b.B", "occupied")
    assert speeds(railroad.written)[ran:] == [STOPPED]
    turns(railroad.bus, TRAIN, 50)
    passes(railroad, 0.2)
    reads(railroad.bus, "b.B", "clear")
    steps(railroad, 1.0)
    alive(railroad.bus)
    assert speeds(railroad.written)[ran:] == [STOPPED, STOPPED]
    turns(railroad.bus, TRAIN, 50)
    assert speeds(railroad.written)[-1] == STOPPED
    assert railroad.stops() == 3
    assert railroad.completed == []
    assert railroad.moving() is True

    # The `0` finds the train standing and writes nothing.
    turns(railroad.bus, TRAIN, 0.0)
    assert railroad.stops() == 3
    ran = driven_to(railroad)
    reads(railroad.bus, "b.B", "occupied")
    assert speeds(railroad.written)[ran:] == [STOPPED]

    passes(railroad, 0.3)
    assert len(railroad.completed) == 1
    assert railroad.moving() is False
    steps(railroad, 1.1)
    assert railroad.stops() == 4


def test_a_held_train_the_person_drove_on_is_stopped_once_at_its_far_sensor() -> None:
    """The person drives into `b` at 10 km/h, is stopped at the far sensor's
    first report, and returns the lever to `0` and drives on inside the
    confirm time. A repeat `occupied` report in the same count stops
    nothing, and neither does the arrival: the one stop was the first
    report's, and the train waits for no further `0`."""
    railroad = Railroad(maximum=BENCH_MAX_KMH)
    railroad.requests("b.A")
    takes(railroad.bus, TRAIN)
    ran = driven_to(railroad, 10)
    railroad.read("b.A")
    railroad.read("a.B", "clear")

    # The stop, a `0` that finds the train standing and writes nothing, and
    # the first step of the speed the person drives on at.
    reads(railroad.bus, "b.B", "occupied")
    steps(railroad, 0.2)
    turns(railroad.bus, TRAIN, 0.0)
    turns(railroad.bus, TRAIN, 50)
    assert speeds(railroad.written)[ran:] == [STOPPED, ("3", FIRST_STEP)]

    reads(railroad.bus, "b.B", "occupied")
    turns(railroad.bus, TRAIN, 62.5)
    assert railroad.stops() == 1

    passes(railroad, 0.2)
    assert len(railroad.completed) == 1
    assert railroad.moving() is False
    alive(railroad.bus)
    steps(railroad, 4.0)
    alive(railroad.bus)
    steps(railroad, 2.5)
    assert speeds(railroad.written)[-1] == ("3", 0.25)
    alive(railroad.bus)
    turns(railroad.bus, TRAIN, 50)
    steps(railroad, 2.5)
    assert speeds(railroad.written)[-1] == ("3", 0.2)
    assert railroad.stops() == 1


def sent_back(railroad: Railroad) -> None:
    """The train turned and asked back into `a`, out by the end it came in
    at."""
    railroad.bus.publish("tc49/schedule/reversal_wanted", {"train": TRAIN})
    railroad.bus.drain()
    railroad.requests("a.B")


def test_a_move_back_out_granted_while_the_train_stands_is_acted_on_at_once() -> None:
    railroad = running_into_b()
    railroad.read("b.A", "clear")
    assert len(railroad.completed) == 1
    reads(railroad.bus, "b.B", "occupied")
    railroad.arrives()
    assert speeds(railroad.written) == [("3", CREEP), STOPPED]

    sent_back(railroad)

    # The scheduler turned its facing and its leading end, so the way back is
    # nose-first led by the rear: the reverse speed (#1515).
    assert railroad.app.position[TRAIN] == "a"
    assert speeds(railroad.written) == [("3", CREEP), STOPPED, ("3", -FIRST_STEP)]
    # The far sensor it stood for stops nothing more.
    passes(railroad, 0.3)
    steps(railroad, TO_GRANTED_S)
    assert speeds(railroad.written)[-1] == ("3", -GRANTED)
    assert railroad.stops() == 1


def test_a_released_train_sent_on_towards_a_far_sensor_already_reporting_runs_on() -> (
    None
):
    """A person drove the train into `b` at its limit, 30 km/h, and let it
    go running, so it keeps that speed. Its next move is acted on while
    `c.B`, the far sensor of that move, has an `occupied` count running: the
    train runs on, and that count standing ends nothing, its head not being
    in `c`. The entry report starts its slowing toward creep speed, `b.B`
    showing `stop` (#1885)."""
    railroad = Railroad()
    railroad.requests("c.A")
    takes(railroad.bus, TRAIN)
    turns(railroad.bus, TRAIN, MAXIMUM_KMH)
    gives(railroad.bus, TRAIN)
    steps(railroad, 5.0)
    assert speeds(railroad.written)[-1] == ("3", GRANTED)
    ran = len(railroad.written)

    # Its head in `b` is what grants the move into `c`.
    reads(railroad.bus, "b.A", "occupied")
    passes(railroad, 0.2)
    reads(railroad.bus, "c.B", "occupied")
    assert [payload["into"] for _topic, payload in railroad.granted] == ["b"]
    passes(railroad, 0.1)
    assert [payload["into"] for _topic, payload in railroad.granted] == ["b", "c"]
    steps(railroad, 1.1)

    assert all(
        CREEP < speed < GRANTED for _addr, speed in speeds(railroad.written)[ran:]
    )
    assert railroad.stops() == 0


def test_a_move_back_out_held_before_the_train_stood_waits_for_the_arrival() -> None:
    """It was received while the train ran, so it is held for the arrival.
    The far sensor's first `occupied` does not stand, and the train runs on
    with the move held. The next stands: the arrival writes `0.0` and the held
    move goes in that turn."""
    railroad = Railroad(
        fields={"b": {"stopping_speed": 60, "length": 3000}}, maximum=60
    )
    railroad.requests("b.A")
    railroad.read("b.A")
    railroad.read("a.B", "clear")
    steps(railroad, 6.0)
    railroad.read("b.A", "clear")
    sent_back(railroad)
    assert railroad.app.position[TRAIN] == "b"

    reads(railroad.bus, "b.B", "occupied")
    steps(railroad, 0.2)
    reads(railroad.bus, "b.B", "clear")
    steps(railroad, 1.2)
    assert railroad.app.position[TRAIN] == "b"
    assert CREEP < speeds(railroad.written)[-1][1] < 0.24
    assert railroad.stops() == 0

    # The way back is led by the rear: the reverse speed (#1515).
    reads(railroad.bus, "b.B", "occupied")
    steps(railroad, 0.2)
    assert railroad.app.position[TRAIN] == "b"
    railroad.arrives()
    assert railroad.app.position[TRAIN] == "a"
    said = speeds(railroad.written)
    stood = said.index(STOPPED)
    assert said[stood : stood + 2] == [STOPPED, ("3", -FIRST_STEP)]
    steps(railroad, 6.0)
    assert speeds(railroad.written)[-1] == ("3", -0.24)


def test_a_train_taken_as_the_far_count_runs_is_driven_by_its_lever() -> None:
    """The far sensor's first report came while this app drove the train,
    so it wrote nothing, and a throttle takes it as the count runs. Its lever
    drives it; the arrival stops it, and it waits for the lever's `0`."""
    railroad = running_into_b()
    reads(railroad.bus, "b.B", "occupied")
    takes(railroad.bus, TRAIN)
    alive(railroad.bus)

    turns(railroad.bus, TRAIN, 20)
    steps(railroad, 0.1)
    assert speeds(railroad.written)[-1][1] < GRANTED
    assert railroad.stops() == 0

    railroad.arrives()
    assert len(railroad.completed) == 1
    assert speeds(railroad.written)[-1] == STOPPED
    turns(railroad.bus, TRAIN, 20)
    assert speeds(railroad.written)[-1] == STOPPED
    assert railroad.stops() == 2

    turns(railroad.bus, TRAIN, 0)
    turns(railroad.bus, TRAIN, 20)
    assert speeds(railroad.written)[-1] == ("3", FIRST_STEP)


def test_a_train_taken_and_released_as_the_far_count_runs_stops_at_the_arrival() -> (
    None
):
    """Released in `automatic` with its move outstanding, the train is written
    nothing and runs on; the arrival stops it (ADR-0081)."""
    railroad = running_into_b()
    reads(railroad.bus, "b.B", "occupied")
    takes(railroad.bus, TRAIN)
    alive(railroad.bus)
    steps(railroad, 0.1)

    gives(railroad.bus, TRAIN)
    assert speeds(railroad.written) == [("3", CREEP)]

    railroad.arrives()
    assert speeds(railroad.written) == [("3", CREEP), STOPPED]
    assert len(railroad.completed) == 1


def test_a_move_back_out_granted_as_the_far_count_runs_waits_for_the_arrival() -> None:
    """Granted before the arrival: the arrival puts it back through the
    rules, in the turn that writes `0.0`."""
    railroad = running_into_b()
    railroad.read("b.A", "clear")
    assert len(railroad.completed) == 1
    reads(railroad.bus, "b.B", "occupied")

    sent_back(railroad)
    assert [payload["into"] for _topic, payload in railroad.granted] == ["b", "a"]
    steps(railroad, 0.2)
    assert railroad.app.position[TRAIN] == "b"
    assert speeds(railroad.written) == [("3", CREEP)]

    # The `0.0` and, in the same turn, the first step of the way back, which
    # is nose-first led by the rear since the scheduler turned the train's
    # facing and its leading end (#1515).
    railroad.arrives()
    assert railroad.app.position[TRAIN] == "a"
    assert speeds(railroad.written)[1:3] == [STOPPED, ("3", -FIRST_STEP)]
    steps(railroad, TO_GRANTED_S)
    assert speeds(railroad.written)[-1] == ("3", -GRANTED)
    assert railroad.stops() == 1


def test_a_move_onward_granted_as_the_far_count_runs_is_acted_on_at_once() -> None:
    """Out through the end the train runs to: it speeds up from creep speed
    toward its limit, and the far sensor of `b` stops nothing."""
    railroad = running_into_b()
    railroad.read("b.A", "clear")
    reads(railroad.bus, "b.B", "occupied")
    steps(railroad, 0.2)

    railroad.requests("c.A")
    assert railroad.app.position[TRAIN] == "c"
    steps(railroad, 2.0)

    onward = [speed for _addr, speed in speeds(railroad.written)]
    assert onward[0] == CREEP
    assert onward == sorted(onward)
    assert onward[-1] > CREEP
    assert railroad.stops() == 0


def test_a_train_stops_the_same_at_either_end_of_a_block() -> None:
    """Into `b` by `b.A` the train stops at `b.B`'s arrival. Back into `a`
    by `a.B` it stops at `a.A`'s."""
    railroad = running_into_b()
    railroad.read("b.A", "clear")
    reads(railroad.bus, "b.B", "occupied")
    railroad.arrives()
    assert speeds(railroad.written) == [("3", CREEP), STOPPED]

    sent_back(railroad)
    assert railroad.app.position[TRAIN] == "a"
    steps(railroad, TO_GRANTED_S)
    assert speeds(railroad.written)[-1] == ("3", -GRANTED)
    ran = len(railroad.written)
    reads(railroad.bus, "a.B", "occupied")
    # The entry report starts the slowing toward creep speed (#1885).
    assert all(
        -GRANTED < speed < 0.0 for _addr, speed in speeds(railroad.written)[ran:]
    )

    reads(railroad.bus, "a.A", "occupied")
    assert railroad.stops() == 1
    railroad.arrives()

    assert speeds(railroad.written)[-1] == STOPPED
    assert railroad.stops() == 2
