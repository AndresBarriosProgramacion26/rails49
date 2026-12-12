"""`LayoutInterface.due()`: the run-clock reading at which the next count comes
due, which is when the loop that owns the app has to call `settle()` next
(rails49/control#1461).

The confirm time is 0.3 s and the clear hold 1 s unless a test sets them.
"""

from dataclasses import replace

import pytest

from tc49.lib.roster import Colour, Coupled, Roster, Train
from tests.layout.railroad import (
    SETTINGS_WANTED,
    elapse,
    loco,
    reads,
    runs,
    settle,
    wired,
)
from tests.layout.test_arrival import ENTRY, FAR, Rig, given

FIRST_STEP = 0.002
"""What the first step of a start writes: 0.5 km/h over the 250 km/h assumed
at full."""

END = "up_w.A"
OTHER = "up_w.B"


def slow() -> Roster:
    """`slow`, one locomotive at address `3` with maximum speed 5 km/h."""
    engine = replace(loco("3"), max_speed=5)
    return Roster("bench", {"slow": Train((Coupled(engine),), colour=Colour.ORANGE)})


def test_with_no_count_running_nothing_is_due() -> None:
    _bus, app, _clock = wired()

    assert app.due() is None


def test_an_occupied_count_is_due_when_the_confirm_time_ends() -> None:
    bus, app, clock = wired()
    elapse(clock, 2.0)

    reads(bus, END, "occupied")

    assert app.due() == 2.3


def test_a_clear_count_is_due_when_the_clear_hold_ends() -> None:
    bus, app, clock = wired()
    reads(bus, END, "occupied")
    settle(bus, app, clock, after=0.5)

    reads(bus, END, "clear")

    assert app.due() == 1.5


def test_of_two_counts_the_sooner_is_due() -> None:
    """A `clear` counting since 0.5 is due at 1.5 and an `occupied` counting
    since 1.0 at 1.3."""
    bus, app, clock = wired()
    reads(bus, END, "occupied")
    settle(bus, app, clock, after=0.5)
    reads(bus, END, "clear")
    elapse(clock, 0.5)

    reads(bus, OTHER, "occupied")

    assert app.due() == 1.3


def test_a_changed_setting_moves_what_is_due() -> None:
    bus, app, clock = wired()
    elapse(clock, 2.0)
    reads(bus, END, "occupied")

    bus.publish(SETTINGS_WANTED, {"confirm_time": 1.5})
    bus.drain()

    assert app.due() == 3.5


def test_an_unknown_report_is_due_when_the_confirm_time_ends() -> None:
    bus, app, clock = wired()
    elapse(clock, 2.0)

    reads(bus, END, "unknown", "a test")

    assert app.due() == 2.3


def test_a_standing_trains_speed_is_due_back_when_the_clear_hold_ends() -> None:
    """The far sensor's `occupied` stood before the head came in, so the
    entry report stopped the train. The far sensor's `clear` gives it its
    speed back once it has stood (rails49/control#1459), and the next step of
    that speed is due a tenth of a second later."""
    rig = Rig(train="slow", roster=slow())
    rig.crosses()
    rig.runs(1.0)
    rig.read(FAR)
    reads(rig.bus, ENTRY, "occupied")
    assert rig.wrote()[-1:] == [("3", 0.0)]
    rig.clock.now = 0.0

    reads(rig.bus, FAR, "clear")

    assert rig.app.due() == 1.0
    rig.takes_out()
    settle(rig.bus, rig.app, rig.clock, after=1.0)
    assert rig.wrote() == given(FIRST_STEP)
    assert rig.app.due() == pytest.approx(1.1)


# -- a speed changing under momentum (rails49/.github#90) ----------------------


def test_a_speed_changing_is_due_its_next_step_a_tenth_after_the_last_was_due() -> None:
    """The call at 2.25 comes 0.15 s late for the step due at 2.1, so the
    next is due at 2.2, already past, and the one after at 2.3."""
    rig = Rig()
    elapse(rig.clock, 2.0)

    rig.crosses()
    assert rig.app.due() == 2.1

    settle(rig.bus, rig.app, rig.clock, after=0.25)
    assert rig.app.due() == 2.2
    settle(rig.bus, rig.app, rig.clock, after=0.0)
    assert rig.app.due() == pytest.approx(2.3)


def test_a_count_due_sooner_than_the_next_step_is_what_is_due() -> None:
    rig = Rig()
    rig.bus.publish(SETTINGS_WANTED, {"confirm_time": 0.05})
    rig.bus.drain()
    elapse(rig.clock, 2.0)
    rig.crosses()

    reads(rig.bus, ENTRY, "occupied")

    assert rig.app.due() == 2.05


def test_a_speed_that_has_been_reached_leaves_nothing_due() -> None:
    """The 30 km/h of a far signal at `stop`, reached 3 s after the start."""
    rig = Rig(far_clear=False)
    rig.crosses()
    assert rig.app.due() == 0.1

    runs(rig.bus, rig.app, rig.clock, 3.0)

    assert rig.wrote()[-1:] == [("3", 0.12)]
    assert rig.app.due() is None
