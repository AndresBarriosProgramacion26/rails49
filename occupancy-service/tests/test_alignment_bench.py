"""The alignment bench's scoring, on a synthetic frame: the bench itself runs outside the gate."""

import numpy as np
import pytest
from PIL import Image

from bench.alignment import LIGHTS, Setting, moves, score

W, H = 1280, 720
DPT = 6.5
FOCAL = 1180.0 * W / 1920


def _frame(seed: int = 49) -> np.ndarray:
    """Smooth noise at two scales, as a table seen from above."""
    rng = np.random.default_rng(seed)
    planes = []
    for every in (64, 8):
        coarse = rng.random((H // every + 2, W // every + 2), np.float32)
        size = (coarse.shape[1] * every, coarse.shape[0] * every)
        smooth = Image.fromarray(coarse, "F").resize(size, Image.Resampling.BICUBIC)
        planes.append(np.asarray(smooth, np.float32)[:H, :W])
    return (0.3 + 0.35 * planes[0] + 0.25 * planes[1]).astype(np.float32)


def test_each_move_moves_the_farthest_corner_by_its_gauges() -> None:
    corners = np.array([(0, 0, 1), (W - 1, 0, 1), (0, H - 1, 1), (W - 1, H - 1, 1)], float)
    for move in moves((W, H), DPT, FOCAL, [0.5, 2]):
        moved = corners @ move.homography.T
        farthest = np.hypot(*(moved[:, :2] / moved[:, 2:] - corners[:, :2]).T).max()
        assert farthest == pytest.approx(move.gauges * DPT, rel=0.01), move.name


def test_a_frame_moved_by_a_known_homography_is_scored_near_0() -> None:
    frame = _frame()
    setting = Setting(working_width=640, block_size=64, min_blocks=16, tolerance_g=0.25)
    records = list(
        score(frame, [frame], [(640.0, 360.0)], DPT, FOCAL, [1, 2], ["same", "side"], [setting])
    )
    assert len(records) == (1 + 5 * 2) * 2
    for record in records:
        assert record.failed is None and not record.past, record
        assert record.corners_g < 0.05 and record.sensors_g < 0.05, record
        assert record.kept >= 16


def test_the_lights_change_the_frame() -> None:
    frame = _frame()
    for name, light in LIGHTS.items():
        lit = light(frame)
        assert lit.shape == frame.shape and lit.dtype == np.float32
        assert name == "same" or not np.allclose(lit, frame)
