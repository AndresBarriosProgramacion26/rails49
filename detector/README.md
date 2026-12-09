# rails49 detector

The detector side of [rails49 occupancy](https://github.com/rails49/occupancy),
which detects track occupancy on a model railroad from an overhead camera. This
repository holds the training-data export, YOLO training, the model, and the
two runtimes of the detector: one in the browser and one in Python. The UI, the
live view and the deploy are in occupancy.

**WARNING**: The detector sometimes misses rolling stock and sometimes reports
trains where there are none. It is not a safety interlock. Responsibility for
safe operation rests with the user.

`lib/detector` is [`@rails49/detector`](https://www.npmjs.com/package/@rails49/detector)
on npm, the package occupancy's UI depends on
([occupancy ADR 0019](https://github.com/rails49/occupancy/blob/main/docs/adr/0019-detection-and-training-move-to-rails49-detector.md)).
`lib/detector-py` is `rails49-detector` on PyPI, the same runtime with no Torch,
for the occupancy service. A model is published as a model tag, apart from
these packages ([`docs/MODELS.md`](https://github.com/rails49/.github/blob/main/docs/MODELS.md)).

## Development

Requires [pnpm](https://pnpm.io/), Node at the version in `.nvmrc`, and
[uv](https://github.com/astral-sh/uv). Run from the repository root unless
noted.

| Task | Command |
| :--- | :--- |
| Install dependencies | `pnpm install` |
| Full check (stale-config check, typecheck, TS tests, Python lint and tests) | `bin/test.sh` |
| Install the hooks: pre-commit refuses commits on `main`, pre-push runs `bin/test.sh` | `bin/install-hooks.sh` |
| Typecheck all packages | `pnpm typecheck` |
| All TS tests | `pnpm test` |
| Tests for one package | `pnpm --filter @rails49/detector test` |
| Regenerate `config.json` and `lib/config` | `pnpm config:generate` |
| Python lint, format, types | `cd detector && uv run ruff check . && uv run black --check . && uv run pyright`; the same in `lib/detector-py` |
| `rails49-detector`'s tests | `cd lib/detector-py && uv sync --all-extras && uv run pytest` |
| Rewrite the resample cases from the installed sharp | `pnpm --filter dataset run conformance:resample` (see [conformance/README.md](conformance/README.md)) |
| Derive the detector dataset | `pnpm --filter dataset run export:yolo -- [--r49 <commit>] [--dpt <n>]`, r49's `archives/` at that commit, the tip of `main` when absent; `--in <dir>` for a local directory (writes `dataset/yolo/`; see [dataset/README.md](dataset/README.md)) |
| Fine-tune, measure and export the detector | `cd detector && uv run python train.py --epochs 20 && uv run python evaluate.py runs/tracer/weights/best.pt && uv run python export_onnx.py` (see [detector/README.md](detector/README.md)) |
| Train a finished run's three folds and add their predictions to its `predictions.json` | `cd detector && uv run python folds.py runs/<name>`, about two hours (see [detector/README.md](detector/README.md)) |
| Draw a model's detections on a new, unlabeled archive | `cd detector && uv run python detect.py runs/<name>/weights/best.pt <archive.r49> --dpt <dpt> --out <dir>` (see [detector/README.md](detector/README.md)) |
| Run occupancy's gate, or its UI, against this checkout's package | in a [rails49/occupancy](https://github.com/rails49/occupancy) checkout beside this one, `bin/with-detector.sh` (or `bin/with-detector.sh pnpm --filter @occupancy/ui dev`); it packs `../detector` |
| Build and deploy the Safari test page for #42 | see [bench/README.md](bench/README.md) |

## Releasing

A tag `vX.Y.Z` on `main` publishes `@rails49/detector` `X.Y.Z` to npm and
`rails49-detector` `X.Y.Z` to PyPI through trusted publishing, then makes a GitHub
Release with generated notes.

1. In a pull request, set the same version in `lib/detector/package.json` and
   `lib/detector-py/pyproject.toml`.
2. Merge it.
3. With the merge commit checked out, run occupancy's gate against it
   (`bin/with-detector.sh`, see [Development](#development)).
4. Tag the merge commit on `main` and push the tag:

   ```sh
   git tag vX.Y.Z
   git push origin vX.Y.Z
   ```

After the tag, a bump PR moves the detector's pin in each repository that
[`docs/PINS.md`](https://github.com/rails49/.github/blob/main/docs/PINS.md)
lists, and merges itself on a green gate. The next installation release
carries it to the box.

The [release workflow](.github/workflows/release.yml) publishes nothing for a
tag that is not `vX.Y.Z`, not on `main`, or not both packages' version. It
publishes the tarball `bin/check-package.sh` checked and the files
`bin/check-wheel.sh` checked. Neither registry accepts a version twice; a failed
publish is fixed by re-running its job.

PyPI needs a trusted publisher for `rails49-detector` before the first publish:
repository `rails49/detector`, workflow `release.yml`, environment `release`.

A release `vX.Y.Z` carries code only. A model is published as a model tag,
apart from it, as [`docs/MODELS.md`](https://github.com/rails49/.github/blob/main/docs/MODELS.md)
describes. That doc also states that a person, not a gate, decides a model is
good enough (ADR 0007).

## Contributing

See [SPEC.md](SPEC.md) for what the detector must do, and
[docs/SYSTEM.md](docs/SYSTEM.md) for how the stages fit together.
[lib/CLAUDE.md](lib/CLAUDE.md) holds the interface rules the TypeScript
packages follow.

Pull requests are welcome. By contributing you agree that your contributions
are licensed under the [GNU Affero General Public License v3.0](LICENSE), the
same terms that cover the rest of the project. There is no CLA.

## License

Copyright (C) 2026 Bernhard Boser

This program is free software: you can redistribute it and/or modify it under
the terms of the GNU Affero General Public License as published by the Free
Software Foundation, either version 3 of the License, or (at your option) any
later version. See [LICENSE](LICENSE) for the full text.

The project is AGPL-3.0 because the detector is fine-tuned from
[Ultralytics YOLO](https://github.com/ultralytics/ultralytics) weights, which
are AGPL-3.0 licensed; trained weights inherit those terms
([ADR 0015](docs/adr/0015-only-the-yolo-detector-is-agpl.md)).
If you deploy a modified version, the licence requires you to make your source
available to its users.
