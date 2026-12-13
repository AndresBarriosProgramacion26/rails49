"""The scale ratios the browser knows, against `SCALE_RATIOS` in
`tc49.lib.settings`.

The page turns a speed curve's top speed in mm/s into scale km/h at the
installation's scale (#1480), so `ui/src/model/curve.ts` carries its own copy
of the ratios. The copy is read out of the TypeScript and compared, as
`test_state_names.py` does for the state names.
"""

import re
from pathlib import Path

from tc49.lib.settings import SCALE_RATIOS
from tests.harness import ROOT

CURVE_TS = Path("ui/src/model/curve.ts")

DECLARATION = re.compile(
    r"export const SCALE_DENOMINATORS: Record<Scale, number> = \{(.*?)\};", re.DOTALL
)

ENTRY = re.compile(r'"?([A-Za-z0-9]+)"?: ([0-9.]+),')


def declared() -> dict[str, float]:
    """The scales and ratios `ui/src/model/curve.ts` declares."""
    source = (ROOT / CURVE_TS).read_text()
    found = DECLARATION.search(source)
    assert found is not None, f"no SCALE_DENOMINATORS declaration in {CURVE_TS}"
    return {scale: float(n) for scale, n in ENTRY.findall(found.group(1))}


def test_the_browsers_scale_ratios_are_the_settings_ones() -> None:
    """Every scale and the `n` of its ratio 1:n, the same on both sides."""
    assert (
        declared() == SCALE_RATIOS
    ), f"{CURVE_TS} and tc49.lib.settings disagree about the scale ratios"
