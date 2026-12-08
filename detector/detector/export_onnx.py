"""Take trained weights to the artifact the browser loads: `.pt` → ONNX → static-INT8 → `.ort`.

Three conversions, each of which can fail in a way the next stage would hide:

1. **ONNX export at `detector.canvas`.** A static `[1, 3, canvas, canvas]`
   input, the square tile training uses and `detect` feeds it (ADR 0014); the
   export checks the graph it wrote has that input. `nms=False` yields the
   `end2end` head's fixed 300-slot buffer, selected by `TopK`.

   ⚠️ **`TopK` selects; it does not suppress.** This file used to claim the head
   deduplicated in-graph, and that the browser therefore needed no NMS. Measured
   across the fixture corpus (rails49/occupancy#107) that is false: fp32 emits 130 boxes
   over 87 distinct vehicles and INT8 139 over 89 — up to four boxes on one car,
   with quantization exonerated, since both rates match. Suppression now happens
   in `lib/detector/src/decode.ts`, class-agnostic, at `detector.nms_iou`. If a
   future export ever does insert NMS into the graph, that decode step becomes a
   no-op rather than a conflict, but it should be removed deliberately.
2. **Static INT8 quantization.** Static, never dynamic: dynamic emits
   `ConvInteger`, which the ORT CPU provider does not implement, so the model
   quantizes fine and then refuses to load. Static emits `QLinearConv`, which it
   does. Calibration data is therefore mandatory, and the corpus is its own
   calibration set.
3. **`.ort` conversion**, the format `onnxruntime-web` loads.

All three were verified end-to-end on the released DOTA weights during the
feasibility research (rails49/occupancy#3); this script is that path, run on trained
weights instead. Expect ~3.3 MiB out.

A JSON file beside each model, `<model stem>.json`, holds the format and the
values a runtime needs (`write_runtime_config`). `.ort` shares the one beside
the INT8 ONNX file.

With `--float` the script stops after the FP32 `detector.onnx`, which the
occupancy service loads through `rails49-detector`. With `--onnx-only` it stops
after the INT8 ONNX file, which `evaluate.py` scores. `--data` names the dataset
root whose training tiles calibrate, at the model's DPT.

Usage:
    uv run python export_onnx.py [--weights runs/tracer/weights/best.pt]
    uv run python export_onnx.py --float
    uv run python export_onnx.py --weights runs/both-l/weights/best.pt --onnx-only \\
        --out runs/both-l/int8
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import cast

import numpy as np
import onnx
import onnxruntime as ort
import yaml
from onnxruntime.quantization import (
    CalibrationDataReader,
    QuantFormat,
    QuantType,
    quantize_static,
)
from PIL import Image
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

    `loadDetector` refuses any other, so this is checked on the written graph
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
            f"detector.canvas needs {list(input_shape())}. The browser refuses it."
        )


def copy_metadata(source: Path, target: Path) -> None:
    """Add `source`'s ONNX metadata to `target`, where Ultralytics reads the task,
    class names and head type."""
    model = onnx.load(str(target))
    model.metadata_props.extend(onnx.load(str(source)).metadata_props)
    onnx.save(model, str(target))


def confidence_threshold() -> float:
    """`detector.confidence_threshold` — the score below which a slot is padding."""
    return float(_detector_config()["confidence_threshold"])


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


class FrameCalibrationReader(CalibrationDataReader):
    """Feeds real frames through the quantizer to fix its activation ranges.

    Real frames, not noise: static quantization picks per-tensor scales from
    observed activations, so calibrating on anything that does not look like the
    deployment distribution sets the ranges wrong and costs accuracy silently.
    The exported training images are exactly the right distribution and cost
    nothing to reuse.
    """

    def __init__(self, images: list[Path], canvas: int, input_name: str) -> None:
        self._input_name = input_name
        self._batches = iter(
            [{input_name: self._preprocess(path, canvas)} for path in images]
        )

    @staticmethod
    def _preprocess(path: Path, canvas: int) -> np.ndarray:
        # Used as exported: each training tile is already the canvas square,
        # padded on the right and bottom — exactly what `detect` feeds the
        # model. The quantizer fixes its activation ranges on whatever geometry
        # it is shown, so anything else would calibrate for a distribution the
        # model is never given.
        image = Image.open(path).convert("RGB")
        if image.size != (canvas, canvas):
            raise SystemExit(
                f"{path} is {image.size[0]}x{image.size[1]}, not the "
                f"{canvas}x{canvas} canvas. Re-export the dataset: "
                f"pnpm --filter dataset run export:yolo"
            )
        array = np.asarray(image, dtype=np.float32) / 255.0
        return np.transpose(array, (2, 0, 1))[np.newaxis, ...]

    # `None` is how the reader signals exhaustion — ORT's consumer loop breaks on
    # a falsy return. Its own base class annotates `-> dict` and so cannot
    # express that; the runtime contract is the documented one, not the stub.
    def get_next(self) -> dict[str, np.ndarray] | None:  # type: ignore[override]
        return next(self._batches, None)


def calibration_images(data: Path, limit: int) -> list[Path]:
    """Frames from the exported training split, spread evenly across it."""
    root = data / "images" / "train"
    images = sorted(
        p for p in root.glob("*") if p.suffix.lower() in {".jpg", ".jpeg", ".png"}
    )
    if not images:
        raise SystemExit(
            f"no calibration images under {root}. Export the dataset first:\n"
            f"    pnpm --filter dataset run export:yolo\n"
        )
    count = min(limit, len(images))
    return [images[i * len(images) // count] for i in range(count)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--weights", type=Path, default=HERE / "runs" / "tracer" / "weights" / "best.pt"
    )
    parser.add_argument("--out", type=Path, default=HERE / "models")
    parser.add_argument(
        "--calibration-frames",
        type=int,
        default=10,
        help="Ten sufficed in the rails49/occupancy#3 research; more costs quantization time for little gain.",
    )
    parser.add_argument(
        "--float",
        action="store_true",
        dest="float_only",
        help="Stop after the FP32 detector.onnx, which the occupancy service loads.",
    )
    parser.add_argument(
        "--onnx-only",
        action="store_true",
        help="Stop after the INT8 ONNX file, which evaluate.py scores.",
    )
    parser.add_argument(
        "--data",
        type=Path,
        default=REPO / "dataset" / "yolo",
        help="The dataset root export:yolo wrote, whose training tiles calibrate.",
    )
    args = parser.parse_args()

    _, _, height, width = input_shape()

    if not args.weights.exists():
        raise SystemExit(
            f"{args.weights} does not exist. Train first: uv run python train.py"
        )

    args.out.mkdir(parents=True, exist_ok=True)

    # 1. ONNX. imgsz is (height, width) here — Ultralytics takes rows first.
    print(f"→ ONNX at {width}x{height}")
    exported = Path(
        YOLO(str(args.weights)).export(
            format="onnx",
            imgsz=[height, width],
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
    if args.float_only:
        return

    # 2. Static INT8.
    input_name = (
        ort.InferenceSession(str(fp32), providers=["CPUExecutionProvider"])
        .get_inputs()[0]
        .name
    )
    frames = calibration_images(args.data, args.calibration_frames)
    print(f"→ static INT8, calibrating on {len(frames)} frames")

    int8 = args.out / "detector_int8.onnx"
    quantize_static(
        model_input=str(fp32),
        model_output=str(int8),
        calibration_data_reader=FrameCalibrationReader(frames, width, input_name),
        quant_format=QuantFormat.QDQ,
        activation_type=QuantType.QInt8,
        weight_type=QuantType.QInt8,
        per_channel=True,
        # Convolutions only, and this is load-bearing — quantizing the whole
        # graph produces a model that loads, runs, and returns the right shape
        # with **every score zero**.
        #
        # The head's last `Concat` fuses box coordinates (0..canvas) with scores
        # (0..1) into one output tensor. One activation scale has to cover both,
        # it gets sized for the coordinates, and the entire score range collapses
        # into the zero bucket. Nothing errors: you get 300 detections at
        # confidence 0.0, which reads as "detects nothing".
        #
        # Restricting quantization to `Conv` leaves the head's tensor plumbing in
        # float and costs ~0.5 px of centre agreement against fp32. Excluding the
        # head by node name works equally well, but silently degrades to
        # quantizing everything if Ultralytics ever renumbers its layers — this
        # does not depend on any naming convention.
        op_types_to_quantize=["Conv"],
    )
    copy_metadata(fp32, int8)
    write_runtime_config(int8)
    print(f"   {int8.name}  {int8.stat().st_size / 1024 / 1024:.2f} MiB")
    if args.onnx_only:
        return

    # 3. .ort — the format onnxruntime-web loads.
    print("→ .ort")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "onnxruntime.tools.convert_onnx_models_to_ort",
            str(int8),
            "--output_dir",
            str(args.out),
            "--optimization_style",
            "Fixed",
        ],
        check=True,
    )

    ort_file = args.out / "detector_int8.ort"
    if not ort_file.exists():
        produced = sorted(p.name for p in args.out.glob("*.ort"))
        raise SystemExit(f"expected {ort_file.name}; the converter produced {produced}")

    size = ort_file.stat().st_size
    print(f"   {ort_file.name}  {size / 1024 / 1024:.2f} MiB")

    # 4. Run both models and compare what they detect.
    #
    # Every cheaper check passes on a model that detects nothing. Loading it
    # succeeds, running it succeeds, and the output shape is exactly right — the
    # scores are just all zero. So the check has to be against the fp32 model's
    # actual detections, on a real frame, or it does not catch the failure mode
    # this pipeline has already hit once.
    print("→ verifying")
    threshold = confidence_threshold()
    batch = [FrameCalibrationReader._preprocess(path, width) for path in frames]

    def detections(model: Path) -> int:
        """Detections above the confidence threshold across every probe frame."""
        session = ort.InferenceSession(str(model), providers=["CPUExecutionProvider"])
        total = 0
        for frame in batch:
            # ORT annotates `run` as returning any of several container types; on
            # a dense float graph it is a list of arrays.
            outputs = cast(list[np.ndarray], session.run(None, {input_name: frame}))
            result = outputs[0]

            # [1, 300, 7] is YOLO26's end2end head: 300 candidate slots, each
            # (cx, cy, w, h, score, class, angle). Its survival through a
            # square export at the canvas is not a given, so it is asserted rather than
            # assumed — but note what it does NOT buy: the slots are selected,
            # not deduplicated, and the browser suppresses duplicates itself
            # (rails49/occupancy#107). This count is therefore boxes, not vehicles.
            if result.shape != (1, 300, 7):
                raise SystemExit(
                    f"{model.name}: expected the end2end head's (1, 300, 7) output, "
                    f"got {result.shape}. A JS-side NMS stage would now be required."
                )
            total += int((result[0][:, 4] > threshold).sum())
        return total

    # Across every probe frame, not one: a single frame can legitimately hold one
    # car, and "1 vs 1" is too little signal to tell a working model from a lucky
    # one.
    reference = detections(fp32)
    quantized = detections(int8)
    print(
        f"   {len(batch)} frames: fp32 {reference} detections, int8 {quantized} "
        f"(≥{threshold} confidence)"
    )

    if reference == 0:
        raise SystemExit(
            f"the fp32 model finds nothing in any of the {len(batch)} probe frames, so "
            f"there is nothing to check the quantized model against. Suspect the "
            f"training run, not the export."
        )
    # Quantization moves scores around the threshold, so a couple either way is
    # normal and a collapse is not subtle — the broken model scored exactly zero
    # on all 300 slots.
    if quantized < reference / 2:
        raise SystemExit(
            f"quantization lost {1 - quantized / reference:.0%} of the detections. See "
            f"the `op_types_to_quantize` comment above: this is what quantizing the "
            f"head's output Concat does."
        )
    print(f"   opset {onnx.load(str(int8)).opset_import[0].version}")

    # Cloudflare Pages rejects anything over 25 MiB, which is the constraint
    # that shapes this whole path. Checked here rather than at deploy time so a
    # bad export is caught where it is made.
    ceiling = 25 * 1024 * 1024
    verdict = "under" if size < ceiling else "OVER — will not deploy"
    print(
        f"\n{ort_file.name}: {size:,} bytes, {size / ceiling:.0%} of the 25 MiB ceiling ({verdict})"
    )


if __name__ == "__main__":
    main()
