"""How the camera has moved since the archive's reference image, sampled on its own thread.

The check fits an alignment: the homography that takes a point of the reference image to the same
point of the layout in a frame. Both images go to Rec. 601 luma at a working width and are cut into
overlapping blocks. Each block's shift is the peak of the whitened cross-power spectrum, so the
lighting drops out with the magnitude, refined to sub-pixel. A block counts as much as its peak is
high, so blank table and parallel rails, whose peaks are low, count for little or nothing. A robust
fit of the homography to the shifts drops the blocks a train moved.
"""

import io
import logging
import math
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import ClassVar, Protocol

import numpy as np
import numpy.typing as npt
import r49
from PIL import Image

from occupancy_service.capture import Frame
from occupancy_service.delays import Runs

_log = logging.getLogger(__name__)

type Gray = npt.NDArray[np.float32]
"""Height × width, row-major, from 0 to 1."""

type Point = tuple[float, float]
"""x and y in pixels of the reference image."""

type _Matrix = npt.NDArray[np.float64]

WORKING_WIDTH = 960
BLOCK_SIZE = 128
MIN_BLOCKS = 16
_MIN_BLOCK_SIZE = 32
_NO_PHASE = 1e-12  # A bin weaker than this holds no phase to read.
# A block's peak must stand this many times above the spread of the correlation of two unrelated
# blocks, which is about 1 / the block size.
_PEAK_OVER_CHANCE = 10.0
_INLIER_LAG = 2.0  # Working pixels from the fit within which a block's shift agrees with it.
_TRIES = 200  # Sets of four blocks the robust fit tries.
_REFITS = 3
_POLL = 0.05  # Seconds between looks for a first frame, or for a reload to give a reference.
_JOIN_WAIT = 2.0  # Seconds stop() waits for the thread, which may be in the middle of a reading.

_NO_READING_YET = "no reading yet"
_NO_REFERENCE_IMAGE = "no reference image"
_NO_ARCHIVE = "no archive"
_DPT_UNRESOLVED = "DPT unresolved"
_CHECK_FAILED = "check failed"
_TOO_FEW_BLOCKS = "too few usable blocks"


def gray_of(image: bytes) -> Gray:
    """An encoded image in Rec. 601 luma. Raises what Pillow raises when it does not decode."""
    with Image.open(io.BytesIO(image)) as opened:
        return luma_of(opened.convert("RGB"))


def luma_of(image: Image.Image) -> Gray:
    """An RGB image in Rec. 601 luma."""
    rgb = np.asarray(image, np.float64)
    luma = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    return (luma / 255).astype(np.float32)


def warped(image: Image.Image, homography: npt.ArrayLike, size: tuple[int, int]) -> Image.Image:
    """``image`` resampled at ``size``: each pixel is the point of ``image`` that ``homography``,
    3 × 3, takes it to, read bilinearly, with whole numbers at pixel centres. Pixels with nothing
    there are black."""
    # Pillow puts pixel edges at whole numbers, and the homography pixel centres.
    to_edges = np.array([[1, 0, 0.5], [0, 1, 0.5], [0, 0, 1]])
    matrix = to_edges @ np.asarray(homography, np.float64) @ np.linalg.inv(to_edges)
    data = tuple(float(n) for n in (matrix / matrix[2, 2]).ravel()[:8])
    return image.transform(
        size, Image.Transform.PERSPECTIVE, data, Image.Resampling.BILINEAR, fillcolor=0
    )


def in_reference_pose(frame: Image.Image, alignment: "Alignment") -> Image.Image:
    """``frame`` in the reference image's pose, at the frame's size. Pixels with nothing there
    are black."""
    to_reference = _stretch(frame.size, alignment.reference_size)
    homography = np.array(alignment.homography, np.float64).reshape(3, 3) @ to_reference
    return warped(frame, homography, frame.size)


def _resampled(plane: Gray, width: int, height: int) -> Gray:
    """``plane`` stretched to exactly this size: bilinear, sampling at pixel centres."""
    if plane.shape == (height, width):
        return plane
    rows, columns = plane.shape

    def sampled(
        count: int, source: int
    ) -> tuple[npt.NDArray[np.intp], npt.NDArray[np.intp], npt.NDArray[np.floating]]:
        at = np.clip((np.arange(count) + 0.5) * (source / count) - 0.5, 0, source - 1)
        low = np.floor(at).astype(np.intp)
        return low, np.minimum(low + 1, source - 1), at - low

    y0, y1, fy = sampled(height, rows)
    x0, x1, fx = sampled(width, columns)
    top = plane[y0][:, x0] * (1 - fx) + plane[y0][:, x1] * fx
    bottom = plane[y1][:, x0] * (1 - fx) + plane[y1][:, x1] * fx
    return (top * (1 - fy)[:, None] + bottom * fy[:, None]).astype(np.float32)


def _block_size(width: int, height: int, size: int) -> int:
    """``size``, halving for a plane too small for it."""
    while size > min(width, height):
        size >>= 1
    if size < _MIN_BLOCK_SIZE:
        raise ValueError(f"a {width}x{height} image is too small to hold a block")
    return size


def _starts(length: int, size: int) -> range:
    """Where blocks of ``size`` start, half a block apart, with the leftover split between ends."""
    step = size // 2
    count = (length - size) // step + 1
    first = (length - size - (count - 1) * step) // 2
    return range(first, first + count * step, step)


def _stretch(working: tuple[int, int], to: tuple[int, int]) -> _Matrix:
    """Working pixels to pixels of an image of size ``to``, each pixel's centre to its centre."""
    sx, sy = to[0] / working[0], to[1] / working[1]
    return np.array([[sx, 0, sx / 2 - 0.5], [0, sy, sy / 2 - 0.5], [0, 0, 1]])


def points_through(homography: _Matrix, points: _Matrix) -> _Matrix:
    """``points``, n × 2, through ``homography``, or through each of a stack of them."""
    out = np.concatenate([points, np.ones((len(points), 1))], axis=1) @ np.swapaxes(
        homography, -1, -2
    )
    return out[..., :2] / out[..., 2:]


def _rows(start: _Matrix, end: _Matrix) -> tuple[_Matrix, _Matrix]:
    """The linear equations, two per pair of points, in the first eight numbers of the
    homography that takes each ``start`` to its ``end``, the ninth being 1."""
    x, y = start[..., 0], start[..., 1]
    u, v = end[..., 0], end[..., 1]
    one, zero = np.ones_like(x), np.zeros_like(x)
    across = np.stack([x, y, one, zero, zero, zero, -u * x, -u * y], axis=-1)
    down = np.stack([zero, zero, zero, x, y, one, -v * x, -v * y], axis=-1)
    a = np.stack([across, down], axis=-2).reshape(*x.shape[:-1], -1, 8)
    b = np.stack([u, v], axis=-1).reshape(*x.shape[:-1], -1)
    return a, b


def _homographies(numbers: _Matrix) -> _Matrix:
    return np.concatenate([numbers, np.ones((*numbers.shape[:-1], 1))], axis=-1).reshape(
        *numbers.shape[:-1], 3, 3
    )


def _least_squares(start: _Matrix, end: _Matrix, weights: npt.NDArray[np.float64]) -> _Matrix:
    a, b = _rows(start, end)
    root = np.repeat(np.sqrt(weights), 2)
    return _homographies(np.linalg.lstsq(a * root[:, None], b * root, rcond=None)[0])


def _robust_fit(
    start: _Matrix, end: _Matrix, weights: npt.NDArray[np.float64], within: float
) -> tuple[_Matrix, npt.NDArray[np.bool_]]:
    """The homography from ``start`` to ``end``, and which pairs it takes to within ``within`` of
    their end. It tries the homographies through sets of four pairs, keeps the one the most pairs
    agree with, and fits those pairs again by weighted least squares. The sets are the same on
    every call."""
    sets = np.random.default_rng(0).random((_TRIES, len(start))).argsort(axis=1)[:, :4]
    a, b = _rows(start[sets], end[sets])
    solvable = np.abs(np.linalg.det(a)) > 1e-9
    tried = _homographies(np.linalg.solve(a[solvable], b[solvable][..., None])[..., 0])
    agree = np.hypot(*np.moveaxis(points_through(tried, start) - end, -1, 0)) <= within
    inliers = agree[np.argmax(agree.sum(axis=1))] if len(tried) else np.zeros(len(start), bool)
    homography = np.eye(3)
    for _ in range(_REFITS):
        if inliers.sum() < 4:
            break
        homography = _least_squares(start[inliers], end[inliers], weights[inliers])
        inliers = np.hypot(*(points_through(homography, start) - end).T) <= within
    return homography, inliers


@dataclass(frozen=True)
class Alignment:
    """``homography`` takes a point of the reference image to the same point in the frame, in
    each image's pixels, with whole numbers at pixel centres: nine numbers, row by row, the last 1.
    ``error_px`` is how far the shifts of the blocks the fit kept disagree with it: their root mean
    square, weighted as in the fit. ``px`` is the largest movement it gives at any sensor. Both are
    in pixels of the reference. ``reference_size`` is the reference image's width and height."""

    homography: tuple[float, ...]
    error_px: float
    px: float
    reference_size: tuple[int, int]


def point_and_angle_through(
    homography: Sequence[float], x: float, y: float, angle: float
) -> tuple[float, float, float]:
    """A point through ``homography``, nine numbers row by row, and a direction at that point
    through the homography's local linear part. ``angle`` is in radians."""
    h = homography
    w = h[6] * x + h[7] * y + h[8]
    u = (h[0] * x + h[1] * y + h[2]) / w
    v = (h[3] * x + h[4] * y + h[5]) / w
    dx, dy = math.cos(angle), math.sin(angle)
    du = (h[0] - u * h[6]) * dx + (h[1] - u * h[7]) * dy
    dv = (h[3] - v * h[6]) * dx + (h[4] - v * h[7]) * dy
    return u, v, math.atan2(dv, du)


def inverse(homography: Sequence[float]) -> tuple[float, ...]:
    """The homography that undoes ``homography``, nine numbers row by row, the last 1."""
    undone = np.linalg.inv(np.array(homography, np.float64).reshape(3, 3))
    return tuple(float(n) for n in (undone / undone[2, 2]).ravel())


@dataclass(frozen=True)
class FailedFit:
    """No alignment, and why."""

    reason: str


@dataclass(frozen=True)
class Blocks:
    """The blocks of one reading: all of them, the usable ones, and those the fit kept. None are
    kept when too few are usable to fit."""

    total: int
    usable: int
    kept: int


class DriftCheck:
    """Alignments against one reference image. The reference's half of the work is done once."""

    def __init__(
        self,
        reference: Gray,
        sensors: Sequence[Point] = (),
        *,
        working_width: int = WORKING_WIDTH,
        block_size: int = BLOCK_SIZE,
        min_blocks: int = MIN_BLOCKS,
    ) -> None:
        """``sensors`` are where ``px`` is measured. A fit that keeps fewer than ``min_blocks``
        blocks fails. Raises ``ValueError`` for a reference too small to hold a block."""
        rows, columns = reference.shape
        self._width = min(working_width, columns)
        self._height = max(1, math.floor(rows * self._width / columns + 0.5))
        self._size = _block_size(self._width, self._height, block_size)
        self._min_blocks = min_blocks
        self._reference_size = (columns, rows)
        self._to_reference = _stretch((self._width, self._height), self._reference_size)
        self._sensors = np.array(sensors, np.float64).reshape(-1, 2)
        size = self._size
        tops, lefts = _starts(self._height, size), _starts(self._width, size)
        middle = (size - 1) / 2
        self._centres = np.array(
            [(left + middle, top + middle) for top in tops for left in lefts], np.float64
        )
        self._grid = (tops.start, lefts.start, len(tops), len(lefts))
        hann = 0.5 * (1 - np.cos(2 * np.pi * np.arange(size) / (size - 1)))
        self._window = np.outer(hann, hann)
        self._reference = self._spectra(reference)

    def read(self, frame: Gray) -> Alignment | FailedFit:
        """The alignment of ``frame``, at any size, stretched onto the reference's shape."""
        return self.measure(frame)[0]

    def measure(self, frame: Gray) -> tuple[Alignment | FailedFit, Blocks]:
        """What ``read`` answers, and the blocks it had."""
        cross = self._spectra(frame) * np.conj(self._reference)
        magnitude = np.abs(cross)
        whitened = np.divide(
            cross, magnitude, out=np.zeros_like(cross), where=magnitude >= _NO_PHASE
        )
        lags, peaks = self._peaks(np.real(np.fft.ifft2(whitened)))
        sharp = peaks * self._size >= _PEAK_OVER_CHANCE
        if sharp.sum() < max(4, self._min_blocks):
            return FailedFit(_TOO_FEW_BLOCKS), Blocks(len(sharp), int(sharp.sum()), 0)
        # A block's two windows overlap around half its shift either side of its centre.
        start = self._centres[sharp] - lags[sharp] / 2
        end = self._centres[sharp] + lags[sharp] / 2
        weights = peaks[sharp]
        # The fit runs on coordinates from -1 to 1 across the working width.
        half = self._width / 2
        unit = np.array([[1 / half, 0, -1], [0, 1 / half, -self._height / self._width], [0, 0, 1]])
        fitted, kept = _robust_fit(
            points_through(unit, start), points_through(unit, end), weights, _INLIER_LAG / half
        )
        working = np.linalg.inv(unit) @ fitted @ unit
        blocks = Blocks(len(sharp), int(sharp.sum()), int(kept.sum()))
        if kept.sum() < max(4, self._min_blocks):
            return FailedFit(_TOO_FEW_BLOCKS), blocks
        rows, columns = frame.shape
        to_frame = _stretch((self._width, self._height), (columns, rows))
        from_reference = np.linalg.inv(self._to_reference)
        homography = to_frame @ working @ from_reference
        in_reference = self._to_reference @ working @ from_reference
        off = points_through(
            in_reference, points_through(self._to_reference, start[kept])
        ) - points_through(self._to_reference, end[kept])
        error = math.sqrt(np.average(np.sum(off**2, axis=1), weights=weights[kept]))
        moved = np.hypot(*(points_through(in_reference, self._sensors) - self._sensors).T)
        alignment = Alignment(
            tuple(float(n) for n in (homography / homography[2, 2]).ravel()),
            error,
            float(moved.max(initial=0.0)),
            self._reference_size,
        )
        return alignment, blocks

    def _peaks(
        self, correlation: npt.NDArray[np.float64]
    ) -> tuple[_Matrix, npt.NDArray[np.float64]]:
        """Each block's lag as x and y, to sub-pixel, and the height of its peak. The transform
        wraps, so a lag past halfway is a negative one."""
        size = self._size
        count = len(correlation)
        lag_y, lag_x = np.divmod(np.argmax(correlation.reshape(count, -1), axis=1), size)
        block = np.arange(count)
        peak = correlation[block, lag_y, lag_x]

        def vertex(before: npt.NDArray[np.float64], after: npt.NDArray[np.float64]) -> _Matrix:
            """The fraction of a pixel from the peak to the top, toward its larger neighbour."""
            toward = np.maximum(np.maximum(before, after), 0)
            fraction = toward / np.maximum(toward + peak, _NO_PHASE)
            return np.where(after >= before, fraction, -fraction)

        dx = vertex(
            correlation[block, lag_y, (lag_x - 1) % size],
            correlation[block, lag_y, (lag_x + 1) % size],
        )
        dy = vertex(
            correlation[block, (lag_y - 1) % size, lag_x],
            correlation[block, (lag_y + 1) % size, lag_x],
        )
        half = size / 2
        x = np.where(lag_x > half, lag_x - size, lag_x) + dx
        y = np.where(lag_y > half, lag_y - size, lag_y) + dy
        return np.stack([x, y], axis=1).astype(np.float64), peak

    def _spectra(self, plane: Gray) -> npt.NDArray[np.complex128]:
        """The FFT of each block, its mean taken out and windowed."""
        size = self._size
        top, left, rows, columns = self._grid
        resampled = _resampled(plane, self._width, self._height).astype(np.float64)
        step = size // 2
        views = np.lib.stride_tricks.sliding_window_view(resampled, (size, size))
        blocks = views[top::step, left::step][:rows, :columns].reshape(-1, size, size)
        blocks = blocks - blocks.mean(axis=(1, 2), keepdims=True)
        return np.fft.fft2(blocks * self._window)


class Check(Protocol):
    """Alignments against one reference: a ``DriftCheck``, or a test's fake."""

    def read(self, frame: Gray) -> Alignment | FailedFit: ...


@dataclass(frozen=True)
class DriftReading:
    """A fit, or a failed one, and the drift tolerance, in pixels of the reference image. Exactly at
    the tolerance is not past it."""

    fit: Alignment | FailedFit
    tolerance_px: float

    @property
    def past(self) -> bool:
        return isinstance(self.fit, FailedFit) or self.fit.error_px > self.tolerance_px


@dataclass(frozen=True)
class DriftUnmeasured:
    """No reading to go by, and why. L1 goes on as if the camera had not moved."""

    reason: str
    past: ClassVar[bool] = False


@dataclass(frozen=True)
class _Reference:
    """What a reload says to measure against. It is compared by identity, so that each reload
    builds the check anew, as the file may hold other bytes under the same name."""

    archive: r49.R49Archive
    filename: str
    tolerance_px: float


class DriftMonitor:
    """Reads the newest frame every ``every`` seconds on its own thread, and keeps the last answer.

    ``reading()`` only takes that answer, so a slow check holds up nothing that asks for it. Each
    answer replaces the last, with no smoothing. An answer lasts through a reload until the next
    reading, under the reload's drift tolerance, unless the reload leaves nothing to measure
    against. ``runs`` records each reading of a frame.
    """

    def __init__(
        self,
        every: float,
        tolerance_g: float,
        latest: Callable[[], Frame | None],
        make_check: Callable[[Gray, Sequence[Point]], Check] = DriftCheck,
    ) -> None:
        self._every = every
        self._tolerance_g = tolerance_g
        self._latest = latest
        self._make_check = make_check
        self._lock = threading.Lock()
        self._reference: _Reference | None = None
        self._reading: DriftReading | DriftUnmeasured = DriftUnmeasured(_NO_READING_YET)
        self.runs = Runs()
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None

    def use(self, archive: r49.R49Archive | None, dpt: float | None) -> None:
        """Measure against the image this archive's manifest names as its reference from now on,
        with its DPT. The thread builds the check, so this does not wait for the image to decode.
        None is no archive."""
        held = archive is not None and archive.manifest.reference in archive.entries()
        if archive is None or not held or dpt is None:
            reason = (
                _NO_ARCHIVE if archive is None else _DPT_UNRESOLVED if held else _NO_REFERENCE_IMAGE
            )
            with self._lock:
                self._reference, self._reading = None, DriftUnmeasured(reason)
            return
        reference = _Reference(archive, archive.manifest.reference, self._tolerance_g * dpt)
        with self._lock:
            self._reference = reference
            if isinstance(self._reading, DriftUnmeasured):
                self._reading = DriftUnmeasured(_NO_READING_YET)
            else:
                self._reading = DriftReading(self._reading.fit, reference.tolerance_px)

    def reading(self) -> DriftReading | DriftUnmeasured:
        with self._lock:
            return self._reading

    def fit(self, frame: Gray) -> DriftReading | None:
        """A fit of ``frame`` of its own, on the caller's thread, which changes nothing here. None
        with nothing to measure against. Raises what building or reading the check raises."""
        with self._lock:
            reference = self._reference
        if reference is None:
            return None
        image = reference.archive.image(reference.filename)
        if image is None:
            return None
        check = self._make_check(gray_of(image), ())
        return DriftReading(check.read(frame), reference.tolerance_px)

    def start(self) -> None:
        self._stopping.clear()
        self._thread = threading.Thread(target=self._run, name="drift", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        if self._thread is not None:
            self._thread.join(_JOIN_WAIT)
            self._thread = None

    def _run(self) -> None:
        built_for: _Reference | None = None
        check: Check | None = None
        while not self._stopping.is_set():
            with self._lock:
                reference = self._reference
            if reference is not built_for:
                built_for, check = reference, None if reference is None else self._build(reference)
            frame = self._latest()
            if reference is None or check is None or frame is None:
                self._stopping.wait(_POLL)
                continue
            with self.runs.run():
                reading = self._read(check, frame, reference)
            self._settle(reference, reading)
            self._stopping.wait(self._every)

    def _build(self, reference: _Reference) -> Check | None:
        """The check against ``reference``. None, with the reading saying why, when there is none.
        It is not tried again before the next reload, which is the one way the archive changes."""
        try:
            image = reference.archive.image(reference.filename)
            if image is not None:
                sensors = [(s.x, s.y) for s in reference.archive.sensors]
                return self._make_check(gray_of(image), sensors)
            self._settle(reference, DriftUnmeasured(_NO_REFERENCE_IMAGE))
        except Exception:  # A failed check is reported, whatever an image or an archive raises.
            _log.exception("building the drift check on %r failed", reference.filename)
            self._settle(reference, DriftUnmeasured(_CHECK_FAILED))
        return None

    def _read(
        self, check: Check, frame: Frame, reference: _Reference
    ) -> DriftReading | DriftUnmeasured:
        try:
            return DriftReading(check.read(gray_of(frame.jpeg)), reference.tolerance_px)
        except Exception:  # A failed check is reported, and the next sample tries again.
            _log.exception("reading drift failed")
            return DriftUnmeasured(_CHECK_FAILED)

    def _settle(self, reference: _Reference, reading: DriftReading | DriftUnmeasured) -> None:
        """Take ``reading``, unless a reload has replaced what it was measured against."""
        with self._lock:
            if self._reference is reference:
                self._reading = reading
