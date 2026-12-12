import json
from collections.abc import Sequence
from pathlib import Path

import pytest
import r49
import yaml

from split import Split, read_corpus, split_corpus, write_split

CORNERS = [(0, 0), (1000, 0), (1000, 500), (0, 500)]

# Car midpoints far enough apart that each list is its own placement.
P1 = [(100, 100)]
P2 = [(400, 100)]
P3 = [(700, 100)]
P4 = [(100, 300)]
P5 = [(400, 300)]


def write_archive(
    root: Path,
    id: str,
    images: Sequence[tuple[str, Sequence[tuple[float, float]], bool | None]],
    reference: bytes = b"reference",
) -> Path:
    """A version 5 archive `<id>.r49` under `root` whose images hold one car per
    given midpoint. Its reference image `ref.jpg` holds `reference`. An image
    given `None` for labeled complete has no label file. Every archive shares
    one calibration, so placements reach across archives."""
    folder = root / f"{id}.r49"
    folder.mkdir(parents=True)
    manifest = {
        "version": r49.MANIFEST_VERSION,
        "id": id,
        "layout": {
            "scale": "N",
            "calibration": {
                "points": [
                    {"px": {"x": x, "y": y}, "world": {"x": x, "y": y, "z": 0}}
                    for x, y in CORNERS
                ]
            },
        },
        "camera": {"resolution": {"width": 1000, "height": 500}},
        "reference": "ref.jpg",
    }
    (folder / "manifest.json").write_text(json.dumps(manifest))
    (folder / "ref.jpg").write_bytes(reference)
    for path, cars, complete in images:
        image = folder / path
        image.parent.mkdir(parents=True, exist_ok=True)
        image.write_bytes(path.encode())
        if complete is None:
            continue
        labels = [
            {
                "id": str(i),
                "class": "stock",
                "p0": {"x": x - 50, "y": y},
                "p1": {"x": x + 50, "y": y},
                "provenance": "human",
            }
            for i, (x, y) in enumerate(cars)
        ]
        label_file = {"labeled_complete": complete, "labels": labels}
        image.with_name(image.name + ".json").write_text(json.dumps(label_file))
    return folder


@pytest.fixture
def corpus(tmp_path: Path) -> list[r49.R49Archive]:
    """Archive b is given first; the folds take archives in order of id."""
    b = write_archive(
        tmp_path / "x",
        "b",
        [
            ("images/0.jpg", P2, True),  # placement of a/2.jpg, so it belongs to a
            ("images/1.jpg", P4, True),
            ("images/2.jpg", P5, True),
        ],
    )
    a = write_archive(
        tmp_path / "y",
        "a",
        [
            ("images/1.jpg", P1, True),
            ("images/2.jpg", P2, True),
            ("images/3.jpg", P1, True),
            ("images/4.jpg", P3, False),  # not labeled complete
            ("images/5.jpg", P3, None),  # no label file
        ],
    )
    return [r49.load(b), r49.load(a)]


def test_placements_are_dealt_to_three_folds_in_turn_across_archives(corpus):
    # a: P1 (a/1, a/3), P2 (a/2, b/0); b: P4 (b/1), P5 (b/2). The turn carries
    # on from archive a to archive b, so P4 goes to the third fold.
    folds = split_corpus(corpus, [], 0.2).folds
    assert folds == [
        ["a/images/1.jpg", "a/images/3.jpg", "b/images/2.jpg"],
        ["a/images/2.jpg", "b/images/0.jpg"],
        ["b/images/1.jpg"],
    ]


def test_held_out_images_are_in_no_other_list_and_in_no_fold(corpus):
    split = split_corpus(corpus, ["b/images/1.jpg"], 0.2)
    assert split.held_out == ["b/images/1.jpg"]
    assert "b/images/1.jpg" not in split.train + split.validation
    assert split.folds == [
        ["a/images/1.jpg", "a/images/3.jpg"],
        ["a/images/2.jpg", "b/images/0.jpg"],
        ["b/images/2.jpg"],
    ]


def test_a_held_out_entry_not_labeled_complete_is_in_no_list(corpus):
    split = split_corpus(corpus, ["a/images/4.jpg"], 0.2)
    lists = [split.train, split.validation, split.held_out, *split.folds]
    assert all("a/images/4.jpg" not in images for images in lists)


def test_an_image_with_no_label_file_and_an_unlabeled_reference_are_in_no_list(corpus):
    split = split_corpus(corpus, ["a/images/5.jpg"], 0.2)
    every = [
        *split.train,
        *split.validation,
        *split.held_out,
        *(entry for fold in split.folds for entry in fold),
    ]
    assert "a/images/5.jpg" not in every
    assert not any(entry.endswith("/ref.jpg") for entry in every)


def test_a_reference_image_two_archives_share_is_split_once(tmp_path):
    # The same bytes at the root of both archives, labeled only in the first.
    first = tmp_path / "first.r49"
    write_archive(tmp_path, "first", [])
    write_archive(tmp_path, "second", [])
    (first / "ref.jpg.json").write_text(
        json.dumps({"labeled_complete": True, "labels": []})
    )
    archives = [r49.load(tmp_path / "first.r49"), r49.load(tmp_path / "second.r49")]
    split = split_corpus(archives, [], 0)
    assert split.train == ["first/ref.jpg"]


def test_a_placement_on_both_sides_of_the_held_out_list_names_its_images(corpus):
    with pytest.raises(ValueError, match="a/images/2.jpg.*b/images/0.jpg"):
        split_corpus(corpus, ["b/images/0.jpg"], 0.2)


PLACEMENTS = [
    {"a/images/1.jpg", "a/images/3.jpg"},
    {"a/images/2.jpg", "b/images/0.jpg"},
    {"b/images/1.jpg"},
    {"b/images/2.jpg"},
]


def test_train_and_validation_share_no_placement_and_cover_the_rest(corpus):
    split = split_corpus(corpus, ["b/images/1.jpg"], 0.2)
    assert sorted(split.train + split.validation) == [
        "a/images/1.jpg",
        "a/images/2.jpg",
        "a/images/3.jpg",
        "b/images/0.jpg",
        "b/images/2.jpg",
    ]
    for placement in PLACEMENTS:
        sides = [placement & set(images) for images in (split.train, split.validation)]
        assert placement in sides or not any(sides)


def test_validation_takes_whole_placements_until_it_holds_the_fraction(corpus):
    # A fifth of 6 images is 1.2. A placement of one image falls short of it, so
    # validation takes a second placement, and holds at most three images.
    assert len(split_corpus(corpus, [], 0.2).validation) in (2, 3)
    assert split_corpus(corpus, [], 0).validation == []
    assert split_corpus(corpus, [], 1).train == []


def test_the_same_input_gives_the_same_lists(corpus):
    assert split_corpus(corpus, ["b/images/1.jpg"], 0.5) == split_corpus(
        list(reversed(corpus)), ["b/images/1.jpg"], 0.5
    )


def test_read_corpus_reads_every_archive_and_the_held_out_list(tmp_path):
    write_archive(tmp_path / "x", "b", [("images/1.jpg", P1, True)])
    write_archive(tmp_path / "y", "a", [])
    (tmp_path / "held-out.txt").write_text("b/images/1.jpg\na/ref.jpg\n")

    archives, held_out = read_corpus(tmp_path)
    assert sorted(a.manifest.id for a in archives) == ["a", "b"]
    assert held_out == ["b/images/1.jpg", "a/ref.jpg"]


def test_read_corpus_refuses_a_corpus_with_no_held_out_list(tmp_path):
    with pytest.raises(SystemExit, match="held-out.txt"):
        read_corpus(tmp_path)


def test_write_split_writes_the_split_and_the_lists_a_training_reads(tmp_path):
    data, run = tmp_path / "yolo", tmp_path / "runs" / "n16"
    data.mkdir()
    frames = [
        {"archive": "a", "filename": "1.jpg", "tiles": [{"stem": "a1__0_0"}]},
        {"archive": "a", "filename": "2.jpg", "tiles": [{"stem": "a2__0_0"}]},
        {
            "archive": "b",
            "filename": "1.jpg",
            "tiles": [{"stem": "b1__0_0"}, {"stem": "b1__9_0"}],
        },
    ]
    (data / "tiles.json").write_text(json.dumps({"canvas": 4, "frames": frames}))
    split = Split(
        train=["b/1.jpg"],
        validation=["a/2.jpg"],
        held_out=["a/1.jpg"],
        folds=[["b/1.jpg"], ["a/2.jpg"], []],
    )

    write_split(split, data, run, ["stock"])

    assert json.loads((run / "split.json").read_text()) == {
        "train": ["b/1.jpg"],
        "validation": ["a/2.jpg"],
        "held_out": ["a/1.jpg"],
        "folds": [["b/1.jpg"], ["a/2.jpg"], []],
    }
    images = data / "images"
    assert (
        run / "train.txt"
    ).read_text() == f"{images}/b1__0_0.jpg\n{images}/b1__9_0.jpg\n"
    assert (run / "val.txt").read_text() == f"{images}/a2__0_0.jpg\n"
    assert (run / "test.txt").read_text() == f"{images}/a1__0_0.jpg\n"
    assert yaml.safe_load((run / "data.yaml").read_text()) == {
        "path": str(run),
        "train": "train.txt",
        "val": "val.txt",
        "test": "test.txt",
        "names": {0: "stock"},
    }
