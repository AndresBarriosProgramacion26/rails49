"""Export a position index and an image cache from ``.r49`` archives.

The archives are rails49/r49's ``archives/`` at one commit, fetched from GitHub
into ``r49/<commit>/`` unless already there: the tip of ``main`` as of the
export's start, or the commit ``--r49`` names. Archives given as paths are
read instead, and the export records no commit.

The archives are read through ``rails49-r49``. An image with no label file is
skipped: it gives no position and is not counted. A reference image that a
second archive shares has no label file there, so its positions are exported
once.

The held-out list is r49's ``archives/held-out.txt`` at that commit, one
``<archive id>/<path>`` per line, and a commit without one stops the export.
Archives given as paths have none, and nothing is held out. A placement with
images on both sides of the list stops the export, which names its images.

Writes, under the output directory:

- ``index.csv``: one row per labeled position of each labeled-complete image.
  A position is left out when it is outside the image, has its centre in an
  exclusion zone, is in the band between occupied and clear, near another
  track, or clear within ``BESIDE_G`` of a car on another track
  (``positions.LeftOut``). The layout's exclusion zones, like its tracks, are
  drawn on the reference image and hold in every image of the archive. A
  position outside the image is counted as outside, whether or not it is in a
  zone.
  ``archive`` is the manifest's ``id`` and ``image`` the image's path in the
  archive. ``track`` is the track's index in the layout's ``tracks`` and
  ``along_g`` the whole gauges along it from its first node. ``x`` and ``y``
  are in the archive's image pixels, ``heading`` in radians as
  ``TrackNode.heading``, and ``dpt`` is the archive's. A position at DPT ``d``
  is at ``x · d / dpt``. ``ahead_g`` and ``behind_g`` are
  ``Position``'s: the distance along the track, in gauges, to the nearest car
  span on it, with and against ``heading``; blank when no span lies that way.
  ``region`` is ``inside``, ``end`` or ``elsewhere`` (``positions.Region``).
  ``fold`` is the image's fold, 0 to 2, or ``held-out`` (``data.folds``).
  ``end_g`` and ``car_class`` are ``Position``'s: the distance along the track,
  in gauges, to the nearer end of the car the position is under, or else to the
  nearest car end on the track, and that car's class; blank when the track
  holds no car.
- ``counts.json``: per archive, the images with a label file, those of them not
  labeled complete, the positions written and those left out, by reason:
  ``band``, ``outside``, ``exclusion_zone``, ``near_track`` and ``beside``.
- ``references.json``: per archive, the SHA-256 of its reference image's bytes,
  in hex. Archives with the same hash are one pose.
- ``r49-commit``: the rails49/r49 commit read; absent for archives given as paths.

A car end farther than ``OFF_TRACK_G`` from every track in a labeled-complete image
stops the export, which lists each one by archive, image position and filename.
- ``dpt<d>/<archive>/<image>.png``: each labeled-complete image resampled to DPT
  ``d``, named by its path in the archive: ``images/a.jpg`` is cached as
  ``images/a.jpg.png``. A cached image of the size that DPT gives is not
  resampled again.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from collections.abc import Collection, Sequence
from pathlib import Path

import r49
from PIL import Image
from r49 import placements

from .corpus import R49_REMOTE, fetch
from .data import HELD_OUT, cached_image, folds
from .positions import OFF_TRACK_G, LeftOut, label_positions, off_track_ends

COLUMNS = [
    "archive",
    "image",
    "track",
    "along_g",
    "x",
    "y",
    "heading",
    "label",
    "region",
    "center_g",
    "placement",
    "dpt",
    "ahead_g",
    "behind_g",
    "fold",
    "end_g",
    "car_class",
]


def export(
    archives: Sequence[Path],
    out: Path,
    dpts: Sequence[float],
    commit: str | None = None,
    held_out: Collection[str] = (),
) -> None:
    """Export ``archives`` into ``out``, caching their images at each of ``dpts``.
    ``commit`` is the rails49/r49 commit they were read at, if any, and
    ``held_out`` the entries of the held-out list."""
    loaded = [(archive.manifest.id, archive) for archive in map(r49.load, archives)]
    fitted = [
        (name, archive.manifest, _labeled(archive), _dpt(name, archive)) for name, archive in loaded
    ]
    groups = placements(fitted)
    fold = folds(groups, held_out)
    off = [
        f"{name} image {k} {image.filename}: car {car} {end} {d:.2f} G"
        for name, manifest, images, dpt in fitted
        for k, image in enumerate(images, 1)
        if image.labeled_complete
        for car, end, d in off_track_ends(manifest.layout.tracks, image.labels, dpt)
    ]
    if off:
        raise SystemExit(
            f"Car ends farther than {OFF_TRACK_G} G from every track:\n" + "\n".join(off)
        )

    out.mkdir(parents=True, exist_ok=True)
    counts: dict[str, dict[str, int]] = {}
    with (out / "index.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(COLUMNS)
        for (name, archive), (_, manifest, images, dpt) in zip(loaded, fitted, strict=True):
            size = (manifest.camera.resolution.width, manifest.camera.resolution.height)
            done = [image for image in images if image.labeled_complete]
            left_out = LeftOut()
            occupied = clear = 0
            for image in done:
                positions, out_of_image = label_positions(
                    manifest.layout.tracks,
                    image.labels,
                    dpt,
                    size,
                    manifest.layout.exclusion_zones,
                )
                left_out.outside += out_of_image.outside
                left_out.band += out_of_image.band
                left_out.near_track += out_of_image.near_track
                left_out.beside += out_of_image.beside
                left_out.exclusion_zone += out_of_image.exclusion_zone
                for p in positions:
                    writer.writerow(
                        [
                            name,
                            image.filename,
                            p.track,
                            p.along_g,
                            f"{p.x:.2f}",
                            f"{p.y:.2f}",
                            f"{p.heading:.4f}",
                            p.label,
                            p.region,
                            f"{p.center_g:.2f}",
                            groups[(name, image.filename)],
                            dpt,
                            _blank_or_g(p.ahead_g),
                            _blank_or_g(p.behind_g),
                            _fold(fold[(name, image.filename)]),
                            _blank_or_g(p.end_g),
                            p.car_class or "",
                        ]
                    )
                    occupied += p.label == "occupied"
                    clear += p.label == "clear"
                for target in dpts:
                    path = cached_image(out / f"dpt{target:g}", name, image.filename)
                    _cache(archive, image.filename, dpt, target, path)
            counts[name] = {
                "images": len(images),
                "not_labeled_complete": len(images) - len(done),
                "positions": occupied + clear,
                "occupied": occupied,
                "clear": clear,
                "band": left_out.band,
                "outside": left_out.outside,
                "near_track": left_out.near_track,
                "beside": left_out.beside,
                "exclusion_zone": left_out.exclusion_zone,
            }
    (out / "counts.json").write_text(json.dumps(counts, indent=2) + "\n")
    references = {name: _reference_hash(name, archive) for name, archive in loaded}
    (out / "references.json").write_text(json.dumps(references, indent=2) + "\n")
    if commit is None:
        (out / "r49-commit").unlink(missing_ok=True)
    else:
        (out / "r49-commit").write_text(f"{commit}\n")


def _blank_or_g(value: float | None) -> str:
    return "" if value is None else f"{value:.2f}"


def _fold(fold: int) -> str:
    return "held-out" if fold == HELD_OUT else str(fold)


def _labeled(archive: r49.R49Archive) -> list[r49.Image]:
    """The images of ``archive`` that have a label file."""
    files = set(archive.entries())
    return [image for image in archive.images if f"{image.filename}.json" in files]


def _dpt(name: str, archive: r49.R49Archive) -> float:
    dpt = r49.calibration_fit(archive.manifest).dpt
    if dpt is None:
        raise SystemExit(f"{name}: the calibration fit gives no DPT")
    return dpt


def _reference_hash(name: str, archive: r49.R49Archive) -> str:
    data = archive.image(archive.manifest.reference)
    if data is None:
        raise SystemExit(f"{name}: the reference image is missing from the archive")
    return hashlib.sha256(data).hexdigest()


def _cache(archive: r49.R49Archive, filename: str, dpt: float, target: float, path: Path) -> None:
    resolution = archive.manifest.camera.resolution
    size = (round(resolution.width * target / dpt), round(resolution.height * target / dpt))
    if path.exists():
        with Image.open(path) as cached:
            if cached.size == size:
                return
    data = archive.image(filename)
    if data is None:
        raise SystemExit(f"{filename} is missing from the archive")
    with Image.open(io.BytesIO(data)) as image:
        resampled = image.convert("RGB").resize(size, Image.Resampling.LANCZOS, reducing_gap=3)
    path.parent.mkdir(parents=True, exist_ok=True)
    resampled.save(path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Export a position index and an image cache.")
    parser.add_argument(
        "archives", nargs="*", type=Path, help=".r49 archives to read instead of rails49/r49"
    )
    parser.add_argument(
        "--r49", metavar="COMMIT", help="the rails49/r49 commit to read (default: the tip of main)"
    )
    parser.add_argument("--out", type=Path, default=Path("cache"), help="default: cache")
    parser.add_argument(
        "--dpt", type=float, action="append", help="cache images at this DPT (repeatable; 16)"
    )
    args = parser.parse_args()
    if args.archives and args.r49:
        parser.error("archives and --r49 exclude each other")
    dpts = args.dpt or [16.0]
    if args.archives:
        export(args.archives, args.out, dpts)
        print(f"Exported {len(args.archives)} archives, at no r49 commit.")
        return
    corpus = fetch(R49_REMOTE, args.r49, Path("r49"))
    export(sorted(corpus.archives.rglob("*.r49")), args.out, dpts, corpus.commit, corpus.held_out)
    print(f"Exported rails49/r49 at {corpus.commit}.")
