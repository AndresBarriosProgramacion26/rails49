"""A local bare repository that stands in for r49 on GitHub, with two archives of version 5."""

import json
import os
import subprocess
from pathlib import Path

from fake_l1 import write_archive

# A commit needs a name and an address, and a test must not read the person's git settings.
GIT_ENV = {
    "GIT_AUTHOR_NAME": "test",
    "GIT_AUTHOR_EMAIL": "test@example.org",
    "GIT_COMMITTER_NAME": "test",
    "GIT_COMMITTER_EMAIL": "test@example.org",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}

YARD = "alice/yard.r49"
SHED = "bob/shed.r49"


def git(*args: str, cwd: Path | None = None) -> str:
    done = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=os.environ | GIT_ENV,
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


def bare_r49(tmp_path: Path) -> tuple[Path, str]:
    """A bare repository holding ``archives/`` with two archives, ``bob/shed.r49`` written before
    ``alice/yard.r49``, and the commit it is at."""
    work = tmp_path / "r49-work"
    archives = work / "archives"
    archives.mkdir(parents=True)
    for path, id, name in ((SHED, "shed-1", "Bob's Shed"), (YARD, "yard-1", "Alice's Yard")):
        (archives / path).parent.mkdir(exist_ok=True)
        folder = write_archive(archives / path, None, id=id)
        manifest = json.loads((folder / "manifest.json").read_text())
        manifest["layout"]["name"] = name
        (folder / "manifest.json").write_text(json.dumps(manifest))
        (folder / "first.png").write_bytes(f"{id} reference".encode())
        (folder / "images").mkdir()
        (folder / "images" / "photo.jpg").write_bytes(f"{id} photo".encode())
        (folder / "images" / "photo.jpg.json").write_text('{"labeled_complete": true}')
    (work / "README.md").write_text("r49\n")
    git("init", "-q", "-b", "main", str(work))
    git("add", ".", cwd=work)
    git("commit", "-q", "-m", "corpus", cwd=work)
    bare = tmp_path / "r49.git"
    git("clone", "-q", "--bare", str(work), str(bare))
    return bare, git("rev-parse", "HEAD", cwd=work)
