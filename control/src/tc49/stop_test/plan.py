"""What one stop test does: the plan the command line makes from its
arguments and the store's documents, which the program drives and the
summary names."""

from dataclasses import dataclass

from tc49.lib.layout import Layout
from tc49.lib.roster import Roster


@dataclass(frozen=True)
class Plan:
    """What one stop test does: drive `train` of `railroad` between the two
    `blocks` at `speed_kmh`, for `runs` runs. `sensors` maps each end of the
    two blocks to the name its sensor goes by, the id occupancy-service knows
    it by, and `scale` is the one `tc49/layout/state/settings` says."""

    railroad: str
    train: str
    roster: Roster
    blocks: tuple[str, str]
    speed_kmh: float
    runs: int
    layout: Layout
    sensors: dict[str, str]
    scale: str

    @property
    def addr(self) -> str | None:
        """The address of the train's one locomotive with an address, the
        train `layout` times a pass for: None where the roster has no such
        train, or the train has no such car or more than one."""
        made_up = self.roster.trains.get(self.train)
        addresses = made_up.locomotives if made_up is not None else ()
        return addresses[0] if len(addresses) == 1 else None
