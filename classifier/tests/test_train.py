import csv
import json
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import torch
from graphs import write_model
from PIL import Image
from torch import nn

import classifier.model_tag
import classifier.train
from classifier import FORMAT, Classifier, Sensor
from classifier.cut import Shape
from classifier.data import Index
from classifier.patches import Cutter
from classifier.scoring import threshold
from classifier.train import FALSE_CLEAR, Setup, run
from classifier.train import predict as real_predict
from classifier.train import train as real_train

SHAPE = Shape(across_g=2.0, along_g=4.0, dpt=8.0)


class Tiny(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.conv = nn.Conv2d(3, 1, 3, padding=1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.conv(x).mean(dim=(1, 2, 3))


HELD_OUT = {("a", "3.jpg"), ("b", "3.jpg")}


def write_cache(
    cache: Path, held_out: bool = True, references: dict[str, str] | None = None
) -> None:
    """Archives of four placements, one image each, with an occupied and a clear position,
    on two tracks. ``references`` maps each archive to its reference image's hash; by default
    archives ``a`` and ``b`` with hashes of their own. The archives are at DPT 16 and the cache
    at 8. Image 3.jpg of each archive is held out, unless not ``held_out``; the others are
    dealt to the three folds. In every archive but ``a`` the clear position's track holds no
    car."""
    references = references or {"a": "aaaa", "b": "bbbb"}
    rng = np.random.default_rng(0)
    rows = []
    for k, archive in enumerate(references):
        first_placement = 4 * k
        (cache / "dpt8" / archive).mkdir(parents=True)
        for i in range(4):
            pixels = rng.integers(0, 256, (120, 160, 3), dtype=np.uint8)
            Image.fromarray(pixels).save(cache / "dpt8" / archive / f"{i}.jpg.png")
            for label, region, track, along_g, x, ahead, end_g, car_class in (
                ("occupied", "inside", 1, 4, 100, 0, "0.96", "stock.loco.steam"),
                ("clear", "end", 0, 7, 220, 3, "3.04" if archive == "a" else "", "stock"),
            ):
                rows.append(
                    {
                        "archive": archive,
                        "image": f"{i}.jpg",
                        "track": track,
                        "along_g": along_g,
                        "dpt": 16,
                        "x": x,
                        "y": 120,
                        "heading": 0,
                        "label": label,
                        "region": region,
                        "center_g": 1,
                        "placement": first_placement + i,
                        "ahead_g": ahead,
                        "behind_g": ahead,
                        "fold": "held-out" if held_out and i == 3 else i % 3,
                        "end_g": end_g,
                        "car_class": car_class if end_g else "",
                    }
                )
    with (cache / "index.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (cache / "references.json").write_text(json.dumps(references))


def test_training_writes_beside_each_model_the_json_file_that_run_time_reads(tmp_path: Path):
    write_cache(tmp_path / "cache")
    out = tmp_path / "out"

    metrics = run(
        tmp_path / "cache",
        out,
        {"tiny": Tiny},
        Setup(shape=SHAPE, steps=2, per_region=2),
        torch.device("cpu"),
    )

    t = metrics["tiny"]["threshold"]
    for name in ("tiny-fold0", "tiny-fold1", "tiny-fold2", "tiny"):
        assert (out / f"{name}.onnx").exists()
        assert json.loads((out / f"{name}.json").read_text()) == {
            "format": FORMAT,
            "across_g": 2.0,
            "along_g": 4.0,
            "dpt": 8.0,
            "threshold": t,
        }
    assert set(json.loads((out / "metrics.json").read_text())["tiny"]["folds"]) == {"0", "1", "2"}

    model = Classifier(out / "tiny.onnx")
    frame = np.full((120, 160, 3), 90, dtype=np.uint8)
    result = model.score(frame, [Sensor("s", 80.0, 60.0, 0.0)], 8.0)["s"]

    assert model.threshold == t
    assert result.p_occupied is not None
    assert result.patch is not None and result.patch.shape == (16, 32, 3)


def test_held_out_positions_train_no_model_are_in_no_fold_and_set_no_threshold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    write_cache(tmp_path / "cache")
    trained: list[set[tuple[str, str]]] = []
    predicted: list[tuple[set[tuple[str, str]], np.ndarray, np.ndarray]] = []

    def spy_train(model: nn.Module, cut: Cutter, index: Index, *args: Any) -> None:
        trained.append(images(index))
        real_train(model, cut, index, *args)

    def spy_predict(model: nn.Module, cut: Cutter, index: Index, *args: Any) -> np.ndarray:
        score = real_predict(model, cut, index, *args)
        predicted.append((images(index), score, index.occupied))
        return score

    monkeypatch.setattr(classifier.train, "train", spy_train)
    monkeypatch.setattr(classifier.train, "predict", spy_predict)

    metrics = run(
        tmp_path / "cache",
        tmp_path / "out",
        {"tiny": Tiny},
        Setup(shape=SHAPE, steps=2, per_region=2),
        torch.device("cpu"),
    )

    folded = {(a, f"{i}.jpg") for a in "ab" for i in range(3)}
    assert trained[3] == folded
    for k in range(3):
        assert predicted[k][0] == {("a", f"{k}.jpg"), ("b", f"{k}.jpg")}
        assert trained[k] == folded - predicted[k][0]
    assert predicted[3][0] == HELD_OUT
    assert len(trained) == len(predicted) == 4

    out_of_fold = np.concatenate([score for _, score, _ in predicted[:3]])
    occupied = np.concatenate([occupied for _, _, occupied in predicted[:3]])
    assert metrics["tiny"]["threshold"] == threshold(out_of_fold, occupied, FALSE_CLEAR)
    pooled = metrics["tiny"]["all"]["overall"]["false_clear"]
    assert pooled["n"] == 6
    for k in "012":
        assert metrics["tiny"]["folds"][k]["overall"]["false_clear"]["n"] == 2


def test_the_run_measures_the_published_model_on_the_held_out_positions_per_archive(
    tmp_path: Path,
):
    write_cache(tmp_path / "cache")

    metrics = run(
        tmp_path / "cache",
        tmp_path / "out",
        {"tiny": Tiny},
        Setup(shape=SHAPE, steps=2, per_region=2),
        torch.device("cpu"),
    )

    held_out = json.loads((tmp_path / "out" / "metrics.json").read_text())["tiny"]["held_out"]
    assert held_out == metrics["tiny"]["held_out"]
    assert set(held_out["archives"]) == {"a", "b"}
    for archive in ("a", "b"):
        rates = held_out["archives"][archive]["overall"]
        assert (rates["false_clear"]["n"], rates["false_occupied"]["n"]) == (1, 1)
    rates = held_out["all"]["overall"]
    assert (rates["false_clear"]["n"], rates["false_occupied"]["n"]) == (2, 2)


def test_the_run_counts_archives_that_share_a_reference_image_as_one_pose(tmp_path: Path):
    write_cache(tmp_path / "cache", references={"a": "1111", "b": "2222", "c": "1111"})

    metrics = run(
        tmp_path / "cache",
        tmp_path / "out",
        {"tiny": Tiny},
        Setup(shape=SHAPE, steps=2, per_region=2),
        torch.device("cpu"),
    )

    held_out = metrics["tiny"]["held_out"]
    assert set(held_out["archives"]) == {"a", "b", "c"}
    assert set(held_out["poses"]) == {"1111", "2222"}
    assert held_out["poses"]["1111"]["archives"] == ["a", "c"]
    assert held_out["poses"]["2222"]["archives"] == ["b"]

    def counts(rates: dict[str, Any]) -> np.ndarray:
        return np.array([[rates["overall"][k][c] for c in ("errors", "n")] for k in RATES])

    archives = held_out["archives"]
    for pose, members in (("1111", ("a", "c")), ("2222", ("b",))):
        summed = sum(counts(archives[a]) for a in members)
        assert (counts(held_out["poses"][pose]) == summed).all()


RATES = ("false_clear", "false_occupied")


@pytest.fixture(autouse=True)
def no_model_tag(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test reaches GitHub: there is no model tag unless a test gives one."""
    monkeypatch.setattr(classifier.model_tag, "newest", lambda: None)


def test_the_run_scores_the_newest_model_tag_on_the_held_out_positions_beside_its_own_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    write_cache(tmp_path / "cache")
    monkeypatch.setattr(classifier.model_tag, "newest", lambda: "classifier-model-2026-12-08b")
    downloaded: list[str] = []

    def download(tag: str, directory: Path) -> Path:
        downloaded.append(tag)
        return write_model(directory, threshold=0.7)

    monkeypatch.setattr(classifier.model_tag, "download", download)

    run(
        tmp_path / "cache",
        tmp_path / "out",
        {"tiny": Tiny},
        Setup(shape=SHAPE, steps=2, per_region=2),
        torch.device("cpu"),
    )

    figures = json.loads((tmp_path / "out" / "metrics.json").read_text())["tiny"]
    newest = figures["newest_model_tag"]
    assert downloaded == ["classifier-model-2026-12-08b"]
    assert (newest["tag"], newest["threshold"]) == ("classifier-model-2026-12-08b", 0.7)
    assert set(newest["archives"]) == set(figures["held_out"]["archives"]) == {"a", "b"}
    assert set(newest["poses"]) == set(figures["held_out"]["poses"]) == {"aaaa", "bbbb"}
    rates = newest["all"]["overall"]
    assert (rates["false_clear"]["n"], rates["false_occupied"]["n"]) == (2, 2)


def test_a_run_says_when_there_is_no_model_tag(tmp_path: Path):
    write_cache(tmp_path / "cache")

    metrics = run(
        tmp_path / "cache",
        tmp_path / "out",
        {"tiny": Tiny},
        Setup(shape=SHAPE, steps=2, per_region=2),
        torch.device("cpu"),
    )

    assert metrics["tiny"]["newest_model_tag"] == {
        "tag": None,
        "reason": "rails49/rails49 has no classifier model tag",
    }


def test_a_run_that_cannot_reach_github_says_so_and_keeps_its_own_figures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    write_cache(tmp_path / "cache")

    def offline() -> str:
        raise subprocess.CalledProcessError(128, ["git", "ls-remote"])

    monkeypatch.setattr(classifier.model_tag, "newest", offline)

    metrics = run(
        tmp_path / "cache",
        tmp_path / "out",
        {"tiny": Tiny},
        Setup(shape=SHAPE, steps=2, per_region=2),
        torch.device("cpu"),
    )

    newest = json.loads((tmp_path / "out" / "metrics.json").read_text())["tiny"]["newest_model_tag"]
    assert newest["tag"] is None
    assert newest["reason"].startswith("could not reach rails49/rails49: ")
    assert "held_out" in metrics["tiny"]


def test_a_run_with_nothing_held_out_measures_no_held_out_positions(tmp_path: Path):
    write_cache(tmp_path / "cache", held_out=False)

    metrics = run(
        tmp_path / "cache",
        tmp_path / "out",
        {"tiny": Tiny},
        Setup(shape=SHAPE, steps=2, per_region=2),
        torch.device("cpu"),
    )

    assert "held_out" not in metrics["tiny"]
    assert "newest_model_tag" not in metrics["tiny"]
    assert metrics["tiny"]["all"]["overall"]["false_clear"]["n"] == 8


def images(index: Index) -> set[tuple[str, str]]:
    return set(zip(index.archive.tolist(), index.image.tolist(), strict=True))


def test_a_run_holds_the_r49_commit_of_its_cache_and_a_run_from_local_archives_none(
    tmp_path: Path,
):
    cache, out = tmp_path / "cache", tmp_path / "out"
    write_cache(cache)
    commit = "3425d0e" + "0" * 33
    (cache / "r49-commit").write_text(f"{commit}\n")
    setup = Setup(shape=SHAPE, steps=2, per_region=2)

    run(cache, out, {"tiny": Tiny}, setup, torch.device("cpu"), final=False)
    assert (out / "r49-commit").read_text() == f"{commit}\n"

    (cache / "r49-commit").unlink()
    run(cache, out, {"tiny": Tiny}, setup, torch.device("cpu"), final=False)
    assert not (out / "r49-commit").exists()


REFERENCE = Path(__file__).parent / "cases" / "scored-positions.json"


def shape(value: Any) -> Any:
    """A JSON value's shape: each object's keys with their values' shapes, a list as the
    shape of its first entry, and a type name for the rest."""
    if isinstance(value, dict):
        return {key: shape(v) for key, v in value.items()}
    if isinstance(value, list):
        return [shape(value[0])]
    if isinstance(value, int | float):
        return "number"
    return type(value).__name__


def test_the_scored_positions_file_has_the_format_and_shape_of_occupancy_s_example(
    tmp_path: Path,
):
    write_cache(tmp_path / "cache")

    run(
        tmp_path / "cache",
        tmp_path / "out",
        {"tiny": Tiny},
        Setup(shape=SHAPE, steps=2, per_region=2),
        torch.device("cpu"),
    )

    written = json.loads((tmp_path / "out" / "scored-positions.json").read_text())
    reference = json.loads(REFERENCE.read_text())
    assert written["format"] == reference["format"] == "scored-positions-2"
    assert shape(written) == shape(reference)


def test_the_scored_positions_file_holds_each_position_once_with_its_model_s_score(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    cache, out = tmp_path / "cache", tmp_path / "out"
    write_cache(cache)
    commit = "3425d0e" + "0" * 33
    (cache / "r49-commit").write_text(f"{commit}\n")
    scored: dict[tuple[str, str, bool], Any] = {}
    models: list[str] = []

    def spy_predict(model: nn.Module, cut: Cutter, index: Index, *args: Any) -> np.ndarray:
        score = real_predict(model, cut, index, *args)
        models.append("fold" if len(models) < 3 else "published")
        for archive, image, occupied, s in zip(
            index.archive, index.image, index.occupied, score, strict=True
        ):
            # 4 decimals, or more where 4 would cross the threshold.
            scored[(str(archive), str(image), bool(occupied))] = pytest.approx(float(s), abs=5e-5)
        return score

    monkeypatch.setattr(classifier.train, "predict", spy_predict)

    metrics = run(
        cache, out, {"tiny": Tiny}, Setup(shape=SHAPE, steps=2, per_region=2), torch.device("cpu")
    )

    assert models == ["fold", "fold", "fold", "published"]
    written = json.loads((out / "scored-positions.json").read_text())
    assert written["r49_commit"] == commit
    assert written["threshold"] == metrics["tiny"]["threshold"]
    assert written["patch"] == {"across_g": 2.0, "along_g": 4.0}
    assert [(i["archive"], i["image"]) for i in written["images"]] == [
        (a, f"{k}.jpg") for a in "ab" for k in range(4)
    ]
    for image in written["images"]:
        a, f = image["archive"], image["image"]
        assert image["tracks"] == [
            {
                "track": 0,
                "along_g": [7],
                "x": [220],
                "y": [120],
                "occupied": [0],
                "score": [scored[(a, f, False)]],
                "end_g": [3.0 if a == "a" else None],
                "car_class": ["stock" if a == "a" else None],
            },
            {
                "track": 1,
                "along_g": [4],
                "x": [100],
                "y": [120],
                "occupied": [1],
                "score": [scored[(a, f, True)]],
                "end_g": [1.0],
                "car_class": ["stock.loco.steam"],
            },
        ]
