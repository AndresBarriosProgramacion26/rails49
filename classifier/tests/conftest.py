from pathlib import Path

import pytest
from graphs import write_model


@pytest.fixture
def model(tmp_path: Path) -> Path:
    """A stand-in classifier model, with its JSON file beside it."""
    return write_model(tmp_path)
