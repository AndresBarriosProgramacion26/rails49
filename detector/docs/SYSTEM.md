# System

What the repository does now, across its stages. Each package's `README.md` or
`src/index.ts` describes that package. `SPEC.md` describes the target, which
this is not.

## The pipeline

Each directory is a stage in one data path.

```
.r49 archives (rails49/r49)         v4: layout photos, calibration, labels
        │
        └── dataset/src/yolo_export.ts   labeled_complete gate, OBB spans
                ▼
            dataset/yolo/                canvas tiles of every labeled-complete image
                │  detector/train.py       split by r49's held-out list, then
                │                          YOLO26-OBB fine-tune from DOTA, then
                │                          figures.json: the new model and the
                │                          newest model tag on the held-out images
                ▼
            detector/runs/.../best.pt  ── detector/evaluate.py: misses, phantoms on held-out frames
                │                     ── detector/detect.py: detections drawn on an unlabeled archive
                │                     ── detector/folds.py: three fold models predict the rest
                │  detector/export_onnx.py ONNX → static INT8 → .ort
                ▼
            detector/models/             detector.onnx, detector_int8.ort, each with
                │                        a JSON file (not in git)
                ├─▶ lib/detector/         loadDetector → L0
                │       │
                │       └─▶ occupancy's ui/   occupancy() → L1
                │
                └─▶ lib/detector-py/      Detector → L0
                        │
                        └─▶ occupancy-service
```

The archives live in [`rails49/r49`](https://github.com/rails49/r49), not here
(rails49/occupancy#63). Its `archives/<handle>/<slug>.r49` tree is the corpus for
training and testing. It holds the ceiling captures, in `archives/iot49/`.
The export reads its `archives/` at a commit, fetched from GitHub, and records
the commit; `--in` takes a local directory of `.r49` archives, zip files or
folders instead, and records none.

Training and `detect` resample with one filter. The export resizes with sharp
(`dataset/src/yolo_pixels.ts`), and `detect` with `resample` in the
`@rails49/detector` root, which reproduces sharp's resize; its doc comment
describes the filter. `rails49-detector`
resamples through `pyvips`, the library sharp is built on. `conformance/` holds
the cases both runtimes read, and `conformance/README.md` says how they relate
to sharp.

`dataset/README.md` covers the export and its gates. `detector/README.md`
covers training and export.

## Configuration

`config.yaml` holds the parameters that must agree across stages. The format's
constants (standard gauge, scale ratios, class vocabulary) are in
`@rails49/r49`'s data file (rails49/occupancy#181). `pnpm config:generate`
reads both and writes:

| Output | Tracked? | Read by |
| :--- | :--- | :--- |
| `config.json` | gitignored | the model export |
| `lib/config/src/` | committed | `dataset` |
| `lib/detector/src/generated.ts` | committed | `@rails49/detector`, which is published and so imports no workspace package |

`bin/test.sh` regenerates both into a temporary tree and fails on a
difference. The generator fails, naming the class, when a `detector.classes`
entry is not in the vocabulary (`lib/config/tests/generateConfig.test.ts`). Given
`--base-config`, it also fails unless that config's `detector.classes` is a
prefix of this one's; `bin/test.sh` passes `config.yaml` as it was at the merge
base of `HEAD` and `origin/main`, so a reorder or a removal fails the gate
(#12). `pnpm config:generate` passes no base and compares nothing. Python reads
`config.yaml` and the package's data file directly. See ADR 0009.

## Workspace packages

`pnpm-workspace.yaml` covers `lib/*` and `dataset`. `@rails49/detector` is
built to `dist/` and published from a tag (`README.md` § Releasing); the other
TypeScript packages under `lib/` are consumed as source and not published.
`lib/detector-py` is a Python package with its own `uv` environment, published
from the same tag as `rails49-detector`.
`lib/CLAUDE.md` holds their interface rules. The `.r49` format package,
`@rails49/r49`, comes from npm at the version `pnpm-workspace.yaml` pins
(org [ADR-0022](https://github.com/rails49/.github/blob/main/docs/adr/0022-the-r49-format-is-r49s-and-each-consumer-pins-it.md)).

| Package | Described in |
| :--- | :--- |
| `@detector/config` | `lib/config/src/index.ts` (generated) |
| `@rails49/detector` | `lib/detector/src/index.ts` |

## Model files

Model files are gitignored. Nothing under `detector/models/` is tracked: a
model is published as a model tag
([`docs/MODELS.md`](https://github.com/rails49/.github/blob/main/docs/MODELS.md)).
`bin/test.sh` downloads no model.

Neither package holds a model. `@rails49/detector`'s `loadDetector` takes
the `.ort` file and its JSON file from the caller, which fetches both.
`rails49-detector`'s `Detector` takes the path of an ONNX file and reads the
JSON file beside it. Both refuse a JSON file that does not state the format
they read (`SPEC.md` § The JSON file beside a model).
