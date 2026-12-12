"""Take trained weights to the model the occupancy service loads: `.pt` → ONNX.

The export is at `detector.canvas`: a static `[1, 3, canvas, canvas]` input,
the square tile training uses and `detect` feeds it (ADR 0014). The export
checks that the graph it wrote has that input. `nms=False` yields the
`end2end` head's fixed 300-slot buffer, selected by `TopK`.

`TopK` selects; it does not suppress. Measured across the fixture corpus
(rails49/occupancy#107), the head emits up to four boxes on one car. The
runtime suppresses duplicates, class-agnostic, at `detector.nms_iou`.

It writes `detector.onnx`, FP32, and `detector.json` beside it, which holds the
format and the values a runtime needs (`write_runtime_config`). The occupancy
service loads both through `rails49-detector`.

Usage:
    uv run python export_onnx.py [--weights runs/tracer/weights/best.pt]
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import onnx
import yaml
from ultralytics import YOLO

HERE = Path(__file__).parent
REPO = HERE.parent
R49_DATA = REPO / "node_modules" / "@rails49" / "r49" / "dist" / "data.json"
# The format both runtimes read, as `conformance/model.json` states it.
FORMAT = "detector-1"


def _detector_config() -> dict:
    return yaml.safe_load((REPO / "config.yaml").read_text())["detector"]


def detector_canvas() -> int:
    """`detector.canvas` from config.yaml, the side of every tile."""
    return int(_detector_config()["canvas"])


def input_shape() -> tuple[int, int, int, int]:
    """The exported graph's input, NCHW: one RGB tile at the canvas square.

    `rails49-detector` refuses any other, so this is checked on the written graph
    rather than trusted to Ultralytics' `imgsz`.
    """
    canvas = detector_canvas()
    return (1, 3, canvas, canvas)


def check_input_shape(model: Path) -> None:
    """Fail unless the ONNX graph at `model` takes exactly `input_shape()`."""
    graph_input = onnx.load(str(model)).graph.input[0]
    dims = graph_input.type.tensor_type.shape.dim
    shape = tuple(d.dim_value if d.HasField("dim_value") else d.dim_param for d in dims)
    if shape != input_shape():
        raise SystemExit(
            f"{model.name}: input {graph_input.name} is {list(shape)}, but "
            f"detector.canvas needs {list(input_shape())}. The runtime refuses it."
        )


def write_runtime_config(model: Path) -> Path:
    """Write the JSON file beside `model` that a runtime reads, and return its path."""
    config = yaml.safe_load((REPO / "config.yaml").read_text())
    detector = config["detector"]
    path = model.with_suffix(".json")
    fields = {
        "format": FORMAT,
        "canvas": detector["canvas"],
        "dpt": detector["dpt"],
        "tile_overlap_mm": detector["tile_overlap_mm"],
        "confidence_threshold": detector["confidence_threshold"],
        "nms_iou": detector["nms_iou"],
        "classes": detector["classes"],
        "standard_width": config["layout"]["standard_width"],
        "standard_gauge": json.loads(R49_DATA.read_text())["standard_gauge"],
    }
    path.write_text(json.dumps(fields, indent=2) + "\n")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--weights", type=Path, default=HERE / "runs" / "tracer" / "weights" / "best.pt"
    )
    parser.add_argument("--out", type=Path, default=HERE / "models")
    args = parser.parse_args()

    canvas = detector_canvas()

    if not args.weights.exists():
        raise SystemExit(
            f"{args.weights} does not exist. Train first: uv run python train.py"
        )

    args.out.mkdir(parents=True, exist_ok=True)

    print(f"→ ONNX at {canvas}x{canvas}")
    exported = Path(
        YOLO(str(args.weights)).export(
            format="onnx",
            imgsz=canvas,
            simplify=True,
            batch=1,
            nms=False,
            half=False,
            dynamic=False,
        )
    )
    fp32 = args.out / "detector.onnx"
    shutil.move(str(exported), fp32)
    check_input_shape(fp32)
    write_runtime_config(fp32)
    print(f"   {fp32.name}  {fp32.stat().st_size / 1024 / 1024:.2f} MiB")


if __name__ == "__main__":
    main()
