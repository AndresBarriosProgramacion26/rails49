# Occupancy Dataset Preparation

Tools for deriving training data from `.r49` railroad layout archives: the
**detector** export.

## Scripts

### `pnpm run export:yolo` — the detector dataset

Derives the Ultralytics OBB layout directly from a directory of archives, with
no intermediate database:

```bash
pnpm --filter dataset run export:yolo -- --r49 3425d0e --out yolo
```

The corpus is the `archives/` of [`rails49/r49`](https://github.com/rails49/r49)
at the commit `--r49` names, full or short, or at the tip of its `main` when
`--r49` is absent; the labels live there, not here. Its `archives/iot49/` holds
the ceiling captures, and its `archives/held-out.txt` the held-out list. The
export fetches only `archives/` of that commit from GitHub into
`r49/<commit>/`, which git ignores, and reuses a commit it already holds there.
It writes the commit to `yolo/r49-commit`, and `train.py` copies that into the
run.

`--in <dir>` exports a local directory instead, such as archives not yet in r49.
It is scanned recursively for `.r49` folders. A dataset built that way records
no commit, and `train.py` says so. `train.py` reads the held-out list from
`<dir>/held-out.txt`.
`--out` defaults to `yolo`, is gitignored, and is **replaced
wholesale** on every run (it refuses to delete a directory that holds no
`tiles.json`, so a mistyped `--out` cannot eat your home directory).

Every image is resampled to the target DPT, `detector.dpt`; `--dpt <n>`
resamples to DPT `n` instead. An archive whose native DPT is below it is fatal:
training never upsamples.
Each image is decoded to raw pixels before it is resized, so `detect` can
match the resize (`resample` in `lib/detector/src/resample.ts`).

```
yolo/
  images/<archive>__<image>__<x>_<y>.jpg   one canvas tile
  labels/<archive>__<image>__<x>_<y>.txt   class + 8 normalized corners
  tiles.json                               the archives directory read; per image its archive id,
                                           its path in the archive, frame, cars and each tile's
                                           place in the frame
  r49-commit                               the r49 commit read; absent with --in
```

`<image>` is the image's path in its archive less its extension, with `/`
written as `-`: `images/IMG_2866.jpg` gives `images-IMG_2866`.

The export assigns no image to a split. `detector/train.py` splits the images
by the held-out list and writes the split into its run directory
(`detector/README.md`).

The rules it applies are `SPEC.md` § YOLO annotations:

* **`labeled_complete` is the one hard gate.** An image a human has not vouched
  for is skipped whole — one unlabeled car in an exported frame teaches the
  detector that cars are background, and that loss is shared across the image
  so it cannot be scoped away per class. An image with no label file is not
  labeled complete, so a reference image that a second archive shares without
  its label file is exported once, from the archive that labels it. A
  complete image with *no* cars is legitimate and exports an empty label file:
  it is an all-background sample.
* **Everything else that could drop a car is fatal**, never a silent skip: a
  class no entry of `detector.classes` prefixes, an uncalibrated archive (no
  DPT means no derivable width), a zero-length span.
* **Width is derived, not stored** — `DPT × standard_width / standard_gauge`.
  The scale ratio cancels, so a car is 2.09 track-widths wide in every scale.
* **Every image is cut into `detector.canvas` tiles** overlapping by
  `detector.tile_overlap_mm`, converted to pixels like car width. A frame
  smaller than the canvas is one tile, padded on the right and bottom. The
  positions are `inputLayout`'s, from `@rails49/detector`, which
  `rails49-detector` follows through `conformance/`.
* An exclusion zone is blacked out in every image of its archive, before
  the image is cut into tiles: each pixel whose centre is in a zone is set to
  0. A zone's points are reference-image pixels, which every image shares,
  scaled to the target DPT as the labels are. A car whose centre, the middle of
  its span, is in a zone is left out of the image's labels and of `tiles.json`,
  whatever its class. The run reports how many cars it left out.
  `inExclusionZone` from `@rails49/r49` decides both.
* A car whose box does not overlap the image is in no tile and not in
  `tiles.json`. A box that only touches the image's edge does not overlap it.
  Its class is checked before the overlap. The run reports how many cars it
  left out.
  A box that reaches past the image's edge is kept, clipped at the edge.
* An image's cars in `tiles.json` are its labels less those left out for a
  zone or for being outside the image, as spans in the resampled frame,
  unclamped. Each is in at least one tile.
* A tile carries every car whose box reaches into it. Corners are **clamped**
  into the tile; Ultralytics rejects a label file carrying one outside, and a
  clamped box beats no box. The run reports how many moved.
* An image that decodes at another size than `camera.resolution` **warns** and
  still exports: its labels are normalized against `camera.resolution`.

`src/yolo_rules.ts` holds all of these as one function, `planArchive`: a
manifest, the archive's images with their labels and an image decoder in, and
per image the resampled size, the exclusion zones at that size, the cars left
out for a zone and for being outside the image, the tiles with their label
lines, and warnings, or the reasons
it is fatal. Nothing in it touches the filesystem or `sharp`,
and it is where the tests point; `src/yolo_export.ts` only walks directories,
decodes, writes what it is handed and reports, and names every fatal image of
an archive before writing any of it. `blackOut` in `src/yolo_pixels.ts` blacks
out the zones of the resampled pixels. The car box itself is not there:
`carWidthPx` and `spanToPolygon` are `@rails49/detector`'s, so that the width
constant has one home.

## Directory Structure

There are no `.r49` archives here any more (rails49/occupancy#63). The corpus,
for training and testing, is the `archives/<handle>/<slug>.r49` tree of
[`rails49/r49`](https://github.com/rails49/r49), which takes submissions by pull
request under CC BY 4.0. It holds the ceiling captures, in `archives/iot49/`.
No number derived from them predicts model accuracy (`SPEC.md` § Accuracy).

*   `r49/<commit>/archives/`: r49's archives at each commit the export has read
    (gitignored).

*   `yolo/`: The generated detector dataset (gitignored; `export:yolo` writes
    it). `tiles.json` names an absolute path, so it is machine-specific by
    construction — regenerate rather than copy it.
*   `src/yolo_export.ts`, `src/yolo_rules.ts`: the detector export and its rules
    (the car box is `@rails49/detector`'s).
