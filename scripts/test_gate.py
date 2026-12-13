"""Tests of scripts/gate.py.

Run from the repository root:
    uv run --no-project --with pytest pytest -p no:cacheprovider scripts
"""

from pathlib import Path

import pytest

from gate import ALLOWED, folders, gate_command, run_gates, select

ROOT = Path(__file__).resolve().parent.parent
EVERY_FOLDER = [
    "classifier",
    "control",
    "dccex",
    "detector",
    "installation",
    "jmri",
    "look",
    "occupancy",
    "occupancy-service",
    "rails49.org",
    "testing",
]


@pytest.mark.parametrize(
    ("paths", "selected"),
    [
        (
            ["look/src/look-panel.ts"],
            ["control", "dccex", "installation", "look", "occupancy", "rails49.org"],
        ),
        (["dccex/src/dccex/translator.py"], ["dccex"]),
        (
            ["testing/src/rails49_testing/broker.py"],
            ["control", "dccex", "occupancy-service", "testing"],
        ),
        (["README.md"], []),
        ([ALLOWED], EVERY_FOLDER),
        (["control/src/tc49/lib/bus.py"], ["control", "dccex"]),
        (
            ["detector/bin/test.sh", "classifier/README.md"],
            ["classifier", "detector", "occupancy-service"],
        ),
        ([], []),
        ([".github/workflows/release.yml"], ["installation"]),
        ([".github/workflows/images-dccex.yml"], ["dccex", "installation"]),
        ([".github/workflows/images-control.yml"], ["control", "dccex", "installation"]),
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


def test_the_gates_run_from_their_folders_and_a_failure_is_reported(tmp_path: Path) -> None:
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
    write(tmp_path / "a" / "CLAUDE.md", 'gate: echo "${VIRTUAL_ENV-unset}" > ran\n')

    assert run_gates(["a"], tmp_path) == []
    assert (tmp_path / "a" / "ran").read_text().strip() == "unset"


def test_every_folder_with_a_gate_has_a_ci_job_that_runs_it() -> None:
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "uv run scripts/gate.py --select" in workflow
    for folder in folders(ROOT):
        if gate_command(ROOT / folder) is None:
            continue
        assert f"contains(fromJSON(needs.select.outputs.folders), '{folder}')" in workflow
        assert f"uv run scripts/gate.py --folder {folder}" in workflow


def test_ci_runs_the_root_checks_through_the_gate() -> None:
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "uv run scripts/gate.py --root" in workflow
    assert "pytest" not in workflow.split("\n  classifier:")[0]
