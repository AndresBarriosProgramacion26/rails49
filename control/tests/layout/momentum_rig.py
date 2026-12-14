"""`Rig`: `Momentum` with a clock, a roster and no bus, for its tests
(`test_momentum_module.py`, `test_momentum_stops.py`, #1840), and the rosters
and helpers those tests share with the bus-level ones."""

from collections.abc import Callable

import pytest
from bus.clock import Clock

from tc49.layout.momentum import STEP_S, Ahead, Momentum
from tc49.lib.roster import (
    ACCELERATION_KMH_S,
    DECELERATION_KMH_S,
    FULL_POWER_PERCENT,
    LOCOMOTIVE,
    MAX_SPEED_KMH,
    Car,
    Colour,
    Coupled,
    Roster,
    Train,
)
from tc49.lib.settings import mm_per_s
from tc49.lib.speed_curve import Points
from tests.layout.test_block_speeds import TRAIN, roster


def centered_roster(train: int, deceleration: float = 15) -> Roster:
    """`express`, one locomotive `train` mm long, with this deceleration."""
    engine = Car(
        "express-80",
        "locomotive",
        train,
        addr="3",
        acceleration=10,
        deceleration=deceleration,
        max_speed=80,
        full_power=50,
    )
    return Roster("line", {TRAIN: Train((Coupled(engine),), colour=Colour.ORANGE)})


def car(
    addr: str,
    kind: str = LOCOMOTIVE,
    up: float = ACCELERATION_KMH_S,
    down: float = DECELERATION_KMH_S,
    maximum: float = MAX_SPEED_KMH,
    full_power: float = FULL_POWER_PERCENT,
) -> Car:
    """A car at `addr` with `up` and `down`, in km/h per second, its
    `maximum` speed, in km/h, and its `full_power`, a percentage of the
    maximum: the roster's defaults where not given, as for a car whose model
    states none."""
    return Car(
        "rated",
        kind,
        600,
        addr=addr,
        acceleration=up,
        deceleration=down,
        max_speed=maximum,
        full_power=full_power,
    )


def rated_roster(*cars: Car) -> Roster:
    """A roster of one train, `rated`, made up of `cars`, each coupled
    forward."""
    train = Train(tuple(Coupled(each) for each in cars), colour=Colour.ORANGE)
    return Roster("rated", {"rated": train})


def powered() -> Car:
    """A locomotive at acceleration 30 km/h per second and maximum speed
    80 km/h whose full-power speed is 25 % of it, 20 km/h."""
    return car("3", maximum=80, full_power=25)


FROM_STANDSTILL = [1.5, 4.5, 7.5, 10.5, 13.5, 16.5, 19.5, 22.5, 25.166667]
"""The first nine steps of `powered` from standstill: a half step, then 3 km/h
a step up to 20 km/h, then 30 × 20 ÷ `v` km/h per second from 22.5."""


def starts_at(first_kmh: float) -> Points:
    """A curve whose first point is at fraction 0.1 and `first_kmh`, rising
    to 250 km/h at full, in N."""
    return ((0.1, mm_per_s(first_kmh, "N")), (1.0, mm_per_s(250, "N")))


def near(expected: list[float]) -> object:
    """`expected` as a write can carry it: a fraction of full to six places,
    which is 0.00025 km/h over the 250 km/h assumed at full."""
    return pytest.approx(expected, abs=0.001)


class Rig:
    """`Momentum` with a run clock at 0, `express`'s roster, the scale N and
    `ahead` answering `self.ahead` for every train.

    `written` is each speed written, as the run-clock reading, the address
    and the speed in scale km/h. `after_write` is called after each.
    `braked` is each train whose braking for a target ended with its
    `0.0`."""

    def __init__(self, train: Roster | None = None) -> None:
        self.clock = Clock()
        self.ahead: Ahead | None = None
        self.written: list[tuple[float, str, float]] = []
        self.after_write: Callable[[], None] = lambda: None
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
        self.after_write()

    def runs(self, seconds: float) -> None:
        """The clock moved on a step at a time, `step` called at each."""
        for _step in range(round(seconds / STEP_S)):
            self.clock.advance(self.clock.now + STEP_S)
            self.momentum.step()

    def kmh(self) -> list[float]:
        return [speed for _at, _addr, speed in self.written]
