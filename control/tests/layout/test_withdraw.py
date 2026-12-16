"""A move taken back where nothing has driven the train since (#1068).

A cancel landing on a move outstanding cannot end on the dispatcher's word: a
turnout usually has no detector, and a train stopped halfway across the
points looks to it like one that never left. `layout` knows the difference,
every speed a train is given passing through it, so the dispatcher asks it on
`withdraw_wanted` and it answers `move_withdrawn` where no non-zero speed has
been written for the train since it acted on the move. Otherwise it says
nothing, and the cancel waits for the sensors.
"""

from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import AUTOMATIC, MANUAL

from tc49.layout import LayoutInterface
from tests.layout.railroad import (
    NEVER_SILENT_S,
    align,
    commanded,
    energised,
    faces,
    gives,
    heard,
    move,
    reads,
    runs,
    settle,
    speeds,
    stand,
    switches,
    takes,
    turns,
    wired,
)
from tests.layout.test_arrival import (
    CLEAR,
    ENTRY,
    FAR,
    Rig,
    crossing,
    given,
    onward,
    stopped,
)

WITHDRAW_WANTED = "tc49/layout/withdraw_wanted"
MOVE_WITHDRAWN = "tc49/layout/move_withdrawn"
TO_DN = "crossover.to_dn"


def withdraws(
    bus: InProcessBus, train: str, transit: str = TO_DN, into: str = "dn_e"
) -> None:
    """The dispatcher asking for a cancelled request's move back."""
    bus.publish(WITHDRAW_WANTED, {"train": train, "transit": transit, "into": into})
    bus.drain()


def answers(bus: InProcessBus) -> list[tuple[str, Payload]]:
    """Every `move_withdrawn` from here on."""
    return heard(bus, MOVE_WITHDRAWN)


def asked(
    answered: list[tuple[str, Payload]],
) -> list[tuple[object, object, object]]:
    """Those answers as the train, the transit and the block each names."""
    return [
        (payload["train"], payload["transit"], payload["into"])
        for _topic, payload in answered
    ]


def told(bus: InProcessBus) -> list[tuple[str, Payload]]:
    """Every traction write from here on, and not the rows already standing."""
    written = commanded(bus)
    bus.drain()
    written.clear()
    return written


def granted(driving: str = MANUAL) -> InProcessBus:
    """`single` standing in `up_w`, facing the crossover, and the move over
    it granted and acted on."""
    bus, _app, _clock = wired(driving=driving)
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    align(bus, "crossover", "to_dn")
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    return bus


def test_a_granted_move_nothing_drove_is_withdrawn_and_answered() -> None:
    """`manual`, no throttle: the train stood at its signal the whole time,
    so it is back where it was and the answer goes out once."""
    bus, app, _clock = wired(driving=MANUAL)
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    align(bus, "crossover", "to_dn")
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    answered = answers(bus)
    written = told(bus)

    withdraws(bus, "single")

    assert asked(answered) == [("single", TO_DN, "dn_e")]
    assert app.position == {"single": "up_w"}
    assert speeds(written) == [("3", 0.0)]


def test_after_a_withdrawal_switching_to_automatic_writes_no_speed() -> None:
    """The move is gone, so there is nothing for `automatic` to take up: the
    #1061 case reached by a cancel rather than a placement."""
    bus = granted()
    withdraws(bus, "single")
    written = told(bus)

    switches(bus, AUTOMATIC)

    assert speeds(written) == []


def test_a_move_a_throttle_drove_and_stopped_is_not_withdrawn() -> None:
    """It reads 0.0 now, but it was given a speed after the move was acted
    on, so it may be standing on the points."""
    bus = granted()
    takes(bus, "single")
    turns(bus, "single", 100)
    turns(bus, "single", 0.0)
    answered = answers(bus)
    written = told(bus)

    withdraws(bus, "single")

    assert answered == []
    assert speeds(written) == []


def test_a_move_whose_train_stood_under_its_brake_is_withdrawn() -> None:
    """A lever raised on a standing train with the brake held gives it no
    speed (#1913)."""
    bus = granted()
    takes(bus, "single")
    turns(bus, "single", 100, braking=True)
    answered = answers(bus)

    withdraws(bus, "single")

    assert asked(answered) == [("single", TO_DN, "dn_e")]


def test_a_throttle_before_the_move_was_acted_on_does_not_count() -> None:
    """Driven means since the move was acted on: a person shunting the train
    in its block beforehand moved it nowhere the move goes."""
    bus, app, clock = wired(driving=MANUAL)
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    takes(bus, "single")
    turns(bus, "single", 100)
    runs(bus, app, clock, 1.0)
    turns(bus, "single", 0.0)
    runs(bus, app, clock, 2.2)
    align(bus, "crossover", "to_dn")
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    answered = answers(bus)
    written = told(bus)

    withdraws(bus, "single")

    assert len(answered) == 1
    # A throttle holds it, so the speed is the person's: nothing is written.
    assert speeds(written) == []


def test_a_move_held_for_its_align_is_withdrawn_and_never_acted_on() -> None:
    bus, app, _clock = wired(driving=MANUAL)
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    answered = answers(bus)

    withdraws(bus, "single")
    written = told(bus)
    align(bus, "crossover", "to_dn")

    assert len(answered) == 1
    assert speeds(written) == []
    assert app.position == {"single": "up_w"}


def test_a_withdrawal_before_the_move_is_answered_and_the_move_dropped() -> None:
    """A `withdraw_wanted` that lands before its `move` is answered, and
    the `move` dropped when it comes."""
    bus, app, _clock = wired(driving=MANUAL)
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    align(bus, "crossover", "to_dn")
    answered = answers(bus)

    withdraws(bus, "single")
    written = told(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)

    assert len(answered) == 1
    assert speeds(written) == []
    assert app.position == {"single": "up_w"}


def test_a_placement_clears_a_withdrawal_waiting_for_its_move() -> None:
    bus, app, clock = wired(sensor_silence_s=NEVER_SILENT_S)
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    align(bus, "crossover", "to_dn")
    withdraws(bus, "single")
    stand(bus, "single", "up_w")
    written = told(bus)

    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 7.5)

    assert speeds(written)[-1] == ("3", 0.12)
    assert app.position == {"single": "dn_e"}


def test_in_automatic_a_move_already_acted_on_is_not_withdrawn() -> None:
    """Acted on in `automatic`, the move was given its speed at once."""
    bus = granted(AUTOMATIC)
    answered = answers(bus)

    withdraws(bus, "single")

    assert answered == []


def test_a_withdrawal_naming_a_move_already_carried_out_is_not_answered() -> None:
    """The train has crossed and its tail cleared before the ask landed: the
    move is not coming, so nothing waits for it. A transit it has not been
    sent over is a move still to come, and is answered."""
    bus, app, clock = wired(driving=MANUAL)
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    align(bus, "crossover", "to_dn")
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    takes(bus, "single")
    turns(bus, "single", 100)
    reads(bus, "dn_e.A", "occupied")
    settle(bus, app, clock)
    reads(bus, "dn_e.B", "occupied")
    settle(bus, app, clock)
    answered = answers(bus)

    withdraws(bus, "single")
    withdraws(bus, "single", "crossover.straight", "up_e")

    assert asked(answered) == [("single", "crossover.straight", "up_e")]


def arrived(bus: InProcessBus, app: LayoutInterface, clock: Clock) -> None:
    """`single` has crossed `crossover.to_dn` from `up_w` into `dn_e` in
    `manual`, driven by a throttle that let it go once it stood."""
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    align(bus, "crossover", "to_dn")
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    takes(bus, "single")
    turns(bus, "single", 100)
    reads(bus, "dn_e.A", "occupied")
    settle(bus, app, clock)
    reads(bus, "dn_e.B", "occupied")
    settle(bus, app, clock)
    turns(bus, "single", 0.0)
    gives(bus, "single")


def test_a_withdrawal_of_the_way_back_over_a_transit_just_crossed_is_answered() -> None:
    """A transit names the way and not the direction: the move back over
    `crossover.to_dn` into `up_w` is told from the one just carried out into
    `dn_e` by the block it enters, so it is answered and its late `move`
    dropped (#1080)."""
    bus, app, clock = wired(driving=MANUAL)
    arrived(bus, app, clock)
    faces(bus, single="dn_e.A-to-B")
    align(bus, "crossover", "to_dn")
    answered = answers(bus)

    withdraws(bus, "single", TO_DN, "up_w")
    written = told(bus)
    move(bus, "single", "crossover", "to_dn", "up_w", last=True)

    assert asked(answered) == [("single", TO_DN, "up_w")]
    assert speeds(written) == []
    assert app.position == {"single": "dn_e"}


def test_a_withdrawal_into_another_block_leaves_a_held_move_held() -> None:
    bus, app, _clock = wired(driving=MANUAL)
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    answered = answers(bus)

    withdraws(bus, "single", TO_DN, "up_w")
    align(bus, "crossover", "to_dn")

    assert answered == []
    assert app.position == {"single": "dn_e"}


def test_a_withdrawal_that_cannot_be_read_is_dropped() -> None:
    bus = granted()
    answered = answers(bus)

    for payload in (
        {},
        {"train": "single"},
        {"transit": TO_DN},
        {"train": "single", "transit": TO_DN},
        {"train": "single", "transit": TO_DN, "into": 3},
        "single",
    ):
        bus.publish(WITHDRAW_WANTED, payload)  # type: ignore[arg-type]
        bus.drain()

    assert answered == []


def running(bus: InProcessBus) -> None:
    """`single` standing in `up_w`, facing the crossover, held in a throttle
    at 100 km/h in `manual`: a person driving it, the lever left there."""
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    takes(bus, "single")
    turns(bus, "single", 100)


def test_a_train_running_when_its_move_was_acted_on_is_not_withdrawn() -> None:
    """The decoder keeps the last speed it was given, so a lever left at 100 km/h
    drives the train over the points with nothing written since (#1076)."""
    bus, _app, _clock = wired(driving=MANUAL)
    running(bus)
    align(bus, "crossover", "to_dn")
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    answered = answers(bus)
    written = told(bus)

    withdraws(bus, "single")

    assert answered == []
    assert speeds(written) == []


def test_a_running_train_s_move_held_for_its_align_is_not_withdrawn() -> None:
    bus, app, _clock = wired(driving=MANUAL)
    running(bus)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    answered = answers(bus)

    withdraws(bus, "single")
    align(bus, "crossover", "to_dn")

    assert answered == []
    assert app.position == {"single": "dn_e"}


def test_a_running_train_s_withdrawal_before_its_move_is_not_answered() -> None:
    bus, app, _clock = wired(driving=MANUAL)
    running(bus)
    align(bus, "crossover", "to_dn")
    answered = answers(bus)

    withdraws(bus, "single")
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)

    assert answered == []
    assert app.position == {"single": "dn_e"}


# -- a running train short of its far sensor (#1495) --------------------------
#
# On the line of `test_arrival.py`: `layout` brought the train into `x` and is
# carrying it through on the move into `y`. A move taken back from it leaves
# the crossing into `x` the train's outstanding one again, so it stops at
# `x.B` as a train with no further grant does.

ONWARD = {"train": "single", "transit": "xy.t", "into": "y"}


def carried_through(rig: Rig) -> None:
    """The train's head in `x`, and the move on into `y` acted on."""
    rig.read(ENTRY)
    onward(rig)
    rig.takes_out()


def takes_back(rig: Rig) -> list[tuple[str, Payload]]:
    """The dispatcher asking for the move into `y` back, and every answer from
    here on, the one to this ask included."""
    answered = answers(rig.bus)
    rig.bus.publish(WITHDRAW_WANTED, ONWARD)
    rig.bus.drain()
    return answered


def test_a_running_train_short_of_its_far_sensor_gives_its_move_back() -> None:
    """Answered in the turn of the ask, with nothing written."""
    rig = crossing()
    carried_through(rig)

    answered = takes_back(rig)

    assert [payload for _topic, payload in answered] == [ONWARD]
    assert rig.wrote() == []
    assert rig.app.position["single"] == "x"


def test_a_move_taken_back_stops_the_train_at_its_far_sensor() -> None:
    rig = crossing()
    carried_through(rig)
    takes_back(rig)

    rig.read(FAR)

    rig.arrives()
    assert rig.wrote() == stopped()


def test_a_move_taken_back_slows_toward_creep_speed_at_a_stop() -> None:
    """The head is in `x`, so a `stop` at `x.B` starts its far stop, as for a
    train with no further grant: it slows from the 60 km/h it has at one
    rate, gentler than its deceleration, whose first step would write
    59.25 km/h."""
    rig = crossing()
    carried_through(rig)
    takes_back(rig)

    rig.shows({"x.B": "stop"})

    [(addr, first)] = rig.wrote()
    assert addr == "3"
    assert 0.237 < first < CLEAR
    assert 0.04 < rig.reaches(5.0)[-1][1] < first


def test_a_move_taken_back_from_a_throttle_leaves_the_speed_the_person_s() -> None:
    rig = crossing()
    takes(rig.bus, "single")
    turns(rig.bus, "single", 100)
    carried_through(rig)
    assert rig.reaches(4.0) == given(0.4)

    answered = takes_back(rig)

    assert [payload for _topic, payload in answered] == [ONWARD]
    assert rig.wrote() == []
    rig.read(FAR)
    rig.arrives(2.5)
    assert rig.wrote() == stopped()


def test_a_move_in_manual_nobody_drives_is_taken_back() -> None:
    """The move into `y` did not carry the train through, so the crossing
    into `x` is outstanding as it was, and its far sensor still stops the
    train."""
    rig = crossing()
    rig.read(ENTRY)
    switches(rig.bus, MANUAL)
    onward(rig)

    answered = takes_back(rig)

    assert [payload for _topic, payload in answered] == [ONWARD]
    assert rig.wrote() == []
    rig.read(FAR)
    rig.arrives()
    assert rig.wrote() == stopped()


def test_a_new_move_after_a_take_back_carries_the_train_through() -> None:
    """Past `x.B` the train is not stopped: it runs on at the 60 km/h of
    `y`, and nothing is written."""
    rig = crossing()
    carried_through(rig)
    assert len(takes_back(rig)) == 1

    rig.crosses("y")
    rig.read(FAR)
    rig.read("y.A")

    assert rig.reaches(2.0) == []
    rig.read("y.B")
    rig.arrives()
    assert rig.wrote() == stopped()


def test_no_take_back_once_the_far_sensor_has_reported_since_the_head_came_in() -> None:
    """One report, before it has stood: the head may be past it."""
    rig = crossing()
    carried_through(rig)
    reads(rig.bus, FAR, "occupied")

    answered = takes_back(rig)

    assert answered == []
    assert rig.app.position["single"] == "y"


def test_a_far_sensor_report_before_the_head_came_in_does_not_count() -> None:
    """The head came in after it, so it was not the train."""
    rig = crossing()
    reads(rig.bus, FAR, "occupied")
    reads(rig.bus, FAR, "clear")
    carried_through(rig)

    answered = takes_back(rig)

    assert [payload for _topic, payload in answered] == [ONWARD]


def test_no_take_back_where_the_far_sensor_read_as_the_head_came_in() -> None:
    """`x.B` already read `occupied` when the head came into `x`, so it has
    read since the head came in."""
    rig = crossing()
    rig.read(FAR)
    carried_through(rig)
    rig.runs(6.0)

    answered = takes_back(rig)

    assert answered == []
    assert rig.app.position["single"] == "y"


def test_no_take_back_with_the_far_sensor_unknown() -> None:
    rig = crossing()
    carried_through(rig)
    rig.unknown(FAR)

    answered = takes_back(rig)

    assert answered == []
    assert rig.app.position["single"] == "y"


def test_no_take_back_from_a_train_layout_did_not_bring_into_its_block() -> None:
    """Placed in `x`, it has no crossing into it: nothing says where in `x`
    its head is."""
    rig = Rig()
    stand(rig.bus, "single", "x")
    onward(rig)
    rig.runs(6.0)
    assert rig.app.position["single"] == "y"

    answered = takes_back(rig)

    assert answered == []
    assert rig.app.position["single"] == "y"


def test_no_take_back_with_the_head_in_the_next_block() -> None:
    """`x.B` has read, so the head is past it."""
    rig = crossing()
    carried_through(rig)
    rig.read(FAR)
    rig.read("y.A")

    answered = takes_back(rig)

    assert answered == []
    assert rig.app.position["single"] == "y"


def test_no_take_back_of_a_move_out_by_the_end_the_train_came_in_at() -> None:
    """Turned round in `x` and driven back into `w`: its head is not known to
    be short of `x.A`, and `x.B` is not where it stops."""
    rig = crossing()
    rig.read(ENTRY)
    takes(rig.bus, "single")
    turns(rig.bus, "single", 100)
    rig.runs(4.0)
    faces(rig.bus, single="x.B-to-A")
    rig.backs()
    rig.bus.drain()
    answered = answers(rig.bus)

    rig.bus.publish(
        WITHDRAW_WANTED, {"train": "single", "transit": "wx.t", "into": "w"}
    )
    rig.bus.drain()

    assert answered == []
    assert rig.app.position["single"] == "w"
