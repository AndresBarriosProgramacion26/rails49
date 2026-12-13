"""`SetTransits`, the record behind `tc49/layout/state/set`, fed by hand
(#1425). The bus-level behaviour is `test_set.py`'s."""

from tc49.layout.set_transits import SetTransits

GAP = 1.0


def written(record: SetTransits, at: float, addr: str, position: str) -> None:
    """A point written at `at`, its gap ending one `GAP` later."""
    record.written(addr, position, at + GAP)


def test_nothing_is_set_before_an_align() -> None:
    assert SetTransits().changed((), {}, 0.0) is None


def test_a_transit_is_set_once_its_points_have_had_their_gap() -> None:
    record = SetTransits()
    record.align("t", {"12": "thrown"}, frozenset())
    assert record.changed([("12", "thrown")], {}, 0.0) is None
    written(record, 0.0, "12", "thrown")
    assert record.changed((), {}, 0.5) is None
    assert record.changed((), {}, 1.0) == ["t"]


def test_the_same_list_is_returned_once() -> None:
    record = SetTransits()
    record.align("t", {}, frozenset())
    assert record.changed((), {}, 0.0) == ["t"]
    assert record.changed((), {}, 1.0) is None


def test_a_queued_write_of_the_position_last_written_holds_nothing_back() -> None:
    record = SetTransits()
    written(record, 0.0, "12", "thrown")
    record.align("t", {"12": "thrown"}, frozenset())
    assert record.changed([("12", "thrown")], {}, 1.0) == ["t"]
    written(record, 1.0, "12", "thrown")
    assert record.changed((), {}, 1.5) is None


def test_a_queued_write_of_another_position_holds_the_transit_back() -> None:
    record = SetTransits()
    written(record, 0.0, "12", "closed")
    record.align("t", {"12": "thrown"}, frozenset())
    assert record.changed([("12", "thrown")], {}, 5.0) is None


def test_a_reported_point_must_say_the_position_asked() -> None:
    record = SetTransits()
    record.align("t", {"12": "thrown"}, frozenset({"12"}))
    written(record, 0.0, "12", "thrown")
    assert record.changed((), {"12": "closed"}, 1.0) is None
    assert record.changed((), {"12": "thrown"}, 1.0) == ["t"]
    assert record.changed((), {"12": "closed"}, 1.0) == []


def test_an_align_asking_another_position_of_a_point_takes_a_transit_off() -> None:
    record = SetTransits()
    record.align("t", {"12": "thrown"}, frozenset())
    written(record, 0.0, "12", "thrown")
    assert record.changed((), {}, 1.0) == ["t"]
    record.align(None, {"12": "closed"}, frozenset())
    written(record, 1.0, "12", "closed")
    assert record.changed((), {}, 2.0) == []
    written(record, 2.0, "12", "thrown")
    assert record.changed((), {}, 3.0) is None


def test_an_align_asking_the_same_position_keeps_a_transit() -> None:
    record = SetTransits()
    record.align("t", {"12": "thrown"}, frozenset())
    record.align("u", {"12": "thrown", "13": "closed"}, frozenset())
    assert record.changed((), {}, 0.0) == ["t", "u"]


def test_a_later_align_naming_the_transit_replaces_its_record() -> None:
    record = SetTransits()
    record.align("t", {"12": "thrown"}, frozenset({"12"}))
    record.align("t", {"13": "thrown"}, frozenset())
    assert record.changed((), {}, 0.0) == ["t"]
