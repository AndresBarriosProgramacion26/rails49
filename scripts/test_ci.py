"""Tests of the CI workflow.

Every `uv sync` in CI carries `--locked`, so a stale `uv.lock` fails CI at its
sync step, as it fails the gate on a development machine (#1826).

The workflow's header comment gives each job's timeout (#1921).
"""

import re
from pathlib import Path

CI = Path(__file__).resolve().parents[1] / ".github/workflows/ci.yml"


def test_every_uv_sync_is_locked() -> None:
    syncs = re.findall(r"uv sync\b[^\n]*", CI.read_text())
    assert syncs
    assert [s for s in syncs if "--locked" not in s.split()] == []


def timeouts() -> dict[str, str | None]:
    """Each job's `timeout-minutes`, None for a job with none."""
    jobs = CI.read_text().split("\njobs:\n", 1)[1]
    found: dict[str, str | None] = {}
    for line in jobs.splitlines():
        if job := re.fullmatch(r"  ([\w-]+):", line):
            found[job.group(1)] = None
        elif minutes := re.fullmatch(r"    timeout-minutes: (\d+)", line):
            found[list(found)[-1]] = minutes.group(1)
    return found


def test_the_header_comment_gives_each_jobs_timeout() -> None:
    lines = CI.read_text().splitlines()
    header = " ".join(line.removeprefix("#").strip() for line in lines if line.startswith("#"))
    default = re.search(r"Each job stops after (\d+) min", header)
    assert default is not None
    named = dict(re.findall(r"`([\w-]+)` after (\d+) min", header))
    found = timeouts()
    assert set(named) <= set(found)
    assert found == {job: named.get(job, default.group(1)) for job in found}
