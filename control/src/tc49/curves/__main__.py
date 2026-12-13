"""`python -m tc49.curves` — the `curves` app as a process of its own.

It reads the railroad's roster and every decoder's record from the store
(`GET /decoders`) at each build, with the decoder make files shipped in
`tc49.lib`, writes each measurement to the store
(`POST /decoders/<addr>/measurements`) and writes a decoder's whole record
at the end of a decoder action (`PUT /decoders/<addr>`). It subscribes
`tc49/layout/pass_timed`, `tc49/layout/state/settings`,
`tc49/curves/decoder_wanted` and `tc49/layout/cv_answered`, and publishes
the row `tc49/curves/state/curve/<addr>` for each of the railroad's
locomotives and for each address a pass was timed for, the setup row
`tc49/curves/state/setup/<addr>` and the requests on `tc49/layout/cv_wanted`.
Beside them it publishes `tc49/curves/state/makes` once at each build.

Two flags, as the dispatcher's: where the broker is and where the store is.
It follows the row naming the railroad (ADR-0086) and stands until one is
named that the store can give (`lib/loading.py`). The startup order is
`lib/startup.py`'s, with no row of its own to adopt: each build publishes
every row again. Before each build it waits for the broker to hand over
`tc49/layout/state/settings`, so the first rows are at the installation's
scale, and at `SCALE` where the broker holds no such row. At every rebuild, the railroad built again under the same
name included, it clears the rows it owns before the next build publishes.
It clears the setup rows as it starts too. It calls `tick` each turn of its
loop, so an action whose request has no answer within 15 s ends.

The write of a measurement is made on the loop's thread and waited for: the
row is fitted from the store's answer. A store that does not answer holds the
loop while the store client retries, and the passes wait on the bus in order.
"""

import contextlib
import signal
import sys
import threading
from collections.abc import Callable

from tc49.curves.curves import SETTINGS, Curves
from tc49.lib.decoder_setup import SETUP
from tc49.lib.decoders import Decoder
from tc49.lib.documents import Documents
from tc49.lib.loading import NO_RAILROAD, Loaded, dropped, named, standing, taken
from tc49.lib.mqtt import MqttBus, address
from tc49.lib.roster import Roster
from tc49.lib.startup import (
    PERIOD_S,
    RETAINED_S,
    command_line,
    connected,
    retained,
)

CLIENT_ID = "tc49-curves"
"""What this app calls itself to the broker, so its log names an app."""

OWNED = ("tc49/curves/state/#",)
"""The retained rows this app writes, as a filter: a rebuild drops them all
before the next build publishes its own (ADR-0060)."""

SETUP_ROWS = f"{SETUP}/#"
"""The setup rows, as a filter: cleared as the process starts, so a
`running` row left by a process that stopped does not stand."""


def to_stderr(line: str) -> None:
    """The log. `lib` says its own piece under its own prefix."""
    print(f"curves: {line}", file=sys.stderr, flush=True)


def serve(
    bus: MqttBus,
    documents: Documents,
    railroad: str,
    stop: threading.Event,
    period_s: float = PERIOD_S,
    retained_s: float = RETAINED_S,
    log: Callable[[str], None] = to_stderr,
) -> None:
    """The app and its loop: its documents, its rows, and the railroad it
    follows.

    The loop takes a message when it arrives: it waits on the bus, and
    `period_s` is the longest it waits with nothing arriving. `stop` ends it,
    as it does the dispatcher's.

    The outer loop is one railroad each time round. The row naming another,
    or the same one built again, ends the inner loop; the documents are read
    again, the rows this app owns are cleared, and `Curves` is built again.
    """
    loaded = Loaded(railroad)
    if not connected(bus, stop, log):
        return
    dropped(bus, (SETUP_ROWS,), stop, retained_s)
    read = standing(
        bus,
        loaded,
        stop,
        log,
        lambda name: _documents(documents, name),
        period_s,
        wait=bus.wait,
    )
    if read is None:
        return
    roster, decoders = read
    while not stop.is_set():
        retained(bus, SETTINGS, stop, retained_s)
        curves = Curves(bus, roster, decoders, documents, log)
        loaded.follow(bus)
        built = loaded.name
        log(f"up on {named(built)}")
        while not stop.is_set() and not loaded.moved:
            bus.drain()
            curves.tick()
            bus.wait(period_s)
        if not loaded.moved:
            return
        roster, decoders = taken(
            loaded,
            built,
            (roster, decoders),
            log,
            lambda name: _documents(documents, name),
        )
        gone = dropped(bus, OWNED, stop, retained_s)
        log(f"loading '{loaded.name}': {len(gone)} rows of '{built}' cleared")


def _documents(
    documents: Documents, railroad: str
) -> tuple[Roster, dict[str, Decoder]]:
    """What a `Curves` is built from: the railroad's roster and every
    decoder's record."""
    return documents.roster(railroad), documents.decoders()


def main() -> None:
    parser = command_line(
        prog="python -m tc49.curves",
        description="Run the curves app against a broker: each locomotive's"
        " speed curve, fitted again from each timed pass.",
    )
    args = parser.parse_args()
    try:
        host, port = address(args.broker)
    except ValueError as refused:
        parser.error(str(refused))
    # SIGTERM, which a container is stopped with, raises as SIGINT does.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    to_stderr(f"broker {host}:{port}, store {args.store}")
    bus = MqttBus(host, port, client_id=CLIENT_ID, rejoin=False)
    try:
        with contextlib.suppress(KeyboardInterrupt):
            serve(bus, Documents(args.store), NO_RAILROAD, threading.Event())
    finally:
        bus.close()


if __name__ == "__main__":
    main()
