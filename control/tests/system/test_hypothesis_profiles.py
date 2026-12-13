"""The two stateful tests take their example count from the Hypothesis
profile pytest loads: `gate` in the gate, `daily-layout` and `daily-gestures`
in the `daily` workflow (`tests/conftest.py`, #1799).
"""

from typing import Any

import pytest
from hypothesis import settings

from tests.system.test_gestures_and_readings import GesturesAndReadings
from tests.system.test_layout_stateful import LayoutUnderTheAssembly


@pytest.mark.parametrize("machine", [LayoutUnderTheAssembly, GesturesAndReadings])
def test_the_count_comes_from_the_profile(machine: Any) -> None:
    # A field `settings()` is not given comes from the loaded profile.
    profile: Any = settings()
    assert machine.TestCase.settings.max_examples == profile.max_examples
