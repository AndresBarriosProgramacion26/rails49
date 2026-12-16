"""The sign of a speed reads the train's leading end (#1513, spec #1509).

`tc49/schedule/state/facing` states beside each train's facing its leading
end: which end of the train, in its roster entry's car order, goes first when
it runs the way it faces. A positive speed moves a train head first. A car
runs its own forward where the movement is head first and the car is coupled
`forward`, or rear first and coupled `reverse`. The movement is head first
where it is nose-first and the leading end is `head`, or propelled and `rear`.

On the bench railroad a train in `up_w` departs through `up_w.B`: facing
`up_w.A-to-B` is nose-first over `to_dn` and `up_w.B-to-A` propelled.

A move is signed once, when it is acted on: a facing row arriving later
changes no step of it. A lever is signed at each frame.
"""

import pytest
from bus.bus import InProcessBus, Payload
from bus.clock import Clock

from tc49.layout import LayoutInterface
from tests.layout.railroad import (
    align,
    commanded,
    energised,
    fitted,
    leads,
    line,
    move,
    reads,
    runs,
    speeds,
    stand,
    takes,
    turns,
)
from tests.layout.test_arrival import ENTRY, Rig, slowed
from tests.layout.test_momentum import kmh
from tests.layout.test_throttle import granted, live

NOSE_FIRST = "up_w.A-to-B"
PROPELLED = "up_w.B-to-A"

COMBINATIONS = [
    (NOSE_FIRST, "head", 1.0),
    (NOSE_FIRST, "rear", -1.0),
    (PROPELLED, "head", -1.0),
    (PROPELLED, "rear", 1.0),
]
"""Each facing and leading end, with the sign a `forward` car is written."""

Rigged = tuple[InProcessBus, LayoutInterface, Clock, list[tuple[str, Payload]]]


def placed(train: str, facing: str, leading: str) -> Rigged:
    """A live railroad with `train` standing in `up_w`, its facing and leading
    end as stated, the way over the crossover set, and every traction write
    from there on."""
    bus, app, clock = live()
    energised(bus)
    stand(bus, train, "up_w")
    leads(bus, {train: facing}, {train: leading})
    align(bus, "crossover", "to_dn")
    return bus, app, clock, commanded(bus)


# -- a move ---------------------------------------------------------------------


@pytest.mark.parametrize(("facing", "leading", "sign"), COMBINATIONS)
def test_a_move_signs_a_forward_car_by_its_facing_and_leading_end(
    facing: str, leading: str, sign: float
) -> None:
    """30 km/h, the stopping speed of `up_w`, of the 250 assumed at full."""
    bus, app, clock, written = placed("single", facing, leading)
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-1:] == [("3", sign * 0.12)]


@pytest.mark.parametrize(("facing", "leading", "sign"), COMBINATIONS)
def test_a_move_signs_a_top_and_tail_set_opposite(
    facing: str, leading: str, sign: float
) -> None:
    """Car 8 is coupled `forward` and car 4 `reverse`: car 4 gets the other
    sign in each combination."""
    bus, app, clock, written = placed("topped", facing, leading)
    move(bus, "topped", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-2:] == [("8", sign * 0.12), ("4", -sign * 0.12)]


@pytest.mark.parametrize(("facing", "leading", "sign"), COMBINATIONS)
def test_each_car_reads_one_curve_whichever_way_it_runs(
    facing: str, leading: str, sign: float
) -> None:
    """At 30 km/h car 8 runs 0.25 and car 4 0.2, each way (#1534)."""
    bus, app, clock, written = placed("topped", facing, leading)
    fitted(bus, "8", line(120))
    fitted(bus, "4", line(150))
    move(bus, "topped", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 3.0)

    assert speeds(written)[-2:] == [("8", sign * 0.25), ("4", -sign * 0.2)]


def test_a_train_with_a_facing_and_no_leading_end_has_its_move_held() -> None:
    """The reader of the row leaves such a train out, so it has no facing
    here: its move waits for a row that states both."""
    bus, app, clock, written = placed("single", NOSE_FIRST, "head")
    leads(bus, {"single": NOSE_FIRST}, {})
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    runs(bus, app, clock, 1.0)

    assert speeds(written) == []
    assert app.position == {"single": "up_w"}


# -- a move is signed once -------------------------------------------------------

TURNED = [
    pytest.param({"single": "w.B-to-A"}, id="turn-around"),
    pytest.param({"single": "w.A-to-B"}, id="front-at-other-end"),
]
"""Rows that change the leading end of the line's train to `rear`: one that
turns its facing with it, and one that leaves its facing."""


@pytest.mark.parametrize("facing", TURNED)
def test_every_later_step_keeps_the_sign_of_the_first(
    facing: dict[str, str],
) -> None:
    rig = Rig()
    rig.crosses()
    rig.runs(1.0)
    rig.takes_out()

    leads(rig.bus, facing, {"single": "rear"})
    rig.runs(5.0)

    written = kmh(rig)
    assert written[-1] == 60.0
    assert all(speed > 0.0 for speed in written)


@pytest.mark.parametrize("facing", TURNED)
def test_a_far_stop_after_a_new_row_keeps_the_sign(
    facing: dict[str, str],
) -> None:
    """`x.B` reads `stop`: the entry report starts the far stop, and the
    train slows from 60 km/h toward creep speed."""
    rig = slowed()
    leads(rig.bus, facing, {"single": "rear"})
    reads(rig.bus, ENTRY, "occupied")
    rig.runs(5.0)

    written = kmh(rig)
    assert 10.0 < written[-1] < 60.0
    assert all(speed > 0.0 for speed in written)


# -- a lever -------------------------------------------------------------------


def held(leading: str) -> Rigged:
    """A live railroad with `single` standing in `up_w` facing nose-first
    over `to_dn` with the leading end stated, a throttle holding it and a move
    granted, and every traction write from there on."""
    bus, app, clock = live()
    energised(bus)
    stand(bus, "single", "up_w")
    leads(bus, {"single": NOSE_FIRST}, {"single": leading})
    takes(bus, "single")
    granted(bus, "single")
    return bus, app, clock, commanded(bus)


@pytest.mark.parametrize(
    ("leading", "lever", "written"),
    [
        ("head", 150, 0.6),
        ("rear", 150, -0.6),
        ("head", -150, -0.6),
        ("rear", -150, 0.6),
    ],
)
def test_a_lever_signs_a_forward_car_by_the_leading_end(
    leading: str, lever: float, written: float
) -> None:
    """A positive lever drives the train the way it faces."""
    bus, app, clock, every = held(leading)
    turns(bus, "single", lever)
    runs(bus, app, clock, 15.0)

    assert speeds(every)[-1:] == [("3", written)]


def test_a_lever_for_a_train_with_no_leading_end_writes_nothing() -> None:
    bus, app, clock, every = held("head")
    leads(bus, {"single": NOSE_FIRST}, {})
    turns(bus, "single", 150)
    runs(bus, app, clock, 1.0)

    assert speeds(every) == []
