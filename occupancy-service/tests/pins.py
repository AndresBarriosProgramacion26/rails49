"""The pins in ``deploy/service.Dockerfile``, and the model files they name, fetched as the image's
build fetches them."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCKERFILE = ROOT / "deploy" / "service.Dockerfile"
FETCH = ROOT / "deploy" / "fetch-model.sh"


def pinned(arg: str) -> str:
    """The value the service's Dockerfile gives ``arg``, which may be empty."""
    found = re.search(rf"^ARG {arg}=(\S*)$", DOCKERFILE.read_text(), re.MULTILINE)
    assert found, f"service.Dockerfile pins no {arg}"
    return found.group(1)


def fetch(pin: str, folder: Path) -> None:
    """The file ``pin`` names, in ``folder``, with its sha256 checked."""
    subprocess.run(["sh", str(FETCH), pin, str(folder)], check=True)
