"""The root `.github/workflows/ci.yml`, its `occupancy` jobs read rather than run."""

import re
import tomllib
from pathlib import Path

import pytest
from pins import DOCKERFILE, PAGE_DOCKERFILE

ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
ALLOWED = ROOT / "allowed-imports.toml"
TEXT = WORKFLOW.read_text()


def job(name: str) -> str:
    """The lines of one job, from its key to the next job's."""
    found = re.search(rf"^  {name}:\n(.*?)(?=^  \w[\w-]*:\n|\Z)", TEXT, re.M | re.S)
    assert found is not None, name
    return found.group(1)


def builds_images(paths: list[str]) -> bool:
    """Whether `select`'s pattern of image paths matches one of these changed paths."""
    pattern = re.search(r"grep -qE '([^']+)'", job("select"))
    assert pattern is not None
    return any(re.search(pattern.group(1), path) for path in paths)


@pytest.mark.parametrize(
    "path",
    [
        "occupancy/deploy/service.Dockerfile",
        "occupancy/deploy/page.Dockerfile",
        "occupancy/deploy/nginx.conf",
        "occupancy/deploy/fetch-model.sh",
        "occupancy/deploy/check.r49/manifest.json",
        "occupancy/deploy/compose.yaml",
        "occupancy/.dockerignore",
        "occupancy/service/src/occupancy_service/l1.py",
        "occupancy/service/pyproject.toml",
        "occupancy/service/uv.lock",
        "occupancy/service/.python-version",
        "occupancy/service/README.md",
        "occupancy/ui/src/main.ts",
        "occupancy/package.json",
        "occupancy/pnpm-lock.yaml",
        "occupancy/pnpm-workspace.yaml",
        "occupancy/tsconfig.json",
        "occupancy/tsconfig.base.json",
        ".github/workflows/ci.yml",
        "classifier/src/classifier/model.py",
        "detector/lib/detector-py/pyproject.toml",
        "look/src/chrome.ts",
        "look/package.json",
        "occupancy/service/tests/test_images.py",
        "occupancy/service/tests/fake_l1.py",
        "occupancy/service/tests/mjpeg_server.py",
        "occupancy/service/tests/pins.py",
        "occupancy/service/tests/conftest.py",
    ],
)
def test_a_change_to_what_an_image_is_built_from_builds_the_images(path: str) -> None:
    assert builds_images([path])


@pytest.mark.parametrize(
    "path",
    [
        "occupancy/GLOSSARY.md",
        "occupancy/SPEC.md",
        "occupancy/docs/SYSTEM.md",
        "occupancy/bin/propose-cars.py",
        "occupancy/service/LIVE.md",
        "occupancy/service/tests/test_l1.py",
        "occupancy/deploy/compose.https.yaml",
        "README.md",
        "control/src/look.py",
        "testing/README.md",
    ],
)
def test_any_other_change_builds_nothing(path: str) -> None:
    assert not builds_images([path])


def test_the_image_paths_name_the_folders_of_the_import_table_an_image_is_built_from() -> None:
    table = tomllib.loads(ALLOWED.read_text())
    entry = table["occupancy"]
    declared = {*entry.get("takes", []), *entry.get("image_from", [])}
    contexts = set(re.findall(r"^ {12}([\w.-]+)=\1$", job("occupancy-service-images"), re.M))
    in_paths = {
        folder for folder in table if folder != "occupancy" and builds_images([f"{folder}/x"])
    }
    assert set(entry.get("image_from", [])) <= contexts <= declared
    assert in_paths == contexts


def test_the_images_are_built_only_when_a_change_could_change_one() -> None:
    assert "images: ${{ steps.images.outputs.images }}" in job("select")
    assert "    if: needs.select.outputs.images == 'true'\n" in job("occupancy-service-images")


def test_the_images_job_runs_whichever_folders_are_gated() -> None:
    images = job("occupancy-service-images")
    assert "folders" not in images
    assert "    needs: select\n" in images


def test_the_gate_waits_for_the_images_job() -> None:
    needs = job("gate").split("    needs:\n", 1)[1].split("\n    if:", 1)[0]
    assert "      - occupancy-service-images" in needs.splitlines()


def test_the_gate_job_of_occupancy_builds_no_image() -> None:
    gate = job("occupancy")
    assert "uv run scripts/gate.py --folder occupancy" in gate
    assert "docker" not in gate
    assert "test_images" not in gate


def test_the_images_job_builds_both_images_and_runs_their_tests() -> None:
    images = job("occupancy-service-images")
    assert "context: occupancy\n" in images
    assert "file: occupancy/deploy/service.Dockerfile" in images
    assert "file: occupancy/deploy/page.Dockerfile" in images
    assert "working-directory: occupancy/service\n" in images
    assert "tests/test_images.py" in images


def test_the_images_job_reads_ghcr_and_writes_nothing_there() -> None:
    images = job("occupancy-service-images")
    assert images.count("cache-from: type=registry,ref=ghcr.io/") == 2
    assert "cache-to" not in images
    assert "push" not in images.replace("docker/build-push-action", "")
    assert "packages: read" in images
    assert "write" not in images


@pytest.mark.parametrize("dockerfile", [DOCKERFILE, PAGE_DOCKERFILE], ids=["service", "page"])
def test_each_base_of_an_image_is_pinned_by_digest_with_its_tag(dockerfile: Path) -> None:
    """The cache the release workflow writes serves the images job's build only while both
    build on the same bases (#1921)."""
    text = dockerfile.read_text()
    stages = set(re.findall(r"^FROM \S+ AS (\S+)$", text, re.M))
    bases = [base for base in re.findall(r"^FROM (\S+)", text, re.M) if base not in stages]
    images = [base for base in bases if base != "scratch"]
    assert images
    pinned = re.compile(r"[^@\s]+:[^@\s]+@sha256:[0-9a-f]{64}")
    assert [image for image in images if not pinned.fullmatch(image)] == []


def test_a_failing_image_test_fails_the_job_though_its_output_is_piped() -> None:
    """GitHub's default shell runs with no pipefail; `shell: bash` sets it."""
    images = job("occupancy-service-images")
    assert "| tee pytest.log" in images
    assert re.search(r"- shell: bash\n(.*\n)*?.*\| tee pytest.log", images)


def test_one_job_gates_the_ui_and_the_service() -> None:
    assert not re.search(r"^  occupancy-service:\n", TEXT, re.M)
    gate = job("occupancy")
    assert "package_json_file: occupancy/package.json" in gate
    assert "ffmpeg mosquitto" in gate
