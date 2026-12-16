"""A train with no further grant stops at its block's far sensor (#1169).

Run on a line of four blocks, `w`, `x`, `y` and `z`, each entered at `.A` and
left at `.B`, so a further move has somewhere to go: a train crossing into `x`
comes in at `x.A`, the entry sensor, and stops at `x.B`, the far sensor.

Every block gives a passing speed of 60 km/h and, unless a test is about a far
signal at `stop`, every far end shows `clear`: a train runs at 60 km/h short
of each far sensor, and the only other speeds written are the stops. Past a
far sensor with a further move the limit is the 60 km/h of the next block
(#1659, #1884).
"""

import logging

import pytest
from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import AUTOMATIC, MANUAL

from tc49.layout import LayoutInterface
from tc49.lib.invariants import Record, View, adr_0084_sign_changes_through_zero
from tc49.lib.layout import Layout
from tc49.lib.roster import Roster
from tests.layout.railroad import (
    ARRIVAL_S,
    ASPECTS,
    PLACED,
    POWER_WANTED,
    REMOVED,
    SETTINGS_WANTED,
    UNKNOWN_SENSORS,
    align,
    alive,
    arrives,
    commanded,
    drains,
    energised,
    faces,
    gives,
    heard,
    levels,
    lies,
    move,
    reads,
    runs,
    settle,
    speeds,
    stand,
    stock,
    switches,
    takes,
    turns,
)

ENTRY = "x.A"
FAR = "x.B"
CLEAR_KMH = 60
"""The passing speed every block of the line gives, in scale km/h."""
CLEAR = 0.24
STOPPING = 0.12
"""What that speed writes once reached, and what the stopping speed a block
has where it gives none, 30 km/h, writes: each over the 250 km/h assumed at
full (rails49/.github#90)."""
STARTED = 0.002
"""What the first step of a start writes, in the turn the speed is given: 0.5
km/h."""
BLOCKS = ("w", "x", "y", "z")
WITHDRAW_WANTED = "tc49/layout/withdraw_wanted"
MOVE_WITHDRAWN = "tc49/layout/move_withdrawn"
NEVER_SILENT_S = 1e9
"""No sensor here goes silent: each step is a whole clear hold long."""
Written = list[tuple[str, Payload]]


def line() -> Layout:
    """The line, every block 1000 mm long."""
    return Layout.from_document(
        {
            "layout": "line",
            "blocks": {
                block: {"length": 1000, "passing_speed": CLEAR_KMH} for block in BLOCKS
            },
            "connections": {
                "wx": {"transits": {"t": ["w.B", "x.A"]}},
                "xy": {"transits": {"t": ["x.B", "y.A"]}},
                "yz": {"transits": {"t": ["y.B", "z.A"]}},
            },
        }
    )


class Rig:
    """The app on the line, a train standing in `w` and every far end `clear`.
    The trains are the bench's (`stock`) unless a test gives its own `roster`.

    `heard` is every traction write since the rig was built, or since a test
    cleared it."""

    def __init__(
        self,
        driving: str = AUTOMATIC,
        train: str = "single",
        far_clear: bool = True,
        roster: Roster | None = None,
    ) -> None:
        self.clock = Clock()
        self.bus = InProcessBus(self.clock)
        self.app = LayoutInterface(
            self.bus,
            line(),
            roster or stock(),
            self.clock,
            point_gap=0.0,
            sensor_silence_s=NEVER_SILENT_S,
        )
        self.bus.drain()
        for block in BLOCKS:
            reads(self.bus, f"{block}.A", "clear")
            reads(self.bus, f"{block}.B", "clear")
        self.settle()
        self.clock.now = 0.0
        if driving == AUTOMATIC:
            switches(self.bus, AUTOMATIC)
        energised(self.bus)
        self.train = train
        stand(self.bus, train, "w")
        faces(self.bus, **{train: "w.A-to-B"})
        if far_clear:
            self.shows({f"{block}.B": "clear" for block in BLOCKS})
        self.heard: Written = commanded(self.bus)
        self.bus.drain()
        self.heard.clear()

    def settle(self) -> None:
        settle(self.bus, self.app, self.clock)

    def runs(self, seconds: float) -> None:
        """Time passing as the loop sees it (`runs`), which is what a speed
        takes to be reached under momentum: 0.1 s per km/h up and a fifteenth
        of a second per km/h down (rails49/.github#90). The suite's throttle
        says it is there before each second, as a page does, so a train it
        holds is not let go of."""
        while seconds > 0.0:
            alive(self.bus)
            runs(self.bus, self.app, self.clock, min(seconds, 1.0))
            seconds -= 1.0

    def arrives(self, seconds: float = ARRIVAL_S) -> None:
        """Time passing until a far sensor's `occupied` has stood (`arrives`),
        the throttle saying it is there."""
        alive(self.bus)
        arrives(self.bus, self.app, self.clock, seconds)

    def reaches(self, seconds: float = 6.0) -> list[tuple[str, float]]:
        """The speed the train has reached once `seconds` have passed, the
        last write to each of its cars, with the steps to it taken out: 6 s
        is what 60 km/h takes from rest."""
        self.runs(seconds)
        written = self.takes_out()
        cars = len({addr for addr, _speed in written})
        return written[-cars:] if cars else []

    def shows(self, aspects: dict[str, str]) -> None:
        """The dispatcher's whole picture of the signals."""
        self.bus.publish(ASPECTS, {"aspects": aspects})
        self.bus.drain()

    def crosses(self, into: str = "x") -> None:
        """The move into `into`, from the block before it on the line."""
        connection = f"{BLOCKS[BLOCKS.index(into) - 1]}{into}"
        align(self.bus, connection, "t")
        move(self.bus, self.train, connection, "t", into, last=True)

    def backs(self, into: str = "w") -> None:
        """The move back into `into`, from the block after it on the line."""
        connection = f"{into}{BLOCKS[BLOCKS.index(into) + 1]}"
        align(self.bus, connection, "t")
        move(self.bus, self.train, connection, "t", into, last=True)

    def read(self, end: str, level: str = "occupied") -> None:
        """A sensor's level, standing."""
        reads(self.bus, end, level)
        self.settle()

    def unknown(self, *ends: str) -> None:
        """These sensors reporting `unknown` until it stands."""
        for end in ends:
            reads(self.bus, end, "unknown", "a test")
        self.settle()

    def wrote(self) -> list[tuple[str, float]]:
        return speeds(self.heard)

    def takes_out(self) -> list[tuple[str, float]]:
        """What was written since last asked."""
        written = speeds(self.heard)
        self.heard.clear()
        return written


def crossing(driving: str = AUTOMATIC, train: str = "single") -> Rig:
    """A train running into `x` at the passing speed of `w`, 60 km/h, the
    steps to it already taken out. The clock is back at zero, the suites that
    build on this reading times from there."""
    rig = Rig(driving, train)
    rig.crosses()
    rig.runs(6.0)
    rig.clock.now = 0.0
    rig.takes_out()
    return rig


def stopped() -> list[tuple[str, float]]:
    return [("3", 0.0)]


def given(speed: float = CLEAR) -> list[tuple[str, float]]:
    return [("3", speed)]


# -- the arrival ---------------------------------------------------------------


def test_the_far_sensor_stops_a_train_with_no_further_grant() -> None:
    rig = crossing(train="topped")

    rig.read(ENTRY)
    assert rig.wrote() == []
    rig.read(ENTRY, "clear")
    assert rig.wrote() == []

    rig.read(FAR)
    rig.arrives()
    assert rig.wrote()[-2:] == [("8", 0.0), ("4", 0.0)]


def test_the_arrival_by_the_far_sensor_is_at_the_confirm_time() -> None:
    """The arrival is when the far sensor's `occupied` has stood, and it
    writes `0.0`: the move held for it goes in that turn."""
    rig, every = reversing()
    rig.read(ENTRY)
    settled = levels(rig.bus)

    reads(rig.bus, FAR, "occupied")
    settle(rig.bus, rig.app, rig.clock, after=0.25)
    assert settled == []
    assert speeds(every) == given()
    assert rig.app.position["single"] == "x"

    settle(rig.bus, rig.app, rig.clock, after=0.05)
    assert settled == [(FAR, "occupied")]
    assert speeds(every) == [("3", CLEAR), ("3", 0.0), ("3", -STARTED)]
    assert rig.app.position["single"] == "w"


def test_a_far_occupied_with_no_entry_report_is_the_arrival_and_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The entry sensor unknown, so the far sensor's report is the head in
    (#1492)."""
    rig = crossing()
    rig.unknown(ENTRY)

    with caplog.at_level(logging.INFO, logger="tc49.layout.interface"):
        reads(rig.bus, FAR, "occupied")
        settle(rig.bus, rig.app, rig.clock, after=0.3)
    rig.arrives()

    assert rig.wrote() == stopped()
    assert caplog.messages == ["single arrived at x.B with no reading from x.A"]


def test_a_far_level_standing_after_an_entry_report_that_did_not_stand_stops_it(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The entry sensor reads `occupied` and `clear` again inside the confirm
    time, so the head is not in when the far sensor's `occupied` stands: that
    is no arrival, and nothing is logged. The entry report puts the train in
    order, so it is stopped in that turn and stands for the far sensor, its
    move outstanding: the far sensor's `clear` gives it its speed back."""
    rig = crossing()

    with caplog.at_level(logging.INFO, logger="tc49.layout.interface"):
        reads(rig.bus, ENTRY, "occupied")
        reads(rig.bus, ENTRY, "clear")
        rig.read(FAR)

    assert rig.takes_out() == stopped()
    assert caplog.messages == []
    rig.read(FAR, "clear")
    assert rig.wrote() == given(STARTED)


def test_an_entry_report_from_before_the_move_does_not_spare_the_log_line(
    caplog: pytest.LogCaptureFixture,
) -> None:
    rig = Rig()
    reads(rig.bus, ENTRY, "occupied")
    reads(rig.bus, ENTRY, "clear")
    rig.crosses()
    rig.unknown(ENTRY)

    with caplog.at_level(logging.INFO, logger="tc49.layout.interface"):
        rig.read(FAR)

    assert caplog.messages == ["single arrived at x.B with no reading from x.A"]


def test_a_move_that_was_not_acted_on_leaves_no_crossing_behind() -> None:
    """The train stands in `w`, which is not this transit's near end, so the
    move is dropped and the far sensor of the block it names ends nothing. The
    facing names `x`, so the near end is all that refuses it."""
    rig = Rig()
    faces(rig.bus, single="x.A-to-B")
    rig.crosses("y")

    rig.read("y.B")

    assert rig.app.position["single"] == "w"
    assert rig.wrote() == []


def test_a_train_entering_by_b_is_stopped_the_same_by_the_occupied_of_a() -> None:
    """From `y` back into `x`, in at `x.B`: `x.A` is its far sensor, and
    its report writes nothing until it has stood. The entry report starts
    the far stop, so steps are written while that report stands."""
    rig = Rig(far_clear=False)
    stand(rig.bus, rig.train, "y")
    faces(rig.bus, **{rig.train: "y.B-to-A"})
    rig.backs("x")
    rig.runs(3.0)
    rig.takes_out()

    reads(rig.bus, "x.B", "occupied")
    rig.takes_out()
    reads(rig.bus, "x.A", "occupied")
    assert rig.wrote() == []
    rig.arrives()

    assert rig.wrote()[-1:] == stopped()


def test_a_held_train_at_0_at_the_far_sensors_report_is_written_0_at_once() -> None:
    """Its lever at 0, so the move gives it no speed."""
    rig = Rig(MANUAL, far_clear=False)
    takes(rig.bus, rig.train)
    rig.crosses("x")
    reads(rig.bus, ENTRY, "occupied")

    reads(rig.bus, FAR, "occupied")

    assert rig.wrote() == stopped()
    rig.runs(1.0)
    assert rig.wrote() == stopped()


def test_a_held_train_is_stopped_on_the_far_sensors_report_until_it_sends_0() -> None:
    """Its lever asked 30 km/h, so the far sensor's first report writes `0.0`
    and its nonzero frames write `0.0` until it sends `0` (#1421, #1689)."""
    rig = Rig(MANUAL, far_clear=False)
    rig.crosses("x")
    takes(rig.bus, rig.train)
    turns(rig.bus, rig.train, 30)
    rig.runs(3.0)
    rig.takes_out()
    reads(rig.bus, ENTRY, "occupied")

    reads(rig.bus, FAR, "occupied")
    assert rig.wrote() == stopped()
    rig.runs(1.0)
    assert rig.takes_out() == stopped()

    turns(rig.bus, rig.train, 30)
    turns(rig.bus, rig.train, 10)
    assert rig.takes_out() == [*stopped(), *stopped()]

    turns(rig.bus, rig.train, 0)
    turns(rig.bus, rig.train, 10)
    assert rig.wrote() == given(STARTED)


def test_the_far_sensor_deletes_the_crossing() -> None:
    """Its reading a second time, after a clear, is about nothing."""
    rig = crossing()
    rig.read(ENTRY)
    rig.read(FAR)
    rig.arrives()
    rig.takes_out()
    rig.read(FAR, "clear")
    rig.read(FAR)
    assert rig.wrote() == []


def test_a_throttle_is_stopped_at_the_far_sensor_and_stands_until_it_sends_0() -> None:
    rig = crossing()
    takes(rig.bus, "single")
    turns(rig.bus, "single", 100)
    assert rig.reaches(4.0) == given(0.4)

    rig.read(ENTRY)
    assert rig.wrote() == []
    rig.read(FAR)
    rig.arrives(2.5)
    assert rig.takes_out() == stopped()
    turns(rig.bus, "single", 100)
    assert rig.takes_out() == stopped()
    # The `0` finds the train standing and writes nothing.
    turns(rig.bus, "single", 0.0)
    turns(rig.bus, "single", 100)
    assert rig.wrote() == given(STARTED)
    assert rig.reaches(10.0) == given(0.4)


def test_with_the_far_sensor_unknown_the_tail_clearing_stops_the_train() -> None:
    rig = crossing()
    rig.unknown(FAR)
    rig.read(ENTRY)
    assert rig.wrote() == []
    rig.read(ENTRY, "clear")
    assert rig.wrote() == stopped()


def test_the_far_sensor_going_unknown_with_the_tail_in_stops_the_train_at_once() -> (
    None
):
    rig = crossing()
    rig.read(ENTRY)
    rig.read(ENTRY, "clear")
    assert rig.wrote() == []
    rig.unknown(FAR)
    assert rig.wrote() == stopped()


def test_the_crossing_a_tail_clearing_ended_stays_for_its_far_sensor() -> None:
    """It still ends at the far sensor, with no second stop."""
    rig = crossing()
    rig.unknown(FAR)
    rig.read(ENTRY)
    rig.read(ENTRY, "clear")
    rig.takes_out()

    rig.read(FAR)

    assert rig.wrote() == []


# -- both sensors unknown ------------------------------------------------------


def test_the_entry_sensor_going_unknown_alone_leaves_the_far_sensor_to_stop_it() -> (
    None
):
    rig = crossing()
    rig.unknown(ENTRY)
    assert rig.wrote() == []
    rig.read(FAR)
    rig.arrives()
    assert rig.wrote() == stopped()


def test_both_going_unknown_stops_the_train() -> None:
    rig = crossing()
    rig.unknown(ENTRY)
    assert rig.wrote() == []
    rig.unknown(FAR)
    assert rig.wrote() == stopped()


def test_a_move_acted_on_with_both_unknown_writes_no_speed() -> None:
    rig = Rig()
    rig.unknown(ENTRY, FAR)
    rig.crosses()
    assert rig.wrote() == []
    assert rig.app.position["single"] == "x"


@pytest.mark.parametrize("ends", [(ENTRY,), (FAR,), (ENTRY, FAR)])
def test_a_train_a_throttle_holds_is_stopped_for_neither(ends: tuple[str, ...]) -> None:
    rig = crossing()
    takes(rig.bus, "single")
    turns(rig.bus, "single", 100)
    assert rig.reaches(4.0) == given(0.4)
    rig.unknown(*ends)
    assert rig.wrote() == []


def blind() -> Rig:
    """A train stopped for both sensors going unknown."""
    rig = crossing()
    rig.unknown(ENTRY, FAR)
    rig.takes_out()
    return rig


def test_blind_then_the_entry_sensor_occupied_gives_the_speed_until_it_clears() -> None:
    rig = blind()
    rig.read(ENTRY)
    assert rig.reaches() == given()
    rig.read(ENTRY, "clear")
    assert rig.wrote() == stopped()


def test_blind_then_the_entry_sensor_clear_with_the_head_in_is_the_arrival() -> None:
    """The head read in before the sensors went, the train stays stopped."""
    rig = crossing()
    rig.read(ENTRY)
    rig.unknown(ENTRY, FAR)
    rig.takes_out()

    rig.read(ENTRY, "clear")

    assert rig.takes_out() == stopped()
    # Stopped for good: nothing that comes back gives the speed again.
    rig.read(FAR, "clear")
    assert rig.wrote() == []


def test_blind_then_the_entry_sensor_clear_with_no_head_in_gives_the_speed() -> None:
    rig = blind()
    rig.read(ENTRY, "clear")
    assert rig.reaches() == given()


def test_the_accepted_case_of_a_train_no_sensor_ever_read() -> None:
    """The entry sensor goes unknown as the train passes it, the far sensor
    then goes too, and the entry sensor returns clear having never read it: the
    speed is given back, and nothing stops the train. The far sensor returning
    does not either: with the entry sensor known, its report before the head is
    in is not the train (#1492)."""
    rig = crossing()
    rig.unknown(ENTRY)
    rig.unknown(FAR)
    rig.takes_out()

    rig.read(ENTRY, "clear")
    assert rig.reaches() == given()

    rig.read(FAR)
    assert rig.wrote() == []


def test_blind_then_the_far_sensor_occupied_is_the_arrival() -> None:
    rig = blind()
    rig.read(FAR)
    assert rig.takes_out() == stopped()
    rig.read(ENTRY, "clear")
    assert rig.wrote() == []


def test_blind_then_the_far_sensor_clear_gives_the_speed() -> None:
    rig = blind()
    rig.read(FAR, "clear")
    assert rig.reaches() == given()


@pytest.mark.parametrize("end, level", [(ENTRY, "clear"), (ENTRY, "occupied")])
def test_a_sensor_returning_when_the_train_was_never_stopped_writes_nothing(
    end: str, level: str
) -> None:
    """A train a person left running slowly does not lurch (ADR-0081, decision
    6)."""
    rig = crossing()
    rig.unknown(end)
    rig.read(end, level)
    assert rig.wrote() == []


def test_the_far_sensor_returning_clear_when_never_stopped_writes_nothing() -> None:
    rig = crossing()
    rig.unknown(FAR)
    rig.read(FAR, "clear")
    assert rig.wrote() == []


# -- a further move ------------------------------------------------------------


def onward(rig: Rig) -> None:
    """The train in `x` granted on into `y`, where a facing names `x`."""
    faces(rig.bus, **{rig.train: "x.A-to-B"})
    rig.crosses("y")


def test_a_further_move_runs_through_with_no_stop_and_still_deletes_the_crossing() -> (
    None
):
    rig = crossing()
    rig.read(ENTRY)
    onward(rig)
    # Short of `x.B` the limit is still the 60 km/h the train runs at.
    assert rig.wrote() == []

    rig.read(FAR)

    # Past it the limit is the 60 km/h of `y`: no stop, and nothing written.
    assert rig.wrote() == []


def test_after_a_further_move_the_later_far_sensor_stops_the_train() -> None:
    rig = crossing()
    rig.read(ENTRY)
    onward(rig)
    rig.takes_out()
    rig.read(FAR)
    rig.read("y.A")
    # On at the 60 km/h of `y` past `x.B` and through `y.A`.
    assert rig.takes_out() == []
    rig.read("y.B")
    rig.arrives()
    assert rig.wrote() == stopped()


def test_a_further_move_a_throttle_holds_stops_at_no_far_sensor() -> None:
    rig = crossing()
    takes(rig.bus, "single")
    turns(rig.bus, "single", 100)
    onward(rig)
    assert rig.reaches(4.0) == given(0.4)

    rig.read(ENTRY)
    rig.read(FAR)

    assert rig.wrote() == []


def test_a_further_move_in_manual_is_nobodys_and_the_old_far_sensor_still_stops() -> (
    None
):
    """Without this a train nobody is driving runs on through the next block at
    its last speed (ADR-0079)."""
    rig = crossing()
    rig.read(ENTRY)
    switches(rig.bus, MANUAL)
    onward(rig)
    assert rig.wrote() == []

    rig.read(FAR)
    rig.arrives()

    assert rig.wrote() == stopped()


def test_a_later_crossing_reached_by_a_switch_carries_the_earlier_through() -> None:
    rig = crossing()
    switches(rig.bus, MANUAL)
    onward(rig)
    switches(rig.bus, AUTOMATIC)
    # Given the speed it already runs at, it is written nothing.
    assert rig.wrote() == []

    rig.read(ENTRY)
    assert rig.wrote() == []
    rig.read(FAR)

    # Carried through: no stop, and on at the 60 km/h of `y`.
    assert rig.wrote() == []


def test_a_later_crossing_reached_by_a_take_carries_the_earlier_through() -> None:
    rig = crossing()
    switches(rig.bus, MANUAL)
    onward(rig)
    takes(rig.bus, "single")

    rig.read(ENTRY)
    rig.read(FAR)

    assert rig.wrote() == []


def test_a_stale_crossing_keeps_no_earlier_place() -> None:
    """The crossings into `x` and `y` left standing, their far sensors unknown,
    and the train coming back into `x`: the new crossing goes in last, so it is
    the one a release finds outstanding, and not the old one into `y`. The
    train backs out by `y.A`, which reads `clear` and has no signal, so the
    release gives it the stopping speed of `y`."""
    rig = Rig()
    rig.crosses("x")
    rig.unknown(FAR)
    rig.read(ENTRY)
    rig.read(ENTRY, "clear")
    onward(rig)
    rig.unknown("y.B")
    rig.read("y.A")
    rig.read("y.A", "clear")
    faces(rig.bus, single="y.A-to-B")
    rig.backs("x")
    takes(rig.bus, "single")
    turns(rig.bus, "single", 0.0)
    rig.runs(1.0)
    rig.takes_out()

    gives(rig.bus, "single")

    assert rig.wrote() == given(-STARTED)
    assert rig.reaches() == given(-STOPPING)


# -- a move that reverses the train ---------------------------------------------


def adr_0084_holds(written: Written) -> None:
    record = Record(line(), {}, stock())
    view = View({}, line(), stock())
    for topic, payload in written:
        assert adr_0084_sign_changes_through_zero(record, view, topic, payload) == []
        record.observe(topic, payload)


def reversing() -> tuple[Rig, Written]:
    """A train running into `x` at its speed, asked straight back out
    through `x.A`, and every write from that speed on, the steps up to it
    taken out. The clock is back at zero. The train's facing still names `x`
    run A to B, so the way back is propelled, the other sign.

    `x.A` has no signal, so it reads `stop`: a move back acted on with that
    sensor reading `clear` runs at the stopping speed of `x`, and one acted
    on with it reading `occupied`, the train over it, at the 60 km/h of
    `w`."""
    rig = Rig()
    every = commanded(rig.bus)
    rig.crosses()
    rig.runs(6.0)
    rig.clock.now = 0.0
    del every[:-1]
    faces(rig.bus, single="x.A-to-B")
    rig.backs()
    return rig, every


def test_a_move_back_through_the_entry_end_waits_for_the_far_sensor() -> None:
    rig, every = reversing()
    assert speeds(every) == given()
    assert rig.app.position["single"] == "x"

    rig.read(ENTRY)
    rig.read(ENTRY, "clear")
    assert speeds(every) == given()
    assert rig.app.position["single"] == "x"

    rig.read(FAR)
    assert speeds(every) == [("3", CLEAR), ("3", 0.0), ("3", -STARTED)]
    assert rig.app.position["single"] == "w"
    rig.runs(6.0)
    assert speeds(every)[-1] == ("3", -STOPPING)
    adr_0084_holds(every)


def test_the_same_with_the_far_sensor_unknown_on_the_entry_sensor_clearing() -> None:
    rig, every = reversing()
    rig.unknown(FAR)
    rig.read(ENTRY)
    assert speeds(every) == given()

    rig.read(ENTRY, "clear")

    assert speeds(every) == [("3", CLEAR), ("3", 0.0), ("3", -STARTED)]
    rig.runs(6.0)
    assert speeds(every)[-1] == ("3", -STOPPING)
    adr_0084_holds(every)


def test_the_same_with_the_far_sensor_going_unknown_after_the_tail() -> None:
    """The speed goes out after the list that says why the train stopped."""
    rig, every = reversing()
    rig.read(ENTRY)
    rig.read(ENTRY, "clear")
    rig.unknown(FAR)
    assert speeds(every) == [("3", CLEAR), ("3", 0.0), ("3", -STARTED)]
    rig.runs(6.0)
    assert speeds(every)[-1] == ("3", -STOPPING)
    adr_0084_holds(every)


def test_a_train_a_throttle_holds_is_not_held() -> None:
    rig = crossing()
    takes(rig.bus, "single")
    faces(rig.bus, single="x.A-to-B")
    rig.backs()
    assert rig.app.position["single"] == "w"
    assert rig.wrote() == []


def test_a_move_out_through_the_far_end_is_not_held() -> None:
    rig = crossing()
    onward(rig)
    assert rig.app.position["single"] == "y"
    # Acted on, at the speed the train runs at already: nothing is written.
    assert rig.wrote() == []


def test_a_further_move_through_the_far_end_takes_the_held_move_with_it() -> None:
    """The far sensor is no arrival once the train is carried through, so no
    `0.0`, and `_cross` drops the held move, its near block being behind the
    train. The next far sensor stops the train and starts nothing."""
    rig, every = reversing()
    rig.read(ENTRY)
    onward(rig)
    # Short of `x.B` the limit is the speed the train runs at: nothing is
    # written.
    assert speeds(every) == [("3", CLEAR)]

    rig.read(FAR)
    # On at the 60 km/h of `y` past the far sensor, with no `0.0`.
    assert speeds(every) == [("3", CLEAR)]
    assert rig.app.position["single"] == "y"

    rig.read("y.A")
    assert speeds(every)[-1] == ("3", CLEAR)
    every.clear()
    rig.read("y.B")
    rig.arrives()
    assert speeds(every) == stopped()
    assert rig.app.position["single"] == "y"


def test_a_second_move_for_the_transit_starts_the_train_once() -> None:
    """One move is held per transit. `x.A` reads `occupied` when it is acted
    on, so the train backs at the 60 km/h of `w`."""
    rig, every = reversing()
    rig.backs()
    rig.read(ENTRY)
    rig.read(FAR)
    rig.arrives()
    assert speeds(every)[:3] == [("3", CLEAR), ("3", 0.0), ("3", -STARTED)]
    rig.runs(25.0)
    assert speeds(every)[-1] == ("3", -CLEAR)
    assert speeds(every).count(("3", -STARTED)) == 1


def test_a_move_held_under_a_cut_is_kept_and_judged_again_on_on() -> None:
    """The kept rule comes first. Here the train stopped under the cut and the
    far sensor has read, so `on` finds no reason to hold it. `x.A` reads
    `occupied`, so the train backs at the 60 km/h of `w`."""
    rig = crossing()
    rig.bus.publish(POWER_WANTED, {"power": "off"})
    rig.bus.drain()
    faces(rig.bus, single="x.A-to-B")
    rig.backs()
    assert rig.app.position["single"] == "x"
    rig.read(ENTRY)
    rig.read(FAR)
    rig.takes_out()

    # The cut left the railroad `manual`, and a person switched it back (#1848).
    switches(rig.bus, AUTOMATIC)
    rig.bus.publish(POWER_WANTED, {"power": "on"})
    rig.bus.drain()
    energised(rig.bus)

    assert rig.app.position["single"] == "w"
    assert rig.wrote() == given(-STARTED)
    assert rig.reaches(25.0) == given(-CLEAR)


def test_a_move_kept_under_a_cut_is_held_on_on_with_the_train_still_going() -> None:
    """Its far sensor not read: `on` gives the train its speed, and holds the
    move for the arrival as it would have on any other day."""
    rig = crossing()
    rig.bus.publish(POWER_WANTED, {"power": "off"})
    rig.bus.drain()
    faces(rig.bus, single="x.A-to-B")
    rig.backs()
    # The cut left the railroad `manual`, and a person switched it back (#1848).
    switches(rig.bus, AUTOMATIC)
    rig.takes_out()

    rig.bus.publish(POWER_WANTED, {"power": "on"})
    rig.bus.drain()
    energised(rig.bus)

    assert rig.app.position["single"] == "x"
    assert rig.wrote() == given(STARTED)
    assert rig.reaches() == given()

    rig.read(ENTRY)
    rig.read(FAR)
    rig.arrives()

    assert rig.takes_out()[:2] == [("3", 0.0), ("3", -STARTED)]
    assert rig.app.position["single"] == "w"
    assert rig.reaches(25.0) == given(-CLEAR)


def test_a_withdrawal_drops_the_move_held() -> None:
    """Only a train standing gives a move back, so this one stopped for both
    its sensors going unknown."""
    rig = crossing()
    faces(rig.bus, single="x.A-to-B")
    rig.backs()
    rig.unknown(ENTRY, FAR)
    answered = heard(rig.bus, MOVE_WITHDRAWN)
    rig.bus.publish(
        WITHDRAW_WANTED, {"train": "single", "transit": "wx.t", "into": "w"}
    )
    rig.bus.drain()
    assert [topic for topic, _payload in answered] == [MOVE_WITHDRAWN]
    rig.takes_out()

    rig.read(FAR)

    assert rig.app.position["single"] == "x"
    assert all(speed == 0.0 for _addr, speed in rig.wrote())


def asks_back(rig: Rig, into: str = "w") -> list[tuple[str, Payload]]:
    """The dispatcher asking for the held move back, and every answer from here
    on. The transit is the one the move back over `wx` crosses."""
    answered = heard(rig.bus, MOVE_WITHDRAWN)
    rig.bus.publish(
        WITHDRAW_WANTED, {"train": "single", "transit": "wx.t", "into": into}
    )
    rig.bus.drain()
    return answered


THE_MOVE_BACK = {"train": "single", "transit": "wx.t", "into": "w"}


def test_a_withdrawal_with_the_train_running_waits_for_the_far_sensor() -> None:
    rig, every = reversing()
    answered = asks_back(rig)
    assert answered == []
    assert speeds(every) == given()

    rig.read(ENTRY)
    rig.read(ENTRY, "clear")
    assert answered == []
    assert speeds(every) == given()

    rig.read(FAR)

    assert [payload for _topic, payload in answered] == [THE_MOVE_BACK]
    assert speeds(every) == [("3", CLEAR), ("3", 0.0), ("3", 0.0)]
    assert rig.app.position["single"] == "x"


def test_a_withdrawal_with_the_far_sensor_unknown_waits_for_the_entry_sensor() -> None:
    rig, every = reversing()
    rig.unknown(FAR)
    answered = asks_back(rig)
    rig.read(ENTRY)
    assert answered == []

    rig.read(ENTRY, "clear")

    assert [payload for _topic, payload in answered] == [THE_MOVE_BACK]
    assert {speed for _addr, speed in speeds(every)[1:]} == {0.0}
    assert rig.app.position["single"] == "x"


def test_a_withdrawal_with_the_far_sensor_going_unknown_answers_after_the_list() -> (
    None
):
    """The answer goes out after the list that says why the train stopped."""
    rig, every = reversing()
    asks_back(rig)
    rig.read(ENTRY)
    rig.read(ENTRY, "clear")
    told: list[str] = []
    for topic in (UNKNOWN_SENSORS, MOVE_WITHDRAWN):
        rig.bus.subscribe(topic, lambda topic, _payload: told.append(topic))
    rig.bus.drain()
    told.clear()

    rig.unknown(FAR)

    assert told[-1] == MOVE_WITHDRAWN
    assert told.count(MOVE_WITHDRAWN) == 1
    assert UNKNOWN_SENSORS in told
    assert {speed for _addr, speed in speeds(every)[1:]} == {0.0}
    assert rig.app.position["single"] == "x"


def test_a_withdrawal_with_a_throttle_taking_the_train_answers_at_the_far_sensor() -> (
    None
):
    rig, _every = reversing()
    answered = asks_back(rig)
    takes(rig.bus, "single")
    turns(rig.bus, "single", 100)
    assert rig.reaches(4.0) == given(0.4)
    assert answered == []

    rig.read(ENTRY)
    rig.read(FAR)
    rig.arrives(2.5)

    assert rig.takes_out() == stopped()
    assert [payload for _topic, payload in answered] == [THE_MOVE_BACK]
    # The `0` finds the train standing and writes nothing.
    turns(rig.bus, "single", 0.0)
    turns(rig.bus, "single", 100)
    assert rig.wrote() == given(STARTED)
    assert rig.reaches(10.0) == given(0.4)


def test_a_withdrawal_across_a_cut_answers_at_the_far_sensor() -> None:
    rig, every = reversing()
    answered = asks_back(rig)
    rig.bus.publish(POWER_WANTED, {"power": "off"})
    rig.bus.drain()
    rig.bus.publish(POWER_WANTED, {"power": "on"})
    rig.bus.drain()
    energised(rig.bus)
    rig.runs(6.0)
    assert answered == []
    assert speeds(every)[-1] == ("3", CLEAR)
    every.clear()

    rig.read(ENTRY)
    rig.read(FAR)
    rig.arrives()

    assert [payload for _topic, payload in answered] == [THE_MOVE_BACK]
    assert speeds(every) == [("3", 0.0), ("3", 0.0)]
    assert rig.app.position["single"] == "x"


@pytest.mark.parametrize(
    "topic, payload",
    [
        (PLACED, {"train": "single", "block": "z"}),
        (REMOVED, {"train": "single"}),
    ],
)
def test_a_placement_and_a_removal_take_the_withdrawal_with_the_move(
    topic: str, payload: Payload
) -> None:
    rig, every = reversing()
    answered = asks_back(rig)
    rig.bus.publish(topic, payload)
    rig.bus.drain()
    every.clear()

    rig.read(FAR)

    assert answered == []
    assert every == []


def test_a_placement_leaves_no_withdrawal_for_the_same_move_granted_later() -> None:
    rig, every = reversing()
    answered = asks_back(rig)
    stand(rig.bus, "single", "w")
    faces(rig.bus, single="w.A-to-B")
    rig.crosses()
    faces(rig.bus, single="x.A-to-B")
    rig.backs()

    rig.read(ENTRY)
    rig.read(FAR)

    assert answered == []
    assert speeds(every)[-1] == ("3", -STARTED)
    rig.runs(25.0)
    assert speeds(every)[-1] == ("3", -CLEAR)


def test_a_withdrawal_naming_another_into_is_not_kept() -> None:
    rig, every = reversing()
    answered = asks_back(rig, into="z")

    rig.read(ENTRY)
    rig.read(FAR)
    rig.arrives()

    assert answered == []
    assert speeds(every)[:3] == [("3", CLEAR), ("3", 0.0), ("3", -STARTED)]
    assert rig.app.position["single"] == "w"
    rig.runs(25.0)
    assert speeds(every)[-1] == ("3", -CLEAR)


def test_a_second_move_naming_another_into_leaves_the_withdrawal_standing() -> None:
    """Its near end is in the block the train left, so `_cross` drops it and
    the move asked back is still the one held."""
    rig, every = reversing()
    answered = asks_back(rig)
    align(rig.bus, "wx", "t")
    move(rig.bus, "single", "wx", "t", "x", last=True)
    assert answered == []
    assert speeds(every) == given()

    rig.read(ENTRY)
    rig.read(FAR)
    rig.arrives()

    assert [payload for _topic, payload in answered] == [THE_MOVE_BACK]
    assert speeds(every) == [("3", CLEAR), ("3", 0.0), ("3", 0.0)]


def test_a_running_train_whose_move_is_not_held_gets_no_answer() -> None:
    rig = crossing()
    answered = heard(rig.bus, MOVE_WITHDRAWN)
    rig.bus.publish(
        WITHDRAW_WANTED, {"train": "single", "transit": "wx.t", "into": "x"}
    )
    rig.bus.drain()
    assert answered == []
    assert rig.wrote() == []

    rig.read(ENTRY)
    rig.read(FAR)

    assert answered == []


def test_a_withdrawal_with_both_sensors_gone_stands_until_the_arrival() -> None:
    rig, every = reversing()
    answered = asks_back(rig)
    rig.unknown(ENTRY, FAR)
    assert answered == []
    assert speeds(every)[-1] == ("3", 0.0)

    rig.read(FAR)

    assert [payload for _topic, payload in answered] == [THE_MOVE_BACK]
    assert {speed for _addr, speed in speeds(every)[1:]} == {0.0}


def test_a_second_ask_answered_standing_leaves_no_withdrawal_behind() -> None:
    """Answered at once by the train standing, so the next move back over that
    transit is not the one this ask was about."""
    rig, every = reversing()
    answered = asks_back(rig)
    rig.unknown(ENTRY, FAR)
    rig.bus.publish(WITHDRAW_WANTED, THE_MOVE_BACK)
    rig.bus.drain()
    assert [payload for _topic, payload in answered] == [THE_MOVE_BACK]

    rig.read(FAR)
    faces(rig.bus, single="x.A-to-B")
    rig.bus.drain()
    every.clear()
    rig.backs()

    assert [payload for _topic, payload in answered] == [THE_MOVE_BACK]
    assert speeds(every) == given(-STARTED)
    rig.runs(6.0)
    assert speeds(every)[-1] == ("3", -STOPPING)


@pytest.mark.parametrize(
    "topic, payload, where",
    [
        (PLACED, {"train": "single", "block": "z"}, "z"),
        (REMOVED, {"train": "single"}, None),
    ],
)
def test_a_placement_and_a_removal_drop_the_move_held(
    topic: str, payload: Payload, where: str | None
) -> None:
    rig, every = reversing()
    rig.bus.publish(topic, payload)
    rig.bus.drain()
    every.clear()

    rig.read(FAR)

    assert every == []
    assert rig.app.position.get("single") == where


# -- toward a far signal at stop -----------------------------------------------
#
# A train entering `x` at 60 km/h with `x.B` at `stop` slows at one rate to
# creep speed at the creep point, 920 mm past `x.A`: (104.167² − 17.361²) ÷
# (2 × 920) = 5.733 mm/s², 3.30 km/h per second, well below its deceleration.

SLOWING = 0.23934
"""What the first step of that slowing writes, in the turn it begins: half a
step, 59.83 km/h."""


def slows(written: list[tuple[str, float]], fraction: float) -> None:
    """The last speed written to each car, 2 s into that slowing, is
    `fraction`, 51 to 54 km/h as the count put the train when the slowing
    began: the train slows toward creep speed, and not to the stopping
    speed. From the entry report it is 60 − 0.165 − 20 × 0.330 = 53.23 km/h,
    0.21292."""
    assert written
    assert all(abs(speed) == pytest.approx(fraction) for _addr, speed in written)


def slowed(train: str = "single") -> Rig:
    """A train running out of `w` at that block's 60 km/h, its far signal
    showing `clear`, into `x`, whose far end no aspect names: it reads
    `stop`. The steps to that speed are taken out, and the clock is back at
    zero."""
    rig = Rig(train=train, far_clear=False)
    rig.shows({"w.B": "clear"})
    rig.crosses()
    rig.runs(6.0)
    rig.clock.now = 0.0
    rig.takes_out()
    return rig


def aspects(rig: Rig, far: str) -> None:
    """Every far end showing `clear` bar that of `x`, which shows `far`."""
    rig.shows({**{f"{block}.B": "clear" for block in BLOCKS}, FAR: far})


def test_the_head_in_with_the_far_end_at_stop_slows_each_car_toward_creep_speed() -> (
    None
):
    rig = slowed("topped")
    rig.read(ENTRY)
    reached = rig.reaches(2.0)
    slows(reached, 0.211599)
    assert [addr for addr, _speed in reached] == ["8", "4"]
    assert reached[0][1] == -reached[1][1]


def test_the_entry_sensors_first_occupied_report_slows_it_in_the_same_turn() -> None:
    """Before the confirm time: an action that lowers a speed does not wait
    for it (rails49/.github#88)."""
    rig = slowed("topped")
    reads(rig.bus, ENTRY, "occupied")
    assert rig.wrote() == [("8", SLOWING), ("4", -SLOWING)]
    slows(rig.reaches(2.0), 0.21292)


def test_the_entry_sensor_clear_again_before_the_confirm_time_keeps_the_limit() -> None:
    """A short train whose tail clears the entry sensor, or a report that did
    not stand: nothing is given back, and no level stood."""
    rig = slowed()
    settled = levels(rig.bus)
    reads(rig.bus, ENTRY, "occupied")
    settle(rig.bus, rig.app, rig.clock, after=0.2)
    reads(rig.bus, ENTRY, "clear")
    rig.settle()
    slows(rig.reaches(2.0), 0.210279)
    assert settled == []


def test_a_limit_asked_on_a_report_that_did_not_stand_is_what_on_gives() -> None:
    rig = slowed()
    reads(rig.bus, ENTRY, "occupied")
    reads(rig.bus, ENTRY, "clear")
    rig.settle()
    rig.bus.publish(POWER_WANTED, {"power": "off"})
    rig.bus.drain()
    rig.takes_out()

    rig.bus.publish(POWER_WANTED, {"power": "on"})
    rig.bus.drain()

    assert rig.reaches(3.0) == given(STOPPING)


def test_the_far_end_going_to_stop_after_the_first_report_writes_it() -> None:
    rig = crossing()
    reads(rig.bus, ENTRY, "occupied")
    assert rig.wrote() == []
    aspects(rig, "stop")
    assert rig.wrote() == given(SLOWING)
    slows(rig.reaches(2.0), 0.21292)


def test_the_far_end_going_to_stop_after_a_report_that_did_not_stand_writes_it() -> (
    None
):
    rig = crossing()
    reads(rig.bus, ENTRY, "occupied")
    reads(rig.bus, ENTRY, "clear")
    rig.settle()
    aspects(rig, "stop")
    slows(rig.reaches(2.0), 0.209463)


def test_an_occupied_report_from_before_the_move_does_not_count() -> None:
    """Standing or still counting, the limit of `x` waits for a report after
    the move was acted on. The confirm time is 5 s once the move is asked, so
    a report still counting has not stood by the time the train is at the
    30 km/h it leaves `w` at, no aspect naming `w.B`. The far end of `x`
    shows `clear`, so the limit there is 60 km/h."""
    for standing in (True, False):
        rig = Rig(far_clear=False)
        rig.shows({FAR: "clear"})
        reads(rig.bus, ENTRY, "occupied")
        if standing:
            rig.settle()
        rig.bus.publish(SETTINGS_WANTED, {"confirm_time": 5})
        rig.bus.drain()
        rig.crosses()
        assert rig.reaches(3.0) == given(STOPPING)

        reads(rig.bus, ENTRY, "occupied")
        assert rig.reaches(3.0) == given()


def test_the_first_report_slows_a_train_at_the_stopping_speed_from_that_speed() -> None:
    """No aspect names `w.B` either, so the train left `w` at 30 km/h, the
    stopping speed of the block it started in. In `x` it slows from 30 at
    one rate, (52.083² − 17.361²) ÷ (2 × 920) = 1.310 mm/s², 0.755 km/h per
    second: half a step, 29.96 km/h, in the turn of the report."""
    rig = Rig(far_clear=False)
    rig.crosses()
    assert rig.reaches(3.0) == given(STOPPING)
    reads(rig.bus, ENTRY, "occupied")
    assert rig.wrote() == given(0.119849)


def test_the_first_report_writes_nothing_to_a_train_a_throttle_holds() -> None:
    rig = slowed()
    takes(rig.bus, "single")
    turns(rig.bus, "single", CLEAR_KMH)
    rig.takes_out()
    reads(rig.bus, ENTRY, "occupied")
    assert rig.wrote() == []


@pytest.mark.parametrize("far", ["caution", "clear"])
def test_the_first_report_writes_nothing_with_the_far_end_not_at_stop(
    far: str,
) -> None:
    rig = Rig(far_clear=False)
    aspects(rig, far)
    rig.crosses()
    rig.takes_out()
    reads(rig.bus, ENTRY, "occupied")
    assert rig.wrote() == []


def test_the_far_end_not_at_stop_writes_nothing() -> None:
    rig = Rig(far_clear=False)
    aspects(rig, "caution")
    rig.crosses()
    assert rig.reaches() == given()
    rig.read(ENTRY)
    assert rig.wrote() == []


def test_the_far_end_going_to_stop_after_the_head_is_in_writes_it() -> None:
    rig = crossing()
    rig.read(ENTRY)
    assert rig.wrote() == []
    aspects(rig, "stop")
    slows(rig.reaches(2.0), 0.209463)


def test_the_far_end_going_to_stop_after_the_tail_is_in_writes_it() -> None:
    rig = crossing()
    rig.read(ENTRY)
    rig.read(ENTRY, "clear")
    aspects(rig, "stop")
    slows(rig.reaches(2.0), 0.204993)


def test_the_far_end_going_to_stop_before_the_head_is_in_writes_nothing() -> None:
    rig = crossing()
    aspects(rig, "stop")
    assert rig.wrote() == []
    rig.read(ENTRY)
    slows(rig.reaches(2.0), 0.211599)


def test_a_far_end_with_no_signal_counts_as_stop() -> None:
    """A value naming every signalled end and not this one."""
    rig = Rig(far_clear=False)
    rig.shows({"w.B": "clear", "y.B": "clear"})
    rig.crosses()
    assert rig.reaches() == given()
    rig.read(ENTRY)
    slows(rig.reaches(2.0), 0.211599)


def test_a_train_a_throttle_holds_keeps_the_persons_speed() -> None:
    rig = slowed()
    takes(rig.bus, "single")
    turns(rig.bus, "single", CLEAR_KMH)
    rig.takes_out()
    rig.read(ENTRY)
    aspects(rig, "stop")
    assert rig.wrote() == []


def test_on_after_a_cut_gives_the_stopping_speed() -> None:
    rig = slowed()
    rig.read(ENTRY)
    rig.bus.publish(POWER_WANTED, {"power": "off"})
    rig.bus.drain()
    rig.takes_out()

    rig.bus.publish(POWER_WANTED, {"power": "on"})
    rig.bus.drain()

    assert rig.reaches(3.0) == given(STOPPING)


def test_a_release_in_a_far_stop_slows_it_toward_creep_speed() -> None:
    """Released at the 60 km/h a person left it at, the limit of `x`, it
    slows from there at one rate."""
    rig = slowed()
    takes(rig.bus, "single")
    rig.read(ENTRY)
    assert rig.wrote() == []
    gives(rig.bus, "single")
    slows(rig.reaches(2.0), 0.209463)
    rig.read(FAR)
    rig.arrives()
    assert rig.wrote() == stopped()


def test_a_release_at_a_slow_speed_is_not_raised() -> None:
    """A release never raises a running train: it keeps the person's speed,
    under the stopping speed."""
    rig = slowed()
    takes(rig.bus, "single")
    turns(rig.bus, "single", 25)
    rig.read(ENTRY)
    rig.takes_out()
    gives(rig.bus, "single")
    assert rig.wrote() == []


def test_a_release_running_back_the_other_way_changes_no_sign() -> None:
    """A train a person left running away from its far sensor is not brought
    to the limit, and a sign is not changed without a 0 (ADR-0084)."""
    rig = slowed()
    takes(rig.bus, "single")
    turns(rig.bus, "single", 0.0)
    assert rig.reaches(12.0) == stopped()
    turns(rig.bus, "single", -CLEAR_KMH)
    assert rig.reaches() == given(-CLEAR)
    rig.read(ENTRY)
    gives(rig.bus, "single")
    assert rig.wrote() == []


def test_the_limit_is_worked_out_again_by_whatever_gives_the_speed_next() -> None:
    """Stopped for the sensors and given its speed back: the stopping speed."""
    rig = slowed()
    rig.read(ENTRY)
    rig.unknown(ENTRY, FAR)
    rig.takes_out()
    rig.read(FAR, "clear")
    assert rig.reaches(3.0) == given(STOPPING)


# -- what keys off `outstanding` -------------------------------------------------


def between_sensors(driving: str = AUTOMATIC) -> Rig:
    """A train with its head past the entry sensor."""
    rig = crossing(driving=driving)
    rig.read(ENTRY)
    rig.takes_out()
    return rig


def test_a_withdrawal_is_refused_once_the_head_is_in() -> None:
    """A train nothing drove, in `manual`, standing past its entry sensor: no
    answer, the cancel waiting for the sensors."""
    rig = between_sensors(MANUAL)
    answered = heard(rig.bus, MOVE_WITHDRAWN)
    rig.bus.publish(
        WITHDRAW_WANTED, {"train": "single", "transit": "wx.t", "into": "x"}
    )
    rig.bus.drain()
    assert answered == []


def test_a_withdrawal_before_the_head_is_in_is_answered() -> None:
    rig = crossing(driving=MANUAL)
    answered = heard(rig.bus, MOVE_WITHDRAWN)
    rig.bus.publish(
        WITHDRAW_WANTED, {"train": "single", "transit": "wx.t", "into": "x"}
    )
    rig.bus.drain()
    assert [topic for topic, _payload in answered] == [MOVE_WITHDRAWN]


def test_a_switch_to_automatic_drives_a_train_standing_between_its_sensors() -> None:
    rig = between_sensors(MANUAL)
    switches(rig.bus, AUTOMATIC)
    assert rig.wrote() == given(STARTED)
    assert rig.reaches() == given()
    rig.read(FAR)
    rig.arrives()
    assert rig.wrote() == stopped()


def test_a_switch_to_automatic_gives_the_stopping_speed_where_it_is_the_limit() -> None:
    rig = Rig(driving=MANUAL, far_clear=False)
    rig.crosses()
    rig.read(ENTRY)
    switches(rig.bus, AUTOMATIC)
    assert rig.reaches(3.0) == given(STOPPING)


def test_a_switch_to_manual_lets_a_train_run_on_to_the_arrival() -> None:
    rig = between_sensors()
    switches(rig.bus, MANUAL)
    assert rig.wrote() == []
    rig.read(FAR)
    rig.arrives()
    assert rig.wrote() == stopped()


def test_a_take_between_the_sensors_writes_nothing_and_the_arrival_writes_0() -> None:
    rig = between_sensors()
    takes(rig.bus, "single")
    assert rig.wrote() == []
    rig.read(FAR)
    rig.arrives()
    assert rig.takes_out() == stopped()
    turns(rig.bus, "single", 100)
    assert rig.takes_out() == stopped()
    # The `0` finds the train standing and writes nothing.
    turns(rig.bus, "single", 0.0)
    turns(rig.bus, "single", 100)
    assert rig.wrote() == given(STARTED)
    assert rig.reaches(10.0) == given(0.4)


def test_a_release_in_manual_stops_it_and_the_crossing_stays_outstanding() -> None:
    rig = between_sensors(MANUAL)
    takes(rig.bus, "single")
    turns(rig.bus, "single", 100)
    rig.takes_out()
    gives(rig.bus, "single")
    assert rig.takes_out() == stopped()

    switches(rig.bus, AUTOMATIC)

    assert rig.reaches() == given()


def test_a_release_in_automatic_running_keeps_the_persons_speed() -> None:
    rig = between_sensors()
    takes(rig.bus, "single")
    turns(rig.bus, "single", 100)
    rig.takes_out()
    gives(rig.bus, "single")
    assert rig.wrote() == []
    rig.read(FAR)
    rig.arrives(2.5)
    assert rig.wrote()[-1:] == stopped()
    assert rig.wrote().count(("3", 0.0)) == 1


def test_a_release_in_automatic_standing_is_given_its_limit() -> None:
    rig = between_sensors()
    takes(rig.bus, "single")
    turns(rig.bus, "single", 0.0)
    assert rig.reaches(12.0) == stopped()
    gives(rig.bus, "single")
    assert rig.wrote() == given(STARTED)
    assert rig.reaches() == given()
    rig.read(FAR)
    rig.arrives()
    assert rig.wrote() == stopped()


def test_on_after_a_cut_gives_a_train_between_its_sensors_its_speed() -> None:
    rig = between_sensors()
    rig.bus.publish(POWER_WANTED, {"power": "off"})
    rig.bus.drain()
    rig.takes_out()
    rig.bus.publish(POWER_WANTED, {"power": "on"})
    rig.bus.drain()
    assert rig.reaches() == given()
    rig.read(FAR)
    rig.arrives()
    assert rig.wrote() == stopped()


def test_a_drain_lets_a_train_between_its_sensors_run_to_the_far_sensor() -> None:
    rig = between_sensors()
    drains(rig.bus)
    assert rig.wrote() == []
    rig.read(FAR)
    rig.arrives()
    assert rig.wrote() == stopped()


def test_a_wrong_report_stops_a_train_between_its_sensors_with_the_tail_out() -> None:
    rig = Rig()
    align_reported(rig)
    move(rig.bus, "single", "wx", "t", "x", last=True)
    rig.read(ENTRY)
    rig.takes_out()
    lies(rig.bus, "20", "closed")
    assert rig.takes_out() == stopped()
    # And stays out of it: the point has moved under a train it was held for.
    rig.read(FAR, "clear")
    assert rig.wrote() == []


def align_reported(rig: Rig) -> None:
    """The way into `x` asked for, over a reported point that lies there."""
    lies(rig.bus, "20", "thrown")
    rig.bus.publish(
        "tc49/layout/align",
        {
            "connection": "wx",
            "transit": "t",
            "points": [{"addr": "20", "position": "thrown", "reported": True}],
        },
    )
    rig.bus.drain()
