"""`Points`, the point writes, the record of each `align` and the reports
behind `tc49/layout/state/set` (#1425), fed by hand with times as numbers.
What `layout` publishes is tested at the bus in `test_set.py`,
`test_point_gap.py` and `test_reported.py`."""

from tc49.layout.points import Points

GAP = 1.0
NONE: frozenset[str] = frozenset()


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


def test_a_queued_write_of_the_position_last_written_holds_nothing_back() -> None:
    points = Points()
    points.align(None, {"12": "thrown"}, NONE)
    points.due(0.0, GAP)
    points.align("t", {"12": "thrown"}, NONE)
    assert points.set_changed(1.0) == ["t"]
    assert points.due(1.0, GAP) == [("12", "thrown")]
    assert points.set_changed(1.5) is None


def test_a_queued_write_of_another_position_holds_the_transit_back() -> None:
    points = Points()
    points.align(None, {"12": "closed"}, NONE)
    points.due(0.0, GAP)
    points.align("t", {"12": "thrown"}, NONE)
    assert points.set_changed(5.0) is None


def test_a_reported_point_must_say_the_position_asked() -> None:
    points = Points()
    points.align("t", {"12": "thrown"}, frozenset({"12"}))
    points.due(0.0, GAP)
    points.lies("12", "closed")
    assert points.set_changed(1.0) is None
    points.lies("12", "thrown")
    assert points.set_changed(1.0) == ["t"]
    points.lies("12", "closed")
    assert points.set_changed(1.0) == []


def test_an_align_asking_another_position_of_a_point_takes_a_transit_off() -> None:
    points = Points()
    points.align("t", {"12": "thrown"}, NONE)
    points.due(0.0, GAP)
    assert points.set_changed(1.0) == ["t"]
    points.align(None, {"12": "closed"}, NONE)
    points.due(1.0, GAP)
    assert points.set_changed(2.0) == []
    points.align(None, {"12": "thrown"}, NONE)
    points.due(2.0, GAP)
    assert points.set_changed(3.0) is None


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
