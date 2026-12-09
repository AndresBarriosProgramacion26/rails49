"""The scored-positions file: each position's score, for label review in
occupancy's editor. rails49/occupancy's ``docs/SYSTEM.md`` defines the format."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import numpy.typing as npt

from .cut import Shape
from .data import Index

FORMAT = "scored-positions-1"


def write(
    out: Path,
    scored: Sequence[tuple[Index, npt.NDArray[np.float64]]],
    threshold: float,
    shape: Shape,
) -> None:
    """Write ``scored-positions.json`` into the run directory ``out``, from each
    index of ``scored`` and the scores of its positions. The r49 commit is that
    of ``out/r49-commit``, or ``null`` when the run has none."""
    commit = out / "r49-commit"

    def column(name: str) -> np.ndarray:
        return np.concatenate([getattr(index, name) for index, _ in scored])

    archive, image, track, along_g = (column(n) for n in ("archive", "image", "track", "along_g"))
    scale = column("archive_dpt") / np.concatenate([np.full(len(i), i.dpt) for i, _ in scored])
    x, y = np.rint(column("x") * scale), np.rint(column("y") * scale)
    occupied = column("occupied")
    score = np.concatenate([s for _, s in scored])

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
                    "score": np.round(score[on], 4).tolist(),
                }
            )
        images.append({"archive": key[0], "image": key[1], "tracks": tracks})
    document = {
        "format": FORMAT,
        "r49_commit": commit.read_text().strip() if commit.exists() else None,
        "threshold": threshold,
        "patch": {"across_g": shape.across_g, "along_g": shape.along_g},
        "images": images,
    }
    (out / "scored-positions.json").write_text(json.dumps(document) + "\n")
