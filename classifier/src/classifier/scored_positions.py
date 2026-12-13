"""The scored-positions file: each position's score, for label review in
occupancy's editor. occupancy's ``docs/SYSTEM.md`` defines the format."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import numpy.typing as npt

from .cut import Shape
from .data import Index

FORMAT = "scored-positions-2"


def _rounded(score: float, threshold: float) -> float:
    """``score`` to 4 decimals, or to as many more as keep it on its side of
    ``threshold``."""
    decimals = 4
    while (round(score, decimals) >= threshold) != (score >= threshold):
        decimals += 1
    return round(score, decimals)


def write(
    out: Path,
    scored: Sequence[tuple[Index, npt.NDArray[np.float64]]],
    threshold: float,
    shape: Shape,
    commit: str | None,
) -> None:
    """Write ``scored-positions.json`` into the run directory ``out``, from each
    index of ``scored`` and the scores of its positions. ``commit`` is the r49
    commit, or ``None`` when the run has none."""

    def column(name: str) -> np.ndarray:
        return np.concatenate([getattr(index, name) for index, _ in scored])

    archive, image, track, along_g = (column(n) for n in ("archive", "image", "track", "along_g"))
    scale = column("archive_dpt") / np.concatenate([np.full(len(i), i.dpt) for i, _ in scored])
    x, y = np.rint(column("x") * scale), np.rint(column("y") * scale)
    occupied = column("occupied")
    score = np.concatenate([s for _, s in scored])
    end_g, car_class = column("end_g"), column("car_class")

    images = []
    rows = np.lexsort((along_g, track, image, archive))
    for key in dict.fromkeys(zip(archive[rows].tolist(), image[rows].tolist(), strict=True)):
        mine = rows[(archive[rows] == key[0]) & (image[rows] == key[1])]
        tracks = []
        for t in dict.fromkeys(track[mine].tolist()):
            on = mine[track[mine] == t]
            tracks.append(
                {
                    "track": t,
                    "along_g": along_g[on].tolist(),
                    "x": x[on].astype(int).tolist(),
                    "y": y[on].astype(int).tolist(),
                    "occupied": occupied[on].astype(int).tolist(),
                    "score": [_rounded(s, threshold) for s in score[on].tolist()],
                    "end_g": [None if np.isnan(g) else round(float(g), 1) for g in end_g[on]],
                    "car_class": [c or None for c in car_class[on].tolist()],
                }
            )
        images.append({"archive": key[0], "image": key[1], "tracks": tracks})
    document = {
        "format": FORMAT,
        "r49_commit": commit,
        "threshold": threshold,
        "patch": {"across_g": shape.across_g, "along_g": shape.along_g},
        "images": images,
    }
    (out / "scored-positions.json").write_text(json.dumps(document) + "\n")
