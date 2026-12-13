"""Tests at the MqttBus seam: the bus contract kept over a real broker.

Against a `mosquitto` on a free port, one per test, so no test sees another's
retained values (`rails49_testing.broker`). Skipped where no `mosquitto` is
installed, and failed rather than skipped under CI, where the broker is part
of the gate (#369, #423).
"""

import json
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from paho.mqtt import client as paho
from paho.mqtt.enums import CallbackAPIVersion
from rails49_testing.broker import Broker, until

from bus.bus import Bus, Payload
from bus.mqtt import BrokerLost, MqttBus, address
from tests.brokers import drained, settle

POWER = "tc49/layout/state/power"
SENSOR = "tc49/layout/sensor"
ALLOCATION = "tc49/dispatch/state/allocation"


@pytest.fixture
def raw(broker: Broker) -> Iterator[paho.Client]:
    """A client on this test's broker that is not ours: what any other
    participant can send and see, the bus contract being JSON on named topics
    and nothing about who is speaking (BUS.md, rule 4)."""
    client = paho.Client(CallbackAPIVersion.VERSION2, protocol=paho.MQTTv311)
    client.connect("127.0.0.1", broker.port)
    client.loop_start()
    assert until(client.is_connected), "raw client never reached the broker"
    try:
        yield client
    finally:
        client.disconnect()
        client.loop_stop()


@pytest.fixture
def saving(broker: Broker, tmp_path: Path) -> Iterator[Callable[[], MqttBus]]:
    """Make a client on this test's broker that keeps its saved copy in one
    directory, the same for every client the test makes: what the apps on one
    box share across a restart (#1586)."""
    saved = _saved(tmp_path)
    saved.mkdir()
    made: list[MqttBus] = []

    def make() -> MqttBus:
        bus = MqttBus(port=broker.port, saved=saved)
        assert bus.wait_connected(), "client never reached the broker"
        made.append(bus)
        return bus

    try:
        yield make
    finally:
        for bus in made:
            bus.close()


def _saved(tmp_path: Path) -> Path:
    """The directory the `saving` clients share."""
    return tmp_path / "saved"


def _restarted(broker: Broker) -> None:
    """The broker stopped and started again, holding nothing: it keeps no
    persistence (control's ADR-0054)."""
    broker.stop()
    broker.start()


def _through(writer: MqttBus, witness: MqttBus, topic: str, payload: Payload) -> None:
    """Publish, and come back once the broker has passed it on.

    What it takes to say a subscription is *late*: a publish is handed to the
    client's network thread, so without this a test would be racing its own
    writer rather than showing what a subscriber gets.
    """
    heard: list[Payload] = []
    witness.subscribe(topic, lambda topic, payload: heard.append(payload))
    writer.publish(topic, payload)
    assert drained(witness, lambda: len(heard) == 1), f"nothing reached {topic}"


def test_the_binding_is_a_bus(buses: Callable[[], MqttBus]) -> None:
    """Checked where it matters, which is at type-check time: an app is
    handed `Bus` and cannot name which binding it got (control's ADR-0059)."""
    bus: Bus = buses()

    assert bus.last_values == {}


def test_state_published_before_a_subscriber_reaches_it(
    buses: Callable[[], MqttBus],
) -> None:
    writer, witness, reader = buses(), buses(), buses()
    _through(writer, witness, POWER, {"power": "on"})

    seen: list[Payload] = []
    reader.subscribe(POWER, lambda topic, payload: seen.append(payload))

    assert drained(reader, lambda: len(seen) == 1)
    assert seen[0]["power"] == "on"


def test_event_published_before_a_subscriber_does_not(
    buses: Callable[[], MqttBus],
) -> None:
    writer, witness, reader = buses(), buses(), buses()
    _through(writer, witness, SENSOR, {"addr": "a.A"})

    seen: list[str] = []
    reader.subscribe("tc49/#", lambda topic, payload: seen.append(payload["addr"]))
    settle(reader)

    assert seen == []

    # And the subscription is live, so the silence above is the event topic
    # not being replayed rather than nothing working.
    writer.publish(SENSOR, {"addr": "b.A"})
    assert drained(reader, lambda: seen == ["b.A"])


def test_a_handler_runs_on_the_thread_thatdrained(
    buses: Callable[[], MqttBus],
) -> None:
    writer, reader = buses(), buses()
    threads: list[threading.Thread] = []
    reader.subscribe(
        POWER, lambda topic, payload: threads.append(threading.current_thread())
    )

    writer.publish(POWER, {"power": "off"})
    # The value has reached the client — it is in `last_values`, which the
    # network thread writes — and no handler has run.
    assert until(lambda: POWER in reader.last_values)
    assert threads == []

    drainer = threading.Thread(target=reader.drain)
    drainer.start()
    drainer.join()

    assert threads == [drainer]


def test_a_state_payload_is_stamped_from_wall_time(
    buses: Callable[[], MqttBus],
) -> None:
    writer, reader = buses(), buses()
    seen: list[Payload] = []
    reader.subscribe(POWER, lambda topic, payload: seen.append(payload))

    before = time.time()
    writer.publish(POWER, {"at": 1.0, "power": "on"})
    assert drained(reader, lambda: len(seen) == 1)

    # The stamp the caller supplied is gone, and what stands is this instant
    # on the clock every process on the broker shares.
    assert before <= seen[0]["at"] <= time.time()
    assert list(seen[0]) == ["at", "power"]


def test_an_event_payload_is_not_stamped(buses: Callable[[], MqttBus]) -> None:
    writer, reader = buses(), buses()
    seen: list[Payload] = []
    reader.subscribe(SENSOR, lambda topic, payload: seen.append(payload))

    writer.publish(SENSOR, {"addr": "a.A"})
    assert drained(reader, lambda: len(seen) == 1)
    assert seen[0] == {"addr": "a.A"}


def test_filters_deliver_as_the_bus_matches(buses: Callable[[], MqttBus]) -> None:
    writer, reader = buses(), buses()
    seen: dict[str, list[str]] = {"exact": [], "plus": [], "hash": []}
    reader.subscribe(SENSOR, lambda topic, payload: seen["exact"].append(topic))
    reader.subscribe("tc49/layout/+", lambda topic, payload: seen["plus"].append(topic))
    reader.subscribe(
        "tc49/dispatch/#", lambda topic, payload: seen["hash"].append(topic)
    )

    writer.publish(SENSOR, {"addr": "a.A"})
    writer.publish("tc49/dispatch/request_completed", {"id": "r-1"})

    assert drained(reader, lambda: all(len(one) == 1 for one in seen.values()))
    assert seen["exact"] == [SENSOR]
    assert seen["plus"] == [SENSOR]
    assert seen["hash"] == ["tc49/dispatch/request_completed"]


def test_an_invalid_filter_is_refused(buses: Callable[[], MqttBus]) -> None:
    bus = buses()
    with pytest.raises(ValueError):
        bus.subscribe("tc49/layout/dispatch#", lambda topic, payload: None)


def test_last_values_holds_the_state_topics_heard(
    buses: Callable[[], MqttBus],
) -> None:
    writer, reader = buses(), buses()
    writer.publish(POWER, {"power": "on"})
    writer.publish(SENSOR, {"addr": "a.A"})
    reader.subscribe("tc49/#", lambda topic, payload: None)

    assert until(lambda: POWER in reader.last_values)
    settle(reader)

    # The event topic is nowhere in the picture: only a state topic keeps a
    # last value, and it is the writer's own row too.
    assert list(reader.last_values) == [POWER]
    assert reader.last_values[POWER]["power"] == "on"
    assert list(writer.last_values) == [POWER]


def test_an_unreadable_payload_is_dropped(
    buses: Callable[[], MqttBus], raw: paho.Client
) -> None:
    writer, reader = buses(), buses()
    seen: list[Payload] = []
    reader.subscribe("tc49/#", lambda topic, payload: seen.append(payload))

    # What any other participant on the broker can send: a payload proves
    # nothing about its sender, and a handler is given nothing it cannot read.
    raw.publish(SENSOR, b"{not json", qos=0)
    settle(reader)
    assert seen == []

    writer.publish(SENSOR, {"addr": "a.A"})
    assert drained(reader, lambda: len(seen) == 1)
    assert seen[0] == {"addr": "a.A"}


def test_a_cleared_retained_value_leaves_the_picture(
    buses: Callable[[], MqttBus], raw: paho.Client
) -> None:
    writer, reader = buses(), buses()
    writer.publish(POWER, {"power": "on"})
    reader.subscribe(POWER, lambda topic, payload: None)
    assert until(lambda: POWER in reader.last_values)

    raw.publish(POWER, b"", qos=0, retain=True)

    assert until(lambda: POWER not in reader.last_values)


def test_clearing_takes_the_row_off_the_broker(
    buses: Callable[[], MqttBus], broker: Broker
) -> None:
    """The other half of the row above, from our side: what a reload does to
    the rows of the railroad that left. A client connecting afterwards is
    handed nothing on that topic, which is the whole point — a retained value
    outlives the process that wrote it (control's ADR-0059 decision 3,
    control's ADR-0060)."""
    writer = buses()
    writer.publish(POWER, {"power": "on"})
    assert until(lambda: POWER in writer.last_values)

    writer.clear(POWER)
    assert POWER not in writer.last_values

    late = buses()
    late.subscribe("tc49/#", lambda topic, payload: None)
    settle(late)
    assert POWER not in late.last_values, "the broker still holds the row"


def test_an_event_topic_has_nothing_to_clear(buses: Callable[[], MqttBus]) -> None:
    """Only a state topic is retained, so asking for an event topic is a bug
    in the caller rather than a no-op to absorb."""
    with pytest.raises(ValueError):
        buses().clear(SENSOR)


def test_forgetting_drops_the_subscriptions_at_the_broker_too(
    buses: Callable[[], MqttBus],
) -> None:
    """What a reload does to the app that was running: its handlers go, and
    the filters go at the broker with them, so nothing arrives for a railroad
    nobody is running. Subscribing again is also what makes the broker send
    its retained values a second time, which is how what comes next reads
    them."""
    writer, reader = buses(), buses()
    heard: list[str] = []
    reader.subscribe("tc49/#", lambda topic, payload: heard.append(topic))
    writer.publish(SENSOR, {"addr": "yard_w.A"})
    assert drained(reader, lambda: heard == [SENSOR])

    reader.forget()
    writer.publish(SENSOR, {"addr": "yard_e.A"})
    settle(reader)
    assert heard == [SENSOR], "a forgotten filter still delivered"

    # And the retained picture comes again to whatever subscribes next.
    writer.publish(POWER, {"power": "on"})
    again: list[str] = []
    reader.subscribe("tc49/#", lambda topic, payload: again.append(topic))
    assert drained(reader, lambda: POWER in again)


def test_a_wait_ends_when_a_message_arrives(buses: Callable[[], MqttBus]) -> None:
    """What a loop waits on so that it takes a message when it arrives,
    rather than at the end of its period (rails49/.github#88)."""
    writer, reader = buses(), buses()
    reader.subscribe(SENSOR, lambda topic, payload: None)
    threading.Timer(0.2, writer.publish, (SENSOR, {"addr": "a.A"})).start()

    began = time.monotonic()
    assert reader.wait(10.0) is True
    assert time.monotonic() - began < 5.0


def test_a_wait_with_nothing_arriving_lasts_its_timeout(
    buses: Callable[[], MqttBus],
) -> None:
    reader = buses()
    reader.subscribe(SENSOR, lambda topic, payload: None)

    began = time.monotonic()
    assert reader.wait(0.3) is False
    assert time.monotonic() - began >= 0.3


def test_a_wait_on_a_message_already_queued_ends_at_once(
    buses: Callable[[], MqttBus],
) -> None:
    writer, reader = buses(), buses()
    reader.subscribe(SENSOR, lambda topic, payload: None)
    writer.publish(SENSOR, {"addr": "a.A"})
    assert reader.wait(5.0)

    began = time.monotonic()
    assert reader.wait(10.0) is True
    assert time.monotonic() - began < 0.1


def test_after_a_drain_a_wait_blocks_again(buses: Callable[[], MqttBus]) -> None:
    writer, reader = buses(), buses()
    heard: list[str] = []
    reader.subscribe(SENSOR, lambda topic, payload: heard.append(payload["addr"]))
    writer.publish(SENSOR, {"addr": "a.A"})
    assert drained(reader, lambda: heard == ["a.A"])

    began = time.monotonic()
    assert reader.wait(0.3) is False
    assert time.monotonic() - began >= 0.3

    writer.publish(SENSOR, {"addr": "b.A"})
    assert reader.wait(5.0) is True


def test_after_a_forget_a_message_queued_before_it_does_not_end_a_wait(
    buses: Callable[[], MqttBus],
) -> None:
    writer, reader = buses(), buses()
    reader.subscribe(SENSOR, lambda topic, payload: None)
    writer.publish(SENSOR, {"addr": "a.A"})
    assert reader.wait(5.0)

    reader.forget()

    began = time.monotonic()
    assert reader.wait(0.3) is False
    assert time.monotonic() - began >= 0.3


def test_the_payload_on_the_wire_is_json(
    buses: Callable[[], MqttBus], raw: paho.Client
) -> None:
    """One shape, so a client that is not ours reads what we publish and we
    read what it sends: the bus is JSON on named topics (BUS.md)."""
    bus = buses()
    wire: list[bytes] = []
    raw.on_message = lambda client, userdata, message: wire.append(message.payload)

    bus.publish(POWER, {"power": "on"})
    # A state topic, so the broker has it waiting whenever the raw client's
    # subscription lands and there is no race to lose.
    raw.subscribe(POWER, qos=0)

    assert until(lambda: len(wire) == 1)
    sent = json.loads(wire[0])
    assert sent["power"] == "on"
    assert isinstance(sent["at"], float)


def test_a_text_on_the_wire_is_its_utf8_retained(
    buses: Callable[[], MqttBus], raw: paho.Client
) -> None:
    """A widget's text is raw, not JSON and not stamped, and a page opened
    later finds it on the broker (control's ADR-0087 d.4, #941)."""
    bus = buses()
    text = "tc49/ui/state/text/track-A"
    wire: list[bytes] = []
    raw.on_message = lambda client, userdata, message: wire.append(message.payload)

    bus.publish_text(text, "A \x1b[32mon\x1b[0m ⇄")
    # Subscribed after the publish: what arrives is the retained value.
    raw.subscribe(text, qos=0)

    assert until(lambda: len(wire) == 1)
    assert wire[0] == "A \x1b[32mon\x1b[0m ⇄".encode()
    assert text not in bus.last_values


def test_a_lost_connection_is_said_and_retried(
    broker: Broker, buses: Callable[[], MqttBus], capsys: pytest.CaptureFixture[str]
) -> None:
    """What a client that rejoins does about its broker going away: keep
    running, and let a person watching the container see it (control's
    ADR-0050, control's ADR-0059). The apps do not rejoin (#1210)."""
    bus = buses()
    bus.subscribe(POWER, lambda topic, payload: None)

    broker.stop()
    assert until(lambda: not bus.connected)
    assert "lost" in capsys.readouterr().err

    broker.start()
    # Reconnected on the client's own backoff, whose first step is a second.
    assert bus.wait_connected(timeout=30.0)


def test_an_app_that_does_not_rejoin_ends_at_the_next_drain(broker: Broker) -> None:
    """A broker that restarted holds none of the rows the app wrote, and the
    app publishes a row only when its value moves, so a rejoined app would
    leave them missing for good (#1210). It ends instead, and a restart
    brings it up cold."""
    bus = MqttBus(port=broker.port, rejoin=False)
    try:
        assert bus.wait_connected()
        bus.drain()

        broker.stop()
        assert until(lambda: not bus.connected)
        broker.start()

        with pytest.raises(BrokerLost) as lost:
            bus.drain()
        assert lost.value.code != 0
    finally:
        bus.close()


def test_an_app_that_does_not_rejoin_still_waits_for_its_first_broker(
    broker: Broker,
) -> None:
    """Only a connection that landed ends the app: one started before its
    broker waits for it (control's ADR-0059, decision 5)."""
    broker.stop()
    bus = MqttBus(port=broker.port, rejoin=False)
    try:
        settle(bus, 1.5)
        broker.start()
        assert bus.wait_connected(timeout=30.0)
        bus.drain()
    finally:
        bus.close()


def test_a_broker_address_is_a_host_and_a_port() -> None:
    assert address("broker:1883") == ("broker", 1883)


def test_an_ipv6_broker_address_keeps_its_colons_and_loses_its_brackets() -> None:
    """What a connection is opened on is the name, not the written form:
    `getaddrinfo` resolves `::1` and refuses `[::1]`."""
    assert address("[::1]:1883") == ("::1", 1883)


@pytest.mark.parametrize("written", ("broker", "broker:", ":1883", "broker:mqtt"))
def test_an_address_that_is_not_one_is_refused_in_words(written: str) -> None:
    """A person mistyping a flag reads what to write instead, which is what
    the app's command line prints back."""
    with pytest.raises(ValueError, match="<host>:<port>"):
        address(written)


@pytest.mark.parametrize("topic", (ALLOCATION, "tc49/schedule/state/facing"))
def test_a_saved_row_comes_back_after_the_broker_restarts(
    saving: Callable[[], MqttBus], broker: Broker, topic: str
) -> None:
    writer = saving()
    writer.publish(topic, {"trains": {"ic": "yard_w"}})
    writer.close()
    _restarted(broker)

    reader = saving()

    assert reader.last_values[topic]["trains"] == {"ic": "yard_w"}


def test_the_brokers_row_wins_over_the_saved_copy(
    saving: Callable[[], MqttBus], buses: Callable[[], MqttBus]
) -> None:
    # Each publish waited for in turn, so the broker ends on the second.
    witness = buses()
    heard: list[Payload] = []
    witness.subscribe(ALLOCATION, lambda topic, payload: heard.append(payload))
    saving().publish(ALLOCATION, {"trains": {"ic": "yard_w"}})
    assert drained(
        witness, lambda: [one["trains"] for one in heard[-1:]] == [{"ic": "yard_w"}]
    )
    # Published by a client that keeps no copy, so the copy still says yard_w.
    buses().publish(ALLOCATION, {"trains": {"ic": "yard_e"}})
    assert drained(witness, lambda: heard[-1]["trains"] == {"ic": "yard_e"})

    reader = saving()
    reader.subscribe(ALLOCATION, lambda topic, payload: None)

    assert until(lambda: reader.last_values[ALLOCATION]["trains"] == {"ic": "yard_e"})


def test_a_cleared_row_does_not_come_back_after_the_broker_restarts(
    saving: Callable[[], MqttBus], broker: Broker
) -> None:
    """What loading another railroad does: its block names never meet the
    railroad that left (control's ADR-0071 decision 2)."""
    writer = saving()
    writer.publish(ALLOCATION, {"trains": {"ic": "yard_w"}})
    writer.clear(ALLOCATION)
    writer.close()
    _restarted(broker)

    reader = saving()
    reader.subscribe("tc49/#", lambda topic, payload: None)
    settle(reader)

    assert ALLOCATION not in reader.last_values


def test_a_row_not_in_the_list_is_not_saved(
    saving: Callable[[], MqttBus], tmp_path: Path
) -> None:
    """A saved point or speed would come back after a restart, and a train
    could start moving on it (control's ADR-0054)."""
    saving().publish(POWER, {"power": "on"})

    assert list(_saved(tmp_path).iterdir()) == []


def test_an_unreadable_saved_copy_is_no_value_and_said(
    saving: Callable[[], MqttBus],
    broker: Broker,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    writer = saving()
    writer.publish(ALLOCATION, {"trains": {"ic": "yard_w"}})
    writer.close()
    _restarted(broker)
    for copy in _saved(tmp_path).iterdir():
        copy.write_text("{not json")

    reader = saving()

    assert ALLOCATION not in reader.last_values
    assert ALLOCATION in capsys.readouterr().err


def test_a_saved_copy_that_cannot_be_read_is_no_value_and_said(
    saving: Callable[[], MqttBus],
    broker: Broker,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    writer = saving()
    writer.publish(ALLOCATION, {"trains": {"ic": "yard_w"}})
    writer.close()
    _restarted(broker)
    for copy in _saved(tmp_path).iterdir():
        copy.unlink()
        copy.mkdir()

    reader = saving()

    assert ALLOCATION not in reader.last_values
    assert ALLOCATION in capsys.readouterr().err


def test_a_copy_that_cannot_be_written_is_said_and_the_row_still_published(
    broker: Broker,
    buses: Callable[[], MqttBus],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    writer = MqttBus(port=broker.port, saved=tmp_path / "missing")
    assert writer.wait_connected(), "client never reached the broker"
    try:
        _through(writer, buses(), ALLOCATION, {"trains": {"ic": "yard_w"}})
    finally:
        writer.close()

    assert ALLOCATION in capsys.readouterr().err


def test_a_copy_that_cannot_be_deleted_is_said_and_the_row_still_cleared(
    broker: Broker,
    buses: Callable[[], MqttBus],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # A file where the directory should be: nothing in it can be deleted.
    saved = tmp_path / "saved"
    saved.write_text("")
    witness = buses()
    writer = MqttBus(port=broker.port, saved=saved)
    assert writer.wait_connected(), "client never reached the broker"
    try:
        _through(writer, witness, ALLOCATION, {"trains": {"ic": "yard_w"}})
        capsys.readouterr()
        writer.clear(ALLOCATION)
    finally:
        writer.close()

    assert drained(witness, lambda: ALLOCATION not in witness.last_values)
    assert ALLOCATION in capsys.readouterr().err


def test_a_binding_given_no_directory_reads_no_saved_copy(
    saving: Callable[[], MqttBus], buses: Callable[[], MqttBus], broker: Broker
) -> None:
    """What the tests, `bench` and a dev box run on: today's binding."""
    writer = saving()
    writer.publish(ALLOCATION, {"trains": {"ic": "yard_w"}})
    writer.close()
    _restarted(broker)

    reader = buses()
    reader.subscribe("tc49/#", lambda topic, payload: None)
    settle(reader)

    assert reader.last_values == {}
