"""The export's index and image cache, read for training and scoring, and the
folds."""

from __future__ import annotations

import csv
from collections.abc import Collection, Mapping
from dataclasses import dataclass, fields
from pathlib import Path

import numpy as np
import numpy.typing as npt
from PIL import Image

REGIONS = ("inside", "end", "elsewhere")
"""The regions of ``positions.Region``."""
FOLDS = 3
HELD_OUT = -1
"""The fold of a held-out image."""


@dataclass(frozen=True)
class Index:
    """The positions of ``index.csv``, one array entry each. ``x`` and ``y`` are in
    the pixels of the image cache at DPT ``dpt``, and ``x · archive_dpt / dpt`` in
    the archive's image pixels; a blank ``ahead_g``, ``behind_g`` or ``end_g`` is
    NaN, and a blank ``car_class`` is ``""``.
    ``fold`` is the image's fold, or ``HELD_OUT``."""

    dpt: float
    archive: npt.NDArray[np.str_]
    image: npt.NDArray[np.str_]
    x: npt.NDArray[np.float64]
    y: npt.NDArray[np.float64]
    heading: npt.NDArray[np.float64]
    occupied: npt.NDArray[np.bool_]
    region: npt.NDArray[np.str_]
    center_g: npt.NDArray[np.float64]
    placement: npt.NDArray[np.int64]
    ahead_g: npt.NDArray[np.float64]
    behind_g: npt.NDArray[np.float64]
    fold: npt.NDArray[np.int64]
    track: npt.NDArray[np.int64]
    along_g: npt.NDArray[np.int64]
    archive_dpt: npt.NDArray[np.float64]
    end_g: npt.NDArray[np.float64]
    car_class: npt.NDArray[np.str_]

    def __len__(self) -> int:
        return len(self.x)

    def take(self, rows: npt.NDArray[np.bool_] | npt.NDArray[np.intp]) -> Index:
        """The positions ``rows`` selects, as a mask or as indices."""
        return Index(
            self.dpt, *(getattr(self, f.name)[rows] for f in fields(self) if f.name != "dpt")
        )


def read_index(path: Path, dpt: float) -> Index:
    """Read ``index.csv`` with positions scaled to the image cache at ``dpt``."""
    with path.open(newline="") as f:
        rows = list(csv.DictReader(f))

    def column(name: str) -> npt.NDArray[np.float64]:
        return np.array([float(r[name] or "nan") for r in rows])

    archive_dpt = column("dpt")
    scale = dpt / archive_dpt
    return Index(
        dpt=dpt,
        archive=np.array([r["archive"] for r in rows]),
        image=np.array([r["image"] for r in rows]),
        x=column("x") * scale,
        y=column("y") * scale,
        heading=column("heading"),
        occupied=np.array([r["label"] == "occupied" for r in rows]),
        region=np.array([r["region"] for r in rows]),
        center_g=column("center_g"),
        placement=np.array([int(r["placement"]) for r in rows]),
        ahead_g=column("ahead_g"),
        behind_g=column("behind_g"),
        fold=np.array([HELD_OUT if r["fold"] == "held-out" else int(r["fold"]) for r in rows]),
        track=np.array([int(r["track"]) for r in rows]),
        along_g=np.array([int(r["along_g"]) for r in rows]),
        archive_dpt=archive_dpt,
        end_g=column("end_g"),
        car_class=np.array([r["car_class"] for r in rows]),
    )


def folds(
    placements: Mapping[tuple[str, str], int], held_out: Collection[str]
) -> dict[tuple[str, str], int]:
    """The fold, 0 to ``FOLDS`` - 1, of each image ``placements`` names by
    archive id and filename, or ``HELD_OUT``. ``held_out`` is the held-out list:
    ``<archive id>/<path>`` entries, the path in the archive.

    A placement whose images are all on the list is held out. The others are
    dealt to the folds in turn, in order of their first image by archive id and
    then filename. Stops, naming the images, on a placement with images on both
    sides of the list."""
    members: dict[int, list[tuple[str, str]]] = {}
    for image, placement in placements.items():
        members.setdefault(placement, []).append(image)
    named = set(held_out)
    fold: dict[tuple[str, str], int] = {}
    turn = 0
    for images in sorted(sorted(images) for images in members.values()):
        on_list = [f"{a}/{f}" in named for a, f in images]
        if all(on_list):
            fold.update((image, HELD_OUT) for image in images)
        elif any(on_list):
            raise SystemExit(
                "A placement has images on both sides of the held-out list: "
                + ", ".join(f"{a}/{f}" for a, f in images)
            )
        else:
            fold.update((image, turn % FOLDS) for image in images)
            turn += 1
    return fold


def cached_image(directory: Path, archive: str, image: str) -> Path:
    """The cache file of ``image``, a path in ``archive``, in the cache at one DPT:
    ``<archive>/<image>.png``."""
    return directory / archive / f"{image}.png"


def load_images(cache: Path, index: Index) -> dict[tuple[str, str], npt.NDArray[np.uint8]]:
    """The cached image of each archive and image filename in ``index``, as
    height × width × RGB."""
    directory = cache / f"dpt{index.dpt:g}"
    images: dict[tuple[str, str], npt.NDArray[np.uint8]] = {}
    for archive, image in sorted(
        set(zip(index.archive.tolist(), index.image.tolist(), strict=True))
    ):
        with Image.open(cached_image(directory, archive, image)) as f:
            images[(archive, image)] = np.asarray(f.convert("RGB"))
    return images
