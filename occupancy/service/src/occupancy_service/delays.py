"""The service delays of every scored result over a period, and when other work ran."""

import threading
from bisect import bisect_right
from collections import Counter, deque
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import accumulate
from typing import Literal

_SLOWEST = 10  # Results the period keeps whole.
_RUNS_KEPT = 4  # The newest ended runs a ``Runs`` holds.

LoadName = Literal["neither", "detector", "drift"]


class Runs:
    """When one thread's newest runs started and ended, on the service's clock."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._running: datetime | None = None
        self._ended: deque[tuple[datetime, datetime]] = deque(maxlen=_RUNS_KEPT)

    @contextmanager
    def run(self) -> Iterator[None]:
        """Records the run of the ``with`` block."""
        with self._lock:
            started = self._running = datetime.now(UTC)
        try:
            yield
        finally:
            with self._lock:
                self._running = None
                self._ended.append((started, datetime.now(UTC)))

    def overlap(self, start: datetime, end: datetime) -> bool:
        """Whether a run went on at some time from ``start`` to ``end``."""
        with self._lock:
            if self._running is not None and self._running <= end:
                return True
            return any(began <= end and ended >= start for began, ended in self._ended)


@dataclass(frozen=True)
class ScoredResult:
    """One result the scorer ran on: when it was ready on the service's clock, its service delay
    and stage times in milliseconds, the sensors scored, and whether a detector run and a drift
    fit overlapped its span, from the start of its wait to its being ready."""

    at: datetime
    service_delay_ms: float
    capture_ms: float
    decode_ms: float
    cut_ms: float
    classify_ms: float
    sensors: int
    detector: bool
    drift: bool


@dataclass(frozen=True)
class Load:
    """The service delays of the results scored while one kind of work ran, in milliseconds."""

    count: int
    max_ms: float
    median_ms: float


@dataclass(frozen=True)
class Delays:
    """The service delays of a period's scored results, in milliseconds, and when it started.
    A median is taken over the delays rounded to whole milliseconds. ``slowest`` holds the
    slowest results, at most 10, slowest first. ``by_load`` splits the results by what ran
    during them: ``neither``, ``detector`` and ``drift``, a result where both ran counting in
    both of theirs. A row with no results is absent."""

    since: datetime
    count: int
    max_ms: float
    median_ms: float
    mean_ms: float
    slowest: tuple[ScoredResult, ...]
    by_load: dict[LoadName, Load]


class _Tally:
    """The count, the max and the delays in whole milliseconds of some results."""

    def __init__(self) -> None:
        self.count = 0
        self.max_ms = 0.0
        self._bins: Counter[int] = Counter()

    def add(self, ms: float) -> None:
        self.count += 1
        self.max_ms = max(self.max_ms, ms)
        self._bins[round(ms)] += 1

    def median_ms(self) -> float:
        """The mean of the one or two middle bins."""
        bins = sorted(self._bins)
        # How many delays lie in each bin and the ones below it.
        through = list(accumulate(self._bins[ms] for ms in bins))
        # The bin of the delay at an index into all of them, smallest first.
        low = bins[bisect_right(through, (self.count - 1) // 2)]
        high = bins[bisect_right(through, self.count // 2)]
        return (low + high) / 2


class Period:
    """Every scored result from ``since`` on. Its memory grows with the spread of the delays in
    whole milliseconds, not with their count."""

    def __init__(self, since: datetime) -> None:
        self._since = since
        self._all = _Tally()
        self._sum_ms = 0.0
        self._slowest: list[ScoredResult] = []
        self._by_load: dict[LoadName, _Tally] = {}

    def add(self, result: ScoredResult) -> None:
        ms = result.service_delay_ms
        self._all.add(ms)
        self._sum_ms += ms
        self._slowest.append(result)
        self._slowest.sort(key=lambda kept: kept.service_delay_ms, reverse=True)
        del self._slowest[_SLOWEST:]
        loads: list[LoadName] = []
        if result.detector:
            loads.append("detector")
        if result.drift:
            loads.append("drift")
        for load in loads or ["neither"]:
            self._by_load.setdefault(load, _Tally()).add(ms)

    def delays(self) -> Delays | None:
        """None before the first result."""
        if not self._all.count:
            return None
        return Delays(
            self._since,
            self._all.count,
            self._all.max_ms,
            self._all.median_ms(),
            self._sum_ms / self._all.count,
            tuple(self._slowest),
            {
                load: Load(tally.count, tally.max_ms, tally.median_ms())
                for load, tally in self._by_load.items()
            },
        )
