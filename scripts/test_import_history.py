"""Tests of scripts/import_history.py.

Run from the repository root:
    uv run --no-project --with pytest pytest -p no:cacheprovider scripts
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from import_history import rewrite_message

TOOL = Path(__file__).with_name("import_history.py")


def git(repo: Path, *args: str, env: dict[str, str] | None = None) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, **(env or {})},
    ).stdout.strip()


def commit(repo: Path, path: str, text: str, message: str, when: str) -> None:
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / path).write_text(text)
    git(repo, "add", path)
    git(
        repo,
        "commit",
        "-q",
        "-m",
        message,
        env={
            "GIT_AUTHOR_NAME": "Ada Author",
            "GIT_AUTHOR_EMAIL": "ada@example.org",
            "GIT_AUTHOR_DATE": when,
            "GIT_COMMITTER_NAME": "Cy Committer",
            "GIT_COMMITTER_EMAIL": "cy@example.org",
            "GIT_COMMITTER_DATE": when,
        },
    )


def new_repo(path: Path) -> Path:
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.name", "Test")
    git(path, "config", "user.email", "test@example.org")
    return path


def run_tool(target: Path, source: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOL), str(source), "--note", "Refs #1."],
        cwd=target,
        capture_output=True,
        text=True,
    )


@pytest.fixture
def target(tmp_path: Path) -> Path:
    repo = new_repo(tmp_path / "one")
    commit(
        repo,
        "control/README.md",
        "control\n",
        "control moves (#1)",
        "2026-01-01T00:00:00+00:00",
    )
    return repo


@pytest.fixture
def source(tmp_path: Path) -> Path:
    """A repository whose `main` holds a tag and a merge of a branch built on it."""
    repo = new_repo(tmp_path / "look")
    commit(repo, "a.txt", "one\n", "Start (#1)", "2025-03-01T10:00:00-07:00")
    git(repo, "tag", "v0.1.0")
    git(repo, "switch", "-q", "-c", "side")
    commit(
        repo,
        "a.txt",
        "one\ntwo\n",
        "Add two\n\nCloses #2.",
        "2025-03-02T10:00:00-07:00",
    )
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "-q", "--no-ff", "-m", "Merge pull request #3", "side")
    commit(
        repo,
        "b/c.txt",
        "c\n",
        "Add c after rails49/control#9",
        "2025-03-03T10:00:00-07:00",
    )
    return repo


def test_import_appends_the_history_in_a_folder(target: Path, source: Path) -> None:
    before = git(target, "rev-parse", "HEAD")

    result = run_tool(target, source)

    assert result.returncode == 0, result.stderr
    assert git(target, "rev-parse", "HEAD:look") == git(
        source, "rev-parse", "main^{tree}"
    )
    assert git(target, "rev-parse", "HEAD:control") == git(
        target, "rev-parse", f"{before}:control"
    )
    people = "%an|%ae|%aI|%cn|%ce|%cI"
    imported = git(target, "log", "--reverse", f"--format={people}", f"{before}..HEAD^")
    assert imported == git(
        source, "log", "--reverse", "--topo-order", f"--format={people}", "main"
    )
    messages = git(target, "log", "--reverse", "--format=%B%x00", f"{before}..HEAD^")
    assert [m.strip() for m in messages.split("\0")][:-1] == [
        "Start (rails49/look#1)",
        "Add two\n\nCloses rails49/look#2.",
        "Merge pull request rails49/look#3",
        "Add c after rails49/control#9",
    ]
    assert git(target, "rev-list", "--count", f"{before}..HEAD^") == git(
        source, "rev-list", "--count", "main"
    )
    assert git(target, "rev-list", "--merges", "HEAD") == ""
    assert git(target, "tag") == ""
    assert git(target, "for-each-ref", "--format=%(refname)") == "refs/heads/main"
    assert git(target, "status", "--porcelain") == ""


def test_blame_names_the_commit_that_added_the_line(target: Path, source: Path) -> None:
    assert run_tool(target, source).returncode == 0
    blamed = git(target, "blame", "--porcelain", "-L2,2", "HEAD", "--", "look/a.txt")
    sha = blamed.split()[0]
    assert (
        git(target, "log", "-1", "--format=%s|%an|%aI", sha)
        == "Add two|Ada Author|2025-03-02T10:00:00-07:00"
    )


def test_the_source_commit_is_named_in_imports(target: Path, source: Path) -> None:
    assert run_tool(target, source).returncode == 0
    head = git(source, "rev-parse", "main")
    assert f"| look | rails49/look | {head} |" in (target / "IMPORTS.md").read_text()
    assert (
        git(target, "log", "-1", "--format=%B")
        == "Import rails49/look into look/\n\nRefs #1."
    )
    assert git(target, "diff", "--name-only", "HEAD^", "HEAD") == "IMPORTS.md"


def test_a_history_that_branches_is_refused(target: Path, source: Path) -> None:
    git(source, "switch", "-q", "-c", "other", "main~1")
    commit(source, "d.txt", "d\n", "Add d", "2025-03-04T10:00:00-07:00")
    git(source, "switch", "-q", "main")
    git(source, "merge", "-q", "--no-ff", "-m", "Merge other", "other")
    head = git(target, "rev-parse", "HEAD")

    result = run_tool(target, source)

    assert result.returncode != 0
    assert "brings commits that are not before it" in result.stderr
    assert git(target, "rev-parse", "HEAD") == head
    assert git(target, "for-each-ref", "--format=%(refname)") == "refs/heads/main"


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Fix the toast (#12)\n", "Fix the toast (rails49/look#12)\n"),
        ("Closes #3, #45.\n", "Closes rails49/look#3, rails49/look#45.\n"),
        ("#7 at the start\n", "rails49/look#7 at the start\n"),
        (
            "Merge pull request #1 from someone/branch\n",
            "Merge pull request rails49/look#1 from someone/branch\n",
        ),
        ("Bump after rails49/control#1688\n", "Bump after rails49/control#1688\n"),
        ("See control#5 and look#6\n", "See control#5 and look#6\n"),
        (
            "Link https://github.com/rails49/look/issues/4#issuecomment-9\n",
            "Link https://github.com/rails49/look/issues/4#issuecomment-9\n",
        ),
        (
            "Entity &#39; and anchor README.md#2 stay\n",
            "Entity &#39; and anchor README.md#2 stay\n",
        ),
        ("## Heading\n\nNo number # 5 here\n", "## Heading\n\nNo number # 5 here\n"),
    ],
)
def test_bare_issue_numbers_name_the_repository(message: str, expected: str) -> None:
    assert rewrite_message(message.encode(), "look") == expected.encode()


ROOT = TOOL.parents[1]


def imported_rows() -> list[tuple[str, str, str]]:
    """The (folder, repository, commit) rows of this repository's IMPORTS.md."""
    imports = ROOT / "IMPORTS.md"
    if not imports.exists():
        return []
    rows = [
        line.strip("| \n").split(" | ") for line in imports.read_text().splitlines()
    ]
    return [
        (row[0], row[1], row[2]) for row in rows if len(row) == 3 and len(row[2]) == 40
    ]


def sources() -> Path:
    """Where the source clones are: $IMPORT_SOURCES, else beside this repository's main checkout."""
    if "IMPORT_SOURCES" in os.environ:
        return Path(os.environ["IMPORT_SOURCES"])
    common = git(ROOT, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return Path(common).parent.parent


@pytest.mark.parametrize(("folder", "repository", "head"), imported_rows())
def test_each_folder_matches_its_source(
    folder: str, repository: str, head: str
) -> None:
    clone = sources() / folder
    if not (clone / ".git").exists():
        pytest.skip(
            f"no clone of {repository} at {clone}; set IMPORT_SOURCES to the folder of the clones"
        )
    row = f"| {folder} | {repository} | {head} |"
    recorded = git(
        ROOT, "log", "--reverse", "--format=%H", f"-S{row}", "HEAD", "--", "IMPORTS.md"
    ).split()[0]
    first = git(
        ROOT, "log", "--reverse", "--format=%H", recorded, "--", folder
    ).split()[0]
    assert git(ROOT, "rev-parse", f"{recorded}:{folder}") == git(
        clone, "rev-parse", f"{head}^{{tree}}"
    )
    assert git(ROOT, "rev-list", "--count", f"{first}^..{recorded}^") == git(
        clone, "rev-list", "--count", head
    )
