"""`.github/workflows/ci.yml`, read rather than run."""

import re
from pathlib import Path

import pytest

WORKFLOW = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "ci.yml"
TEXT = WORKFLOW.read_text()


def job(name: str) -> str:
    """The lines of one job, from its key to the next job's."""
    found = re.search(rf"^  {name}:\n(.*?)(?=^  \w[\w-]*:\n|\Z)", TEXT, re.M | re.S)
    assert found is not None, name
    return found.group(1)


def builds_images(paths: list[str]) -> bool:
    """Whether the `changes` job's pattern matches one of these changed paths."""
    pattern = re.search(r"grep -qE '([^']+)'", job("changes"))
    assert pattern is not None
    return any(re.search(pattern.group(1), path) for path in paths)


@pytest.mark.parametrize(
    "path",
    [
        "deploy/service.Dockerfile",
        "src/occupancy_service/l1.py",
        "pyproject.toml",
        "uv.lock",
        ".python-version",
        "README.md",
        ".dockerignore",
        "compose.yaml",
        ".github/workflows/ci.yml",
        "tests/test_images.py",
        "tests/fake_l1.py",
        "tests/mjpeg_server.py",
        "tests/pins.py",
        "tests/conftest.py",
    ],
)
def test_a_change_to_what_an_image_is_built_from_builds_the_images(path: str) -> None:
    assert builds_images([path])


@pytest.mark.parametrize(
    "path",
    ["GLOSSARY.md", "docs/README.md", "tests/test_l1.py", "compose.https.yaml", "docs/src/x.md"],
)
def test_any_other_change_builds_nothing(path: str) -> None:
    assert not builds_images([path])


def test_the_images_job_runs_only_on_a_pull_request_that_changes_an_image() -> None:
    assert "if: github.event_name == 'pull_request'" in job("changes")
    assert "if: needs.changes.outputs.images == 'true'" in job("images")


def test_the_images_job_reads_ghcr_and_writes_nothing_there() -> None:
    images = job("images")
    assert images.count("cache-from: type=registry,ref=ghcr.io/") == 2
    assert "cache-to" not in images
    assert "push" not in images.replace("docker/build-push-action", "")
    assert "packages: read" in images
    assert "write" not in images


def test_a_failing_image_test_fails_the_job_though_its_output_is_piped() -> None:
    """GitHub's default shell runs with no pipefail; `shell: bash` sets it."""
    images = job("images")
    assert "| tee pytest.log" in images
    assert re.search(r"- shell: bash\n(.*\n)*?.*\| tee pytest.log", images)
