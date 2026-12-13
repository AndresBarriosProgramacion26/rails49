# Classifier models

A model is published as a model tag, as rails49/.github's
[`docs/MODELS.md`](https://github.com/rails49/.github/blob/main/docs/MODELS.md)
describes. A model is published only from a run whose directory holds
`r49-commit`, the rails49/r49 commit the notes state. A run from archives given
as local paths records no commit, and a model from it is not published.

A classifier model tag is a release of the one repository named
`classifier-model-YYYY-MM-DD`, with `b`, `c`… for a second one that day. It
holds `classifier.onnx`, `classifier.json` and the run's
`scored-positions.json`, as
[`docs/MODELS.md` § Model tag](https://github.com/rails49/.github/blob/main/docs/MODELS.md#model-tag)
lists. The format of `scored-positions.json` is `scored-positions-2`,
which rails49/occupancy's
[`docs/SYSTEM.md` § Findings files](https://github.com/rails49/occupancy/blob/main/docs/SYSTEM.md#findings-files)
defines.

For the classifier, a model tag's notes state false clear and false occupied at the model's
threshold, with 95% intervals from resampling placements. They are counted per
(image, position) along all labeled track, and given overall, by region and by
distance from the image center. The notes give the published model's rates on
the held-out images, per archive, per pose and in total, beside the previous model's on
the same images at its own threshold, and the fold models' rates on the other
images, which set the threshold. The run's `metrics.json` holds the previous
model's under `newest_model_tag`. The goals are false clear ≤ 0.1%
and false occupied ≤ 1%. A model that misses them can still be published. The
notes say that the numbers hold for one layout and one set of stock, and that
the corpus has too few independent train ends to confirm 0.1% false clear.

## Publish a model

From the root of a clean checkout, with the run's main model and its JSON file
renamed `classifier.onnx` and `classifier.json`:

```bash
python3 scripts/model.py publish classifier --notes-file notes.md \
  <dir>/classifier.onnx <dir>/classifier.json classifier/runs/baseline/scored-positions.json
```

It creates the release (never GitHub's latest), opens the pull request that
moves every classifier pin to the new tag, and sets it to merge when the gate
is green.
