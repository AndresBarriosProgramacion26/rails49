"""`Rig`: `Momentum` with a clock, a roster and no bus, for its tests
(`test_momentum_module.py`, `test_momentum_stops.py`, #1840)."""

from bus.clock import Clock

from tc49.layout.momentum import STEP_S, Ahead, Momentum
from tc49.lib.roster import Roster
from tests.layout.test_block_speeds import roster


class Rig:
    """`Momentum` with a run clock at 0, `express`'s roster, the scale N and
    `ahead` answering `self.ahead` for every train.

    `written` is each speed written, as the run-clock reading, the address
    and the speed in scale km/h. `braked` is each train whose braking for a
    target ended with its `0.0`."""

    def __init__(self, train: Roster | None = None) -> None:
        self.clock = Clock()
        self.ahead: Ahead | None = None
        self.written: list[tuple[float, str, float]] = []
        self.braked: list[str] = []
        self.roster = train or roster()
        self.momentum = Momentum(
            self.clock,
            lambda: self.roster,
            lambda: "N",
            self._write,
            lambda _train: self.ahead,
            self.braked.append,
        )

    def _write(self, addr: str, speed: float) -> None:
        self.written.append((self.clock.now, addr, round(speed * 250, 6)))

    def runs(self, seconds: float) -> None:
        """The clock moved on a step at a time, `step` called at each."""
        for _step in range(round(seconds / STEP_S)):
            self.clock.now = round(self.clock.now + STEP_S, 6)
            self.momentum.step()

    def kmh(self) -> list[float]:
        return [speed for _at, _addr, speed in self.written]
