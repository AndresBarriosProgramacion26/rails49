"""Tests of scripts/install-hooks.sh, in a scratch repository."""

import shutil
import subprocess
from pathlib import Path

INSTALLER = Path(__file__).with_name("install-hooks.sh")


def git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=A", "-c", "user.email=a@example.org", *args],
        capture_output=True,
        text=True,
        check=False,
    )


def repo_with_hooks(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    shutil.copy(INSTALLER, repo / "scripts" / "install-hooks.sh")
    (repo / "scripts" / "gate.py").write_text(
        "from pathlib import Path\nPath(__file__).with_name('ran').write_text('yes')\n"
    )
    subprocess.run(
        ["bash", str(repo / "scripts" / "install-hooks.sh")], check=True, capture_output=True
    )
    return repo


def test_a_commit_on_main_is_refused_and_one_on_a_branch_is_not(tmp_path: Path) -> None:
    repo = repo_with_hooks(tmp_path)
    (repo / "a").write_text("a")
    git(repo, "add", "a")

    refused = git(repo, "commit", "-q", "-m", "on main")
    git(repo, "switch", "-q", "-c", "work")
    taken = git(repo, "commit", "-q", "-m", "on a branch")

    assert refused.returncode != 0
    assert "main" in refused.stderr
    assert taken.returncode == 0, taken.stderr


def test_the_pre_push_hook_runs_the_root_gate(tmp_path: Path) -> None:
    repo = repo_with_hooks(tmp_path)

    subprocess.run(
        [str(repo / ".git" / "hooks" / "pre-push")], cwd=repo, check=True, capture_output=True
    )

    assert (repo / "scripts" / "ran").read_text() == "yes"
