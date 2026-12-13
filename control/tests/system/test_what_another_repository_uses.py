"""The three deploy names dccex dials (ADR-0075).

dccex dials three names `deploy/compose.yaml` declares; jmri plans the same.
Neither folder's tests run against a control deploy, so a renamed deploy name
breaks the translator on the box and nothing fails first. The tests below
hold the three names.

A pull request that changes one here files an issue in dccex and in
jmri.

It reads files and binds no socket.
"""

from tc49.bench.cli import command_line
from tests.system.test_compose import ROOT, services, words
from tests.system.test_router_labels import NETWORK, labels

MOSQUITTO = ROOT / "deploy/mosquitto.conf"


def test_native_mqtt_is_broker_on_1883() -> None:
    assert NETWORK in services()["broker"]["networks"]
    lines = MOSQUITTO.read_text().splitlines()
    assert "listener 1883" in [line.strip() for line in lines]


def test_the_stores_face_is_store_on_8765() -> None:
    """The port is the one `tc49 serve` takes from the command compose gives
    it, so a `--port` there moves the face as surely as a new default does.
    `store-start` names the store's uid and runs the rest (#1216)."""
    store = services()["store"]
    assert NETWORK in store["networks"]
    run = words(store)
    assert run[:2] == ["store-start", "tc49"]
    assert command_line().parse_args(run[2:]).port == 8765


def test_the_brokers_websocket_listener_is_tc49_mqtt() -> None:
    key = "traefik.http.services.tc49-mqtt.loadbalancer.server.port"
    assert labels(services()["broker"]).get(key) == "9001"
