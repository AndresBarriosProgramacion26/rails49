import numpy as np
import pytest

from classifier.data import Index
from classifier.scoring import false_clear, report, threshold


def test_confidence_intervals_resample_whole_placements():
    # Placement 0 misses all 10 of its occupied positions; placement 1 none of 990.
    score = np.r_[np.zeros(10), np.ones(990)]
    occupied = np.ones(1000, dtype=bool)
    placement = np.r_[np.zeros(10, int), np.ones(990, int)]

    rate = false_clear(score, occupied, placement, 0.5, np.random.default_rng(0))

    # Resampling positions would give about 1% ± 0.6%.
    assert (rate.errors, rate.n) == (10, 1000)
    assert rate.rate == pytest.approx(0.01)
    assert (rate.low, rate.high) == (0.0, 1.0)


def test_the_threshold_leaves_at_most_the_allowed_share_of_occupied_positions_below_it():
    occupied_scores = np.linspace(0.01, 1, 2000)
    score = np.r_[occupied_scores, np.zeros(5)]
    occupied = np.r_[np.ones(2000, bool), np.zeros(5, bool)]

    t = threshold(score, occupied, 0.001)

    assert np.sum(occupied_scores < t) == 2


def test_the_report_gives_the_rates_of_the_regions_inside_end_and_elsewhere():
    # One occupied position inside a train, one near its end, and two clear elsewhere.
    region = np.array(["inside", "end", "elsewhere", "elsewhere"])
    occupied = np.array([True, True, False, False])
    n = len(region)
    index = Index(
        dpt=8.0,
        archive=np.full(n, "a"),
        image=np.full(n, "0.jpg"),
        x=np.zeros(n),
        y=np.zeros(n),
        heading=np.zeros(n),
        occupied=occupied,
        region=region,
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

    rates = report(np.where(occupied, 1.0, 0.0), index, 0.5, np.random.default_rng(0))["region"]

    assert {r: (v["false_clear"]["n"], v["false_occupied"]["n"]) for r, v in rates.items()} == {
        "inside": (1, 0),
        "end": (1, 0),
        "elsewhere": (0, 2),
    }
