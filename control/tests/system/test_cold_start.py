"""Every app comes up alone, as a process, against an empty broker.

Each app's own suite calls its `serve` on a thread, which tests the app. This
tests the **deployment**: the command line a compose service runs, in a
process of its own started by nothing and depending on nothing, against a
real `mosquitto` on a free port with no store and no other app up (ADR-0059,
decision 5). What decays silently is exactly that — an app that quietly grows
an order it has to be started in still passes its own suite, because its suite
constructs whatever it needs first.

So each app is started with nothing there, left alone once it says it is
waiting, and only then given a store and named a railroad. **Named on the
bus**, as a running system names one: nothing on a command line does, the
binding of the layout interface starting on the railroad the store records and
every other app following its row (ADR-0072, decision 5), and a store that records none
— every one here — is a box whose apps stand until one is named. What it
owns is asserted from a client that connects
**after** it published: a row a late subscriber is handed is a retained row,
and being handed it is what a browser opened an hour into a run depends on
(ADR-0032, ADR-0059 decision 3). Nothing else is running, so everything the
broker holds is this app's, and the assertion is on the whole of it — an app
that leaves a row it does not own behind fails here.

A box whose store is **empty** is the same rule again and is here too: the
store comes up and answers, nothing seeds it, and an app whose railroad the
store has not got stands rather than exiting (#564). That was four of the six
containers in a restart loop on the first box ever booted against an empty
store.

Loading another railroad while the apps run is the other half of the same
rule and is `test_reload.py`.
"""

import shutil
import urllib.request
from collections.abc import Iterator
from json import loads
from pathlib import Path

import pytest
from rails49_testing.broker import Broker, until

from tc49.lib.loading import NO_RAILROAD
from tc49.lib.loading import RAILROAD as ROW
from tc49.lib.mqtt import MqttBus
from tests.apps import APPS, WINDOW_S, App, Process, Store
from tests.brokers import drained, settle
from tests.harness import ASSETS, catalogued

RAILROAD = "crossover-yard"
"""The railroad the store is given, where the apps that read documents read
theirs. Which one it is decides nothing here — what is under test is the
process — so it is the one the rest of the suite draws on."""

ALONE_S = 0.3
"""How long an app is left with no store and nothing else on the broker, once
it says it is waiting (`waiting`), before anything is asserted. Short, because
what this catches is an app that exits over something missing, and an exit
like that is immediate."""

GONE_S = 3.0
"""How long an app is given to end once its broker has restarted. The client
hears the connection drop at once, and the process ends about a second later,
when the client's network thread has finished its wait to reconnect
(`lib/mqtt.py`)."""

UP_S = 30.0
"""How long an app is given to publish, once it has everything. It covers the
store client's own backoff, which doubles from half a second
(`lib/documents.py`) and is the deployed one here. The retained window is the
one number of the deployment shortened, to `WINDOW_S` (`tests/apps.py`)."""


READING = tuple(app for app in APPS if app.store)
"""The apps that read documents, which are the ones that exited on a store
with no such railroad (#564)."""


def drawn(root: Path) -> None:
    """One railroad put in the store, as a person draws one: a drawing, a
    roster and the catalogue its cars name. Called on a root that is already
    being served as well as on one that is not — the store reads the
    documents off the disk as it is asked for them, which is what makes a box
    that draws its first railroad an hour after booting an ordinary one."""
    catalogued(root)
    (root / "layouts").mkdir(exist_ok=True)
    for suffix in ("drawing", "roster"):
        shutil.copy(
            ASSETS / "layouts" / f"{RAILROAD}.{suffix}.yaml",
            root / "layouts" / f"{RAILROAD}.{suffix}.yaml",
        )


def waiting(app: App, running: Process) -> None:
    """Until the app says it waits, or has ended: standing for a railroad to
    be named, or retrying a store that does not answer. What follows asserts
    it stays, and before this line it has not got that far."""
    assert until(
        lambda: not running.running
        or any(word in running.said() for word in ("standing", "retrying")),
        UP_S,
    ), f"'{app.name}' never said it was waiting:\n{running.said()}"


def name(app: App, running: Process, broker: Broker) -> None:
    """`RAILROAD` named to the app the way a running system names one
    (`App.naming`), by a client that is nobody and then leaves.

    An app that reads documents is named once it says it stands: the
    gesture a binding answers is an event, and one sent before the app is
    listening is gone. The app then says when it is up on the railroad,
    which is the one signal every app has."""
    if app.store:
        assert until(
            lambda: "standing" in running.said(), UP_S
        ), f"'{app.name}' never stood:\n{running.said()}"
    hand = MqttBus(port=broker.port)
    assert hand.wait_connected(), "the hand never reached the broker"
    topic, payload = app.naming(RAILROAD)
    hand.publish(topic, payload)
    assert until(
        lambda: f"up on '{RAILROAD}'" in running.said(), UP_S
    ), f"'{app.name}' never came up on '{RAILROAD}':\n{running.said()}"
    hand.close()


def standing_rows(app: App) -> dict[str, object]:
    """What an app leaves retained while it stands: the binding of the layout
    interface names no railroad on the row it writes, and every other app
    publishes nothing (#727)."""
    return {ROW: NO_RAILROAD} if app.answers else {}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """An installation with one railroad on it, as the store on the layout
    box holds one: a drawing, a roster and the catalogue its cars name."""
    root = tmp_path / "store"
    root.mkdir()
    drawn(root)
    return root


@pytest.fixture
def fresh(tmp_path: Path) -> Path:
    """A box that has done nothing but install: `scripts/deploy.sh` made the
    directory and nobody has drawn (docs/DEPLOY.md)."""
    root = tmp_path / "fresh"
    root.mkdir()
    return root


@pytest.fixture
def store(root: Path, tmp_path: Path) -> Iterator[Store]:
    serving = Store(root, tmp_path / "store.log")
    try:
        yield serving
    finally:
        serving.stop()


@pytest.mark.parametrize("app", APPS, ids=[app.name for app in APPS])
def test_an_app_comes_up_alone_and_leaves_its_rows_retained(
    app: App, broker: Broker, store: Store, tmp_path: Path
) -> None:
    """Started against nothing, it waits rather than exits; given what it
    reads and named a railroad, it publishes its own rows and nobody else's,
    and a client that arrives afterwards is handed them."""
    running: Process = app.process(broker, store, tmp_path, retained_s=WINDOW_S)
    running.start()
    try:
        # Nothing is up but the broker, and the app stays.
        waiting(app, running)
        assert not until(
            lambda: not running.running, ALONE_S
        ), f"'{app.name}' exited rather than waiting:\n{running.said()}"
        if app.store:
            store.start()
        name(app, running, broker)

        # A client that connects after it published, which is the only way to
        # tell a retained row from a message that happened to be in flight.
        late = MqttBus(port=broker.port)
        assert late.wait_connected(), "the witness never reached the broker"
        late.subscribe("tc49/#", lambda topic, payload: None)
        assert drained(
            late,
            lambda: set(app.rows) <= set(late.last_values),
            timeout=UP_S,
        ), f"'{app.name}' never published {sorted(app.rows)}:\n{running.said()}"

        # And nothing else: with no other app running, every row the broker
        # holds is this one's (ADR-0035) — or the row the railroad was named
        # on, which a binding wrote itself and a follower was handed.
        settle(late)
        owned = set(app.rows) | {ROW}
        assert (
            set(late.last_values) == owned
        ), f"'{app.name}' left a row it does not own"
        assert running.running, f"'{app.name}' stopped on its own:\n{running.said()}"
        late.close()
    finally:
        running.stop()


@pytest.mark.parametrize("app", APPS, ids=[app.name for app in APPS])
def test_an_app_ends_when_its_broker_restarts(
    app: App, broker: Broker, store: Store, tmp_path: Path
) -> None:
    """A broker that restarted holds none of the rows the app wrote, and a
    rejoined app republishes a row only when its value moves: on the box that
    left `tc49/layout/state/railroad` missing and every page waiting for the
    station (#1210). The app ends instead, and its container's restart brings
    it up cold, as `test_an_app_comes_up_alone_and_leaves_its_rows_retained`
    has it."""
    running: Process = app.process(broker, store, tmp_path, retained_s=WINDOW_S)
    running.start()
    try:
        if app.store:
            store.start()
        name(app, running, broker)

        broker.stop()
        broker.start()
        assert until(
            lambda: not running.running, GONE_S
        ), f"'{app.name}' rejoined a broker that holds none of its rows:\n{running.said()}"
        assert "lost, exiting" in running.said()
    finally:
        running.stop()


def test_the_stores_face_comes_up_on_an_empty_root(tmp_path: Path) -> None:
    """The store started the way the apps are, over a root with nothing in
    it: a fresh box, before anybody has drawn a railroad. It answers rather
    than refusing, which is what makes the editor the way a first railroad is
    drawn (#320)."""
    empty = tmp_path / "empty"
    empty.mkdir()
    serving = Store(empty, tmp_path / "store.log")
    serving.start()
    try:
        with urllib.request.urlopen(f"{serving.url}/drawings", timeout=5) as answer:
            listed = loads(answer.read())
        assert listed == {"drawings": []}
    finally:
        serving.stop()


@pytest.mark.parametrize("app", READING, ids=[app.name for app in READING])
def test_an_app_stands_on_a_box_whose_store_is_empty(
    app: App, broker: Broker, fresh: Path, tmp_path: Path
) -> None:
    """The defect (#564): started with a store holding no railroad and none
    recorded as loaded, an app stays up and says so, and the railroad drawn
    afterwards is what it is built on.

    This is the out-of-box command line and not a case invented for the
    suite: no command line names a railroad, and a box that has done nothing
    but install records none (ADR-0072, decision 5). What it used to do is
    exit 1 on the store's 404 and be restarted for ever, on a box in exactly
    the state `docs/DEPLOY.md` calls ordinary.
    """
    serving = Store(fresh, tmp_path / "store.log")
    serving.start()
    running: Process = app.process(broker, serving, tmp_path, retained_s=WINDOW_S)
    running.start()
    try:
        waiting(app, running)
        assert not until(
            lambda: not running.running, ALONE_S
        ), f"'{app.name}' exited over an empty store:\n{running.said()}"
        late = MqttBus(port=broker.port)
        assert late.wait_connected(), "the witness never reached the broker"
        late.subscribe("tc49/#", lambda topic, payload: None)
        settle(late)
        assert {
            topic: payload.get("name") for topic, payload in late.last_values.items()
        } == standing_rows(app), f"'{app.name}' published standing"
        assert "standing" in running.said(), (
            f"'{app.name}' did not say it was waiting for a railroad:"
            f"\n{running.said()}"
        )

        # A person draws one and loads it, which is the whole of what a box
        # with an empty store is waiting for (ADR-0060).
        drawn(fresh)
        topic, payload = app.naming(RAILROAD)
        late.publish(topic, payload)

        assert drained(
            late,
            lambda: set(app.rows) <= set(late.last_values),
            timeout=UP_S,
        ), f"'{app.name}' never came up on the railroad drawn:\n{running.said()}"
        if app.answers:
            assert drained(
                late,
                lambda: late.last_values[ROW].get("name") == RAILROAD,
                timeout=UP_S,
            ), f"'{app.name}' never named the railroad drawn on the row"
        assert running.running, f"'{app.name}' stopped on its own:\n{running.said()}"
        late.close()
    finally:
        running.stop()
        serving.stop()
