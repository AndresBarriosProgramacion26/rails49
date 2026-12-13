"""The dispatcher restarted under a scheduler that stayed up, both on one bus
(#1528).

A restart adopts no request, so the dispatcher cancels each request its kept
allocation row lists, `revoked`. The scheduler drops the id as it drops any
request that ended, and the train's next request is submitted with no
`after` and admitted.

`freight_1` stands in `yard_w` and `express_2` in `up_e` on crossover-yard,
the power on. Nothing drives a train, so a request started stays started.
"""

from tc49.bench.runner import DEFAULT_K, NONCE, facing, placement
from tc49.dispatcher import Dispatcher, Incremental
from tc49.lib.bus import Handler, InProcessBus, Payload
from tc49.lib.clock import Clock
from tc49.scheduler import Scheduler
from tests.harness import load, power

FREIGHT = "freight_1"
WANTED = "tc49/schedule/request_wanted"
SUBMITTED = "tc49/dispatch/request_submitted"
ADMITTED = "tc49/dispatch/request_admitted"
REJECTED = "tc49/dispatch/request_rejected"
CANCELLED = "tc49/dispatch/request_cancelled"
ROUTE_CHOSEN = "tc49/dispatch/route_chosen"


class Process:
    """One app's hold on a shared bus, which ends when the app is killed:
    what it subscribed is no longer handed anything, as a process that is
    gone hears nothing."""

    def __init__(self, bus: InProcessBus) -> None:
        self._bus = bus
        self.up = True

    @property
    def last_values(self) -> dict[str, Payload]:
        return self._bus.last_values

    def subscribe(self, topic_filter: str, handler: Handler) -> None:
        def handed(topic: str, payload: Payload) -> None:
            if self.up:
                handler(topic, payload)

        self._bus.subscribe(topic_filter, handed)

    def publish(self, topic: str, payload: Payload) -> None:
        self._bus.publish(topic, payload)

    def publish_text(self, topic: str, text: str) -> None:
        self._bus.publish_text(topic, text)

    def drain(self) -> None:
        self._bus.drain()

    def clear(self, topic: str) -> None:
        self._bus.clear(topic)

    def forget(self) -> None:
        self.up = False


def test_after_a_dispatcher_restart_the_train_is_dispatched_again() -> None:
    layout, roster, scenario = load("crossover-yard/meet")
    bus = InProcessBus(Clock())
    heard: list[tuple[str, Payload]] = []
    bus.subscribe(
        "tc49/dispatch/#", lambda topic, payload: heard.append((topic, payload))
    )
    bus.publish(*power("on"))

    def dispatcher() -> Process:
        process = Process(bus)
        Dispatcher(
            process,
            layout,
            roster,
            placement(scenario.trains),
            Incremental(layout, DEFAULT_K),
        )
        return process

    Scheduler(bus, layout, facing(scenario.trains), nonce=NONCE)
    first = dispatcher()
    bus.drain()

    bus.publish(WANTED, {"train": FREIGHT, "dest": ["yard_e.A"]})
    bus.drain()
    underway = [payload["id"] for topic, payload in heard if topic == ROUTE_CHOSEN]
    assert len(underway) == 1

    first.up = False
    heard.clear()
    dispatcher()
    bus.drain()
    assert [
        (payload["id"], payload["reason"])
        for topic, payload in heard
        if topic == CANCELLED
    ] == [(underway[0], "revoked")]

    heard.clear()
    bus.publish(WANTED, {"train": FREIGHT, "dest": ["yard_e.A"]})
    bus.drain()
    submitted = [payload for topic, payload in heard if topic == SUBMITTED]
    assert len(submitted) == 1
    assert submitted[0].get("after") is None
    assert [payload["id"] for topic, payload in heard if topic == ADMITTED] == [
        submitted[0]["id"]
    ]
    assert [topic for topic, _ in heard if topic == REJECTED] == []
