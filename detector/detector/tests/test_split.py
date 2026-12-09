import json
from collections.abc import Sequence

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


def manifest(
    id: str, images: Sequence[tuple[str, Sequence[tuple[float, float]], bool]]
) -> r49.Manifest:
    """An archive whose images hold one car per given midpoint. Every archive
    shares one calibration, so placements reach across archives."""
    return r49.parse_manifest(
        json.dumps(
            {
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
                "images": [
                    {
                        "filename": name,
                        "labeled_complete": complete,
                        "labels": [
                            {
                                "id": str(i),
                                "class": "stock",
                                "p0": {"x": x - 50, "y": y},
                                "p1": {"x": x + 50, "y": y},
                                "provenance": "human",
                            }
                            for i, (x, y) in enumerate(cars)
                        ],
                    }
                    for name, cars, complete in images
                ],
            }
        ).encode()
    )


# Archive b is given first; the folds take archives in order of id.
CORPUS = [
    manifest(
        "b",
        [
            ("0.jpg", P2, True),  # placement of a/2.jpg, so it belongs to archive a
            ("1.jpg", P4, True),
            ("2.jpg", P5, True),
        ],
    ),
    manifest(
        "a",
        [
            ("1.jpg", P1, True),
            ("2.jpg", P2, True),
            ("3.jpg", P1, True),
            ("4.jpg", P3, False),  # not labeled complete
        ],
    ),
]


def test_placements_are_dealt_to_three_folds_in_turn_across_archives():
    # a: P1 (a/1, a/3), P2 (a/2, b/0); b: P4 (b/1), P5 (b/2). The turn carries
    # on from archive a to archive b, so P4 goes to the third fold.
    folds = split_corpus(CORPUS, [], 0.2).folds
    assert folds == [
        ["a/1.jpg", "a/3.jpg", "b/2.jpg"],
        ["a/2.jpg", "b/0.jpg"],
        ["b/1.jpg"],
    ]


def test_held_out_images_are_in_no_other_list_and_in_no_fold():
    split = split_corpus(CORPUS, ["b/1.jpg"], 0.2)
    assert split.held_out == ["b/1.jpg"]
    assert "b/1.jpg" not in split.train + split.validation
    assert split.folds == [["a/1.jpg", "a/3.jpg"], ["a/2.jpg", "b/0.jpg"], ["b/2.jpg"]]


def test_a_held_out_entry_not_labeled_complete_is_in_no_list():
    split = split_corpus(CORPUS, ["a/4.jpg"], 0.2)
    lists = [split.train, split.validation, split.held_out, *split.folds]
    assert all("a/4.jpg" not in images for images in lists)


def test_a_placement_on_both_sides_of_the_held_out_list_names_its_images():
    with pytest.raises(ValueError, match="a/2.jpg.*b/0.jpg"):
        split_corpus(CORPUS, ["b/0.jpg"], 0.2)


PLACEMENTS = [{"a/1.jpg", "a/3.jpg"}, {"a/2.jpg", "b/0.jpg"}, {"b/1.jpg"}, {"b/2.jpg"}]


def test_train_and_validation_share_no_placement_and_cover_the_rest():
    split = split_corpus(CORPUS, ["b/1.jpg"], 0.2)
    assert sorted(split.train + split.validation) == [
        "a/1.jpg",
        "a/2.jpg",
        "a/3.jpg",
        "b/0.jpg",
        "b/2.jpg",
    ]
    for placement in PLACEMENTS:
        sides = [placement & set(images) for images in (split.train, split.validation)]
        assert placement in sides or not any(sides)


def test_validation_takes_whole_placements_until_it_holds_the_fraction():
    # A fifth of 6 images is reached by one placement, of one or two images.
    assert len(split_corpus(CORPUS, [], 0.2).validation) in (1, 2)
    assert split_corpus(CORPUS, [], 0).validation == []
    assert split_corpus(CORPUS, [], 1).train == []


def test_the_same_input_gives_the_same_lists():
    assert split_corpus(CORPUS, ["b/1.jpg"], 0.5) == split_corpus(
        list(reversed(CORPUS)), ["b/1.jpg"], 0.5
    )


def test_read_corpus_reads_every_archive_and_the_held_out_list(tmp_path):
    for handle, m in [("x", CORPUS[0]), ("y", CORPUS[1])]:
        folder = tmp_path / handle / f"{m.id}-slug.r49"
        folder.mkdir(parents=True)
        (folder / "manifest.json").write_text(
            m.model_dump_json(by_alias=True, exclude_none=True)
        )
    (tmp_path / "held-out.txt").write_text("b/1.jpg\na/4.jpg\n")

    manifests, held_out = read_corpus(tmp_path)
    assert sorted(m.id for m in manifests) == ["a", "b"]
    assert held_out == ["b/1.jpg", "a/4.jpg"]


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
