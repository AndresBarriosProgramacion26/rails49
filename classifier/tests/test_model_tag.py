from pathlib import Path
from typing import Any

import numpy as np
from graphs import write_model

from classifier.data import HELD_OUT, Index
from classifier.model_tag import measure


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
    )
    images = {(a, "0.jpg"): np.full((120, 160, 3), v, dtype=np.uint8) for a, v in archives.items()}
    return index, images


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

    figures = measure(model, images, index, np.random.default_rng(0))

    assert figures["threshold"] == 0.7
    assert set(figures["archives"]) == {"a", "b"}
    assert counts(figures["archives"]["a"]) == [(0, 1), (1, 1)]
    assert counts(figures["archives"]["b"]) == [(1, 1), (0, 1)]
    assert counts(figures["all"]) == [(1, 2), (1, 2)]
