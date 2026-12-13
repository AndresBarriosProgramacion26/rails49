# /// script
# requires-python = ">=3.12"
# ///
"""Publish a detector or classifier model as a release of the one repository.

Usage, from anywhere in a clean checkout whose `origin` is the one repository:
    python3 scripts/model.py publish <detector|classifier> --notes-file notes.md <file>...

The files are the model's, under their model tag names (MODEL_FILES). The tag
is `<model>-model-YYYY-MM-DD`, dated today (UTC), with `b`, `c`... when that
day's tag exists. The command moves every pin of the model to the new tag, in
a work tree of `origin/main` apart from this checkout; creates the release with
the files, never marked as GitHub's latest; pushes the branch
`model/<tag>`; opens its pull request and sets it to merge when the gate is
green. An empty pin is not a pin: with none set, no pull request is opened.

A pin is a file's download URL in its model tag with `#sha256=` and the file's
sha256. A pin is found by its file name, in every tracked file except Markdown
and this tool's tests.
"""

import argparse
import hashlib
import re
import string
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPOSITORY = "rails49/rails49"
MODEL_FILES = {
    "detector": ("detector.onnx", "detector.json", "predictions.json"),
    "classifier": ("classifier.onnx", "classifier.json", "scored-positions.json"),
}
SKIP = {"scripts/test_model.py"}

Run = Callable[..., subprocess.CompletedProcess[str]]


def tag_for(model: str, day: date, tags: Iterable[str]) -> str:
    """The model tag of `model` published on `day`, given the `tags` that exist."""
    base = f"{model}-model-{day.isoformat()}"
    taken = set(tags)
    for suffix in ["", *string.ascii_lowercase[1:]]:
        if base + suffix not in taken:
            return base + suffix
    raise SystemExit(f"{base}: every letter is taken")


def pin_pattern(names: Iterable[str]) -> re.Pattern[str]:
    """A pin of any of the files `names`, in any repository and model tag."""
    alternatives = "|".join(re.escape(name) for name in names)
    return re.compile(
        rf"https://github\.com/[\w.-]+/[\w.-]+/releases/download/[^/\s]+/({alternatives})"
        r"#sha256=[0-9a-f]{64}"
    )


def files(root: Path) -> list[Path]:
    """Every tracked or untracked, not ignored, file but Markdown and SKIP."""
    listed = subprocess.run(
        ["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    names = (name for name in listed.split("\0") if name and name not in SKIP)
    return sorted(
        root / name for name in names if not name.endswith(".md") and (root / name).is_file()
    )


def _text(path: Path) -> str | None:
    try:
        return path.read_text()
    except UnicodeDecodeError:
        return None


def pins(root: Path) -> dict[str, list[Path]]:
    """The files that pin each model file, by the model file's name."""
    pattern = pin_pattern(name for names in MODEL_FILES.values() for name in names)
    found: dict[str, list[Path]] = {}
    for path in files(root):
        for name in sorted({m.group(1) for m in pattern.finditer(_text(path) or "")}):
            found.setdefault(name, []).append(path)
    return found


def move_pins(root: Path, model: str, tag: str, sha256: dict[str, str]) -> list[Path]:
    """Point every pin of `model` at `tag` of REPOSITORY with the file's `sha256`,
    by file name. Return the files changed."""
    pattern = pin_pattern(MODEL_FILES[model])

    def moved(match: re.Match[str]) -> str:
        name = match.group(1)
        return (
            f"https://github.com/{REPOSITORY}/releases/download/{tag}/{name}#sha256={sha256[name]}"
        )

    changed = []
    for path in files(root):
        text = _text(path)
        if text is None:
            continue
        new = pattern.sub(moved, text)
        if new != text:
            path.write_text(new)
            changed.append(path)
    return changed


def publish(
    root: Path,
    model: str,
    paths: list[Path],
    notes: Path,
    run: Run = subprocess.run,
    day: date | None = None,
) -> str:
    """Release `paths` as the next model tag of `model`, open the pull request that moves the
    model's pins to it and set it to merge when the gate is green. Return the tag."""
    if sorted(path.name for path in paths) != sorted(MODEL_FILES[model]):
        raise SystemExit(f"a {model} model tag holds {', '.join(MODEL_FILES[model])}")

    def git(where: Path, *args: str) -> str:
        return run(
            ["git", "-C", str(where), *args], check=True, capture_output=True, text=True
        ).stdout

    refs = git(root, "ls-remote", "--tags", "--refs", "origin").split()
    tags = [ref.removeprefix("refs/tags/") for ref in refs if ref.startswith("refs/tags/")]
    tag = tag_for(model, day or datetime.now(UTC).date(), tags)
    sha256 = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    branch = f"model/{tag}"
    git(root, "fetch", "-q", "origin", "main")
    with tempfile.TemporaryDirectory() as temporary:
        work = Path(temporary) / "work"
        git(root, "worktree", "add", "-q", "--detach", str(work), "origin/main")
        try:
            moved = move_pins(work, model, tag, sha256)
            gh = ["--repo", REPOSITORY]
            run(
                [
                    "gh",
                    "release",
                    "create",
                    tag,
                    *gh,
                    "--title",
                    tag,
                    "--notes-file",
                    str(notes),
                    "--latest=false",
                    *map(str, paths),
                ],
                check=True,
            )
            if not moved:
                print(f"origin/main sets no pin of the {model} model: no pull request")
                return tag
            git(work, "commit", "-qam", f"{model}: pins move to {tag}")
            git(work, "push", "-q", "origin", f"HEAD:refs/heads/{branch}")
            run(
                [
                    "gh",
                    "pr",
                    "create",
                    *gh,
                    "--base",
                    "main",
                    "--head",
                    branch,
                    "--title",
                    f"{model}: pins move to {tag}",
                    "--body",
                    f"Every pin of the {model} model moves to {tag}.",
                ],
                check=True,
            )
            run(["gh", "pr", "merge", branch, *gh, "--auto", "--rebase"], check=True)
        finally:
            git(work, "reset", "-q", "--hard")
            git(root, "worktree", "remove", str(work))
    return tag


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("publish")
    command.add_argument("model", choices=sorted(MODEL_FILES))
    command.add_argument("--notes-file", type=Path, required=True)
    command.add_argument("files", type=Path, nargs="+")
    args = parser.parse_args()
    print(publish(ROOT, args.model, args.files, args.notes_file))
    return 0


if __name__ == "__main__":
    sys.exit(main())
