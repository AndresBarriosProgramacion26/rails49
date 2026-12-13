"""Which transits are set: the list `layout` says on `tc49/layout/state/set`
(#1425).

Apart from the crossing an `align` authorises, this keeps, per transit an
`align` named, the position it asked of every point and which are reported,
past the crossing. The transit is listed once no queued write is still to move
one of those points, each has had its gap since the last write that changed
its position, and each reported point says the position asked. A write of the
position a point was last written at starts no gap for this. The record goes
when a later `align`, one naming no transit included, asks another position of
one of its points, and a later `align` naming the transit replaces it. A
reported point saying another position takes the transit off until it says the
asked one again.

`LayoutInterface` feeds it each `align`, each point write, and, when it asks
for the list, the writes still queued, where each reported point says it lies
and the time. It publishes what `changed` returns.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Asked:
    """What an `align` naming a transit asked of its points."""

    positions: dict[str, str]  # address -> the position asked
    reported: frozenset[str]  # the addresses among them that are reported


class SetTransits:
    """The record behind `state/set`."""

    def __init__(self) -> None:
        # Per transit an `align` named, what it asked; per address, the
        # position last written and when the gap after the last write that
        # changed it ends; and the list as it was last returned.
        self._asked: dict[str, Asked] = {}
        self._point_wanted: dict[str, str] = {}
        self._changed_at: dict[str, float] = {}
        self._said: list[str] = []

    def align(
        self, transit: str | None, thrown: dict[str, str], reported: frozenset[str]
    ) -> None:
        """An `align` asking `thrown` of its points, `reported` among them.

        It takes off the record of each transit one of whose points it asks
        another position of, then, where it names a transit, keeps the
        position it asks of each of its points and which are reported,
        replacing any record of that transit."""
        self._asked = {
            kept: asked
            for kept, asked in self._asked.items()
            if all(
                thrown.get(addr, position) == position
                for addr, position in asked.positions.items()
            )
        }
        if transit is not None:
            self._asked[transit] = Asked(thrown, reported)

    def written(self, addr: str, position: str, gap_ends: float) -> None:
        """A point written, its gap ending at `gap_ends`. A write of the
        position last written starts no gap."""
        if self._point_wanted.get(addr) != position:
            self._changed_at[addr] = gap_ends
        self._point_wanted[addr] = position

    def changed(
        self,
        queued: Iterable[tuple[str, str]],
        lies: Mapping[str, str],
        now: float,
    ) -> list[str] | None:
        """The transits set, sorted, where the list differs from the one last
        returned, else None. The first list compared against is empty.

        A point is still to move while a write `queued` for it changes the
        position written before it; a queued write of the same position moves
        nothing, so it holds no transit back. Each point must then have had
        its gap since the last write that changed it, and a reported point
        must say the position asked on `lies`."""
        wanted = dict(self._point_wanted)
        moving: set[str] = set()
        for addr, position in queued:
            if wanted.get(addr) != position:
                moving.add(addr)
            wanted[addr] = position
        listed = sorted(
            transit
            for transit, asked in self._asked.items()
            if all(
                addr not in moving and self._changed_at.get(addr, now) <= now
                for addr in asked.positions
            )
            and all(lies.get(addr) == asked.positions[addr] for addr in asked.reported)
        )
        if listed == self._said:
            return None
        self._said = listed
        return listed
