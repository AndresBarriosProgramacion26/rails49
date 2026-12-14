"""The simulator as its own process: what it takes for it to come up alone.

Against a real broker and a real store on real sockets, because that is what
is under test — an app started against nothing, in whatever order the machine
brings the two up (ADR-0059, decision 5). The loop itself runs on a thread
here and is ended with the event `serve` takes; in the deployment it is the
main thread and a signal ends it.

The railroad is `crossover-yard`, off the store, where the rest of this suite
loads one out of `bench/`: what is under test here is the process, and a
process reads the documents an installation holds. Its drawing is the only
file the store is given — this app reads one document, and a store with no
roster on it is enough to bring it up.

Time is not driven either, where every other test of this app injects the
wait: the loop is the app's own and the seconds really pass, so the two delays
are shortened to milliseconds and a transit is watched rather than stepped.
"""

import shutil
import threading
from collections.abc import Callable, Iterator
from http.server import HTTPServer
from pathlib import Path

import pytest
from bus.bus import Payload
from bus.mqtt import MqttBus
from rails49_testing.broker import Broker, until
from rails49_testing.ports import free_port

from tc49.lib.clock_row import CLOCK, CLOCK_WANTED
from tc49.lib.documents import Documents
from tc49.lib.settings import (
    ARRIVAL_ALLOWANCE_S,
    CLEAR_HOLD_S,
    CONFIRM_TIME_S,
    POINT_GAP_S,
    REPORT_DELAY_S,
    SCALE,
    SENSOR_SILENCE_S,
    THROTTLE_SILENCE_S,
)
from tc49.simulator import sim
from tc49.simulator.__main__ import OWNED, serve
from tc49.store import AssetStore
from tc49.store.server import make_server
from tests.apps import WINDOW_S
from tests.brokers import BEAT_S, a_beat_apart, beats, drained, settle
from tests.harness import ASSETS

RAILROAD_NAME = "crossover-yard"
RAILROAD = "tc49/layout/state/railroad"
POWER = "tc49/layout/state/power"
MOVE = "tc49/layout/move"
PLACED = "tc49/dispatch/train_placed"
ALIVE = "tc49/layout/alive_confirmed"
POWER_WANTED = "tc49/layout/power_wanted"
SETTINGS = "tc49/layout/state/settings"
SETTINGS_WANTED = "tc49/layout/settings_wanted"
RAILROAD_WANTED = "tc49/layout/railroad_wanted"
SETTLED_SENSOR = "tc49/layout/state/settled/sensor"
OVERDUE = "tc49/layout/state/overdue"
SET = "tc49/layout/state/set"
END = "up_w.A"
SETTLED = f"{SETTLED_SENSOR}/{END}"

TRANSIT_S = 0.05
CLEAR_S = 0.1
"""The two delays, deliberately unequal and both short: what the deployment
spends half a minute on is the same queue, and the suite has no reason to
wait for it."""


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """An installation with one railroad on it, as far as this app reads one:
    a drawing, which is the whole of what it is given. No roster — an address
    is what a roster answers with, and this binding sends no command to
    anything."""
    (tmp_path / "layouts").mkdir()
    drawn(tmp_path, RAILROAD_NAME)
    return tmp_path


def drawn(root: Path, railroad: str) -> None:
    """`railroad` on the installation at `root`: its drawing, the one
    document this app reads."""
    shutil.copy(
        ASSETS / "layouts" / f"{railroad}.drawing.yaml",
        root / "layouts" / f"{railroad}.drawing.yaml",
    )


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
    """The simulator running as `python -m tc49.simulator` runs it, on a
    thread so the test can watch the bus while it is up."""

    def __init__(
        self,
        broker: Broker,
        store: Store,
        railroad: str = RAILROAD_NAME,
        log: Callable[[str], None] | None = None,
        retained_s: float = WINDOW_S,
    ) -> None:
        self.bus = MqttBus(port=broker.port)
        self._documents = Documents(
            store.url, log=quiet, first_backoff_s=0.01, max_backoff_s=0.05
        )
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=serve,
            args=(self.bus, self._documents, railroad, self._stop, 0.01),
            kwargs={
                "transit_s": TRANSIT_S,
                "clear_s": CLEAR_S,
                "retained_s": retained_s,
                "log": log or quiet,
            },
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


@pytest.fixture
def clock_beat(monkeypatch: pytest.MonkeyPatch) -> None:
    """The run clock's `CLOCK_S` at `BEAT_S` for the test."""
    monkeypatch.setattr(sim, "CLOCK_S", BEAT_S)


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
    """Against an empty broker with nothing else running: the two rows this
    app opens with, waiting for whoever subscribes next (ADR-0059).

    Which railroad this is, which is the row a view reads whichever binding of
    the layout interface is running (ADR-0059 decision 2, as ADR-0060 amends
    it), and a track that is off, as the layout interface comes up: a
    simulated box needs ON after it starts, as a real one does (ADR-0070).
    """
    store.start()
    witness, heard = watching(broker)
    app.start()

    assert drained(witness, lambda: rows(heard, POWER) != []), "it published nothing"
    assert rows(heard, RAILROAD)[-1]["name"] == RAILROAD_NAME
    assert rows(heard, POWER)[-1]["power"] == "off"
    assert app.running, "the app stopped on its own"
    witness.close()


def test_built_it_says_once_a_second_that_the_layout_is_up(
    broker: Broker, store: Store, app: App, alive_beat: None
) -> None:
    """`alive_confirmed` in `layout`'s place: a page names the layout
    interface when it goes quiet, on a simulated railroad as on steel
    (#1113). Said over and over while it is built, at the beat and not once a
    turn; the beat is `BEAT_S` here and a second deployed. What cuts track
    power on it is on steel boxes only, so here it cuts nothing (#716)."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, POWER) != []), "it never came up"

    said = beats(broker.port, ALIVE)

    assert a_beat_apart(said, BEAT_S), f"heard at {[at for at, _ in said]}"
    assert all(payload == {} for _, payload in said)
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

    assert drained(witness, lambda: rows(heard, POWER) != []), "it never came up"
    witness.close()


def test_it_carries_a_train_across_a_transit_it_finds_on_the_broker(
    broker: Broker, store: Store, app: App
) -> None:
    """The loop is what makes the app an app, and this one is both halves of
    it at once: a press of ON, a hand's placement and a granted move are
    drained, its readings are scheduled on the delays, and the
    seconds pass on a wall clock until each fires — the head into the
    destination first and the tail off the origin after it, the only order
    the physical railroad can produce (ADR-0047).

    All three frames are published by another client, which is what the broker
    makes of them: none says who sent it and nothing here asks (rule 4).
    """
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, POWER) != []), "it never came up"

    # The steel is where a hand left it. The process came up holding no
    # train, so the placement is what puts one on the layout, and the witness
    # hearing it is the broker having handed it to every subscriber — this
    # app among them — before the move that depends on it is sent.
    hand = MqttBus(port=broker.port)
    assert hand.wait_connected()
    # ON first, as a person presses it on a box that has just come up: with
    # the power off a `move` is dropped, as the layout drops it (ADR-0070).
    hand.publish(POWER_WANTED, {"power": "on"})
    assert drained(
        witness, lambda: rows(heard, POWER)[-1]["power"] == "on"
    ), "the press went unanswered"
    hand.publish(PLACED, {"train": "freight_1", "block": "yard_w"})
    assert drained(witness, lambda: rows(heard, PLACED) != []), "the drag was dropped"

    hand.publish(
        MOVE,
        {
            "train": "freight_1",
            "connection": "west_ladder",
            "transit": "to_dn",
            "into": "dn_w",
            "last": True,
        },
    )

    head = f"{SETTLED_SENSOR}/dn_w.A"
    tail = f"{SETTLED_SENSOR}/yard_w.B"
    assert drained(
        witness,
        lambda: [row["occupancy"] for row in rows(heard, tail)][-1:] == ["clear"],
    ), "nothing moved"
    assert rows(heard, head)[0]["occupancy"] == "occupied"
    assert app.running, "the app stopped on its own"
    hand.close()
    witness.close()


def test_it_says_the_fast_clock_once_a_second(
    broker: Broker, store: Store, app: App, clock_beat: None
) -> None:
    """As `layout` says it (ADR-0090, decision 1), timed off the run clock,
    which live is a real second, `BEAT_S` here: a railroad that keeps no
    start time of its own runs at a speed-up of 1."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, CLOCK) != []), "no clock came"

    heard_at = beats(broker.port, CLOCK)
    said = [payload for _, payload in heard_at]

    assert a_beat_apart(heard_at, BEAT_S), f"heard at {[at for at, _ in heard_at]}"
    assert all(set(payload) == {"at", "time", "speed_up"} for payload in said)
    assert all(payload["speed_up"] == 1 for payload in said)
    assert all(0 <= payload["time"] < 24 * 60 * 60 for payload in said)
    witness.close()


def test_it_starts_the_clock_at_the_start_time_the_railroad_keeps(
    broker: Broker, store: Store, app: App, root: Path
) -> None:
    """Read off the railroad's clock document as `layout` reads it (ADR-0090,
    decision 4)."""
    (root / "layouts" / f"{RAILROAD_NAME}.clock.yaml").write_text(
        "start: '03:15'\nspeed_up: 4\n"
    )
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, CLOCK) != []), "no clock came"
    said = rows(heard, CLOCK)[0]
    assert said["speed_up"] == 4
    assert 3 * 3600 + 15 * 60 <= said["time"] < 3 * 3600 + 15 * 60 + 4 * 5
    witness.close()


DAY_3_10 = 3 * 86400 + 10 * 3600
"""3d10:00: ten in the morning of day 3, in seconds since midnight of day 0."""


def built_clock(heard: list[tuple[str, Payload]], build: int) -> list[Payload]:
    """The clock rows said by the `build`th build, the first being 1: the
    ones heard after its railroad row and before the next."""
    seen = 0
    said: list[Payload] = []
    for topic, payload in heard:
        if topic == RAILROAD:
            seen += 1
        elif topic == CLOCK and seen == build:
            said.append(payload)
    return said


def test_a_rebuild_keeps_the_fast_clock_and_another_railroad_starts_on_day_0(
    broker: Broker,
    store: Store,
    app: App,
    root: Path,
    clock_beat: None,
) -> None:
    """As `layout` does: a rebuild under the same name starts the clock where
    the last build's stood, day included, at its speed-up (#1372), and a
    build of another railroad starts on day 0 at the start that railroad
    keeps (ADR-0090, decision 4)."""
    drawn(root, "facing-pair")
    (root / "layouts" / "facing-pair.clock.yaml").write_text(
        "start: '03:15'\nspeed_up: 4\n"
    )
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, CLOCK) != []), "no clock came"
    witness.publish(CLOCK_WANTED, {"time": DAY_3_10, "speed_up": 8})
    assert drained(
        witness, lambda: any(row["speed_up"] == 8 for row in rows(heard, CLOCK))
    ), "the clock was never set"

    witness.publish(RAILROAD_WANTED, {"railroad": RAILROAD_NAME})
    assert drained(
        witness, lambda: len(built_clock(heard, 2)) >= 2
    ), "the rebuild said no clock"
    assert {(row["time"], row["speed_up"]) for row in built_clock(heard, 2)} == {
        (DAY_3_10, 8)
    }

    witness.publish(RAILROAD_WANTED, {"railroad": "facing-pair"})
    assert drained(
        witness, lambda: built_clock(heard, 3) != []
    ), "the other railroad said no clock"
    first = built_clock(heard, 3)[0]
    assert (first["time"], first["speed_up"]) == (3 * 3600 + 15 * 60, 4)
    witness.close()


def test_a_power_row_a_dead_process_left_does_not_run_the_clock(
    broker: Broker,
    store: Store,
    app: App,
    root: Path,
    clock_beat: None,
) -> None:
    """The broker still holds `state/power: on` from a process that died.
    The clock stands at its start while this process states `off`, as
    `layout`'s does (#1350). At this speed-up one turn of the loop is 36
    seconds of fast clock."""
    (root / "layouts" / f"{RAILROAD_NAME}.clock.yaml").write_text(
        "start: '03:15'\nspeed_up: 3600\n"
    )
    store.start()
    witness, heard = watching(broker)
    witness.publish(POWER, {"power": "on"})
    assert drained(witness, lambda: rows(heard, POWER) != []), "no row was left"
    app.start()
    assert drained(witness, lambda: len(rows(heard, CLOCK)) >= 2), "no clock came"
    assert rows(heard, POWER)[-1]["power"] == "off"
    assert {row["time"] for row in rows(heard, CLOCK)} == {3 * 3600 + 15 * 60}
    witness.close()


def test_it_takes_the_clock_a_person_sets_and_keeps_it(
    broker: Broker, store: Store, app: App, root: Path
) -> None:
    """Said at once and written to the railroad's clock document, as `layout`
    takes it (ADR-0090, decisions 2 and 3)."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, CLOCK) != []), "no clock came"

    witness.publish(CLOCK_WANTED, {"time": 8 * 3600 + 30 * 60 + 12, "speed_up": 8})
    assert drained(
        witness, lambda: any(row["speed_up"] == 8 for row in rows(heard, CLOCK))
    ), "the clock was never set"
    path = root / "layouts" / f"{RAILROAD_NAME}.clock.yaml"
    assert until(
        lambda: path.exists() and "08:30" in path.read_text()
    ), "the clock was never kept"
    assert AssetStore(root).clock(RAILROAD_NAME) == {"start": "08:30", "speed_up": 8.0}
    witness.close()


def test_the_fast_clock_is_cleared_with_the_other_rows_it_owns() -> None:
    """A railroad loaded starts on a broker holding nothing of the last one
    (ADR-0060), the clock included: the next build starts it again."""
    assert CLOCK in OWNED


def test_the_settled_readings_are_cleared_with_the_other_rows_it_owns() -> None:
    """A load's dropped takes the filter, there being a row per sensor and no
    list of which (#1170)."""
    assert "tc49/layout/state/settled/#" in OWNED


def test_a_load_clears_the_overdue_trains_and_the_next_build_says_none(
    broker: Broker, store: Store, app: App, root: Path
) -> None:
    """Cleared with the other rows it owns, and said empty by the next build,
    as `layout` says it: this binding times no move (#1189, ADR-0060)."""
    assert OVERDUE in OWNED
    drawn(root, "facing-pair")
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, OVERDUE) != []), "no row came"
    assert rows(heard, OVERDUE)[-1]["trains"] == []

    witness.publish(RAILROAD_WANTED, {"railroad": "facing-pair"})
    assert drained(
        witness,
        lambda: rows(heard, RAILROAD)[-1].get("name") == "facing-pair"
        and len(rows(heard, OVERDUE)) >= 2,
    ), "the next build never said the row"
    assert rows(heard, OVERDUE)[-1]["trains"] == []
    witness.close()


def test_a_load_clears_the_set_transits_and_the_next_build_says_none(
    broker: Broker, store: Store, app: App, root: Path
) -> None:
    """Cleared with the other rows it owns, and said empty by the next build:
    a transit listed on one railroad names nothing on the next (#1425,
    ADR-0060)."""
    assert SET in OWNED
    drawn(root, "facing-pair")
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, SET) != []), "no row came"
    assert rows(heard, SET)[-1]["transits"] == []
    witness.publish(
        "tc49/layout/align",
        {"connection": "west_ladder", "transit": "to_dn", "points": []},
    )
    assert drained(
        witness, lambda: rows(heard, SET)[-1]["transits"] == ["west_ladder.to_dn"]
    ), "the align listed nothing"

    witness.publish(RAILROAD_WANTED, {"railroad": "facing-pair"})
    assert drained(
        witness,
        lambda: rows(heard, RAILROAD)[-1].get("name") == "facing-pair"
        and rows(heard, SET)[-1]["transits"] == [],
    ), "the next build never said the row"
    witness.close()


def test_a_settled_reading_the_last_process_left_is_gone_coming_up(
    broker: Broker, store: Store, app: App
) -> None:
    """A restarted simulator holds no train, so a row a train it forgot left
    occupied would stand with nothing ever to read it clear, and the row's
    contract is that a cold start clears it (#1168, #1170)."""
    store.start()
    left = MqttBus(port=broker.port)
    assert left.wait_connected()
    left.publish(SETTLED, {"addr": END, "occupancy": "occupied"})
    assert until(lambda: SETTLED in left.last_values)
    left.close()

    witness, heard = watching(broker)
    app.start()

    assert drained(witness, lambda: rows(heard, POWER) != []), "it never came up"
    settle(witness)
    late, _ = watching(broker)
    settle(late)
    assert SETTLED not in late.last_values, "the last run's reading is still held"
    late.close()
    witness.close()


def test_a_load_of_another_railroad_clears_the_settled_readings(
    broker: Broker, store: Store, app: App, root: Path
) -> None:
    """Another railroad's name for a sensor says nothing here (#1170). The train
    leaves a row behind by moving, as on any run of this binding."""
    drawn(root, "facing-pair")
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, POWER) != []), "it never came up"

    witness.publish(POWER_WANTED, {"power": "on"})
    assert drained(witness, lambda: rows(heard, POWER)[-1]["power"] == "on")
    witness.publish(PLACED, {"train": "freight_1", "block": "yard_w"})
    assert drained(witness, lambda: rows(heard, PLACED) != [])
    witness.publish(
        MOVE,
        {
            "train": "freight_1",
            "connection": "west_ladder",
            "transit": "to_dn",
            "into": "dn_w",
            "last": True,
        },
    )
    far = f"{SETTLED_SENSOR}/dn_w.B"
    assert drained(witness, lambda: far in witness.last_values), "it never arrived"

    witness.publish(POWER_WANTED, {"power": "off"})
    assert drained(witness, lambda: rows(heard, POWER)[-1]["power"] == "off")
    witness.publish(RAILROAD_WANTED, {"railroad": "facing-pair"})

    assert drained(
        witness, lambda: rows(heard, RAILROAD)[-1].get("name") == "facing-pair"
    ), "the railroad was never loaded"
    settle(witness)
    late, _ = watching(broker)
    settle(late)
    assert far not in late.last_values, "the reading outlived the load"
    late.close()
    witness.close()


def test_a_gap_a_person_sets_is_said_and_kept_with_the_railroad(
    broker: Broker, store: Store, app: App, root: Path
) -> None:
    """Said at once and written beside the railroad's other documents, as
    `layout` keeps it (#1140)."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, SETTINGS) != []), "no settings came"
    witness.publish(SETTINGS_WANTED, {"point_gap": 1.5})
    assert drained(
        witness,
        lambda: any(row["point_gap"] == 1.5 for row in rows(heard, SETTINGS)),
    ), "the gap was never said"
    path = root / "layouts" / f"{RAILROAD_NAME}.settings.yaml"
    assert until(path.exists), "the gap was never kept"
    assert AssetStore(root).settings(RAILROAD_NAME) == {
        "point_gap": 1.5,
        "short_blocks": False,
        "without_sensors": False,
    }
    witness.close()


def test_short_blocks_a_person_sets_is_kept_and_said_by_the_next_simulator(
    broker: Broker, store: Store, root: Path
) -> None:
    """Said at once, written to the railroad's `settings.yaml` beside the gap
    as it stood, and read by the next app to start (#1286)."""
    store.start()
    first = App(broker, store)
    witness, heard = watching(broker)
    path = root / "layouts" / f"{RAILROAD_NAME}.settings.yaml"
    try:
        first.start()
        assert drained(witness, lambda: rows(heard, SETTINGS) != []), "no settings"
        assert rows(heard, SETTINGS)[0]["short_blocks"] is False
        witness.publish(SETTINGS_WANTED, {"short_blocks": True})
        assert drained(
            witness,
            lambda: any(row["short_blocks"] is True for row in rows(heard, SETTINGS)),
        ), "it was never said"
        assert until(path.exists), "never kept"
        assert AssetStore(root).settings(RAILROAD_NAME) == {
            "point_gap": POINT_GAP_S,
            "short_blocks": True,
            "without_sensors": False,
        }
    finally:
        first.stop()
        # The row the first one left would say true whatever the next one read.
        witness.clear(SETTINGS)
        settle(witness)
        witness.close()

    witness, heard = watching(broker)
    second = App(broker, store)
    try:
        second.start()
        assert drained(
            witness,
            lambda: any(
                row.get("short_blocks") is True for row in rows(heard, SETTINGS)
            ),
        ), "the next simulator never said the kept short_blocks"
    finally:
        second.stop()
        witness.close()


def test_without_sensors_a_person_sets_is_kept_and_said_by_the_next_simulator(
    broker: Broker, store: Store, root: Path
) -> None:
    """Said at once, written to the railroad's `settings.yaml` beside the gap
    and `short_blocks` as they stood, and read by the next app to start
    (#1316)."""
    store.start()
    first = App(broker, store)
    witness, heard = watching(broker)
    path = root / "layouts" / f"{RAILROAD_NAME}.settings.yaml"
    try:
        first.start()
        assert drained(witness, lambda: rows(heard, SETTINGS) != []), "no settings"
        assert rows(heard, SETTINGS)[0]["without_sensors"] is False
        witness.publish(SETTINGS_WANTED, {"without_sensors": True})
        assert drained(
            witness,
            lambda: any(
                row["without_sensors"] is True for row in rows(heard, SETTINGS)
            ),
        ), "it was never said"
        assert until(path.exists), "never kept"
        assert AssetStore(root).settings(RAILROAD_NAME) == {
            "point_gap": POINT_GAP_S,
            "short_blocks": False,
            "without_sensors": True,
        }
    finally:
        first.stop()
        # The row the first one left would say true whatever the next one read.
        witness.clear(SETTINGS)
        settle(witness)
        witness.close()

    witness, heard = watching(broker)
    second = App(broker, store)
    try:
        second.start()
        assert drained(
            witness,
            lambda: any(
                row.get("without_sensors") is True for row in rows(heard, SETTINGS)
            ),
        ), "the next simulator never said the kept without_sensors"
    finally:
        second.stop()
        witness.close()


def test_a_throttle_silence_a_person_sets_is_kept_and_said_by_the_next_simulator(
    broker: Broker, store: Store, root: Path
) -> None:
    """Written to `installation.yaml`, and the one a simulator started
    afterwards reads and says, as `layout` does (#1140)."""
    store.start()
    first = App(broker, store)
    witness, heard = watching(broker)
    try:
        first.start()
        assert drained(witness, lambda: rows(heard, SETTINGS) != []), "no settings"
        witness.publish(SETTINGS_WANTED, {"throttle_silence": 10})
        path = root / "installation.yaml"
        assert until(path.exists), "the silence was never kept"
        assert AssetStore(root).installation() == {
            "throttle_silence": 10.0,
            "sensor_silence": SENSOR_SILENCE_S,
            "arrival_allowance": ARRIVAL_ALLOWANCE_S,
            "confirm_time": CONFIRM_TIME_S,
            "clear_hold": CLEAR_HOLD_S,
            "scale": SCALE,
            "report_delay": REPORT_DELAY_S,
        }
        assert not (root / "layouts" / f"{RAILROAD_NAME}.settings.yaml").exists()
    finally:
        first.stop()
        # The row the first one left would say 10 whatever the next one read.
        witness.clear(SETTINGS)
        settle(witness)
        witness.close()

    witness, heard = watching(broker)
    second = App(broker, store)
    try:
        second.start()
        assert drained(
            witness,
            lambda: any(
                row.get("throttle_silence") == 10 for row in rows(heard, SETTINGS)
            ),
        ), "the next simulator never said the kept silence"
    finally:
        second.stop()
        witness.close()


def test_a_sensor_silence_a_person_sets_is_kept_and_said_by_the_next_simulator(
    broker: Broker, store: Store, root: Path
) -> None:
    """Written to `installation.yaml`, and the one a simulator started
    afterwards reads and says, as `layout` does (#1149)."""
    store.start()
    first = App(broker, store)
    witness, heard = watching(broker)
    try:
        first.start()
        assert drained(witness, lambda: rows(heard, SETTINGS) != []), "no settings"
        witness.publish(SETTINGS_WANTED, {"sensor_silence": 10})
        assert until((root / "installation.yaml").exists), "never kept"
        assert AssetStore(root).installation() == {
            "throttle_silence": THROTTLE_SILENCE_S,
            "sensor_silence": 10.0,
            "arrival_allowance": ARRIVAL_ALLOWANCE_S,
            "confirm_time": CONFIRM_TIME_S,
            "clear_hold": CLEAR_HOLD_S,
            "scale": SCALE,
            "report_delay": REPORT_DELAY_S,
        }
    finally:
        first.stop()
        # The row the first one left would say 10 whatever the next one read.
        witness.clear(SETTINGS)
        settle(witness)
        witness.close()

    witness, heard = watching(broker)
    second = App(broker, store)
    try:
        second.start()
        assert drained(
            witness,
            lambda: any(
                row.get("sensor_silence") == 10 for row in rows(heard, SETTINGS)
            ),
        ), "the next simulator never said the kept silence"
    finally:
        second.stop()
        witness.close()


def test_an_arrival_allowance_a_person_sets_is_kept_and_said_by_the_next_simulator(
    broker: Broker, store: Store, root: Path
) -> None:
    """Written to `installation.yaml`, and the one a simulator started
    afterwards reads and says, as `layout` does (#1188)."""
    store.start()
    first = App(broker, store)
    witness, heard = watching(broker)
    try:
        first.start()
        assert drained(witness, lambda: rows(heard, SETTINGS) != []), "no settings"
        witness.publish(SETTINGS_WANTED, {"arrival_allowance": 120})
        assert until((root / "installation.yaml").exists), "never kept"
        assert AssetStore(root).installation() == {
            "throttle_silence": THROTTLE_SILENCE_S,
            "sensor_silence": SENSOR_SILENCE_S,
            "arrival_allowance": 120.0,
            "confirm_time": CONFIRM_TIME_S,
            "clear_hold": CLEAR_HOLD_S,
            "scale": SCALE,
            "report_delay": REPORT_DELAY_S,
        }
    finally:
        first.stop()
        # The row the first one left would say 120 whatever the next one read.
        witness.clear(SETTINGS)
        settle(witness)
        witness.close()

    witness, heard = watching(broker)
    second = App(broker, store)
    try:
        second.start()
        assert drained(
            witness,
            lambda: any(
                row.get("arrival_allowance") == 120 for row in rows(heard, SETTINGS)
            ),
        ), "the next simulator never said the kept allowance"
    finally:
        second.stop()
        witness.close()


def test_a_confirm_time_and_clear_hold_a_person_sets_are_kept_and_said_by_the_next_simulator(
    broker: Broker, store: Store, root: Path
) -> None:
    """Written to `installation.yaml`, and the ones a simulator started
    afterwards reads and says, as `layout` does (rails49/.github#88)."""
    store.start()
    first = App(broker, store)
    witness, heard = watching(broker)
    try:
        first.start()
        assert drained(witness, lambda: rows(heard, SETTINGS) != []), "no settings"
        witness.publish(SETTINGS_WANTED, {"confirm_time": 2, "clear_hold": 0})
        assert until((root / "installation.yaml").exists), "never kept"
        assert AssetStore(root).installation() == {
            "throttle_silence": THROTTLE_SILENCE_S,
            "sensor_silence": SENSOR_SILENCE_S,
            "arrival_allowance": ARRIVAL_ALLOWANCE_S,
            "confirm_time": 2.0,
            "clear_hold": 0.0,
            "scale": SCALE,
            "report_delay": REPORT_DELAY_S,
        }
    finally:
        first.stop()
        # The row the first one left would say 2 whatever the next one read.
        witness.clear(SETTINGS)
        settle(witness)
        witness.close()

    witness, heard = watching(broker)
    second = App(broker, store)
    try:
        second.start()
        assert drained(
            witness,
            lambda: any(
                row.get("confirm_time") == 2 and row.get("clear_hold") == 0
                for row in rows(heard, SETTINGS)
            ),
        ), "the next simulator never said the kept confirm time and clear hold"
    finally:
        second.stop()
        witness.close()


def test_a_scale_a_person_sets_is_kept_and_said_by_the_next_simulator(
    broker: Broker, store: Store, root: Path
) -> None:
    """`N` where the installation keeps none; one set is written to
    `installation.yaml`, and the one a simulator started afterwards reads and
    says, as `layout` does (rails49/.github#90)."""
    store.start()
    first = App(broker, store)
    witness, heard = watching(broker)
    try:
        first.start()
        assert drained(witness, lambda: rows(heard, SETTINGS) != []), "no settings"
        assert rows(heard, SETTINGS)[0]["scale"] == "N"
        witness.publish(SETTINGS_WANTED, {"scale": "1"})
        assert until((root / "installation.yaml").exists), "never kept"
        assert AssetStore(root).installation() == {
            "throttle_silence": THROTTLE_SILENCE_S,
            "sensor_silence": SENSOR_SILENCE_S,
            "arrival_allowance": ARRIVAL_ALLOWANCE_S,
            "confirm_time": CONFIRM_TIME_S,
            "clear_hold": CLEAR_HOLD_S,
            "scale": "1",
            "report_delay": REPORT_DELAY_S,
        }
    finally:
        first.stop()
        # The row the first one left would say 1 whatever the next one read.
        witness.clear(SETTINGS)
        settle(witness)
        witness.close()

    witness, heard = watching(broker)
    second = App(broker, store)
    try:
        second.start()
        assert drained(
            witness,
            lambda: any(row.get("scale") == "1" for row in rows(heard, SETTINGS)),
        ), "the next simulator never said the kept scale"
    finally:
        second.stop()
        witness.close()


def test_a_throttle_silence_the_store_cannot_read_is_the_default(
    broker: Broker, store: Store, root: Path
) -> None:
    """Said, and run as none would be, as `layout` runs it (#1132)."""
    (root / "installation.yaml").write_text("throttle_silence: 1\n")
    store.start()
    said: list[str] = []
    app = App(broker, store, log=said.append)
    witness, heard = watching(broker)
    try:
        app.start()
        assert drained(witness, lambda: rows(heard, SETTINGS) != []), "no settings"
        assert rows(heard, SETTINGS)[0]["throttle_silence"] == THROTTLE_SILENCE_S
        assert any("installation's settings are the defaults" in line for line in said)
    finally:
        app.stop()
        witness.close()
