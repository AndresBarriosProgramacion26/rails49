"""The predictions file: the boxes a run's models gave for its images.

The format is occupancy's, `predictions-1` (rails49/occupancy `docs/SYSTEM.md`
§ Findings files). `tests/cases/predictions.json` is a copy of its example.

Each image's tiles are predicted by the trained weights at full precision.
Their boxes are moved into the frame by the tile's offset, duplicates are
dropped as `evaluate.py` drops them, and the boxes at or above
`CONFIDENCE_FLOOR` are scaled to the archive's image pixels.

After training, `train.py` writes the held-out images' boxes from the main
model with `write_held_out`. `write_predictions(..., add=True)` adds other
images to a file already written.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import r49
import torch
from ultralytics.engine.results import OBB, Results

from evaluate import suppress_duplicates

FORMAT = "predictions-1"
FILENAME = "predictions.json"

# The file holds no box below this confidence.
CONFIDENCE_FLOOR = 0.05


@dataclass(frozen=True)
class TileBoxes:
    """One tile's boxes as the model gave them, and the tile's place `(x, y)` in
    its frame. `xywhr` is `(n, 5)` in tile pixels; `conf` and `cls` are `(n,)`."""

    xywhr: torch.Tensor
    conf: torch.Tensor
    cls: torch.Tensor
    x: int
    y: int


def image_boxes(
    tiles: Sequence[TileBoxes],
    scale: tuple[float, float],
    nms_iou: float,
    classes: Sequence[str],
) -> list[dict[str, Any]]:
    """An image's boxes, as the predictions file holds them, from its tiles'.

    `scale` takes frame pixels to the archive's image pixels, `(kx, ky)`.
    Boxes are in descending confidence.
    """
    xywhr = torch.cat(
        [t.xywhr + torch.tensor([t.x, t.y, 0.0, 0.0, 0.0]) for t in tiles]
    )
    conf = torch.cat([t.conf for t in tiles])
    cls = torch.cat([t.cls for t in tiles])
    keep = suppress_duplicates(xywhr, conf, nms_iou)
    keep = keep[conf[keep] >= CONFIDENCE_FLOOR]
    keep = keep[conf[keep].argsort(descending=True)]
    return [
        _box(row, score, classes[int(index)], scale)
        for row, score, index in zip(
            xywhr[keep].tolist(), conf[keep].tolist(), cls[keep].tolist()
        )
    ]


def _box(
    xywhr: list[float], confidence: float, name: str, scale: tuple[float, float]
) -> dict[str, Any]:
    """One box in image pixels, with its long side as `length`. The long side
    is mapped by its endpoints, as `lib/detector-py`'s decode maps it."""
    cx, cy, w, h, r = xywhr
    kx, ky = scale
    length, width = (w, h) if w >= h else (h, w)
    angle = r if w >= h else r + math.pi / 2
    ux, uy = math.cos(angle) * length / 2, math.sin(angle) * length / 2
    x0, y0 = (cx - ux) * kx, (cy - uy) * ky
    x1, y1 = (cx + ux) * kx, (cy + uy) * ky
    return {
        "cx": (x0 + x1) / 2,
        "cy": (y0 + y1) / 2,
        "length": math.hypot(x1 - x0, y1 - y0),
        "width": math.hypot(
            -math.sin(angle) * width * kx, math.cos(angle) * width * ky
        ),
        "angle": math.atan2(y1 - y0, x1 - x0),
        "class": name,
        "confidence": confidence,
    }


def predict_images(
    model: Any,
    entries: Iterable[str],
    data: Path,
    manifests: Sequence[r49.Manifest],
    config: dict[str, Any],
    device: str,
    main_model: bool,
) -> list[dict[str, Any]]:
    """The predictions file's entry for each image `entries` names, as
    `<archive id>/<filename>`, from `model` at full precision on the image's
    tiles in the dataset `data`."""
    tiles = json.loads((data / "tiles.json").read_text())
    frames = {f"{f['archive']}/{f['filename']}": f for f in tiles["frames"]}
    resolutions = {m.id: m.camera.resolution for m in manifests}
    images = []
    for entry in entries:
        frame = frames[entry]
        resolution = resolutions[frame["archive"]]
        scale = (
            resolution.width / frame["width"],
            resolution.height / frame["height"],
        )
        found = []
        for t in frame["tiles"]:
            [result] = cast(
                list[Results],
                model.predict(
                    data / "images" / f"{t['stem']}.jpg",
                    imgsz=tiles["canvas"],
                    conf=CONFIDENCE_FLOOR,
                    device=device,
                    verbose=False,
                ),
            )
            obb = cast(OBB, result.obb)
            found.append(
                TileBoxes(
                    cast(torch.Tensor, obb.xywhr).cpu(),
                    cast(torch.Tensor, obb.conf).cpu(),
                    cast(torch.Tensor, obb.cls).cpu(),
                    t["x"],
                    t["y"],
                )
            )
        images.append(
            {
                "archive": frame["archive"],
                "image": frame["filename"],
                "main_model": main_model,
                "boxes": image_boxes(
                    found, scale, config["nms_iou"], config["classes"]
                ),
            }
        )
    return images


def write_predictions(
    path: Path,
    images: Sequence[dict[str, Any]],
    r49_commit: str | None,
    confidence_threshold: float,
    *,
    add: bool = False,
) -> None:
    """Write the predictions file at `path` with `images`, in order of archive
    and filename. With `add`, the images of the file already at `path` stay,
    except one that `images` names again."""
    named = {(i["archive"], i["image"]) for i in images}
    kept = (
        [
            i
            for i in json.loads(path.read_text())["images"]
            if (i["archive"], i["image"]) not in named
        ]
        if add
        else []
    )
    path.write_text(
        json.dumps(
            {
                "format": FORMAT,
                "r49_commit": r49_commit,
                "confidence_threshold": confidence_threshold,
                "confidence_floor": CONFIDENCE_FLOOR,
                "images": sorted(
                    [*kept, *images], key=lambda i: (i["archive"], i["image"])
                ),
            },
            indent=2,
        )
        + "\n"
    )


def write_held_out(
    run: Path,
    data: Path,
    model: Any,
    manifests: Sequence[r49.Manifest],
    config: dict[str, Any],
    device: str,
) -> Path:
    """Write `run`'s predictions file with the main model's boxes for the
    images its `split.json` holds out, and return its path.

    `config` is the `detector` section of `config.yaml`. The r49 commit is the
    run's `r49-commit`, or `null` where the run has none.
    """
    held_out = json.loads((run / "split.json").read_text())["held_out"]
    commit = run / "r49-commit"
    path = run / FILENAME
    write_predictions(
        path,
        predict_images(model, held_out, data, manifests, config, device, True),
        commit.read_text().strip() if commit.exists() else None,
        config["confidence_threshold"],
    )
    return path
