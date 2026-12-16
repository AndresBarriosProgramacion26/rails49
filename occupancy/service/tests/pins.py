"""The pins in occupancy's ``deploy/service.Dockerfile``, the parts of a model pin, and the model
files they name, fetched as the image's build fetches them."""

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

OCCUPANCY = Path(__file__).resolve().parents[2]
DOCKERFILE = OCCUPANCY / "deploy" / "service.Dockerfile"
PAGE_DOCKERFILE = OCCUPANCY / "deploy" / "page.Dockerfile"
FETCH = OCCUPANCY / "deploy" / "fetch-model.sh"
MODEL_PINS = ("CLASSIFIER_ONNX", "CLASSIFIER_JSON", "DETECTOR_ONNX", "DETECTOR_JSON")


def pinned(arg: str) -> str:
    """The value the service's Dockerfile gives ``arg``, which may be empty."""
    found = re.search(rf"^ARG {arg}=(\S*)$", DOCKERFILE.read_text(), re.MULTILINE)
    assert found, f"service.Dockerfile pins no {arg}"
    return found.group(1)


@dataclass(frozen=True)
class ModelPin:
    """A model pin, ``<url>#sha256=<sha256>``, as the root docs/MODELS.md gives it."""

    text: str

    @property
    def url(self) -> str:
        return self.text.partition("#sha256=")[0]

    @property
    def sha256(self) -> str:
        return self.text.partition("#sha256=")[2]

    @property
    def file(self) -> str:
        """The file's name, the last part of its URL."""
        return self.url.rpartition("/")[2]

    @property
    def model_tag(self) -> str:
        """The URL of the model tag's page."""
        repository, _, rest = self.url.partition("/releases/download/")
        return f"{repository}/releases/tag/{rest.partition('/')[0]}"


def model_pins() -> list[ModelPin]:
    """The model pins the service's Dockerfile sets, leaving out the empty ones."""
    return [ModelPin(text) for text in map(pinned, MODEL_PINS) if text]


def fetch(pin: str, folder: Path) -> subprocess.CompletedProcess[str]:
    """``deploy/fetch-model.sh`` on ``pin`` and ``folder``, as the image's build runs it."""
    return subprocess.run(["sh", str(FETCH), pin, str(folder)], capture_output=True, text=True)
