"""A train whose tail is on the sensor of the block it left is not given the
other transit of the turnout it stands on (#1504).

The dispatcher on a bus of its own over the railroad of `test_exhaustive`,
with no `layout`: the test gives the readings and says which transits are
set. A long train `l` runs from `up` to `stub` until its head is on `stub.B`,
its tail still on `up.A`. `stub.A` then reads occupied with nothing there,
which ends its move and its request, and clear.
"""

from tc49.bench.runner import DEFAULT_K
from tc49.dispatcher import Dispatcher, FullRoute, Incremental
from tc49.lib.bus import InProcessBus, Payload
from tc49.lib.clock import Clock
from tc49.lib.inventory import ON
from tests.dispatcher.test_aspects import each_strategy
from tests.dispatcher.test_exhaustive import RAILROAD
from tests.dispatcher.test_lock_rules import REQUEST_SUBMITTED, SET, deliver
from tests.harness import POWER, settled, stock

ALIGN = "tc49/layout/align"

Strategy = type[Incremental | FullRoute]


class Stopped:
    """`l` stopped across the turnout with its request `stub`–`down`
    submitted, and everything the dispatcher has published."""

    def __init__(self, strategy: Strategy) -> None:
        self.bus = InProcessBus(Clock())
        self._said: list[tuple[str, Payload]] = []
        self.dispatcher = Dispatcher(
            self.bus,
            RAILROAD,
            stock(l=250),
            {"l": "up"},
            strategy(RAILROAD, DEFAULT_K),
        )
        for topic in ("tc49/dispatch/#", ALIGN):
            self.bus.subscribe(topic, lambda t, p: self._said.append((t, p)))
        deliver(self.bus, POWER, {"power": ON})
        deliver(self.bus, SET, {"transits": ["points.to_up"]})
        self.reads("up.A", True)
        self.wants("l-1", "up.A", "stub.B")
        self.reads("stub.B", True)
        self.reads("stub.A", True)
        self.reads("stub.A", False)
        self.wants("l-2", "stub.B", "down.A")

    def reads(self, sensor: str, occupied: bool) -> None:
        deliver(self.bus, *settled(sensor, occupied))

    def wants(self, request: str, depart: str, dest: str) -> None:
        deliver(
            self.bus,
            REQUEST_SUBMITTED,
            {"id": request, "train": "l", "depart": depart, "dest": [dest]},
        )

    def said(self, leaf: str) -> list[Payload]:
        """Each `tc49/dispatch/<leaf>` the dispatcher published, in order."""
        return [p for t, p in self._said if t == f"tc49/dispatch/{leaf}"]

    def aligned(self) -> list[str]:
        """The transit each `align` names, in order."""
        return [
            f"{p['connection']}.{p['transit']}" for t, p in self._said if t == ALIGN
        ]


@each_strategy
def test_the_first_request_ends_with_the_train_across_the_turnout(
    strategy: Strategy,
) -> None:
    stopped = Stopped(strategy)

    assert [p["id"] for p in stopped.said("request_completed")] == ["l-1"]
    assert stopped.dispatcher.state.occupied["l"] == ["up", "points.to_up", "stub"]


@each_strategy
def test_the_other_transit_is_refused_and_its_points_are_not_asked_for(
    strategy: Strategy,
) -> None:
    stopped = Stopped(strategy)

    [refused] = stopped.said("grant_refused")
    assert refused["id"] == "l-2"
    assert refused["reason"] == "held"
    assert refused["obstacles"] == [{"resource": "up", "holder": ""}]
    assert stopped.aligned() == ["points.to_up"]


@each_strategy
def test_the_request_launches_once_the_sensor_under_the_tail_reads_clear(
    strategy: Strategy,
) -> None:
    stopped = Stopped(strategy)

    stopped.reads("up.A", False)

    assert [p["id"] for p in stopped.said("route_chosen")] == ["l-1", "l-2"]
    assert stopped.aligned() == ["points.to_up", "points.to_down"]
