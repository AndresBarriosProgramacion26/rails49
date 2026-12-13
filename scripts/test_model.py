"""Tests of scripts/model.py. None reaches GitHub.

Run from the repository root:
    uv run --no-project --with pytest pytest -p no:cacheprovider scripts
"""

import hashlib
import subprocess
from datetime import date
from pathlib import Path

from model import ROOT, move_pins, pins, publish, tag_for

DAY = date(2026, 12, 14)


def test_the_first_model_of_a_day_is_named_by_its_model_and_the_date() -> None:
    tags = ["2026.12.1", "classifier-model-2026-12-14", "detector-model-2026-12-13"]
    assert tag_for("detector", DAY, tags) == "detector-model-2026-12-14"


def test_a_second_and_third_model_that_day_add_b_and_c() -> None:
    assert tag_for("detector", DAY, ["detector-model-2026-12-14"]) == ("detector-model-2026-12-14b")
    tags = ["detector-model-2026-12-14", "detector-model-2026-12-14b"]
    assert tag_for("detector", DAY, tags) == "detector-model-2026-12-14c"


OLD = "https://github.com/rails49/{repo}/releases/download/model-2026-12-13/{name}#sha256={sha}"
NEW = "https://github.com/rails49/rails49/releases/download/{tag}/{name}#sha256={sha}"
SHA = {"detector.onnx": "1" * 64, "detector.json": "2" * 64, "predictions.json": "3" * 64}


def pin(repo: str, name: str, sha: str) -> str:
    return OLD.format(repo=repo, name=name, sha=sha)


# The pins as the folders hold them, one more in another kind of file, and an example in a doc.
TREE = {
    "s/deploy/service.Dockerfile": (
        f"ARG CLASSIFIER_ONNX={pin('classifier', 'classifier.onnx', 'a' * 64)}\n"
        f"ARG CLASSIFIER_JSON={pin('classifier', 'classifier.json', 'b' * 64)}\n"
        f"ARG DETECTOR_ONNX={pin('detector', 'detector.onnx', 'c' * 64)}\n"
        f"ARG DETECTOR_JSON={pin('detector', 'detector.json', 'd' * 64)}\n"
        "\nFROM scratch\n"
    ),
    "t/models.yaml": f"detector: {pin('detector', 'detector.onnx', 'c' * 64)}\n",
    "s/README.md": f"A pin: `{pin('detector', 'detector.onnx', 'e' * 64)}`\n",
}


def tree(root: Path, changes: dict[str, str] | None = None) -> Path:
    """A git work tree holding TREE with `changes` applied."""
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    for path, text in {**TREE, **(changes or {})}.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text)
    return root


def test_moving_the_detector_pins_moves_each_of_them_and_no_classifier_pin(
    tmp_path: Path,
) -> None:
    root = tree(tmp_path)
    tag = "detector-model-2026-12-14"

    moved = move_pins(root, "detector", tag, SHA)

    new = {name: NEW.format(tag=tag, name=name, sha=sha) for name, sha in SHA.items()}
    assert sorted(moved) == [root / "s/deploy/service.Dockerfile", root / "t/models.yaml"]
    assert (root / "s/deploy/service.Dockerfile").read_text() == (
        f"ARG CLASSIFIER_ONNX={pin('classifier', 'classifier.onnx', 'a' * 64)}\n"
        f"ARG CLASSIFIER_JSON={pin('classifier', 'classifier.json', 'b' * 64)}\n"
        f"ARG DETECTOR_ONNX={new['detector.onnx']}\n"
        f"ARG DETECTOR_JSON={new['detector.json']}\n"
        "\nFROM scratch\n"
    )
    assert (root / "t/models.yaml").read_text() == f"detector: {new['detector.onnx']}\n"
    assert (root / "s/README.md").read_text() == TREE["s/README.md"]


def test_moving_the_classifier_pins_leaves_the_detector_pins(tmp_path: Path) -> None:
    root = tree(tmp_path)
    tag = "classifier-model-2026-12-14"
    sha = {"classifier.onnx": "4" * 64, "classifier.json": "5" * 64}

    move_pins(root, "classifier", tag, sha)

    lines = (root / "s/deploy/service.Dockerfile").read_text().splitlines()
    assert lines[:4] == [
        f"ARG CLASSIFIER_ONNX={NEW.format(tag=tag, name='classifier.onnx', sha='4' * 64)}",
        f"ARG CLASSIFIER_JSON={NEW.format(tag=tag, name='classifier.json', sha='5' * 64)}",
        f"ARG DETECTOR_ONNX={pin('detector', 'detector.onnx', 'c' * 64)}",
        f"ARG DETECTOR_JSON={pin('detector', 'detector.json', 'd' * 64)}",
    ]
    assert (root / "t/models.yaml").read_text() == TREE["t/models.yaml"]


def test_the_repository_holds_the_detector_and_classifier_pins() -> None:
    """The pins this tool moves are the ones occupancy-service builds with."""
    found = pins(ROOT)
    assert sorted(found) == [
        "classifier.json",
        "classifier.onnx",
        "detector.json",
        "detector.onnx",
    ]
    assert {path for paths in found.values() for path in paths} == {
        ROOT / "occupancy-service/deploy/service.Dockerfile"
    }


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], check=True, capture_output=True, text=True
    ).stdout


class Published:
    """A clone of a local `origin` whose `main` holds TREE with `changes` and that day's first
    detector tag, and a run's detector files. `run` records GitHub's commands in `github`
    and runs the others."""

    def __init__(self, tmp_path: Path, changes: dict[str, str] | None = None) -> None:
        self.origin = tmp_path / "origin.git"
        seed = tree(tmp_path / "seed", changes)
        git(seed, "checkout", "-q", "-b", "main")
        git(seed, "add", ".")
        git(seed, "-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "-qm", "seed")
        git(seed, "tag", "detector-model-2026-12-14")
        subprocess.run(["git", "clone", "-q", "--bare", str(seed), str(self.origin)], check=True)
        self.checkout = tmp_path / "checkout"
        subprocess.run(["git", "clone", "-q", str(self.origin), str(self.checkout)], check=True)
        git(self.checkout, "config", "user.name", "t")
        git(self.checkout, "config", "user.email", "t@example.org")
        (tmp_path / "run").mkdir()
        self.paths = []
        for name in ("detector.onnx", "detector.json", "predictions.json"):
            (tmp_path / "run" / name).write_text(name)
            self.paths.append(tmp_path / "run" / name)
        self.notes = tmp_path / "notes.md"
        self.notes.write_text("notes")
        self.github: list[list[str]] = []

    def run(self, command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if command[0] == "gh":
            self.github.append(command)
            return subprocess.CompletedProcess(command, 0, "", "")
        return subprocess.run(command, **kwargs)  # type: ignore[call-overload]  # noqa: PLW1510

    def publish(self) -> str:
        return publish(self.checkout, "detector", self.paths, self.notes, run=self.run, day=DAY)


def test_publishing_releases_the_files_and_opens_the_pull_request_that_moves_the_pins(
    tmp_path: Path,
) -> None:
    """GitHub's commands are recorded, not run."""
    published = Published(tmp_path)
    origin, checkout, paths, notes = (
        published.origin,
        published.checkout,
        published.paths,
        published.notes,
    )

    tag = published.publish()

    assert tag == "detector-model-2026-12-14b"
    branch = "model/detector-model-2026-12-14b"
    assert published.github == [
        [
            "gh",
            "release",
            "create",
            tag,
            "--repo",
            "rails49/rails49",
            "--title",
            tag,
            "--notes-file",
            str(notes),
            "--latest=false",
            *map(str, paths),
        ],
        [
            "gh",
            "pr",
            "create",
            "--repo",
            "rails49/rails49",
            "--base",
            "main",
            "--head",
            branch,
            "--title",
            f"detector: pins move to {tag}",
            "--body",
            f"Every pin of the detector model moves to {tag}.",
        ],
        ["gh", "pr", "merge", branch, "--repo", "rails49/rails49", "--auto", "--rebase"],
    ]
    dockerfile = git(origin, "show", f"{branch}:s/deploy/service.Dockerfile")
    for arg, name in [("DETECTOR_ONNX", "detector.onnx"), ("DETECTOR_JSON", "detector.json")]:
        sha = hashlib.sha256(name.encode()).hexdigest()
        assert f"ARG {arg}={NEW.format(tag=tag, name=name, sha=sha)}\n" in dockerfile
    assert f"ARG CLASSIFIER_ONNX={pin('classifier', 'classifier.onnx', 'a' * 64)}\n" in dockerfile
    assert git(checkout, "status", "--porcelain") == ""
    assert len(git(checkout, "worktree", "list").splitlines()) == 1


def test_with_its_pins_empty_a_model_is_released_and_no_pull_request_is_opened(
    tmp_path: Path,
) -> None:
    empty = "ARG DETECTOR_ONNX=\nARG DETECTOR_JSON=\n"
    published = Published(tmp_path, {"s/deploy/service.Dockerfile": empty, "t/models.yaml": ""})

    tag = published.publish()

    assert [command[:3] for command in published.github] == [["gh", "release", "create"]]
    assert "model/" + tag not in git(published.origin, "branch", "--list", "model/*")
    assert len(git(published.checkout, "worktree", "list").splitlines()) == 1
