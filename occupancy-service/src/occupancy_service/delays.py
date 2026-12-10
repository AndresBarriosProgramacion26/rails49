"""The service delays of every scored result over a period."""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime

_SLOWEST = 10  # Results the period keeps whole.


@dataclass(frozen=True)
class ScoredResult:
    """One result the scorer ran on: when it was ready on the service's clock, its service delay
    and stage times in milliseconds, and the sensors scored."""

    at: datetime
    service_delay_ms: float
    capture_ms: float
    decode_ms: float
    cut_ms: float
    classify_ms: float
    sensors: int


@dataclass(frozen=True)
class Delays:
    """The service delays of a period's scored results, in milliseconds, and when it started.
    The median is taken over the delays rounded to whole milliseconds. ``slowest`` holds the
    slowest results, at most 10, slowest first."""

    since: datetime
    count: int
    max_ms: float
    median_ms: float
    mean_ms: float
    slowest: tuple[ScoredResult, ...]


class Period:
    """Every scored result from ``since`` on. Its memory grows with the spread of the delays in
    whole milliseconds, not with their count."""

    def __init__(self, since: datetime) -> None:
        self._since = since
        self._count = 0
        self._max_ms = 0.0
        self._sum_ms = 0.0
        self._bins: Counter[int] = Counter()
        self._slowest: list[ScoredResult] = []

    def add(self, result: ScoredResult) -> None:
        ms = result.service_delay_ms
        self._count += 1
        self._max_ms = max(self._max_ms, ms)
        self._sum_ms += ms
        self._bins[round(ms)] += 1
        self._slowest.append(result)
        self._slowest.sort(key=lambda kept: kept.service_delay_ms, reverse=True)
        del self._slowest[_SLOWEST:]

    def delays(self) -> Delays | None:
        """None before the first result."""
        if not self._count:
            return None
        return Delays(
            self._since,
            self._count,
            self._max_ms,
            self._median_ms(),
            self._sum_ms / self._count,
            tuple(self._slowest),
        )

    def _median_ms(self) -> float:
        """The mean of the one or two middle bins."""
        low, high = (self._count - 1) // 2, self._count // 2
        middle: list[int] = []
        seen = 0
        for ms in sorted(self._bins):
            seen += self._bins[ms]
            while len(middle) < 2 and seen > (low, high)[len(middle)]:
                middle.append(ms)
        return sum(middle) / 2
