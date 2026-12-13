"""The scheduler as its own process: what it takes for it to come up alone.

Against a real broker and a real store on real sockets, because that is what
is under test — an app started against nothing, in whatever order the machine
brings the two up (ADR-0059, decision 5). The loop itself runs on a thread
here and is ended with the event `serve` takes; in the deployment it is the
main thread and a signal ends it.
"""

import shutil
import threading
from collections.abc import Iterator
from http.server import HTTPServer
from pathlib import Path

import pytest
from rails49_testing.broker import Broker, until
from rails49_testing.ports import free_port

from tc49.lib import startup
from tc49.lib.bus import Payload
from tc49.lib.documents import Documents
from tc49.lib.loading import NO_RAILROAD
from tc49.lib.mqtt import MqttBus
from tc49.scheduler.__main__ import ALIVE_CONFIRMED, serve
from tc49.scheduler.scheduler import ALLOCATION, CLOCK, FACING, POWER, TIMETABLE
from tc49.store.server import make_server
from tests import apps
from tests.brokers import BEAT_S, a_beat_apart, beats, drained, settle
from tests.harness import ASSETS, catalogued
from tests.startup import WINDOW_S, a_stop_in_the_window_is_acted_on_there

RAILROAD = "crossover-yard"
OTHER = "single-track-meet"
EXHAUSTED = "tc49/schedule/state/exhausted"
PLACED = "tc49/dispatch/train_placed"
WANTED = "tc49/schedule/request_wanted"
SUBMITTED = "tc49/dispatch/request_submitted"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """An installation with one railroad on it, as the store on the layout
    box holds one: a drawing, a roster and the catalogue its cars name."""
    catalogued(tmp_path)
    (tmp_path / "layouts").mkdir()
    # Two railroads, because one is loaded while the apps run (ADR-0060) and
    # the other is what a person picking from the band picks.
    for railroad in (RAILROAD, OTHER):
        for suffix in ("drawing", "roster"):
            shutil.copy(
                ASSETS / "layouts" / f"{railroad}.{suffix}.yaml",
                tmp_path / "layouts" / f"{railroad}.{suffix}.yaml",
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
    """The scheduler running as `python -m tc49.scheduler` runs it, on a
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
        where what happened is not on it: a railroad refused is a sentence
        for the person watching the container and no row of anyone's."""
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

    def ended_within(self, seconds: float) -> bool:
        """Whether the app ends inside `seconds` of being told to stop."""
        self._stop.set()
        self._thread.join(timeout=seconds)
        return not self.running

    def stop(self) -> None:
        """Stoppable having never been started. A test whose body raised
        before `start()` is torn down all the same, and joining a thread that
        never ran raises on the way out and buries the cause (#560)."""
        self._stop.set()
        if self._thread.ident is not None:  # started, running or finished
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


def test_an_app_is_stoppable_having_never_been_started(
    store: Store, tmp_path: Path
) -> None:
    """A test whose body raised before `app.start()` is torn down all the
    same, and the fixture may not turn that one failure into a failure and an
    error on top of it (#560): joining a thread that was never started raises
    on the way out and buries the cause.

    No broker is started here — an app that never ran never reached one, and
    that is the state the teardown found. The dispatcher, layout and
    simulator suites hold their app the same way and carry the same guard.
    """
    App(Broker(tmp_path), store).stop()


def test_a_cold_start_publishes_the_apps_own_rows(
    broker: Broker, store: Store, app: App
) -> None:
    """Against an empty broker with nothing else running: the two rows the
    scheduler owns, waiting for whoever subscribes next (ADR-0059)."""
    store.start()
    witness, heard = watching(broker)
    app.start()

    assert drained(
        witness, lambda: rows(heard, EXHAUSTED) != []
    ), "it published nothing"
    assert rows(heard, FACING)[-1]["facing"] == {}
    assert rows(heard, EXHAUSTED)[-1]["exhausted"] is True
    assert rows(heard, TIMETABLE)[-1]["timetable"] is None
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

    assert drained(witness, lambda: rows(heard, EXHAUSTED) != []), "it never came up"
    witness.close()


def test_the_facing_a_previous_process_left_is_adopted(
    broker: Broker, store: Store, app: App
) -> None:
    """A scheduler restarted under a running railroad finds its own row on
    the broker and carries the trains' facing forward, which is the whole of
    what #123 asks for now that the broker holds it. Without it every train's
    direction arrow is dropped and the next drag has no departure end."""
    store.start()
    left = MqttBus(port=broker.port)
    assert left.wait_connected()
    left.publish(
        FACING,
        {"facing": {"freight_1": "yard_w.A-to-B"}, "leading": {"freight_1": "rear"}},
    )
    assert until(lambda: FACING in left.last_values)
    left.close()

    witness, heard = watching(broker)
    app.start()

    # The facing row goes out before `exhausted`, so the last one heard by
    # the time that arrives is this process's and not the one it adopted.
    assert drained(witness, lambda: rows(heard, EXHAUSTED) != [])
    assert rows(heard, FACING)[-1]["facing"] == {"freight_1": "yard_w.A-to-B"}
    assert rows(heard, FACING)[-1]["leading"] == {"freight_1": "rear"}
    witness.close()


def test_it_answers_a_gesture_it_finds_on_the_broker(
    broker: Broker, store: Store, app: App
) -> None:
    """The loop is what makes the app an app: a drag published by anything at
    all is drained and composed into the request the dispatcher acts on."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, EXHAUSTED) != []), "it never came up"

    # A placement as the dispatcher announces one, and a drag as a page sends
    # one. Neither says who published it, and nothing here asks (rule 4).
    hand = MqttBus(port=broker.port)
    assert hand.wait_connected()
    hand.publish(PLACED, {"train": "freight_1", "block": "yard_w"})
    assert drained(
        witness, lambda: rows(heard, FACING)[-1]["facing"] != {}
    ), "the placement was never heard"
    hand.publish(WANTED, {"train": "freight_1", "dest": ["yard_e.A"]})

    assert drained(witness, lambda: rows(heard, SUBMITTED) != []), "nothing composed"
    submitted = rows(heard, SUBMITTED)[-1]
    assert submitted["train"] == "freight_1" and submitted["depart"] == "yard_w.B"
    hand.close()
    witness.close()
    hand.close()
    witness.close()


def test_a_gesture_is_answered_well_inside_a_long_period(
    broker: Broker, store: Store
) -> None:
    """The loop waits on the bus, not on the clock: with a period of 2 s the
    answer to a gesture still comes as the gesture does."""
    store.start()
    witness, heard = watching(broker)
    slow = App(broker, store, period_s=2.0)
    hand = MqttBus(port=broker.port)
    try:
        slow.start()
        assert drained(witness, lambda: rows(heard, EXHAUSTED) != []), "no start"
        assert hand.wait_connected()
        hand.publish(PLACED, {"train": "freight_1", "block": "yard_w"})
        assert drained(
            witness, lambda: rows(heard, FACING)[-1]["facing"] != {}, 0.5
        ), "the placement waited for the period"
        hand.publish(WANTED, {"train": "freight_1", "dest": ["yard_e.A"]})
        assert drained(
            witness, lambda: rows(heard, SUBMITTED) != [], 0.5
        ), "the answer waited for the period"
    finally:
        hand.close()
        witness.close()
        slow.stop()


def test_a_stop_set_mid_period_ends_the_app_within_a_period(
    broker: Broker, store: Store
) -> None:
    store.start()
    witness, heard = watching(broker)
    slow = App(broker, store, period_s=0.5)
    try:
        slow.start()
        assert drained(witness, lambda: rows(heard, EXHAUSTED) != []), "no start"
        assert slow.ended_within(1.0), "still running after a period"
    finally:
        witness.close()
        slow.stop()


RAILROAD_ROW = "tc49/layout/state/railroad"


def test_it_rebuilds_on_the_railroad_the_row_names(
    broker: Broker, store: Store, app: App
) -> None:
    """A railroad is loaded while the apps run (ADR-0060): the row moves, the
    facing this app held for the last railroad is cleared, and it comes up on
    the new one. The clearing is the point — the facing is adopted at
    construction (#123), so a rebuild alone would carry a departure end of a
    railroad that is gone."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, EXHAUSTED) != []), "it never came up"

    hand = MqttBus(port=broker.port)
    assert hand.wait_connected()
    hand.publish(
        FACING,
        {"facing": {"freight_1": "yard_w.A-to-B"}, "leading": {"freight_1": "head"}},
    )
    assert drained(witness, lambda: rows(heard, FACING)[-1]["facing"] != {})
    hand.publish(RAILROAD_ROW, {"name": OTHER, "built": True})

    assert drained(
        witness, lambda: rows(heard, FACING)[-1]["facing"] == {}, timeout=15.0
    ), "the facing of the railroad that left was not cleared"
    assert app.running, "the app stopped on the way over"
    hand.close()
    witness.close()


def test_a_railroad_the_store_does_not_have_is_said_and_not_taken(
    broker: Broker, store: Store, app: App
) -> None:
    """An app with nothing to run on is worse than one still running the
    railroad it had, so a name the store answers 404 for is reported and
    refused (ADR-0050). It rebuilds on the railroad it has and goes on
    answering gestures about it."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, EXHAUSTED) != []), "it never came up"

    hand = MqttBus(port=broker.port)
    assert hand.wait_connected()
    hand.publish(RAILROAD_ROW, {"name": "atlantis", "built": True})

    assert until(
        lambda: any("atlantis" in line for line in app.said), 15.0
    ), f"it said nothing about a railroad it could not load: {app.said}"
    assert until(
        lambda: app.said[-1].startswith(f"up on '{RAILROAD}'"), 15.0
    ), f"it did not come back up on the railroad it has: {app.said}"

    # And it is answering for that railroad: a train of the one it still has,
    # placed, is heard and composed — which no app that had given up its
    # layout could do, and no app still rebuilding would get to.
    hand.publish(PLACED, {"train": "freight_1", "block": "yard_w"})
    assert drained(
        witness, lambda: rows(heard, FACING)[-1]["facing"] != {}, timeout=15.0
    ), "it stopped answering for the railroad it was running"
    assert app.running, "it gave up on a railroad it was not asked to leave"

    # The refusal is answered once and not for ever: the row still stands and
    # the app is not spending its life rebuilding on it.
    said = len(app.said)
    settle(witness)
    assert app.said[said:] == [], f"it went on trying: {app.said[said:]}"
    hand.close()
    witness.close()


def named(heard: list[tuple[str, Payload]]) -> object:
    """The timetable the last timetable row heard says is loaded."""
    said = rows(heard, TIMETABLE)
    return said[-1]["timetable"] if said else "no row"


def recorded(
    broker: Broker, witness: MqttBus, heard: list[tuple[str, Payload]]
) -> None:
    """One drag recorded in `untitled` by the app that is up, and power off
    again: what a layout binding, a dispatcher and a person publish for it.
    A new `untitled` would have no entry."""
    hand = MqttBus(port=broker.port)
    assert hand.wait_connected()
    hand.publish(PLACED, {"train": "freight_1", "block": "yard_w"})
    hand.publish(
        ALLOCATION,
        {
            "trains": {"freight_1": "yard_w"},
            "crossing": {},
            "occupied": {},
            "locks": {},
            "requests": [],
        },
    )
    hand.publish(CLOCK, {"time": 6 * 3600 + 30, "speed_up": 1.0})
    hand.publish(POWER, {"power": "on"})
    assert drained(witness, lambda: named(heard) == "untitled"), "no `untitled`"
    hand.publish(WANTED, {"train": "freight_1", "dest": ["yard_e.A"]})
    assert drained(
        witness, lambda: len(rows(heard, TIMETABLE)[-1]["entries"]) == 1
    ), "the drag was not recorded"
    hand.publish(POWER, {"power": "off"})
    settle(witness)
    hand.close()


def test_it_records_a_drag_and_writes_the_timetable_to_the_store(
    broker: Broker, store: Store, app: App
) -> None:
    """`serve` hands the scheduler the store client, and the write is done
    off the loop's thread (#1352)."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, EXHAUSTED) != []), "it never came up"

    recorded(broker, witness, heard)

    documents = Documents(store.url, log=quiet)

    def written() -> bool:
        kept = documents.timetable(RAILROAD, "untitled")
        return kept is not None and len(kept.entries) == 1

    assert until(written), "the store has no `untitled` with the drag in it"
    kept = documents.timetable(RAILROAD, "untitled")
    assert kept is not None
    assert kept.document() == {
        "timetable": "untitled",
        "layout": RAILROAD,
        "start": "06:00",
        "repeat": "1d00:00",
        # A train placed from off the layout faces B-to-A.
        "trains": {"freight_1": {"at": "yard_w", "facing": "B-to-A"}},
        "entries": [{"at": "06:00", "train": "freight_1", "to": ["yard_e.A"]}],
    }
    witness.close()


def test_a_restart_adopts_the_timetable_the_broker_and_the_store_kept(
    broker: Broker, store: Store, app: App
) -> None:
    """The row is waited for as `facing` is, and the document read from the
    store (#1352)."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, EXHAUSTED) != []), "it never came up"
    recorded(broker, witness, heard)
    app.stop()
    heard.clear()

    again = App(broker, store)
    try:
        again.start()
        assert drained(
            witness, lambda: rows(heard, EXHAUSTED) != []
        ), "it never came up"
        assert drained(witness, lambda: named(heard) == "untitled"), named(heard)
        assert len(rows(heard, TIMETABLE)[-1]["entries"]) == 1
    finally:
        again.stop()
    witness.close()


def test_a_reload_under_the_same_name_keeps_the_timetable(
    broker: Broker, store: Store, app: App
) -> None:
    """A rebuild under the same railroad name keeps the loaded timetable, as
    it keeps facing (ADR-0071, #1352)."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, EXHAUSTED) != []), "it never came up"
    recorded(broker, witness, heard)

    hand = MqttBus(port=broker.port)
    assert hand.wait_connected()
    # The first row naming the railroad is the build the app runs. The second
    # has a later stamp, which is that railroad built again.
    hand.publish(RAILROAD_ROW, {"name": RAILROAD, "built": True})
    settle(witness)
    heard.clear()
    hand.publish(RAILROAD_ROW, {"name": RAILROAD, "built": True})

    assert until(
        lambda: sum(line.startswith("up on") for line in app.said) == 2, 15.0
    ), f"it did not rebuild: {app.said}"
    assert drained(witness, lambda: named(heard) == "untitled"), named(heard)
    assert len(rows(heard, TIMETABLE)[-1]["entries"]) == 1
    hand.close()
    witness.close()


def test_a_reload_under_another_name_leaves_no_timetable_loaded(
    broker: Broker, store: Store, app: App
) -> None:
    """The timetable is the railroad's that left (#1352)."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, EXHAUSTED) != []), "it never came up"
    recorded(broker, witness, heard)

    hand = MqttBus(port=broker.port)
    assert hand.wait_connected()
    hand.publish(RAILROAD_ROW, {"name": OTHER, "built": True})

    assert until(
        lambda: app.said[-1].startswith(f"up on '{OTHER}'"), 15.0
    ), f"it did not rebuild: {app.said}"
    assert drained(witness, lambda: named(heard) is None), named(heard)
    settle(witness)
    assert rows(heard, TIMETABLE)[-1] == {
        "at": rows(heard, TIMETABLE)[-1]["at"],
        "timetable": None,
    }
    hand.close()
    witness.close()


@pytest.fixture
def windowed(broker: Broker, store: Store) -> App:
    """The scheduler this suite runs, given a window nothing will end early:
    the broker holds no `facing` row, so it waits the whole of one."""
    return App(broker, store, retained_s=WINDOW_S)


def test_a_stop_inside_the_retained_window_is_acted_on_there(
    broker: Broker, store: Store, waiting: App
) -> None:
    """The scheduler held to the rule every app comes up through, which is
    stated once for both apps that run it (`tests/startup.py`)."""
    store.start()
    witness, _heard = watching(broker)
    a_stop_in_the_window_is_acted_on_there(waiting, witness)


def test_built_on_a_railroad_it_says_once_a_second_that_it_is_up(
    broker: Broker, store: Store, app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What a page names the scheduler on when it goes quiet (#1113): said
    over and over while it is built, at the beat of the monotonic clock rather
    than once a turn of a loop turning every 10 ms. The beat is `BEAT_S` here
    and a second deployed; `Alive` is held to the second on a clock the test
    turns (`tests/lib/test_startup.py`). Not retained, so a late subscriber is
    not told it is up after it has died."""
    monkeypatch.setattr(startup, "ALIVE_S", BEAT_S)
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, EXHAUSTED) != []), "it never came up"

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
        assert said == [], f"a scheduler with no railroad said it was up: {said}"
        assert standing.running, "the app stopped on its own"
    finally:
        standing.stop()
        witness.close()
