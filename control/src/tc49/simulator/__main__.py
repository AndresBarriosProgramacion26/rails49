"""`python -m tc49.simulator` — the simulator as a process of its own.

Every app comes up alone (ADR-0059, decision 5). Started against an empty
broker with no store and no other app running, this connects, waits for the
store, publishes its own retained rows and stays up; it exits on nothing but a
signal. Nothing here is ordered by anything else coming up first, which is why
compose carries no `depends_on`.

A box with no hardware runs this container **in place of** `layout`, not
beside it: a run has one binding of the layout interface and neither knows the
other exists (ADR-0030), so which one a box starts is the only difference
between a simulated railroad and steel, and nothing above them can tell.

Two flags, the ones a compose service passes: where the broker is, and where
the store serves the drawing the railroad derives from. **The record first**,
as `layout` reads it: the store says which railroad was loaded last
(`/loaded`), this binding starts on that one — nothing on the command line
names a railroad, and a box that records none stands — and each railroad it
is built on is written back to the record before the build (ADR-0072,
decision 5). **The drawing, the clock and the settings, and no roster**, where
`layout` reads a roster as well: an address is what a roster answers with and
this binding sends no command to anything, so the track alone is what it
stands in for. The clock is the railroad's start time and speed-up,
`layouts/<layout>.clock.yaml`, read and kept as `layout` reads and keeps it
(`lib/clock_row.py`), and the fast clock it starts is said off the run clock
(ADR-0090). The settings are read as `layout` reads them, the railroad's
from `layouts/<layout>.settings.yaml` at each build and the installation's
throttle silence, sensor silence, arrival allowance, confirm time, clear
hold and scale from `installation.yaml` once as the app starts; it takes
`tc49/layout/settings_wanted` by `layout`'s rule and keeps each change where
`layout` keeps it, so the Settings dialog works on a simulated railroad as on
steel. It keeps and says the point gap and every one of the installation's
settings and runs on none of them, sending no point command, holding no
throttle, reading no sensor report and timing no move (#1140, #1149, #1188,
rails49/.github#88, rails49/.github#90).
The drain period is not a flag: nothing outside this process has an opinion
about how often it takes what the broker's network thread left waiting. The
two delays a train is carried on are flags, `--transit` and `--clear`. Compose
fills them from the box's env file (#1229).

The startup order is `lib/startup.py`'s, and its third step holds one thing
here, as in `layout`: the settled readings a previous process left are cleared,
the train that left each being a train this process does not hold (#1170).
Otherwise **no rows of a previous process to adopt, and no steel standing before
it.**
Retained state lives in the broker and nowhere else (ADR-0059, decision 3),
which leaves this binding's placement file — the steel's own memory, on no
topic and in no inventory (ADR-0030) — with nowhere to live in a container, so
the process is given none. A simulator restarted under a running railroad
therefore comes up with an empty layout while the dispatcher comes up with the
picture it left on the broker, and the two disagree until a hand places the
trains again: `train_placed` is an event, so the broker holds none to replay.
What that costs is a `move` for a train this process is not holding, which is
dropped for the same reason a stale one is — the train is not standing at the
transit's near end (ADR-0047) — and never a train invented under a command.
Decision 3 answers #123 for every row the broker holds; this one is on no
topic by ADR-0030, so where the steel's memory lives in a container is open,
and not this command line's to invent. A **rebuild** is not a restart: the
process is still holding its steel, and under the same railroad name it hands
that to the next build, less any train whose block the new drawing lacks
(ADR-0071). A railroad the store does not have
leaves it **standing** — up, naming no railroad (`""`) on
`tc49/layout/state/railroad`, built on the first one a person picks that the
store can give (#564, #727, `lib/loading.py`). One whose drawing is not a
valid drawing stays named, with `built: false`, as in `layout` (ADR-0085).
Those steps, from the store's record to the rows cleared on a move, are
`rebuilding`'s, the loop both layout bindings run (`lib/loading.py`,
ADR-0086); what this file hands it is its own `_Binding`.

Then the loop, which is this app's own and older than its command line: the
discrete-event queue slept on a wall clock (`run_live`). Where every other
app's process writes a `while` of its own, this one hands `Simulator` its wait
and its stop and lets it run — the layout interface owns time (ADR-0009,
ADR-0047), and the run's pacing and the drain are one loop here rather than
two. The period caps a wait, so a command arriving while nothing is scheduled
is drained within it, and a wait already cut to the next scheduled event is
left alone: a sensor fires at the stamp a batch run would give it, which is
what makes a live run and a benchmark the same run.

`Simulator` is handed a `Bus` and nothing else in the package changes: which
binding it got is this file's business, and a payload that cannot be read is
dropped exactly as it was in one process (#262, BUS.md rule 4) — under MQTT
whoever published it is another container, and a bug there must not take the
thing that watches the railroad down with it.
"""

import argparse
import contextlib
import math
import signal
import sys
import threading
import time
from collections.abc import Callable, Sequence

from bus.clock import Clock
from bus.mqtt import MqttBus, address

from tc49.lib.clock_row import (
    FastClockRow,
    Keeping,
    kept_by,
    kept_by_installation,
    loaded,
)
from tc49.lib.documents import Documents
from tc49.lib.fast_clock import FastClock, KeptClock
from tc49.lib.layout import Layout
from tc49.lib.loading import NO_RAILROAD, Running, dropped, rebuilding
from tc49.lib.settings import KeptInstallation, KeptSettings
from tc49.lib.startup import PERIOD_S, RETAINED_S, Alive, command_line, connected
from tc49.simulator.sim import Simulator

CLIENT_ID = "tc49-simulator"
"""What this app calls itself to the broker, so its log names an app rather
than a random string. Nothing in the contract reads it: a topic has one
writing role and no payload says who published (BUS.md, rule 4)."""

TRANSIT_S = 5.0
CLEAR_S = 5.0
"""The two delays a deployed simulator carries a train on unless `--transit`
and `--clear` say others: the head reaching the sensor it enters by, then the
tail clearing the sensor it left by and, a second `CLEAR_S` on, the one it
entered by. A move takes `TRANSIT_S + 2 * CLEAR_S` (#1229)."""

ALIVE_CONFIRMED = "tc49/layout/alive_confirmed"
"""`layout`'s saying it is up, said by this binding in its place: a page names
the layout interface when it goes quiet, on a simulated railroad as on steel
(#1113). The devices that cut track power on it are on steel boxes only, so
saying it here cuts nothing (#716)."""

SETTLED = "tc49/layout/state/settled/#"
"""Every settled reading, the rows a cold start clears: a filter, as there is a
row for each sensor a previous process read and this app holds no list of
which."""

OWNED = (
    "tc49/layout/state/railroad",
    "tc49/layout/state/power",
    "tc49/layout/state/clock",
    "tc49/layout/state/settings",
    "tc49/layout/state/unknown_sensors",
    "tc49/layout/state/overdue",
    "tc49/layout/state/set",
    SETTLED,
)
"""The retained rows this binding of the layout interface writes: which
railroad it is standing in for, the supply each answered press set, the
fast clock, the railroad's settings (#1133), the sensors that are not reporting, which here is none
(#1148), the trains stopped for not arriving, again none (#1189), the
transits whose points are set (#1425), and the
settled reading of each sensor under `settled/` (#1170) (ADR-0060)."""


def to_stderr(line: str) -> None:
    """The log: what is being waited for, and what came up. `lib` says its own
    piece under its own prefix (`documents:`, `mqtt:`)."""
    print(f"simulator: {line}", file=sys.stderr, flush=True)


def serve(
    bus: MqttBus,
    documents: Documents,
    railroad: str,
    stop: threading.Event,
    period_s: float = PERIOD_S,
    transit_s: float = TRANSIT_S,
    clear_s: float = CLEAR_S,
    retained_s: float = RETAINED_S,
    log: Callable[[str], None] = to_stderr,
) -> None:
    """The app: the broker, then the rebuild loop both layout bindings run
    (`lib/loading.py`, ADR-0086), handed this one's `_Binding`.

    `stop` is how a caller that is not a signal ends the loop, which is the
    suite. The deployment sets it never: a signal raises where the process
    happens to be — in the loop, or in either wait above it — and `main`
    lets that out.

    The gesture waits for `off` here as it does in `layout`: this binding
    answers the band's power presses as that one does and comes up `off`, so
    a railroad is picked before a person presses ON or after OFF (ADR-0070).

    `retained_s` is the moment given to the broker coming up and on each
    load (`lib/startup.py`).
    """
    if not connected(bus, stop, log):
        return
    dropped(bus, (SETTLED,), stop, retained_s)
    installation = kept_by_installation(documents, log)
    binding = _Binding(
        bus, documents, stop, period_s, transit_s, clear_s, installation, log
    )
    rebuilding(bus, documents, railroad, stop, binding, log, period_s, retained_s)


type _Read = tuple[Layout, KeptClock | None, KeptSettings | None]
"""What a railroad is simulated from: its layout, and the clock and the
settings it keeps, each None where it keeps none."""


class _Binding:
    """What this binding hands the rebuild loop: three documents read, the
    drawing, the clock and the settings, and a `Simulator` built on them. This binding's
    steel is the drawing it was built from, so another railroad is another
    simulator (ADR-0030)."""

    owned: Sequence[str] = OWNED

    def __init__(
        self,
        bus: MqttBus,
        documents: Documents,
        stop: threading.Event,
        period_s: float,
        transit_s: float,
        clear_s: float,
        installation: KeptInstallation,
        log: Callable[[str], None],
    ) -> None:
        self._bus = bus
        self._installation = installation
        self._stop = stop
        self._period_s = period_s
        self._transit_s = transit_s
        self._clear_s = clear_s
        self._documents = documents
        self._log = log
        self._keeping = Keeping(documents, log)
        # Kept across builds, so the rate holds over a reload (#1113).
        self._alive = Alive(bus, ALIVE_CONFIRMED)

    def read(self, railroad: str) -> _Read:
        """The drawing, and the clock and the settings the railroad keeps:
        this binding sends no command, so it reads no roster."""
        return (
            self._documents.layout(railroad),
            kept_by(self._documents, railroad, self._log),
            self._settings(railroad),
        )

    def nothing(self, railroad: str) -> _Read:
        """What this binding stands in for where `railroad`'s drawing is not
        a valid drawing and there is no build to keep: no track under its
        name, the layout interface's own answer (ADR-0085, decision 4). Its
        clock and its settings are the railroad's all the same."""
        return (
            Layout(railroad, {}, {}, frozenset(), {}),
            kept_by(self._documents, railroad, self._log),
            self._settings(railroad),
        )

    def _settings(self, railroad: str) -> KeptSettings | None:
        """The settings `railroad` keeps, or None. Ones the store cannot read
        are logged and are the defaults, as `layout` has them (#1133)."""
        try:
            return self._documents.settings(railroad)
        except (ValueError, TypeError) as refused:
            self._log(f"'{railroad}': {refused} — the settings are the defaults")
            return None

    def layout(self, read: _Read) -> Layout:
        return read[0]

    def build(
        self,
        read: _Read,
        position: dict[str, str],
        built: bool,
        fast_clock: FastClock | None,
    ) -> Running:
        """The simulator on its own clock, starting at zero, which `run_live`
        is the only thing to advance. The steel stands where it stood under
        the same name, a train longer than its block included: that is where
        the steel has it (ADR-0071).

        The fast clock is started as `layout` starts it: at `fast_clock`,
        where the last build under the same name stood, day included (#1372),
        and otherwise on day 0 at the start time and speed-up the railroad
        keeps or at the box's time of day at 1. It runs on the run clock from
        there while power is not `off` (#1350); what a person sets is kept
        with the railroad as `layout` keeps it (ADR-0090).

        The settings are taken on `settings_wanted` and kept as `layout`
        keeps them, the railroad's with the railroad and the two silences and
        the arrival allowance with the installation, the ones every later
        build says (#1140, #1149, #1188)."""
        layout, kept, settings = read
        clock = Clock()

        def keep(changed: KeptClock) -> None:
            self._keeping.keep(layout.name, changed)

        def keep_settings(changed: KeptSettings | KeptInstallation) -> None:
            if isinstance(changed, KeptInstallation):
                self._installation = changed
            self._keeping.keep(layout.name, changed)

        rows: list[FastClockRow] = []

        def fast() -> FastClockRow:
            row = loaded(
                self._bus, kept, lambda: clock.now, time.localtime(), keep, fast_clock
            )
            rows.append(row)
            return row

        simulator = Simulator(
            self._bus,
            layout,
            clock,
            position,
            transit_s=self._transit_s,
            clear_s=self._clear_s,
            built=built,
            fast=fast,
            settings=settings,
            throttle_silence_s=self._installation.throttle_silence,
            keep=keep_settings,
            sensor_silence_s=self._installation.sensor_silence,
            arrival_allowance_s=self._installation.arrival_allowance,
            confirm_time_s=self._installation.confirm_time,
            clear_hold_s=self._installation.clear_hold,
            scale=self._installation.scale,
            report_delay_s=self._installation.report_delay,
        )
        return _Running(simulator, rows[0], self._alive, self._stop, self._period_s)


class _Running:
    """A built `Simulator` and the loop it already owns: the discrete-event
    queue slept on a wall clock, ended by a signal or by `until`, saying it is
    up on each wait a second after the last (#1113)."""

    def __init__(
        self,
        simulator: Simulator,
        fast: FastClockRow,
        alive: Alive,
        stop: threading.Event,
        period_s: float,
    ) -> None:
        self._simulator = simulator
        self._fast = fast
        self._alive = alive
        self._stop = stop
        self._period_s = period_s

    @property
    def position(self) -> dict[str, str]:
        return self._simulator.position

    @property
    def fast_clock(self) -> FastClock:
        return self._fast.stood()

    def run(self, until: Callable[[], bool]) -> None:
        self._simulator.run_live(
            self._period_s,
            sleep=_waiting(self._stop, self._alive),
            stop=until,
            monotonic=time.monotonic,
        )


def _waiting(stop: threading.Event, alive: Alive) -> Callable[[float], None]:
    """The loop's wait: a sleep a stop cuts short, and `alive_confirmed`
    said before it where a second has passed. A wait is never longer than the
    period, so the beat keeps to the second.

    The deployment sets `stop` never, so a wait here runs its whole length
    there; the suite sets it, and a turn waiting out a transit would otherwise
    hold the process open for the rest of that transit after the test had
    finished with it.
    """

    def wait(seconds: float) -> None:
        alive.say()
        stop.wait(seconds)

    return wait


def seconds(value: str) -> float:
    """A delay as the command line gives it: a positive, finite number of
    seconds."""
    try:
        delay = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not a number") from None
    if not math.isfinite(delay) or delay <= 0:
        raise argparse.ArgumentTypeError(f"{value!r} is not a positive number")
    return delay


def simulator_command_line() -> argparse.ArgumentParser:
    """The flags compose passes this app: `command_line`'s, and the two
    delays."""
    parser = command_line(
        prog="python -m tc49.simulator",
        description="Run the simulator against a broker: the second"
        " binding of the layout interface, standing in for the steel.",
    )
    parser.add_argument(
        "--transit",
        type=seconds,
        default=TRANSIT_S,
        help="seconds from a move's start to the head reaching the next block"
        f" (default {TRANSIT_S:g})",
    )
    parser.add_argument(
        "--clear",
        type=seconds,
        default=CLEAR_S,
        help=f"seconds for the tail to clear each sensor after that (default {CLEAR_S:g})",
    )
    return parser


def main() -> None:
    parser = simulator_command_line()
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
    bus = MqttBus(host, port, client_id=CLIENT_ID, rejoin=False)
    try:
        with contextlib.suppress(KeyboardInterrupt):
            serve(
                bus,
                Documents(args.store),
                NO_RAILROAD,
                threading.Event(),
                transit_s=args.transit,
                clear_s=args.clear,
            )
    finally:
        bus.close()


if __name__ == "__main__":
    main()
