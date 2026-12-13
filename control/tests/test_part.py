"""Tests of `tests/part.py`: which tests one part of the suite holds."""

from tests.part import part

ITEMS = list(range(11))


def test_the_parts_hold_every_test_once() -> None:
    assert sorted(part(ITEMS, "1/2") + part(ITEMS, "2/2")) == ITEMS
    assert sorted(part(ITEMS, "1/3") + part(ITEMS, "2/3") + part(ITEMS, "3/3")) == ITEMS


def test_neighbouring_tests_fall_in_different_parts() -> None:
    assert part(ITEMS, "1/2") == [0, 2, 4, 6, 8, 10]
    assert part(ITEMS, "2/2") == [1, 3, 5, 7, 9]
