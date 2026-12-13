"""Tests of the CI workflow.

Every `uv sync` in CI carries `--locked`, so a stale `uv.lock` fails CI at its
sync step, as it fails the gate on a development machine (#1826).
"""

import re
from pathlib import Path

CI = Path(__file__).resolve().parents[1] / ".github/workflows/ci.yml"


def test_every_uv_sync_is_locked() -> None:
    syncs = re.findall(r"uv sync\b[^\n]*", CI.read_text())
    assert syncs
    assert [s for s in syncs if not s.startswith("uv sync --locked")] == []
