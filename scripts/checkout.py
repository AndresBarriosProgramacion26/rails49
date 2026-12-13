"""What the root scripts share: the checkout's root, the table of
allowed-imports.toml, the files git lists and a file's text."""

import subprocess
import tomllib
from collections.abc import Container
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLOWED = "allowed-imports.toml"


def allowed(root: Path) -> dict[str, dict]:
    return tomllib.loads((root / ALLOWED).read_text())


def files(root: Path, skip: Container[str]) -> list[Path]:
    """Every tracked or untracked, not ignored, file but Markdown and `skip`."""
    listed = subprocess.run(
        ["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    names = (name for name in listed.split("\0") if name and name not in skip)
    return sorted(
        root / name for name in names if not name.endswith(".md") and (root / name).is_file()
    )


def text(path: Path) -> str | None:
    """The file's text, or None for a file that is not UTF-8."""
    try:
        return path.read_text()
    except UnicodeDecodeError:
        return None
