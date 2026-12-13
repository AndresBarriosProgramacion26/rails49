# Models

How a model is published, and how a consumer pins it, downloads it and checks
it. The command that publishes a model moves the pins: [`PINS.md`](PINS.md).

## Model tag

A model is published as a GitHub Release of `rails49/rails49`, under a model
tag. The tag is `detector-model-YYYY-MM-DD` or `classifier-model-YYYY-MM-DD`,
dated on the day it is published. A second one that day adds `b`, a third `c`:
`detector-model-2026-12-08b`.

| Model | Files |
| --- | --- |
| detector | `detector.onnx` (FP32, for the occupancy service), `detector.json`, `predictions.json` |
| classifier | `classifier.onnx`, `classifier.json`, `scored-positions.json` |

Each file keeps its name in every model tag. The publishing command finds a
pinned file in a new model tag by its name. The publisher gives the trained files these names
before attaching them. The classifier's `uv run train` writes
`runs/baseline/<size>.onnx` and the JSON file beside it, the main model, with
a pair for each fold beside them that a model tag does not hold. The
detector's `detector/export_onnx.py` writes
`detector.onnx` and `detector.json` in `detector/models/`, with intermediate
files beside them that a model tag does not hold.

A findings file is the run's score of the model on the held-out images, the
file a person reviews labels with. The detector's is the run's
`predictions.json`; the classifier's is the run's `scored-positions.json`. Both
are in the model tag, and neither is pinned. The occupancy service fetches the
newest model tag's copy of each, of its own model, for label review. Occupancy defines both formats
in [`docs/SYSTEM.md` § Findings files](../occupancy/docs/SYSTEM.md#findings-files).

The JSON file holds the values a runtime needs beside the model, and a
`format` field. Each runtime defines the one `format` value it reads, and
refuses a JSON file that states another, or none, so the JSON file must state
that value. Where each runtime gives it: for the detector runtime, detector's
[`SPEC.md` § The JSON file beside a model](../detector/SPEC.md#the-json-file-beside-a-model);
for `rails49-classifier`, classifier's
[README § Python package](../classifier/README.md#python-package).

The notes state:

- the commit of the r49 corpus the model was trained on;
- the figures of the previous model beside the new model's, from the run's
  score of the newest model tag on the held-out list;
- what was measured, and on which images. A person decides that a model is
  good enough; no gate does
  ([detector ADR 0007](../detector/docs/adr/0007-no-automated-model-gate.md)).
  A model not measured on held-out images says so.

## What a model trains on and is measured on

Both trainers follow these rules. The words are in
[`GLOSSARY.md`](../GLOSSARY.md).

- A run trains on r49 `main` as of its start and records the commit in its run
  directory. An option fixes the commit. A run from a local path records no
  commit, and a model from it is not published.
- A held-out image is never trained on, never chooses weights and never sets a
  threshold. The published model trains on every labeled-complete image that is
  not on the held-out list. The detector keeps about a fifth of those, in whole
  placements, as validation images: they choose its weights and are not trained
  on.
- A trainer stops, naming the images, when a placement has images on both
  sides of the list.
- There are three folds, over the labeled-complete images not on the list. A
  placement is whole and belongs to the archive of its first image. Archives
  are taken in order of id, and an archive's placements in order of their
  first image's filename. They are dealt to the three folds in turn, and the
  turn carries on from one archive to the next.
- A fold model trains on the other two folds for a fixed length and keeps its
  last weights. It predicts its own fold. The main model predicts the held-out
  images.
- Each run scores the newest model tag of its model on the held-out list,
  with the code that scores the new model. Figures are given per archive, per
  [pose](../GLOSSARY.md) and in total. Archives that share a reference image
  count as one pose. With no model tag, the run says so.
- Each run writes its findings file to its run directory, in the format
  occupancy defines
  ([`docs/SYSTEM.md` § Findings files](../occupancy/docs/SYSTEM.md#findings-files)).
- A model tag's notes give the previous model's figures beside the new
  model's ([Model tag](#model-tag)).

## Publish a model

From the machine that trained the model, in a checkout of this repository,
with the files under their model tag names, one command creates the release
with the files, opens the pull request that moves the model's pins, and sets
it to merge when the `gate` check is green. The release is never marked as
GitHub's latest.

```bash
python3 scripts/model.py publish detector --notes-file notes.md \
  detector/detector/models/detector.onnx detector/detector/models/detector.json \
  detector/detector/runs/<name>/predictions.json
```

No workflow publishes a model: CI has no model.

## A consumer's pin

A consumer pins each file it loads with one pin: the file's download URL in
its model tag, and `#sha256=` with the file's sha256.

```text
https://github.com/rails49/rails49/releases/download/<model tag>/<file>#sha256=<64 hex digits>
```

| Consumer | Where | Pins |
| --- | --- | --- |
| occupancy-service | `deploy/service.Dockerfile` | `detector.onnx`, `detector.json`, `classifier.onnx`, `classifier.json` |

In a Dockerfile a pin is an `ARG`:

```dockerfile
ARG DETECTOR_ONNX=https://github.com/rails49/rails49/releases/download/detector-model-2026-12-08/detector.onnx#sha256=0f3c9b1e6d2a4c8e7b5f1a9d3e6c2b8f4a7d1e5c9b3f6a2d8e4c1b7f5a9d3e6c
ARG DETECTOR_JSON=https://github.com/rails49/rails49/releases/download/detector-model-2026-12-08/detector.json#sha256=7a1d4e8b2c6f9a3d5e1b7c4f8a2d6e9b3c5f1a7d4e8b2c6f9a3d5e1b7c4f8a2d
```

Pins set before the first `detector-model-` and `classifier-model-` tags name
`model-YYYY-MM-DD` releases of the archived `rails49/detector` and
`rails49/classifier` repositories. The next model of each replaces them.

The URL and its sha256 stay on one line. A model's pins in one consumer name
the same model tag, and the publishing command moves them in one pull request.

## The build

At build time the consumer, for each pin:

1. downloads the URL without its `#sha256=` part;
2. checks the file's sha256 against the pin, and stops the build if it
   differs;
3. puts the file at a fixed path, under the name the model tag gives it.

Beside a detector model file it ships the detector's license, the AGPL, and
the model tag URL. The model tag URL is the pin with
`/releases/download/<model tag>/<file>#sha256=…` turned into
`/releases/tag/<model tag>`.

A consumer may leave its detector pins empty. What it builds then is in its
own doc: occupancy-service's
[README § Models](../occupancy-service/README.md#models).
The publishing command moves only a pin that is set; a person sets the first one.

## Try an unpublished model on a box

Build the occupancy service image with the file and deploy it:

1. Serve the folder that holds the exported files on the local network, for
   example `python3 -m http.server 8000`.
2. On a branch of occupancy-service, point the pins at those files, for
   example
   `ARG DETECTOR_ONNX=http://192.0.2.10:8000/detector.onnx#sha256=<sha256>`,
   and push it.
3. Deploy the branch: `scripts/deploy.sh <user>@<box> <branch>`. The box
   builds the image and starts it.

Delete the branch when done. A model that is good enough is published as a
model tag.
