"""The gate fails on a stale `uv.lock` (#1734).

Every `uv run` in `scripts/check.sh` carries `--locked`. control takes testing
as an editable path source, so a change to testing's dependencies makes
control's lock stale.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

CHECK = ROOT / "scripts/check.sh"


def test_every_uv_run_of_the_gate_is_locked() -> None:
    runs = re.findall(r"uv run[^\n]*", CHECK.read_text())
    assert runs
    assert [r for r in runs if not r.startswith("uv run --locked")] == []

