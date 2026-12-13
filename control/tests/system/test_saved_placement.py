"""A train placed and turned around comes back where it stood after the broker
restarts (#1586).

The broker keeps nothing across its own restart (ADR-0054), and every app
ends when it loses the broker (#1210). With `--saved`, the binding of the
dispatcher, the scheduler and the layout interface keeps a copy of
`tc49/dispatch/state/allocation` and `tc49/schedule/state/facing` in one
directory, and the apps started again read it back. A client that connects
afterwards reads the train in the same block, facing the same way, with the
same leading end. Loading another railroad clears both rows and the copy, so
after the next restart nothing is placed.

Processes, for the reason `test_cold_start.py` gives: a broker restart and
the processes that end on it are what is under test.
"""

import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from rails49_testing.broker import Broker, until

from tests.apps import WINDOW_S, Process, Store
from tests.harness import ASSETS, catalogued
from tests.system.test_reload import (
    ALLOCATION,
    FACING,
    NOW,
    UP_S,
    WAS,
    WAS_TRAIN,
    dark,
    hand,
    named,
    picks,
    picture,
    up_on,
)

BLOCK = "yard_w"
"""Where the train is placed, a block of `WAS` only."""

TAKE_SAVED = ("layout", "scheduler", "dispatcher")
"""The apps that take `--saved`, the layout interface first: it is the one
that comes up on the railroad the store records, and the others follow its
row."""


@pytest.fixture
def store(tmp_path: Path) -> Iterator[Store]:
    """A store holding both railroads, served."""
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
    serving = Store(root, tmp_path / "store.log")
    serving.start()
    try:
        yield serving
    finally:
        serving.stop()


class StartedApps:
    """The three apps, each started with the same saved directory and the
    test's retained window, `WINDOW_S`."""

    def __init__(self, broker: Broker, store: Store, tmp_path: Path) -> None:
        saved = tmp_path / "saved"
        saved.mkdir()
        self.broker = broker
        self.apps: dict[str, Process] = {
            name: named(name).process(
                broker, store, tmp_path, saved, retained_s=WINDOW_S
            )
            for name in TAKE_SAVED
        }

    def broker_restarted(self, railroad: str) -> None:
        """The broker stopped and started again, each app ended on it and
        started again, as its container is, and up on `railroad`."""
        self.broker.stop()
        self.broker.start()
        for name, running in self.apps.items():
            assert until(
                lambda running=running: not running.running, UP_S
            ), f"the {name} kept running:\n{running.said()}"
            running.stop()
        for running in self.apps.values():
            running.start()
        for running in self.apps.values():
            up_on(running, railroad)

    def placed(self) -> dict[str, Any]:
        return dict(picture(self.broker)[ALLOCATION]["trains"])

    def facing(self) -> dict[str, Any]:
        row = picture(self.broker).get(FACING, {})
        return {key: row.get(key, {}) for key in ("facing", "leading")}

    def stop(self) -> None:
        for running in self.apps.values():
            running.stop()


@pytest.fixture
def started(broker: Broker, store: Store, tmp_path: Path) -> Iterator[StartedApps]:
    apps = StartedApps(broker, store, tmp_path)
    try:
        yield apps
    finally:
        apps.stop()


def test_a_placed_train_comes_back_after_the_broker_restarts(
    started: StartedApps, broker: Broker
) -> None:
    """Placed and turned around, then two broker restarts with another
    railroad loaded between them."""
    for running in started.apps.values():
        running.start()
    first = hand(broker)
    assert until(
        lambda: "standing" in started.apps["layout"].said(), UP_S
    ), started.apps["layout"].said()
    first.publish("tc49/layout/railroad_wanted", {"railroad": WAS})
    for running in started.apps.values():
        up_on(running, WAS)
    dark(first)
    first.publish(
        "tc49/dispatch/placement_wanted", {"train": WAS_TRAIN, "block": BLOCK}
    )
    assert until(
        lambda: started.placed() == {WAS_TRAIN: BLOCK}, UP_S
    ), "the placement never landed"
    placed = started.facing()
    first.publish("tc49/schedule/reversal_wanted", {"train": WAS_TRAIN})
    assert until(
        lambda: started.facing()["leading"] != placed["leading"], UP_S
    ), "the train was never turned around"
    turned = started.facing()
    first.close()

    started.broker_restarted(WAS)

    assert started.placed() == {WAS_TRAIN: BLOCK}
    assert started.facing() == turned

    second = hand(broker)
    dark(second)
    picks(second, NOW, started.apps["layout"])
    for name in ("scheduler", "dispatcher"):
        up_on(started.apps[name], NOW)
    second.close()
    assert started.placed() == {}

    started.broker_restarted(NOW)

    assert started.placed() == {}
    assert started.facing() == {"facing": {}, "leading": {}}
