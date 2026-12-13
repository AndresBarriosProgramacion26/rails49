"""The `curves` app as its own process (#1478).

Against a real broker and a real store on real sockets, as
`tests/dispatcher/test_main.py` runs the dispatcher. The loop runs on a thread
here and is ended with the event `serve` takes; in the deployment it is the
main thread and a signal ends it.

The root's roster is one car, an `arnold-ce68` locomotive at address 11.
"""

import json
import shutil
import threading
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest
from rails49_testing.broker import Broker, until

from tc49.curves import actions
from tc49.curves.__main__ import serve
from tc49.lib.bus import Payload
from tc49.lib.decoder_setup import (
    DECODER_WANTED,
    MAKES_ROW,
    listed_makes,
    setup_row,
)
from tc49.lib.documents import Documents
from tc49.lib.loading import NO_RAILROAD, RAILROAD
from tc49.lib.mqtt import MqttBus
from tc49.lib.speed_curve import speed_curve
from tests.brokers import drained, settle
from tests.curves.decoder import PretendDecoder
from tests.dispatcher.test_main import Store, quiet, rows, watching
from tests.harness import ASSETS, catalogued

NAME = "crossover-yard"
ROW = "tc49/curves/state/curve/11"
SETUP_ROW = "tc49/curves/state/setup/11"
PASS_TIMED = "tc49/layout/pass_timed"
SETTINGS = "tc49/layout/state/settings"
UP_S = 10.0


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """An installation with one railroad, whose roster is one locomotive at
    address 11."""
    catalogued(tmp_path)
    (tmp_path / "layouts").mkdir()
    shutil.copy(
        ASSETS / "layouts" / f"{NAME}.drawing.yaml",
        tmp_path / "layouts" / f"{NAME}.drawing.yaml",
    )
    (tmp_path / "layouts" / f"{NAME}.roster.yaml").write_text(
        f"roster: {NAME}\n"
        "cars:\n"
        '  ce68_car: { model: arnold-ce68, addr: "11" }\n'
        "trains: {}\n"
    )
    return tmp_path


@pytest.fixture
def store(root: Path) -> Iterator[Store]:
    serving = Store(root)
    try:
        yield serving
    finally:
        serving.stop()


class App:
    """`python -m tc49.curves` on a thread, started on no railroad as a
    compose service starts it."""

    def __init__(self, broker: Broker, store: Store) -> None:
        self.bus = MqttBus(port=broker.port)
        self.said: list[str] = []
        self._stop = threading.Event()
        documents = Documents(
            store.url, log=quiet, first_backoff_s=0.01, max_backoff_s=0.05
        )
        self._thread = threading.Thread(
            target=serve,
            args=(self.bus, documents, NO_RAILROAD, self._stop, 0.01, 0.2),
            kwargs={"log": self.said.append},
            daemon=True,
        )

    def start(self) -> None:
        self._thread.start()

    @property
    def running(self) -> bool:
        return self._thread.is_alive()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.ident is not None:
            self._thread.join(timeout=10)
        self.bus.close()


@pytest.fixture
def app(broker: Broker, store: Store) -> Iterator[App]:
    running = App(broker, store)
    try:
        yield running
    finally:
        running.stop()


def name(broker: Broker) -> None:
    """The row naming the railroad, as the binding of the layout interface
    publishes it: retained, with a new stamp each time."""
    hand = MqttBus(port=broker.port)
    assert hand.wait_connected(), "the hand never reached the broker"
    hand.publish(RAILROAD, {"name": NAME, "built": True})
    hand.close()


def up(app: App, times: int = 1) -> None:
    assert until(lambda: app.said.count(f"up on '{NAME}'") == times, UP_S), app.said


def test_standing_it_publishes_nothing_and_named_it_publishes_the_row(
    broker: Broker, store: Store, app: App
) -> None:
    witness, heard = watching(broker)
    app.start()
    assert until(lambda: any("standing" in line for line in app.said), UP_S)
    assert rows(heard, ROW) == []

    store.start()
    name(broker)
    up(app)
    assert drained(witness, lambda: rows(heard, ROW) != [], UP_S), heard
    witness.close()

    late, held = watching(broker)
    assert drained(late, lambda: rows(held, ROW) != [], UP_S), "nothing retained"
    curve = speed_curve(rows(held, ROW)[-1])
    assert curve is not None
    assert curve.measurements == 0
    assert drained(late, lambda: rows(held, MAKES_ROW) != [], UP_S), "no makes row"
    makes = listed_makes(rows(held, MAKES_ROW)[-1])
    assert makes is not None
    assert len(makes) == 5
    late.close()
    assert app.running, "the app stopped on its own"


def test_the_first_row_is_at_the_scale_the_broker_holds(
    broker: Broker, store: Store, app: App
) -> None:
    """`layout` said H0 before the app was built: no row is published at N,
    where the assumed 250 km/h is 434.0 mm/s, and the first is at H0's
    798.2."""
    hand = MqttBus(port=broker.port)
    assert hand.wait_connected(), "the hand never reached the broker"
    hand.publish(SETTINGS, {"scale": "H0"})
    hand.close()
    witness, heard = watching(broker)
    store.start()
    app.start()
    name(broker)
    up(app)

    assert drained(witness, lambda: rows(heard, ROW) != [], UP_S), heard
    witness.close()
    tops = [curve.top for row in rows(heard, ROW) if (curve := speed_curve(row))]
    assert tops == [pytest.approx(798.2, abs=0.1)]


def test_a_pass_reaches_the_store_and_a_new_row_is_retained(
    broker: Broker, store: Store, app: App
) -> None:
    store.start()
    app.start()
    name(broker)
    up(app)
    witness, heard = watching(broker)
    passed: Payload = {
        "train": "t",
        "block": "b",
        "entry": "b.A",
        "seconds": 4.0,
        "length": 1000,
        "cars": 1,
        "addr": "11",
        "fraction": 0.5,
    }
    witness.publish(PASS_TIMED, passed)

    def measured() -> bool:
        said = [speed_curve(row) for row in rows(heard, ROW)]
        return any(curve is not None and curve.measurements == 1 for curve in said)

    assert drained(witness, measured, UP_S), heard
    with urllib.request.urlopen(f"{store.url}/decoders/11") as answer:
        record = json.load(answer)
    assert [(m["fraction"], m["speed"]) for m in record["measurements"]] == [
        (0.5, 250.0)
    ]
    witness.close()


def test_the_railroad_built_again_clears_the_rows_and_publishes_them_again(
    broker: Broker, store: Store, app: App
) -> None:
    store.start()
    app.start()
    name(broker)
    up(app)

    name(broker)
    up(app, 2)

    assert any(
        f"loading '{NAME}': 2 rows of '{NAME}' cleared" == line for line in app.said
    ), app.said
    late, held = watching(broker)
    assert drained(late, lambda: rows(held, ROW) != [], UP_S), "nothing retained"
    late.close()
    assert app.running, "the app stopped on its own"


def test_a_setup_row_left_on_the_broker_is_gone_once_the_app_is_up(
    broker: Broker, store: Store, app: App
) -> None:
    hand = MqttBus(port=broker.port)
    assert hand.wait_connected(), "the hand never reached the broker"
    hand.publish(SETUP_ROW, {"addr": "11", "action": "setup", "state": "running"})
    hand.close()
    store.start()
    app.start()
    name(broker)
    up(app)

    late, held = watching(broker)
    assert drained(late, lambda: rows(held, ROW) != [], UP_S), "nothing retained"
    settle(late)
    assert rows(held, SETUP_ROW) == []
    late.close()


def failed_row(broker: Broker, detail: str) -> None:
    """A client that connects now is handed the setup row of "11", `failed`
    with `detail`."""
    late, held = watching(broker)

    def failed() -> bool:
        said = [setup_row(row) for row in rows(held, SETUP_ROW)]
        return any(row is not None and row.detail == detail for row in said)

    assert drained(late, failed, UP_S), held
    late.close()


def test_an_action_runs_over_the_broker(broker: Broker, store: Store, app: App) -> None:
    store.start()
    app.start()
    name(broker)
    up(app)
    witness = MqttBus(port=broker.port)
    assert witness.wait_connected(), "the witness never reached the broker"
    decoder = PretendDecoder(witness, {29: 10, 1: 3})
    witness.publish(DECODER_WANTED, {"addr": "11", "action": "setup"})

    assert drained(witness, lambda: len(decoder.asked) == 2, UP_S), decoder.asked
    witness.close()
    failed_row(broker, "the decoder on the programming track has address 3, not 11")


def test_the_loop_ends_an_action_with_no_answer(
    broker: Broker, store: Store, app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(actions, "ANSWER_LIMIT_S", 0.2)
    store.start()
    app.start()
    name(broker)
    up(app)
    hand = MqttBus(port=broker.port)
    assert hand.wait_connected(), "the hand never reached the broker"
    hand.publish(DECODER_WANTED, {"addr": "11", "action": "setup"})
    hand.close()

    failed_row(broker, "reading CV 29: no answer within 0.2 s")
