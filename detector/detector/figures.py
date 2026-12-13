"""Score a run's new model and the newest model tag on the held-out images.

Both models go through one scoring: `evaluate.py`'s detections, misses and
phantoms at `detector.confidence_threshold`, and Ultralytics' mAP50, per
archive and in total. The figures go to `figures.json` in the run directory,
in the shape `README.md` § The figures gives.

The newest model tag is the latest `detector-model-YYYY-MM-DD[b-z]` release
of rails49/rails49. Its `detector.onnx`, FP32, and `detector.json` are
downloaded into `<run>/<tag>/`, and the model is scored on the CPU when the
canvas and DPT its `detector.json` states are the run's. The new model is
`weights/best.pt`.

`train.py` saves the figures after training. To score a finished run again:

    uv run python figures.py runs/<name>
"""

from __future__ import annotations

import argparse
import json
import re
import tempfile
import urllib.request
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import cast

import torch
import yaml
from ultralytics import YOLO
from ultralytics.utils.ops import xywhr2xyxyxyxy

from evaluate import (
    car_midpoints,
    count,
    detector_config,
    frame_detections,
    held_out_frames,
)

HERE = Path(__file__).parent
REPO = HERE.parent

REPOSITORY = "rails49/rails49"
RELEASES = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=100"
DOWNLOAD = f"https://github.com/{REPOSITORY}/releases/download/{{tag}}/{{name}}"
MODEL_TAG = re.compile(r"detector-model-\d{4}-\d{2}-\d{2}[b-z]?")


def figures(
    frames: Sequence[dict],
    detections: Sequence[tuple[torch.Tensor, torch.Tensor]],
    threshold: float,
    map50: Callable[[list[dict]], float],
) -> dict:
    """Images, cars, misses, phantoms and mAP50, per archive and in total.

    `frames` are `tiles.json` frames; `detections` gives each frame's boxes as
    `(N, 4, 2)` corners and their confidences. Misses and phantoms count the
    boxes at `threshold` and above. `map50` gives the mAP50 of a list of
    frames.
    """
    rows = [
        (frame, *count(corners[conf >= threshold], car_midpoints(frame["cars"])))
        for frame, (corners, conf) in zip(frames, detections, strict=True)
    ]

    def figure(scored: list[tuple[dict, int, int]]) -> dict:
        chosen = [frame for frame, _, _ in scored]
        return {
            "images": len(scored),
            "cars": sum(len(frame["cars"]) for frame in chosen),
            "misses": sum(misses for _, misses, _ in scored),
            "phantoms": sum(phantoms for _, _, phantoms in scored),
            "map50": map50(chosen),
        }

    archives = sorted({frame["archive"] for frame in frames})
    return {
        "archives": {
            archive: figure([row for row in rows if row[0]["archive"] == archive])
            for archive in archives
        },
        "total": figure(rows),
    }


def newest_model_tag(tags: Iterable[str]) -> str | None:
    """The newest of the model tags among `tags`, or `None` if there is none."""
    return max((tag for tag in tags if MODEL_TAG.fullmatch(tag)), default=None)


def model_tag_figures(
    tags: Callable[[], list[str]], score: Callable[[str], dict]
) -> dict:
    """The figures `score` gives the newest model tag of the repository's
    `tags`, under `"tag"`, or the tag and the reason there are none."""
    tag = None
    try:
        tag = newest_model_tag(tags())
        if tag is None:
            return {"tag": None, "reason": f"{REPOSITORY} has no detector model tag"}
        return {"tag": tag, **score(tag)}
    except OSError as error:
        return {"tag": tag, "reason": f"could not score the newest model tag: {error}"}


def release_tags() -> list[str]:
    """The tags of rails49/rails49's releases, read page by page until a page
    holds a model tag or the list ends."""
    tags: list[str] = []
    url: str | None = RELEASES
    while url and newest_model_tag(tags) is None:
        with urllib.request.urlopen(url, timeout=30) as response:
            tags += [release["tag_name"] for release in json.load(response)]
            found = re.search(
                r'<([^>]+)>;\s*rel="next"', response.headers.get("Link", "")
            )
        url = found[1] if found else None
    return tags


def download(tag: str, run: Path) -> Path:
    """The directory `run/<tag>/`, with `tag`'s `detector.onnx` and
    `detector.json` downloaded into it once."""
    directory = run / tag
    for name in ("detector.onnx", "detector.json"):
        path = directory / name
        if not path.exists():
            directory.mkdir(parents=True, exist_ok=True)
            partial = path.with_suffix(".part")
            urllib.request.urlretrieve(DOWNLOAD.format(tag=tag, name=name), partial)
            partial.replace(path)
    return directory


def score_model_tag(
    tag: str, run: Path, frames: list[dict], data: Path, config: dict
) -> dict:
    """`score_model` for `tag`'s `detector.onnx` on the CPU, or the reason it
    is not scored: its `detector.json` states a canvas or DPT other than the
    run's tiles'."""
    directory = download(tag, run)
    stated = json.loads((directory / "detector.json").read_text())
    tiles = json.loads((data / "tiles.json").read_text())
    canvas, dpt = tiles["canvas"], tiles["frames"][0]["dpt"]
    if (stated["canvas"], stated["dpt"]) != (canvas, dpt):
        return {
            "reason": f"{tag} takes canvas {stated['canvas']} at DPT "
            f"{stated['dpt']}; the run's tiles are canvas {canvas} at DPT {dpt}"
        }
    return score_model(directory / "detector.onnx", frames, data, "cpu", config)


def score_model(
    weights: Path, frames: list[dict], data: Path, device: str, config: dict
) -> dict:
    """`figures` for the model at `weights` on `frames`, whose tiles are in
    `data`, at the threshold and NMS IoU of `config`."""
    canvas = int(json.loads((data / "tiles.json").read_text())["canvas"])
    model = YOLO(weights, task="obb")
    images = data / "images"
    detections = []
    for frame in frames:
        tiles = ((images / f"{t['stem']}.jpg", t["x"], t["y"]) for t in frame["tiles"])
        xywhr, conf, _ = frame_detections(
            model, tiles, canvas, device, config["nms_iou"]
        )
        detections.append((cast(torch.Tensor, xywhr2xyxyxyxy(xywhr)), conf))

    def map50(chosen: list[dict]) -> float:
        with tempfile.TemporaryDirectory() as tmp:
            listed = Path(tmp) / "test.txt"
            listed.write_text(
                "".join(
                    f"{(images / tile['stem']).resolve()}.jpg\n"
                    for frame in chosen
                    for tile in frame["tiles"]
                )
            )
            (Path(tmp) / "data.yaml").write_text(
                yaml.safe_dump(
                    {
                        "path": tmp,
                        "train": "test.txt",
                        "val": "test.txt",
                        "test": "test.txt",
                        "names": dict(enumerate(config["classes"])),
                    }
                )
            )
            metrics = model.val(
                data=str(Path(tmp) / "data.yaml"),
                split="test",
                imgsz=canvas,
                batch=2,
                device=device,
                plots=False,
                project=tmp,
                verbose=False,
            )
            return float(metrics.box.map50)

    return figures(frames, detections, float(config["confidence_threshold"]), map50)


def save_figures(run: Path, data: Path, device: str) -> dict:
    """Score `run`'s `weights/best.pt` and the newest model tag on the run's
    held-out images, write the figures to `run/figures.json` and return them."""
    config = detector_config()
    frames = held_out_frames(json.loads((data / "tiles.json").read_text()), run)
    new = score_model(run / "weights" / "best.pt", frames, data, device, config)
    model_tag = model_tag_figures(
        release_tags,
        lambda tag: score_model_tag(tag, run, frames, data, config),
    )
    saved = {
        "confidence_threshold": config["confidence_threshold"],
        "new": {"weights": "weights/best.pt", **new},
        "model_tag": model_tag,
    }
    (run / "figures.json").write_text(json.dumps(saved, indent=2) + "\n")
    return saved


def summary(saved: dict) -> str:
    """The totals of a `figures.json`, one line per model."""
    lines = []
    for name, entry in [("new", saved["new"]), ("model tag", saved["model_tag"])]:
        label = f"{name} {entry.get('tag') or ''}".strip()
        if "total" not in entry:
            lines.append(f"{label}: {entry['reason']}")
            continue
        t = entry["total"]
        lines.append(
            f"{label}: {t['misses']} of {t['cars']} cars missed, "
            f"{t['phantoms']} phantoms, mAP50 {t['map50']:.4f} on {t['images']} images"
        )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("run", type=Path, help="The run directory, runs/<name>.")
    parser.add_argument(
        "--data",
        type=Path,
        default=REPO / "dataset" / "yolo",
        help="The dataset root export:yolo wrote.",
    )
    parser.add_argument("--device", default="mps", help="cpu, mps, or a CUDA index.")
    args = parser.parse_args()
    print(summary(save_figures(args.run, args.data, args.device)))
    print(f"📊 {args.run / 'figures.json'}")


if __name__ == "__main__":
    main()
