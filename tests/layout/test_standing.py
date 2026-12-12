"""A train stands for its far sensor until that sensor has read `clear` for
the clear hold, which gives a train this app drives its speed back
(rails49/.github#88). A train this app drives stands so where its head came
in while that sensor's `occupied` had stood (#1492); a train a throttle holds
from the sensor's first `occupied` report (#1689). A far sensor's `occupied`
count that runs gives a train this app drives no stop: where it stands with
the head in, that is the arrival (#1687).

Run on the line of `test_arrival.py`: a train crossing into `x` comes in at
`x.A`, the entry sensor, and stops at `x.B`, the far sensor. The confirm time
is 0.3 s and the clear hold 1 s.
"""

from dataclasses import replace

from tc49.lib.inventory import AUTOMATIC, MANUAL
from tc49.lib.roster import Colour, Coupled, Roster, Train
from tests.layout.railroad import (
    POWER_WANTED,
    UNKNOWN_SENSORS,
    faces,
    gives,
    heard,
    levels,
    loco,
    reads,
    settle,
    switches,
    takes,
    turns,
)
from tests.layout.test_arrival import (
    ENTRY,
    FAR,
    STARTED,
    Rig,
    between_sensors,
    crossing,
    given,
    onward,
    stopped,
)


def passes(rig: Rig, seconds: float) -> None:
    settle(rig.bus, rig.app, rig.clock, after=seconds)


SLOW_KMH = 5
SLOW = 0.02
"""The maximum speed of `standing`'s train, in scale km/h, and what that
writes once reached. It is the train's limit wherever it runs."""


def slow() -> Roster:
    """The bench's `single`, one locomotive at address `3`, with maximum speed
    `SLOW_KMH`."""
    engine = replace(loco("3"), max_speed=SLOW_KMH)
    return Roster("bench", {"single": Train((Coupled(engine),), colour=Colour.ORANGE)})


def standing() -> Rig:
    """A train run into `x` at 5 km/h and stopped as its head came in, its
    far sensor's `occupied` having stood before: that reading is not the
    train, and will not report it (`_blocked`, #1492). The entry sensor's
    `occupied` has stood since, and the train stands for its far sensor. The
    clock is at zero after the stop."""
    rig = Rig(roster=slow())
    rig.crosses()
    rig.runs(1.0)
    rig.read(FAR)
    rig.takes_out()
    reads(rig.bus, ENTRY, "occupied")
    assert rig.takes_out() == stopped()
    rig.settle()
    rig.clock.now = 0.0
    return rig


def powers(rig: Rig, word: str) -> None:
    rig.bus.publish(POWER_WANTED, {"power": word})
    rig.bus.drain()


# -- nothing gives a standing train a speed -------------------------------------


def test_on_after_a_cut_gives_a_standing_train_no_speed() -> None:
    rig = standing()
    powers(rig, "off")
    rig.takes_out()

    powers(rig, "on")

    assert rig.wrote() == []


def test_a_switch_to_automatic_gives_a_standing_train_no_speed() -> None:
    rig = standing()
    switches(rig.bus, MANUAL)

    switches(rig.bus, AUTOMATIC)

    assert rig.wrote() == []


def test_a_sensor_coming_back_gives_a_train_its_speed_with_the_far_count_running() -> (
    None
):
    """Both sensors listed, so the train is stopped for that. The entry sensor
    then reads occupied, which gives such a train its speed, though its far
    sensor has reported `occupied` since. That `occupied` standing with the
    head in is the arrival, which stops it."""
    rig = crossing()
    rig.unknown(ENTRY, FAR)
    assert rig.takes_out() == stopped()

    reads(rig.bus, ENTRY, "occupied")
    passes(rig, 0.1)
    reads(rig.bus, FAR, "occupied")
    passes(rig, 0.2)
    assert rig.takes_out() == given(STARTED)

    passes(rig, 0.1)
    assert rig.wrote() == stopped()


# -- the clear that stands -----------------------------------------------------


def test_in_manual_a_clear_that_stands_gives_nothing() -> None:
    rig = standing()
    switches(rig.bus, MANUAL)

    rig.read(FAR, "clear")
    assert rig.wrote() == []

    # It stands for its far sensor no longer, so a switch drives it on.
    switches(rig.bus, AUTOMATIC)
    assert rig.wrote() == given(STARTED)
    assert rig.reaches() == given(SLOW)


def test_with_the_power_off_a_clear_that_stands_gives_nothing() -> None:
    rig = standing()
    powers(rig, "off")
    rig.takes_out()

    rig.read(FAR, "clear")
    assert rig.wrote() == []

    powers(rig, "on")
    assert rig.wrote() == given(STARTED)
    assert rig.reaches() == given(SLOW)


def test_a_far_sensor_listed_unknown_comes_off_the_list_by_the_clear_that_stands() -> (
    None
):
    """So a train is never given its speed back into a block with both sensors
    unknown: the `clear` that ends its standing is a sensor reporting."""
    rig = standing()
    listed = heard(rig.bus, UNKNOWN_SENSORS)
    reads(rig.bus, FAR, "clear")
    for end in (ENTRY, FAR):
        reads(rig.bus, end, "unknown", "a test")
    passes(rig, 0.3)
    assert [row["sensor"] for row in listed[-1][1]["sensors"]] == [ENTRY, FAR]
    assert rig.takes_out() == stopped()

    passes(rig, 0.7)

    assert [row["sensor"] for row in listed[-1][1]["sensors"]] == [ENTRY]
    assert rig.wrote() == given(STARTED)
    assert rig.reaches() == given(SLOW)


# -- who drives ---------------------------------------------------------------


def test_a_train_nobody_drives_is_written_nothing_on_the_first_report() -> None:
    rig = Rig(driving=MANUAL)
    rig.crosses()
    reads(rig.bus, ENTRY, "occupied")

    reads(rig.bus, FAR, "occupied")

    assert rig.wrote() == []


def test_a_train_a_throttle_holds_is_stopped_on_the_first_report_too() -> None:
    rig = between_sensors()
    takes(rig.bus, "single")
    turns(rig.bus, "single", 100)
    rig.takes_out()

    reads(rig.bus, FAR, "occupied")
    assert rig.takes_out() == stopped()

    # The arrival writes no second `0.0`.
    passes(rig, 0.3)
    assert rig.wrote() == []


# -- a count already running ------------------------------------------------------


def test_a_move_acted_on_while_the_far_count_runs_gives_the_train_its_speed() -> None:
    rig = Rig()
    reads(rig.bus, FAR, "occupied")

    rig.crosses()

    assert rig.wrote() == given(STARTED)
    assert rig.app.position["single"] == "x"


def test_that_move_does_not_end_when_the_occupied_has_stood() -> None:
    """The head is not in, so the reading is not the train's and ends nothing
    (#1492): the train runs on to its speed."""
    rig = Rig()
    settled = levels(rig.bus)
    reads(rig.bus, FAR, "occupied")
    rig.crosses()

    passes(rig, 0.3)
    assert settled == [(FAR, "occupied")]
    assert ("3", 0.0) not in rig.wrote()
    assert rig.reaches() == given()


def test_a_train_taken_up_while_the_far_count_runs_is_given_its_speed() -> None:
    """In `manual` the first report wrote nothing, nobody driving the train.
    The switch makes it this app's with the count running, and gives it its
    speed like any other."""
    rig = Rig(driving=MANUAL)
    rig.crosses()
    reads(rig.bus, FAR, "occupied")

    switches(rig.bus, AUTOMATIC)

    assert rig.wrote() == given(STARTED)
    assert rig.reaches() == given()


def test_a_running_train_sent_on_while_the_next_far_count_runs_is_not_stopped() -> None:
    """Its head is not in `y`, so that count standing is no arrival
    either."""
    rig = crossing()
    reads(rig.bus, "y.B", "occupied")

    onward(rig)
    rig.arrives()

    assert rig.app.position["single"] == "y"
    assert ("3", 0.0) not in rig.wrote()


# -- a further move while it stands ---------------------------------------------


def test_a_further_move_onward_while_it_stands_is_acted_on_at_once() -> None:
    rig = standing()

    onward(rig)
    assert rig.wrote() == given(STARTED)

    # The far sensor it stood for ends nothing more, whichever way it goes:
    # the train goes on up to its speed and is not stopped.
    passes(rig, 0.3)
    rig.read(FAR, "clear")
    rig.runs(6.0)
    assert rig.wrote()[-1:] == given(SLOW)
    assert ("3", 0.0) not in rig.wrote()


def test_a_move_back_out_while_it_stands_is_acted_on_at_once() -> None:
    """After an arrival a move back through the entry end is not held, the
    train having stopped. Standing for its far sensor it has stopped too."""
    rig = standing()
    faces(rig.bus, single="x.A-to-B")

    rig.backs()
    assert rig.wrote() == given(-STARTED)
    assert rig.app.position["single"] == "w"

    passes(rig, 0.3)
    rig.read(FAR, "clear")
    rig.runs(6.0)
    assert rig.wrote()[-1:] == given(-SLOW)
    assert ("3", 0.0) not in rig.wrote()


# -- a throttle taking a standing train -------------------------------------------


def test_a_standing_train_released_standing_is_given_no_speed() -> None:
    rig = standing()
    takes(rig.bus, "single")

    gives(rig.bus, "single")
    assert rig.wrote() == []

    rig.read(FAR, "clear")
    assert rig.wrote() == given(STARTED)
    assert rig.reaches() == given(SLOW)


def test_a_standing_train_a_person_drove_on_and_released_keeps_their_speed() -> None:
    """Released running, it stands for its far sensor no longer: the `clear`
    that then stands gives it nothing, and the person's 3 km/h, below its
    limit, is kept (ADR-0081)."""
    rig = standing()
    reads(rig.bus, FAR, "clear")
    takes(rig.bus, "single")
    turns(rig.bus, "single", 3)
    gives(rig.bus, "single")
    assert rig.takes_out() == given(STARTED)

    passes(rig, 1.0)

    assert rig.reaches(10.0) == given(0.012)


def test_one_a_person_drove_on_and_stopped_still_stands_on_release() -> None:
    """The person's speed did not end its standing for the far sensor, which
    has said `clear` since: released at `0` it is given its speed limit when
    that `clear` has stood for the clear hold. The lever's `0` is reached a
    tenth of a second after it is sent."""
    rig = standing()
    reads(rig.bus, FAR, "clear")
    takes(rig.bus, "single")
    turns(rig.bus, "single", 100)
    turns(rig.bus, "single", 0.0)
    rig.runs(0.1)
    assert rig.takes_out() == given(STARTED) + stopped()

    gives(rig.bus, "single")
    passes(rig, 0.85)
    assert rig.wrote() == []

    passes(rig, 0.05)
    assert rig.wrote() == given(STARTED)
    assert rig.reaches() == given(SLOW)


def test_the_same_with_the_far_sensor_still_reading_occupied_stands_again() -> None:
    rig = standing()
    takes(rig.bus, "single")
    turns(rig.bus, "single", 100)
    turns(rig.bus, "single", 0.0)
    rig.runs(0.1)
    assert rig.takes_out() == given(STARTED) + stopped()

    gives(rig.bus, "single")
    assert rig.wrote() == []

    rig.read(FAR, "clear")
    assert rig.wrote() == given(STARTED)
    assert rig.reaches() == given(SLOW)
