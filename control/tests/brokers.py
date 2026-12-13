"""What a suite against a real broker does with an `MqttBus`, and the
promises the bus keeps there.

The broker itself, a `mosquitto` on a port of its own, and the `broker`
fixture come from `rails49_testing.broker`, which `tests/conftest.py` loads.
Here rather than in `tests/harness.py`, which is the in-process assembly and
nothing else: the apps that come up alone against a broker (ADR-0059,
decision 5) each want the same helpers.
"""

import time
from collections.abc import Callable, Iterator

import pytest
from rails49_testing.broker import Broker, until

from tc49.lib import startup
from tc49.lib.bus import Payload
from tc49.lib.mqtt import MqttBus


def drained(bus: MqttBus, predicate: Callable[[], bool], timeout: float = 5.0) -> bool:
    """Drain until the test's condition holds, or give up. Draining is the
    only thing that delivers, so waiting for a delivery means draining."""

    def once() -> bool:
        bus.drain()
        return predicate()

    return until(once, timeout)


def settle(bus: MqttBus, seconds: float = 0.5) -> None:
    """Long enough that anything the broker was going to send has arrived and
    been drained. What it takes to assert a negative."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        bus.drain()
        time.sleep(0.01)


BEAT_S = 0.1
"""The beat a test gives an app in place of the deployed second: `ALIVE_S`
in `lib/startup.py` and `layout/__main__.py`, `CLOCK_S` in
`simulator/sim.py`."""


@pytest.fixture
def alive_beat(monkeypatch: pytest.MonkeyPatch) -> None:
    """`ALIVE_S` of `lib/startup.py` at `BEAT_S` for the test."""
    monkeypatch.setattr(startup, "ALIVE_S", BEAT_S)


def beats(port: int, topic: str, count: int = 5) -> list[tuple[float, Payload]]:
    """The first `count` frames on `topic`, and when each arrived by the
    monotonic clock, heard by a client of its own: an app that says it is up,
    or what its fast clock reads, goes on saying it (#1113). The first may be
    a retained row, arriving as the client subscribes."""
    witness = MqttBus(port=port)
    assert witness.wait_connected(), "the witness never reached the broker"
    heard: list[tuple[float, Payload]] = []
    witness.subscribe(
        topic, lambda _topic, payload: heard.append((time.monotonic(), payload))
    )
    assert drained(
        witness, lambda: len(heard) >= count
    ), f"{len(heard)} of {count} on {topic}"
    witness.close()
    return heard[:count]


def a_beat_apart(heard: list[tuple[float, Payload]], beat_s: float) -> bool:
    """Whether frames at `heard` came at the beat and not once a turn: the
    first to the last at least half the beats between them. Half, because a
    frame delivered late brings the next one closer, and a retained first
    frame arrives at once."""
    return heard[-1][0] - heard[0][0] >= (len(heard) - 1) * beat_s / 2


@pytest.fixture
def buses(broker: Broker) -> Iterator[Callable[[], MqttBus]]:
    """Make a client on this test's broker, connected before it comes back.
    Every one is closed when the test ends, whatever it did with them."""
    made: list[MqttBus] = []

    def make() -> MqttBus:
        bus = MqttBus(port=broker.port)
        assert bus.wait_connected(), "client never reached the broker"
        made.append(bus)
        return bus

    try:
        yield make
    finally:
        for bus in made:
            bus.close()
