# rails49 detector

The detector side of [rails49 occupancy](https://github.com/rails49/occupancy),
which detects track occupancy on a model railroad from an overhead camera. This
repository holds the training-data export, YOLO training, the model, and the
detector's runtime in Python. The UI, the live view and the deploy are in
occupancy.

**WARNING**: The detector sometimes misses rolling stock and sometimes reports
trains where there are none. It is not a safety interlock. Responsibility for
safe operation rests with the user.

`lib/detector` is `@rails49/detector`: the car box, the tile layout and the
resample the training-data export uses. `lib/detector-py` is `rails49-detector`,
the runtime with no Torch, which the occupancy service's image installs from this
folder. Neither is published. A model is published as a model tag ([`docs/MODELS.md`](https://github.com/rails49/.github/blob/main/docs/MODELS.md)).

## Development

Requires [pnpm](https://pnpm.io/), Node at the version in `.nvmrc`, and
[uv](https://github.com/astral-sh/uv). Run from the repository root unless
noted.

| Task | Command |
| :--- | :--- |
| Install dependencies | `pnpm install` |
| Full check (stale-config check, typecheck, TS tests, Python lint and tests) | `bin/test.sh` |
| Install the hooks: pre-commit refuses commits on `main`, pre-push runs the root gate | `../scripts/install-hooks.sh` |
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

## Models

A model is published as a model tag, a release of the one repository named
`detector-model-YYYY-MM-DD` (`b`, `c`… for a second one that day), with
`detector.onnx`, `detector.json` and the run's `predictions.json`, as
[`docs/MODELS.md` § Model tag](https://github.com/rails49/.github/blob/main/docs/MODELS.md#model-tag)
describes. That doc also states that a person, not a gate, decides a model is
good enough (ADR 0007).

From the root of a clean checkout, with the files under those names:

```bash
python3 scripts/model.py publish detector --notes-file notes.md \
  detector/detector/models/detector.onnx detector/detector/models/detector.json \
  detector/detector/runs/<name>/predictions.json
```

It creates the release (never GitHub's latest), opens the pull request that
moves every detector pin to the new tag, and sets it to merge when the gate is
green.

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
