"""The dispatcher as its own process: what it takes for it to come up alone.

Against a real broker and a real store on real sockets, because that is what
is under test — an app started against nothing, in whatever order the machine
brings the two up (ADR-0059, decision 5). The loop itself runs on a thread
here and is ended with the event `serve` takes; in the deployment it is the
main thread and a signal ends it.
"""

import shutil
import threading
import time
from collections.abc import Iterator
from http.server import HTTPServer
from pathlib import Path

import pytest
from rails49_testing.broker import Broker, until
from rails49_testing.ports import free_port

from tc49.dispatcher.__main__ import ALIVE_CONFIRMED, serve
from tc49.dispatcher.dispatch import ALLOCATION, ASPECTS
from tc49.lib import startup
from tc49.lib.bus import Payload
from tc49.lib.documents import Documents
from tc49.lib.loading import NO_RAILROAD
from tc49.lib.mqtt import MqttBus
from tc49.store.server import make_server
from tests import apps
from tests.brokers import BEAT_S, a_beat_apart, beats, drained, settle
from tests.harness import ASSETS, catalogued
from tests.startup import WINDOW_S, a_stop_in_the_window_is_acted_on_there

RAILROAD = "crossover-yard"
MOVING = "tc49/dispatch/state/moving"
DISPUTED = "tc49/dispatch/state/disputed"
GRANTED = "tc49/dispatch/lock_granted"
PLACEMENT_WANTED = "tc49/dispatch/placement_wanted"
PLACED = "tc49/dispatch/train_placed"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """An installation with one railroad on it, as the store on the layout
    box holds one: a drawing, a roster and the catalogue its cars name."""
    catalogued(tmp_path)
    (tmp_path / "layouts").mkdir()
    for suffix in ("drawing", "roster"):
        shutil.copy(
            ASSETS / "layouts" / f"{RAILROAD}.{suffix}.yaml",
            tmp_path / "layouts" / f"{RAILROAD}.{suffix}.yaml",
        )
    return tmp_path


class Store:
    """That store, served on a port of its own — startable after the app has
    already gone looking for it, which is the order nothing here forbids."""

    def __init__(self, root: Path) -> None:
        self.port = free_port()
        self._root = root
        self._thread: threading.Thread | None = None
        self._server: HTTPServer | None = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> None:
        server = make_server(self._root, self.port)
        self._server = server
        self._thread = threading.Thread(target=server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)


@pytest.fixture
def store(root: Path) -> Iterator[Store]:
    serving = Store(root)
    try:
        yield serving
    finally:
        serving.stop()


class App:
    """The dispatcher running as `python -m tc49.dispatcher` runs it, on a
    thread so the test can watch the bus while it is up."""

    def __init__(
        self,
        broker: Broker,
        store: Store,
        retained_s: float = apps.WINDOW_S,
        railroad: str = RAILROAD,
        period_s: float = 0.01,
    ) -> None:
        self.bus = MqttBus(port=broker.port)
        self._documents = Documents(
            store.url, log=quiet, first_backoff_s=0.01, max_backoff_s=0.05
        )
        self._stop = threading.Event()
        self.said: list[str] = []
        """What the app has printed. The suite asserts on the bus, except
        where it is on its way to the bus and not there yet: what an app says
        is how a test knows how far up it has got."""
        self._thread = threading.Thread(
            target=serve,
            args=(
                self.bus,
                self._documents,
                railroad,
                self._stop,
                period_s,
                retained_s,
            ),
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
        if self._thread.ident is not None:  # started, and so joinable (#560)
            self._thread.join(timeout=10)
        self.bus.close()


@pytest.fixture
def app(broker: Broker, store: Store) -> Iterator[App]:
    running = App(broker, store)
    try:
        yield running
    finally:
        running.stop()


def quiet(line: str) -> None:
    """The app's log and the store client's, dropped: what they say is for a
    person watching a container, and the suite asserts on the bus."""


def watching(broker: Broker) -> tuple[MqttBus, list[tuple[str, Payload]]]:
    """Another client of the same broker, and everything it hears: the app is
    only visible where anything else on the railroad sees it."""
    bus = MqttBus(port=broker.port)
    assert bus.wait_connected(), "the witness never reached the broker"
    heard: list[tuple[str, Payload]] = []
    bus.subscribe("tc49/#", lambda topic, payload: heard.append((topic, payload)))
    return bus, heard


def rows(heard: list[tuple[str, Payload]], topic: str) -> list[Payload]:
    """What arrived on one topic, in the order it arrived."""
    return [payload for said, payload in heard if said == topic]


def test_a_cold_start_publishes_the_apps_own_rows(
    broker: Broker, store: Store, app: App
) -> None:
    """Against an empty broker with nothing else running: the four rows the
    dispatcher opens with, waiting for whoever subscribes next (ADR-0059).

    Nothing moving, with an empty layout and every signal at stop: the
    railroad comes up `off` and routes nothing until a person turns it on
    (ADR-0078), and on a railroad nothing stands on the thing to do first is
    place trains (#171).
    """
    store.start()
    witness, heard = watching(broker)
    app.start()

    assert drained(witness, lambda: rows(heard, DISPUTED) != []), "it published nothing"
    assert rows(heard, MOVING)[-1]["moving"] is False
    assert set(rows(heard, ASPECTS)[-1]["aspects"].values()) == {"stop"}
    picture = rows(heard, ALLOCATION)[-1]
    assert (picture["trains"], picture["locks"], picture["requests"]) == ({}, {}, [])
    assert rows(heard, DISPUTED)[-1]["blocks"] == []
    assert app.running, "the app stopped on its own"
    witness.close()


def test_it_comes_up_against_a_store_that_is_not_there_yet(
    broker: Broker, store: Store, app: App
) -> None:
    """The order nothing forbids: no `depends_on` anywhere, so the app is
    started before the store it reads and waits rather than exiting."""
    witness, heard = watching(broker)
    app.start()
    settle(witness)
    assert heard == [], "the app published before it had a railroad"
    assert app.running, "the app gave up on a store that was not up yet"

    store.start()

    assert drained(witness, lambda: rows(heard, DISPUTED) != []), "it never came up"
    witness.close()


def test_the_picture_a_previous_process_left_is_adopted(
    broker: Broker, store: Store, app: App
) -> None:
    """A dispatcher restarted under a running railroad finds its own picture
    on the broker and comes up with its trains where they stood, which is
    the whole of what #123 asks for now that the broker holds them. Without
    it the railroad comes
    up empty and every standing train is a placement somebody has to make
    again."""
    store.start()
    left = MqttBus(port=broker.port)
    assert left.wait_connected()
    left.publish(
        ALLOCATION,
        {
            "trains": {"freight_1": "yard_w"},
            "crossing": {},
            "occupied": {},
            "locks": {"yard_w": "freight_1"},
            "requests": [],
        },
    )
    assert until(lambda: ALLOCATION in left.last_values)
    left.close()

    witness, heard = watching(broker)
    app.start()

    assert drained(witness, lambda: rows(heard, DISPUTED) != []), "it never came up"
    # The standing lock is rebuilt one block per train and announced, and the
    # picture this process publishes carries the train the last one left.
    assert rows(heard, GRANTED)[-1] == {"train": "freight_1", "resources": ["yard_w"]}
    assert rows(heard, ALLOCATION)[-1]["trains"] == {"freight_1": "yard_w"}
    assert rows(heard, ALLOCATION)[-1]["locks"] == {"yard_w": "freight_1"}
    witness.close()


def test_it_answers_a_gesture_it_finds_on_the_broker(
    broker: Broker, store: Store, app: App
) -> None:
    """The loop is what makes the app an app: a placement published by
    anything at all is drained, accepted against the roster and the layout,
    and announced as the fact the rest of the railroad reads (ADR-0039)."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, DISPUTED) != []), "it never came up"

    # A drag as a page sends one. It does not say who published it, and
    # nothing here asks (rule 4).
    hand = MqttBus(port=broker.port)
    assert hand.wait_connected()
    hand.publish(PLACEMENT_WANTED, {"train": "freight_1", "block": "yard_e"})

    assert drained(witness, lambda: rows(heard, PLACED) != []), "the drag was dropped"
    assert rows(heard, PLACED)[-1] == {"train": "freight_1", "block": "yard_e"}
    # The picture follows the event, from the grant phase, not with it.
    assert drained(
        witness,
        lambda: rows(heard, ALLOCATION)[-1]["trains"] == {"freight_1": "yard_e"},
    ), "the picture never carried the placement"
    hand.close()
    witness.close()


def test_it_takes_a_gesture_as_it_arrives_not_at_the_end_of_the_period(
    broker: Broker, store: Store
) -> None:
    """The loop waits on the bus, so a message is taken when it arrives and
    not up to a period later: with a period of 2 s the answer is on the bus
    well inside it."""
    store.start()
    slow = App(broker, store, period_s=2.0)
    witness, heard = watching(broker)
    try:
        slow.start()
        assert drained(witness, lambda: rows(heard, DISPUTED) != []), "no start"
        hand = MqttBus(port=broker.port)
        assert hand.wait_connected()
        hand.publish(PLACEMENT_WANTED, {"train": "freight_1", "block": "yard_e"})
        assert drained(
            witness, lambda: rows(heard, PLACED) != [], timeout=0.5
        ), "the drag waited for the period"
        hand.close()
    finally:
        slow.stop()
        witness.close()


def test_a_stop_set_mid_period_ends_the_app_within_one_period(
    broker: Broker, store: Store
) -> None:
    store.start()
    slow = App(broker, store, period_s=0.5)
    witness, heard = watching(broker)
    slow.start()
    assert drained(witness, lambda: rows(heard, DISPUTED) != []), "no start"
    began = time.monotonic()
    slow.stop()
    took = time.monotonic() - began
    witness.close()
    assert not slow.running
    assert took < 1.0, f"stopped after {took:.2f} s"


def test_a_train_made_after_it_came_up_is_placed(
    broker: Broker, store: Store, app: App, root: Path
) -> None:
    """A train made in the stock view while the app runs is on the store's
    roster and not on the one the app was built from: the placement reads the
    roster again and is answered (ADR-0092, decision 1)."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, DISPUTED) != []), "it never came up"

    roster = root / "layouts" / f"{RAILROAD}.roster.yaml"
    text = roster.read_text().replace(
        "cars:\n", "cars:\n  railcar_car: { model: bench-600 }\n", 1
    )
    roster.write_text(
        text + "  railcar: { cars: [{ car: railcar_car }], colour: orange }\n"
    )
    hand = MqttBus(port=broker.port)
    assert hand.wait_connected()
    hand.publish(PLACEMENT_WANTED, {"train": "railcar", "block": "yard_e"})

    assert drained(witness, lambda: rows(heard, PLACED) != []), "the drag was dropped"
    assert rows(heard, PLACED)[-1] == {"train": "railcar", "block": "yard_e"}
    hand.close()
    witness.close()


@pytest.fixture
def windowed(broker: Broker, store: Store) -> App:
    """The dispatcher this suite runs, given a window nothing will end early:
    the broker holds no `allocation` row, so it waits the whole of one."""
    return App(broker, store, retained_s=WINDOW_S)


def test_a_stop_inside_the_retained_window_is_acted_on_there(
    broker: Broker, store: Store, waiting: App
) -> None:
    """The dispatcher held to the rule every app comes up through, which is
    stated once for both apps that run it (`tests/startup.py`)."""
    store.start()
    witness, _heard = watching(broker)
    a_stop_in_the_window_is_acted_on_there(waiting, witness)


def test_built_on_a_railroad_it_says_once_a_second_that_it_is_up(
    broker: Broker, store: Store, app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What a page names the dispatcher on when it goes quiet (#1113): said
    over and over while it is built, at the beat of the monotonic clock rather
    than once a turn of a loop turning every 10 ms. The beat is `BEAT_S` here
    and a second deployed; `Alive` is held to the second on a clock the test
    turns (`tests/lib/test_startup.py`). Not retained, so a late subscriber is
    not told it is up after it has died."""
    monkeypatch.setattr(startup, "ALIVE_S", BEAT_S)
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, DISPUTED) != []), "it never came up"

    said = beats(broker.port, ALIVE_CONFIRMED)

    assert a_beat_apart(said, BEAT_S), f"heard at {[at for at, _ in said]}"
    assert all(payload == {} for _, payload in said)
    witness.close()


def test_standing_with_no_railroad_it_says_nothing(
    broker: Broker, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An app built on nothing is not judged, and says nothing: the band
    already says no railroad is loaded (#1113)."""
    monkeypatch.setattr(startup, "ALIVE_S", BEAT_S)
    store.start()
    standing = App(broker, store, railroad=NO_RAILROAD)
    witness, heard = watching(broker)
    try:
        standing.start()
        assert until(lambda: standing.bus.wait_connected(0.1)), "it never connected"
        settle(witness)
        said = rows(heard, ALIVE_CONFIRMED)
        assert said == [], f"a dispatcher with no railroad said it was up: {said}"
        assert standing.running, "the app stopped on its own"
    finally:
        standing.stop()
        witness.close()
