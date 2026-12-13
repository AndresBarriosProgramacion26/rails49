"""The root `.github/workflows/ci.yml`, its `occupancy-service` job read rather than run."""

import re
from pathlib import Path

import pytest

WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "ci.yml"
TEXT = WORKFLOW.read_text()


def job(name: str) -> str:
    """The lines of one job, from its key to the next job's."""
    found = re.search(rf"^  {name}:\n(.*?)(?=^  \w[\w-]*:\n|\Z)", TEXT, re.M | re.S)
    assert found is not None, name
    return found.group(1)


def builds_images(paths: list[str]) -> bool:
    """Whether the `changes` step's pattern matches one of these changed paths."""
    pattern = re.search(r"grep -qE '([^']+)'", job("occupancy-service"))
    assert pattern is not None
    return any(re.search(pattern.group(1), path) for path in paths)


@pytest.mark.parametrize(
    "path",
    [
        "occupancy-service/deploy/service.Dockerfile",
        "occupancy-service/src/occupancy_service/l1.py",
        "occupancy-service/pyproject.toml",
        "occupancy-service/uv.lock",
        "occupancy-service/.python-version",
        "occupancy-service/README.md",
        "occupancy-service/.dockerignore",
        "occupancy-service/compose.yaml",
        ".github/workflows/ci.yml",
        "classifier/src/classifier/model.py",
        "detector/lib/detector-py/pyproject.toml",
        "occupancy/ui/src/main.ts",
        "occupancy-service/tests/test_images.py",
        "occupancy-service/tests/fake_l1.py",
        "occupancy-service/tests/mjpeg_server.py",
        "occupancy-service/tests/pins.py",
        "occupancy-service/tests/conftest.py",
    ],
)
def test_a_change_to_what_an_image_is_built_from_builds_the_images(path: str) -> None:
    assert builds_images([path])


@pytest.mark.parametrize(
    "path",
    [
        "occupancy-service/GLOSSARY.md",
        "occupancy-service/docs/README.md",
        "occupancy-service/tests/test_l1.py",
        "occupancy-service/compose.https.yaml",
        "occupancy-service/docs/src/x.md",
        "README.md",
    ],
)
def test_any_other_change_builds_nothing(path: str) -> None:
    assert not builds_images([path])


def test_the_images_are_built_only_when_a_change_could_change_one() -> None:
    images = job("occupancy-service").split("- id: changes", 1)[1]
    assert images.count("if: steps.changes.outputs.images == 'true'") == images.count("\n      - ")


def test_the_images_job_reads_ghcr_and_writes_nothing_there() -> None:
    images = job("occupancy-service")
    assert images.count("cache-from: type=registry,ref=ghcr.io/") == 2
    assert "cache-to" not in images
    assert "push" not in images.replace("docker/build-push-action", "")
    assert "packages: read" in images
    assert "write" not in images


def test_a_failing_image_test_fails_the_job_though_its_output_is_piped() -> None:
    """GitHub's default shell runs with no pipefail; `shell: bash` sets it."""
    images = job("occupancy-service")
    assert "| tee pytest.log" in images
    assert re.search(r"- shell: bash\n(.*\n)*?.*\| tee pytest.log", images)
