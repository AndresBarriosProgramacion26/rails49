import pytest
import torch

from classifier.cut import Shape
from classifier.sweep import model


@pytest.mark.parametrize("name", ["pixels", "lenet", "malexnet"])
@pytest.mark.parametrize("gray", [False, True])
@pytest.mark.parametrize("shape", [Shape(2.2, 5, 10), Shape(4, 7, 20)])
def test_each_sweep_model_gives_one_logit_per_patch_from_the_smallest_to_the_largest_patch(
    name: str, gray: bool, shape: Shape
):
    assert model(name, shape, gray)(torch.rand(2, 3, *shape.size)).shape == (2,)
