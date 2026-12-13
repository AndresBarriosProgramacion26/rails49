"""The apps as processes: what a compose service starts, started from a test.

Here rather than in `tests/harness.py`, which is the in-process assembly, and
beside `rails49_testing.broker`, which is the second process the apps come
up against: what these build is one container's worth of app — `python -m
tc49.<app>` with the flags its `__main__` parses — and the two system suites
that hold ADR-0059 decision 5 both want the same one.

Nothing here is a fixture. A test that starts an app decides when it starts,
when the store appears and when a railroad is named to it, and those are the
orders under test.
"""

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from rails49_testing.broker import Broker, listening, until
from rails49_testing.ports import free_port

from tc49.lib.bus import Payload
from tc49.lib.loading import RAILROAD, RAILROAD_WANTED
from tc49.lib.startup import RETAINED_ENV

START_S = 30.0
"""How long a process is given to be answering. It covers a store client's
own backoff, which doubles from half a second (`lib/documents.py`) and is the
deployed one here."""

WINDOW_S = 0.2
"""The retained window a test gives an app it starts, in place of the
deployed `RETAINED_S` (`lib/startup.py`): `App.process(..., retained_s=)`.
These suites start the deployment, and the window is the one number of it
shortened to suit them, so that no test waits out a second for rows an empty
broker does not hold (#1791). A test that leaves `retained_s` out runs the
deployed window."""


def tc49() -> str:
    """The `tc49` script, as compose's store service runs it: the one beside
    the interpreter running this suite, so a checkout with two environments
    serves the store from the one under test."""
    beside = Path(sys.executable).with_name("tc49")
    return str(beside) if beside.exists() else "tc49"


class Process:
    """One process, started and stopped as a container's is.

    Its output goes to a file rather than a pipe: a pipe nobody reads fills
    and stops the app it was meant to watch, and what these tests want it for
    is a failure's message — and, for an app whose next state is not visible
    on the bus, the sentence it prints when it gets there.

    `retained_s`, given, is the retained window the process waits, passed as
    `RETAINED_ENV`; left out, it waits the deployed one.
    """

    def __init__(
        self, command: list[str], log: Path, retained_s: float | None = None
    ) -> None:
        self._command = command
        self._log = log
        self._env = (
            None if retained_s is None else os.environ | {RETAINED_ENV: str(retained_s)}
        )
        self._running: subprocess.Popen[bytes] | None = None

    def start(self) -> None:
        self._log.touch()
        with self._log.open("wb") as out:
            self._running = subprocess.Popen(
                self._command, stdout=out, stderr=subprocess.STDOUT, env=self._env
            )

    @property
    def running(self) -> bool:
        return self._running is not None and self._running.poll() is None

    def said(self) -> str:
        """Everything it has printed, for a failure to quote and for a test
        to wait on."""
        return self._log.read_text(errors="replace")

    def stop(self) -> None:
        """SIGTERM, which is how a container is stopped, and then a wait: an
        app that does not end on it is a defect of its own."""
        if self._running is None:
            return
        self._running.terminate()
        self._running.wait(timeout=10)
        self._running = None


class Store:
    """The store's face, started the same way and startable late: `tc49
    serve` on a port of its own, over a root a test made."""

    def __init__(self, root: Path, log: Path) -> None:
        self.port = free_port()
        self._process = Process(
            [
                tc49(),
                "serve",
                "--store",
                str(root),
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
            ],
            log,
        )

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> None:
        self._process.start()
        assert until(lambda: listening(self.port), START_S), self._process.said()

    def stop(self) -> None:
        self._process.stop()


@dataclass(frozen=True)
class App:
    """One app that comes up on a broker: how it is started, and what it
    leaves retained on the way up.

    The flags are the app's own. No app is told a railroad: the store records which is loaded
    and the binding of the layout interface starts on it (ADR-0072, decision
    5), so a test names one on the bus with `naming`. A table rather than
    six of everything, because what is asserted is one rule and the
    differences between the apps are the rule's own consequences.
    """

    name: str
    rows: tuple[str, ...]
    store: bool = False
    answers: bool = False
    """Whether it **answers** `tc49/layout/railroad_wanted` rather than
    following the row: the binding of the layout interface that is running,
    which is the one app bound to a railroad and the writer of
    `tc49/layout/state/railroad` (ADR-0060). It is how a test names a railroad
    to an app, and it is the one thing here that the flags do not already
    say."""

    def command(
        self, broker: Broker, store: Store, saved: Path | None = None
    ) -> list[str]:
        """What a compose service for this app runs, as it runs it. `saved`
        is the directory passed as `--saved`, for the apps that take it."""
        args = [sys.executable, "-m", f"tc49.{self.name}"]
        args += ["--broker", f"127.0.0.1:{broker.port}"]
        if self.store:
            args += ["--store", store.url]
        if saved is not None:
            args += ["--saved", str(saved)]
        return args

    def process(
        self,
        broker: Broker,
        store: Store,
        at: Path,
        saved: Path | None = None,
        retained_s: float | None = None,
    ) -> Process:
        """That command, ready to start, logging into `at`, waiting the
        retained window `retained_s` where it is given (`WINDOW_S`)."""
        return Process(
            self.command(broker, store, saved), at / f"{self.name}.log", retained_s
        )

    def naming(self, railroad: str) -> tuple[str, Payload]:
        """The frame that names a railroad to this app: the gesture for the
        binding of the layout interface, which answers
        `tc49/layout/railroad_wanted`, and the row for the apps that are told
        (ADR-0060)."""
        if self.answers:
            return RAILROAD_WANTED, {"railroad": railroad}
        return RAILROAD, {"name": railroad, "built": True}


APPS = (
    App(
        "scheduler",
        store=True,
        rows=(
            "tc49/schedule/state/facing",
            "tc49/schedule/state/exhausted",
            "tc49/schedule/state/timetable",
        ),
    ),
    App(
        "dispatcher",
        store=True,
        rows=(
            "tc49/dispatch/state/moving",
            "tc49/dispatch/state/allocation",
            "tc49/dispatch/state/aspects",
            "tc49/dispatch/state/disputed",
            "tc49/dispatch/state/unfit",
            "tc49/dispatch/state/broken",
        ),
    ),
    App("curves", store=True, rows=("tc49/curves/state/makes",)),
    App(
        "layout",
        store=True,
        answers=True,
        rows=(
            "tc49/layout/state/railroad",
            "tc49/layout/state/power",
            "tc49/layout/state/driving",
            "tc49/layout/state/taken",
            "tc49/layout/state/functions",
            "tc49/layout/state/clock",
            "tc49/layout/state/settings",
            "tc49/layout/state/unknown_sensors",
            "tc49/layout/state/overdue",
            "tc49/layout/state/set",
            "tc49/layout/state/speeds",
            "tc49/layout/state/wanted/track",
        ),
    ),
    App(
        "simulator",
        store=True,
        answers=True,
        rows=(
            "tc49/layout/state/railroad",
            "tc49/layout/state/power",
            "tc49/layout/state/clock",
            "tc49/layout/state/settings",
            "tc49/layout/state/unknown_sensors",
            "tc49/layout/state/overdue",
            "tc49/layout/state/set",
        ),
    ),
)
"""The apps that come up on a broker, and the rows each opens with.

Four of ADR-0059's six, and `curves` (rails49/.github#90). One of the other
two was the translator, which took a station and no railroad — hardware needs
no layout (decision 5) — and is
[`dccex`](https://github.com/rails49/rails49/tree/main/dccex) now (#587). The other was
the driver, deleted with #1664.

`curves` opens with the makes row only here:
crossover-yard's roster gives no car an address, so it has no locomotive to
publish a curve row for. `layout` writes no desired speed here although it
zeroes one per address it finds: on an empty broker there is nothing to zero,
which is the difference between a start and a restart.
"""
