"""The drift check, on synthetic layouts that a camera has moved by known homographies."""

import io
import math

import numpy as np
import numpy.typing as npt
import pytest
from PIL import Image, ImageDraw

from occupancy_service.drift import Alignment, Blocks, DriftCheck, FailedFit, gray_of

type Plane = npt.NDArray[np.float32]
type Matrix = npt.NDArray[np.float64]

# A 4K camera at DPT 19.5, seen at half its width, with the focal length of an 86° diagonal field
# of view. The check works 960 px wide either way, so 0.05 G is a quarter of a working pixel.
W, H = 1920, 1080
DPT = 9.75
FOCAL = 1180.0
MARGIN = 120  # The scene's border around the reference, so that a moved view invents no edge.
CORNERS = np.array([(0, 0), (W - 1, 0), (0, H - 1), (W - 1, H - 1)], np.float64)
TEST_POINTS = np.array(
    [(x, y) for x in np.linspace(0, W - 1, 5) for y in np.linspace(0, H - 1, 5)], np.float64
)
TOO_FEW = FailedFit("too few usable blocks")


def _mapped(homography: Matrix, points: Matrix) -> Matrix:
    out = np.column_stack([points, np.ones(len(points))]) @ homography.T
    return out[:, :2] / out[:, 2:]


def _matrix(alignment: Alignment | FailedFit) -> Matrix:
    assert isinstance(alignment, Alignment)
    return np.array(alignment.homography).reshape(3, 3)


def _turned(
    pan: float = 0.0, tilt: float = 0.0, roll: float = 0.0, shift: tuple[float, float] = (0, 0)
) -> Matrix:
    """The homography of a camera that turns by these angles in radians and then slides by
    ``shift`` pixels: K R K⁻¹, with the principal point at the image centre."""
    k = np.array([[FOCAL, 0, (W - 1) / 2], [0, FOCAL, (H - 1) / 2], [0, 0, 1]])
    c, s = math.cos(pan), math.sin(pan)
    about_y = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    c, s = math.cos(tilt), math.sin(tilt)
    about_x = np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    c, s = math.cos(roll), math.sin(roll)
    about_z = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    turned = k @ about_z @ about_x @ about_y @ np.linalg.inv(k)
    slid = np.array([[1, 0, shift[0]], [0, 1, shift[1]], [0, 0, 1]])
    return slid @ turned / turned[2, 2]


def _smooth_noise(rng: np.random.Generator, every: int) -> Plane:
    """Noise with one value per ``every`` pixels, smoothed up to the scene's size."""
    width, height = W + 2 * MARGIN, H + 2 * MARGIN
    coarse = rng.random((height // every + 2, width // every + 2), np.float32)
    size = (coarse.shape[1] * every, coarse.shape[0] * every)
    smooth = Image.fromarray(coarse, "F").resize(size, Image.Resampling.BICUBIC)
    return np.asarray(smooth, np.float32)[:height, :width]


def _scene(seed: int = 49) -> Plane:
    """A layout larger than the reference: a table with texture at several scales, crossed by two
    tracks, each two rails a gauge apart on sleepers."""
    rng = np.random.default_rng(seed)
    table = 0.3 + 0.25 * _smooth_noise(rng, 64) + 0.15 * _smooth_noise(rng, 8)
    table += 0.08 * rng.random(table.shape, np.float32)
    image = Image.fromarray((np.clip(table, 0, 1) * 255).astype(np.uint8), "L")
    draw = ImageDraw.Draw(image)
    for (x0, y0), (x1, y1) in [((0, 300), (2200, 420)), ((200, 1300), (1500, 0))]:
        length = math.hypot(x1 - x0, y1 - y0)
        ux, uy = (x1 - x0) / length, (y1 - y0) / length
        ax, ay = -uy * DPT / 2, ux * DPT / 2  # Half a gauge across the track.
        for t in np.arange(0, length, DPT * 0.6):
            cx, cy = x0 + ux * t, y0 + uy * t
            ends = [(cx - 1.4 * ax, cy - 1.4 * ay), (cx + 1.4 * ax, cy + 1.4 * ay)]
            draw.line(ends, fill=70, width=3)
        for side in (-1, 1):
            draw.line([(x0 + side * ax, y0 + side * ay), (x1 + side * ax, y1 + side * ay)], 200, 2)
    return (np.asarray(image, np.float32) / 255).astype(np.float32)


def _view(scene: Plane, homography: Matrix | None = None) -> Plane:
    """What the camera sees of ``scene`` once it has moved by ``homography``, which takes a point
    of the reference to the same point in this view."""
    moved = np.eye(3) if homography is None else homography
    to_scene = np.array([[1, 0, MARGIN], [0, 1, MARGIN], [0, 0, 1]]) @ np.linalg.inv(moved)
    half = np.array([[1, 0, 0.5], [0, 1, 0.5], [0, 0, 1]])  # Pillow's pixels end at whole numbers.
    pillows = half @ to_scene @ np.linalg.inv(half)
    pillows /= pillows[2, 2]
    view = Image.fromarray(scene, "F").transform(
        (W, H), Image.Transform.PERSPECTIVE, tuple(pillows.ravel()[:8]), Image.Resampling.BILINEAR
    )
    return np.asarray(view, np.float32)


def _assert_puts_points_where(alignment: Alignment | FailedFit, homography: Matrix) -> None:
    """Within 0.05 G at every test point, the corners among them."""
    off = np.hypot(*(_mapped(_matrix(alignment), TEST_POINTS) - _mapped(homography, TEST_POINTS)).T)
    assert off.max() <= 0.05 * DPT


MOVES = {
    "shift": _turned(shift=(12.0, -15.0)),
    "tilt": _turned(tilt=0.0105),
    "pan": _turned(pan=-0.0095),
    "roll": _turned(roll=0.0175),
    "mix": _turned(pan=0.005, tilt=-0.004, roll=0.007, shift=(3.0, -3.0)),
}


@pytest.mark.parametrize("move", MOVES.values(), ids=MOVES.keys())
def test_the_alignment_puts_points_where_the_camera_moved_them(move: Matrix) -> None:
    moved = np.hypot(*(_mapped(move, CORNERS) - CORNERS).T).max()
    assert 1.5 * DPT < moved <= 2 * DPT
    scene = _scene()
    _assert_puts_points_where(DriftCheck(_view(scene)).read(_view(scene, move)), move)


def test_a_camera_that_has_not_moved_gives_the_identity_with_no_error() -> None:
    scene = _scene()
    alignment = DriftCheck(_view(scene), [(100.0, 100.0)]).read(_view(scene))
    _assert_puts_points_where(alignment, np.eye(3))
    assert isinstance(alignment, Alignment)
    assert alignment.homography[8] == 1
    assert alignment.error_px < 0.05 * DPT
    assert alignment.px < 0.05 * DPT


def test_the_alignment_carries_the_largest_movement_at_any_sensor() -> None:
    scene = _scene()
    move = MOVES["roll"]
    sensors = [(960.0, 540.0), (1800.0, 1000.0), (900.0, 500.0)]
    alignment = DriftCheck(_view(scene), sensors).read(_view(scene, move))
    assert isinstance(alignment, Alignment)
    farthest = np.hypot(*(_mapped(move, np.array(sensors)) - sensors).T).max()
    assert alignment.px == pytest.approx(farthest, abs=0.05 * DPT)


def test_with_no_sensors_the_largest_movement_is_0() -> None:
    scene = _scene()
    alignment = DriftCheck(_view(scene)).read(_view(scene, MOVES["shift"]))
    assert isinstance(alignment, Alignment)
    assert alignment.px == 0


def test_a_change_in_lighting_gives_the_same_alignment() -> None:
    scene = _scene()
    move = MOVES["mix"]
    lit = 0.1 + 0.6 * _view(scene, move) ** 1.3 + np.linspace(0, 0.15, W, dtype=np.float32)
    _assert_puts_points_where(DriftCheck(_view(scene)).read(lit.astype(np.float32)), move)


def test_a_moving_train_gives_the_same_alignment() -> None:
    train = 0.2 + 0.6 * np.random.default_rng(3).random((260, 900), np.float32)
    before, after = _scene(), _scene()
    before[400:660, 300:1200] = train
    after[400:660, 360:1260] = train  # 6 G along the table while the camera moves.
    move = MOVES["mix"]
    _assert_puts_points_where(DriftCheck(_view(before)).read(_view(after, move)), move)


def test_a_measure_counts_the_blocks_and_the_fit_leaves_out_those_a_train_moved() -> None:
    train = 0.2 + 0.6 * np.random.default_rng(3).random((260, 900), np.float32)
    before, after = _scene(), _scene()
    before[400:660, 300:1200] = train
    after[400:660, 360:1260] = train
    check = DriftCheck(_view(before))
    fit, blocks = check.measure(_view(after, MOVES["mix"]))
    assert fit == check.read(_view(after, MOVES["mix"]))
    assert blocks.total == 14 * 7  # 960 x 540 in blocks of 128 that overlap by half.
    assert blocks.total >= blocks.usable > blocks.kept >= 16


def test_a_measure_of_a_failed_fit_counts_its_blocks() -> None:
    rng = np.random.default_rng(5)
    reference, frame = (0.4 + 0.01 * rng.standard_normal((2, H, W))).astype(np.float32)
    assert DriftCheck(reference).measure(frame) == (TOO_FEW, Blocks(98, 0, 0))


def test_a_blank_table_is_a_failed_fit() -> None:
    rng = np.random.default_rng(5)
    reference, frame = (0.4 + 0.01 * rng.standard_normal((2, H, W))).astype(np.float32)
    assert DriftCheck(reference).read(frame) == TOO_FEW


def test_texture_in_one_direction_only_is_a_failed_fit() -> None:
    rng = np.random.default_rng(6)
    stripes = np.tile(rng.random(W + 40, np.float32), (H, 1))
    noise = 0.01 * rng.standard_normal((2, H, W))
    reference = (stripes[:, :W] + noise[0]).astype(np.float32)
    frame = (stripes[:, 7 : W + 7] + noise[1]).astype(np.float32)
    assert DriftCheck(reference).read(frame) == TOO_FEW


def test_a_frame_of_another_size_is_stretched_onto_the_reference() -> None:
    """The alignment then ends in that frame's pixels."""
    scene = _scene()
    move = MOVES["mix"]
    small = Image.fromarray(_view(scene, move), "F").resize((W // 2, H // 2))
    alignment = DriftCheck(_view(scene)).read(np.asarray(small, np.float32))
    halved = np.array([[0.5, 0, -0.25], [0, 0.5, -0.25], [0, 0, 1]])  # Pixel centre to centre.
    expected = _mapped(halved @ move, TEST_POINTS)
    off = np.hypot(*(_mapped(_matrix(alignment), TEST_POINTS) - expected).T)
    assert off.max() <= 0.05 * DPT / 2


def test_the_smallest_number_of_usable_blocks_is_a_setting() -> None:
    scene = _scene()
    assert DriftCheck(_view(scene), min_blocks=10_000).read(_view(scene)) == TOO_FEW


def test_the_block_size_and_the_working_width_are_settings() -> None:
    scene = _scene()
    move = MOVES["mix"]
    check = DriftCheck(_view(scene), block_size=96, working_width=1280)
    _assert_puts_points_where(check.read(_view(scene, move)), move)


def test_a_reference_too_small_to_hold_a_block_is_refused() -> None:
    with pytest.raises(ValueError, match="too small"):
        DriftCheck(np.zeros((16, 64), np.float32))


def test_gray_is_rec_601_luma_from_0_to_1() -> None:
    out = io.BytesIO()
    Image.fromarray(np.array([[[255, 0, 0], [0, 255, 0]]], np.uint8)).save(out, "PNG")
    assert gray_of(out.getvalue())[0].tolist() == pytest.approx([0.299, 0.587], abs=1e-6)
