"""The classifiers trained here. Each takes patches as B × RGB × height × width
in [0, 1] and returns one logit per patch, positive for occupied."""

from __future__ import annotations

from collections.abc import Callable

import torch
import torch.nn.functional as F
from torch import nn
from torchvision.models import MobileNet_V3_Small_Weights, mobilenet_v3_small


class MobileNetV3Small(nn.Module):
    """MobileNetV3-Small from torchvision's ImageNet weights, with one output.
    The patch is upsampled ``upsample`` times before the network."""

    mean: torch.Tensor
    std: torch.Tensor

    def __init__(self, upsample: int = 1) -> None:
        super().__init__()
        self.net = mobilenet_v3_small(weights=MobileNet_V3_Small_Weights.IMAGENET1K_V1)
        last = self.net.classifier[-1]
        assert isinstance(last, nn.Linear)
        self.net.classifier[-1] = nn.Linear(last.in_features, 1)
        self.upsample = upsample
        self.register_buffer("mean", torch.tensor([0.485, 0.456, 0.406])[:, None, None])
        self.register_buffer("std", torch.tensor([0.229, 0.224, 0.225])[:, None, None])

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        if self.upsample > 1:
            x = F.interpolate(x, scale_factor=self.upsample, mode="bilinear", align_corners=False)
        return self.net((x - self.mean) / self.std).squeeze(1)


class _Small(nn.Module):
    """A network trained from scratch on patches of ``size``, height × width.
    A ``gray`` one turns the patch gray first. ``features`` makes the
    convolutional part from the input channels; ``head`` the rest from the
    number of features it leaves."""

    luma: torch.Tensor

    def __init__(
        self,
        size: tuple[int, int],
        gray: bool,
        features: Callable[[int], nn.Module],
        head: Callable[[int], nn.Module],
    ) -> None:
        super().__init__()
        self.gray = gray
        self.register_buffer("luma", torch.tensor([0.299, 0.587, 0.114])[:, None, None])
        self.features = features(1 if gray else 3)
        with torch.no_grad():
            n = self.features(torch.zeros(1, 1 if gray else 3, *size)).numel()
        self.head = head(n)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        if self.gray:
            x = (x * self.luma).sum(1, keepdim=True)
        return self.head(self.features(x - 0.5).flatten(1)).squeeze(1)


class Pixels(_Small):
    """Logistic regression on the patch's pixels."""

    def __init__(self, size: tuple[int, int], gray: bool = False) -> None:
        super().__init__(size, gray, lambda c: nn.Identity(), lambda n: nn.Linear(n, 1))


class LeNet5(_Small):
    """LeNet-5 with ReLU and max pooling: two 5 × 5 convolutions of 6 and 16
    channels, each pooled 2 × 2, then layers of 120, 84 and 1."""

    def __init__(self, size: tuple[int, int], gray: bool = False) -> None:
        super().__init__(
            size,
            gray,
            lambda c: nn.Sequential(
                nn.Conv2d(c, 6, 5, padding=2),
                nn.ReLU(),
                nn.MaxPool2d(2),
                nn.Conv2d(6, 16, 5),
                nn.ReLU(),
                nn.MaxPool2d(2),
            ),
            lambda n: nn.Sequential(
                nn.Linear(n, 120), nn.ReLU(), nn.Linear(120, 84), nn.ReLU(), nn.Linear(84, 1)
            ),
        )


class MAlexNet(_Small):
    """mAlexNet's layers: convolutions of 16, 20 and 30 channels, each pooled
    3 × 3 with stride 2, then layers of 48 and 1. The first convolution is
    5 × 5 with stride 1, not 11 × 11 with stride 4, as the patch is far smaller
    than mAlexNet's 224 × 224."""

    def __init__(self, size: tuple[int, int], gray: bool = False) -> None:
        super().__init__(
            size,
            gray,
            lambda c: nn.Sequential(
                nn.Conv2d(c, 16, 5, padding=2),
                nn.ReLU(),
                nn.MaxPool2d(3, 2),
                nn.Conv2d(16, 20, 5, padding=2),
                nn.ReLU(),
                nn.MaxPool2d(3, 2),
                nn.Conv2d(20, 30, 3, padding=1),
                nn.ReLU(),
                nn.MaxPool2d(3, 2),
            ),
            lambda n: nn.Sequential(nn.Linear(n, 48), nn.ReLU(), nn.Linear(48, 1)),
        )
