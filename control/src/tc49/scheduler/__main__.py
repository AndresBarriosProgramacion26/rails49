"""`python -m tc49.scheduler` — the scheduler as a process of its own.

Every app comes up alone (ADR-0059, decision 5). Started against an empty
broker with no store and no other app running, this connects, waits for the
store, publishes its own retained rows and stays up; it exits on nothing but a
signal. Nothing here is ordered by anything else coming up first, which is why
compose carries no `depends_on`.

Two flags, the ones a compose service passes: where the broker is, and where
the store serves the documents of the railroad it comes up on. Which railroad
is not one of them: the store records which is loaded, the binding of the
layout interface starts on that and this app follows the row it publishes
(ADR-0072, decision 5). The wait is not one either — nothing outside this process has an
opinion about how long the loop sits idle, and it ends the moment a message
arrives, so a person's gesture is acted on as it comes whoever started the
container.

The startup order is `lib/startup.py`'s, and this app runs all three of its
steps with nothing of its own to add: one document, the layout, and two rows it
already owns, the facing (`tc49/schedule/state/facing`) and the loaded
timetable (`tc49/schedule/state/timetable`, #1352). A railroad the store
does not have leaves it **standing** — up, with no railroad, built on the
first one the row names that the store can give (#564, `lib/loading.py`).

Then the loop, which waits on the bus until a message is queued or a period
has passed and then drains it, and `alive_confirmed` once a
second by the monotonic clock while it is built (#1113); standing, it says
nothing. `Scheduler` is handed a `Bus` and nothing else changes in the package: what a run an operator drives has is a
railroad and a person placing trains on it — no facing seed and no requests
from a scenario, those being the harness's (ADR-0036).

It is also handed the store, for the railroad's timetables (#1352): the
`Documents` this app reads the layout through, with the writes done on a
thread of their own (`tc49.scheduler.keeping.Kept`).
"""

import contextlib
import signal
import sys
import threading
from collections.abc import Callable

from tc49.lib.documents import Documents
from tc49.lib.loading import NO_RAILROAD, Loaded, dropped, named, standing, taken
from tc49.lib.mqtt import MqttBus, address
from tc49.lib.startup import (
    PERIOD_S,
    RETAINED_S,
    Alive,
    command_line,
    connected,
    retained,
)
from tc49.scheduler.keeping import Kept
from tc49.scheduler.scheduler import FACING, TIMETABLE, Scheduler

CLIENT_ID = "tc49-scheduler"
"""What this app calls itself to the broker, so its log names an app rather
than a random string. Nothing in the contract reads it: a topic has one
writing role and no payload says who published (BUS.md, rule 4)."""

ALIVE_CONFIRMED = "tc49/schedule/scheduler_alive_confirmed"
"""The scheduler saying it is up, once a second while built on a railroad, so
that a page names it when it goes quiet (#1113)."""

OWNED = ("tc49/schedule/state/#",)
"""The retained rows this app writes, as a filter rather than a list: a
topic has one writing role (ADR-0035), so what the broker holds under this is
this app's whatever wrote it, and a reload drops the lot before rebuilding
(ADR-0060). The gestures under `tc49/schedule/` are events and carry no
retained value to drop."""


def to_stderr(line: str) -> None:
    """The log: what is being waited for, and what came up. `lib` says its own
    piece under its own prefix (`documents:`, `mqtt:`)."""
    print(f"scheduler: {line}", file=sys.stderr, flush=True)


def serve(
    bus: MqttBus,
    documents: Documents,
    railroad: str,
    stop: threading.Event,
    period_s: float = PERIOD_S,
    retained_s: float = RETAINED_S,
    log: Callable[[str], None] = to_stderr,
) -> None:
    """The app: its documents, its rows, its loop, and the railroad it runs.

    The loop takes a message when it arrives: it waits on the bus, and
    `period_s` is the longest it waits with nothing arriving.

    `stop` is how a caller that is not a signal ends the loop, which is the
    suite. The deployment sets it never: a signal raises where the process
    happens to be — in the loop, or in either wait above it — and `main`
    lets that out. It ends the waits too: `retained_s` is a moment given to
    the broker and not one to sit through, so a stop set inside it is acted
    on where it lands (`lib/startup.py`).

    The outer loop is one railroad each time round. A railroad is loaded
    while the apps run (ADR-0060), so the row naming another one ends the
    inner loop, the subscriptions of the app built on the last one are
    forgotten, the rows it owns are cleared and the whole of the above is
    done again. A railroad the store cannot give is said and not taken: an
    app still running the last one is worth more than one running none
    (ADR-0050, `lib/loading.py`). Under the same name `facing` stays and is
    adopted as after a restart: a train kept placed keeps the way it points
    (ADR-0071). So does the timetable row, and the timetable stays loaded.
    Under another name both go, and no timetable is loaded (#1352).
    """
    loaded = Loaded(railroad)
    if not connected(bus, stop, log):
        return
    layout = standing(bus, loaded, stop, log, documents.layout, period_s, wait=bus.wait)
    if layout is None:
        return
    log(f"'{loaded.name}': {len(layout.blocks)} blocks")
    alive = Alive(bus, ALIVE_CONFIRMED)
    timetables = Kept(documents, log)
    while not stop.is_set():
        retained(bus, FACING, stop, retained_s)
        retained(bus, TIMETABLE, stop, retained_s)
        Scheduler(bus, layout, store=timetables)
        # After the app is built and not before: the row is retained, so
        # subscribing here is handed whatever it holds, and nothing this app
        # does on the way up moves — a gesture published in the instant
        # between an app's opening rows and its own subscriptions is lost,
        # and that instant is not one to lengthen (ADR-0059, decision 5).
        loaded.follow(bus)
        built = loaded.name
        log(f"up on {named(built)}")
        while not stop.is_set() and not loaded.moved:
            alive.say()
            bus.drain()
            bus.wait(period_s)
        if not loaded.moved:
            return
        layout = taken(loaded, built, layout, log, documents.layout)
        kept = (FACING, TIMETABLE) if loaded.name == built else ()
        gone = dropped(bus, OWNED, stop, retained_s, keep=kept)
        log(f"loading '{loaded.name}': {len(gone)} rows of '{built}' cleared")


def main() -> None:
    parser = command_line(
        prog="python -m tc49.scheduler",
        description="Run the scheduler against a broker: the one writer of"
        " requests, and the holder of facing.",
        saved=True,
    )
    args = parser.parse_args()
    try:
        host, port = address(args.broker)
    except ValueError as refused:
        parser.error(str(refused))
    # A signal is what ends this app, and SIGTERM is the one a container is
    # stopped with: given SIGINT's own handler it raises where the process
    # stands, so a wait for a store that never comes up ends on it too.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    to_stderr(f"broker {host}:{port}, store {args.store}")
    bus = MqttBus(host, port, client_id=CLIENT_ID, rejoin=False, saved=args.saved)
    try:
        with contextlib.suppress(KeyboardInterrupt):
            serve(bus, Documents(args.store), NO_RAILROAD, threading.Event())
    finally:
        bus.close()


if __name__ == "__main__":
    main()
