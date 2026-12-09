"""Train and score one setting of the model, patch and DPT sweep (#6) in 3 folds,
with the training and scoring of ``train``. No classifier is trained on all
folds, and nothing is measured on the held-out positions. Writes ``train.run``'s
files under ``<out>/<setting>/``, the setting named
``<model>-<across>x<along>-dpt<dpt>``, with ``-gray`` for a gray model.

    uv run python -m classifier.sweep --model lenet --across 2.6 --dpt 13
"""

from __future__ import annotations

import argparse
from pathlib import Path

import torch
from torch import nn

from .cut import Shape
from .models import LeNet5, MAlexNet, MobileNetV3Small, Pixels
from .train import Setup, run


def model(name: str, shape: Shape, gray: bool) -> nn.Module:
    """A new model ``name`` for patches of ``shape``."""
    if name == "mobilenet-2x":
        assert not gray
        return MobileNetV3Small(upsample=2)
    return {"pixels": Pixels, "lenet": LeNet5, "malexnet": MAlexNet}[name](shape.size, gray)


def main() -> None:
    parser = argparse.ArgumentParser(description="Train and score one setting of the sweep.")
    parser.add_argument(
        "--model", required=True, choices=["pixels", "lenet", "malexnet", "mobilenet-2x"]
    )
    parser.add_argument("--across", type=float, default=Shape.across_g, help="gauges")
    parser.add_argument("--along", type=float, default=Shape.along_g, help="gauges")
    parser.add_argument("--dpt", type=float, default=Shape.dpt)
    parser.add_argument("--gray", action="store_true")
    parser.add_argument("--seed", type=int, default=Setup.seed)
    parser.add_argument("--cache", type=Path, default=Path("cache"), help="default: cache")
    parser.add_argument("--out", type=Path, default=Path("runs/sweep"), help="default: runs/sweep")
    args = parser.parse_args()
    shape = Shape(args.across, args.along, args.dpt)
    name = f"{args.model}-{shape.across_g:g}x{shape.along_g:g}-dpt{shape.dpt:g}"
    name += "-gray" * args.gray + (f"-seed{args.seed}" if args.seed else "")
    device = torch.device("mps" if torch.backends.mps.is_available() else "cpu")
    print(f"{name} on {device}", flush=True)
    run(
        args.cache,
        args.out / name,
        {name: lambda: model(args.model, shape, args.gray)},
        Setup(shape=shape, seed=args.seed),
        device,
        final=False,
    )


if __name__ == "__main__":
    main()
