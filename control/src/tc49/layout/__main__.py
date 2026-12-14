"""`python -m tc49.layout` — the layout interface as a process of its own.

Every app comes up alone (ADR-0059, decision 5). Started against an empty
broker with no store and no other app running, this connects, waits for the
store, publishes its own retained rows and stays up; it exits on nothing but a
signal. Nothing here is ordered by anything else coming up first, which is why
compose carries no `depends_on`.

Two flags, the ones a compose service passes: where the broker is, and where
the store serves the documents the railroad is built from. Which railroad is
not one of them, the store recording that (ADR-0072, decision 5). The wait period is not
one of them either — nothing outside this process has an opinion
about how long it waits with nothing arriving.
How long a throttle may go silent before its trains are let go of is not a
flag either: it is the installation's, whatever railroad is loaded, kept in
`installation.yaml` at the store root and read once as the app starts, before
any railroad is loaded (#1132). An installation that keeps none, or keeps one
the store cannot read, runs at the default and says so; a person sets it
from the Settings dialog, and it holds across every railroad loaded after.

The startup order is `lib/startup.py`'s, and the steps from the store's
record to the rows cleared on a move are `rebuilding`'s, the loop both
layout bindings run (`lib/loading.py`, ADR-0086): the record first, standing
where the store cannot give it, `tc49/layout/railroad_wanted` followed before
each build, a drawing that is not a valid drawing named with `built: false`,
the trains kept under the same name. What is this binding's own is handed
over as `_Binding`. **Two documents**: the transits a `move` may name and
the signal at each block end come off the layout, and the addresses that
answer for a train off the roster, no address ever reaching a command
(#199), the roster read again for a placement or a take naming a train made
since the build (ADR-0092, decision 2). **The rows it adopts** are the
traction rows a previous process left, waited for as each build begins and
zeroed by the constructor (#333).

Then the loop, which is this app's own and not the one the other apps run:
advance the clock to wall time, `settle()`, drain, then wait on the bus. It
moves here out of `bench/runner.py`, whose physical branch paced this app in
one process. The wait ends when a message arrives, so a report is taken as it
comes, and at the time `LayoutInterface.due` says: when the next count comes
due, so a level is acted on as it has stood for the confirm time or the clear
hold, and a train standing for its far sensor is given its speed back as the
clear hold ends; and when the next step of a speed changing under momentum is
due, 0.1 s after the last was due (rails49/.github#90). A
detector publishes a level *change* and nothing else, so a process that woke
on a message alone would sit on a quiet railroad holding an arrival nobody was
told about. With neither, the wait lasts the period, 0.1 s, which is the
resolution of what else `settle()` does by the clock: the sensor silence, the
arrival allowance, the point gap and the throttle silence. A stop is seen
within one period.

The loop is also where `layout` says it is up: `alive_confirmed`, once a
second by the monotonic clock whatever the period, so that something off the
box can cut track power when the box goes silent (#716). Standing and
reloading are outside it and say nothing. The fast clock goes out at the same
beat, `tc49/layout/state/clock`, started at each build at the start time and
speed-up the railroad keeps, `layouts/<layout>.clock.yaml`, and run on the
monotonic clock from there (ADR-0090). A rebuild under the same name starts
it instead where the last build's stood, day included, at its speed-up
(#1372). It stands while `state/power` reads
`off`, so from each build until power first reads `on`, and runs while it
reads `on` or `draining`; the row is said at every beat either way
(`lib/clock_row.py`, #1350). A railroad that keeps none starts at
the box's wall time of day at a speed-up of 1, and nothing is written: the
wall clock is read once a build, here, and by nothing in `LayoutInterface`,
which never learns what time it is (ADR-0044). A person sets it with
`tc49/layout/clock_wanted`, taken in the drain like every other gesture, said
at once rather than at the next beat, and kept with the railroad
(`lib/clock_row.py`). The store is written off the loop's thread (`Keeping`): a
store that does not answer is waited for, and the loop it would hold up is
the one that says `alive_confirmed`.

The railroad's settings, its point gap, `short_blocks`
(#1286) and `without_sensors` (#1316), go the same way: read at each build from `layouts/<layout>.settings.yaml`, the defaults
where it keeps none or keeps some the store cannot read, set with
`tc49/layout/settings_wanted` and written by the same thread (#1126, #1132),
which writes the installation's throttle silence, sensor silence and arrival
allowance too.

`LayoutInterface` is handed a `Bus` and nothing else in the package changes.
The clock is this process's own: the run clock is read here and advanced
nowhere else, the steel keeping its own time (ADR-0009, ADR-0047), and the
processes on a broker share no clock at all — the stamps on the wire come off
wall time in the binding (ADR-0059, decision 1).
"""

import contextlib
import signal
import sys
import threading
import time
from collections.abc import Callable, Sequence

from bus.clock import Clock
from bus.mqtt import MqttBus, address

from tc49.layout.interface import (
    ALIVE_CONFIRMED,
    ALLOCATION,
    WANTED_TRACTION,
    LayoutInterface,
)
from tc49.lib.clock_row import (
    FastClockRow,
    Keeping,
    kept_by,
    kept_by_installation,
    loaded,
)
from tc49.lib.documents import Documents, reread_roster
from tc49.lib.fast_clock import FastClock, KeptClock
from tc49.lib.layout import Layout
from tc49.lib.loading import NO_RAILROAD, Running, cleared, rebuilding
from tc49.lib.roster import Roster
from tc49.lib.settings import KeptInstallation, KeptSettings
from tc49.lib.startup import PERIOD_S, RETAINED_S, command_line, connected

CLIENT_ID = "tc49-layout"
"""What this app calls itself to the broker, so its log names an app rather
than a random string. Nothing in the contract reads it: a topic has one
writing role and no payload says who published (BUS.md, rule 4)."""

SETTLED = "tc49/layout/state/settled/#"
"""Every settled reading, the rows a cold start clears: a filter, as there is a
row for each sensor a previous process heard and this app holds no list of
which."""

OWNED = (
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
    SETTLED,
    "tc49/layout/state/wanted/#",
)
"""The retained rows this app writes: which railroad is loaded, the supply as
it observes it, the driving mode, which throttle holds which train, which of
each train's functions are on, the fast clock, the railroad's settings, the
sensors that are not reporting, the trains stopped for not arriving
(#1189), the transits whose points are set (#1425), each train's speed now
with its maximum speed and rates (#1565), the settled reading of
each sensor under `settled/`, and every desired row under `wanted/` — one per
address a railroad's wiring decides. The observed rows under `device/` are
**not** here: they belong to whatever answers for that address, which is
hardware and not this app (ADR-0043, ADR-0058), and a reload leaves them to
be cleared by the thing that wrote them.

A filter rather than a list, because the rows that matter on a reload are the
ones keyed by an address the new railroad does not have — a list of topics
would be a list of the addresses this railroad has, which is exactly the
wrong railroad's (ADR-0060)."""

ALIVE_S = 1.0
"""How often a built `layout` says it is up, in seconds of the monotonic
clock and not in turns of the loop: something off the box cuts track power
when `alive_confirmed` stops (#716), and its timeout is set against this
rate, which the period must not move."""

TRACTION = f"{WANTED_TRACTION}/#"
"""Every traction row, which is what has to be on the broker's way here before
the app is built on it. A filter and not a topic: a row exists for each
address a previous process wrote to, and this app holds no list of which."""


def to_stderr(line: str) -> None:
    """The log: what is being waited for, and what came up. `lib` says its own
    piece under its own prefix (`documents:`, `mqtt:`)."""
    print(f"layout: {line}", file=sys.stderr, flush=True)


def serve(
    bus: MqttBus,
    documents: Documents,
    railroad: str,
    stop: threading.Event,
    period_s: float = PERIOD_S,
    retained_s: float = RETAINED_S,
    log: Callable[[str], None] = to_stderr,
) -> None:
    """The app: the broker, then the rebuild loop both layout bindings run
    (`lib/loading.py`, ADR-0086), handed this one's `_Binding`.

    `retained_s` is the moment given to the broker before each build and on
    each load (`retained` below, `lib/startup.py`).

    `stop` is how a caller that is not a signal ends the loop, which is the
    suite. The deployment sets it never: a signal raises where the process
    happens to be — in the loop, or in any of the waits above it — and `main`
    lets that out.

    `railroad` is where this app starts **where the store records nothing**
    (`Answering.recorded`), read once the broker is there.

    The installation's settings, its throttle silence, sensor silence and
    arrival allowance, are read before that, once: they are the same whatever
    railroad is loaded, and a person setting one changes it for every build
    after (#1132, #1149, #1188).

    The desired rows go with the railroad that is left — a speed for a
    locomotive the new railroad does not have, a position for a point it
    does not have, and nothing would ever republish either (`OWNED`).
    """
    if not connected(bus, stop, log):
        return
    installation = kept_by_installation(documents, log)
    log(
        f"a throttle silent for {installation.throttle_silence:g}s lets go of its"
        " trains"
    )
    binding = _Binding(bus, documents, stop, period_s, retained_s, installation, log)
    rebuilding(
        bus,
        documents,
        railroad,
        stop,
        binding,
        log,
        period_s,
        retained_s,
        wait=bus.wait,
    )


type _Read = tuple[Layout, Roster, KeptClock | None, KeptSettings | None]
"""What a railroad is built from: its layout, its stock, and the clock and
the settings it keeps, each None where it keeps none."""


class _Binding:
    """What this app hands the rebuild loop: three documents read, the
    traction rows waited for before each build (#333), and a
    `LayoutInterface` built on them."""

    owned: Sequence[str] = OWNED

    def __init__(
        self,
        bus: MqttBus,
        documents: Documents,
        stop: threading.Event,
        period_s: float,
        retained_s: float,
        installation: KeptInstallation,
        log: Callable[[str], None],
    ) -> None:
        self._bus = bus
        self._documents = documents
        self._stop = stop
        self._period_s = period_s
        self._retained_s = retained_s
        self._installation = installation
        self._log = log
        self._keeping = Keeping(documents, log)

    def read(self, railroad: str) -> _Read:
        """What the interface is built from: the railroad's topology and the
        stock that runs on it, and the clock and the settings it keeps."""
        return (
            self._documents.layout(railroad),
            self._documents.roster(railroad),
            self._kept(railroad),
            self._settings(railroad),
        )

    def nothing(self, railroad: str) -> _Read:
        """What this app runs on where `railroad`'s drawing is not a valid
        drawing and there is no build to keep: no block and no train under
        its name, so the row names it and the power is still answered
        (ADR-0085, decision 4). Its clock and its settings are the railroad's
        all the same."""
        return (
            Layout(railroad, {}, {}, frozenset(), {}),
            Roster(railroad, {}),
            self._kept(railroad),
            self._settings(railroad),
        )

    def _kept(self, railroad: str) -> KeptClock | None:
        return kept_by(self._documents, railroad, self._log)

    def _settings(self, railroad: str) -> KeptSettings | None:
        """The settings `railroad` keeps, or None. Ones the store cannot read
        are said and loaded as none would be, at the defaults: a setting is
        no reason not to build a railroad (#1126)."""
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
        """The traction rows seen, then the interface built on its own clock,
        starting at zero, and the fast clock started: at `fast_clock`, where
        the last build under the same name stood, day included (#1372), and
        otherwise on day 0 at the start time the railroad keeps (ADR-0090,
        decision 4), or, where it keeps none, at the box's time of day at a
        speed-up of 1, which is not written until a person sets the clock. It
        stands there until power first reads `on` (#1350). The interface
        can read the railroad's roster again, once, for a placement or a take
        naming a train it was not built with (ADR-0092, decision 2). It
        starts at the settings the railroad keeps, the defaults where it keeps
        none, and a person's change to them is kept with the railroad (#1126).
        A throttle silence, a sensor silence, an arrival allowance, a confirm
        time, a clear hold or a scale a person sets is kept with the
        installation and is the one every later build starts at (#1132,
        #1149, #1188, rails49/.github#88, rails49/.github#90)."""
        retained(self._bus, self._stop, self._retained_s)
        layout, roster, kept, settings = read
        clock = Clock()

        def keep_settings(changed: KeptSettings | KeptInstallation) -> None:
            if isinstance(changed, KeptInstallation):
                self._installation = changed
            self._keeping.keep(layout.name, changed)

        app = LayoutInterface(
            self._bus,
            layout,
            roster,
            clock,
            throttle_silence_s=self._installation.throttle_silence,
            position=position,
            built=built,
            reread=reread_roster(self._documents, layout.name, self._log),
            point_gap=(settings or KeptSettings()).point_gap,
            keep=keep_settings,
            sensor_silence_s=self._installation.sensor_silence,
            arrival_allowance_s=self._installation.arrival_allowance,
            confirm_time_s=self._installation.confirm_time,
            clear_hold_s=self._installation.clear_hold,
            scale=self._installation.scale,
            report_delay_s=self._installation.report_delay,
            short_blocks=(settings or KeptSettings()).short_blocks,
            without_sensors=(settings or KeptSettings()).without_sensors,
        )

        def keep(changed: KeptClock) -> None:
            self._keeping.keep(layout.name, changed)

        row = loaded(
            self._bus, kept, time.monotonic, time.localtime(), keep, fast_clock
        )
        return _Running(self._bus, app, clock, row, self._period_s)


class _Running:
    """A built `LayoutInterface` and the loop that paces it: advance the
    clock to wall time, say it is up and what the fast clock reads,
    `settle()`, drain, then wait on the bus for a message, for the next count
    to come due or for the period, whichever is first."""

    def __init__(
        self,
        bus: MqttBus,
        app: LayoutInterface,
        clock: Clock,
        fast: FastClockRow,
        period_s: float,
    ) -> None:
        self._bus = bus
        self._app = app
        self._clock = clock
        self._fast = fast
        self._period_s = period_s
        self._started = time.monotonic()
        # When it last said it is up and what the fast clock reads: kept
        # across `run` being entered again after a pick that was not built,
        # so the rate holds (#716, ADR-0090).
        self._alive: float | None = None

    @property
    def position(self) -> dict[str, str]:
        return self._app.position

    @property
    def fast_clock(self) -> FastClock:
        return self._fast.stood()

    def run(self, until: Callable[[], bool]) -> None:
        while not until():
            now = time.monotonic()
            self._clock.advance(now - self._started)
            # Here and only here: standing, or reloading for another
            # railroad, says nothing, and loading needs the power off, so a
            # cut then changes nothing (#716).
            if self._alive is None or now - self._alive >= ALIVE_S:
                self._bus.publish(ALIVE_CONFIRMED, {})
                self._fast.say()
                self._alive = now
            self._app.settle()
            self._bus.drain()
            self._bus.wait(self._timeout())

    def _timeout(self) -> float:
        """How long the turn waits with no message arriving: the period, or
        the time until the next count comes due or the next step of a speed
        is to be written, where that is sooner."""
        due = self._app.due()
        if due is None:
            return self._period_s
        left = due - (time.monotonic() - self._started)
        return min(self._period_s, max(0.0, left))


def retained(
    bus: MqttBus, stop: threading.Event, timeout_s: float = RETAINED_S
) -> None:
    """Subscribe to the traction rows and give the broker its moment to hand
    over whatever it holds on them, before the app is built.

    What `LayoutInterface` reads out of `last_values` as it is constructed: a
    traction row is retained, so a broker that outlived the last process hands
    the speed it was left at back verbatim and a translator subscribed to it
    sends that speed at the first connect — the locomotive rolls the moment
    somebody powers the rails, with no grant and nothing on the bus that says
    why (#333, ADR-0054). Zeroing them is the constructor's, and it can only
    zero the rows it can see.

    The window is waited out **whole**, for the reason `lib/startup.py` gives
    a wait with nothing to name: what is being waited for is a row per
    address a previous process wrote to, and this app holds no list of which.
    A second on the way up, once, against a locomotive that would otherwise
    take itself away.

    The value is read here only in the sense of being waited for; reading it is
    the app's, and this handler does nothing with what it is given.

    The dispatcher's allocation is waited for in the same window: it is where
    the app takes each train's position from, `train_placed` being an event
    the broker does not keep (#960).

    The settled readings are handed over in that window too, and cleared: the
    one thing a reload's `dropped` does not reach is the way up, and after a
    restart every sensor is on `state/unknown_sensors` until it settles, so no
    reading of the last run may be read as current (#1168).
    """
    bus.subscribe(TRACTION, lambda _topic, _payload: None)
    bus.subscribe(ALLOCATION, lambda _topic, _payload: None)
    bus.subscribe(SETTLED, lambda _topic, _payload: None)
    stop.wait(timeout_s)
    cleared(bus, (SETTLED,))


def main() -> None:
    parser = command_line(
        prog="python -m tc49.layout",
        description="Run the layout interface against a broker: the one writer"
        " of what the hardware is asked to do.",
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
            serve(
                bus,
                Documents(args.store),
                NO_RAILROAD,
                threading.Event(),
            )
    finally:
        bus.close()


if __name__ == "__main__":
    main()
