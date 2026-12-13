import json
from pathlib import Path

import numpy as np

from classifier import scored_positions
from classifier.cut import Shape
from classifier.data import Index


def scores_read_back(tmp_path: Path, score: list[float], threshold: float) -> list[float]:
    """Write positions with ``score`` at ``threshold`` and read their scores back."""
    n = len(score)
    index = Index(
        dpt=8.0,
        archive=np.full(n, "a"),
        image=np.full(n, "0.jpg"),
        x=np.zeros(n),
        y=np.zeros(n),
        heading=np.zeros(n),
        occupied=np.zeros(n, dtype=bool),
        region=np.full(n, "elsewhere"),
        center_g=np.ones(n),
        placement=np.arange(n),
        ahead_g=np.full(n, np.nan),
        behind_g=np.full(n, np.nan),
        fold=np.zeros(n, dtype=np.int64),
        track=np.zeros(n, dtype=np.int64),
        along_g=np.arange(n),
        archive_dpt=np.full(n, 8.0),
        end_g=np.full(n, np.nan),
        car_class=np.full(n, ""),
    )
    scored_positions.write(tmp_path, [(index, np.array(score))], threshold, Shape(), None)
    written = json.loads((tmp_path / "scored-positions.json").read_text())
    assert written["threshold"] == threshold
    return written["images"][0]["tracks"][0]["score"]


def test_a_score_just_under_the_threshold_reads_back_under_it(tmp_path: Path):
    # At 4 decimals 0.734559 is 0.7346, at or above the threshold.
    (score,) = scores_read_back(tmp_path, [0.734559], 0.73456)

    assert score < 0.73456


def test_a_score_just_above_the_threshold_reads_back_at_or_above_it(tmp_path: Path):
    # At 4 decimals 0.734541 is 0.7345, under the threshold.
    (score,) = scores_read_back(tmp_path, [0.734541], 0.73454)

    assert score >= 0.73454


def test_a_score_at_the_threshold_reads_back_at_it(tmp_path: Path):
    # The threshold is a score of the run, and at 4 decimals this one is 0.7345.
    (score,) = scores_read_back(tmp_path, [0.734541], 0.734541)

    assert score >= 0.734541


def test_scores_far_from_the_threshold_have_4_decimals(tmp_path: Path):
    assert scores_read_back(tmp_path, [0.123456, 0.987654, 0.734541], 0.5) == [
        0.1235,
        0.9877,
        0.7345,
    ]
