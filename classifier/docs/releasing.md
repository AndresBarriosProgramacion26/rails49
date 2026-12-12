# Releasing the package

A tag `vX.Y.Z` on `main` publishes `rails49-classifier` to PyPI with version
`X.Y.Z`, then makes a GitHub Release with generated notes.

1. In a pull request, set the version in `pyproject.toml`.
2. Merge it.
3. Tag the merge commit on `main` and push the tag:

   ```sh
   git tag vX.Y.Z
   git push origin vX.Y.Z
   ```

After the tag, a bump PR moves the classifier's pin in each repository that
[`docs/PINS.md`](https://github.com/rails49/.github/blob/main/docs/PINS.md)
lists, and merges itself on a green gate. The next installation release
carries it to the box.

The [release workflow](../.github/workflows/release.yml) publishes nothing for a
tag that is not `vX.Y.Z`, not on `main`, or not the package's version. It
publishes the wheel that `bin/check-wheel.sh` scored a frame with.

If the publish fails, re-run that job. PyPI does not accept a version twice, so a
version that was published stays published.

## The first release

PyPI needs a trusted publisher before the first tag. Add a pending publisher at
<https://pypi.org/manage/account/publishing/>:

| Field | Value |
| :--- | :--- |
| PyPI project name | `rails49-classifier` |
| Owner | `rails49` |
| Repository name | `classifier` |
| Workflow name | `release.yml` |
| Environment name | `release` |

## What a classifier model is measured on

A model is published apart from the package, as rails49/.github's
[`docs/MODELS.md`](https://github.com/rails49/.github/blob/main/docs/MODELS.md)
describes. A model is published only from a run whose directory holds
`r49-commit`, the rails49/r49 commit the notes state. A run from archives given
as local paths records no commit, and a model from it is not published.

A classifier model tag holds `classifier.onnx`, `classifier.json` and the run's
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
