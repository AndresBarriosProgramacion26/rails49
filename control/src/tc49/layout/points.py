"""The points `layout` writes and checks: the point gap (#1127), which
transits are set (#1425), the crossing an `align` authorises (#305) and where
each reported point says it lies (ADR-0097).

Every point an `align` asks is queued in order and written one gap after the
last point written. Per transit an `align` named, the one record kept is the
position it asked of every point and which are reported. That record answers
two questions.

Whether the transit is set: it is listed once no queued write is still to move
one of its points, each has had its gap since the last write that changed its
position, and each reported point says the position asked. A write of the
position a point was last written at starts no gap for this. A later `align`,
one naming no transit included, that asks another position of one of its
points takes it off the list for good, and a later `align` naming the transit
replaces the record. A reported point saying another position takes the
transit off until it says the asked one again.

Whether an `align` has authorised a move over the transit: it has from the
`align` until the move that spends it, whatever a later `align` does to the
list.

`LayoutInterface` hands each call the time and the gap and publishes what it
returns. Nothing here reads a clock or the bus.
"""

from collections import deque
from dataclasses import dataclass


@dataclass
class _Asked:
    """What an `align` naming a transit asked of its points, and which of
    the two questions it still answers."""

    positions: dict[str, str]  # address -> the position asked
    reported: frozenset[str]  # the addresses among them that are reported
    listable: bool = True  # no later `align` has asked another position
    authorises: bool = True  # no move has spent it


class Points:
    """The point writes, the record of each `align`, and the reports."""

    def __init__(self) -> None:
        # The points still to write, in the order they were asked, and when
        # the last was written.
        self._out: deque[tuple[str, str]] = deque()
        self._last_written: float | None = None
        # Per transit an `align` named, what it asked.
        self._asked: dict[str, _Asked] = {}
        # Per address, the position last written and when the gap after the
        # last write that changed it ends.
        self._written: dict[str, str] = {}
        self._changed_until: dict[str, float] = {}
        # Where each reported point last said it lies.
        self._lies: dict[str, str] = {}
        # The set list as it was last returned.
        self._said: list[str] = []

    def align(
        self, transit: str | None, thrown: dict[str, str], reported: frozenset[str]
    ) -> None:
        """An `align` asking `thrown` of its points, `reported` among them.

        Its points are queued behind every point still to write. It takes off
        the list each transit one of whose points it asks another position of,
        then, where it names a transit, keeps what it asks and authorises one
        move over it, replacing any record of that transit."""
        self._out.extend(thrown.items())
        for asked in self._asked.values():
            if any(
                thrown.get(addr, position) != position
                for addr, position in asked.positions.items()
            ):
                asked.listable = False
        self._asked = {
            kept: asked
            for kept, asked in self._asked.items()
            if asked.listable or asked.authorises
        }
        if transit is not None:
            self._asked[transit] = _Asked(thrown, reported)

    def due(self, now: float, gap: float) -> list[tuple[str, str]]:
        """The queued writes whose turn has come at `now`, in order, each
        `gap` after the last point written, and taken as written. A gap of 0
        lets them all out at once."""
        out: list[tuple[str, str]] = []
        while self._out:
            if self._last_written is not None and now < self._last_written + gap:
                break
            addr, position = self._out.popleft()
            out.append((addr, position))
            self._last_written = now
            if self._written.get(addr) != position:
                self._changed_until[addr] = now + gap
            self._written[addr] = position
        return out

    def authorised(self, transit: str) -> bool:
        """Whether an `align` has authorised a move over `transit` that no
        move has spent yet."""
        asked = self._asked.get(transit)
        return asked is not None and asked.authorises

    def spend(self, transit: str) -> tuple[tuple[str, str], ...]:
        """Spend the move over `transit` an `align` authorised: the position
        it asked of each of its reported points."""
        asked = self._asked[transit]
        asked.authorises = False
        if not asked.listable:
            del self._asked[transit]
        return tuple(
            (addr, position)
            for addr, position in asked.positions.items()
            if addr in asked.reported
        )

    def lies(self, addr: str, position: str) -> bool:
        """A reported point says it lies at `position`. Whether that changed
        where it lies."""
        before, self._lies[addr] = self._lies.get(addr), position
        return before != position

    def set_changed(self, now: float) -> list[str] | None:
        """The transits set at `now`, sorted, where the list differs from the
        one last returned, else None. The first list compared against is
        empty."""
        wanted = dict(self._written)
        moving: set[str] = set()
        for addr, position in self._out:
            if wanted.get(addr) != position:
                moving.add(addr)
            wanted[addr] = position
        listed = sorted(
            transit
            for transit, asked in self._asked.items()
            if asked.listable
            and all(
                addr not in moving and self._changed_until.get(addr, now) <= now
                for addr in asked.positions
            )
            and all(
                self._lies.get(addr) == asked.positions[addr] for addr in asked.reported
            )
        )
        if listed == self._said:
            return None
        self._said = listed
        return listed
