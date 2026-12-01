"""``sensor-bench``: how the processing time per frame grows with the number of sensors, on
recorded frames. The README's "The sensor bench" section gives the command line."""

import argparse
import bisect
import json
import logging
import math
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any, get_args

import classifier
import numpy as np
import r49
from classifier.runtime import Engine

from occupancy_service.capture import decode
from occupancy_service.engine_choice import AUTO
from occupancy_service.l1 import L1Settings, L1Stats, Scorer, load_scorer, patch_inside
from occupancy_service.setup import (
    FOLDER,
    Processor,
    Setup,
    read_processor,
    setup_in,
    setup_json,
    setup_of,
)

_log = logging.getLogger(__name__)

_PROG = "sensor-bench"
_COUNTS = (0, 10, 100, 1000)
_FRAMES = 300
_SETUP = Path("/archives") / FOLDER  # The setup folder beside the archives on a box.
FILE = "bench.json"
_STEP_PX = 1.0  # About how far apart the samples are that a track's length is measured from.


@dataclass(frozen=True)
class Fit:
    """A straight line through the mean processing times against the sensors scored: a fixed part
    and a cost per sensor, in milliseconds, and each mean's distance above the line."""

    fixed_ms: float
    per_sensor_ms: float
    from_line_ms: tuple[float, ...]


def fit(points: Sequence[tuple[int, float]]) -> Fit:
    """The least-squares line through ``points``, each the sensors scored and the mean time. It
    needs two different sensor counts."""
    n = len(points)
    mean_x = sum(x for x, _ in points) / n
    mean_y = sum(y for _, y in points) / n
    slope = sum((x - mean_x) * (y - mean_y) for x, y in points) / sum(
        (x - mean_x) ** 2 for x, _ in points
    )
    fixed = mean_y - slope * mean_x
    return Fit(fixed, slope, tuple(y - (fixed + slope * x) for x, y in points))


def sensors_along(tracks: Sequence[r49.Track], count: int) -> list[classifier.Sensor]:
    """``count`` sensors spaced evenly along ``tracks``, taken one after the other as one line,
    each half a spacing from where the line starts and ends, heading where its track runs."""
    # Each sample's distance along the line, with its segment and where on that segment it is.
    samples: list[tuple[float, r49.Segment, float]] = []
    length = 0.0
    for track in tracks:
        for a, b in pairwise(track.nodes):
            curve = r49.segment(a, b)
            n = max(4, math.ceil(math.hypot(b.x - a.x, b.y - a.y) / _STEP_PX))
            last = r49.point_at(curve, 0)
            samples.append((length, curve, 0.0))
            for k in range(1, n + 1):
                here = r49.point_at(curve, k / n)
                length += math.hypot(here.x - last.x, here.y - last.y)
                samples.append((length, curve, k / n))
                last = here
    distances = [sample[0] for sample in samples]
    sensors = []
    for index in range(count):
        at = (index + 0.5) * length / count
        after = max(1, bisect.bisect_left(distances, at))
        (d0, curve, t0), (d1, _, t1) = samples[after - 1], samples[after]
        t = t0 + (t1 - t0) * (at - d0) / (d1 - d0)
        point = r49.point_at(curve, t)
        sensors.append(
            classifier.Sensor(f"bench-{index}", point.x, point.y, r49.heading_at(curve, t))
        )
    return sensors


@dataclass(frozen=True)
class Count:
    """The processing times per frame, in milliseconds, with ``sensors_asked`` made along the
    tracks and ``sensors_scored`` of them inside the frame."""

    sensors_asked: int
    sensors_scored: int
    frames: int
    mean_ms: float
    p5_ms: float
    p95_ms: float
    longest_ms: float


def _timed(
    scorer: Scorer,
    jpegs: Sequence[bytes],
    sensors: Sequence[classifier.Sensor],
    dpt: float,
    frames: int,
) -> Count:
    """``frames`` frames decoded, cut and scored as the service does, cycling through ``jpegs``.
    One more frame goes first, untimed, as a model may set itself up for a new number of
    patches."""
    times: list[float] = []
    scored = 0
    for index in range(frames + 1):
        start = time.perf_counter()
        image = decode(jpegs[index % len(jpegs)])
        assert image is not None  # main() decodes each frame first.
        size = (image.shape[1], image.shape[0])
        inside = [s for s in sensors if patch_inside(s, scorer.shape, dpt, size)]
        scorer.score(image, inside, dpt)
        if index > 0:
            times.append((time.perf_counter() - start) * 1000)
        scored = len(inside)
    p5, p95 = np.percentile(times, [5, 95])
    return Count(
        len(sensors),
        scored,
        frames,
        float(np.mean(times)),
        float(p5),
        float(p95),
        max(times),
    )


@dataclass(frozen=True)
class Bench:
    """The times per frame at each count, and the line through their means."""

    counts: tuple[Count, ...]
    fit: Fit


def bench_json(bench: Bench) -> dict[str, Any]:
    """``bench`` as ``bench.json`` holds it beside the setup: each count with its distance from
    the line, and the line's fixed part and cost per sensor."""
    return {
        "counts": [
            {**asdict(c), "from_line_ms": off}
            for c, off in zip(bench.counts, bench.fit.from_line_ms, strict=True)
        ],
        "fit": {"fixed_ms": bench.fit.fixed_ms, "per_sensor_ms": bench.fit.per_sensor_ms},
    }


class StoredBench:
    """The bench result in ``folder``'s ``bench.json``, with the setup it was measured on.
    ``processor`` is the machine's, for that setup. The file is read once, here. One that cannot
    be read is logged, left, and not used."""

    def __init__(self, folder: Path, processor: Processor) -> None:
        self._processor = processor
        self._stored = _read(folder / FILE)

    def on(self, stats: L1Stats) -> Bench | None:
        """The stored bench result, when it was measured on the setup ``stats`` is of: the same
        frame size, processor, engine, device and classifier version. None with none stored, for
        another setup, and while no model has loaded."""
        if self._stored is None or stats.classifier is None:
            return None
        setup, bench = self._stored
        running = setup_of(stats.camera.frame_size, self._processor, stats.classifier)
        return bench if _scoring(running) == _scoring(setup) else None


def _scoring(setup: Setup) -> tuple[Any, ...]:
    return (
        setup.frame_size,
        setup.processor,
        setup.engine,
        setup.device,
        setup.classifier_version,
    )


def _read(file: Path) -> tuple[Setup, Bench] | None:
    try:
        stored = json.loads(file.read_bytes())
        return setup_in(stored["setup"]), _bench_in(stored)
    except FileNotFoundError:
        return None
    except Exception:  # Whatever a file this did not write holds.
        _log.exception("cannot read the bench result in %s", file)
        return None


def _bench_in(stored: Mapping[str, Any]) -> Bench:
    counts = stored["counts"]
    line = stored["fit"]
    fixed, per_sensor = float(line["fixed_ms"]), float(line["per_sensor_ms"])
    return Bench(
        tuple(Count(**{k: v for k, v in c.items() if k != "from_line_ms"}) for c in counts),
        Fit(fixed, per_sensor, tuple(c["from_line_ms"] for c in counts)),
    )


def _refused(message: str) -> SystemExit:
    return SystemExit(f"{_PROG}: {message}")


def _recorded(folder: Path) -> tuple[r49.Manifest, list[bytes], tuple[int, int]]:
    """The manifest and frames in ``folder``, and the frames' size."""
    manifest_path = folder / "manifest.json"
    if not manifest_path.is_file():
        raise _refused(f"{folder} holds no manifest.json")
    paths = sorted(folder.glob("frame-*.jpg"))
    if not paths:
        raise _refused(f"{folder} holds no frames, frame-*.jpg")
    manifest = r49.parse_manifest(manifest_path.read_bytes())
    jpegs = [path.read_bytes() for path in paths]
    sizes = set()
    for path, jpeg in zip(paths, jpegs, strict=True):
        image = decode(jpeg)
        if image is None:
            raise _refused(f"{path} does not decode")
        sizes.add((image.shape[1], image.shape[0]))
    if len(sizes) > 1:
        raise _refused(f"the frames in {folder} are not all one size")
    return manifest, jpegs, sizes.pop()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog=_PROG,
        description="Measure the processing time per frame against the number of sensors.",
    )
    parser.add_argument("frames", type=Path, help="a folder of frame-*.jpg and manifest.json")
    parser.add_argument(
        "--setup",
        type=Path,
        default=_SETUP,
        help=f"the folder to write {FILE} to, {_SETUP} by default",
    )
    parser.add_argument(
        "--counts", type=int, nargs="+", default=_COUNTS, help="the numbers of sensors to make"
    )
    parser.add_argument(
        "--frames", type=int, default=_FRAMES, dest="per_count", help="the frames per count"
    )
    parser.add_argument(
        "--engine",
        choices=(*get_args(Engine), AUTO),
        default=AUTO,
        help="what runs the model, or auto: the service's --engine",
    )
    parser.add_argument(
        "--device",
        default=AUTO,
        help="the device the engine runs the model on, or auto: the service's --device",
    )
    args = parser.parse_args(argv)
    manifest, jpegs, size = _recorded(args.frames)
    dpt = r49.calibration_fit(manifest).dpt
    if dpt is None:
        raise _refused("the manifest's calibration gives no DPT")
    if not manifest.layout.tracks:
        raise _refused("the manifest has no tracks")
    scorer, choice = load_scorer(L1Settings(None, engine=args.engine, device=args.device))
    print(f"the classifier runs on {choice.engine} {choice.device}")
    counts = []
    for count in args.counts:
        sensors = sensors_along(manifest.layout.tracks, count)
        counts.append(_timed(scorer, jpegs, sensors, dpt, args.per_count))
    if len({c.sensors_scored for c in counts}) < 2:
        raise _refused("the fit needs two different numbers of sensors scored")
    line = fit([(c.sensors_scored, c.mean_ms) for c in counts])
    print("sensors  scored  mean ms  p5 ms  p95 ms  longest ms  from line ms")
    for c, off in zip(counts, line.from_line_ms, strict=True):
        print(
            f"{c.sensors_asked:7d}  {c.sensors_scored:6d}  {c.mean_ms:7.2f}  {c.p5_ms:5.2f}"
            f"  {c.p95_ms:6.2f}  {c.longest_ms:10.2f}  {off:12.2f}"
        )
    print(f"fixed part {line.fixed_ms:.2f} ms, {line.per_sensor_ms:.4f} ms per sensor")
    bench = {
        "setup": setup_json(setup_of(size, read_processor(), choice)),
        **bench_json(Bench(tuple(counts), line)),
    }
    args.setup.mkdir(parents=True, exist_ok=True)
    path = args.setup / FILE
    path.write_text(json.dumps(bench, indent=2) + "\n")
    print(f"wrote {path}")
