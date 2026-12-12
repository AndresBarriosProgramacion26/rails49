"""The ``archives/`` of rails49/r49 at one commit, on disk."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

R49_REMOTE = "https://github.com/rails49/r49.git"
"""Where the corpus lives."""


@dataclass(frozen=True)
class Corpus:
    commit: str
    """The full commit hash."""
    archives: Path
    """The ``archives/`` directory of that commit."""
    held_out: list[str]
    """The entries of its ``held-out.txt``: ``<archive id>/<path>``, the path in the archive."""


def fetch(remote: str, ref: str | None, cache: Path) -> Corpus:
    """Check out ``archives/`` of ``remote`` at ``ref`` (a commit, full or short;
    the tip of ``main`` when ``None``) into ``<cache>/<commit>/archives``, and
    return it. A commit already in ``cache`` is reused without the remote.
    Stops on a commit with no ``archives/held-out.txt``.

    The fetch takes commits and trees, then only the files under ``archives/``
    of the one commit. The checkout's ``.git`` is dropped. A checkout is moved
    into place only when complete."""
    cached = None if ref is None else _cached(cache, ref)
    if cached is not None:
        return _corpus(cached, cache / cached / "archives")

    cache.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=".fetch-", dir=cache))
    try:
        _git(work, "init", "-q")
        _git(work, "remote", "add", "origin", remote)
        _git(work, "fetch", "-q", "--filter=blob:none", "origin")
        try:
            commit = _git(
                work, "rev-parse", "--verify", "--quiet", f"{ref or 'origin/main'}^{{commit}}"
            )
        except subprocess.CalledProcessError:
            raise SystemExit(f"{remote} has no commit {ref or 'main'}") from None
        target = cache / commit
        if not target.exists():
            _git(work, "sparse-checkout", "set", "--no-cone", "/archives/")
            _git(work, "checkout", "-q", "--detach", commit)
            shutil.rmtree(work / ".git")
            work.rename(target)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return _corpus(commit, target / "archives")


def _corpus(commit: str, archives: Path) -> Corpus:
    listed = archives / "held-out.txt"
    if not listed.exists():
        raise SystemExit(
            f"{listed} does not exist. A corpus names its held-out images there,"
            " one <archive id>/<path> per line."
        )
    return Corpus(commit, archives, listed.read_text(encoding="utf-8").splitlines())


def _cached(cache: Path, ref: str) -> str | None:
    """The one commit in ``cache`` whose hash starts with ``ref``, if there is one."""
    if not cache.is_dir():
        return None
    commits = [
        p.name
        for p in cache.iterdir()
        if re.fullmatch(r"[0-9a-f]{40}", p.name) and p.name.startswith(ref)
    ]
    return commits[0] if len(commits) == 1 else None


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()
