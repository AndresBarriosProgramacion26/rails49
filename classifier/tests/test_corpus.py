"""A local git repository stands in for rails49/r49: two commits, each with a
file under ``archives/`` and one outside it."""

import subprocess
from pathlib import Path

import pytest

from classifier.corpus import fetch


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()


def commit(repo: Path, archive: str, held_out: bool = True) -> str:
    (repo / "archives" / "example").mkdir(parents=True, exist_ok=True)
    (repo / "archives" / "example" / archive).write_text(archive)
    if held_out:
        (repo / "archives" / "held-out.txt").write_text(f"a/{archive}.jpg\n")
    (repo / "conformance").mkdir(exist_ok=True)
    (repo / "conformance" / f"{archive}.txt").write_text("not a corpus file")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "-q", "-m", archive)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def r49(tmp_path: Path) -> tuple[str, str, str]:
    """The remote's URL and its two commits, first and second."""
    repo = tmp_path / "r49"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    first = commit(repo, "west.r49")
    second = commit(repo, "east.r49")
    return repo.as_uri(), first, second


def listing(path: Path) -> list[str]:
    return sorted(p.relative_to(path).as_posix() for p in path.rglob("*"))


def test_fetch_checks_out_only_archives_at_the_tip_of_main_by_default(tmp_path: Path, r49):
    remote, _, second = r49
    cache = tmp_path / "cache"

    corpus = fetch(remote, None, cache)

    assert corpus.commit == second
    assert corpus.archives == cache / second / "archives"
    assert listing(cache / second) == [
        "archives",
        "archives/example",
        "archives/example/east.r49",
        "archives/example/west.r49",
        "archives/held-out.txt",
    ]


def test_fetch_checks_out_a_commit_named_by_its_short_hash(tmp_path: Path, r49):
    remote, first, _ = r49

    corpus = fetch(remote, first[:7], tmp_path / "cache")

    assert corpus.commit == first
    assert listing(corpus.archives) == ["example", "example/west.r49", "held-out.txt"]
    assert corpus.held_out == ["a/west.r49.jpg"]


def test_fetch_reuses_a_commit_it_already_holds_without_the_remote(tmp_path: Path, r49):
    remote, first, _ = r49
    cache = tmp_path / "cache"
    fetch(remote, first, cache)

    corpus = fetch((tmp_path / "nonexistent").as_uri(), first[:7], cache)

    assert corpus.commit == first


def test_fetch_stops_on_a_commit_the_remote_does_not_have(tmp_path: Path, r49):
    remote, _, _ = r49

    with pytest.raises(SystemExit, match="has no commit 0123456"):
        fetch(remote, "0123456", tmp_path / "cache")


def test_fetch_stops_on_a_commit_with_no_held_out_list(tmp_path: Path):
    repo = tmp_path / "r49"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    first = commit(repo, "west.r49", held_out=False)

    with pytest.raises(SystemExit, match=f"{first}/archives/held-out.txt does not exist"):
        fetch(repo.as_uri(), None, tmp_path / "cache")
