"""Another railroad is loaded while the apps run, and each reaches the same
state a second time (ADR-0060).

The apps are not restarted. A person publishes `tc49/layout/railroad_wanted`,
the binding of the layout interface that is running answers it — that being
the one app bound to a railroad, and the writer of the row — and
`tc49/layout/state/railroad` moves. Every other app follows the **state** row
and never the gesture, so the scheduler and the dispatcher are
driven here by moving the row directly and the two bindings by the gesture,
each the way a running system reaches it.

Whichever way it arrives: the app built on the railroad that is leaving stops
answering, the retained rows it owns are **cleared**, and it is built again on
the new one. Asserting that new rows appeared is not enough — a stale row for
a block or an address the new railroad does not have is exactly the failure
the reload introduces, is invisible to a cold-start check, and is what a page
opened afterwards reads. So the whole retained picture is read back and the
railroad that left may not be named anywhere in it.

Processes again rather than threads, for the reason `test_cold_start.py`
gives: what a container does when the row moves is what is under test, and
the sentence each app prints when it is up on the new railroad is how a test
knows the reload has finished.

The one thing here that is not a process is the publisher of `tc49/layout/sensor`:
there is none to start, and what it stands in for is the rule ADR-0063 states
— the names it publishes its sensors under are the drawing's, so it follows
the row like every other app that reads the store.
"""

import json
import shutil
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from rails49_testing.broker import Broker, until

from tc49.lib.bus import Payload
from tc49.lib.inventory import OFF, ON
from tc49.lib.loading import Loaded
from tc49.lib.mqtt import MqttBus
from tc49.store import AssetStore
from tests.apps import APPS, WINDOW_S, App, Process, Store
from tests.brokers import drained, settle
from tests.harness import ASSETS, catalogued

WAS = "crossover-yard"
NOW = "single-track-meet"
"""Two railroads that share no block name, which is what makes a row left
over from the first legible in the second. Both are the committed fixtures:
what is under test is the reload and not the drawing."""

RAILROAD = "tc49/layout/state/railroad"
WANTED = "tc49/layout/railroad_wanted"
POWER = "tc49/layout/state/power"

MISSING = "no-such-railroad"
"""A name the store does not list. Nothing derives from it and nothing ever
will: what it is for is the refusal (ADR-0050)."""

WAS_BLOCKS = ("yard_w", "yard_e", "up_w", "up_e", "dn_w", "dn_e")
"""Every block of the railroad that leaves. None of them is a block of the
one that arrives, so a retained picture naming one of these is a picture with
a stale row in it."""

WAS_TRAIN = "freight_1"
NOW_TRAIN = "runner"

WATCHED = "loop_up"
"""A block of the railroad that arrives, whose sensor at one end the hardware
knows by a name of its own."""

KNOWN_AS = "LS322"
"""What that hardware calls that sensor: a string of the system's making,
which is why the drawing carries it and the topic does not (ADR-0063)."""

ENDS = ("A", "B")
"""A block's two ends. Written out here rather than read off the drawing: a
publisher subscribes a sensor per end whatever the document says, the document
naming only the ends the hardware calls something else."""

UP_S = 30.0
"""How long a reload is given: the app reads two documents off the store,
waits out its own window for the rows the broker holds, and builds. Generous
because a failure here is asserted on the log rather than waited for."""

PRESS_S = 3.0
"""How long one gesture on `tc49/layout/railroad_wanted` is given to be taken
before it is sent again: well over the window an app waits for the rows it
owns on a reload (`WINDOW_S`), so that a gesture that landed is not followed
by another."""

STALE_TRACTION = "tc49/layout/state/wanted/traction/17"
"""A desired speed for an address neither railroad's roster has, as a
previous railroad's would be — the row nothing republishes and nothing else
drops."""


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """An installation with both railroads on it: one loaded, one to load,
    which is the state a person picking from the band is in (ADR-0060)."""
    root = tmp_path / "store"
    root.mkdir()
    catalogued(root)
    (root / "layouts").mkdir()
    for railroad in (WAS, NOW):
        for suffix in ("drawing", "roster"):
            shutil.copy(
                ASSETS / "layouts" / f"{railroad}.{suffix}.yaml",
                root / "layouts" / f"{railroad}.{suffix}.yaml",
            )
    return root


@pytest.fixture
def store(root: Path, tmp_path: Path) -> Iterator[Store]:
    serving = Store(root, tmp_path / "store.log")
    serving.start()
    try:
        yield serving
    finally:
        serving.stop()


def named(app: str) -> App:
    """One of the six by name, so a test reads as the app it is about."""
    return next(one for one in APPS if one.name == app)


def started(app: str, broker: Broker, store: Store, tmp_path: Path) -> Process:
    """The app up on the railroad that is about to leave.

    Started on none, as a compose service starts it — nothing on a command
    line names a railroad, and this store records none (ADR-0072, decision
    5) — and named `WAS` the way a running system names one (`names`)."""
    running = named(app).process(broker, store, tmp_path, retained_s=WINDOW_S)
    running.start()
    try:
        writing = hand(broker)
        names(writing, app, running)
        up_on(running, WAS)
        writing.close()
    except AssertionError:
        running.stop()
        raise
    return running


def names(writing: MqttBus, app: str, running: Process) -> None:
    """`WAS` named to an app started on none: the gesture to a binding, once
    it says it stands, and the row to a follower."""
    one = named(app)
    if one.answers:
        assert until(
            lambda: "standing" in running.said(), UP_S
        ), f"it never stood:\n{running.said()}"
    topic, payload = one.naming(WAS)
    writing.publish(topic, payload)


def hand(broker: Broker) -> MqttBus:
    """A client that is nobody: a page, another app, a person with a shell.
    Nothing here says who published, and no app asks (BUS.md, rule 4)."""
    bus = MqttBus(port=broker.port)
    assert bus.wait_connected(), "the hand never reached the broker"
    return bus


def load(bus: MqttBus, railroad: str) -> None:
    """The row that says which railroad this broker runs, moved. Retained, as
    every state row is, so an app that is restarted afterwards comes up on
    the railroad the row names.

    This is how the **followers** are driven: the scheduler and the
    dispatcher, which watch the row and never the gesture behind it. The
    binding of the layout interface that is running is the row's writer and
    answers `railroad_wanted` instead, so it is driven by `pick` below
    (ADR-0060)."""
    bus.publish(RAILROAD, {"name": railroad, "built": True})


def pick(bus: MqttBus, railroad: str) -> None:
    """The gesture a person makes: the railroad they want, on the topic the
    binding of the layout interface answers. An event and not a row — nothing
    hands it over a second time, and the state row moves only where the app
    that owns it takes this (ADR-0060)."""
    bus.publish(WANTED, {"railroad": railroad})


def picks(bus: MqttBus, railroad: str, running: Process) -> None:
    """The gesture, said again until the app takes it, and then waited out
    until the app is up on the railroad it names.

    For the case where the supply the gesture is conditional on was written
    by this same hand a moment earlier: the two are different topics, and the
    bus orders nothing between two topics (ADR-0008), so a gesture that
    arrived first is a gesture read against the rails as they were. A person
    whose load was refused asks again, and that is the whole of what this
    does. Each press is given `PRESS_S` to be taken before the next,
    because a press naming the railroad already loaded builds it again
    (#688): one that landed after the first was taken would be a second
    reload.
    """
    loading = f"loading '{railroad}'"
    up = f"up on '{railroad}'"
    taken = running.said().count(loading)
    was_up = running.said().count(up)

    def pressed() -> bool:
        pick(bus, railroad)
        return until(lambda: running.said().count(loading) > taken, PRESS_S)

    assert until(pressed, UP_S), f"it never took '{railroad}':\n{running.said()}"
    assert until(
        lambda: running.said().count(up) > was_up, UP_S
    ), f"it never came up on '{railroad}':\n{running.said()}"


def dark(bus: MqttBus) -> None:
    """Wait until the supply reads `off`, which is the precondition on the
    gesture (ADR-0060). Either binding of the layout interface writes it from
    its constructor — the railroad comes up dark (ADR-0070) — so what this
    waits for is the broker holding it, and a gesture published afterwards
    reaches that app behind the echo of its own row."""
    bus.subscribe(POWER, lambda topic, payload: None)
    assert until(
        lambda: bus.last_values.get(POWER, {}).get("power") == OFF, UP_S
    ), "the rails never read dead"


def up_on(running: Process, railroad: str) -> None:
    """Wait until the app says it is up on `railroad`. The log line rather
    than a row, because it is the one signal every app has, and because it says the rebuild is finished rather than
    started."""
    assert until(
        lambda: f"up on '{railroad}'" in running.said(), UP_S
    ), f"it never came up on '{railroad}':\n{running.said()}"


WITNESSED = "tc49/test/witnessed"
"""An event the witness below publishes to itself once it has subscribed. No
app reads it, and being an event the broker keeps none of it."""


def picture(broker: Broker) -> dict[str, Payload]:
    """Everything the broker holds, as a client that connects now is handed
    it: the whole retained state of the railroad, which is what a page opened
    after the reload reads (ADR-0032).

    The broker sends the retained values as it acknowledges the
    subscription, and handles one client's packets in order, so the event
    published after the acknowledgement comes back behind the last of them."""
    late = MqttBus(port=broker.port)
    assert late.wait_connected(), "the witness never reached the broker"
    heard: list[str] = []
    late.subscribe("tc49/#", lambda topic, payload: heard.append(topic))
    late.publish(WITNESSED, {})
    assert drained(late, lambda: WITNESSED in heard), "the witness never heard itself"
    held = late.last_values
    late.close()
    return held


def no_trace_of_the_old_railroad(held: dict[str, Payload]) -> None:
    """No row and no payload names a block of the railroad that left. The
    whole picture and not the rows one app owns: a stale row is stale
    wherever it is, and the point of the check is that nothing has to know
    where to look (ADR-0060)."""
    written = json.dumps({topic: held[topic] for topic in sorted(held)})
    left = sorted(
        block
        for block in WAS_BLOCKS
        if f'"{block}' in written or f"/{block}" in written
    )
    assert not left, f"the picture still names {left} of '{WAS}':\n{written}"


def knows(root: Path, railroad: str, block: str, end: str, name: str) -> None:
    """The drawing says what the hardware calls the sensor at one block end
    (ADR-0063), written into the installation this test made.

    The committed fixtures say nothing, every end of them being watched under
    the string the topic uses, and a default is not enough to catch a
    publisher that computes the names instead of reading them.
    """
    path = root / "layouts" / f"{railroad}.drawing.yaml"
    doc = cast(dict[str, Any], yaml.safe_load(path.read_text()))
    doc["symbols"][block]["sensors"] = {end: name}
    path.write_text(yaml.safe_dump(doc, sort_keys=False))


class Watching:
    """A publisher of `tc49/layout/sensor`: the name the hardware knows each block
    end's sensor by, read off the drawing in the store, and the follower every
    app that reads the store has (ADR-0063, ADR-0060).

    On this thread rather than in a process, unlike every app in this file:
    no such app exists to start, ADR-0063 stating the rule one will be built
    to. The two pieces that carry the rule are the deployed ones —
    `lib/loading.py`'s follower, and a read over the same CRUD contract every
    other app reads the store through — so what stands in is the publishing
    and not the following.
    """

    def __init__(self, url: str, railroad: str) -> None:
        self._url = url.rstrip("/")
        self._loaded = Loaded(railroad)
        self.names: dict[str, str] = {}

    def build(self, bus: MqttBus) -> None:
        """Up on the railroad named: the follower subscribed afresh and the
        names read again. A cold start and a reload are the same thing here,
        which is what makes the names right on either."""
        self._loaded.follow(bus)
        self.names = self._read(self._loaded.name)

    def turn(self, bus: MqttBus) -> bool:
        """One turn of the loop such an app runs, and whether it rebuilt on
        this one. The row is read between two turns rather than inside the
        handler, for the reason `lib/loading.py` gives."""
        if not self._loaded.moved:
            return False
        self.build(bus)
        return True

    def _read(self, railroad: str) -> dict[str, str]:
        """Every block end of `railroad` and the name to subscribe its sensor
        under, `<block>.<end>` unless the drawing says otherwise.

        `GET /drawings/<name>`, the document itself: the name is the
        drawing's and reaches no derived layout. Read here as a translator
        must read it, which is over the store's face and importing no app
        (ADR-0013).
        """
        where = f"{self._url}/drawings/{railroad}"
        with urllib.request.urlopen(where, timeout=5) as answer:
            doc = cast(dict[str, Any], json.load(answer))
        names: dict[str, str] = {}
        for block, spec in cast(dict[str, Any], doc["symbols"]).items():
            if spec.get("kind") != "block":
                continue
            written = cast(dict[str, Any], spec.get("sensors") or {})
            for end in ENDS:
                names[f"{block}.{end}"] = str(written.get(end, f"{block}.{end}"))
        return names


def test_the_scheduler_clears_the_facing_it_held_and_rebuilds(
    broker: Broker, store: Store, tmp_path: Path
) -> None:
    """The facing is the scheduler's whole retained state, and it is keyed by
    train and by block end. A rebuild alone would **adopt** it — that is what
    a restart under a running railroad is for (#123) — so a reload that only
    rebuilt would carry a departure end of the old railroad into the new
    one."""
    running = started("scheduler", broker, store, tmp_path)
    try:
        writing = hand(broker)
        writing.publish(
            "tc49/schedule/state/facing",
            {"facing": {WAS_TRAIN: "yard_w.A-to-B"}, "leading": {WAS_TRAIN: "head"}},
        )
        assert until(lambda: "tc49/schedule/state/facing" in writing.last_values)

        load(writing, NOW)
        up_on(running, NOW)

        held = picture(broker)
        assert held["tc49/schedule/state/facing"]["facing"] == {}
        assert held["tc49/schedule/state/exhausted"]["exhausted"] is True
        no_trace_of_the_old_railroad(held)

        # And it is the new railroad's scheduler: a train only the new one
        # has, placed on a block only the new one has, is answered.
        writing.publish(
            "tc49/dispatch/train_placed", {"train": NOW_TRAIN, "block": "west_1"}
        )
        assert until(
            lambda: picture(broker)["tc49/schedule/state/facing"]["facing"] != {}, UP_S
        ), f"it did not come up on '{NOW}':\n{running.said()}"
        writing.close()
    finally:
        running.stop()


def test_the_dispatcher_clears_the_picture_it_held_and_rebuilds(
    broker: Broker, store: Store, tmp_path: Path
) -> None:
    """The allocation is the run's whole picture, keyed by train and by
    block, and a rebuild adopts it (#123). After a reload no train is placed:
    a person puts them back through the stock view, the same path as a
    railroad opened for the first time (ADR-0060).

    What this catches is an app that ignores the row. It does not separately
    catch one that rebuilds without clearing, and cannot: adoption is checked
    against the new railroad's layout and roster, so a train standing in a
    block that railroad does not have is dropped on the way in either way.
    The clearing still happens — it is what makes the picture right for the
    apps whose rows are not checked like this, and the scheduler's facing
    below is one of them.
    """
    running = started("dispatcher", broker, store, tmp_path)
    try:
        writing = hand(broker)
        writing.publish(
            "tc49/dispatch/state/allocation",
            {
                "trains": {WAS_TRAIN: "yard_w"},
                "crossing": {},
                "occupied": {},
                "locks": {"yard_w": WAS_TRAIN},
                "requests": [],
            },
        )
        assert until(lambda: "tc49/dispatch/state/allocation" in writing.last_values)

        load(writing, NOW)
        up_on(running, NOW)

        held = picture(broker)
        allocation = held["tc49/dispatch/state/allocation"]
        assert (allocation["trains"], allocation["locks"]) == ({}, {})
        assert held["tc49/dispatch/state/moving"]["moving"] is False
        # Every signalled end is the new railroad's, which is the rebuild.
        signalled = held["tc49/dispatch/state/aspects"]["aspects"]
        assert signalled, "no aspects: it did not rebuild"
        no_trace_of_the_old_railroad(held)
        writing.close()
    finally:
        running.stop()


def test_the_layout_interface_answers_the_gesture_and_rebuilds(
    broker: Broker, store: Store, tmp_path: Path
) -> None:
    """This app **answers** `tc49/layout/railroad_wanted` where the scheduler
    and the dispatcher follow the row it writes: it is the one app
    bound to a railroad, so a person's `railroad_wanted` is what moves
    `state/railroad` and nothing else is (ADR-0060).

    One gesture is enough. It is an event and nothing hands it over a second
    time, so the app is subscribed to it before its own opening rows go out;
    a press landing in that instant would simply be gone.

    The desired rows are one per address, and the address is the old
    railroad's wiring: a speed for a locomotive the new railroad does not
    have is a row nothing republishes and nothing else drops. Zeroing is not
    clearing — a zeroed row is still a row, keyed to an address that is not
    there."""
    running = started("layout", broker, store, tmp_path)
    try:
        writing = hand(broker)
        writing.publish(STALE_TRACTION, {"addr": "17", "speed": 0.5})
        assert until(lambda: STALE_TRACTION in writing.last_values)
        dark(writing)

        pick(writing, NOW)
        up_on(running, NOW)

        held = picture(broker)
        assert STALE_TRACTION not in held, "the desired speed survived the reload"
        assert held[RAILROAD]["name"] == NOW
        assert held["tc49/layout/state/wanted/track"]["power"] == OFF
        assert held["tc49/layout/state/driving"]["driving"] == "manual"
        assert held["tc49/layout/state/taken"]["taken"] == {}
        no_trace_of_the_old_railroad(held)
        writing.close()
    finally:
        running.stop()


def test_a_gesture_while_the_rails_have_power_changes_nothing(
    broker: Broker, store: Store, tmp_path: Path
) -> None:
    """Track power off is the precondition, and it is read off the one
    retained row rather than orchestrated: nothing here commands a shutdown,
    and this app never writes `off` of its own accord (ADR-0060, ADR-0051).

    With the power on a train already under a committed route keeps rolling
    and a turnout can still throw, which is what a reload must not happen
    under — so the gesture is dropped and the state row is unmoved. The
    supply is written by a hand here because what folds it on a running
    railroad is the hardware, and there is none (ADR-0043)."""
    running = started("layout", broker, store, tmp_path)
    try:
        writing = hand(broker)
        dark(writing)
        writing.publish("tc49/layout/state/device/track", {"power": ON, "reason": ""})
        assert until(
            lambda: writing.last_values.get(POWER, {}).get("power") == ON, UP_S
        ), "the rails never came alive"

        pick(writing, NOW)
        settle(writing)

        held = picture(broker)
        assert held[RAILROAD]["name"] == WAS, "it loaded a railroad under a live track"
        assert f"up on '{NOW}'" not in running.said(), running.said()
        assert running.running, f"the layout interface stopped:\n{running.said()}"
        writing.close()
    finally:
        running.stop()


def test_a_railroad_the_store_does_not_have_is_refused(
    broker: Broker, store: Store, tmp_path: Path
) -> None:
    """An app with nothing to run on is worse than one still running the
    railroad it had (ADR-0050), so a name the store cannot answer for is said
    on stderr and the running railroad stands.

    And the gesture is still answered afterwards: it is an event, so there is
    no row standing to be attempted, refused and attempted again — the app
    forgets the refusal and the next press is taken."""
    running = started("layout", broker, store, tmp_path)
    try:
        writing = hand(broker)
        dark(writing)

        pick(writing, MISSING)
        assert until(lambda: f"'{MISSING}':" in running.said(), UP_S), running.said()
        # Up on the same railroad a second time: the rows it owns went with
        # the railroad it was leaving, `state/railroad` among them, so the
        # picture below is read after they have been written again.
        assert until(
            lambda: running.said().count(f"up on '{WAS}'") == 2, UP_S
        ), running.said()

        assert picture(broker)[RAILROAD]["name"] == WAS
        picks(writing, NOW, running)
        assert picture(broker)[RAILROAD]["name"] == NOW
        writing.close()
    finally:
        running.stop()


def test_the_simulator_stands_in_for_the_new_railroads_steel(
    broker: Broker, store: Store, tmp_path: Path
) -> None:
    """This binding's steel is the drawing it was built from, so another
    railroad is another simulator (ADR-0030). Both its rows are republished
    rather than left, so what this catches is an app that ignores the gesture
    and not one that fails to clear — this app owns no row keyed by anything
    the old railroad had.

    It answers the gesture with the rails dead, as the layout interface does
    (ADR-0070, decision 5), and the binding built on the new railroad comes
    up dark again."""
    running = started("simulator", broker, store, tmp_path)
    try:
        writing = hand(broker)
        dark(writing)

        picks(writing, NOW, running)

        held = picture(broker)
        assert held[RAILROAD]["name"] == NOW
        assert held[POWER]["power"] == OFF, "the rebuilt binding came up live"
        no_trace_of_the_old_railroad(held)
        writing.close()
    finally:
        running.stop()


def test_the_simulator_drops_the_gesture_while_its_rails_have_power(
    broker: Broker, store: Store, tmp_path: Path
) -> None:
    """The precondition binds every binding (ADR-0070, decision 5): with the
    power on a railroad loaded under a moving train would be loaded under it,
    so the gesture is dropped and the state row is unmoved. The supply is a
    press here, which this binding answers as the layout interface does."""
    running = started("simulator", broker, store, tmp_path)
    try:
        writing = hand(broker)
        dark(writing)
        writing.publish("tc49/layout/power_wanted", {"power": ON})
        assert until(
            lambda: writing.last_values.get(POWER, {}).get("power") == ON, UP_S
        ), "the simulated rails never came alive"

        pick(writing, NOW)
        settle(writing)

        held = picture(broker)
        assert held[RAILROAD]["name"] == WAS, "it loaded a railroad under a live track"
        assert f"up on '{NOW}'" not in running.said(), running.said()
        assert running.running, f"the simulator stopped:\n{running.said()}"
        writing.close()
    finally:
        running.stop()


def test_a_publisher_that_reads_the_store_builds_its_sensor_names_again(
    broker: Broker, root: Path, store: Store
) -> None:
    """The names a sensor publisher subscribes its hardware under are a
    railroad's, so it follows `state/railroad` like every other app that reads
    the store: on a reload it reads the new railroad's drawing and holds no
    name of the old one (ADR-0063, ADR-0060).

    The topic it would publish on does not move — `<block>.<end>` on every
    railroad — so what a reload changes is which ends there are and what the
    hardware calls the sensor at each, and both are read from the store rather
    than computed. The name written into the drawing below is what tells the
    two apart.
    """
    knows(root, NOW, WATCHED, "A", KNOWN_AS)
    writing = hand(broker)
    watching = Watching(store.url, WAS)
    watching.build(writing)
    assert watching.names["yard_w.A"] == "yard_w.A", "it read the wrong railroad"

    load(writing, NOW)
    assert drained(
        writing, lambda: watching.turn(writing), UP_S
    ), "it never followed the row"

    assert watching.names[f"{WATCHED}.A"] == KNOWN_AS, "it did not read the drawing"
    assert watching.names[f"{WATCHED}.B"] == f"{WATCHED}.B"
    left = sorted(name for name in watching.names if name.split(".")[0] in WAS_BLOCKS)
    assert not left, f"it still watches {left} of '{WAS}'"
    writing.close()


# --- the railroad already loaded, built again (#688) ------------------------


@pytest.mark.parametrize("app", ["scheduler", "dispatcher", "curves"])
def test_a_follower_rebuilds_the_railroad_built_again(
    app: str, broker: Broker, store: Store, tmp_path: Path
) -> None:
    """After a restore the binding of the layout interface builds the loaded
    railroad again from the store, and its row carries a new stamp. Every app
    following the row rebuilds on that, so the dispatcher routes over the
    drawing the store now holds.

    And only on that: the row the broker hands over again on every
    subscription a rebuild makes carries the stamp it had, and an app that
    rebuilt on it would rebuild for ever. A rebuild says `loading` once the
    window has passed, before it is up again, so half a second is past the
    0.2 s window of the one that would start."""
    running = started(app, broker, store, tmp_path)
    try:
        writing = hand(broker)
        settle(writing)
        assert f"loading '{WAS}'" not in running.said(), running.said()
        assert running.said().count(f"up on '{WAS}'") == 1, running.said()

        load(writing, WAS)
        assert until(
            lambda: running.said().count(f"up on '{WAS}'") == 2, UP_S
        ), running.said()

        settle(writing)
        assert running.said().count(f"loading '{WAS}'") == 1, running.said()
        assert running.said().count(f"up on '{WAS}'") == 2, running.said()
        assert running.running, f"the {app} stopped:\n{running.said()}"
        writing.close()
    finally:
        running.stop()


@pytest.mark.parametrize("app", ["layout", "simulator"])
def test_the_railroad_already_loaded_is_built_again_when_named(
    app: str, broker: Broker, store: Store, tmp_path: Path
) -> None:
    """Naming the railroad that is loaded means "run what the store holds",
    under the same precondition as naming another: the binding builds it
    again and republishes its row with a new stamp, which is what every app
    following the row rebuilds on (#688)."""
    running = started(app, broker, store, tmp_path)
    try:
        writing = hand(broker)
        dark(writing)
        before = picture(broker)[RAILROAD]

        picks(writing, WAS, running)

        after = picture(broker)[RAILROAD]
        assert after["name"] == WAS
        assert after["at"] != before["at"], "the row was not published again"
        writing.close()
    finally:
        running.stop()


@pytest.mark.parametrize("app", ["layout", "simulator"])
def test_a_binding_started_again_with_no_railroad_named_comes_up_on_the_one_loaded(
    app: str, root: Path, broker: Broker, store: Store, tmp_path: Path
) -> None:
    """A box comes back on the railroad its rails were built to (ADR-0072,
    decision 5): the binding records each railroad it is built on in the
    store, and a binding started again — nothing on its command line naming
    one — starts on what the store records.

    The record and not the row: the broker still holds the row the stopped
    binding left, so what shows the restarted one read the store is its own
    log line and a row published again under a new stamp."""
    running = started(app, broker, store, tmp_path)
    try:
        writing = hand(broker)
        dark(writing)
        picks(writing, NOW, running)
        writing.close()
    finally:
        running.stop()
    assert AssetStore(root).loaded() == NOW, "the load was not recorded"
    left = picture(broker)[RAILROAD]

    again = named(app).process(broker, store, tmp_path, retained_s=WINDOW_S)
    again.start()
    try:
        up_on(again, NOW)
        back = picture(broker)[RAILROAD]
        assert back["name"] == NOW
        assert back["at"] != left["at"], "the row was not published again"
    finally:
        again.stop()


RENAMED = {"yard_w": "siding_w", "yard_e": "siding_e"}
"""What a restore made of the two yards in the store's drawing of the
railroad that is running: blocks no build of it had before, so an app built
again from the store names them and one still running what it read does
not."""


def restored(root: Path, railroad: str) -> None:
    """The store's drawing of `railroad` changed under the running apps, as a
    restore changes it: written into the installation's files, which the
    store reads on every `get`, and announced to nobody (#696).

    Blocks renamed everywhere the drawing says them — the symbol, its
    connections, its terminal — so the drawing still derives."""
    path = root / "layouts" / f"{railroad}.drawing.yaml"
    text = path.read_text()
    for was, now in RENAMED.items():
        text = text.replace(was, now)
    path.write_text(text)


def asked(log: Path, railroad: str) -> int:
    """How many times the store has been asked for `railroad`'s layout: its
    access log, which is the one witness the two bindings leave of having
    read the store (BaseHTTPRequestHandler, one line a request)."""
    return log.read_text(errors="replace").count(f"GET /layouts/{railroad} ")


@pytest.mark.parametrize("app", ["scheduler", "dispatcher", "layout", "simulator"])
def test_the_railroad_built_again_is_the_one_the_store_now_holds(
    app: str, root: Path, broker: Broker, store: Store, tmp_path: Path
) -> None:
    """The point of building the loaded railroad again: after a restore the
    store holds another drawing under the same name, and every app that reads
    the store reads that one rather than routing over the drawing it was
    built from (#696).

    Each app the way a running system reaches it — a follower by the row the
    binding republishes with a new stamp, a binding by the gesture with the
    rails dead — and each shows what it read where it can: the dispatcher's
    aspects and the scheduler's drags are keyed by block end, and the two
    bindings, which retain nothing keyed by a block, by asking the store."""
    running = started(app, broker, store, tmp_path)
    try:
        writing = hand(broker)
        before = asked(tmp_path / "store.log", WAS)
        restored(root, WAS)

        if named(app).answers:
            dark(writing)
            picks(writing, WAS, running)
        else:
            load(writing, WAS)
            assert until(
                lambda: running.said().count(f"up on '{WAS}'") == 2, UP_S
            ), running.said()
            load(writing, WAS)
            assert until(
                lambda: running.said().count(f"up on '{WAS}'") == 3, UP_S
            ), running.said()

        assert asked(tmp_path / "store.log", WAS) > before, "it never asked the store"
        if app == "dispatcher":
            signalled = picture(broker)["tc49/dispatch/state/aspects"]["aspects"]
            assert "siding_w.B" in signalled, f"it routes the old drawing: {signalled}"
            assert "yard_w.B" not in signalled, f"it kept the old drawing: {signalled}"
        if app == "scheduler":
            # Placed from off the layout, facing B-to-A: its nose at
            # `siding_e.A`, the one end a connection holds. A drag departs by
            # that end, where a scheduler that knows no such block departs it
            # by the other.
            submitted: list[Payload] = []
            writing.subscribe(
                "tc49/dispatch/request_submitted",
                lambda _topic, payload: submitted.append(payload),
            )
            settle(writing)
            writing.publish("tc49/dispatch/train_removed", {"train": WAS_TRAIN})
            writing.publish(
                "tc49/dispatch/train_placed", {"train": WAS_TRAIN, "block": "siding_e"}
            )
            writing.publish(
                "tc49/schedule/request_wanted",
                {"train": WAS_TRAIN, "dest": ["siding_w.B"]},
            )
            assert drained(writing, lambda: submitted != [], UP_S), running.said()
            assert (
                submitted[-1]["depart"] == "siding_e.A"
            ), f"it does not know 'siding_e': {submitted}\n{running.said()}"
        writing.close()
    finally:
        running.stop()


ALLOCATION = "tc49/dispatch/state/allocation"
FACING = "tc49/schedule/state/facing"


class Placed:
    """The layout interface, the scheduler and the dispatcher up on `WAS`,
    with the rails dead and `WAS_TRAIN` placed by a person in `yard_w`: what
    a railroad looks like when a restore or a saved edit is about to name it
    again (ADR-0071).

    The three start together, as compose starts them: the two followers
    stand until the binding is named `WAS` and writes the row."""

    def __init__(self, broker: Broker, store: Store, tmp_path: Path) -> None:
        self.broker = broker
        self.apps = {
            app: named(app).process(broker, store, tmp_path, retained_s=WINDOW_S)
            for app in ("layout", "scheduler", "dispatcher")
        }
        for running in self.apps.values():
            running.start()
        self.hand = hand(broker)
        try:
            names(self.hand, "layout", self.apps["layout"])
            for running in self.apps.values():
                up_on(running, WAS)
        except AssertionError:
            self.stop()
            raise
        dark(self.hand)
        self.hand.publish(
            "tc49/dispatch/placement_wanted", {"train": WAS_TRAIN, "block": "yard_w"}
        )
        assert until(
            lambda: self.facing() != {} and self.placed() != {}, UP_S
        ), "the placement never landed"
        self.facing_before = self.facing()

    def placed(self) -> dict[str, Any]:
        return dict(picture(self.broker)[ALLOCATION]["trains"])

    def facing(self) -> dict[str, Any]:
        return dict(picture(self.broker).get(FACING, {}).get("facing", {}))

    def rebuilt(self, railroad: str) -> None:
        """`railroad` picked, and every one of the three up on it again."""
        before = {
            name: running.said().count(f"up on '{railroad}'")
            for name, running in self.apps.items()
        }
        picks(self.hand, railroad, self.apps["layout"])
        for name in ("scheduler", "dispatcher"):
            running, was = self.apps[name], before[name]

            def again(running: Process = running, was: int = was) -> bool:
                return running.said().count(f"up on '{railroad}'") > was

            assert until(again, UP_S), f"the {name} never rebuilt:\n{running.said()}"

    def stop(self) -> None:
        self.hand.close()
        for running in self.apps.values():
            running.stop()


@pytest.fixture
def placed(broker: Broker, store: Store, tmp_path: Path) -> Iterator[Placed]:
    railroad = Placed(broker, store, tmp_path)
    try:
        yield railroad
    finally:
        railroad.stop()


def test_a_rebuild_under_the_same_name_keeps_the_placement(placed: Placed) -> None:
    """With track power off a restore or a saved edit changes the drawing
    and not the track, so every train stands where it stood (ADR-0071): the
    dispatcher keeps it placed with nothing moving, and the scheduler keeps the
    way it faces. Where the layout interface keeps it reaches no row, so
    `tests/layout/test_main.py` reads it off the object."""
    placed.rebuilt(WAS)

    assert placed.placed() == {WAS_TRAIN: "yard_w"}
    assert picture(placed.broker)["tc49/dispatch/state/moving"]["moving"] is False
    assert placed.facing() == placed.facing_before


def test_loading_another_railroad_places_nothing(placed: Placed) -> None:
    """A block's name in one railroad says nothing about the steel of
    another (ADR-0071, decision 2)."""
    placed.rebuilt(NOW)

    assert placed.placed() == {}
    assert placed.facing() == {}


UNFIT = "tc49/dispatch/state/unfit"


def unfit(broker: Broker) -> list[Any]:
    """The trains the dispatcher says the last rebuild took off (#709)."""
    return list(picture(broker)[UNFIT]["trains"])


def test_a_rebuild_whose_drawing_lost_the_block_lists_the_train_it_took_off(
    placed: Placed, root: Path
) -> None:
    """A restore renamed `yard_w`, so the drawing built again has no block
    where `WAS_TRAIN` stood: the dispatcher brings it up off the layout and
    says which block it stood in and why (#709)."""
    assert unfit(placed.broker) == []
    restored(root, WAS)

    placed.rebuilt(WAS)

    assert placed.placed() == {}
    assert unfit(placed.broker) == [
        {"train": WAS_TRAIN, "block": "yard_w", "why": "gone"}
    ]


def test_loading_another_railroad_lists_no_train(placed: Placed, root: Path) -> None:
    """The list is the dispatcher's, under `OWNED`, so loading another
    railroad drops it, and the new build says nothing came off (#709)."""
    restored(root, WAS)
    placed.rebuilt(WAS)
    placed.rebuilt(NOW)

    assert unfit(placed.broker) == []


# --- a railroad named and not built (ADR-0085, decision 4) -----------------


def broken(root: Path, railroad: str) -> str:
    """`railroad`'s drawing with its last wire gone, which leaves a dangling
    pin: a drawing that is not a valid drawing, as a track plan being rebuilt
    is. What it was, so the fix can be saved."""
    path = root / "layouts" / f"{railroad}.drawing.yaml"
    valid = path.read_text()
    doc = cast(dict[str, Any], yaml.safe_load(valid))
    doc["wires"] = doc["wires"][:-1]
    path.write_text(yaml.safe_dump(doc, sort_keys=False))
    return valid


def unbuilt(bus: MqttBus, railroad: str) -> Payload:
    """`railroad` picked until the row names it with `built: false`, and that
    row. Said again for `picks`' reason: the gesture may land before the app
    has read its own `off`."""
    bus.subscribe(RAILROAD, lambda topic, payload: None)

    def named() -> bool:
        row = bus.last_values.get(RAILROAD, {})
        return row.get("name") == railroad and row.get("built") is False

    def pressed() -> bool:
        pick(bus, railroad)
        return until(named, PRESS_S)

    assert until(pressed, UP_S), f"'{railroad}' was never named unbuilt"
    return bus.last_values[RAILROAD]


@pytest.mark.parametrize("app", ["layout", "simulator"])
def test_a_binding_names_a_railroad_whose_drawing_does_not_derive(
    app: str, broker: Broker, store: Store, root: Path, tmp_path: Path
) -> None:
    """Either binding: a save of the loaded railroad that is not a valid
    drawing names it with `built: false` and the app stays up on what it was
    built on; the fix saved is the build arriving, `built: true` with a new
    stamp (ADR-0085, decision 4)."""
    running = started(app, broker, store, tmp_path)
    try:
        writing = hand(broker)
        dark(writing)
        valid = broken(root, WAS)

        named = unbuilt(writing, WAS)
        assert AssetStore(root).loaded() == WAS
        assert running.running, f"the {app} stopped:\n{running.said()}"

        (root / "layouts" / f"{WAS}.drawing.yaml").write_text(valid)
        picks(writing, WAS, running)
        built = picture(broker)[RAILROAD]
        assert (built["name"], built["built"]) == (WAS, True)
        assert built["at"] != named["at"]
        writing.close()
    finally:
        running.stop()


def test_a_save_that_does_not_derive_builds_nothing_and_keeps_the_placement(
    placed: Placed, root: Path
) -> None:
    """The scheduler and the dispatcher, on `built: false`, build nothing and
    clear none of their rows: the train stays placed and facing the way it
    faced until the build under that name adopts them (ADR-0071), and that
    build is the fix saved."""
    valid = broken(root, WAS)
    before = {
        name: running.said().count(f"up on '{WAS}'")
        for name, running in placed.apps.items()
    }

    unbuilt(placed.hand, WAS)
    settle(placed.hand)

    for name in ("scheduler", "dispatcher"):
        said = placed.apps[name].said()
        assert said.count(f"up on '{WAS}'") == before[name], said
        assert f"loading '{WAS}'" not in said, said
    assert placed.placed() == {WAS_TRAIN: "yard_w"}
    assert placed.facing() == placed.facing_before

    (root / "layouts" / f"{WAS}.drawing.yaml").write_text(valid)
    placed.rebuilt(WAS)
    assert placed.placed() == {WAS_TRAIN: "yard_w"}
    assert placed.facing() == placed.facing_before


def test_a_pick_that_does_not_derive_builds_nothing_and_keeps_the_placement(
    placed: Placed, root: Path
) -> None:
    """A railroad picked under another name whose drawing is not a valid
    drawing is recorded and named unbuilt, and the apps stay on the old
    build with nothing cleared (ADR-0085, Consequences)."""
    broken(root, NOW)

    unbuilt(placed.hand, NOW)
    settle(placed.hand)

    assert AssetStore(root).loaded() == NOW
    for name in ("scheduler", "dispatcher"):
        said = placed.apps[name].said()
        assert f"loading '{NOW}'" not in said, said
        assert placed.apps[name].running, said
    assert placed.placed() == {WAS_TRAIN: "yard_w"}
    assert placed.facing() == placed.facing_before
