"""The alignment bench: how well the drift check fits an alignment on real frames, moved by known
homographies. How to run it and what it prints is in the README, under "The alignment bench". It is
a measurement, not part of the gate."""

import argparse
import csv
import dataclasses
import itertools
import math
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import numpy.typing as npt
import r49
from PIL import Image

from occupancy_service.drift import (
    BLOCK_SIZE,
    MIN_BLOCKS,
    WORKING_WIDTH,
    Alignment,
    DriftCheck,
    DriftReading,
    Gray,
    Point,
    gray_of,
    points_through,
    warped,
)
from occupancy_service.l1 import L1Settings
from occupancy_service.live_check import fetch_latest

type Matrix = npt.NDArray[np.float64]

_NO_SENSORS = b'{"sensors": []}'  # What an archive with no sensors file has.

# Each kind of move as a direction in pan, tilt and roll, in pixels at the frame's centre for pan
# and tilt and at its corners for roll, and a slide in x and y.
_KINDS = {
    "slide": (0.0, 0.0, 0.0, 0.8, -0.6),
    "pan": (1.0, 0.0, 0.0, 0.0, 0.0),
    "tilt": (0.0, 1.0, 0.0, 0.0, 0.0),
    "roll": (0.0, 0.0, 1.0, 0.0, 0.0),
    "mix": (1.0, -0.8, 0.6, 0.3, -0.3),
}


def _ramp(frame: Gray) -> Gray:
    across = np.linspace(0.6, 1.2, frame.shape[1], dtype=np.float32)
    return np.clip(frame * across, 0, 1).astype(np.float32)


LIGHTS: dict[str, Callable[[Gray], Gray]] = {
    "same": lambda frame: frame,
    "dim": lambda frame: (frame * 0.6).astype(np.float32),
    "bright": lambda frame: np.clip(frame * 1.4, 0, 1).astype(np.float32),
    "side": _ramp,  # Lit from one side: 0.6 times at the left to 1.2 times at the right.
}


@dataclass(frozen=True)
class Move:
    """``homography`` takes a frame's pixels to where the moved camera sees them."""

    name: str
    gauges: float
    homography: Matrix


@dataclass(frozen=True)
class Setting:
    working_width: int
    block_size: int
    min_blocks: int
    tolerance_g: float


@dataclass(frozen=True)
class Record:
    """One fit. Errors are in gauges and NaN for a failed fit, or for no sensors."""

    setting: Setting
    frame: int
    move: str
    light: str
    failed: str | None
    past: bool
    corners_g: float
    sensors_g: float
    error_g: float
    total: int
    usable: int
    kept: int
    ms: float


def _shifted(x: float, y: float) -> Matrix:
    return np.array([[1, 0, x], [0, 1, y], [0, 0, 1]], np.float64)


def _corners(width: int, height: int) -> Matrix:
    return np.array([(0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1)], float)


def _turned(direction: Sequence[float], size: tuple[int, int], focal: float) -> Matrix:
    """K R K⁻¹ for a camera turned by ``direction``, then slid, with the principal point at the
    frame's centre."""
    pan_px, tilt_px, roll_px, slide_x, slide_y = direction
    width, height = size
    pan, tilt, roll = pan_px / focal, tilt_px / focal, roll_px / (math.hypot(width, height) / 2)
    k = np.array([[focal, 0, (width - 1) / 2], [0, focal, (height - 1) / 2], [0, 0, 1]])
    c, s = math.cos(pan), math.sin(pan)
    about_y = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    c, s = math.cos(tilt), math.sin(tilt)
    about_x = np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    c, s = math.cos(roll), math.sin(roll)
    about_z = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    turned = _shifted(slide_x, slide_y) @ k @ about_z @ about_x @ about_y @ np.linalg.inv(k)
    return turned / turned[2, 2]


def _farthest(homography: Matrix, size: tuple[int, int]) -> float:
    corners = _corners(*size)
    return float(np.hypot(*(points_through(homography, corners) - corners).T).max())


def moves(size: tuple[int, int], dpt: float, focal: float, gauges: Iterable[float]) -> list[Move]:
    """The camera standing still, then each kind of move by each of ``gauges``."""
    out = [Move("still", 0.0, np.eye(3))]
    for g in gauges:
        for kind, unit in _KINDS.items():
            scale = g * dpt
            for _ in range(4):  # A move is close to linear in its scale at these sizes.
                farthest = _farthest(_turned([scale * n for n in unit], size, focal), size)
                scale *= g * dpt / farthest
            homography = _turned([scale * n for n in unit], size, focal)
            out.append(Move(f"{kind} {g:g} G", g, homography))
    return out


def _warped(frame: Gray, homography: Matrix, margin: int) -> Gray:
    """What a camera moved by ``homography`` sees of ``frame``, cut down by ``margin`` on every
    side."""
    height, width = frame.shape
    view = warped(
        Image.fromarray(frame, "F"),
        np.linalg.inv(homography) @ _shifted(margin, margin),
        (width - 2 * margin, height - 2 * margin),
    )
    return np.asarray(view, np.float32)


def _off_g(fitted: Matrix, true: Matrix, points: Matrix, dpt: float) -> float:
    """The largest distance, in gauges in the reference, between where ``true`` puts ``points``
    back and where they are."""
    if not len(points):
        return math.nan
    back = points_through(np.linalg.inv(true) @ fitted, points)
    return float(np.hypot(*(back - points).T).max()) / dpt


def score(
    reference: Gray,
    frames: Iterable[Gray],
    sensors: Sequence[Point],
    dpt: float,
    focal: float,
    gauges: Sequence[float],
    lights: Sequence[str],
    settings: Sequence[Setting],
) -> Iterator[Record]:
    """Each frame, moved by each move and lit by each light, fitted with each setting."""
    height, width = reference.shape
    all_moves = moves((width, height), dpt, focal, gauges)
    margin = 2 + math.ceil(
        max(_farthest(np.linalg.inv(m.homography), (width, height)) for m in all_moves)
    )
    cut = (width - 2 * margin, height - 2 * margin)
    corners = _corners(*cut)
    inside = [(x - margin, y - margin) for x, y in sensors]
    sensor_points = np.array(
        [(x, y) for x, y in inside if 0 <= x <= cut[0] - 1 and 0 <= y <= cut[1] - 1], float
    ).reshape(-1, 2)
    to_cut = _shifted(-margin, -margin)
    still = reference[margin : height - margin, margin : width - margin]
    checks = {
        setting: DriftCheck(
            still,
            working_width=setting.working_width,
            block_size=setting.block_size,
            min_blocks=setting.min_blocks,
        )
        for setting in settings
    }
    for index, frame in enumerate(frames):
        for move in all_moves:
            view = _warped(frame, move.homography, margin)
            true = to_cut @ move.homography @ np.linalg.inv(to_cut)
            for light in lights:
                lit = LIGHTS[light](view)
                for setting, check in checks.items():
                    started = time.perf_counter()
                    fit, blocks = check.measure(lit)
                    ms = (time.perf_counter() - started) * 1000
                    past = DriftReading(fit, setting.tolerance_g * dpt).past
                    failed, corners_g, sensors_g, error_g = None, math.nan, math.nan, math.nan
                    if isinstance(fit, Alignment):
                        fitted = np.array(fit.homography).reshape(3, 3)
                        corners_g = _off_g(fitted, true, corners, dpt)
                        sensors_g = _off_g(fitted, true, sensor_points, dpt)
                        error_g = fit.error_px / dpt
                    else:
                        failed = fit.reason
                    yield Record(
                        setting,
                        index,
                        move.name,
                        light,
                        failed,
                        past,
                        corners_g,
                        sensors_g,
                        error_g,
                        blocks.total,
                        blocks.usable,
                        blocks.kept,
                        ms,
                    )


def _fetch(base: str, seconds: float, every: float) -> tuple[bytes, bytes, list[bytes]]:
    """The manifest, the sensors file, and a frame about every ``every`` seconds for ``seconds``."""
    with urllib.request.urlopen(f"{base}/archive/manifest.json", timeout=10) as answer:
        manifest = answer.read()
    try:
        with urllib.request.urlopen(f"{base}/archive/sensors.json", timeout=10) as answer:
            sensors = answer.read()
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        sensors = _NO_SENSORS
    frames: list[bytes] = []
    last: str | None = None
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        query = "" if last is None else "?after=" + urllib.parse.quote(last)
        fields, parts = fetch_latest(f"{base}/latest{query}", 10)
        frame_id = fields.get("frame_id")
        if "frame" in parts and frame_id != last:
            frames.append(parts["frame"].body)
            last = frame_id
            print(f"frame {len(frames)}", file=sys.stderr)
        time.sleep(every)
    return manifest, sensors, frames


def _load(folder: Path) -> tuple[bytes, bytes, list[bytes]]:
    frames = [path.read_bytes() for path in sorted(folder.glob("frame-*.jpg"))]
    sensors = folder / "sensors.json"
    sensors_file = sensors.read_bytes() if sensors.is_file() else _NO_SENSORS
    return (folder / "manifest.json").read_bytes(), sensors_file, frames


def _save(folder: Path, manifest: bytes, sensors: bytes, frames: Sequence[bytes]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "manifest.json").write_bytes(manifest)
    (folder / "sensors.json").write_bytes(sensors)
    for index, frame in enumerate(frames):
        (folder / f"frame-{index:03d}.jpg").write_bytes(frame)


def _median_max(values: Sequence[float]) -> str:
    kept = [v for v in values if not math.isnan(v)]
    return f"{statistics.median(kept):6.3f} {max(kept):6.3f}" if kept else f"{'-':>6} {'-':>6}"


def _row(name: str, records: Sequence[Record]) -> str:
    failed = sum(r.failed is not None for r in records)
    past = sum(r.past for r in records)
    return (
        f"{name:<14} {len(records):>5} {failed:>6} {past:>5}"
        f"  {_median_max([r.corners_g for r in records])}"
        f"  {_median_max([r.sensors_g for r in records])}"
        f"  {_median_max([r.error_g for r in records])}"
        f"  {min(r.usable for r in records):>6} {statistics.median(r.usable for r in records):>6g}"
        f"  {min(r.kept for r in records):>4} {statistics.median(r.kept for r in records):>6g}"
        f"  {statistics.median(r.ms for r in records):>6.0f}"
    )


def report(records: Sequence[Record]) -> None:
    """One table per setting: a row per move, then a row per light, then all fits."""
    write = sys.stdout.write
    for setting, group in itertools.groupby(
        sorted(records, key=lambda r: dataclasses.astuple(r.setting)), key=lambda r: r.setting
    ):
        rows = list(group)
        write(
            f"\nworking width {setting.working_width} px, block size {setting.block_size} px, "
            f"min blocks {setting.min_blocks}, tolerance {setting.tolerance_g:g} G, "
            f"{rows[0].total} blocks\n"
        )
        write(
            f"{'':<14} {'fits':>5} {'failed':>6} {'past':>5}"
            f"  {'corners G':>13}  {'sensors G':>13}  {'error G':>13}"
            f"  {'usable':>13}  {'kept':>11}  {'ms':>6}\n"
            f"{'':<14} {'':>5} {'':>6} {'':>5}"
            f"  {'median':>6} {'max':>6}  {'median':>6} {'max':>6}  {'median':>6} {'max':>6}"
            f"  {'min':>6} {'median':>6}  {'min':>4} {'median':>6}  {'median':>6}\n"
        )
        for by in ("move", "light"):
            for name in dict.fromkeys(getattr(r, by) for r in rows):
                write(_row(name, [r for r in rows if getattr(r, by) == name]) + "\n")
        write(_row("all", rows) + "\n")


def _write_csv(path: Path, records: Sequence[Record]) -> None:
    with path.open("w", newline="") as out:
        writer = csv.writer(out)
        names = [f.name for f in dataclasses.fields(Setting)]
        names += [f.name for f in dataclasses.fields(Record)][1:]
        writer.writerow(names)
        for r in records:
            writer.writerow([*dataclasses.astuple(r.setting), *dataclasses.astuple(r)[1:]])


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="How well the drift check fits an alignment.")
    parser.add_argument(
        "source", help="the service's base URL, such as http://box:8000/live, or a saved folder"
    )
    parser.add_argument("--seconds", type=float, default=30, help="how long to take frames for")
    parser.add_argument("--every", type=float, default=1, help="seconds between frames taken")
    parser.add_argument("--save", type=Path, help="a folder to save the frames and manifest in")
    parser.add_argument("--csv", type=Path, help="a file to write every fit to")
    parser.add_argument("--dpt", type=float, help="in place of the archive's calibration")
    parser.add_argument("--fov", type=float, default=86, help="the lens's diagonal field of view")
    parser.add_argument(
        "--gauges", type=float, nargs="+", default=[0.5, 1, 2], help="how far each move goes"
    )
    parser.add_argument("--lights", nargs="+", default=list(LIGHTS), choices=list(LIGHTS))
    parser.add_argument("--working-width", type=int, nargs="+", default=[WORKING_WIDTH])
    parser.add_argument("--block-size", type=int, nargs="+", default=[BLOCK_SIZE])
    parser.add_argument("--min-blocks", type=int, nargs="+", default=[MIN_BLOCKS])
    parser.add_argument(
        "--tolerance-g", type=float, nargs="+", default=[L1Settings.drift_tolerance_g]
    )
    args = parser.parse_args(argv)

    folder = Path(args.source)
    if folder.is_dir():
        manifest_bytes, sensors_bytes, jpegs = _load(folder)
    else:
        manifest_bytes, sensors_bytes, jpegs = _fetch(
            args.source.rstrip("/"), args.seconds, args.every
        )
    if args.save:
        _save(args.save, manifest_bytes, sensors_bytes, jpegs)
    if not jpegs:
        sys.exit("no frames")
    manifest = r49.parse_manifest(manifest_bytes)
    sensors = r49.parse_sensors_file(sensors_bytes).sensors
    dpt = args.dpt or r49.calibration_fit(manifest).dpt
    if dpt is None:
        sys.exit("the archive's calibration gives no DPT: pass --dpt")
    frames = [gray_of(jpeg) for jpeg in jpegs]
    height, width = frames[0].shape
    focal = math.hypot(width, height) / 2 / math.tan(math.radians(args.fov) / 2)
    settings = [
        Setting(*values)
        for values in itertools.product(
            args.working_width, args.block_size, args.min_blocks, args.tolerance_g
        )
    ]
    print(
        f"{len(frames)} frames at {width} x {height}, DPT {dpt:g}, "
        f"{len(sensors)} sensors, focal length {focal:.0f} px",
        file=sys.stderr,
    )
    records: list[Record] = []
    for record in score(
        frames[0],
        frames[1:] or frames,
        [(s.x, s.y) for s in sensors],
        dpt,
        focal,
        args.gauges,
        args.lights,
        settings,
    ):
        if not records or record.frame != records[-1].frame:
            print(f"scoring frame {record.frame + 1}", file=sys.stderr)
        records.append(record)
    report(records)
    if args.csv:
        _write_csv(args.csv, records)


if __name__ == "__main__":
    main()
