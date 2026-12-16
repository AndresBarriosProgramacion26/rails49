"""A block's length published on `tc49/occupancy/state/block_lengths` stands in
place of the drawing's, for each block the row names (#1899, GLOSSARY.md,
**Block**). A block the row does not name keeps the drawing's length. A
length takes hold for a train at its next move into the block.

The far stop is run on `test_far_stop.py`'s line, `b` drawn 1000 mm long
with a stopping speed of 30 km/h: a train runs a block as long as the
length that holds for it. The pass is run on `test_pass_timed.py`'s bench,
`dn_e` drawn 1000 mm long.
"""

from bus.bus import InProcessBus

from tests.layout.railroad import elapse, faces, heard, reads, removed, stand
from tests.layout.test_far_stop import Rig
from tests.layout.test_pass_timed import PASS_TIMED, crosses, passes, placed, steady

BLOCK_LENGTHS = "tc49/occupancy/state/block_lengths"


def published(bus: InProcessBus, **lengths: int) -> None:
    """The row, naming each block given with its length in mm."""
    bus.publish(BLOCK_LENGTHS, {"lengths": lengths})
    bus.drain()


def far_stop(rig: Rig) -> list[tuple[float, float]]:
    """`express` moved into `b` at 80 km/h, and the traction writes from its
    entry report until it has crept for a while."""
    rig.at_maximum()
    rig.enters()
    rig.runs(30.0)
    return rig.written


def test_a_far_stop_runs_a_published_length() -> None:
    """`b` drawn 1000 mm and published 600: the train slows to creep speed
    as in a `b` drawn 600 mm long."""
    drawn = Rig(length=600, stopping_speed=30)
    rig = Rig(length=1000, stopping_speed=30)
    published(rig.bus, b=600)

    assert far_stop(rig) == far_stop(drawn)


def test_a_block_the_row_does_not_name_keeps_the_drawings_length() -> None:
    drawn = Rig(length=1000, stopping_speed=30)
    rig = Rig(length=1000, stopping_speed=30)
    published(rig.bus, a=600, c=600)

    assert far_stop(rig) == far_stop(drawn)


def test_a_name_that_is_no_block_of_the_drawing_changes_nothing() -> None:
    """`x` is ignored, and `b`'s length beside it still holds."""
    drawn = Rig(length=600, stopping_speed=30)
    rig = Rig(length=1000, stopping_speed=30)
    published(rig.bus, x=300, b=600)

    assert far_stop(rig) == far_stop(drawn)


def test_a_row_without_the_block_gives_back_the_drawings_length() -> None:
    drawn = Rig(length=1000, stopping_speed=30)
    rig = Rig(length=1000, stopping_speed=30)
    published(rig.bus, b=600)
    published(rig.bus)

    assert far_stop(rig) == far_stop(drawn)


def test_a_length_published_while_the_train_is_in_the_block_changes_nothing() -> None:
    """Published 2 s after `b.A`'s report: the train runs on to creep speed
    as in a `b` with no length published."""
    drawn = Rig(length=1000, stopping_speed=30)
    rig = Rig(length=1000, stopping_speed=30)
    for each in (drawn, rig):
        each.at_maximum()
        each.enters()
        each.runs(2.0)
    published(rig.bus, b=600)
    for each in (drawn, rig):
        each.runs(28.0)

    assert rig.written == drawn.written


# -- a pass timed --------------------------------------------------------------


def test_a_pass_records_the_published_length() -> None:
    wired = placed()
    bus = wired[0]
    published(bus, dn_e=600)
    seen = heard(bus, PASS_TIMED)
    crosses(wired)
    steady(wired)

    passes(wired)

    assert [payload["length"] for _topic, payload in seen] == [600]


def test_a_length_published_during_a_pass_holds_from_the_next_one() -> None:
    """Published as the head comes in at `dn_e.A`: that pass records the
    drawing's 1000 mm. The train is lifted off, put back in `up_w` and moved
    into `dn_e` again: that pass records 600."""
    wired = placed()
    bus, _app, clock = wired
    seen = heard(bus, PASS_TIMED)
    crosses(wired)
    steady(wired)
    reads(bus, "dn_e.A", "occupied")
    published(bus, dn_e=600)
    elapse(clock, 2.5)
    reads(bus, "dn_e.B", "occupied")

    removed(bus, "single")
    reads(bus, "dn_e.A", "clear")
    reads(bus, "dn_e.B", "clear")
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    crosses(wired)
    steady(wired)
    passes(wired)

    assert [payload["length"] for _topic, payload in seen] == [1000, 600]
