import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import r49
import torch
import yaml

import folds
from predictions import FILENAME, write_predictions

COMMIT = "3425d0e" + "0" * 33
CONFIG = {"confidence_threshold": 0.25, "nms_iou": 0.5, "classes": ["stock"]}

# Archive `a` has five labeled-complete images. IMG_5 is held out; the other
# four are in three folds.
NAMES = [f"IMG_{i}.jpg" for i in range(1, 6)]
FOLDS = [["a/IMG_1.jpg"], ["a/IMG_2.jpg"], ["a/IMG_3.jpg", "a/IMG_4.jpg"]]
HELD_OUT = ["a/IMG_5.jpg"]


def stem(entry: str) -> str:
    """The tile stem of the image `entry` names, `a/IMG_1.jpg` -> `a__1__0_0`."""
    return "a__" + entry.removeprefix("a/IMG_").removesuffix(".jpg") + "__0_0"


def entry(tile: str) -> str:
    """The image a tile path is cut from, the inverse of `stem`."""
    return "a/IMG_" + Path(tile).stem.split("__")[1] + ".jpg"


class Trainer:
    """Stands in for Ultralytics' YOLO. `train` records the image lists its
    data.yaml names and writes a `last.pt`; `predict` records the tile it is
    given and finds one box in it."""

    def __init__(self) -> None:
        self.events: list[tuple[Any, ...]] = []

    def __call__(self, model: Any, task: str | None = None) -> "Trainer.Model":
        return Trainer.Model(self, str(model))

    class Model:
        def __init__(self, trainer: "Trainer", weights: str):
            self.trainer, self.weights = trainer, weights

        def train(self, **options: Any) -> None:
            data = yaml.safe_load(Path(options["data"]).read_text())
            lists = {
                key: sorted(
                    {
                        entry(line)
                        for line in (Path(data["path"]) / data[key])
                        .read_text()
                        .splitlines()
                    }
                )
                for key in ("train", "val")
            }
            self.trainer.events.append(("train", self.weights, options, lists))
            last = Path(options["project"]) / options["name"] / "weights" / "last.pt"
            last.parent.mkdir(parents=True, exist_ok=True)
            last.write_text("")

        def predict(self, source: Path, **options: Any) -> list[SimpleNamespace]:
            self.trainer.events.append(("predict", self.weights, entry(str(source))))
            obb = SimpleNamespace(
                xywhr=torch.tensor([[50.0, 20.0, 40.0, 10.0, 0.0]]),
                conf=torch.tensor([0.9]),
                cls=torch.zeros(1),
            )
            return [SimpleNamespace(obb=obb)]


def manifest() -> r49.Manifest:
    return r49.parse_manifest(
        json.dumps(
            {
                "version": r49.MANIFEST_VERSION,
                "id": "a",
                "layout": {"scale": "N"},
                "camera": {"resolution": {"width": 400, "height": 200}},
                "images": [
                    {"filename": name, "labeled_complete": True, "labels": []}
                    for name in NAMES
                ],
            }
        ).encode()
    )


def finished_run(tmp_path: Path) -> tuple[Path, Path]:
    """A dataset of one tile per image, and a run whose main model has written
    the held-out image's boxes."""
    data = tmp_path / "yolo"
    data.mkdir()
    frames = [
        {
            "archive": "a",
            "filename": name,
            "width": 200,
            "height": 100,
            "tiles": [{"stem": stem(f"a/{name}"), "x": 0, "y": 0}],
        }
        for name in NAMES
    ]
    (data / "tiles.json").write_text(json.dumps({"canvas": 64, "frames": frames}))
    (data / "r49-commit").write_text(f"{COMMIT}\n")
    run = tmp_path / "runs" / "n16"
    run.mkdir(parents=True)
    (run / "r49-commit").write_text(f"{COMMIT}\n")
    (run / "split.json").write_text(
        json.dumps(
            {
                "train": ["a/IMG_1.jpg", "a/IMG_2.jpg", "a/IMG_3.jpg"],
                "validation": ["a/IMG_4.jpg"],
                "held_out": HELD_OUT,
                "folds": FOLDS,
            }
        )
    )
    (run / "args.yaml").write_text(
        yaml.safe_dump(
            {
                "task": "obb",
                "mode": "train",
                "model": "yolo26n-obb.pt",
                "data": str(run / "data.yaml"),
                "epochs": 45,
                "time": None,
                "patience": 30,
                "batch": 2,
                "device": "cpu",
                "project": str(tmp_path / "runs"),
                "name": "n16",
                "seed": 1,
                "val": True,
                "degrees": 180.0,
                "save_dir": str(run),
            }
        )
    )
    write_predictions(
        run / FILENAME,
        [{"archive": "a", "image": "IMG_5.jpg", "main_model": True, "boxes": []}],
        COMMIT,
        0.25,
    )
    return data, run


@pytest.fixture
def trainer(monkeypatch: pytest.MonkeyPatch) -> Trainer:
    trainer = Trainer()
    monkeypatch.setattr(folds, "YOLO", trainer)
    return trainer


def test_each_fold_trains_on_the_other_two_and_predicts_its_own(tmp_path, trainer):
    data, run = finished_run(tmp_path)

    folds.train_folds(run, data, [manifest()], CONFIG)

    trainings = [event for event in trainer.events if event[0] == "train"]
    assert [lists for *_, lists in trainings] == [
        {"train": others, "val": others}
        for others in [
            ["a/IMG_2.jpg", "a/IMG_3.jpg", "a/IMG_4.jpg"],
            ["a/IMG_1.jpg", "a/IMG_3.jpg", "a/IMG_4.jpg"],
            ["a/IMG_1.jpg", "a/IMG_2.jpg"],
        ]
    ]
    # One at a time: each fold model trains, then predicts its own fold, before
    # the next one trains.
    lasts = [str(run / f"fold-{k}" / "weights" / "last.pt") for k in range(3)]
    assert [
        event[:2] if event[0] == "train" else event for event in trainer.events
    ] == [
        ("train", "yolo26n-obb.pt"),
        ("predict", lasts[0], "a/IMG_1.jpg"),
        ("train", "yolo26n-obb.pt"),
        ("predict", lasts[1], "a/IMG_2.jpg"),
        ("train", "yolo26n-obb.pt"),
        ("predict", lasts[2], "a/IMG_3.jpg"),
        ("predict", lasts[2], "a/IMG_4.jpg"),
    ]


def test_a_fold_trains_with_the_run_s_settings_for_a_fixed_length(tmp_path, trainer):
    data, run = finished_run(tmp_path)

    folds.train_folds(run, data, [manifest()], CONFIG)

    for k, (_, _, options, _) in enumerate(
        e for e in trainer.events if e[0] == "train"
    ):
        assert options["epochs"] == 45
        assert options["time"] is None
        assert (options["batch"], options["seed"], options["degrees"]) == (2, 1, 180.0)
        assert options["device"] == "cpu"
        # No validation is run between epochs, and none stops the training.
        assert options["val"] is False
        assert options["patience"] == 0
        assert Path(options["project"]) / options["name"] == run / f"fold-{k}"
        assert "save_dir" not in options


def test_the_predictions_file_holds_every_labeled_complete_image_once(
    tmp_path, trainer
):
    data, run = finished_run(tmp_path)

    folds.train_folds(run, data, [manifest()], CONFIG)

    written = json.loads((run / FILENAME).read_text())
    assert written["r49_commit"] == COMMIT
    assert [(i["image"], i["main_model"]) for i in written["images"]] == [
        ("IMG_1.jpg", False),
        ("IMG_2.jpg", False),
        ("IMG_3.jpg", False),
        ("IMG_4.jpg", False),
        ("IMG_5.jpg", True),
    ]
    assert [len(i["boxes"]) for i in written["images"]] == [1, 1, 1, 1, 0]


@pytest.mark.parametrize("name", [FILENAME, "split.json", "args.yaml"])
def test_the_fold_command_names_a_file_the_run_lacks_before_it_trains(
    tmp_path, trainer, name
):
    data, run = finished_run(tmp_path)
    (run / name).unlink()

    with pytest.raises(SystemExit, match=name):
        folds.train_folds(run, data, [manifest()], CONFIG)
    assert trainer.events == []


def test_the_fold_command_refuses_a_dataset_of_another_commit(tmp_path, trainer):
    data, run = finished_run(tmp_path)
    (data / "r49-commit").write_text("0" * 40 + "\n")

    with pytest.raises(SystemExit, match="r49"):
        folds.train_folds(run, data, [manifest()], CONFIG)
    assert trainer.events == []
