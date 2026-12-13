"""`Alive`, an app saying it is up, held to its rate without a broker; and
the retained window a test gives an app it starts as a process.

The apps' own suites hold each one to it against a real broker and wall time
(#1113); this holds the one rule they share on a clock the test turns.
"""

import sys
from pathlib import Path

from rails49_testing.broker import until

from tc49.lib.bus import InProcessBus, Payload
from tc49.lib.clock import Clock
from tc49.lib.startup import RETAINED_S, Alive
from tests.apps import APPS, Process

TOPIC = "tc49/schedule/scheduler_alive_confirmed"


def test_the_window_a_test_passes_is_the_one_each_app_waits(tmp_path: Path) -> None:
    """A process started with `retained_s` has every app's `__main__` holding
    that window, and one started without it the deployed one (#1791)."""
    windows = "; ".join(
        f"print(import_module('tc49.{app.name}.__main__').RETAINED_S)" for app in APPS
    )
    command = [sys.executable, "-c", f"from importlib import import_module; {windows}"]
    for retained_s, expected in ((0.25, 0.25), (None, RETAINED_S)):
        child = Process(command, tmp_path / f"{retained_s}.log", retained_s=retained_s)
        child.start()
        assert until(lambda child=child: not child.running, 30.0), child.said()
        assert child.said().split() == [str(expected)] * len(APPS), child.said()


def test_it_is_said_at_once_and_then_once_a_second_whatever_the_turns() -> None:
    """Said on the first turn, so a page hears an app as soon as it is built,
    and then once a second by the monotonic clock, however often the loop
    turns in between: a turn every 10 ms is not a hundred frames a second."""
    bus = InProcessBus(Clock())
    heard: list[Payload] = []
    bus.subscribe(TOPIC, lambda _topic, payload: heard.append(payload))
    now = [100.0]
    alive = Alive(bus, TOPIC, monotonic=lambda: now[0])

    for _turn in range(350):  # 3.5 s of turns 10 ms apart
        alive.say()
        bus.drain()
        now[0] += 0.01

    assert heard == [{}] * 4
