"""Train a classifier in 3 folds, then on all folds together, and measure it.

The cache's index gives each position its fold, or marks it held out
(``export``). Held-out positions train no model and set no threshold.

A batch draws ``Setup.per_region`` positions from each of the regions
``inside``, ``end`` and ``elsewhere`` (``positions.Region``). The export
leaves out a clear position within ``BESIDE_G`` of a car on another track, so
no model trains on one, and a sensor in such a place is scored with no
training behind it.

For each input size and fold, a model trains on the other two folds for
``Setup.steps`` steps, keeps its last weights and scores its own fold. The
out-of-fold scores of all folds together set the threshold: the highest that
calls at most ``FALSE_CLEAR`` of their occupied positions clear. The published
model trains on all three folds, takes that threshold and scores the held-out
positions. The newest classifier model tag of rails49/rails49 is downloaded and scored
on them too.

Writes, under the output directory:

- ``<size>.onnx``: the published classifier of each input size, and
  ``<size>-fold<k>.onnx`` that of fold ``k``, 0 to 2. It takes ``patches``,
  B × RGB × 48 × 96 in [0, 1] with the track along the width, and returns
  ``occupied``, B scores in [0, 1].
- ``<size>.json`` and ``<size>-fold<k>.json``: beside each ONNX file, its
  ``format``, the ``across_g``, ``along_g`` and ``dpt`` of its patches, and
  the size's ``threshold``. ``classifier.Classifier`` reads it.
- ``r49-commit``: the rails49/r49 commit the cache was exported from, copied
  from the cache. A cache exported from archives given as paths has none, and
  neither has the run.
- ``scored-positions.json``: the score of every position, in the format
  rails49/occupancy's ``docs/SYSTEM.md`` defines, from the first input size's
  models: each fold model's for its fold, the published model's for the
  held-out positions. A run without a published model writes none.
- ``metrics.json``: per input size, with rates those of ``scoring.report`` at
  the threshold:

  - ``threshold``;
  - ``folds``: the rates on each fold's positions, by fold;
  - ``all``: the rates on the positions of all folds together;
  - ``held_out``: the published model's rates on the held-out positions, as
    ``scoring.per_archive_and_pose`` gives them: per archive, per pose and in
    total. Archives with the same reference image hash in the cache's
    ``references.json`` are one pose; its entry is keyed by that hash and names
    its archives. Absent when nothing is held out;
  - ``newest_model_tag``: beside ``held_out``, the newest classifier model tag of
    rails49/rails49 scored on the same positions at its own threshold, as
    ``model_tag.figures`` gives it: its ``tag``, ``threshold``, ``archives``
    and ``all``, or its ``tag``, ``None`` when there is none, and the
    ``reason`` it was not scored;
  - ``compute``: compute per patch;
  - ``onnx_cpu_ms``: CPU time for a batch of 50 in native onnxruntime.
"""

from __future__ import annotations

import argparse
import json
import shutil
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort
import torch
import torch.nn.functional as F
from torch import nn
from torch.utils.flop_counter import FlopCounterMode

from . import model_tag, scored_positions
from .augment import Augment
from .data import FOLDS, HELD_OUT, REGIONS, Index, load_images, read_index
from .models import MobileNetV3Small
from .patches import Cutter, Jitter, Moves, Shape, in_band
from .runtime import FORMAT
from .scoring import per_archive_and_pose, report, threshold

FALSE_CLEAR = 0.001
"""The share of out-of-fold occupied positions the threshold may call clear."""


@dataclass(frozen=True)
class Setup:
    """How a classifier is trained. ``per_region`` positions of each region
    make a batch, before the band rule drops some."""

    shape: Shape = Shape()
    jitter: Jitter = Jitter()
    steps: int = 4000
    per_region: int = 64
    lr: float = 1e-3
    weight_decay: float = 1e-4
    seed: int = 0


def batch(index: Index, rng: np.random.Generator, setup: Setup) -> tuple[Index, Moves]:
    """Positions drawn evenly across the regions, and their moves. A position
    the moves put in the band is dropped."""
    rows = np.concatenate(
        [
            rng.choice(np.flatnonzero(index.region == region), setup.per_region)
            for region in REGIONS
            if np.any(index.region == region)
        ]
    )
    moves = setup.jitter.draw(rng, len(rows))
    keep = ~in_band(index.ahead_g[rows], index.behind_g[rows], moves.along_g)
    return index.take(rows[keep]), moves.take(keep)


def train(model: nn.Module, cut: Cutter, index: Index, setup: Setup, device: torch.device) -> None:
    """Train ``model`` on ``index``'s positions."""
    rng = np.random.default_rng(setup.seed)
    augment = Augment(g_px=setup.shape.dpt)
    model.to(device).train()
    optimizer = torch.optim.AdamW(model.parameters(), setup.lr, weight_decay=setup.weight_decay)
    schedule = torch.optim.lr_scheduler.OneCycleLR(optimizer, setup.lr, total_steps=setup.steps)
    for step in range(setup.steps):
        positions, moves = batch(index, rng, setup)
        x = augment(cut(positions, moves), rng)
        y = torch.from_numpy(positions.occupied).float().to(device)
        loss = F.binary_cross_entropy_with_logits(model(x), y)
        optimizer.zero_grad()
        loss.backward()
        optimizer.step()
        schedule.step()
        if step % 500 == 0 or step == setup.steps - 1:
            print(f"  step {step}: loss {loss.item():.4f}", flush=True)


@torch.no_grad()
def predict(model: nn.Module, cut: Cutter, index: Index, device: torch.device) -> np.ndarray:
    """The score of each of ``index``'s positions, unmoved."""
    model.to(device).eval()
    scores = []
    for start in range(0, len(index), 1024):
        rows = np.arange(start, min(start + 1024, len(index)))
        scores.append(torch.sigmoid(model(cut(index.take(rows), Moves.none(len(rows))))).cpu())
    return torch.cat(scores).double().numpy()


def compute(model: nn.Module, shape: Shape) -> dict[str, float]:
    """Multiply-accumulates and parameters per patch."""
    model.cpu().eval()
    counter = FlopCounterMode(display=False)
    with counter, torch.no_grad():
        model(torch.zeros(1, 3, *shape.size))
    return {
        "macs": counter.get_total_flops() / 2,
        "params": sum(p.numel() for p in model.parameters()),
    }


def export_onnx(model: nn.Module, shape: Shape, path: Path) -> None:
    model.cpu().eval()
    scored = nn.Sequential(model, nn.Sigmoid()).eval()
    torch.onnx.export(
        scored,
        (torch.zeros(2, 3, *shape.size),),
        path,
        input_names=["patches"],
        output_names=["occupied"],
        dynamic_shapes=({0: torch.export.Dim("batch")},),
        external_data=False,
    )


def onnx_cpu_ms(path: Path, shape: Shape, threads: int) -> float:
    """Median time, in ms, for one batch of 50 patches in native onnxruntime on CPU.
    ``threads`` 0 lets onnxruntime choose."""
    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    session = ort.InferenceSession(path, options, providers=["CPUExecutionProvider"])
    x = np.random.default_rng(0).random((50, 3, *shape.size), dtype=np.float32)
    for _ in range(5):
        session.run(None, {"patches": x})
    times = []
    for _ in range(50):
        start = time.perf_counter()
        session.run(None, {"patches": x})
        times.append(time.perf_counter() - start)
    return float(np.median(times) * 1000)


def run(
    cache: Path,
    out: Path,
    sizes: dict[str, Callable[[], nn.Module]],
    setup: Setup,
    device: torch.device,
    final: bool = True,
) -> dict[str, Any]:
    """Train and score each of ``sizes``' classifiers; see the module. Without
    ``final``, no classifier is trained on all folds, nothing is measured on the
    held-out positions, and the CPU time is that of the first fold's."""
    out.mkdir(parents=True, exist_ok=True)
    recorded = cache / "r49-commit"
    commit = recorded.read_text().strip() if recorded.exists() else None
    if commit is not None:
        shutil.copyfile(recorded, out / "r49-commit")
        print(f"rails49/r49 at {commit}", flush=True)
    else:
        (out / "r49-commit").unlink(missing_ok=True)
        print("The cache records no r49 commit: it was exported from local archives.", flush=True)
    index = read_index(cache / "index.csv", setup.shape.dpt)
    cut = Cutter(load_images(cache, index), index.dpt, setup.shape, setup.jitter, device)
    held_out = index.take(index.fold == HELD_OUT)
    index = index.take(index.fold != HELD_OUT)
    metrics: dict[str, Any] = {"setup": asdict(setup), "false_clear_target": FALSE_CLEAR}
    first_size = next(iter(sizes))
    for size, make in sizes.items():
        print(f"{size}", flush=True)
        score = np.zeros(len(index))
        for k in range(FOLDS):
            print(f" fold {k}", flush=True)
            model = make()
            train(model, cut, index.take(index.fold != k), setup, device)
            score[index.fold == k] = predict(model, cut, index.take(index.fold == k), device)
            export_onnx(model, setup.shape, out / f"{size}-fold{k}.onnx")
        names = [f"{size}-fold{k}" for k in range(FOLDS)]
        t = threshold(score, index.occupied, FALSE_CLEAR)
        rng = np.random.default_rng(setup.seed)
        result: dict[str, Any] = {
            "threshold": t,
            "folds": {
                str(k): report(score[index.fold == k], index.take(index.fold == k), t, rng)
                for k in range(FOLDS)
            },
            "all": report(score, index, t, rng),
        }
        if final:
            print(" all folds", flush=True)
            model = make()
            train(model, cut, index, setup, device)
            export_onnx(model, setup.shape, out / f"{size}.onnx")
            names.insert(0, size)
            held_out_score = score[:0]
            if len(held_out):
                held_out_score = predict(model, cut, held_out, device)
                references = json.loads((cache / "references.json").read_text())
                result["held_out"] = per_archive_and_pose(
                    held_out_score, held_out, t, rng, references
                )
                result["newest_model_tag"] = model_tag.figures(cache, held_out, rng, references)
            if size == first_size:
                scored_positions.write(
                    out, [(index, score), (held_out, held_out_score)], t, setup.shape, commit
                )
        settings = {"format": FORMAT, **asdict(setup.shape), "threshold": t}
        for name in names:
            (out / f"{name}.json").write_text(json.dumps(settings, indent=2) + "\n")
        result["compute"] = compute(make(), setup.shape)
        result["onnx_cpu_ms"] = {
            f"threads_{n or 'auto'}": onnx_cpu_ms(out / f"{names[0]}.onnx", setup.shape, n)
            for n in (1, 0)
        }
        metrics[size] = result
        (out / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Train MobileNetV3-Small at 2× in 3 folds, then on all folds together."
    )
    parser.add_argument("--cache", type=Path, default=Path("cache"), help="default: cache")
    parser.add_argument(
        "--out", type=Path, default=Path("runs/baseline"), help="default: runs/baseline"
    )
    parser.add_argument("--steps", type=int, default=Setup.steps, help=f"default: {Setup.steps}")
    args = parser.parse_args()
    device = torch.device("mps" if torch.backends.mps.is_available() else "cpu")
    print(f"device: {device}", flush=True)
    sizes: dict[str, Callable[[], nn.Module]] = {"2x": lambda: MobileNetV3Small(upsample=2)}
    run(args.cache, args.out, sizes, Setup(steps=args.steps), device)
