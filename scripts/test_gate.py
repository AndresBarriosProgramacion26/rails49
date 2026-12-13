"""Tests of scripts/gate.py.

Run from the repository root:
    uv run --no-project --with pytest pytest -p no:cacheprovider scripts
"""

import re
import subprocess
from pathlib import Path

import pytest

import gate
from gate import ALLOWED, KEPT, folders, gate_command, main, run_gates, select

ROOT = Path(__file__).resolve().parent.parent
EVERY_FOLDER = [
    "bus",
    "classifier",
    "control",
    "dccex",
    "detector",
    "installation",
    "jmri",
    "look",
    "occupancy",
    "rails49.org",
    "testing",
]


@pytest.mark.parametrize(
    ("paths", "selected"),
    [
        (
            ["look/src/look-panel.ts"],
            ["control", "dccex", "installation", "look", "occupancy"],
        ),
        (["dccex/src/dccex/translator.py"], ["dccex"]),
        (["occupancy/ui/src/main.ts"], ["occupancy"]),
        (
            ["testing/src/rails49_testing/broker.py"],
            ["bus", "control", "dccex", "occupancy", "testing"],
        ),
        (["README.md"], []),
        ([ALLOWED], EVERY_FOLDER),
        (["control/src/tc49/lib/layout.py"], ["control"]),
        (["bus/src/bus/mqtt.py"], ["bus", "control", "dccex"]),
        (
            ["detector/bin/test.sh", "classifier/README.md"],
            ["classifier", "detector", "occupancy"],
        ),
        ([], []),
        ([".github/workflows/release.yml"], ["installation"]),
        ([".github/workflows/images-dccex.yml"], ["dccex", "installation"]),
        ([".github/workflows/images-control.yml"], ["control", "installation"]),
        ([".github/workflows/images-occupancy-service.yml"], ["installation", "occupancy"]),
    ],
)
def test_a_change_selects_its_folders_and_their_dependents(
    paths: list[str], selected: list[str]
) -> None:
    assert select(paths, ROOT) == selected


def test_the_allowed_list_names_every_folder() -> None:
    assert folders(ROOT) == EVERY_FOLDER


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_a_folder_gate_is_its_agents_md_gate_line(tmp_path: Path) -> None:
    write(tmp_path / "AGENTS.md", "# x\n\nThe gate:\n\ngate: pnpm install && bin/test.sh\n")
    assert gate_command(tmp_path) == "pnpm install && bin/test.sh"


def test_a_folder_with_no_gate_line_runs_its_check_script(tmp_path: Path) -> None:
    write(tmp_path / "AGENTS.md", "# x\n")
    write(tmp_path / "scripts" / "check.sh", "#!/bin/sh\n")
    (tmp_path / "scripts" / "check.sh").chmod(0o755)
    assert gate_command(tmp_path) == "./scripts/check.sh"


def test_a_folder_with_neither_has_no_gate(tmp_path: Path) -> None:
    write(tmp_path / "AGENTS.md", "# x\n")
    assert gate_command(tmp_path) is None


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=A", "-c", "user.email=a@example.org", *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def table(root: Path, *names: str) -> None:
    """Make ROOT a git work tree whose import table lists NAMES."""
    write(root / ALLOWED, "".join(f"[{name}]\n" for name in names))
    git(root, "init", "-q", "-b", "main")


def test_the_gates_run_from_their_folders_and_a_failure_is_reported(tmp_path: Path) -> None:
    table(tmp_path, "bad", "good", "none")
    write(tmp_path / "good" / "AGENTS.md", "gate: pwd > ran\n")
    write(tmp_path / "bad" / "AGENTS.md", "gate: pwd > ran && exit 3\n")
    write(tmp_path / "none" / "AGENTS.md", "# no gate\n")

    failed = run_gates(["bad", "good", "none"], tmp_path)

    assert failed == ["bad"]
    assert (tmp_path / "good" / "ran").read_text().strip() == str((tmp_path / "good").resolve())
    assert (tmp_path / "bad" / "ran").exists()
    assert not (tmp_path / "none" / "ran").exists()


def test_a_gate_does_not_inherit_the_gate_scripts_virtual_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # `uv run scripts/gate.py` sets VIRTUAL_ENV to the script's own environment;
    # a folder gate's `uv run` would warn that it does not match `.venv`.
    monkeypatch.setenv("VIRTUAL_ENV", "/elsewhere")
    table(tmp_path, "a")
    write(tmp_path / "a" / "AGENTS.md", 'gate: echo "${VIRTUAL_ENV-unset}" > ran\n')

    assert run_gates(["a"], tmp_path) == []
    assert (tmp_path / "a" / "ran").read_text().strip() == "unset"


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A git repository on branch `work` off `main`. Folder `a` takes `c`; `b` takes nothing.
    Each folder's gate, and the root checks, add a line to `<name>.runs` beside it."""
    monkeypatch.setattr(gate, "ROOT_TESTS", f"echo ran >> {tmp_path}/root.runs")
    root = tmp_path / "repo"
    files = {
        ALLOWED: '[a]\ntakes = ["c"]\n\n[b]\n\n[c]\n',
        "scripts/gate.py": "# the gate\n",
        ".github/workflows/ci.yml": "# ci\n",
        ".github/workflows/images-a.yml": "# a\n",
        ".github/workflows/images-b.yml": "# b\n",
        "r49.toml": "# pin\n",
        "README.md": "# readme\n",
        ".gitignore": "*.log\n",
    }
    for name in "abc":
        files[f"{name}/AGENTS.md"] = f"gate: echo ran >> {tmp_path}/{name}.runs\n"
        files[f"{name}/src.txt"] = "1\n"
    for path, text in files.items():
        write(root / path, text)
    git(root, "init", "-q", "-b", "main")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "start")
    git(root, "switch", "-q", "-c", "work")
    return root


def runs(repo: Path, name: str) -> int:
    log = repo.parent / f"{name}.runs"
    return len(log.read_text().splitlines()) if log.exists() else 0


def change(repo: Path, path: str, text: str = "# changed\n") -> None:
    with (repo / path).open("a") as file:
        file.write(text)


def commit(repo: Path, path: str) -> None:
    change(repo, path)
    git(repo, "commit", "-qam", f"change {path}")


def test_a_gate_that_passed_on_the_same_files_does_not_run_again(
    repo: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    assert main(["--folder", "a"], repo) == 0
    assert main(["--folder", "a"], repo) == 0

    assert runs(repo, "a") == 1
    assert "== a: passed before, not run" in capfd.readouterr().out


@pytest.mark.parametrize(
    ("path", "runs_again"),
    [
        ("a/src.txt", True),
        ("c/src.txt", True),
        ("a/new.txt", True),
        ("a/new.log", False),
        (ALLOWED, True),
        ("scripts/gate.py", True),
        (".github/workflows/ci.yml", True),
        ("r49.toml", True),
        (".github/workflows/images-a.yml", True),
        (".github/workflows/images-b.yml", False),
        ("b/src.txt", False),
        ("README.md", False),
    ],
)
def test_a_change_to_what_the_gate_reads_runs_it_again(
    repo: Path, path: str, runs_again: bool
) -> None:
    main(["--folder", "a"], repo)
    change(repo, path)
    main(["--folder", "a"], repo)

    assert runs(repo, "a") == (2 if runs_again else 1)


def test_a_rebase_over_a_change_in_another_folder_keeps_the_pass(
    repo: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    commit(repo, "a/src.txt")
    main(["--folder", "a"], repo)
    git(repo, "switch", "-q", "main")
    commit(repo, "b/src.txt")
    git(repo, "switch", "-q", "work")
    git(repo, "rebase", "-q", "main")

    assert main(["--base", "main"], repo) == 0

    assert runs(repo, "a") == 1
    assert "== a: passed before, not run" in capfd.readouterr().out


def test_a_failed_gate_runs_again(repo: Path) -> None:
    (repo / "a" / "AGENTS.md").write_text("gate: echo ran >> ../../a.runs && exit 1\n")

    assert main(["--folder", "a"], repo) == 1
    assert main(["--folder", "a"], repo) == 1

    assert runs(repo, "a") == 2


def test_rerun_runs_the_gate_and_records_the_pass(repo: Path) -> None:
    main(["--folder", "a"], repo)
    change(repo, "a/src.txt")
    main(["--folder", "a", "--rerun"], repo)
    main(["--folder", "a", "--rerun"], repo)
    main(["--folder", "a"], repo)

    assert runs(repo, "a") == 3


def test_a_pass_by_name_counts_for_the_root_gate(repo: Path) -> None:
    commit(repo, "a/src.txt")
    main(["--folder", "a"], repo)
    main(["--base", "main"], repo)

    assert runs(repo, "a") == 1


def test_a_pass_in_the_root_gate_counts_for_a_run_by_name(repo: Path) -> None:
    commit(repo, "c/src.txt")
    main(["--base", "main"], repo)
    main(["--folder", "a"], repo)
    main(["--folder", "c"], repo)

    assert (runs(repo, "a"), runs(repo, "c")) == (1, 1)


def test_two_worktrees_with_different_files_keep_their_passes_apart(repo: Path) -> None:
    other = repo.parent / "other"
    git(repo, "worktree", "add", "-q", "-b", "other", str(other))
    change(repo, "a/src.txt", "here\n")
    change(other, "a/src.txt", "there\n")

    for root in (repo, other, repo, other):
        main(["--folder", "a"], root)

    assert runs(repo, "a") == 2


def test_the_record_keeps_the_latest_passes_of_a_folder(repo: Path) -> None:
    for i in range(KEPT + 1):
        (repo / "a" / "src.txt").write_text(f"{i}\n")
        main(["--folder", "a"], repo)
    (repo / "a" / "src.txt").write_text(f"{KEPT}\n")
    main(["--folder", "a"], repo)
    assert runs(repo, "a") == KEPT + 1

    (repo / "a" / "src.txt").write_text("0\n")
    main(["--folder", "a"], repo)
    assert runs(repo, "a") == KEPT + 2


def test_the_root_checks_run_every_time(repo: Path) -> None:
    main(["--base", "main"], repo)
    main(["--base", "main"], repo)
    main(["--root"], repo)

    assert runs(repo, "root") == 3


def test_the_root_gate_prints_the_seconds_each_gate_took(
    repo: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    commit(repo, "c/src.txt")
    main(["--base", "main"], repo)

    out = capfd.readouterr().out
    assert re.search(r"^== a: passed in \d+ s$", out, re.MULTILINE)
    assert re.search(r"^== c: passed in \d+ s$", out, re.MULTILINE)


def test_every_folder_with_a_gate_has_a_ci_job_that_runs_it() -> None:
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "uv run scripts/gate.py --select" in workflow
    for folder in folders(ROOT):
        if gate_command(ROOT / folder) is None:
            continue
        assert f"contains(fromJSON(needs.select.outputs.folders), '{folder}')" in workflow
        assert f"uv run scripts/gate.py --folder {folder}" in workflow


def test_every_ci_job_has_a_timeout() -> None:
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    jobs = re.split(r"^  ([a-z0-9-]+):\n", workflow.split("\njobs:\n")[1], flags=re.MULTILINE)
    names = jobs[1::2]
    assert "gate" in names
    for name, body in zip(names, jobs[2::2]):
        assert re.search(r"^    timeout-minutes: \d+$", body, re.MULTILINE), name


def test_the_gate_job_needs_every_other_job() -> None:
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    jobs = re.split(r"^  ([a-z0-9-]+):\n", workflow.split("\njobs:\n")[1], flags=re.MULTILINE)
    names = jobs[1::2]
    gate = jobs[2::2][names.index("gate")]
    needs = re.findall(r"^      - ([a-z0-9-]+)$", gate.split("    needs:\n")[1], re.MULTILINE)
    assert sorted(needs) == sorted(set(names) - {"gate"})


def test_ci_runs_the_root_checks_through_the_gate() -> None:
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "uv run scripts/gate.py --root" in workflow
    assert "pytest" not in workflow.split("\n  classifier:")[0]
