"""The railroad's driving mode, and what changing it is worth on the rails
(ADR-0079).

The railroad is `manual` or `automatic`, and comes up `manual`. The dispatcher
routes the same in both, so a granted move throws its points, passes the
near-end check and is recorded either way. What the mode decides is who drives
a train no throttle holds: this app in `automatic`, on the speed limit, and
nobody in `manual`, where the train stands at its signal until a throttle
takes it.
"""

from bus.bus import InProcessBus, Payload
from bus.inventory import AUTOMATIC, MANUAL

from tests.layout.railroad import (
    DRIVING,
    DRIVING_WANTED,
    POWER_WANTED,
    align,
    arrives,
    build,
    commanded,
    drains,
    energised,
    faces,
    heard,
    move,
    moves,
    reads,
    runs,
    settle,
    speeds,
    stand,
    switches,
    takes,
    turns,
    unhurried,
    wired,
)


def modes(said: list[tuple[str, Payload]]) -> list[str]:
    """Every value `state/driving` carried, as the word it carries."""
    return [str(payload["driving"]) for _topic, payload in said]


def granted(bus: InProcessBus, train: str) -> None:
    """The move into `dn_e`. No end shows anything but `stop`, so the train
    runs at 30 km/h, the stopping speed of a block that gives none, in both
    blocks, and the head coming in changes no speed (#1659)."""
    align(bus, "crossover", "to_dn")
    move(bus, train, "crossover", "to_dn", "dn_e", last=True)


def powers(bus: InProcessBus, word: str) -> None:
    """A person's press of the power buttons."""
    bus.publish(POWER_WANTED, {"power": word})
    bus.drain()


def test_a_switch_is_stated_on_the_row() -> None:
    bus, _app = build(driving=MANUAL)
    said = heard(bus, DRIVING)
    switches(bus, AUTOMATIC)
    switches(bus, MANUAL)

    assert modes(said) == ["manual", "automatic", "manual"]


def test_a_switch_to_the_mode_already_held_says_nothing() -> None:
    bus, _app = build(driving=MANUAL)
    said = heard(bus, DRIVING)
    switches(bus, MANUAL)

    assert modes(said) == ["manual"]


def test_a_switch_is_accepted_at_any_power() -> None:
    """The railroad comes up dark, and the mode is a person's choice about who
    drives, not a command to the track."""
    bus, _app = build(driving=MANUAL)
    said = heard(bus, DRIVING)
    switches(bus, AUTOMATIC)

    assert modes(said) == ["manual", "automatic"]


def test_a_switch_that_cannot_be_read_is_dropped() -> None:
    bus, _app = build(driving=MANUAL)
    said = heard(bus, DRIVING)
    for payload in ({}, {"driving": "Automatic"}, {"driving": None}):
        bus.publish(DRIVING_WANTED, payload)
        bus.drain()

    assert modes(said) == ["manual"]


def test_a_granted_move_in_manual_writes_no_traction_for_an_untaken_train() -> None:
    """The route is not the driving: the points still throw, the near-end check
    still passes and the crossing is still recorded, and nobody writes the
    wheels. The train stands at its signal until a throttle takes it."""
    bus, app = build(driving=MANUAL)
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    thrown = heard(bus, "tc49/layout/state/wanted/point/#")
    written = commanded(bus)
    granted(bus, "single")

    assert [payload["addr"] for _topic, payload in thrown] == ["12", "13"]
    assert speeds(written) == []
    assert app.position == {"single": "dn_e"}


def test_a_granted_move_in_manual_needs_no_facing() -> None:
    """The refusal exists because a sign cannot be guessed, and there is no
    sign to compose here: nothing is being written."""
    bus, app = build(driving=MANUAL)
    energised(bus)
    stand(bus, "single", "up_w")
    written = commanded(bus)
    granted(bus, "single")

    assert speeds(written) == []
    assert app.position == {"single": "dn_e"}


def test_a_train_nobody_drove_is_told_nothing_on_arrival() -> None:
    """It was never told to run, so it is not told to stand."""
    bus, app, clock = wired(driving=MANUAL)
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    written = commanded(bus)
    granted(bus, "single")

    reads(bus, "dn_e.A", "occupied")
    settle(bus, app, clock)

    assert speeds(written) == []


def test_a_throttle_taking_the_standing_train_in_manual_drives_its_move() -> None:
    """The grant waits for a person: the throttle that takes the train drives
    the move the dispatcher already granted."""
    bus, app, clock = unhurried(MANUAL)
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    written = commanded(bus)
    granted(bus, "single")
    takes(bus, "single")
    turns(bus, "single", 100)
    runs(bus, app, clock, 10.0)

    assert speeds(written)[-1] == ("3", 0.4)


def test_to_manual_a_train_this_app_is_driving_finishes_its_move() -> None:
    """Nothing is written on the switch: the train runs on into the block it
    was granted, is stopped there on arrival as it would have been, and its
    next grant writes nothing (ADR-0079, decision 8)."""
    bus, app, clock = unhurried()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    written = commanded(bus)
    granted(bus, "single")
    switches(bus, MANUAL)
    runs(bus, app, clock, 15.0)
    assert speeds(written)[-1] == ("3", 0.12)

    reads(bus, "dn_e.A", "occupied")
    reads(bus, "dn_e.B", "occupied")
    settle(bus, app, clock)
    arrives(bus, app, clock, 3.5)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    granted(bus, "single")

    said = speeds(written)
    assert said[-1] == ("3", 0.0)
    assert 0.04 < said[-2][1] < 0.12


def test_to_automatic_a_train_with_a_move_and_no_throttle_gets_its_limit() -> None:
    """The train standing at its signal in `manual` carries on: it is given
    its speed limit, and stopped on arrival."""
    bus, app, clock = unhurried(MANUAL)
    energised(bus)
    stand(bus, "topped", "up_w")
    faces(bus, topped="up_w.A-to-B")
    written = commanded(bus)
    granted(bus, "topped")
    assert speeds(written) == []

    switches(bus, AUTOMATIC)
    runs(bus, app, clock, 15.0)
    assert speeds(written)[-2:] == [("8", 0.12), ("4", -0.12)]

    reads(bus, "dn_e.A", "occupied")
    reads(bus, "dn_e.B", "occupied")
    settle(bus, app, clock)
    arrives(bus, app, clock, 3.5)

    assert speeds(written)[-2:] == [("8", 0.0), ("4", 0.0)]


def test_to_automatic_a_train_a_throttle_holds_is_left_to_the_throttle() -> None:
    bus, app, clock = unhurried(MANUAL)
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    takes(bus, "single")
    written = commanded(bus)
    granted(bus, "single")
    turns(bus, "single", 75)
    switches(bus, AUTOMATIC)
    runs(bus, app, clock, 15.0)

    assert speeds(written)[-1] == ("3", 0.3)
    assert len(written) == 76


def test_to_automatic_a_train_that_has_arrived_is_told_nothing() -> None:
    """Only a move still outstanding is driven on: a train standing where it
    was sent has no grant left to imply a speed."""
    bus, app, clock = wired(driving=MANUAL)
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    granted(bus, "single")
    reads(bus, "dn_e.A", "occupied")
    reads(bus, "dn_e.B", "occupied")
    settle(bus, app, clock)
    written = commanded(bus)
    switches(bus, AUTOMATIC)

    assert speeds(written) == []


# -- power off puts the railroad in `manual` (#1848) ---------------------------


def test_an_emergency_stop_in_automatic_gives_manual() -> None:
    bus, _app = build()
    energised(bus)
    said = heard(bus, DRIVING)
    powers(bus, "off")

    assert modes(said) == ["automatic", "manual"]


def test_the_end_of_a_drain_in_automatic_gives_manual() -> None:
    bus, _app = build()
    energised(bus)
    moves(bus, True)
    said = heard(bus, DRIVING)
    drains(bus)
    assert modes(said) == ["automatic"]

    moves(bus, False)

    assert modes(said) == ["automatic", "manual"]


def test_a_drain_still_running_leaves_automatic_alone() -> None:
    """A train in `automatic` drives on until it stops in its next block."""
    bus, _app = build()
    energised(bus)
    moves(bus, True)
    said = heard(bus, DRIVING)
    drains(bus)

    assert modes(said) == ["automatic"]


def test_on_after_off_stays_manual() -> None:
    bus, _app = build()
    energised(bus)
    powers(bus, "off")
    said = heard(bus, DRIVING)
    powers(bus, "on")
    energised(bus)

    assert modes(said) == ["manual"]


def test_automatic_set_while_off_holds_at_on() -> None:
    bus, _app = build()
    energised(bus)
    powers(bus, "off")
    switches(bus, AUTOMATIC)
    said = heard(bus, DRIVING)
    powers(bus, "on")
    energised(bus)

    assert modes(said) == ["automatic"]


def test_a_train_a_cut_left_between_blocks_finishes_its_move_in_manual() -> None:
    """`on` gives it its speed limit though the cut left the railroad
    `manual`, the arrival stops it, and its next grant writes nothing: it
    waits for a person (ADR-0079, decision 8)."""
    bus, app, clock = unhurried()
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    written = commanded(bus)
    granted(bus, "single")
    runs(bus, app, clock, 15.0)
    powers(bus, "off")
    assert speeds(written)[-1] == ("3", 0.0)

    powers(bus, "on")
    energised(bus)
    runs(bus, app, clock, 15.0)
    assert speeds(written)[-1] == ("3", 0.12)

    reads(bus, "dn_e.A", "occupied")
    reads(bus, "dn_e.B", "occupied")
    settle(bus, app, clock)
    arrives(bus, app, clock, 3.5)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    granted(bus, "single")

    said = speeds(written)
    assert said[-1] == ("3", 0.0)
    assert 0.04 < said[-2][1] < 0.12


def test_a_train_nobody_drove_before_the_cut_is_not_driven_at_on() -> None:
    """Granted in `manual` and never taken, it stood at its signal, and `on`
    leaves it there."""
    bus, app, clock = unhurried(MANUAL)
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    granted(bus, "single")
    powers(bus, "off")
    written = commanded(bus)
    powers(bus, "on")
    energised(bus)
    runs(bus, app, clock, 15.0)

    assert speeds(written) == []
