import pytest

from classifier.data import HELD_OUT, folds


def test_placements_are_dealt_to_three_folds_by_archive_id_then_first_filename():
    # Placement 7 spans archives "b" and "a"; its first image is a/3.jpg.
    placements = {
        ("c", "1.jpg"): 4,
        ("b", "9.jpg"): 7,
        ("a", "3.jpg"): 7,
        ("a", "2.jpg"): 5,
        ("a", "1.jpg"): 6,
        ("b", "2.jpg"): 8,
        ("b", "3.jpg"): 8,
        ("b", "4.jpg"): 9,
        ("c", "2.jpg"): 10,
    }

    # In order: a/1 (6), a/2 (5), a/3 (7), b/2 (8), b/4 (9), c/1 (4), c/2 (10).
    assert folds(placements, []) == {
        ("a", "1.jpg"): 0,
        ("a", "2.jpg"): 1,
        ("a", "3.jpg"): 2,
        ("b", "9.jpg"): 2,
        ("b", "2.jpg"): 0,
        ("b", "3.jpg"): 0,
        ("b", "4.jpg"): 1,
        ("c", "1.jpg"): 2,
        ("c", "2.jpg"): 0,
    }


def test_held_out_placements_are_in_no_fold_and_the_rest_are_dealt_without_them():
    placements = {("a", "1.jpg"): 0, ("a", "2.jpg"): 1, ("a", "3.jpg"): 1, ("b", "1.jpg"): 2}

    assert folds(placements, ["a/2.jpg", "a/3.jpg", "a/9.jpg"]) == {
        ("a", "1.jpg"): 0,
        ("a", "2.jpg"): HELD_OUT,
        ("a", "3.jpg"): HELD_OUT,
        ("b", "1.jpg"): 1,
    }


def test_a_placement_on_both_sides_of_the_held_out_list_stops_naming_its_images():
    placements = {("a", "1.jpg"): 0, ("a", "2.jpg"): 0, ("b", "1.jpg"): 0, ("b", "2.jpg"): 1}

    with pytest.raises(SystemExit, match=r"a/1\.jpg, a/2\.jpg, b/1\.jpg"):
        folds(placements, ["a/2.jpg"])
