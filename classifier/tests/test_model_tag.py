import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from graphs import write_model
from PIL import Image

from classifier import model_tag
from classifier.data import HELD_OUT, Index
from classifier.model_tag import measure, newest_of


def test_the_newest_model_tag_is_the_latest_date_and_letter_among_classifier_model_tags():
    tags = [
        "2026.12.3",
        "classifier-model-2026-12-08",
        "classifier-model-2026-12-09",
        "classifier-model-2026-12-08b",
        "detector-model-2026-12-10",
    ]
    assert newest_of(tags) == "classifier-model-2026-12-09"
    assert newest_of(["classifier-model-2026-12-09b", "classifier-model-2026-12-09"]) == (
        "classifier-model-2026-12-09b"
    )


def test_tags_with_no_classifier_model_tag_have_no_newest():
    assert newest_of(["2026.12.1", "detector-model-2026-12-10", "model-2026-12-09"]) is None


def held_out(archives: dict[str, int]) -> tuple[Index, dict[tuple[str, str], np.ndarray]]:
    """One held-out image of each archive, at DPT 8, of one brightness, with an occupied and a
    clear position."""
    rows = [(a, label) for a in archives for label in (True, False)]
    n = len(rows)
    index = Index(
        dpt=8.0,
        archive=np.array([a for a, _ in rows]),
        image=np.full(n, "0.jpg"),
        x=np.full(n, 80.0),
        y=np.full(n, 60.0),
        heading=np.zeros(n),
        occupied=np.array([occupied for _, occupied in rows]),
        region=np.full(n, "inside"),
        center_g=np.ones(n),
        placement=np.array([list(archives).index(a) for a, _ in rows]),
        ahead_g=np.full(n, np.nan),
        behind_g=np.full(n, np.nan),
        fold=np.full(n, HELD_OUT),
        track=np.zeros(n, dtype=np.int64),
        along_g=np.arange(n),
        archive_dpt=np.full(n, 8.0),
        end_g=np.full(n, np.nan),
        car_class=np.full(n, ""),
    )
    images = {(a, "0.jpg"): np.full((120, 160, 3), v, dtype=np.uint8) for a, v in archives.items()}
    return index, images


REFERENCES = {"a": "aaaa", "b": "bbbb"}


def counts(rates: dict[str, Any]) -> list[tuple[int, int]]:
    """Errors and positions, false clear then false occupied, of all regions together."""
    overall = rates["overall"]
    return [(overall[k]["errors"], overall[k]["n"]) for k in ("false_clear", "false_occupied")]


def test_a_model_is_scored_with_its_own_patch_size_and_threshold_per_archive_and_in_total(
    tmp_path: Path,
):
    # The model scores a patch by its brightness: about 0.96 for "a", 0.50 for "b".
    model = write_model(tmp_path, threshold=0.7)
    index, images = held_out({"a": 230, "b": 128})

    figures = measure(model, images, index, np.random.default_rng(0), REFERENCES)

    assert figures["threshold"] == 0.7
    assert set(figures["archives"]) == {"a", "b"}
    assert counts(figures["archives"]["a"]) == [(0, 1), (1, 1)]
    assert counts(figures["archives"]["b"]) == [(1, 1), (0, 1)]
    assert counts(figures["poses"]["bbbb"]) == [(1, 1), (0, 1)]
    assert counts(figures["all"]) == [(1, 2), (1, 2)]


def write_cache(cache: Path, index: Index, images: dict[tuple[str, str], np.ndarray]) -> None:
    for (archive, image), frame in images.items():
        directory = cache / f"dpt{index.dpt:g}" / archive
        directory.mkdir(parents=True, exist_ok=True)
        Image.fromarray(frame).save(directory / f"{image}.png")


def unreadable_format(directory: Path) -> None:
    write_model(directory, format=2)


def missing_threshold(directory: Path) -> None:
    json_file = write_model(directory).with_suffix(".json")
    settings = json.loads(json_file.read_text())
    del settings["threshold"]
    json_file.write_text(json.dumps(settings))


def not_an_onnx_file(directory: Path) -> None:
    write_model(directory).write_bytes(b"not a model")


@pytest.mark.parametrize(
    "spoil",
    [unreadable_format, missing_threshold, not_an_onnx_file],
    ids=["format", "key", "onnx"],
)
def test_a_model_tag_the_run_cannot_read_is_recorded_with_the_reason(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    spoil: Callable[[Path], None],
):
    index, images = held_out({"a": 230})
    write_cache(tmp_path / "cache", index, images)

    def download(tag: str, directory: Path) -> Path:
        spoil(directory)
        model = directory / "model.onnx"
        model.with_suffix(".json").rename(directory / "classifier.json")
        return model.rename(directory / "classifier.onnx")

    monkeypatch.setattr(model_tag, "newest", lambda: "classifier-model-2026-01-01")
    monkeypatch.setattr(model_tag, "download", download)

    figures = model_tag.figures(tmp_path / "cache", index, np.random.default_rng(0), REFERENCES)

    assert set(figures) == {"tag", "reason"}
    assert figures["tag"] == "classifier-model-2026-01-01"
    assert "classifier-model-2026-01-01" in figures["reason"]
    assert f" newest model tag not scored: {figures['reason']}" in capsys.readouterr().out


def test_a_position_outside_the_cached_image_is_left_out_of_the_figures(tmp_path: Path):
    model = write_model(tmp_path, threshold=0.7)
    index, images = held_out({"a": 230})
    # The second position, clear, lies just past the right edge of the 160 px image.
    index.x[1] = 160.0

    figures = measure(model, images, index, np.random.default_rng(0), REFERENCES)

    assert counts(figures["all"]) == [(0, 1), (0, 0)]
