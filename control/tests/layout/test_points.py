"""`Points`, the point writes, the record of each `align` and the reports
behind `tc49/layout/state/set` (#1425), fed by hand with times as numbers.
What `layout` publishes is tested at the bus in `test_set.py`,
`test_point_gap.py` and `test_reported.py`."""

from tc49.layout.points import Points

GAP = 1.0
NONE: frozenset[str] = frozenset()
TO_DN = {"12": "thrown", "13": "thrown"}
"""The bench railroad's way over the crossover."""
STRAIGHT = {"12": "closed"}
"""The straight way, which shares `12` with `TO_DN`."""


def listed_to_dn() -> Points:
    """`to_dn` asked for and listed at 2, its two points past their gaps."""
    points = Points()
    points.align("to_dn", TO_DN, NONE)
    points.due(0.0, GAP)
    points.due(1.0, GAP)
    assert points.set_changed(2.0) == ["to_dn"]
    return points


def test_nothing_is_set_before_an_align() -> None:
    assert Points().set_changed(0.0) is None


def test_a_transit_is_set_once_its_points_have_had_their_gap() -> None:
    points = Points()
    points.align("t", {"12": "thrown"}, NONE)
    assert points.set_changed(0.0) is None
    assert points.due(0.0, GAP) == [("12", "thrown")]
    assert points.set_changed(0.5) is None
    assert points.set_changed(1.0) == ["t"]


def test_the_same_list_is_returned_once() -> None:
    points = Points()
    points.align("t", {}, NONE)
    assert points.set_changed(0.0) == ["t"]
    assert points.set_changed(1.0) is None


def test_a_queued_write_of_another_position_holds_the_transit_back() -> None:
    points = Points()
    points.align(None, {"12": "closed"}, NONE)
    points.due(0.0, GAP)
    points.align("t", {"12": "thrown"}, NONE)
    assert points.set_changed(5.0) is None


def test_an_align_asking_the_same_position_keeps_a_transit() -> None:
    points = Points()
    points.align("t", {"12": "thrown"}, NONE)
    points.align("u", {"12": "thrown", "13": "closed"}, NONE)
    points.due(0.0, 0.0)
    assert points.set_changed(0.0) == ["t", "u"]


def test_a_later_align_naming_the_transit_replaces_its_record() -> None:
    points = Points()
    points.align("t", {"12": "thrown"}, frozenset({"12"}))
    points.align("t", {"13": "thrown"}, NONE)
    points.due(0.0, 0.0)
    assert points.set_changed(0.0) == ["t"]


def test_an_align_authorises_one_move_with_its_reported_points() -> None:
    points = Points()
    assert not points.authorised("t")
    points.align("t", {"12": "thrown", "13": "closed"}, frozenset({"12"}))
    assert points.authorised("t")
    assert points.spend("t") == (("12", "thrown"),)
    assert not points.authorised("t")


def test_an_align_taking_a_transit_off_leaves_its_move_authorised() -> None:
    points = Points()
    points.align("t", {"12": "thrown"}, frozenset({"12"}))
    points.align(None, {"12": "closed"}, NONE)
    assert points.authorised("t")
    assert points.spend("t") == (("12", "thrown"),)
    assert not points.authorised("t")


def test_a_spent_move_leaves_its_transit_listed() -> None:
    points = Points()
    points.align("t", {}, NONE)
    points.spend("t")
    assert points.set_changed(0.0) == ["t"]


def test_a_report_says_whether_the_point_moved() -> None:
    points = Points()
    assert points.lies("12", "thrown")
    assert not points.lies("12", "thrown")
    assert points.lies("12", "closed")


# -- which transits are set ---------------------------------------------


def test_a_reported_point_lists_its_transit_only_once_it_says_the_position() -> None:
    points = Points()
    points.align("to_dn", TO_DN, frozenset({"12"}))
    points.due(0.0, GAP)
    points.due(1.0, GAP)
    assert points.set_changed(2.0) is None

    points.lies("12", "closed")
    assert points.set_changed(2.0) is None

    points.lies("12", "thrown")
    assert points.set_changed(2.0) == ["to_dn"]


def test_an_align_moving_a_shared_point_takes_the_transit_off_when_it_arrives() -> None:
    points = listed_to_dn()
    points.align("straight", STRAIGHT, NONE)
    assert points.due(2.0, GAP) == [("12", "closed")]
    assert points.set_changed(2.0) == []

    assert points.set_changed(3.0) == ["straight"]


def test_a_throw_by_hand_moving_one_of_its_points_takes_it_off() -> None:
    points = listed_to_dn()
    points.align(None, {"13": "closed"}, NONE)
    points.due(2.0, GAP)
    assert points.set_changed(2.0) == []

    points.align(None, {"13": "thrown"}, NONE)
    points.due(3.0, GAP)
    assert points.set_changed(4.0) is None


def test_an_align_writing_the_positions_already_shown_keeps_it_listed() -> None:
    """Locked again over points that lie right: each is written again a gap
    apart (#1136), and neither a queued write nor a write of the position
    last written starts a gap, so the list never drops it."""
    points = listed_to_dn()
    points.align("to_dn", TO_DN, NONE)
    points.align(None, {"12": "thrown"}, NONE)
    assert points.due(2.0, GAP) == [("12", "thrown")]
    assert points.set_changed(2.0) is None
    assert points.due(3.0, GAP) == [("13", "thrown")]
    assert points.set_changed(3.0) is None
    assert points.due(4.0, GAP) == [("12", "thrown")]
    assert points.set_changed(4.5) is None


def test_a_transit_locked_again_over_points_that_lie_right_is_listed_at_once() -> None:
    points = listed_to_dn()
    points.align("straight", STRAIGHT, NONE)
    points.due(2.0, GAP)
    assert points.set_changed(3.0) == ["straight"]

    points.align("straight", STRAIGHT, NONE)
    points.due(3.0, GAP)
    assert points.set_changed(3.0) is None
    points.align(None, {"13": "closed"}, NONE)
    points.align("straight", STRAIGHT, NONE)
    points.due(3.0, GAP)
    assert points.set_changed(3.0) is None


def test_a_reported_point_saying_another_position_takes_it_off_until_it_comes_back() -> (
    None
):
    points = Points()
    points.align("to_dn", TO_DN, frozenset({"12"}))
    points.lies("12", "thrown")
    points.due(0.0, GAP)
    points.due(1.0, GAP)
    assert points.set_changed(2.0) == ["to_dn"]

    points.lies("12", "closed")
    assert points.set_changed(2.0) == []

    points.lies("12", "thrown")
    assert points.set_changed(2.0) == ["to_dn"]


def test_a_transit_with_no_points_is_listed_at_once() -> None:
    points = Points()
    points.align("straight", {}, NONE)
    assert points.set_changed(0.0) == ["straight"]


# -- the point gap ------------------------------------------------------


def test_an_align_repeated_writes_every_point_again_a_gap_apart() -> None:
    """A point written is not a point that lies there: a hand may have
    flipped it since, or its solenoid failed to fire (#1136)."""
    points = Points()
    points.align("to_dn", TO_DN, NONE)
    points.due(0.0, GAP)
    points.due(1.0, GAP)

    points.align("to_dn", TO_DN, NONE)

    assert points.due(2.0, GAP) == [("12", "thrown")]
    assert points.due(3.0, GAP) == [("13", "thrown")]


def test_a_hand_throw_of_a_point_already_asked_writes_it_again() -> None:
    points = Points()
    points.align(None, {"13": "thrown"}, NONE)
    assert points.due(0.0, GAP) == [("13", "thrown")]

    points.align(None, {"13": "thrown"}, NONE)

    assert points.due(1.0, GAP) == [("13", "thrown")]


def test_a_second_align_waits_behind_the_first() -> None:
    points = Points()
    points.align("to_dn", {"12": "thrown", "13": "thrown", "14": "thrown"}, NONE)
    points.align(None, {"12": "closed"}, NONE)
    assert points.due(0.0, GAP) == [("12", "thrown")]
    assert points.due(1.0, GAP) == [("13", "thrown")]
    assert points.due(2.0, GAP) == [("14", "thrown")]

    assert points.due(2.5, GAP) == []
    assert points.due(3.0, GAP) == [("12", "closed")]


def test_a_hand_throw_spaces_the_points_after_it() -> None:
    points = Points()
    points.align(None, {"13": "thrown"}, NONE)
    points.align("straight", STRAIGHT, NONE)

    assert points.due(0.0, GAP) == [("13", "thrown")]
    assert points.due(1.0, GAP) == [("12", "closed")]
