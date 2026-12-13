# CLAUDE.md

The classifier side of [rails49/occupancy](https://github.com/rails49/occupancy):
patch export, training, the `rails49-classifier` Python package, and the
`@rails49/classifier` browser package. The plan is #12.

The classifier sometimes reports a car that is not there, and sometimes misses
one. Present nothing here as a safety interlock.

gate: bin/test.sh

## Where things are

- Terms: `GLOSSARY.md`. Decisions: `docs/adr/`. Research notes: `docs/research/`.

## Commands

- `bin/test.sh`: Ruff, Black, Pyright and pytest. The pre-push hook of `../scripts/install-hooks.sh` runs it through the root gate. The sandbox blocks OpenVINO's JIT and the process aborts, so run it, and any test that scores on OpenVINO, outside the sandbox.
- `uv run export --dpt 16 [--r49 <commit>]`: exports rails49/r49's archives at the tip of
  `main`, or at `<commit>`, into `cache/`. Archives given as paths record no commit and
  hold nothing out. `src/classifier/export.py` describes the output.
- `uv run train`: trains and measures MobileNetV3-Small at 2× from `cache/` into
  `runs/baseline/`. `src/classifier/train.py` describes the output and the threshold. It
  uses MPS when it can, and the sandbox blocks MPS, so run it outside the sandbox.
- `uv run python -m classifier.sweep --model lenet --across 2.6 --dpt 13`: trains and scores
  one setting of the #6 sweep in 3 folds and writes `runs/sweep/<setting>/`.
  `src/classifier/sweep.py` lists the options.
- `pnpm -C bench bench <threads> runs/baseline/*.onnx`: times a batch of 50 patches in
  onnxruntime-web WASM under Node.
