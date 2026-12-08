import hashlib
from pathlib import Path

import pytest
from pins import fetch, pinned

pytest_plugins = ["rails49_testing.broker"]


@pytest.fixture(scope="session")
def classifier_model(request: pytest.FixtureRequest) -> Path:
    """The classifier model that the service's Dockerfile pins, fetched once per pin into pytest's
    cache, with its JSON file beside it."""
    pins = [pinned("CLASSIFIER_ONNX"), pinned("CLASSIFIER_JSON")]
    key = hashlib.sha256(" ".join(pins).encode()).hexdigest()[:16]
    folder = request.config.cache.mkdir(f"classifier-{key}")
    model = folder / "classifier.onnx"
    if not model.with_suffix(".json").exists():
        for pin in pins:
            fetch(pin, folder)
    return model
