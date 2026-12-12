# Detector requirements

This file holds the requirements for the detector side of [rails49 occupancy](https://github.com/rails49/occupancy). The rest of the system's requirements, the occupancy output, calibration and labeling among them, are in occupancy's [`SPEC.md`](https://github.com/rails49/occupancy/blob/main/SPEC.md). Terms are defined in [`GLOSSARY.md`](GLOSSARY.md) and decisions are recorded in [`docs/adr/`](docs/adr/) ([ADR 0001](docs/adr/0001-glossary-and-adrs-alongside-the-spec.md)). It describes the target. Parts of it are not built yet, and each such part says so.

## The detector is YOLO26n-OBB

Settled in [rails49/occupancy#3](https://github.com/rails49/occupancy/issues/3) (feasibility) and [rails49/occupancy#10](https://github.com/rails49/occupancy/issues/10) (licensing).

| | |
| :--- | :--- |
| Family | Ultralytics YOLO26n-OBB, fine-tuned from the pretrained DOTA checkpoint |
| Head | Oriented bounding box; NMS-free, exported `end2end: True` |
| Output tensor | `[1, 300, 7]`, a fixed 300-slot buffer every frame |
| Input | one square canvas at constant DPT (see [Input geometry](#input-geometry-is-dpt-normalized)) |
| Browser quantization | static INT8 |
| Browser artifact | `.ort`, 3.30 MiB measured, against the 25 MiB Cloudflare Pages limit |
| Browser runtime | `onnxruntime-web`, WASM execution provider |
| Service artifact | `detector.onnx`, FP32, with [its JSON file](#the-json-file-beside-a-model) |
| Service runtime | [`rails49-detector`](#the-python-runtime), on onnxruntime or OpenVINO |

The oriented head is required. [The occupancy test](https://github.com/rails49/occupancy/blob/main/SPEC.md#the-occupancy-test) is a point inside the car's own oriented box, so orientation is an output the model must produce. It costs 2.5% in model size and about 1% in FLOPs.

Browser quantization must be static INT8. Dynamic quantization emits `ConvInteger`, which the CPU execution provider does not implement. Static quantization needs calibration data; ten corpus images were enough. FP16 does not help on a CPU or WASM target.

The training and export pipeline lives in `detector/`.

### Inference cost

Measured in [rails49/occupancy#11](https://github.com/rails49/occupancy/issues/11) against the static-INT8 `.ort` under ORT-web 1.26.0 (WASM EP). Median steady-state `session.run()`, 20 timed passes after 3 warmups:

| Device | Threads | 960×544 | 640×384 |
| :--- | ---: | ---: | ---: |
| iPhone (iOS 26.5.2, Safari) | 4 | 120.1 ms | 86.0 ms |
| iPhone | 1 | 191.3 ms | 103.8 ms |
| iPad (iOS 26.5.2, Chrome) | 8 | 444.9 ms | 277.9 ms |
| MacBook i7-7820HQ (Chrome) | 1 | 297.7 ms | 138.5 ms |

* The phone is the fastest device measured. It beats the 2017 laptop by 2.5×.
* Plan against ~450 ms. The spread across two current iOS devices is 3.7×. The iPad was slowest despite reporting 8 cores, possibly thread oversubscription on big.LITTLE.
* Time to first result is 1.0–4.5 s. Session creation alone ranged from 32 ms to 3637 ms, and fetching the model took 22–574 ms.
* Threading gains ~1.2–1.6×. iOS supports it: `crossOriginIsolated` and `SharedArrayBuffer` were confirmed on iPhone and iPad.
* Region-of-interest or tiled inference saves no time: N tiles cost the same convolution work plus N times the fixed overhead, and cropping to the model's fixed input only upsamples the region. Cropping saves time only by discarding part of the layout.

> These figures measure `session.run()` alone, with no capture and no pre- or post-processing. Input was random; the NMS-free head emits 300 slots whatever the content, so latency does not depend on content. Quote medians, not p95: scheduler and thermal noise dominate the spread on every device.

### Input geometry is DPT-normalized

Decided in [ADR 0014](docs/adr/0014-dpt-normalized-input-padded-never-resized.md) ([rails49/occupancy#130](https://github.com/rails49/occupancy/issues/130)). The export side ([#25](https://github.com/rails49/detector/issues/25)) and the runtime ([#10](https://github.com/rails49/detector/issues/10)) are built. Both take a frame's layout from one pure function, `inputLayout` in the `@rails49/detector` root: the scale to the target DPT, the resampled size and the tile positions. The runtime scales a frame in both directions and refuses no DPT; training only scales down, and an archive below the DPT it is exported at is fatal. The runtime reduces a frame with the same filter as training, on every user agent ([#7](https://github.com/rails49/detector/issues/7)); `docs/SYSTEM.md` § The pipeline says how.

Requirements:

* One square canvas, authored as a `config.yaml` constant, is the model's input. Its size is never derived from the corpus.
* Every image is resampled to the target DPT (`detector.dpt`) and padded onto the canvas, never resized. See [YOLO annotations](#yolo-annotations-for-the-detector).
* A capture larger than the canvas is tiled into canvas-sized tiles. The overlap between tiles is longer than the longest car. With stride `T − O`, a car of length `L` lies whole inside some tile when `L ≤ O`.
* Tile detections are joined in full-frame coordinates. Since any covering detection reads occupied, adding boxes can turn clear into occupied but never the reverse. Tiling can add phantoms but cannot cause a false clear.
* Export stays static at the canvas size. A dynamic export was measured to work through INT8 and `.ort` and is kept as a fallback.
* The format sees none of this. v4 gains no field, and the editor and live view draw in full-frame image pixels. Normalization and tiling happen between a frame arriving and occupancy being computed, and detections are mapped back into the frame's own coordinates. Two things reach the user, both already present: the `min_dpt` bar at capture, and inference cost growing with tile count.

The canvas is 2048 (`detector.canvas`). The `end2end` head's anchor floor bounds it from below (`H·W ≥ ~14,629` px, measured). Training memory bounds it from above; [rails49/occupancy#128](https://github.com/rails49/occupancy/issues/128) measured that ceiling on the M2, where YOLO26l trains at 2048 with batch 2.

The tile overlap is `detector.tile_overlap_mm`, a prototype length converted to pixels like car width: `DPT × tile_overlap_mm / standard_gauge`.

### Minimum DPT

Below DPT 20 a car is too few pixels across for the detector to place it reliably. The minimum DPT is this detector's [reader requirement](https://github.com/rails49/r49/blob/main/FORMAT.md#reader-requirements), authored as `layout.min_dpt` and exported as `MIN_DPT`. It is set separately from the format's recommended DPT. Occupancy's editor warns below it and never blocks ([occupancy SPEC § Calibration](https://github.com/rails49/occupancy/blob/main/SPEC.md#establishes-the-relation-between-image-pixels-and-physical-dimensions)).

### Car width is derived from DPT, never stored

A car's width in pixels is `DPT × standard_width / standard_gauge` (`carWidthPx`). The scale ratio cancels, so a car is 2.09 track-widths wide in every scale. `standard_width` is the widest real stock, 3000 mm (SBB RAm TEE I), not a typical car: an over-wide box biases toward `occupied`, the direction occupancy's output errs in ([occupancy ADR 0005](https://github.com/rails49/occupancy/blob/main/docs/adr/0005-l1-is-geometry-over-l0-biased-toward-occupied.md)). The label exporter builds training boxes at this width, and occupancy's L1 substitutes it for the width the model predicts.

### The runtime reports detections in the caller's frame

`detect` returns one detection per box the model scores above the confidence threshold (`CONFIDENCE_THRESHOLD`, unless the call passes `minConfidence`), after dropping each box whose IoU with a higher-scoring one exceeds `detector.nms_iou`. It takes the source's own DPT, and the suppression runs over every tile's boxes at once, so a car two overlapping tiles both see is one detection. That list is L0: every car the model found, one detection each. Each detection has:

* `centre`, `length` and `width`, in pixels of the frame the caller passes;
* `angle`, the long axis's orientation in radians from the +x axis;
* `class`, an entry of `detector.classes`, and `confidence`, in `0…1`.

`length` is the long axis and `width` the short one. `width` is the model's own prediction, not the car width, so a consumer sees what the model said. Which frame to report in is the caller's choice: occupancy reports L0 in `camera.resolution` ([occupancy SPEC § Output encoding](https://github.com/rails49/occupancy/blob/main/SPEC.md#output-encoding)).

### The Python runtime

`rails49-detector` (`lib/detector-py`, imported as `detector`) is the runtime for the occupancy service. It has no Torch. `Detector(model_path, engine="onnxruntime", device=None, threads=None)` loads a model, `detect(frame, dpt)` takes a frame (height × width × RGB, 8 bits) and its DPT and returns L0 in that frame's pixels, and `car_width_px(dpt)` returns the car width. Each detection has the fields above, under those names, with `centre` as `x` and `y`.

It follows `@rails49/detector`: the input layout, tiles padded on the right and bottom with level 114, values scaled to `0…1`, one model run per tile, a strict `>` on the threshold, the long axis as `length`, and duplicate removal across all tiles at once, class-agnostic and ordered by confidence. The two share the cases in `conformance/`.

Reducing goes through `pyvips` with Lanczos3 and gap 2, then sharp's centre crop, and is within 2 per channel of sharp. Enlarging goes through the same call and only has to be deterministic, because training never enlarges.

It refuses a model whose JSON file does not state its format, a model whose input is not the canvas square, an output that is not `[1, n, 7]`, a class index outside the list, a frame of another shape or type, and a DPT that is not positive. `engine` is `"onnxruntime"` or, with the `openvino` extra, `"openvino"`. `device` is an OpenVINO device name, `"CPU"` when not given; onnxruntime refuses one. Only the chosen engine is imported. OpenVINO runs at f32 on every device, so that the two engines agree.

`threads` is the most threads a `detect` call uses, for the model and for the resample. OpenVINO compiles the model with `INFERENCE_NUM_THREADS` set to it, onnxruntime takes it as the session's intra-op thread count, and libvips's thread pool is held to it. That pool is one per process, so the count holds for every `Detector` in the process and for any other use of libvips there. With no count, each keeps its own default. A count below 1 is refused.

Whether a model is good enough to release stays a person's call ([ADR 0007](docs/adr/0007-no-automated-model-gate.md)).

### The JSON file beside a model

`export_onnx.py` writes `<model stem>.json` beside each model it produces, and every value the Python runtime uses comes from it: `canvas`, `dpt`, `tile_overlap_mm`, `confidence_threshold`, `nms_iou`, `classes`, `standard_width` and `standard_gauge`. The occupancy service loads the FP32 `detector.onnx` that `--float` stops at, and its `detector.json`. The `.ort` shares the JSON file beside the INT8 ONNX file.

The file also states its `format`. Both runtimes read one format, `detector-1`, and refuse a file that states another, or none, at load, with an error naming the format found and the one expected. The browser's caller fetches the file beside the `.ort` and passes it to `loadDetector`. The cases are in `conformance/format.json`.

### Licensing: the project is AGPL-3.0

The project and its trained weights are AGPL-3.0, because the detector is fine-tuned from AGPL weights ([ADR 0003](docs/adr/0003-agpl-because-the-detector-is-fine-tuned-from-agpl-weights.md), [rails49/occupancy#10](https://github.com/rails49/occupancy/issues/10)). The change is forward-only: the earlier MIT snapshot stays MIT. There is still no CLA and no contributor gate. If the detector family changes, the licence is reconsidered.

*Not legal advice. If this becomes commercial, the Ultralytics Enterprise licence question returns.*

## Accuracy

Accuracy must be high enough to avoid collisions.

Models can be trained per layout, so only modest generalization is needed: recognizing trains at layout positions absent from the training data, or rolling stock the model has not seen. On that basis more than 99.9% should be achievable. That is still not enough for prototype trains, where accidents cost far more.

No automated test checks a model's accuracy ([ADR 0007](docs/adr/0007-no-automated-model-gate.md)). A figure above 99.9% needs a held-out evaluation, and that waits on a higher-DPT corpus. Do not add a substitute gate.

Safety: nothing here may be presented as a safety interlock. The detector does sometimes miss rolling stock and report phantom trains.

## Parameters live in `config.yaml`

```yaml
layout:
  standard_width: 3000.0      # prototype mm — widest real stock (SBB RAm TEE I)
  min_dpt: 20                 # warns persistently, never blocks

detector:
  canvas: 2048                # square tile side, px — the model's input
  dpt: 16                     # target DPT — a placeholder until #59
  tile_overlap_mm: 30000      # prototype mm, longer than the longest car
  confidence_threshold: 0.25  # placeholder — needs held-out recall
  classes: ["stock"]          # YOLO class index order — append-only
```

The format's own constants are not this project's and do not live here (org [ADR-0022](https://github.com/rails49/.github/blob/main/docs/adr/0022-the-r49-format-is-r49s-and-each-consumer-pins-it.md), rails49/occupancy#181). The standard gauge, the scale table and the vocabulary sit in `@rails49/r49`'s data file ([FORMAT.md § Scales and gauge](https://github.com/rails49/r49/blob/main/FORMAT.md#scales-and-gauge), [§ The vocabulary](https://github.com/rails49/r49/blob/main/FORMAT.md#the-vocabulary)), and the config generator reads them from the installed package.

The vocabulary is what the context menu offers and what a label's `class` must match. `classes` **is** the YOLO class list, verbatim and index-ordered, and every entry must name a class in the vocabulary — the generator fails, naming the class, when one does not. A label maps to the longest entry of `classes` that is a segment-prefix of its class, so `stock` matches `stock.loco.steam` but never `stockyard`; the same rule resolves an overriding `width_mm`. Adding a subtype to `classes` therefore re-maps every already-labeled car of that subtype with **no relabeling**.

> ⚠️ **`classes` is append-only.** A list position *is* a YOLO class index, so reordering or deleting an entry invalidates trained weights while every entry still names a known class. The gate refuses it against the base branch's list ([SYSTEM.md § Configuration](docs/SYSTEM.md#configuration)); a released model's class list would be the better reference, and there is none yet.

**The input is a canvas side plus the target DPT**, not an authored `[w, h]` pair, which was the wrong *shape* of parameter once image size falls out of layout extent × DPT rather than being chosen ([rails49/occupancy#130](https://github.com/rails49/occupancy/issues/130)). See [Input geometry](#input-geometry-is-dpt-normalized) for why square, why authored rather than derived, and what bounds its value.

The `stock.` root is required rather than cosmetic: a new car is `stock` and refinements must roll up to it, so an unrooted class would match no entry and be dropped from the export — the unlabeled-car-as-background failure [Labeling completeness](https://github.com/rails49/occupancy/blob/main/SPEC.md#labeling-completeness) exists to prevent. The root never appears in the UI; the context menu renders its children.

**`config.yaml` is authored; every other representation is generated and verified.** Exports assert against it and abort on mismatch, and nothing writes a vocabulary back. TypeScript reaches these values through a **generated, committed** `lib/config` package emitted by `pnpm config:generate`, with a staleness check in `bin/test.sh`; `@rails49/r49` reads the gauge, the scale-to-ratio table, its scale enum and the vocabulary from its own data file, not from `lib/config`. Python reads `config.yaml` directly, and the package's data file for the gauge.

The detector runs through ONNX Runtime in the browser, and through onnxruntime or OpenVINO in the occupancy service.

## Deriving Training Data

Settled in [rails49/occupancy#4](https://github.com/rails49/occupancy/issues/4); the full working is in [`docs/research/issue-4-label-derivation.md`](docs/research/issue-4-label-derivation.md).

Car labels are the single source of truth. Every model input is derived from them by a fixed rule, and no second annotation format is kept by hand. A relabel regenerates everything downstream.

### YOLO annotations, for the detector

Built in `dataset/src/yolo_export.ts`.

* Only `labeled_complete` images are exported. This is the one hard gate (see [Labeling completeness](https://github.com/rails49/occupancy/blob/main/SPEC.md#labeling-completeness)). Ultralytics states the same requirement: *"All instances of all classes in all images must be labeled. Partial labeling will not work."*
* The class index is the position in `detector.classes` of the longest entry that is a dotted prefix of the label's `class` ([ADR 0009](docs/adr/0009-config-yaml-is-authored-and-classes-is-append-only.md); see [Parameters](#parameters-live-in-configyaml)). A label that matches no entry is a fatal export error, never a silent drop: a dropped car is an unlabeled car.
* The geometry is the oriented box: centre and orientation from the `p0`–`p1` chord, length from its magnitude, width from `DPT × standard_width / standard_gauge`. Normalization into the detector's input frame is generated, not stored.
* Images are resampled to the target DPT, then padded onto the canvas and never resized ([ADR 0014](docs/adr/0014-dpt-normalized-input-padded-never-resized.md)). Resampling never goes up: an archive below the target DPT is fatal.
* A capture larger than the canvas is tiled, with overlap longer than the longest car. The first tile starts at the frame's edge and the last ends at the opposite edge, with the rest spaced evenly between. A car cut by a tile boundary is clipped and labeled, not dropped. Dropping it would teach the model that part of a car is not a car, and so blind it to a car half outside the camera's frame, which no overlap can fix.
* Every labeled-complete image is exported; the export assigns none to a split. A run splits them by the corpus's held-out list, as the data rule in [`docs/MODELS.md`](https://github.com/rails49/.github/blob/main/docs/MODELS.md#what-a-model-trains-on-and-is-measured-on) says: held-out images measure every model compared against one another, validation is whole placements, and the rest train.

---

*The accuracy campaign and the input geometry are [#2](https://github.com/rails49/detector/issues/2), which is open.*
