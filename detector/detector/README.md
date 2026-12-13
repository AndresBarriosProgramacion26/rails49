# Detector — YOLO26n-OBB

Fine-tunes an oriented-box detector on rolling stock and exports it for the
occupancy service, in its own `uv` environment.

The corpus is
[`rails49/r49`](https://github.com/rails49/r49)'s `archives/`; the current model
trains on the ceiling captures in its `archives/iot49/`.
No number this produces is a generalization estimate (`SPEC.md` § Accuracy).
A model is published as a model tag, apart from the packages' release
([`docs/MODELS.md`](https://github.com/rails49/.github/blob/main/docs/MODELS.md)).

## The path

```bash
# 0. the dataset, derived from r49's archives/ at the tip of main
#    (dataset/README.md); add `-- --r49 <commit>` for another commit, or
#    `-- --in <dir>` for a local directory of .r49 folders, relative to dataset/
pnpm --filter dataset run export:yolo

# 1. fine-tune from the DOTA-pretrained OBB checkpoint; the run then saves
#    the figures of the new model and the newest model tag in its directory
uv run python train.py --epochs 20
#    score a finished run again, e.g. one that ran offline
uv run python figures.py runs/tracer

# 2. misses and phantoms on the held-out frames
uv run python evaluate.py runs/tracer/weights/best.pt
#    and the frames with their detections drawn, in runs/tracer/held-out/
uv run python evaluate.py runs/tracer/weights/best.pt --draw runs/tracer/held-out
#    in FP16
uv run python evaluate.py runs/tracer/weights/best.pt --fp16

# a new capture before it is labeled: every image with its detections drawn
uv run python detect.py runs/tracer/weights/best.pt <archive.r49> --dpt <dpt> --out <dir>

# 3. .pt -> ONNX, FP32
uv run python export_onnx.py
```

`train.py` writes to `runs/`, `export_onnx.py` to `models/`. Both are
gitignored. `export_onnx.py` writes `detector.onnx`, FP32, and `detector.json`
beside it, the format and the values the runtime reads (`SPEC.md` § The JSON
file beside a model). The occupancy service loads both.

## What a run trains on

`train.py` splits the labeled-complete images into training, validation and
held-out images, and three folds over the images not held out, by the data
rule in
[`docs/MODELS.md`](https://github.com/rails49/.github/blob/main/docs/MODELS.md#what-a-model-trains-on-and-is-measured-on).
The held-out images are those on `held-out.txt` in the archives directory the
export read. `split.py` applies the rule. A placement with images on both
sides of the list stops the run, naming them.
The run directory `runs/<name>/` holds:

```
r49-commit   the rails49/r49 commit read; absent for a dataset exported with --in
split.json   {"train", "validation", "held_out": [<archive id>/<path>, ...],
              "folds": [[...], [...], [...]]}
train.txt    one tile path per line, the tiles of the training images
val.txt      the tiles of the validation images
test.txt     the tiles of the held-out images, which evaluate.py scores
data.yaml    the Ultralytics dataset: the three lists and the class names
predictions.json
             best.pt's boxes for the held-out images
figures.json the figures of the new model and the newest model tag
<model tag>/ detector.onnx and detector.json of the newest model tag, downloaded
```

`predictions.json` is in occupancy's `predictions-1` format (rails49/occupancy
`docs/SYSTEM.md` § Findings files), for the editor's label review. It names
each image by its path in its archive, such as `images/IMG_2866.jpg`. A model
tag carries it
([`docs/MODELS.md` § Model tag](https://github.com/rails49/.github/blob/main/docs/MODELS.md#model-tag)),
and the occupancy service fetches it from there. `predictions.py` says how the
boxes are made.

## The figures

After training, `figures.py` scores the new model, `weights/best.pt`, and
the newest detector model tag of rails49/rails49 on the held-out images, with the
same code: misses and phantoms at `detector.confidence_threshold`, as
`evaluate.py` counts them, and Ultralytics' mAP50, per archive and in total.
The newest model tag is the latest `detector-model-YYYY-MM-DD[b-z]` release; its
`detector.onnx`, FP32, and its `detector.json` are downloaded into the run
directory, and the model is run on the CPU. `figures.json` holds:

```
{"confidence_threshold": 0.25,
 "new":       {"weights": "weights/best.pt", "archives": {<archive id>: F}, "total": F},
 "model_tag": {"tag": "detector-model-2026-12-09", "archives": {<archive id>: F}, "total": F}}

F = {"images", "cars", "misses", "phantoms", "map50"}
```

The newest model tag is scored only when the canvas and DPT its
`detector.json` states are those of the run's tiles. With no model tag, when
the releases cannot be listed or the model downloaded, or when its canvas or
DPT differs, `model_tag` is `{"tag": null or the tag, "reason": "..."}`, and
the run goes on. `uv run python figures.py runs/<name>` scores a finished run
again.

## The folds

```bash
uv run python folds.py runs/<name> [--data ../dataset/yolo]
```

gives every other labeled-complete image boxes from a model that did not train
on it. It trains the run's three folds one at a time, about two hours on an
Apple M2 Max at 49 images. A comparison of settings does not need it, and a
model tag does not require it. The dataset must be the run's: its
`r49-commit` must match the run's.

The run must hold the `predictions.json`, `split.json` and `args.yaml` that
`train.py` wrote. Fold `k` writes `runs/<name>/fold-<k>/`, and after each fold
its images' boxes are added to `predictions.json`. `folds.py` says how a fold
trains and what its directory holds.

## The input is one canvas tile

The exported graph takes `[1, 3, canvas, canvas]`, `detector.canvas` from
`config.yaml`, read by both scripts — Python reads the authored YAML directly
and never the generated `lib/config`. `export_onnx.py` checks the graph it
wrote has that input, and `rails49-detector` refuses any other. A frame is
resampled to the target DPT, `detector.dpt`, and cut into tiles of that
square, in training and in the runtime alike. See `SPEC.md` § Input geometry.
