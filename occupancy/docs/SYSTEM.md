# System

What the repository does now, across its stages. Each package's `README.md` or
`src/index.ts` describes that package; `ui/README.md` describes the UI.
`SPEC.md` describes the target, which this is not.

## The pipeline

Each directory is a stage in one data path. The detector is trained in
[rails49/detector](https://github.com/rails49/detector) and reaches the UI as
the `@rails49/detector` package; its own stages are in rails49/detector's
[`docs/SYSTEM.md`](https://github.com/rails49/detector/blob/main/docs/SYSTEM.md#the-pipeline).
`lib/drift` trains nothing: it derives reference spectra from the images at
load time, and the live view gates on them (#89). The editor does not (#252).

```
.r49 archives (rails49/r49)         v4: layout photos, calibration, labels
        │
        ├── lib/drift/                   createDriftCheck(images)
        │       ├─▶ ui/rr-live-view       refuse to classify + override   #94
        │       └─▶ tools/drift-bench     736 synthetic cases
        │
        └── rails49/detector             training-data export, training, model
                │
                └─▶ @rails49/detector     loadDetector → L0
                        │
                        └─▶ ui/           occupancy() → L1; rr-live-view: L0 boxes, sensors   #85

an occupancy service on this origin (rails49/occupancy-service)
        │
        └─▶ ui/rr-live-view              /live: its frames, its L1, its L0   #331
```

The second path is the one that does not start from an archive the page holds. Where `/live` answers
with a JSON manifest the live view shows that service's frames and answers instead, loads no model
and measures no drift; `ui/src/liveContract.ts` is the only reader of the wire and
`ui/src/occupancyService.ts` the source the view runs on. Opening or creating an archive leaves the
service behind. The deployed site serves none, and `bin/live-stub.mjs` is a stand-in for checking it
by hand (`README.md` § Checking the live view against a service).

The archives live in [`rails49/r49`](https://github.com/rails49/r49), not here
(#63). Its `fixtures/` tree holds six archives, 46 images with calibration and
no labels, below `MIN_DPT`. They exercise the code and are not training data.

## Workspace packages

`pnpm-workspace.yaml` covers `lib/*`, `tools/*` and `ui`. The `lib/*` packages
are consumed as TypeScript source; nothing under `lib/` is built or published.
`lib/CLAUDE.md` holds their interface rules. The `.r49` format package,
`@rails49/r49`, and the detector package, `@rails49/detector`, come from npm at
the versions `pnpm-workspace.yaml`'s catalog pins (org ADR-0022, ADR 0019).

| Package | Described in |
| :--- | :--- |
| `@occupancy/drift` | `lib/drift/src/index.ts` |
| `@rails49/detector` | rails49/detector's [`lib/detector/src/index.ts`](https://github.com/rails49/detector/blob/main/lib/detector/src/index.ts) |

The drift tolerance is `MAX_DRIFT_TRACK_FRACTION`, a constant in
`ui/src/driftSession.ts`. It becomes pixels only in that file's `maxDriftPx`
(ADR 0020).

## The model

The model is a model tag of rails49/detector, apart from the package. Two pins
in `ui/modelCopy.ts` name it: `DETECTOR_ORT` for `detector_int8.ort` and
`DETECTOR_JSON` for `detector.json`, each a download URL and a sha256
(rails49/.github [`docs/MODELS.md`](https://github.com/rails49/.github/blob/main/docs/MODELS.md)).
The build (`detectorModel` in `ui/vite.config.ts`) downloads each pinned file,
stops if its sha256 differs, and puts it in `models/`, with the detector's
license (`LICENSE`, from the installed `@rails49/detector`) and the model tag
URL (`SOURCE`) beside it. The browser fetches `detector.json`, then hands it and
the `.ort` URL to `loadDetector`. Empty pins build without a model, and the live
view shows a no-model banner and reports every sensor `unknown`. `bin/test.sh`
builds with the pins, so CI downloads the pinned model. `pnpm dev` serves no
model. `README.md` has the command that runs the UI against a local model.
occupancy-service builds the box's copy of the UI from `OCCUPANCY_COMMIT`, with
these pins.

## Findings files

A training run writes a file of what its models predicted, and the editor
reads it for label review. The detector's run writes the predictions file and
the classifier's run writes the scored-positions file, each in its run
directory. `ui/src/findingsFiles.ts` reads both. One example of each is in
`docs/findings/`: `predictions.json` and `scored-positions.json`.

What both files share:

- Each is one JSON object in UTF-8.
- `format` names the shape. The editor reads one value per shape:
  `predictions-1` and `scored-positions-2`. It refuses a file that states
  another `format`, or none, with an error that names the format found and
  the one expected. A changed shape gets a new value.
- `r49_commit` is the full 40-character hash of the rails49/r49 commit the run
  trained on. A run from a local path records no commit: its file holds
  `null`.
- An image is named by two fields: `archive`, the archive's `id` from its
  manifest, and `image`, the image's path in that archive, such as
  `images/IMG_2866.jpg`.
- Points and boxes are in the archive's image pixels, the frame of
  `camera.resolution`: x to the right, y down.
- Every field below is required. The editor refuses a file that lacks one,
  and the error names its path, such as `images[2].boxes[0].confidence`.

### The predictions file

The detector's. Format `predictions-1`.

| Field | Type | What it holds |
| :--- | :--- | :--- |
| `format` | string | `"predictions-1"`. |
| `r49_commit` | string or `null` | The r49 commit the run trained on. |
| `confidence_threshold` | number | The confidence threshold the run's settings name. |
| `confidence_floor` | number | The file holds no box with a confidence below this. |
| `images` | array of image | One entry for each image a model of the run predicted. |

An image:

| Field | Type | What it holds |
| :--- | :--- | :--- |
| `archive` | string | The archive's `id`. |
| `image` | string | The image's path in the archive. |
| `main_model` | boolean | `true` when the main model predicted the image, `false` when a fold model did. |
| `boxes` | array of box | The boxes the model gave, at or above `confidence_floor`, with duplicates suppressed as the detector's scoring suppresses them. Empty when the model gave none. |

A box, with the fields of `@rails49/detector`'s `Detection`:

| Field | Type | What it holds |
| :--- | :--- | :--- |
| `cx`, `cy` | number | The box's centre. |
| `length` | number | The long side. |
| `width` | number | The short side, as predicted. |
| `angle` | number | The direction of the long side, in radians from +x toward +y. |
| `class` | string | The class the model gave, a name from the model's `classes`. |
| `confidence` | number | The model's score for the box, in 0 to 1. |

### The scored-positions file

The classifier's. Format `scored-positions-2`.

| Field | Type | What it holds |
| :--- | :--- | :--- |
| `format` | string | `"scored-positions-2"`. |
| `r49_commit` | string or `null` | The r49 commit the run trained on. |
| `threshold` | number | The run's threshold. A score at or above it calls a position occupied. |
| `patch` | object | The classifier's patch, in gauges: `across_g` across the track and `along_g` along it. |
| `images` | array of image | One entry for each labeled-complete image. |

The published model scores the positions of the held-out images, and each
fold model the positions of its fold.

An image:

| Field | Type | What it holds |
| :--- | :--- | :--- |
| `archive` | string | The archive's `id`. |
| `image` | string | The image's path in the archive. |
| `tracks` | array of track | One entry for each track with a position in the image. |

A track holds its positions in columns. Entry `i` of each list is position
`i`, and the lists are of one length:

| Field | Type | What it holds |
| :--- | :--- | :--- |
| `track` | integer | The track's index in the layout's `tracks`, from 0. |
| `along_g` | array of integer | Where each position lies: `k` is `k` gauges along the track's centerline from its first node. Ascending. |
| `x`, `y` | array of number | The position's point, in whole pixels. |
| `occupied` | array of 0 or 1 | The label the run derived from the image's car labels: 1 occupied, 0 clear. |
| `score` | array of number | The classifier's score that the position is occupied, in 0 to 1, to 4 decimals. |
| `end_g` | array of number or `null` | The distance along the track from the position to the nearest end of a car on that track, in gauges, to 1 decimal. Never negative: `occupied` says whether the position is under the car. `null` where the track holds no car in the image. |
| `car_class` | array of string or `null` | The class of that car, as its label gives it. `null` where `end_g` is. |

The classifier places a position at every gauge along a track. A position it
leaves out, such as one outside the image, near another track, or between
occupied and clear, is missing from the lists, so `along_g` steps by more
than 1 there.

The columns keep the file small. A run over the corpus scores on the order of
100,000 positions, and the file comes to about 40 bytes a position, near
4 MB.

## Deploy

`bin/deploy.sh` builds the UI and uploads `ui/dist/` to the Cloudflare Pages
project `occupancy-rails49`. Two checks stop it first:

- `bin/check-deploy-source.sh`: the checkout is a clean `origin/main`
  (`ui/tests/deploySource.test.ts`).
- `bin/check-deploy-dir.sh`, after the build: a one-level inventory of what may appear in the
  deploy directory, no symlinks, no `.r49`/`.pt`/`.onnx`/`.ipynb`, and a 24 MiB
  budget in apparent bytes (#122, `ui/tests/deployGuard.test.ts`).

`ui/vite.config.ts`'s `dropUnfetchableOrtWasm` deletes the second, hashed ORT
binary Rollup emits; `ui/tests/ortAssets.test.ts` pins the places that set
`ort.env.wasm.wasmPaths`. `_headers` ships from `ui/public/`. The app's origin
is `occupancy.rails49.org` (rails49/control#47).
