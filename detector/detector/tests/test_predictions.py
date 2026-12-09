import json
import math
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import r49
import torch

from predictions import (
    CONFIDENCE_FLOOR,
    FILENAME,
    TileBoxes,
    image_boxes,
    write_held_out,
    write_predictions,
)

REFERENCE = Path(__file__).parent / "cases" / "predictions.json"
COMMIT = "3425d0e" + "0" * 33

NMS_IOU = 0.5


def tile(x: int, y: int, *boxes: tuple[float, ...]) -> TileBoxes:
    """A tile at `(x, y)` in its frame, with boxes `(cx, cy, w, h, r, conf)` in
    tile pixels, all of class 0."""
    rows = torch.tensor([box[:5] for box in boxes]).reshape(-1, 5)
    conf = torch.tensor([box[5] for box in boxes])
    return TileBoxes(rows, conf, torch.zeros(len(boxes)), x, y)


def test_image_boxes_adds_the_tile_offset_and_writes_a_box_two_tiles_found_once():
    # Two tiles that overlap from x 100 to 200. One car at frame (150, 50) is in
    # both; a second at frame (180, 150) is in the right-hand tile only.
    tiles = [
        tile(0, 0, (150, 50, 40, 10, 0, 0.9)),
        tile(100, 0, (50, 50, 40, 10, 0, 0.8), (80, 150, 40, 10, 0, 0.7)),
    ]
    boxes = image_boxes(tiles, (2.0, 2.0), NMS_IOU, ["stock"])
    assert boxes == [
        {
            "cx": pytest.approx(300),
            "cy": pytest.approx(100),
            "length": pytest.approx(80),
            "width": pytest.approx(20),
            "angle": pytest.approx(0),
            "class": "stock",
            "confidence": pytest.approx(0.9),
        },
        {
            "cx": pytest.approx(360),
            "cy": pytest.approx(300),
            "length": pytest.approx(80),
            "width": pytest.approx(20),
            "angle": pytest.approx(0),
            "class": "stock",
            "confidence": pytest.approx(0.7),
        },
    ]


def test_image_boxes_names_the_long_side_length_and_drops_boxes_below_the_floor():
    # A box whose long side the model gave as h, pointing along +y, and a box
    # just below the floor.
    tiles = [tile(0, 0, (10, 20, 4, 30, 0, 0.5), (80, 80, 30, 4, 0, 0.049))]
    [box] = image_boxes(tiles, (1.0, 1.0), NMS_IOU, ["stock"])
    assert (box["length"], box["width"]) == (pytest.approx(30), pytest.approx(4))
    assert box["angle"] == pytest.approx(math.pi / 2)


def manifest(id: str, filenames: list[str]) -> r49.Manifest:
    """An archive of 400x200 images with no labels."""
    return r49.parse_manifest(
        json.dumps(
            {
                "version": r49.MANIFEST_VERSION,
                "id": id,
                "layout": {"scale": "N"},
                "camera": {"resolution": {"width": 400, "height": 200}},
                "images": [
                    {"filename": name, "labeled_complete": True, "labels": []}
                    for name in filenames
                ],
            }
        ).encode()
    )


class Model:
    """Stands in for a trained YOLO: each tile, named by its file's stem, gives
    the boxes `(cx, cy, w, h, r, conf)` in tile pixels that `boxes` lists."""

    def __init__(self, boxes: dict[str, list[tuple[float, ...]]]):
        self.boxes = boxes
        self.calls: list[dict[str, Any]] = []

    def predict(self, source: Path, **options: Any) -> list[SimpleNamespace]:
        self.calls.append(options)
        rows = self.boxes.get(source.stem, [])
        obb = SimpleNamespace(
            xywhr=torch.tensor([row[:5] for row in rows]).reshape(-1, 5),
            conf=torch.tensor([row[5] for row in rows]),
            cls=torch.zeros(len(rows)),
        )
        return [SimpleNamespace(obb=obb)]


def held_out_run(tmp_path: Path) -> tuple[Path, Path, list[r49.Manifest]]:
    """A dataset at DPT half the archive's, so a frame is 200x100, and a run
    that holds out two images of archive `a` and trains on a third."""
    data = tmp_path / "yolo"
    data.mkdir()
    frames = [
        {
            "archive": "a",
            "filename": name,
            "stem": stem,
            "dpt": 16,
            "width": 200,
            "height": 100,
            "cars": [],
            "tiles": [{"stem": f"{stem}__0_0", "x": 0, "y": 0}],
        }
        for name, stem in [
            ("IMG_1.jpg", "a__1"),
            ("IMG_2.jpg", "a__2"),
            ("IMG_3.jpg", "a__3"),
        ]
    ]
    (data / "tiles.json").write_text(
        json.dumps({"canvas": 64, "archives": str(tmp_path), "frames": frames})
    )
    run = tmp_path / "runs" / "n16"
    run.mkdir(parents=True)
    (run / "r49-commit").write_text(f"{COMMIT}\n")
    (run / "split.json").write_text(
        json.dumps(
            {
                "train": ["a/IMG_3.jpg"],
                "validation": [],
                "held_out": ["a/IMG_1.jpg", "a/IMG_2.jpg"],
                "folds": [["a/IMG_3.jpg"], [], []],
            }
        )
    )
    return data, run, [manifest("a", ["IMG_1.jpg", "IMG_2.jpg", "IMG_3.jpg"])]


CONFIG = {"confidence_threshold": 0.25, "nms_iou": NMS_IOU, "classes": ["stock"]}


def test_write_held_out_writes_the_held_out_images_boxes_in_image_pixels(tmp_path):
    data, run, manifests = held_out_run(tmp_path)
    model = Model(
        {"a__1__0_0": [(50, 20, 40, 10, 0, 0.9)], "a__3__0_0": [(1, 1, 4, 2, 0, 0.9)]}
    )

    path = write_held_out(run, data, model, manifests, CONFIG, "cpu")

    assert path == run / FILENAME
    written = json.loads(path.read_text())
    assert written["r49_commit"] == COMMIT
    assert written["confidence_threshold"] == 0.25
    assert written["confidence_floor"] == CONFIDENCE_FLOOR
    assert [(i["archive"], i["image"], i["main_model"]) for i in written["images"]] == [
        ("a", "IMG_1.jpg", True),
        ("a", "IMG_2.jpg", True),
    ]
    [box] = written["images"][0]["boxes"]
    assert (box["cx"], box["cy"], box["length"], box["width"]) == (
        pytest.approx(100),
        pytest.approx(40),
        pytest.approx(80),
        pytest.approx(20),
    )
    assert written["images"][1]["boxes"] == []
    assert all(call.get("half") is not True for call in model.calls)


def test_a_run_from_a_local_path_writes_a_null_commit(tmp_path):
    data, run, manifests = held_out_run(tmp_path)
    (run / "r49-commit").unlink()
    write_held_out(run, data, Model({}), manifests, CONFIG, "cpu")
    assert json.loads((run / FILENAME).read_text())["r49_commit"] is None


def shape(value: Any) -> Any:
    """A JSON value's shape: each object's keys with their values' shapes, a
    list as the shape of its first entry, and a type name for the rest."""
    if isinstance(value, dict):
        return {key: shape(v) for key, v in value.items()}
    if isinstance(value, list):
        return [shape(value[0])]
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int | float):
        return "number"
    return type(value).__name__


def test_the_predictions_file_has_the_format_and_shape_of_occupancy_s_example(tmp_path):
    data, run, manifests = held_out_run(tmp_path)
    model = Model({"a__1__0_0": [(50, 20, 40, 10, 0, 0.9)]})
    write_held_out(run, data, model, manifests, CONFIG, "cpu")

    written = json.loads((run / FILENAME).read_text())
    reference = json.loads(REFERENCE.read_text())
    assert written["format"] == reference["format"] == "predictions-1"
    assert shape(written) == shape(reference)


def test_write_predictions_with_add_keeps_the_images_already_in_the_file(tmp_path):
    path = tmp_path / FILENAME

    def image(name: str, main_model: bool) -> dict[str, Any]:
        return {"archive": "a", "image": name, "main_model": main_model, "boxes": []}

    write_predictions(path, [image("IMG_2.jpg", True)], COMMIT, 0.25)
    write_predictions(
        path,
        [image("IMG_1.jpg", False), image("IMG_3.jpg", False)],
        COMMIT,
        0.25,
        add=True,
    )
    written = json.loads(path.read_text())
    assert [(i["image"], i["main_model"]) for i in written["images"]] == [
        ("IMG_1.jpg", False),
        ("IMG_2.jpg", True),
        ("IMG_3.jpg", False),
    ]
