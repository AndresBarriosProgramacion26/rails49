"""Test the comment-only guard in a scratch Git repository."""

import subprocess
import sys
from pathlib import Path

from comments_only import code_tree

SCRIPT = Path(__file__).with_name("comments_only.py").resolve()


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            *args,
        ],
        check=True,
        capture_output=True,
    )


def check(repo: Path, *paths: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *paths], cwd=repo, capture_output=True, text=True, check=False
    )


def test_docstrings_and_line_comments_can_change(tmp_path):
    git(tmp_path, "init", "-b", "main")
    sample = tmp_path / "sample.py"
    sample.write_text(
        '"""Old module docs."""\nasync def value():\n    """Old docs."""\n    return 7\n'
    )
    git(tmp_path, "add", "sample.py")
    git(tmp_path, "commit", "-m", "Baseline")
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(tmp_path, "switch", "-c", "change")
    sample.write_text('# Intro\n"""New module docs."""\nasync def value():\n    return 7\n')
    assert check(tmp_path, "sample.py").returncode == 0

    sample.write_text("async def value():\n    return 8\n")
    changed = check(tmp_path, "sample.py")
    assert changed.returncode == 1
    assert "sample.py: Python syntax tree differs" in changed.stderr


def test_added_and_deleted_files_are_named(tmp_path):
    git(tmp_path, "init", "-b", "main")
    existing = tmp_path / "removed.py"
    existing.write_text("answer = 7\n")
    git(tmp_path, "add", "removed.py")
    git(tmp_path, "commit", "-m", "Baseline")
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    existing.unlink()
    (tmp_path / "added.py").write_text("# Only a comment\n")
    result = check(tmp_path, "added.py", "removed.py")
    assert result.returncode == 1
    assert "added.py: file was not present at the merge base" in result.stderr
    assert "removed.py: working file missing" in result.stderr


def test_non_docstring_and_type_comments_are_not_discarded():
    assert code_tree(b"# Leading line\nanswer = 7 # type: ignore[a]\n") == code_tree(
        b"answer = 7 # type: ignore[a]\n"
    )
    assert code_tree(b"answer = 7 # type: ignore[a]\n") != code_tree(
        b"answer = 7 # type: ignore[b]\n"
    )
    assert code_tree(b'if flag:\n    "keep this literal"\n') != code_tree(
        b'if flag:\n    "different literal"\n'
    )
