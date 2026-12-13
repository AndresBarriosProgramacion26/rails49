"""A wrong report of a reported point stops the train (ADR-0097, decision 7,
#1107).

A point whose address is reported lies where `device/point` says. The
dispatcher sends the `move` only once the transit is on `state/set`, the
point saying the position its `align` asked for (#1425), so `layout` holds
the `move` for no report (#1432). From the move until the entry sensor has
read occupied then clear, the train being past the points, a report of the
other position stops the train, as an arrival does (#1110, #1169).

The bench railroad's `to_dn` throws `12` and `13`; here `12` is reported.
"""

from tc49.layout import LayoutInterface
from tc49.lib.bus import InProcessBus, Payload
from tc49.lib.clock import Clock
from tests.layout.railroad import (
    align,
    commanded,
    energised,
    faces,
    lies,
    move,
    reads,
    runs,
    settle,
    speeds,
    stand,
    takes,
    turns,
    unhurried,
    wired,
)


def ready() -> tuple[InProcessBus, LayoutInterface, Clock]:
    """A live railroad with `single` standing in `up_w` facing nose-first
    over `to_dn`, and the way over the crossover asked for with `12`
    reported. No sensor and no throttle goes silent, so a speed is
    read after its steps (`runs`)."""
    bus, app, clock = unhurried()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    align(bus, "crossover", "to_dn", reported=("12",))
    return bus, app, clock


def test_a_move_over_a_reported_point_is_not_held_for_its_report() -> None:
    """The dispatcher sends the `move` once the transit is on `state/set`
    (#1425), so `layout` holds it for no report (#1432)."""
    bus, app, clock = ready()
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 15.0)

    assert speeds(written)[-1] == ("3", 0.12)
    assert app.position == {"single": "dn_e"}


def test_a_first_report_of_the_other_position_stops_the_train() -> None:
    bus, app, clock = ready()
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 15.0)
    lies(bus, "12", "closed")

    assert speeds(written)[-2:] == [("3", 0.12), ("3", 0.0)]


def test_a_point_already_reporting_the_position_lets_the_move_through() -> None:
    """The report came before the `align`: the point already lay where the
    way wants it."""
    bus, app, clock = unhurried()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    lies(bus, "12", "thrown")
    align(bus, "crossover", "to_dn", reported=("12",))
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 15.0)

    assert speeds(written)[-1] == ("3", 0.12)


def test_a_report_of_a_point_not_reported_is_not_waited_for() -> None:
    """`13` is on the way and not reported: `wanted/point` stands for where
    it lies, and what `device/point` says of it holds nothing."""
    bus, app, clock = unhurried()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    lies(bus, "13", "closed")
    align(bus, "crossover", "to_dn")
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 15.0)

    assert speeds(written)[-1] == ("3", 0.12)


def test_a_throw_by_hand_waits_for_nothing_and_authorises_nothing() -> None:
    """An `align` naming no transit writes its point and is done: no move is
    let through by it, and the report that follows lets through none."""
    bus, app, _clock = wired()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    bus.publish(
        "tc49/layout/align",
        {
            "connection": None,
            "transit": None,
            "points": [{"addr": "12", "position": "thrown", "reported": True}],
        },
    )
    bus.drain()
    lies(bus, "12", "thrown")

    assert speeds(written) == []
    assert app.position == {"single": "up_w"}


def test_a_wrong_report_after_departure_stops_the_train() -> None:
    bus, app, clock = ready()
    lies(bus, "12", "thrown")
    written = commanded(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 15.0)
    lies(bus, "12", "closed")

    assert speeds(written)[-2:] == [("3", 0.12), ("3", 0.0)]


def test_a_wrong_report_after_the_arrival_still_stops_the_train() -> None:
    """At the arrival the train's tail may still be over the points: until
    the block it left reads clear, a wrong report is written `0.0` again,
    over whatever a throttle has given it since."""
    bus, app, clock = ready()
    lies(bus, "12", "thrown")
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    reads(bus, "dn_e.A", "occupied")
    settle(bus, app, clock)
    takes(bus, "single")
    faces(bus, single="dn_e.A-to-B")
    written = commanded(bus)
    turns(bus, "single", 75)
    runs(bus, app, clock, 7.5)
    lies(bus, "12", "closed")

    assert speeds(written)[-2:] == [("3", 0.3), ("3", 0.0)]


def test_a_repeated_wrong_report_does_not_stop_the_train_again() -> None:
    """A throttle may drive the train on (ADR-0081): nothing holds it
    against one, so the same report heard again writes nothing."""
    bus, app, clock = ready()
    lies(bus, "12", "thrown")
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    reads(bus, "dn_e.A", "occupied")
    settle(bus, app, clock)
    takes(bus, "single")
    faces(bus, single="dn_e.A-to-B")
    lies(bus, "12", "closed")
    written = commanded(bus)
    turns(bus, "single", 75)
    runs(bus, app, clock, 7.5)
    lies(bus, "12", "closed")

    assert speeds(written)[-1] == ("3", 0.3)


def test_a_train_stopped_by_a_wrong_report_is_not_given_a_speed_again() -> None:
    """Stopped as at an arrival, its move gives no speed any more: the `on`
    after a cut does not drive the train on over the point."""
    bus, _app, _clock = ready()
    lies(bus, "12", "thrown")
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    lies(bus, "12", "closed")
    bus.publish("tc49/layout/power_wanted", {"power": "off"})
    bus.drain()
    written = commanded(bus)
    bus.publish("tc49/layout/power_wanted", {"power": "on"})
    bus.drain()

    assert [speed for _addr, speed in speeds(written) if speed != 0.0] == []


def test_a_wrong_report_after_the_block_left_reads_clear_writes_nothing() -> None:
    bus, app, clock = ready()
    written = commanded(bus)
    lies(bus, "12", "thrown")
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    reads(bus, "up_w.B", "occupied")
    settle(bus, app, clock)
    reads(bus, "dn_e.A", "occupied")
    settle(bus, app, clock)
    reads(bus, "dn_e.B", "occupied")
    settle(bus, app, clock)
    since = len(written)
    lies(bus, "12", "closed")

    assert speeds(written)[since:] == []


def test_the_next_move_over_the_transit_is_checked_against_its_own_align() -> None:
    """Each `align` is one crossing (#305), and its reported points are its
    own: the next crossing is stopped by a report of the position the first
    asked for, when its own `align` asked another."""
    bus, app, clock = ready()
    written = commanded(bus)
    lies(bus, "12", "thrown")
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    reads(bus, "dn_e.A", "occupied")
    settle(bus, app, clock)
    reads(bus, "dn_e.B", "occupied")
    settle(bus, app, clock)
    stand(bus, "single", "up_w")
    bus.publish(
        "tc49/layout/align",
        {
            "connection": "crossover",
            "transit": "to_dn",
            "points": [{"addr": "12", "position": "closed", "reported": True}],
        },
    )
    bus.drain()
    lies(bus, "12", "closed")
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 15.0)
    lies(bus, "12", "thrown")

    assert speeds(written)[-2:] == [("3", 0.12), ("3", 0.0)]
    assert app.position == {"single": "dn_e"}


def new_writes(bus: InProcessBus) -> list[tuple[str, Payload]]:
    """Every traction write from here on, without the rows already retained."""
    written = commanded(bus)
    bus.drain()
    written.clear()
    return written


def leaves(bus: InProcessBus, app: LayoutInterface, clock: Clock) -> None:
    """`up_w`'s own detectors reading clear."""
    reads(bus, "up_w.A", "clear")
    reads(bus, "up_w.B", "clear")
    settle(bus, app, clock)


def departed() -> tuple[InProcessBus, LayoutInterface, Clock]:
    """`single` over `to_dn` with `12` reporting the way, from `up_w` read
    occupied at both ends: neither in its block nor read clear behind."""
    bus, app, clock = ready()
    reads(bus, "up_w.A", "occupied")
    reads(bus, "up_w.B", "occupied")
    settle(bus, app, clock)
    lies(bus, "12", "thrown")
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    return bus, app, clock


def head_in(bus: InProcessBus, app: LayoutInterface, clock: Clock) -> None:
    """`dn_e`'s entry sensor reading occupied: the head past the points."""
    reads(bus, "dn_e.A", "occupied")
    settle(bus, app, clock)


def tail_in(bus: InProcessBus, app: LayoutInterface, clock: Clock) -> None:
    """The same sensor then reading clear: the tail past them too."""
    head_in(bus, app, clock)
    reads(bus, "dn_e.A", "clear")
    settle(bus, app, clock)


def test_a_wrong_report_with_only_the_head_in_stops_the_train() -> None:
    """The tail may still be on the point (#1169)."""
    bus, app, clock = departed()
    head_in(bus, app, clock)
    written = new_writes(bus)
    lies(bus, "12", "closed")

    assert speeds(written) == [("3", 0.0)]


def test_a_wrong_report_with_the_tail_in_stops_nothing_though_the_origin_reads_on() -> (
    None
):
    """The entry sensor having read occupied then clear, the train is past the
    point, with the block it left not yet read clear (#1169)."""
    bus, app, clock = departed()
    tail_in(bus, app, clock)
    written = new_writes(bus)
    lies(bus, "12", "closed")

    assert speeds(written) == []


def test_a_wrong_report_after_the_tail_is_in_then_clear_behind_writes_nothing() -> None:
    """The dispatcher frees the transit on the readings behind (ADR-0077), so
    another route or a hand throw may move the point now (#1110)."""
    bus, app, clock = departed()
    tail_in(bus, app, clock)
    leaves(bus, app, clock)
    written = new_writes(bus)
    lies(bus, "12", "closed")

    assert speeds(written) == []


def test_a_short_train_read_clear_behind_is_stopped_until_its_tail_is_in() -> None:
    """Still on the points, and the dispatcher still holds them."""
    bus, app, clock = departed()
    leaves(bus, app, clock)
    written = new_writes(bus)
    lies(bus, "12", "closed")

    assert speeds(written) == [("3", 0.0)]


def test_a_wrong_report_after_clear_behind_then_the_tail_in_writes_nothing() -> None:
    bus, app, clock = departed()
    leaves(bus, app, clock)
    tail_in(bus, app, clock)
    written = new_writes(bus)
    lies(bus, "12", "closed")

    assert speeds(written) == []


def test_a_block_left_read_clear_before_the_move_does_not_count() -> None:
    """Only the entry sensor says the train is past the points, so a block
    read clear before it left says nothing of them (#1169)."""
    bus, app, clock = ready()
    reads(bus, "up_w.A", "occupied")
    settle(bus, app, clock)
    reads(bus, "up_w.A", "clear")
    settle(bus, app, clock)
    lies(bus, "12", "thrown")
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    head_in(bus, app, clock)
    written = new_writes(bus)
    lies(bus, "12", "closed")

    assert speeds(written) == [("3", 0.0)]


def test_the_block_left_read_occupied_again_does_not_check_the_point_again() -> None:
    """The next train entering it is not this train's tail."""
    bus, app, clock = departed()
    tail_in(bus, app, clock)
    leaves(bus, app, clock)
    reads(bus, "up_w.A", "occupied")
    reads(bus, "up_w.B", "occupied")
    settle(bus, app, clock)
    written = new_writes(bus)
    lies(bus, "12", "closed")

    assert speeds(written) == []


def test_a_wrong_report_of_a_freed_point_leaves_the_next_move_running() -> None:
    """The bench has no other way out of `dn_e`, so `single` backs out over
    `to_dn` on an `align` reporting nothing, standing for a move elsewhere:
    the point it crossed before moves under no train it is checked for."""
    bus, app, clock = departed()
    tail_in(bus, app, clock)
    reads(bus, "dn_e.B", "occupied")
    settle(bus, app, clock)
    leaves(bus, app, clock)
    faces(bus, single="dn_e.B-to-A")
    align(bus, "crossover", "to_dn")
    written = new_writes(bus)
    move(bus, "single", "crossover", "to_dn", "up_w", last=True)
    runs(bus, app, clock, 10.0)
    lies(bus, "12", "closed")

    assert speeds(written)[-1] == ("3", 0.12)
