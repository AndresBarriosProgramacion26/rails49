"""Train the three folds of a finished run and add their predictions to its
predictions file.

Each labeled-complete image that is not held out gets boxes from a model that
did not train on it, by the data rule in rails49/.github `docs/MODELS.md`.
The folds are the run's `split.json` `folds`. Fold `k` trains on the other two
folds with the settings of the run's training, which Ultralytics saved in
`runs/<name>/args.yaml`, and writes into `runs/<name>/fold-<k>/`: the lists
`train.txt`, `val.txt` and `test.txt`, the `data.yaml` that names them, and
Ultralytics' output, its weights in `weights/`.

A fold trains for the run's `epochs`, or its `time` where the run set one.
Validation is off and early stopping with it. `val.txt` is the training list,
which Ultralytics validates on after the last epoch, and `test.txt` is the
fold's own images. The fold model keeps its last weights, `weights/last.pt`,
and predicts its fold at full precision. Its boxes go into the run's
`predictions.json` with `main_model: false`, beside the held-out images' boxes
`train.py` wrote, after each fold.

The folds train one at a time.

Usage:
    uv run python folds.py runs/<name> [--data ../dataset/yolo]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import r49
import yaml
from ultralytics import YOLO

from predictions import FILENAME, predict_images, write_predictions
from split import read_corpus, write_lists
from train import REPO, detector_config


def train_folds(
    run: Path, data: Path, manifests: list[r49.Manifest], config: dict[str, Any]
) -> None:
    """Train the folds of the finished `run` on the dataset `data`, one at a
    time, and add each fold model's boxes for its own fold to the run's
    predictions file. `config` is the `detector` section of `config.yaml`."""
    for name in (FILENAME, "split.json", "args.yaml"):
        if not (run / name).exists():
            raise SystemExit(
                f"{run} has no {name}. The folds need a run that train.py finished."
            )
    commit = _commit(run)
    if _commit(data) != commit:
        raise SystemExit(
            f"{data} was exported from r49 at {_commit(data)}, and {run} at "
            f"{commit}. Export the run's commit first."
        )
    folds = json.loads((run / "split.json").read_text())["folds"]
    settings = yaml.safe_load((run / "args.yaml").read_text())
    settings.pop("save_dir")
    for k, fold in enumerate(folds):
        others = sorted(e for j, f in enumerate(folds) if j != k for e in f)
        directory = run / f"fold-{k}"
        write_lists(data, directory, others, others, fold, config["classes"])
        print(f"🔁 fold {k}: {len(others)} train, {len(fold)} predicted → {directory}")
        YOLO(settings["model"]).train(
            **{
                **settings,
                "data": str((directory / "data.yaml").resolve()),
                "project": str(run),
                "name": directory.name,
                "exist_ok": True,
                "val": False,
                # 0 turns early stopping off.
                "patience": 0,
            }
        )
        model = YOLO(directory / "weights" / "last.pt", task="obb")
        write_predictions(
            run / FILENAME,
            predict_images(
                model,
                fold,
                data,
                manifests,
                config,
                settings["device"],
                main_model=False,
            ),
            commit,
            config["confidence_threshold"],
            add=True,
        )


def _commit(directory: Path) -> str | None:
    path = directory / "r49-commit"
    return path.read_text().strip() if path.exists() else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="The finished run, runs/<name>.")
    parser.add_argument(
        "--data",
        type=Path,
        default=REPO / "dataset" / "yolo",
        help="The dataset root the run trained on.",
    )
    args = parser.parse_args()

    tiles = json.loads((args.data / "tiles.json").read_text())
    manifests, _ = read_corpus(Path(tiles["archives"]))
    train_folds(args.run, args.data, manifests, detector_config())
    print(f"🔎 {args.run / FILENAME}")


if __name__ == "__main__":
    main()
