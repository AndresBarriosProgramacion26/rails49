// Public interface of @rails49/detector.
//
// This file is the package's interface — the only surface consumers may rely
// on. Anything not exported here is internal and may change without notice.
// Per-symbol documentation lives on the declarations in ./types.ts,
// ./geometry.ts, ./tiles.ts, ./resample.ts, ./classIndex.ts and ./overlap.ts,
// because TypeScript discards doc comments written on re-export statements.
//
// What the training-data export (`dataset/`) needs from the detector: the car
// box, the tile layout, the resample and the class index. The width constant
// and the tile layout have one home here, and `rails49-detector` follows them
// through the cases in `conformance/`.

//── Frame ────────────────────────────────────────────────────────────────────
export type { Frame } from './types.ts';

//── Car geometry ─────────────────────────────────────────────────────────────
// `spanToPolygon` turns an authored span into the training label Ultralytics
// reads, and `spanCorners` gives the same rectangle in pixels. `carWidthPx` is
// the constant both are built on.
export { carWidthPx, spanCorners, spanToPolygon } from './geometry.ts';

//── Tiles ────────────────────────────────────────────────────────────────────
// How a frame becomes the model's input: resampled to the target DPT and cut
// into canvas tiles. `inputLayout` is the one place that is computed (ADR 0014).
export { inputLayout } from './tiles.ts';

//── Resample ─────────────────────────────────────────────────────────────────
// The resample to the target DPT, which reproduces sharp's resize. Its doc
// comment describes the filter.
export { resample } from './resample.ts';
export type { Pixels } from './resample.ts';

//── Class index ──────────────────────────────────────────────────────────────
// The YOLO class a stored `class` trains as. The class list is this project's
// and the vocabulary is the format's, so the mapping lives here; the
// segment-prefix rule it matches by is imported from `@rails49/r49` (rails49/occupancy#181).
export { detectorClassIndex } from './classIndex.ts';

//── Box overlap ──────────────────────────────────────────────────────────────
// Whether a car reaches into a tile.
export { convexIntersectionArea } from './overlap.ts';

// Withheld: the model and its filename. The package holds code only. A model
// is published as a model tag (rails49/.github#102).
//
// Withheld: a runtime. No browser runs the detector; the occupancy service
// runs it through `rails49-detector` (rails49/detector#116).
//
// Withheld: `DETECTOR_CLASSES`, `DETECTOR_CANVAS` and `DETECTOR_DPT`. They are
// `@detector/config`'s, generated from `config.yaml`; `dataset` imports them
// from there. Re-exporting them here would give them a second import path and
// an implied second owner.
