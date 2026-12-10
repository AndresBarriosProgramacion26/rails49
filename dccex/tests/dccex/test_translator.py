"""The translator over one connection, with a socket pair standing in for the
command station.

The connection is injected, so the test holds the station's end of every
attempt the app makes and nothing here needs hardware: the gate is green on a
machine with nothing plugged in, which is the acceptance criterion the rest
of them sit under (control#289). What is asserted is the seam — the bytes
that go out, and the two rows that come back on the bus.

The suite has no asyncio plugin, so each test is a coroutine handed to
`asyncio.run`, and what a test waits on is the station's end of the wire: a
message arriving there is the app having acted.
"""

import asyncio
import contextlib
import json
import logging
import socket
import time
from collections.abc import AsyncGenerator, Callable
from pathlib import Path

import pytest
from tc49.lib.bus import InProcessBus, Payload
from tc49.lib.clock import Clock
from tc49.lib.inventory import TOPICS

from dccex import sample, translator
from dccex.journal import Journal
from dccex.store import Scripts
from dccex.translator import RAILROAD, DccEx
from tests.stores import Store

TIMEOUT_S = 5.0
QUIET_S = 0.05

# Far longer than any test runs, so a poll never lands in the middle of what
# a test is asserting. The tests about polling set their own.
NEVER_S = 3600.0

# A poll period short enough that many of them land inside `QUIET_S`, used
# where what a test is timing is the silence and not the cadence: the clock
# the silence is measured against is the test's own, so how long ten
# intervals take to elapse is not this machine's scheduler's to decide.
FAST_POLL_S = 0.005

MARK = b"<JM 32000 1>"
POLL = [b"<s>", b"<JM 32000>"]
HELD = b"<jM 32000 1>"
EMPTY = b"<jM 32000 0>"
# The stash the translator sets on every connect and asks for in every poll,
# and the two answers it can get back (ADR-0021). `Port.opened` takes the mark
# off the wire, so a test that is not about it asserts what follows.

ASKS = [b"<=>", b"<JG>"]
# What every connect asks for the journal, after `start` (ADR-0022 d.2).
# `Port.opened` takes these off the wire too, for the same reason.

TRACK = "tc49/layout/state/wanted/track"
TRACTION = "tc49/layout/state/wanted/traction"
POINT = "tc49/layout/state/wanted/point"
SIGNAL = "tc49/layout/state/wanted/signal"
FUNCTION = "tc49/layout/state/wanted/function"

DEVICE_TRACK = "tc49/layout/state/device/track"
DEVICE_LINK = "tc49/layout/state/device/link/dccex"
DEVICE_POINT = "tc49/layout/state/device/point"


class Station:
    """The command station's end of one connection."""

    def __init__(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        self._reader = reader
        self._writer = writer

    async def heard(self, count: int = 1) -> list[bytes]:
        """The next `count` whole messages the app sent, in order."""
        return [
            await asyncio.wait_for(self._reader.readuntil(b">"), TIMEOUT_S)
            for _ in range(count)
        ]

    async def heard_so_far(self) -> bytes:
        """What the app has sent that the test has not read yet, where the
        count is not the test's to know: a fast poll's lines among it."""
        return await asyncio.wait_for(self._reader.read(65536), TIMEOUT_S)

    async def heard_nothing_more(self) -> None:
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(self._reader.read(1), QUIET_S)

    def says(self, *messages: bytes) -> None:
        for message in messages:
            self._writer.write(message)

    def hangs_up(self) -> None:
        self._writer.close()


class Port:
    """Where the app connects: one socket pair per attempt, the station's end
    of each kept so the test can drive it."""

    def __init__(self) -> None:
        self.attempts: list[Station] = []
        self._opened = asyncio.Event()

    async def connect(self) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        app_side, station_side = socket.socketpair()
        reader, writer = await asyncio.open_connection(sock=station_side)
        end = await asyncio.open_connection(sock=app_side)
        # Announced with nothing left to await, so the app runs on from here
        # to the read it waits at before the test wakes: what a test does
        # next is publish, and the link has to be up by then.
        self.attempts.append(Station(reader, writer))
        self._opened.set()
        return end

    async def opened(
        self, count: int = 1, *, mark: bool = True, asks: bool = True
    ) -> Station:
        """The station's end of the `count`-th attempt, waiting for it.

        The mark goes out before anything else on every connect, so it is
        taken off the wire here and every test asserts it: what a test about
        the replay asserts is the replay. `mark=False` leaves it there for
        the tests that are about the order (ADR-0021 d.2).

        The two the journal needs are taken off the same way. They go out
        after `start`, so they are the next two on the wire for every script
        here but the two that have one — those pass `asks=False` and assert
        where the questions land themselves (ADR-0022 d.2).
        """
        while len(self.attempts) < count:
            self._opened.clear()
            if len(self.attempts) >= count:
                break
            await asyncio.wait_for(self._opened.wait(), TIMEOUT_S)
        station = self.attempts[count - 1]
        if mark:
            assert await station.heard(1) == [MARK]
        if asks:
            assert await station.heard(2) == ASKS
        return station


class Tap:
    """Everything published, in delivery order: the trace, as a test reads
    it."""

    def __init__(self, bus: InProcessBus) -> None:
        self.seen: list[tuple[str, Payload]] = []
        bus.subscribe("tc49/#", self._on_anything)

    def _on_anything(self, topic: str, payload: Payload) -> None:
        self.seen.append((topic, payload))

    def values(self, topic: str) -> list[Payload]:
        return [payload for seen, payload in self.seen if seen == topic]

    def topics(self) -> set[str]:
        return {topic for topic, _ in self.seen}


@contextlib.asynccontextmanager
async def running(
    bus: InProcessBus,
    port: Port,
    poll_s: float = NEVER_S,
    backoff_s: float = 0.005,
    text: str = "",
    no_script: bool = False,
    now: Callable[[], float] = time.monotonic,
    journal: Journal | None = None,
    scripts: Scripts | None = None,
    cv_limit_s: float = translator.CV_LIMIT_S,
) -> AsyncGenerator[DccEx]:
    """The app, constructed on the bus and keeping its link, until the test
    is done with it.

    The script is loaded from `text` and never off a store: loading takes the
    text, which is what lets a test hand over three lines (ADR-0015 d.2). The
    empty text is a railroad whose store has no script for it — an empty
    script, and every desired value sending what this app sends with none.
    `no_script` is the other state, a railroad whose script this app has not
    got at all, which is the one where power ON is refused (d.4). `scripts`
    is a store the test asks with `app.asks()`.
    """
    app = DccEx(
        bus,
        connect=port.connect,
        now=now,
        journal=journal,
        scripts=scripts,
        poll_s=poll_s,
        cv_limit_s=cv_limit_s,
        first_backoff_s=backoff_s,
        max_backoff_s=backoff_s * 4,
    )
    if not no_script:
        app.load(text)
    bus.drain()
    keeping = asyncio.create_task(app.run())
    try:
        yield app
    finally:
        keeping.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await keeping


def bus_and_tap() -> tuple[InProcessBus, Tap]:
    bus = InProcessBus(Clock())
    return bus, Tap(bus)


def wanted(bus: InProcessBus, topic: str, address: str, payload: Payload) -> None:
    """One desired value, on the topic its address puts it on."""
    bus.publish(f"{topic}/{address}" if address else topic, payload)


# -- what a connection is handed -----------------------------------------


def test_the_retained_desired_state_is_applied_on_connect() -> None:
    asyncio.run(_retained_desired_state_is_applied_on_connect())


async def _retained_desired_state_is_applied_on_connect() -> None:
    """Three retained values waiting, and connecting sends exactly those
    three: the desired values are the whole picture, so there is no handshake
    and no session state to agree first."""
    bus, _ = bus_and_tap()
    wanted(bus, TRACTION, "460", {"addr": "460", "speed": 0.5})
    wanted(bus, POINT, "5", {"addr": "5", "position": "thrown"})
    wanted(bus, SIGNAL, "40", {"addr": "40", "aspect": "clear"})
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        assert await station.heard(3) == [b"<t 460 63 1>", b"<a 2 0 1>", b"<A 40 2>"]
        await station.heard_nothing_more()


def test_the_power_is_not_in_what_a_connection_is_handed() -> None:
    asyncio.run(_power_is_not_in_what_a_connection_is_handed())


async def _power_is_not_in_what_a_connection_is_handed() -> None:
    """Every desired value but the power, which is the one a connect does
    not carry out: the rails stay as the station reports them and come back
    when a person presses ON (ADR-0013 d.6)."""
    bus, _ = bus_and_tap()
    wanted(bus, POINT, "5", {"addr": "5", "position": "closed"})
    wanted(bus, TRACK, "", {"power": "on"})
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        assert await station.heard(1) == [b"<a 2 0 0>"]
        await station.heard_nothing_more()


def test_a_value_that_arrives_while_the_link_is_down_waits_for_it() -> None:
    asyncio.run(_value_that_arrives_while_the_link_is_down_waits_for_it())


async def _value_that_arrives_while_the_link_is_down_waits_for_it() -> None:
    """A command is honoured now or ignored, and the desired value is what
    survives: it is applied on the next connect, the way the retained value
    is at startup."""
    bus, _ = bus_and_tap()
    port = Port()
    app = DccEx(bus, connect=port.connect, poll_s=NEVER_S)
    bus.drain()
    wanted(bus, TRACTION, "3", {"addr": "3", "speed": -1.0})
    bus.drain()
    keeping = asyncio.create_task(app.run())
    try:
        station = await port.opened()
        assert await station.heard(1) == [b"<t 3 126 0>"]
    finally:
        keeping.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await keeping


# -- what this app answers for -------------------------------------------


def test_every_point_address_is_acted_on() -> None:
    asyncio.run(_every_point_address_is_acted_on())


async def _every_point_address_is_acted_on() -> None:
    """An address names no system (control ADR-0059): it is the string the
    drawing carries and the hardware answers to, so `5` is a turnout this
    station throws and there is no level in front of it to look at."""
    bus, _ = bus_and_tap()
    wanted(bus, POINT, "5", {"addr": "5", "position": "thrown"})
    wanted(bus, SIGNAL, "40", {"addr": "40", "aspect": "clear"})
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        assert await station.heard(2) == [b"<a 2 0 1>", b"<A 40 2>"]
        await station.heard_nothing_more()


def test_an_address_this_station_has_no_packet_for_sends_nothing() -> None:
    asyncio.run(_address_this_station_has_no_packet_for_sends_nothing())


async def _address_this_station_has_no_packet_for_sends_nothing() -> None:
    """No ownership table: the app acts on every address it hears and the
    packet is where one it cannot express falls away, so an address nothing
    answers to does no harm, as a packet nobody picks up does."""
    bus, _ = bus_and_tap()
    wanted(bus, POINT, "LT3", {"addr": "LT3", "position": "thrown"})
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        await station.heard_nothing_more()


def test_a_traction_address_is_bare_and_is_this_apps() -> None:
    asyncio.run(_traction_address_is_bare_and_is_this_apps())


async def _traction_address_is_bare_and_is_this_apps() -> None:
    """A decoder answers to the number it was programmed with whoever sends
    the packet, so every bare address is acted on — and one of two levels is
    a function's, the decoder and the function number, and not a traction
    address at all."""
    bus, _ = bus_and_tap()
    wanted(bus, TRACTION, "3/2", {"addr": "3/2", "speed": 1.0})
    wanted(bus, FUNCTION, "3/2", {"addr": "3", "function": "2", "value": True})
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        assert await station.heard(1) == [b"<F 3 2 1>"]
        await station.heard_nothing_more()


def test_a_frame_that_cannot_be_read_is_dropped() -> None:
    asyncio.run(_frame_that_cannot_be_read_is_dropped())


async def _frame_that_cannot_be_read_is_dropped() -> None:
    """This app answers nothing, so a frame it cannot read is dropped and
    raises nothing — and is not remembered either, so a connect does not
    replay something that sent nothing when it arrived."""
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        wanted(bus, TRACTION, "3", {"addr": "3", "speed": "fast"})
        wanted(bus, TRACTION, "4", {"addr": "4", "speed": True})
        wanted(bus, POINT, "5", {"addr": "5"})
        wanted(bus, TRACK, "", {"power": "maybe"})
        bus.drain()
        await station.heard_nothing_more()


# -- the stop, and a lock -----------------------------------------------


def test_a_stop_asked_for_on_the_bus_sends_nothing() -> None:
    asyncio.run(_stop_asked_for_on_the_bus_sends_nothing())


async def _stop_asked_for_on_the_bus_sends_nothing() -> None:
    """`wanted/track` carries `on` or `off`, and an emergency stop reaches
    this app as `off` (control ADR-0078 d.5). `stopped` is outside that set
    and sends nothing."""
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        wanted(bus, TRACTION, "3", {"addr": "3", "speed": 0.5})
        bus.drain()
        assert await station.heard(1) == [b"<t 3 63 1>"]

        wanted(bus, TRACK, "", {"power": "stopped"})
        bus.drain()
        await station.heard_nothing_more()


def test_an_on_does_not_lift_a_lock_the_station_reports() -> None:
    asyncio.run(_an_on_does_not_lift_a_lock_the_station_reports())


async def _an_on_does_not_lift_a_lock_the_station_reports() -> None:
    """A station with a lock of its own, put under it by somebody's hand-held
    throttle: this app commands no lock and so lifts none. The stop is theirs
    to clear, and the `on` is the track-on and nothing more."""
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        wanted(bus, TRACTION, "3", {"addr": "3", "speed": 0.5})
        bus.drain()
        assert await station.heard(1) == [b"<t 3 63 1>"]

        station.says(b"<!PAUSED>")
        await asyncio.sleep(QUIET_S)

        wanted(bus, TRACK, "", {"power": "on"})
        bus.drain()
        assert await station.heard(1) == [b"<1>"]
        await station.heard_nothing_more()


# -- the script -----------------------------------------------------------

LIMITS = """\
@on("power")
def power(t):
    t.default()
    for district, ma in {"A": 3000, "B": 1500}.items():
        t.send(f"<JG {district} {ma}>")
"""

SENT = [b"<JG A 3000>", b"<JG B 1500>"]

REVERSER = """\
@on("point", "12")
def point_12(t):
    t.default()
    t.send("<= D MAIN_INV>" if t.desired("point", "12") == "thrown" else "<= D MAIN>")
"""

INSTEAD = """\
@on("signal", "40")
def signal_40(t):
    t.send("<A 5 2>")
"""

UNSAID = """\
@on("signal", "40")
def signal_40(t):
    t.send(f"<= D {t.desired('point', '9')}>")
"""

RAISES = """\
@on("point", "5")
def point_5(t):
    raise RuntimeError("the reversing loop is not wired yet")
"""

RAISES_AFTER = """\
@on("point", "5")
def point_5(t):
    t.default()
    raise RuntimeError("the reversing loop is not wired yet")
"""

WATCHES = """\
@on("reported_power")
def rails(t):
    t.send("<A 9 2>" if t.reported("power") == "on" else "<A 9 0>")


@on("reported_point", "12")
def thrown_by_hand(t):
    t.send("<= D MAIN_INV>" if t.reported("point", "12") == "thrown" else "<= D MAIN>")
"""


def test_a_handler_sends_the_railroads_own_commands_after_the_default() -> None:
    asyncio.run(_handler_sends_the_railroads_own_commands_after_the_default())


async def _handler_sends_the_railroads_own_commands_after_the_default() -> None:
    """The power-on a railroad really wants: the track-on command this app
    would have sent, and then the district limits nothing on the bus has a
    word for. `default()` sends the first, where the handler asked for it."""
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port, text=LIMITS):
        station = await port.opened()
        wanted(bus, TRACK, "", {"power": "on"})
        bus.drain()
        assert await station.heard(3) == [b"<1>"] + SENT
        await station.heard_nothing_more()


def test_every_on_runs_the_power_handler() -> None:
    asyncio.run(_every_on_runs_the_power_handler())


async def _every_on_runs_the_power_handler() -> None:
    """Not a transition: two ONs over rails that are already live run the
    handler twice, because what a handler sets is a level and it sets
    everything it depends on each time (ADR-0013 d.5, d.7)."""
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port, text=LIMITS):
        station = await port.opened()
        wanted(bus, TRACK, "", {"power": "on"})
        bus.drain()
        assert await station.heard(3) == [b"<1>"] + SENT

        wanted(bus, TRACK, "", {"power": "on"})
        bus.drain()
        assert await station.heard(3) == [b"<1>"] + SENT
        await station.heard_nothing_more()


def test_the_power_handler_runs_on_the_off_as_well() -> None:
    asyncio.run(_power_handler_runs_on_the_off_as_well())


async def _power_handler_runs_on_the_off_as_well() -> None:
    """The event is the desired value being applied, whichever word it
    carries; there is no transition kept here. A handler that wants only the
    ON reads `t.desired("power")` and says so itself."""
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port, text=LIMITS):
        station = await port.opened()
        wanted(bus, TRACK, "", {"power": "off"})
        bus.drain()
        assert await station.heard(3) == [b"<0>"] + SENT
        await station.heard_nothing_more()


def test_a_handler_replaces_the_command_it_stands_in_for() -> None:
    asyncio.run(_handler_replaces_the_command_it_stands_in_for())


async def _handler_replaces_the_command_it_stands_in_for() -> None:
    """A handler that does not call `default()` is the whole of what the
    value sends: this railroad's signal 40 is a head at address 5, and the
    aspect this app would have sent never goes out (ADR-0013 d.2)."""
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port, text=INSTEAD):
        station = await port.opened()
        wanted(bus, SIGNAL, "40", {"addr": "40", "aspect": "clear"})
        bus.drain()
        assert await station.heard(1) == [b"<A 5 2>"]
        await station.heard_nothing_more()


def test_a_handler_reads_the_desired_picture() -> None:
    asyncio.run(_handler_reads_the_desired_picture())


async def _handler_reads_the_desired_picture() -> None:
    """What a handler sets, it sets from the desired values and never from
    what an earlier handler sent (ADR-0013 d.5). The value that fired is in
    the picture by the time the handler runs, so a point handler reads the
    position it is being asked for."""
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port, text=REVERSER):
        station = await port.opened()
        wanted(bus, POINT, "12", {"addr": "12", "position": "thrown"})
        bus.drain()
        assert await station.heard(2) == [b"<a 3 3 1>", b"<= D MAIN_INV>"]

        wanted(bus, POINT, "12", {"addr": "12", "position": "closed"})
        bus.drain()
        assert await station.heard(2) == [b"<a 3 3 0>", b"<= D MAIN>"]


def test_a_desired_value_the_bus_has_not_given_reads_none() -> None:
    asyncio.run(_desired_value_the_bus_has_not_given_reads_none())


async def _desired_value_the_bus_has_not_given_reads_none() -> None:
    """A turnout nobody has thrown: the picture says so rather than standing
    in a default of its own (ADR-0013 d.4)."""
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port, text=UNSAID):
        station = await port.opened()
        wanted(bus, SIGNAL, "40", {"addr": "40", "aspect": "clear"})
        bus.drain()
        assert await station.heard(1) == [b"<= D None>"]


def test_with_no_script_the_byte_stream_is_what_it_was() -> None:
    asyncio.run(_with_no_script_the_byte_stream_is_what_it_was())


async def _with_no_script_the_byte_stream_is_what_it_was() -> None:
    """A railroad with no script in the store runs the defaults, which is
    what this app sent before there were scripts (ADR-0015 d.4)."""
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        wanted(bus, TRACK, "", {"power": "on"})
        wanted(bus, POINT, "5", {"addr": "5", "position": "thrown"})
        bus.drain()
        assert await station.heard(2) == [b"<1>", b"<a 2 0 1>"]
        await station.heard_nothing_more()


def test_a_handler_that_raises_is_logged_and_the_default_sent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    asyncio.run(_handler_that_raises_is_logged_and_the_default_sent(caplog))


async def _handler_that_raises_is_logged_and_the_default_sent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A handler is a person's Python and anything at all comes out of it.
    The value is applied anyway — the turnout the layout asked for is thrown
    — and whoever has to fix the script reads the log (ADR-0013 d.8)."""
    bus, _ = bus_and_tap()
    port = Port()
    with caplog.at_level(logging.ERROR):
        async with running(bus, port, text=RAISES):
            station = await port.opened()
            wanted(bus, POINT, "5", {"addr": "5", "position": "thrown"})
            bus.drain()
            assert await station.heard(1) == [b"<a 2 0 1>"]
            await station.heard_nothing_more()
    assert "point_5" in caplog.text
    assert "not wired yet" in caplog.text


def test_a_handler_that_raises_after_the_default_does_not_send_it_twice(
    caplog: pytest.LogCaptureFixture,
) -> None:
    asyncio.run(_handler_that_raises_after_the_default_does_not_send_it_twice(caplog))


async def _handler_that_raises_after_the_default_does_not_send_it_twice(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The default runs behind a raising handler **unless the handler had
    called it**: one desired value is one packet on the rails."""
    bus, _ = bus_and_tap()
    port = Port()
    with caplog.at_level(logging.ERROR):
        async with running(bus, port, text=RAISES_AFTER):
            station = await port.opened()
            wanted(bus, POINT, "5", {"addr": "5", "position": "thrown"})
            bus.drain()
            assert await station.heard(1) == [b"<a 2 0 1>"]
            await station.heard_nothing_more()
    assert "point_5" in caplog.text


def test_a_connect_replays_every_other_value_through_its_handler() -> None:
    asyncio.run(_connect_replays_every_other_value_through_its_handler())


async def _connect_replays_every_other_value_through_its_handler() -> None:
    """A connect is the same path as a value arriving live: the turnout
    replays, its handler runs, and the retained power is left alone
    (ADR-0013 d.6)."""
    bus, _ = bus_and_tap()
    wanted(bus, TRACK, "", {"power": "on"})
    wanted(bus, POINT, "12", {"addr": "12", "position": "thrown"})
    port = Port()
    async with running(bus, port, text=REVERSER):
        station = await port.opened()
        assert await station.heard(2) == [b"<a 3 3 1>", b"<= D MAIN_INV>"]
        await station.heard_nothing_more()


def test_a_report_handler_runs_after_the_fact_and_only_on_a_change() -> None:
    asyncio.run(_report_handler_runs_after_the_fact_and_only_on_a_change())


async def _report_handler_runs_after_the_fact_and_only_on_a_change() -> None:
    """The poll makes the station restate every track's power once a second,
    so a report handler that ran on every answer would be a handler on the
    clock. It fires where the value differs from the last one heard, and
    replaces nothing: there is no command of this app's to stand in for
    (ADR-0013 d.3)."""
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port, text=WATCHES):
        station = await port.opened()
        station.says(b"<p1>")
        assert await station.heard(1) == [b"<A 9 2>"]

        station.says(b"<p1>", b"<p1>")
        await station.heard_nothing_more()

        station.says(b"<p0>")
        assert await station.heard(1) == [b"<A 9 0>"]


def test_a_turnout_the_station_reports_is_an_event() -> None:
    asyncio.run(_turnout_the_station_reports_is_an_event())


async def _turnout_the_station_reports_is_an_event() -> None:
    """A throw from JMRI or a hand-held throttle reaches a railroad's own
    commands only this way, after the station has acted. The id is the
    station's own and the position is the word a point is commanded with."""
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port, text=WATCHES):
        station = await port.opened()
        station.says(b"<H 12 1>")
        assert await station.heard(1) == [b"<= D MAIN_INV>"]

        station.says(b"<H 12 1>")
        await station.heard_nothing_more()

        station.says(b"<H 12 0>")
        assert await station.heard(1) == [b"<= D MAIN>"]


def test_a_report_this_app_does_not_read_fires_nothing() -> None:
    asyncio.run(_report_this_app_does_not_read_fires_nothing())


async def _report_this_app_does_not_read_fires_nothing() -> None:
    """Most of the traffic on the port is another client's conversation, and
    power and turnouts are the two things a script can be keyed on. The
    banner, a slot's speed and a `<H>` line of another shape go unread."""
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port, text=WATCHES):
        station = await port.opened()
        station.says(b"<l 3 1 191 0>", b"<iDCC-EX V-5.6.4 / ESP32>", b"<H 12>")
        await station.heard_nothing_more()


def test_the_reports_a_script_reads_go_with_the_link() -> None:
    asyncio.run(_reports_a_script_reads_go_with_the_link())


async def _reports_a_script_reads_go_with_the_link() -> None:
    """A reading nobody can take is not the last one taken, so the station on
    the far end of the next link is heard afresh and the handler keyed on
    what it says runs."""
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port, text=WATCHES):
        first = await port.opened()
        first.says(b"<p1>")
        assert await first.heard(1) == [b"<A 9 2>"]

        first.hangs_up()
        second = await port.opened(2)
        second.says(b"<p1>")
        assert await second.heard(1) == [b"<A 9 2>"]


# -- what a script hears and posts (ADR-0029) ----------------------------


class Texts(InProcessBus):
    """An in-process bus that keeps every widget text posted, in order."""

    def __init__(self) -> None:
        super().__init__(Clock())
        self.posted: list[tuple[str, str]] = []

    def publish_text(self, topic: str, text: str) -> None:
        self.posted.append((topic, text))
        super().publish_text(topic, text)

    def on(self, name: str) -> list[str]:
        """The texts posted for the widget `name`."""
        return [text for topic, text in self.posted if topic == f"{WIDGET}/{name}"]


WIDGET = "tc49/ui/state/text"

SHOWS = """\
@on("reported_district")
def show(t):
    d = t.reported("district", t.address)
    t.text(f"track-{t.address}", f"{d.state} {d.mode} {d.limit}")
"""

STATES = """\
@on("reported_district")
def show(t):
    t.text(f"track-{t.address}", t.reported("district", t.address).state)
"""

HEARS = """\
@on("reported_message")
def heard(t):
    t.send("<A 9 2>")
    if t.message.startswith("<jI"):
        t.text("current", t.message)
"""

ELSEWHERE = """\
@on("reported_power")
def elsewhere(t):
    t.text("track/A", "on")
"""


async def hears(station: Station, *said: bytes) -> None:
    """The station says `said`, and the app has read it."""
    station.says(*said)
    await asyncio.sleep(QUIET_S)


def test_a_districts_record_is_posted_as_each_part_arrives() -> None:
    asyncio.run(_districts_record_is_posted_as_each_part_arrives())


async def _districts_record_is_posted_as_each_part_arrives() -> None:
    """Power, mode and limit come on lines of their own, and the record
    changes with each. A reversed auto-reverse district reads
    `MAIN_AUTO_INV`. A text that repeats the last one is not posted
    (ADR-0029 d.1, d.2)."""
    bus = Texts()
    port = Port()
    async with running(bus, port, text=SHOWS):
        station = await port.opened()
        await hears(station, b"<p1 A>", b"<p1 A>")
        assert bus.on("track-A") == ["on None None"]

        await hears(station, b"<= A MAIN A I>", b"<jG 2000 250>", b"<p1 A>")
        assert bus.on("track-A") == [
            "on None None",
            "on MAIN_AUTO_INV None",
            "on MAIN_AUTO_INV 2000",
        ]
        assert bus.on("track-B") == ["None None 250"]


def test_a_trip_and_an_alert_are_a_districts_state() -> None:
    asyncio.run(_trip_and_an_alert_are_a_districts_state())


async def _trip_and_an_alert_are_a_districts_state() -> None:
    """The district is near its limit until it trips, and tripped until the
    station says it is normal (ADR-0016 d.3, d.4)."""
    bus = Texts()
    port = Port()
    async with running(bus, port, text=STATES):
        station = await port.opened()
        await hears(station, b"<p1 B>", ALERT_B, b"<p0 B>", OVERLOAD_B, b"<p0 B>")
        await hears(station, NORMAL_B, b"<p1 B>")
        assert bus.on("track-B") == ["on", "alert", "tripped", "off", "on"]


def test_a_district_reads_unknown_while_the_link_is_gone() -> None:
    asyncio.run(_district_reads_unknown_while_the_link_is_gone())


async def _district_reads_unknown_while_the_link_is_gone() -> None:
    """A widget's text is retained, so the link going says the district is
    not read rather than leaving the last reading up (ADR-0029 d.2)."""
    bus = Texts()
    port = Port()
    async with running(bus, port, text=STATES):
        first = await port.opened()
        await hears(first, b"<p1 A>")
        first.hangs_up()
        second = await port.opened(2)
        await hears(second, b"<p1 A>")
        assert bus.on("track-A") == ["on", "unknown", "on"]


def test_standing_down_says_every_district_is_unknown() -> None:
    asyncio.run(_standing_down_says_every_district_is_unknown())


async def _standing_down_says_every_district_is_unknown() -> None:
    bus = Texts()
    port = Port()
    async with running(bus, port, text=STATES) as app:
        station = await port.opened()
        await hears(station, b"<p1 A>", b"<p0 B>")
        await app.shutdown()
        assert bus.on("track-A") == ["on", "unknown"]
        assert bus.on("track-B") == ["off", "unknown"]


def test_every_message_the_station_sends_is_an_event() -> None:
    asyncio.run(_every_message_the_station_sends_is_an_event())


async def _every_message_the_station_sends_is_an_event() -> None:
    """Not only a change: two identical poll answers fire twice, and a line
    no row reads reaches the script verbatim (ADR-0029 d.3)."""
    bus = Texts()
    port = Port()
    async with running(bus, port, text=HEARS):
        station = await port.opened()
        station.says(b"<p1>", b"<p1>", b"<jI 120 0>")
        assert await station.heard(3) == [b"<A 9 2>"] * 3
        await asyncio.sleep(QUIET_S)
        assert bus.on("current") == ["<jI 120 0>"]


def test_a_widget_name_that_reaches_another_topic_raises(
    caplog: pytest.LogCaptureFixture,
) -> None:
    asyncio.run(_widget_name_that_reaches_another_topic_raises(caplog))


async def _widget_name_that_reaches_another_topic_raises(
    caplog: pytest.LogCaptureFixture,
) -> None:
    bus = Texts()
    port = Port()
    with caplog.at_level(logging.ERROR):
        async with running(bus, port, text=ELSEWHERE):
            station = await port.opened()
            await hears(station, b"<p1>")
    assert bus.posted == []
    assert "no widget name" in caplog.text


# -- where a script says a point lies (ADR-0030) --------------------------

PAIRED = """\
@on("point", "105")
def pair(t):
    t.default()
    thrown = t.desired("point", "105") == "thrown"
    t.send(f"<T 104 {0 if thrown else 1}>")
    t.point("105", t.desired("point", "105"))
    t.point("104", "closed" if thrown else "thrown")
"""


def positions(tap: Tap, address: str) -> list[object]:
    """Every position published on `device/point` for one address."""
    return [value["position"] for value in tap.values(f"{DEVICE_POINT}/{address}")]


def test_a_handler_reports_where_a_point_lies() -> None:
    asyncio.run(_handler_reports_where_a_point_lies())


async def _handler_reports_where_a_point_lies() -> None:
    """A point the script moves by its own logic is reported beside the one
    it was asked for (control ADR-0097 d.2)."""
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port, text=PAIRED):
        station = await port.opened()
        wanted(bus, POINT, "105", {"addr": "105", "position": "thrown"})
        bus.drain()
        assert await station.heard(2) == [b"<a 27 0 1>", b"<T 104 0>"]
        bus.drain()
    assert positions(tap, "105") == ["thrown"]
    assert positions(tap, "104") == ["closed"]
    assert tap.values(f"{DEVICE_POINT}/104")[0]["addr"] == "104"


def test_a_position_that_repeats_the_last_is_not_published() -> None:
    asyncio.run(_position_that_repeats_the_last_is_not_published())


async def _position_that_repeats_the_last_is_not_published() -> None:
    """The row is retained, so it is published on a change. A reconnect's
    `start` saying it again changes nothing, and neither the link going nor
    standing down clears it (ADR-0030 d.4)."""
    bus, tap = bus_and_tap()
    port = Port()
    says = '@on("start")\ndef s(t):\n    t.point("104", "closed")\n'
    async with running(bus, port, text=says + "\n\n" + PAIRED) as app:
        first = await port.opened(asks=False)
        await asyncio.sleep(QUIET_S)
        first.hangs_up()
        await port.opened(2, asks=False)
        for position in ("closed", "thrown"):
            wanted(bus, POINT, "105", {"addr": "105", "position": position})
            bus.drain()
            await asyncio.sleep(QUIET_S)
        await app.shutdown()
        bus.drain()
    assert positions(tap, "104") == ["closed", "thrown", "closed"]
    assert positions(tap, "105") == ["closed", "thrown"]
    assert bus.last_values[f"{DEVICE_POINT}/104"]["position"] == "closed"


@pytest.mark.parametrize(
    ("call", "says"),
    [
        ('t.point("104", "open")', "no position"),
        ('t.point("104/1", "closed")', "no point address"),
        ('t.point("", "closed")', "no point address"),
        ('t.point("10+", "closed")', "no point address"),
        ('t.point("#", "closed")', "no point address"),
        ('t.point(104, "closed")', "no point address"),
    ],
)
def test_a_report_a_point_cannot_take_raises(
    caplog: pytest.LogCaptureFixture, call: str, says: str
) -> None:
    asyncio.run(_report_a_point_cannot_take_raises(caplog, call, says))


async def _report_a_point_cannot_take_raises(
    caplog: pytest.LogCaptureFixture, call: str, says: str
) -> None:
    bus, tap = bus_and_tap()
    port = Port()
    with caplog.at_level(logging.ERROR):
        async with running(bus, port, text=f'@on("start")\ndef s(t):\n    {call}\n'):
            await port.opened(asks=False)
            await asyncio.sleep(QUIET_S)
            bus.drain()
    assert not [topic for topic in tap.topics() if topic.startswith(DEVICE_POINT)]
    assert says in caplog.text


# -- the station as this app has not set it (ADR-0018, ADR-0021) ---------

SETS_UP = """\
@on("start")
def configure(t):
    t.default()
    t.send("<= D MAIN>")
"""

READY = b'<@ 0 3 "Ready">'


def test_the_mark_goes_out_before_start_and_the_replay() -> None:
    asyncio.run(_mark_goes_out_before_start_and_the_replay())


async def _mark_goes_out_before_start_and_the_replay() -> None:
    """The stash is set first, so a restart in the middle of the lines that
    follow is one the next poll still sees (ADR-0021 d.2). A point handler
    may set a district's mode, so it runs after `start` sets them all
    (ADR-0018 d.3). `start` has no default: `t.default()` in it sends
    nothing (d.4). The power is not replayed.

    The two questions the journal needs come after `start` and before the
    replay: `start` is where a railroad sets the modes and the limits, so
    asking before it would read back the picture the script replaced
    (ADR-0022 d.2)."""
    bus, _ = bus_and_tap()
    wanted(bus, TRACK, "", {"power": "on"})
    wanted(bus, POINT, "12", {"addr": "12", "position": "thrown"})
    port = Port()
    async with running(bus, port, text=SETS_UP + "\n\n" + REVERSER):
        station = await port.opened(mark=False, asks=False)
        assert await station.heard(6) == [
            MARK,
            b"<= D MAIN>",
            *ASKS,
            b"<a 3 3 1>",
            b"<= D MAIN_INV>",
        ]
        await station.heard_nothing_more()


def test_an_empty_stash_runs_start_and_the_replay_again() -> None:
    asyncio.run(_empty_stash_runs_start_and_the_replay_again())


async def _empty_stash_runs_start_and_the_replay_again() -> None:
    """A boot clears the stash, so an entry this app set and the station
    answers `0` for is a station that has restarted (ADR-0021 d.4). A reset
    can be shorter than the ten polls that lower the link, so the link going
    down is not what says it. What follows is what a connect does, the mark
    first (d.2)."""
    bus, _ = bus_and_tap()
    wanted(bus, TRACK, "", {"power": "on"})
    wanted(bus, POINT, "12", {"addr": "12", "position": "thrown"})
    port = Port()
    async with running(bus, port, text=SETS_UP + "\n\n" + REVERSER):
        station = await port.opened(asks=False)
        await station.heard(5)

        station.says(EMPTY)
        assert await station.heard(6) == [
            MARK,
            b"<= D MAIN>",
            *ASKS,
            b"<a 3 3 1>",
            b"<= D MAIN_INV>",
        ]
        await station.heard_nothing_more()


def test_a_first_script_after_the_connect_runs_start_and_the_replay(
    store: Store,
) -> None:
    asyncio.run(_first_script_after_the_connect_runs_start_and_the_replay(store))


async def _first_script_after_the_connect_runs_start_and_the_replay(
    store: Store,
) -> None:
    """`layout` can name the railroad after this app has connected, as on a
    box whose apps come up in any order. The script loaded then runs what a
    connect runs, the mark first (ADR-0024)."""
    store.holds("bench", SETS_UP + "\n\n" + REVERSER)
    store.opens()
    bus, _ = bus_and_tap()
    wanted(bus, POINT, "12", {"addr": "12", "position": "thrown"})
    port = Port()
    scripts = Scripts(store.url, timeout_s=1.0)
    async with running(bus, port, no_script=True, scripts=scripts) as app:
        station = await port.opened()
        assert await station.heard(1) == [b"<a 3 3 1>"]

        named(bus, "bench")
        assert app.asks() is False
        assert await station.heard(6) == [
            MARK,
            b"<= D MAIN>",
            *ASKS,
            b"<a 3 3 1>",
            b"<= D MAIN_INV>",
        ]
        await station.heard_nothing_more()


def test_a_stash_the_station_still_holds_changes_nothing() -> None:
    asyncio.run(_stash_the_station_still_holds_changes_nothing())


async def _stash_the_station_still_holds_changes_nothing() -> None:
    """The answer every poll gets while the station is the one this app
    marked. It runs no `start` and no replay, and it forgets nothing — the
    report made before it is still the last one heard, so the handler keyed
    on it does not run again (ADR-0021 d.4). It is the station answering, so
    the link is up on it, and it is nothing else."""
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port, text=WATCHES):
        station = await port.opened()
        station.says(b"<p1>")
        assert await station.heard(1) == [b"<A 9 2>"]

        station.says(HELD)
        station.says(b"<p1>")
        await station.heard_nothing_more()
        bus.drain()
        assert tap.values(DEVICE_LINK)[-1]["link"] == "up"


def test_the_boot_line_changes_nothing() -> None:
    asyncio.run(_boot_line_changes_nothing())


async def _boot_line_changes_nothing() -> None:
    """The boot line is no longer read (ADR-0021 d.6). The virtual LCD's
    text, row and port are part of no documented interface, and the station
    on the box printed a form that the superseded ADR-0018 d.2 did not name.
    It runs no `start` and no replay, and it forgets nothing."""
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port, text=WATCHES):
        station = await port.opened()
        station.says(b"<p1>")
        assert await station.heard(1) == [b"<A 9 2>"]

        station.says(READY)
        station.says(b"<p1>")
        await station.heard_nothing_more()
        bus.drain()
        assert tap.values(DEVICE_LINK)[-1]["link"] == "up"


def test_a_restart_forgets_what_the_station_reported() -> None:
    asyncio.run(_restart_forgets_what_the_station_reported())


async def _restart_forgets_what_the_station_reported() -> None:
    """The station comes back with every track off, and says so only after
    the poll has read the stash empty. A handler the replay runs reads no
    report from before the restart, so the sample's point 12 handler leaves
    D off."""
    bus, _ = bus_and_tap()
    wanted(bus, TRACK, "", {"power": "on"})
    wanted(bus, POINT, "12", {"addr": "12", "position": "closed"})
    port = Port()
    async with running(bus, port, text=sample.TEXT):
        station = await port.opened(asks=False)
        await station.heard(8 + 2 + 2)

        station.says(b"<p1 D>")
        await station.heard_nothing_more()

        station.says(EMPTY)
        # The sample asks for the currents on every stash answer.
        assert await station.heard(1 + 1 + 8 + 2 + 2) == [
            b"<JI>",
            MARK,
            *SAMPLE_START,
            *ASKS,
            b"<a 3 3 0>",
            b"<= D MAIN_AUTO>",
        ]
        await station.heard_nothing_more()


# -- the sample script ----------------------------------------------------

SAMPLE_START = [
    b"<= A MAIN>",
    b"<= B PROG>",
    b"<= C MAIN_AUTO>",
    b"<= D MAIN_AUTO>",
    b"<JG A 2000>",
    b"<JG B 250>",
    b"<JG C 500>",
    b"<JG D 1500>",
]


def test_the_sample_sets_the_tracks_up_and_power_on_is_the_default() -> None:
    asyncio.run(_sample_sets_the_tracks_up_and_power_on_is_the_default())


async def _sample_sets_the_tracks_up_and_power_on_is_the_default() -> None:
    """The sample is the interface and the documentation both, so what it
    sends is asserted as bytes: this installation's four track modes and
    four district limits at `start`, and the track-on command alone at ON
    (ADR-0018 d.6)."""
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port, text=sample.TEXT):
        station = await port.opened(asks=False)
        assert await station.heard(8 + 2) == SAMPLE_START + ASKS
        await station.heard_nothing_more()

        wanted(bus, TRACK, "", {"power": "on"})
        bus.drain()
        assert await station.heard(1) == [b"<1>"]
        await station.heard_nothing_more()


def test_the_sample_reverses_the_district_behind_point_12() -> None:
    asyncio.run(_sample_reverses_the_district_behind_point_12())


async def _sample_reverses_the_district_behind_point_12() -> None:
    """The turnout throws and the track behind it is inverted with it, in
    one command each way. A change of INV alone keeps D's power on, so the
    handler sends no `<1 D>`."""
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port, text=sample.TEXT):
        station = await port.opened(asks=False)
        await station.heard(8 + 2)

        wanted(bus, POINT, "12", {"addr": "12", "position": "thrown"})
        bus.drain()
        assert await station.heard(2) == [
            b"<a 3 3 1>",
            b"<= D MAIN_AUTO_INV>",
        ]
        await station.heard_nothing_more()

        station.says(b"<p1 D>")
        await station.heard_nothing_more()
        wanted(bus, POINT, "12", {"addr": "12", "position": "closed"})
        bus.drain()
        assert await station.heard(2) == [
            b"<a 3 3 0>",
            b"<= D MAIN_AUTO>",
        ]
        await station.heard_nothing_more()


def test_the_sample_shows_each_district_on_its_widget() -> None:
    asyncio.run(_sample_shows_each_district_on_its_widget())


async def _sample_shows_each_district_on_its_widget() -> None:
    """Green on, amber near its limit, bold red tripped, plain off,
    `inverted` behind a reversed district, and the current while powered
    (ADR-0029, #345)."""
    bus = Texts()
    port = Port()
    async with running(bus, port, text=sample.TEXT):
        station = await port.opened(asks=False)
        await station.heard(8 + 2)
        await hears(station, b"<p1 A>", b"<p0 B>", b"<= D MAIN A I>", b"<p1 D>")
        await hears(station, OVERLOAD_B, b"<* TRACK A ALERT  2900mA *>")
        await hears(station, b"<p1 C>")
        await station.heard_nothing_more()
        assert bus.on("track-A") == ["\x1b[32mA on\x1b[0m", "\x1b[33mA alert\x1b[0m"]
        assert bus.on("track-B") == ["B off", "\x1b[1;31mB tripped\x1b[0m"]
        assert bus.on("track-D") == ["D ? inverted", "\x1b[32mD on inverted\x1b[0m"]
        assert bus.on("track-C") == ["\x1b[32mC on\x1b[0m"]

        # One `<jI …>` a second, the first after the sample's own `<JI>`.
        station.says(HELD)
        assert await station.heard(1) == [b"<JI>"]
        await hears(station, b"<jI 112 0 37 0>", b"<jI 130 0 40 0>")
        assert bus.on("track-A")[-1] == "\x1b[33mA alert 112 mA\x1b[0m"
        assert bus.on("track-B")[-1] == "\x1b[1;31mB tripped\x1b[0m"
        assert bus.on("track-C")[-1] == "\x1b[32mC on 37 mA\x1b[0m"


# -- a railroad with no script this app could load ------------------------


def test_with_no_script_loaded_power_on_is_refused(
    caplog: pytest.LogCaptureFixture,
) -> None:
    asyncio.run(_with_no_script_loaded_power_on_is_refused(caplog))


async def _with_no_script_loaded_power_on_is_refused(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Track modes and current limits are the script's, so a railroad whose
    script this app has not got is one whose rails may not be made live. The
    OFF and the speeds are carried out — each of them is a thing a
    railroad is only made safer by (ADR-0015 d.4)."""
    bus, _ = bus_and_tap()
    port = Port()
    with caplog.at_level(logging.WARNING):
        async with running(bus, port, no_script=True):
            station = await port.opened()
            wanted(bus, TRACK, "", {"power": "on"})
            bus.drain()
            await station.heard_nothing_more()

            wanted(bus, TRACTION, "3", {"addr": "3", "speed": 0.5})
            wanted(bus, TRACK, "", {"power": "off"})
            bus.drain()
            assert await station.heard(2) == [b"<t 3 63 1>", b"<0>"]
    assert "power ON refused" in caplog.text


def test_a_script_that_does_not_load_says_why_on_the_link_row() -> None:
    """A load error shows on the link row and in this app's log, and not on a
    page of this repository's (ADR-0015, consequences). The word on the row is
    still the station's: a script that will not load is not the station being
    away."""
    bus, tap = bus_and_tap()
    app = DccEx(bus)
    app.load("1 / 0\n")
    bus.drain()
    said = tap.values(DEVICE_LINK)[-1]
    assert said["link"] == "down"
    assert "does not load" in said["detail"]
    assert "division by zero" in said["detail"]
    assert tap.values(DEVICE_TRACK)[-1]["reason"] == "DCC-EX not reachable"

    app.load(LIMITS)
    bus.drain()
    assert "does not load" not in tap.values(DEVICE_LINK)[-1]["detail"]


# -- asking the store -----------------------------------------------------


def asking(bus: InProcessBus, store: Store) -> DccEx:
    """The app with a store to ask and no link open: what `asks()` is under
    test on. The station is another suite's, and a script is asked for
    before a link is opened anyway."""
    app = DccEx(bus, scripts=Scripts(store.url, timeout_s=1.0))
    bus.drain()
    return app


def named(bus: InProcessBus, railroad: str) -> None:
    """The railroad this broker runs, as `layout` names it."""
    bus.publish(RAILROAD, {"name": railroad})
    bus.drain()


def test_the_railroad_the_bus_names_is_the_script_that_is_asked_for(
    store: Store,
) -> None:
    """The translator follows the railroad row for one thing: which script is
    its own (ADR-0015 d.2)."""
    store.holds("bench", LIMITS)
    store.opens()
    bus, _ = bus_and_tap()
    app = asking(bus, store)
    named(bus, "bench")

    assert app.asks() is False
    assert app.railroad == "bench"
    assert store.asked == ["bench"]


def test_a_railroad_that_is_not_built_still_has_its_script_asked_for(
    store: Store,
) -> None:
    """`built: false` changes nothing here: the name is the script asked for,
    at start and on a later row (ADR-0028 d.1)."""
    store.holds("bench", LIMITS)
    store.holds("yard", LIMITS)
    store.opens()
    bus, _ = bus_and_tap()
    app = asking(bus, store)
    bus.publish(RAILROAD, {"name": "bench", "built": False})
    bus.drain()
    assert app.asks() is False
    assert app.railroad == "bench"

    bus.publish(RAILROAD, {"name": "yard", "built": False})
    bus.drain()
    assert app.asks() is False
    assert app.railroad == "yard"
    assert store.asked == ["bench", "yard"]


def test_a_script_that_does_not_load_says_so_again_when_the_store_is_back(
    store: Store,
) -> None:
    """A store that goes away and comes back with the same text that would
    not load: the row says the script does not load, not that the store is
    away."""
    store.holds("bench", "1 / 0\n")
    store.opens()
    bus, tap = bus_and_tap()
    app = asking(bus, store)
    named(bus, "bench")
    assert app.asks() is False

    store.closes()
    assert app.asks() is False
    bus.drain()
    assert "does not load" not in tap.values(DEVICE_LINK)[-1]["detail"]

    store.opens()
    assert app.asks() is False
    bus.drain()
    assert "does not load" in tap.values(DEVICE_LINK)[-1]["detail"]


def test_a_new_script_text_ends_the_process(store: Store) -> None:
    """A script applied on the page is a document that changed under a
    running translator. It exits, standing the railroad down as every exit
    does, and compose brings it up on the new text (ADR-0015 d.3)."""
    store.holds("bench", LIMITS)
    store.opens()
    bus, _ = bus_and_tap()
    app = asking(bus, store)
    named(bus, "bench")
    assert app.asks() is False

    store.holds("bench", INSTEAD)

    assert app.asks() is True
    assert app.changed is True


def test_a_railroad_change_that_gives_the_same_text_changes_nothing(
    store: Store,
) -> None:
    """The comparison is the text and never the name: two railroads with the
    same script leave the process running and its rows as they were."""
    store.holds("bench", LIMITS)
    store.holds("yard", LIMITS)
    store.opens()
    bus, _ = bus_and_tap()
    app = asking(bus, store)
    named(bus, "bench")
    assert app.asks() is False

    named(bus, "yard")

    assert app.asks() is False
    assert app.changed is False


def test_two_railroads_with_no_script_change_nothing(store: Store) -> None:
    """`404` both times is no change, and the defaults go on being sent."""
    store.opens()
    bus, _ = bus_and_tap()
    app = asking(bus, store)
    named(bus, "bench")
    assert app.asks() is False

    named(bus, "yard")

    assert app.asks() is False
    assert app.changed is False


def test_a_store_that_stops_answering_leaves_the_script_running(
    store: Store,
) -> None:
    """Once a script is loaded a fetch that fails changes nothing: the script
    keeps running and the link row goes on saying what the station is doing
    (ADR-0015 d.4)."""
    store.holds("bench", LIMITS)
    store.opens()
    bus, tap = bus_and_tap()
    app = asking(bus, store)
    named(bus, "bench")
    assert app.asks() is False
    bus.drain()
    said = tap.values(DEVICE_LINK)[-1]["detail"]

    store.closes()

    assert app.asks() is False
    assert app.changed is False
    bus.drain()
    assert tap.values(DEVICE_LINK)[-1]["detail"] == said


def test_a_store_that_has_not_answered_says_why_on_the_link_row(
    store: Store,
) -> None:
    """A store that is not up yet is an ordinary state of a box, and what
    this app does about it is come up with no handlers, say why, and ask
    again (ADR-0015 d.4)."""
    bus, tap = bus_and_tap()
    app = asking(bus, store)
    named(bus, "bench")

    assert app.asks() is False
    bus.drain()
    said = tap.values(DEVICE_LINK)[-1]
    assert "no script" in said["detail"]
    assert store.url in said["detail"]

    store.holds("bench", LIMITS)
    store.opens()

    assert app.asks() is False
    bus.drain()
    assert "no script" not in tap.values(DEVICE_LINK)[-1]["detail"]


def test_with_no_railroad_named_there_is_no_script_to_ask_for(
    store: Store,
) -> None:
    """A box that has chosen no railroad is an ordinary state (control
    ADR-0060, #564). The store is not asked, and the row says what is
    missing."""
    store.opens()
    bus, tap = bus_and_tap()
    app = asking(bus, store)

    assert app.asks() is False
    bus.drain()
    assert "no railroad" in tap.values(DEVICE_LINK)[-1]["detail"]
    assert store.asked == []


# -- what the hardware reports -------------------------------------------


def test_the_link_is_down_before_anything_is_connected() -> None:
    """A client joining now is served a value rather than left to read one
    out of an absence, and what is true is that nothing has been reached."""
    bus, tap = bus_and_tap()
    DccEx(bus)
    bus.drain()
    assert [value["link"] for value in tap.values(DEVICE_LINK)] == ["down"]
    assert [value["power"] for value in tap.values(DEVICE_TRACK)] == ["off"]


def test_the_link_row_is_keyed_by_the_id_the_app_is_started_with() -> None:
    """The id is whatever the publisher calls itself and appears in no drawing
    and no list of ours, so two of these on one railroad each keep their own row
    and neither erases the other (control ADR-0059). The package's name is the
    default and a value, not a contract."""
    bus, tap = bus_and_tap()
    DccEx(bus, id="shed")
    bus.drain()
    said = tap.values("tc49/layout/state/device/link/shed")
    assert [value["link"] for value in said] == ["down"]
    assert [value["id"] for value in said] == ["shed"]
    assert not tap.values(DEVICE_LINK)


def test_the_supply_says_why_it_is_off_while_the_station_is_unreachable() -> None:
    asyncio.run(_supply_says_why_it_is_off_while_the_station_is_unreachable())


async def _supply_says_why_it_is_off_while_the_station_is_unreachable() -> None:
    """The supply names the command station that cannot be reached, and the
    link row keeps the cause (#403). The reason goes when the station
    answers: what the row says then is the station's own word."""
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        bus.drain()
        dark = tap.values(DEVICE_TRACK)[-1]
        assert (dark["power"], dark["reason"]) == ("off", "DCC-EX not reachable")

        station = await port.opened()
        station.says(b"<p1>")
        await asyncio.sleep(QUIET_S)
        bus.drain()
        lit = tap.values(DEVICE_TRACK)[-1]
        assert lit["power"] == "on"
        assert "reason" not in lit

        station.hangs_up()
        await port.opened(2)
        bus.drain()
        dark = tap.values(DEVICE_TRACK)[-1]
        assert (dark["power"], dark["reason"]) == ("off", "DCC-EX not reachable")
        assert tap.values(DEVICE_LINK)[-1]["detail"].endswith("closed")


def test_a_dropped_link_is_published_and_so_is_the_reconnect() -> None:
    asyncio.run(_dropped_link_is_published_and_so_is_the_reconnect())


async def _dropped_link_is_published_and_so_is_the_reconnect() -> None:
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        first = await port.opened()
        first.says(b"<p1>")
        await asyncio.sleep(QUIET_S)
        bus.drain()
        assert [value["link"] for value in tap.values(DEVICE_LINK)] == ["down", "up"]

        first.hangs_up()
        second = await port.opened(2)
        bus.drain()
        assert [value["link"] for value in tap.values(DEVICE_LINK)] == [
            "down",
            "up",
            "down",
        ]

        second.says(b"<p1>")
        await asyncio.sleep(QUIET_S)
        bus.drain()
        assert [value["link"] for value in tap.values(DEVICE_LINK)][-1] == "up"


def test_the_link_is_up_only_once_the_station_has_answered() -> None:
    asyncio.run(_link_is_up_only_once_the_station_has_answered())


async def _link_is_up_only_once_the_station_has_answered() -> None:
    """An open socket is not a command station. `station` accepts a client
    with the serial device unplugged, and a link nobody has answered on is
    not one a view may call good."""
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        await port.opened()
        await asyncio.sleep(QUIET_S)
        bus.drain()
        assert [value["link"] for value in tap.values(DEVICE_LINK)] == ["down"]


def test_the_banner_raises_the_link_and_rides_on_it_no_further() -> None:
    asyncio.run(_banner_raises_the_link_and_rides_on_it_no_further())


async def _banner_raises_the_link_and_rides_on_it_no_further() -> None:
    """The banner is what the poll asks for and what the link is made of: the
    station spoke, so the link is `up`. What it names of the firmware on the
    box goes no further than this app — the row carries the link and the
    reason and nothing about a build, a microcontroller's flash not being
    the railroad's business (#567).
    """
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        station.says(
            b"<iDCC-EX V-5.6.4 / ESP32 / EXCSB1_WITH_EX8874 G-v5.6.4-rails49.1>"
        )
        await asyncio.sleep(QUIET_S)
        bus.drain()
        said = tap.values(DEVICE_LINK)
        assert [value["link"] for value in said] == ["down", "up"]
        assert set(said[-1]) == {"at", "id", "link", "detail"}


def test_an_answer_this_app_cannot_parse_is_still_the_station_answering() -> None:
    asyncio.run(_answer_this_app_cannot_parse_is_still_the_station_answering())


async def _answer_this_app_cannot_parse_is_still_the_station_answering() -> None:
    """A message this app reads nothing out of is not a link failure: the
    link is made of the station having answered and never of the parse, so a
    banner of a shape this app does not recognise raises it just the same."""
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        station.says(b"<iDCC-EX V-5.6.4 / ESP32>")
        await asyncio.sleep(QUIET_S)
        bus.drain()
        said = tap.values(DEVICE_LINK)
        assert [value["link"] for value in said] == ["down", "up"]


# -- a district the station cut itself (ADR-0016) -------------------------

OVERLOAD_A = (
    b"<* TRACK A POWER OVERLOAD 3120mA (max 3000mA) detected after    2ms."
    b" Pause   40ms *>"
)
OVERLOAD_B = (
    b"<* TRACK B POWER OVERLOAD 3120mA (max 3000mA) detected after    2ms."
    b" Pause   40ms *>"
)
RESTORE_B = b"<* TRACK B POWER RESTORE (after   40ms) *>"
NORMAL_B = b"<* TRACK B NORMAL (after 20ms/40ms) 180mA *>"
ALERT_B = b"<* TRACK B ALERT  2900mA *>"


async def supply(
    station: Station, bus: InProcessBus, tap: Tap, *said: bytes
) -> list[Payload]:
    """Every `device/track` frame so far, once the station has said `said`,
    without its timestamp."""
    station.says(*said)
    await asyncio.sleep(QUIET_S)
    bus.drain()
    return [
        {key: value for key, value in frame.items() if key != "at"}
        for frame in tap.values(DEVICE_TRACK)
    ]


def test_a_district_that_trips_leaves_the_others_on() -> None:
    asyncio.run(_district_that_trips_leaves_the_others_on())


async def _district_that_trips_leaves_the_others_on() -> None:
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        await supply(station, bus, tap, b"<p1 A>", b"<p1 B>")
        said = await supply(station, bus, tap, OVERLOAD_B, b"<p0 B>")
        assert said[-1] == {"power": "on", "reason": "district B tripped"}


def test_every_district_tripped_reads_off() -> None:
    asyncio.run(_every_district_tripped_reads_off())


async def _every_district_tripped_reads_off() -> None:
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        await supply(station, bus, tap, b"<p1 A>", b"<p1 B>")
        said = await supply(
            station, bus, tap, OVERLOAD_A, OVERLOAD_B, b"<p0 A>", b"<p0 B>"
        )
        assert said[-1] == {"power": "off", "reason": "districts A, B tripped"}


def test_normal_ends_a_trip() -> None:
    asyncio.run(_normal_ends_a_trip())


async def _normal_ends_a_trip() -> None:
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        await supply(station, bus, tap, b"<p1 A>", b"<p1 B>", OVERLOAD_B, b"<p0 B>")
        said = await supply(station, bus, tap, NORMAL_B, b"<p1 B>")
        assert said[-1] == {"power": "on"}


def test_a_district_the_station_says_is_on_is_no_longer_tripped() -> None:
    asyncio.run(_district_the_station_says_is_on_is_no_longer_tripped())


async def _district_the_station_says_is_on_is_no_longer_tripped() -> None:
    """Another throttle turns the power off and on: the district goes back to
    ON with no `NORMAL`, and the station prints `1` only for a district that
    is on."""
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        await supply(station, bus, tap, b"<p1 A>", b"<p1 B>", OVERLOAD_B, b"<p0 B>")
        said = await supply(station, bus, tap, b"<p0>", b"<p1 B>", b"<p1 A>")
        assert said[-1] == {"power": "on"}


def test_the_line_naming_no_track_ends_every_trip_when_on() -> None:
    asyncio.run(_line_naming_no_track_ends_every_trip_when_on())


async def _line_naming_no_track_ends_every_trip_when_on() -> None:
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        await supply(station, bus, tap, b"<p1 A>", b"<p1 B>", OVERLOAD_B, b"<p0 B>")
        said = await supply(station, bus, tap, b"<p1>")
        assert said[-1] == {"power": "on"}


def test_a_commanded_off_ends_every_trip() -> None:
    asyncio.run(_commanded_off_ends_every_trip())


async def _commanded_off_ends_every_trip() -> None:
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        await supply(station, bus, tap, b"<p1 A>", b"<p1 B>", OVERLOAD_B, b"<p0 B>")
        wanted(bus, TRACK, "", {"power": "off"})
        bus.drain()
        said = await supply(station, bus, tap, b"<p0>")
        assert said[-1] == {"power": "off"}


def test_a_lost_link_says_the_link_and_not_the_trip() -> None:
    asyncio.run(_lost_link_says_the_link_and_not_the_trip())


async def _lost_link_says_the_link_and_not_the_trip() -> None:
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        await supply(station, bus, tap, b"<p1 A>", b"<p1 B>", OVERLOAD_B, b"<p0 B>")
        station.hangs_up()
        await port.opened(2)
        bus.drain()
        said = tap.values(DEVICE_TRACK)[-1]
        assert said["power"] == "off"
        assert "tripped" not in said["reason"]


def test_a_dead_short_retrying_publishes_once() -> None:
    asyncio.run(_dead_short_retrying_publishes_once())


async def _dead_short_retrying_publishes_once() -> None:
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        before = len(await supply(station, bus, tap, b"<p1 A>", b"<p1 B>"))
        said = await supply(
            station,
            bus,
            tap,
            OVERLOAD_B,
            b"<p0 B>",
            RESTORE_B,
            OVERLOAD_B,
            b"<p0 B>",
            RESTORE_B,
            OVERLOAD_B,
        )
        assert said[before:] == [{"power": "on", "reason": "district B tripped"}]


def test_an_alert_district_reads_powered() -> None:
    asyncio.run(_alert_district_reads_powered())


async def _alert_district_reads_powered() -> None:
    """The `<s>` digit is `0` for a district the station is watching for a
    rising current, which is still powered (ADR-0016 d.4)."""
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        await supply(station, bus, tap, b"<p1 A>", b"<p1 B>")
        said = await supply(station, bus, tap, ALERT_B, b"<p0 B>")
        assert said[-1] == {"power": "on"}


def test_districts_that_are_off_leave_the_supply_on() -> None:
    asyncio.run(_districts_that_are_off_leave_the_supply_on())


async def _districts_that_are_off_leave_the_supply_on() -> None:
    """A district nobody uses is off and says nothing about the rest: the
    supply is `on` while one district is (ADR-0016 d.5, amended)."""
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        said = await supply(
            station, bus, tap, b"<p1 A>", b"<p1 B>", b"<p0 C>", b"<p0 D>"
        )
        assert said[-1] == {"power": "on"}


def test_every_district_off_reads_off() -> None:
    asyncio.run(_every_district_off_reads_off())


async def _every_district_off_reads_off() -> None:
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        await supply(station, bus, tap, b"<p1 A>", b"<p0 B>")
        said = await supply(station, bus, tap, b"<p0 A>")
        assert said[-1] == {"power": "off"}


def test_a_trip_beside_an_unused_district_leaves_the_supply_on() -> None:
    asyncio.run(_trip_beside_an_unused_district_leaves_the_supply_on())


async def _trip_beside_an_unused_district_leaves_the_supply_on() -> None:
    """The bench on 2026-10-01: A and B on, C and D unused, A shorted."""
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        await supply(station, bus, tap, b"<p1 A>", b"<p1 B>", b"<p0 C>", b"<p0 D>")
        said = await supply(station, bus, tap, OVERLOAD_A, b"<p0 A>")
        assert said[-1] == {"power": "on", "reason": "district A tripped"}


LOCKED = "emergency stop locked at the station"


def test_the_lock_the_station_reports_reads_on_with_a_reason() -> None:
    asyncio.run(_lock_the_station_reports_reads_on_with_a_reason())


async def _lock_the_station_reports_reads_on_with_a_reason() -> None:
    """The supply is `on` or `off` (control ADR-0063): an emergency stop
    leaves the rails live. A lock somebody set at the station is said in the
    reason (#290)."""
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        station.says(b"<p1>")
        await asyncio.sleep(QUIET_S)
        bus.drain()
        assert [value["power"] for value in tap.values(DEVICE_TRACK)] == ["off", "on"]

        said = await supply(station, bus, tap, b"<!PAUSED>")
        assert said[-1] == {"power": "on", "reason": LOCKED}
        said = await supply(station, bus, tap, b"<!RESUMED>")
        assert said[-1] == {"power": "on"}


def test_a_trip_and_a_lock_are_both_named() -> None:
    asyncio.run(_trip_and_a_lock_are_both_named())


async def _trip_and_a_lock_are_both_named() -> None:
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        await supply(station, bus, tap, b"<p1 A>", b"<p1 B>", b"<!PAUSED>")
        said = await supply(station, bus, tap, OVERLOAD_B, b"<p0 B>")
        assert said[-1] == {
            "power": "on",
            "reason": f"district B tripped; {LOCKED}",
        }


def test_a_dropped_link_takes_the_power_reading_with_it() -> None:
    asyncio.run(_dropped_link_takes_the_power_reading_with_it())


async def _dropped_link_takes_the_power_reading_with_it() -> None:
    """What cannot be read is not what was last read: a district that tripped
    while the link was down would otherwise stand as an observation nobody
    made."""
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        station.says(b"<p1>")
        await asyncio.sleep(QUIET_S)
        bus.drain()
        assert [value["power"] for value in tap.values(DEVICE_TRACK)][-1] == "on"

        station.hangs_up()
        await port.opened(2)
        bus.drain()
        assert [value["power"] for value in tap.values(DEVICE_TRACK)][-1] == "off"


def test_no_position_is_ever_observed() -> None:
    asyncio.run(_no_position_is_ever_observed())


async def _no_position_is_ever_observed() -> None:
    """This railroad's turnouts have no feedback and the station's answer to
    a throw is one it faked, so with a script that reports none the row stays
    empty however many turnouts are thrown: a faked observation is worse than
    silence (ADR-0030)."""
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        wanted(bus, POINT, "5", {"addr": "5", "position": "thrown"})
        bus.drain()
        assert await station.heard(1) == [b"<a 2 0 1>"]
        station.says(b"<H 1 1>", b"<p1>")
        await asyncio.sleep(QUIET_S)
        bus.drain()
    assert not [topic for topic in tap.topics() if topic.startswith(DEVICE_POINT)]
    assert tap.topics() >= {DEVICE_TRACK, DEVICE_LINK}


# -- the poll -------------------------------------------------------------


def test_the_poll_asks_for_the_status_and_for_the_stash() -> None:
    asyncio.run(_poll_asks_for_the_status_and_for_the_stash())


async def _poll_asks_for_the_status_and_for_the_stash() -> None:
    """The status because an overload is not broadcast, the stash because a
    restart is read off it (ADR-0021 d.3), and **nothing more**.

    A poll runs for as long as the link does, so a command in it that a
    station acts on rather than answers is acted on for as long as the
    railroad is up. That is what a lock query was here: on a station whose
    `!` opcode takes no suffix it read as the emergency stop itself, and a
    train driven from any throttle moved for one poll interval and stood
    (#463). Both of these only ask: `<JM id>` with no value after it reads
    the entry and sets nothing.

    So the assertion is the whole of what a poll sends and not its first
    line. What this cannot check is what a station makes of those bytes —
    the fake below answers the documents, and the firmware is what read them
    differently — which is why the drive-and-wait step in
    `docs/dccex/README.md` is the check that catches the next one of these.
    """
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port, poll_s=0.01):
        station = await port.opened()
        assert await station.heard(2) == POLL
        assert await station.heard(2) == POLL
        assert await station.heard(2) == POLL


def test_a_station_that_never_answers_the_stash_is_logged_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    asyncio.run(_station_that_never_answers_the_stash_is_logged_once(caplog))


async def _station_that_never_answers_the_stash_is_logged_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A station whose firmware has no `<JM>` answers nothing at all, and a
    restart on it is never seen. Nothing else shows it, so ten polls of a
    link with no answer are logged — once, because a line a second is a log
    nobody reads (ADR-0021 d.5)."""
    bus, _ = bus_and_tap()
    port = Port()
    with caplog.at_level(logging.WARNING):
        async with running(bus, port, poll_s=FAST_POLL_S):
            station = await port.opened()
            # Two messages to a poll, so twenty is ten polls.
            await station.heard(2 * 10)
            assert caplog.text.count("will not be seen") == 1

            await station.heard(2)
            assert caplog.text.count("will not be seen") == 1


def test_a_station_that_answers_the_stash_is_not_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    asyncio.run(_station_that_answers_the_stash_is_not_logged(caplog))


async def _station_that_answers_the_stash_is_not_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """One answer says the firmware has the entry, which is the whole of
    what the warning is about."""
    bus, _ = bus_and_tap()
    port = Port()
    with caplog.at_level(logging.WARNING):
        async with running(bus, port, poll_s=FAST_POLL_S):
            station = await port.opened()
            await station.heard(2)
            station.says(HELD)
            await station.heard(2 * 11)
            assert "will not be seen" not in caplog.text


def test_a_station_that_stops_answering_lowers_the_link() -> None:
    asyncio.run(_station_that_stops_answering_lowers_the_link())


async def _station_that_stops_answering_lowers_the_link() -> None:
    """The link is the station answering, not the socket being open.

    `dccex-usb` holds its clients through an outage and drops their bytes,
    and a wedged station leaves the mirror nothing to report at all, so the
    session goes on and nothing closes. Ten unanswered polls are what says
    the station is gone, and the supply says it too: `layout` folds a link
    it has heard say `down` to `state/power: off`, which is the point of the
    row (control ADR-0066).
    """
    bus, tap = bus_and_tap()
    port = Port()
    clock = [0.0]
    async with running(bus, port, poll_s=FAST_POLL_S, now=lambda: clock[0]):
        station = await port.opened()
        station.says(b"<p1>")
        await asyncio.sleep(QUIET_S)
        bus.drain()
        assert [value["link"] for value in tap.values(DEVICE_LINK)] == ["down", "up"]

        clock[0] = 10 * FAST_POLL_S
        await asyncio.sleep(QUIET_S)
        bus.drain()
        gone = tap.values(DEVICE_LINK)[-1]
        assert gone["link"] == "down"
        assert "has not answered" in gone["detail"]
        assert "0.05s" in gone["detail"]

        dark = tap.values(DEVICE_TRACK)[-1]
        assert dark["power"] == "off"
        assert dark["reason"] == "DCC-EX not reachable"


def test_a_station_answering_inside_the_window_keeps_the_link_up() -> None:
    asyncio.run(_station_answering_inside_the_window_keeps_the_link_up())


async def _station_answering_inside_the_window_keeps_the_link_up() -> None:
    """The number has teeth — a `down` takes the railroad's power with it —
    so an answer at the last interval before the threshold is an answer, and
    the window starts again from it."""
    bus, tap = bus_and_tap()
    port = Port()
    clock = [0.0]
    async with running(bus, port, poll_s=FAST_POLL_S, now=lambda: clock[0]):
        station = await port.opened()
        station.says(b"<p1>")
        await asyncio.sleep(QUIET_S)

        clock[0] = 9 * FAST_POLL_S
        await asyncio.sleep(QUIET_S)
        station.says(b"<p1>")
        await asyncio.sleep(QUIET_S)

        clock[0] = 18 * FAST_POLL_S
        await asyncio.sleep(QUIET_S)
        bus.drain()
        assert [value["link"] for value in tap.values(DEVICE_LINK)] == ["down", "up"]


def test_a_station_that_answers_again_raises_the_link() -> None:
    asyncio.run(_station_that_answers_again_raises_the_link())


async def _station_that_answers_again_raises_the_link() -> None:
    """Nothing was torn down, so nothing has to be rebuilt: the message that
    comes back raises the link by the path every message raises it."""
    bus, tap = bus_and_tap()
    port = Port()
    clock = [0.0]
    async with running(bus, port, poll_s=FAST_POLL_S, now=lambda: clock[0]):
        station = await port.opened()
        station.says(b"<p1>")
        await asyncio.sleep(QUIET_S)

        clock[0] = 10 * FAST_POLL_S
        await asyncio.sleep(QUIET_S)
        bus.drain()
        assert tap.values(DEVICE_LINK)[-1]["link"] == "down"

        station.says(
            b"<iDCC-EX V-5.6.4 / ESP32 / EXCSB1_WITH_EX8874 G-v5.6.4-rails49.1>"
        )
        await asyncio.sleep(QUIET_S)
        bus.drain()
        assert tap.values(DEVICE_LINK)[-1]["link"] == "up"


def test_a_station_that_has_never_answered_is_not_lowered_again() -> None:
    asyncio.run(_station_that_has_never_answered_is_not_lowered_again())


async def _station_that_has_never_answered_is_not_lowered_again() -> None:
    """A socket that opened onto silence is already `down`, and says why in
    its own words. There is nothing for the poll to notice and no second
    reason to publish over the first."""
    bus, tap = bus_and_tap()
    port = Port()
    clock = [0.0]
    async with running(bus, port, poll_s=FAST_POLL_S, now=lambda: clock[0]):
        await port.opened()
        clock[0] = 100 * FAST_POLL_S
        await asyncio.sleep(QUIET_S)
        bus.drain()
        assert [value["link"] for value in tap.values(DEVICE_LINK)] == ["down"]
        assert "has not answered" not in tap.values(DEVICE_LINK)[-1]["detail"]


# -- the host timeout (rails49/CommandStation-EX#5) ------------------------

ALIVE_CONFIRMED = "tc49/layout/alive_confirmed"
HOST_TIMEOUT = b"<G 3>"


def test_each_alive_confirmed_sends_the_host_timeout_once() -> None:
    asyncio.run(_each_alive_confirmed_sends_the_host_timeout_once())


async def _each_alive_confirmed_sends_the_host_timeout_once() -> None:
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        bus.publish(ALIVE_CONFIRMED, {})
        bus.drain()
        assert await station.heard(1) == [HOST_TIMEOUT]
        bus.publish(ALIVE_CONFIRMED, {})
        bus.drain()
        assert await station.heard(1) == [HOST_TIMEOUT]
        await station.heard_nothing_more()


def test_alive_confirmed_with_no_link_is_not_held_for_the_connect() -> None:
    asyncio.run(_alive_confirmed_with_no_link_is_not_held_for_the_connect())


async def _alive_confirmed_with_no_link_is_not_held_for_the_connect() -> None:
    bus, _ = bus_and_tap()
    port = Port()
    app = DccEx(bus, connect=port.connect, poll_s=NEVER_S)
    bus.drain()
    bus.publish(ALIVE_CONFIRMED, {})
    bus.drain()
    keeping = asyncio.create_task(app.run())
    try:
        station = await port.opened()
        await station.heard_nothing_more()
        bus.publish(ALIVE_CONFIRMED, {})
        bus.drain()
        assert await station.heard(1) == [HOST_TIMEOUT]
    finally:
        keeping.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await keeping


def test_the_poll_does_not_send_the_host_timeout() -> None:
    asyncio.run(_poll_does_not_send_the_host_timeout())


async def _poll_does_not_send_the_host_timeout() -> None:
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port, poll_s=0.01):
        station = await port.opened()
        bus.publish(ALIVE_CONFIRMED, {})
        bus.drain()
        first = await station.heard(1 + 2 * 2)
        assert first.count(HOST_TIMEOUT) == 1
        assert await station.heard(2 * 3) == POLL * 3


# -- the fast clock (#348) ------------------------------------------------

CLOCK = "tc49/layout/state/clock"


def test_the_clock_is_the_inventorys_topic() -> None:
    assert translator.CLOCK == CLOCK
    assert CLOCK in TOPICS


def test_a_clock_is_sent_once_a_fast_minute() -> None:
    asyncio.run(_clock_is_sent_once_a_fast_minute())


async def _clock_is_sent_once_a_fast_minute() -> None:
    """`layout` says the clock once a real second; the station is told only
    where the minute or the rate moved."""
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        bus.publish(CLOCK, {"time": 23400, "speed_up": 4})
        bus.drain()
        assert await station.heard(1) == [b"<JC 390 4>"]
        bus.publish(CLOCK, {"time": 23404, "speed_up": 4})
        bus.drain()
        await station.heard_nothing_more()
        bus.publish(CLOCK, {"time": 23460, "speed_up": 4})
        bus.drain()
        assert await station.heard(1) == [b"<JC 391 4>"]
        bus.publish(CLOCK, {"time": 23461, "speed_up": 2})
        bus.drain()
        assert await station.heard(1) == [b"<JC 391 2>"]


def test_a_clock_that_cannot_be_read_sends_nothing() -> None:
    asyncio.run(_clock_that_cannot_be_read_sends_nothing())


async def _clock_that_cannot_be_read_sends_nothing() -> None:
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        bus.publish(CLOCK, {"time": -1, "speed_up": 4})
        bus.drain()
        await station.heard_nothing_more()


def test_a_clock_past_day_0_sends_its_time_of_day() -> None:
    asyncio.run(_clock_past_day_0_sends_its_time_of_day())


async def _clock_past_day_0_sends_its_time_of_day() -> None:
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        bus.publish(CLOCK, {"time": 108000, "speed_up": 4})
        bus.drain()
        assert await station.heard(1) == [b"<JC 360 4>"]


def test_the_held_clock_is_sent_on_connect_and_after_a_restart() -> None:
    asyncio.run(_held_clock_is_sent_on_connect_and_after_a_restart())


async def _held_clock_is_sent_on_connect_and_after_a_restart() -> None:
    bus, _ = bus_and_tap()
    bus.publish(CLOCK, {"time": 23400, "speed_up": 4})
    wanted(bus, POINT, "5", {"addr": "5", "position": "thrown"})
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        assert await station.heard(2) == [b"<a 2 0 1>", b"<JC 390 4>"]
        await station.heard_nothing_more()
        station.says(EMPTY)
        assert await station.heard(5) == [
            MARK,
            *ASKS,
            b"<a 2 0 1>",
            b"<JC 390 4>",
        ]
        await station.heard_nothing_more()


def test_a_cleared_clock_is_not_sent_on_the_next_connect() -> None:
    asyncio.run(_cleared_clock_is_not_sent_on_the_next_connect())


async def _cleared_clock_is_not_sent_on_the_next_connect() -> None:
    """A railroad load clears the row. Nothing is sent for it, and the
    clock it held is not the next railroad's."""
    bus, _ = bus_and_tap()
    bus.publish(CLOCK, {"time": 23400, "speed_up": 4})
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        assert await station.heard(1) == [b"<JC 390 4>"]
        bus.clear(CLOCK)
        bus.drain()
        await station.heard_nothing_more()
        station.hangs_up()
        again = await port.opened(2)
        await again.heard_nothing_more()


def test_a_railroad_load_sends_the_next_clock_whatever_the_last_was() -> None:
    asyncio.run(_railroad_load_sends_the_next_clock_whatever_the_last_was())


async def _railroad_load_sends_the_next_clock_whatever_the_last_was() -> None:
    """The station's clock has run on since the last `<JC>`, so the next
    railroad's first clock goes out even at the same minute and rate."""
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        bus.publish(CLOCK, {"time": 23400, "speed_up": 4})
        bus.drain()
        assert await station.heard(1) == [b"<JC 390 4>"]
        bus.clear(CLOCK)
        bus.publish(RAILROAD, {"name": "yard"})
        bus.publish(CLOCK, {"time": 23400, "speed_up": 4})
        bus.drain()
        assert await station.heard(1) == [b"<JC 390 4>"]


def test_a_clock_the_station_says_is_not_published() -> None:
    asyncio.run(_clock_the_station_says_is_not_published())


async def _clock_the_station_says_is_not_published() -> None:
    """The clock goes one way: the station's own echo, or another client's
    `<JC>`, is a message and nothing on the bus."""
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        station.says(b"<jC 390 4>")
        await asyncio.sleep(QUIET_S)
        bus.drain()
        assert CLOCK not in tap.topics()
        assert "tc49/layout/clock_wanted" not in tap.topics()


# -- CV requests (#431) ---------------------------------------------------

CV_ASKED = "tc49/layout/cv_asked"
CV_ANSWERED = "tc49/layout/cv_answered"

READ = {"id": "k3x9-1", "track": "programming", "cv": 8}
WRITE = {"id": "k3x9-2", "track": "main", "addr": "11", "cv": 5, "value": 84}


def test_the_cv_topics_are_the_inventorys() -> None:
    assert translator.CV_ASKED == CV_ASKED
    assert translator.CV_ANSWERED == CV_ANSWERED
    assert CV_ASKED in TOPICS
    assert CV_ANSWERED in TOPICS


async def asked(bus: InProcessBus, *requests: Payload) -> None:
    """Each of `requests` asked on `cv_asked`, and the app has acted on
    them."""
    for request in requests:
        bus.publish(CV_ASKED, request)
    bus.drain()
    await asyncio.sleep(QUIET_S)


async def answered(bus: InProcessBus, tap: Tap) -> list[Payload]:
    """What has been answered on `cv_answered` so far."""
    await asyncio.sleep(QUIET_S)
    bus.drain()
    return tap.values(CV_ANSWERED)


def test_a_cv_request_becomes_a_command_and_its_reply_the_answer() -> None:
    asyncio.run(_cv_request_becomes_a_command_and_its_reply_the_answer())


async def _cv_request_becomes_a_command_and_its_reply_the_answer() -> None:
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        await hears(station, b"<p1>")
        await asked(bus, READ)
        assert await station.heard(1) == [b"<R 8 32000 1>"]
        assert await answered(bus, tap) == []
        await hears(station, b"<r32000|1|8 151>")
        assert await answered(bus, tap) == [{"id": "k3x9-1", "cv": 8, "value": 151}]


def test_a_write_on_the_programming_track_is_answered_by_its_reply() -> None:
    asyncio.run(_write_on_the_programming_track_is_answered_by_its_reply())


async def _write_on_the_programming_track_is_answered_by_its_reply() -> None:
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        await hears(station, b"<p1>")
        await asked(bus, {"id": "w1", "track": "programming", "cv": 5, "value": 84})
        assert await station.heard(1) == [b"<W 5 84 32000 1>"]
        await hears(station, b"<r32000|1|5 84>")
        assert await answered(bus, tap) == [{"id": "w1", "cv": 5, "value": 84}]


def test_two_requests_go_one_after_the_other() -> None:
    asyncio.run(_two_requests_go_one_after_the_other())


async def _two_requests_go_one_after_the_other() -> None:
    """The station takes one programming command at a time and refuses the
    next with `<X>` while it runs."""
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        await hears(station, b"<p1>")
        await asked(bus, READ, {**READ, "id": "k3x9-3", "cv": 7})
        assert await station.heard(1) == [b"<R 8 32000 1>"]
        await station.heard_nothing_more()
        await hears(station, b"<r32000|1|8 151>")
        assert await station.heard(1) == [b"<R 7 32000 2>"]
        await hears(station, b"<r32000|2|7 96>")
        assert await answered(bus, tap) == [
            {"id": "k3x9-1", "cv": 8, "value": 151},
            {"id": "k3x9-3", "cv": 7, "value": 96},
        ]


def test_a_negative_reply_is_answered_failed() -> None:
    asyncio.run(_negative_reply_is_answered_failed())


async def _negative_reply_is_answered_failed() -> None:
    """A read says which of three things went wrong; a write says `-1` for
    all of them."""
    for said, why in (
        (b"<r32000|1|8 -1>", "no acknowledgement"),
        (b"<r32000|1|8 -2>", "cannot measure current"),
        (b"<r32000|1|8 -3>", "no programming track"),
    ):
        bus, tap = bus_and_tap()
        port = Port()
        async with running(bus, port):
            station = await port.opened()
            await hears(station, b"<p1>")
            await asked(bus, READ)
            await station.heard(1)
            await hears(station, said)
            [answer] = await answered(bus, tap)
            assert set(answer) == {"id", "cv", "failed"}
            assert (answer["id"], answer["cv"]) == ("k3x9-1", 8)
            assert why in answer["failed"]

    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        await hears(station, b"<p1>")
        await asked(bus, {"id": "w1", "track": "programming", "cv": 5, "value": 84})
        await station.heard(1)
        await hears(station, b"<r32000|1|5 -1>")
        [answer] = await answered(bus, tap)
        assert "not acknowledged" in answer["failed"]


def test_a_refusal_fails_the_outstanding_command() -> None:
    asyncio.run(_refusal_fails_the_outstanding_command())


async def _refusal_fails_the_outstanding_command() -> None:
    """An `<X>` names no command and no client, so one that arrives while a
    command is outstanding fails it. With none outstanding it is another
    client's and is passed over."""
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        await hears(station, b"<p1>", b"<X>")
        assert await answered(bus, tap) == []

        await asked(bus, READ, {**READ, "id": "k3x9-3", "cv": 7})
        assert await station.heard(1) == [b"<R 8 32000 1>"]
        await hears(station, b"<X>")
        [answer] = await answered(bus, tap)
        assert answer["id"] == "k3x9-1"
        assert "refused" in answer["failed"]
        assert await station.heard(1) == [b"<R 7 32000 2>"]


def test_another_clients_reply_is_not_taken() -> None:
    asyncio.run(_another_clients_reply_is_not_taken())


async def _another_clients_reply_is_not_taken() -> None:
    """Another first number, another second number, another CV: each is a
    reply to some other command."""
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        await hears(station, b"<p1>")
        await asked(bus, READ)
        assert await station.heard(1) == [b"<R 8 32000 1>"]
        await hears(station, b"<r0|82|8 3>", b"<r32000|9|8 3>", b"<r32000|1|7 3>")
        assert await answered(bus, tap) == []
        await hears(station, b"<r32000|1|8 151>")
        assert await answered(bus, tap) == [{"id": "k3x9-1", "cv": 8, "value": 151}]


def test_a_command_with_no_reply_is_answered_failed_at_the_limit() -> None:
    asyncio.run(_command_with_no_reply_is_answered_failed_at_the_limit())


async def _command_with_no_reply_is_answered_failed_at_the_limit() -> None:
    """The limit is below the ten polls that lower the link, so the link
    stays up and the next request goes. A late reply to the first then
    matches nothing."""
    bus, tap = bus_and_tap()
    port = Port()
    clock = [0.0]
    async with running(
        bus,
        port,
        poll_s=FAST_POLL_S,
        now=lambda: clock[0],
        cv_limit_s=3 * FAST_POLL_S,
    ):
        station = await port.opened()
        await hears(station, b"<p1>")
        await asked(bus, READ, {**READ, "id": "k3x9-3", "cv": 7})
        clock[0] = 2 * FAST_POLL_S
        await asyncio.sleep(QUIET_S)
        assert await answered(bus, tap) == []

        clock[0] = 3 * FAST_POLL_S
        await asyncio.sleep(QUIET_S)
        [answer] = await answered(bus, tap)
        assert answer["id"] == "k3x9-1"
        assert "no reply" in answer["failed"]
        heard = await station.heard_so_far()
        assert b"<R 7 32000 2>" in heard
        assert b"<s>" in heard
        assert b"<JM 32000>" in heard

        await hears(station, b"<r32000|1|8 151>")
        assert len(await answered(bus, tap)) == 1
        await hears(station, b"<r32000|2|7 96>")
        assert (await answered(bus, tap))[-1] == {
            "id": "k3x9-3",
            "cv": 7,
            "value": 96,
        }


def test_a_request_with_the_link_down_is_answered_failed() -> None:
    asyncio.run(_request_with_the_link_down_is_answered_failed())


async def _request_with_the_link_down_is_answered_failed() -> None:
    """Nothing is queued for the connect: a request is an event, not a
    desired value."""
    unreachable = {"id": "k3x9-1", "cv": 8, "failed": "DCC-EX not reachable"}
    bus, tap = bus_and_tap()
    port = Port()
    app = DccEx(bus, connect=port.connect, poll_s=NEVER_S)
    bus.drain()
    await asked(bus, READ)
    assert await answered(bus, tap) == [unreachable]
    keeping = asyncio.create_task(app.run())
    try:
        station = await port.opened()
        await asked(bus, READ)
        assert await answered(bus, tap) == [unreachable, unreachable]
        await hears(station, b"<p1>")
        await station.heard_nothing_more()
    finally:
        keeping.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await keeping


def test_a_write_on_the_main_is_answered_as_sent() -> None:
    asyncio.run(_write_on_the_main_is_answered_as_sent())


async def _write_on_the_main_is_answered_as_sent() -> None:
    """The station sends no reply to `<w>`, and takes it while a programming
    command runs."""
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        await hears(station, b"<p1>")
        await asked(bus, WRITE)
        assert await station.heard(1) == [b"<w 11 5 84>"]
        assert tap.values(CV_ANSWERED) == [{"id": "k3x9-2", "cv": 5, "value": 84}]

        await asked(bus, READ)
        assert await station.heard(1) == [b"<R 8 32000 1>"]
        await asked(bus, WRITE)
        assert await station.heard(1) == [b"<w 11 5 84>"]
        assert tap.values(CV_ANSWERED)[-1] == {"id": "k3x9-2", "cv": 5, "value": 84}


def test_a_request_is_not_sent_again_after_a_reconnect() -> None:
    asyncio.run(_request_is_not_sent_again_after_a_reconnect())


async def _request_is_not_sent_again_after_a_reconnect() -> None:
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        first = await port.opened()
        await hears(first, b"<p1>")
        await asked(bus, READ, {**READ, "id": "k3x9-3", "cv": 7})
        assert await first.heard(1) == [b"<R 8 32000 1>"]
        first.hangs_up()
        second = await port.opened(2)
        answers = await answered(bus, tap)
        assert [answer["id"] for answer in answers] == ["k3x9-1", "k3x9-3"]
        assert all("stopped answering" in answer["failed"] for answer in answers)
        await second.heard_nothing_more()


def test_a_station_restart_fails_the_outstanding_command() -> None:
    asyncio.run(_station_restart_fails_the_outstanding_command())


async def _station_restart_fails_the_outstanding_command() -> None:
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        await hears(station, b"<p1>")
        await asked(bus, READ)
        assert await station.heard(1) == [b"<R 8 32000 1>"]
        await hears(station, EMPTY)
        [answer] = await answered(bus, tap)
        assert "stopped answering" in answer["failed"]
        assert await station.heard(3) == [MARK, *ASKS]
        await station.heard_nothing_more()


def test_a_request_that_cannot_be_read_is_answered_where_its_id_reads() -> None:
    asyncio.run(_request_that_cannot_be_read_is_answered_where_its_id_reads())


async def _request_that_cannot_be_read_is_answered_where_its_id_reads() -> None:
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        await hears(station, b"<p1>")
        await asked(bus, {"id": "u1", "track": "siding", "cv": 8})
        await asked(bus, {"track": "programming", "cv": 8})
        assert await answered(bus, tap) == [
            {"id": "u1", "failed": "the request could not be read"}
        ]
        await station.heard_nothing_more()


def test_a_request_the_station_cannot_serve_is_answered_failed() -> None:
    asyncio.run(_request_the_station_cannot_serve_is_answered_failed())


async def _request_the_station_cannot_serve_is_answered_failed() -> None:
    """The three combinations `layout` refuses (rails49/control#1613), should
    one reach here, and an address the station cannot take."""
    without_addr = {k: v for k, v in WRITE.items() if k != "addr"}
    refused: list[Payload] = [
        {**READ, "track": "main", "addr": "11"},
        without_addr,
        {**READ, "addr": "11"},
        {**WRITE, "addr": "0"},
        {**WRITE, "addr": "10240"},
        {**WRITE, "addr": "LT3"},
    ]
    bus, tap = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        await hears(station, b"<p1>")
        await asked(bus, *refused)
        answers = await answered(bus, tap)
        assert [(a["id"], a["cv"]) for a in answers] == [
            (r["id"], r["cv"]) for r in refused
        ]
        assert all(set(a) == {"id", "cv", "failed"} for a in answers)
        assert "'LT3' is no locomotive address" in answers[-1]["failed"]
        await station.heard_nothing_more()


# -- standing the railroad down -------------------------------------------


def test_a_clean_exit_zeroes_every_locomotive_and_switches_the_track_off() -> None:
    asyncio.run(_clean_exit_zeroes_every_locomotive_and_switches_the_track_off())


async def _clean_exit_zeroes_every_locomotive_and_switches_the_track_off() -> None:
    """The process ending is not by itself an instruction to the railroad, so
    the exit is one: zero to every locomotive commanded, in the order they
    were, and only then the power (#314). Cutting the supply first would
    leave the speeds in the station's slots for the next power-on to
    resume."""
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port) as app:
        station = await port.opened()
        wanted(bus, TRACK, "", {"power": "on"})
        wanted(bus, TRACTION, "10", {"addr": "10", "speed": 0.5})
        wanted(bus, TRACTION, "11", {"addr": "11", "speed": -1.0})
        bus.drain()
        assert await station.heard(3) == [b"<1>", b"<t 10 63 1>", b"<t 11 126 0>"]

        await app.shutdown()
        assert await station.heard(3) == [b"<t 10 0 1>", b"<t 11 0 1>", b"<0>"]


def test_standing_down_a_railroad_that_was_never_reached_sends_nothing() -> None:
    asyncio.run(_standing_down_a_railroad_that_was_never_reached_sends_nothing())


async def _standing_down_a_railroad_that_was_never_reached_sends_nothing() -> None:
    """A station the link never opened to is one this app was not driving.
    `_send` drops rather than queues, so the exit is silent rather than a
    backlog waiting for a connection that is not coming."""
    bus, _ = bus_and_tap()
    app = DccEx(bus, connect=Port().connect)
    bus.drain()
    await app.shutdown()  # no link, no writer, and nothing raised


# -- the journal: what the station said, kept (ADR-0022) ------------------

AT = "2026-10-12T18:00:12.345+00:00"
"""The stamp every line here carries, so a line is asserted whole: when a
line arrived is the journal's clock and not this app's state."""

INVERT = b"<* TRACK C INVERT (fast) *>"
"""A reverser flipping district C the way it is meant to. The translator
reads no fact out of it — it is in neither `replies`' diagnostics nor
anything this app acts on — and the journal keeps it, because telling a good
flip from one that did not clear a short is a rule the page applies to the
file afterwards (ADR-0022 d.3)."""


def kept(path: Path) -> list[dict[str, object]]:
    """The journal as it stands, one object per line.

    Read while the app is still running, which is the state the file is read
    in: letting the link go writes a `down` line of its own.
    """
    return [json.loads(said) for said in path.read_text().splitlines()]


def journal(tmp_path: Path) -> tuple[Journal, Path]:
    """A journal on a file of the test's own, with the suite's own stamp."""
    path = tmp_path / "journal.jsonl"
    return Journal(path, at=lambda: AT), path


def test_a_line_about_a_district_carries_its_mode_and_its_limit(
    tmp_path: Path,
) -> None:
    asyncio.run(_line_about_a_district_carries_its_mode_and_its_limit(tmp_path))


async def _line_about_a_district_carries_its_mode_and_its_limit(
    tmp_path: Path,
) -> None:
    """The one thing a reader of the file cannot get back afterwards: what
    the district was set to and allowed when the line arrived (d.2).

    The flip itself is kept verbatim, `<` and `>` included, and nothing is
    read out of it: a `TRACK C INVERT` is a line this app has no fact for.
    """
    bus, _ = bus_and_tap()
    bus.publish(RAILROAD, {"name": "yard"})
    bus.drain()
    port = Port()
    kept_in, path = journal(tmp_path)
    async with running(bus, port, journal=kept_in):
        station = await port.opened()
        station.says(
            b"<iDCC-EX V-5.6.4 / ESP32 / EXCSB1_WITH_EX8874 G-v5.6.4-rails49.1>",
            b"<= C MAIN A>",
            b"<jG 2000 250 500 1500>",
            INVERT,
        )
        await asyncio.sleep(QUIET_S)
        assert kept(path)[-1] == {
            "at": AT,
            "railroad": "yard",
            "build": "v5.6.4-rails49.1",
            "said": "<* TRACK C INVERT (fast) *>",
            "district": "C",
            "mode": "MAIN_AUTO",
            "limit": 500,
        }


def test_a_power_line_is_kept_and_the_lines_that_say_what_it_meant_are_not(
    tmp_path: Path,
) -> None:
    asyncio.run(
        _power_line_is_kept_and_the_lines_that_say_what_it_meant_are_not(tmp_path)
    )


async def _power_line_is_kept_and_the_lines_that_say_what_it_meant_are_not(
    tmp_path: Path,
) -> None:
    """Every `<p…>` and every `<* TRACK … *>`, and nothing else on the port:
    the mode, the limit and the banner are read for the fields a line
    carries and are not lines of their own (d.2)."""
    bus, _ = bus_and_tap()
    port = Port()
    kept_in, path = journal(tmp_path)
    async with running(bus, port, journal=kept_in):
        station = await port.opened()
        station.says(
            b"<= A MAIN>",
            b"<jG 2000>",
            b"<iDCC-EX V-5.6.4 / ESP32 / EXCSB1_WITH_EX8874 G-v5.6.4-rails49.1>",
            b"<p1 A>",
            b"<H 12 1>",
            b"<l 3 1 191 0>",
        )
        await asyncio.sleep(QUIET_S)
        assert [line.get("said") for line in kept(path)] == [None, "<p1 A>"]
        assert kept(path)[-1] == {
            "at": AT,
            "railroad": "",
            "build": "v5.6.4-rails49.1",
            "said": "<p1 A>",
            "district": "A",
            "mode": "MAIN",
            "limit": 2000,
        }


def test_a_district_the_station_has_said_nothing_about_carries_neither(
    tmp_path: Path,
) -> None:
    asyncio.run(_district_the_station_has_said_nothing_about_carries_neither(tmp_path))


async def _district_the_station_has_said_nothing_about_carries_neither(
    tmp_path: Path,
) -> None:
    """`null` and not a number somebody could count: the first second of a
    link is a station that has been asked and has not answered yet."""
    bus, _ = bus_and_tap()
    port = Port()
    kept_in, path = journal(tmp_path)
    async with running(bus, port, journal=kept_in):
        station = await port.opened()
        station.says(b"<p0 B>")
        await asyncio.sleep(QUIET_S)
        assert kept(path)[-1]["district"] == "B"
        assert kept(path)[-1]["mode"] is None
        assert kept(path)[-1]["limit"] is None


def test_a_power_line_naming_no_district_is_no_line_at_all(tmp_path: Path) -> None:
    asyncio.run(_power_line_naming_no_district_is_no_line_at_all(tmp_path))


async def _power_line_naming_no_district_is_no_line_at_all(tmp_path: Path) -> None:
    """The bare `<p0>`/`<p1>` and the `MAIN`, `PROG` and `JOIN` lines. The
    station prints them after a line per district and they say nothing those
    do not, so the journal keeps none of them (d.2 as amended, #269).

    The link is up all the same: the link is the station having answered and
    never what the journal made of what it said.
    """
    bus, _ = bus_and_tap()
    port = Port()
    kept_in, path = journal(tmp_path)
    async with running(bus, port, journal=kept_in):
        station = await port.opened()
        station.says(b"<p1>", b"<p1 MAIN>", b"<p1 PROG>", b"<p1 JOIN>", b"<p0>")
        await asyncio.sleep(QUIET_S)
        assert [line.get("said") for line in kept(path)] == [None]
        assert kept(path)[0]["link"] == "up"


def test_a_power_line_saying_what_the_last_one_said_is_not_a_line(
    tmp_path: Path,
) -> None:
    asyncio.run(_power_line_saying_what_the_last_one_said_is_not_a_line(tmp_path))


async def _power_line_saying_what_the_last_one_said_is_not_a_line(
    tmp_path: Path,
) -> None:
    """The word moving and not every sentence about it, which is the rule the
    link row is already on (d.2 as amended).

    The station answers the one-second poll with a line per district, so a
    journal that kept every one of them would grow by half a million lines a
    day on a railroad where nothing happened (#269).
    """
    bus, _ = bus_and_tap()
    port = Port()
    kept_in, path = journal(tmp_path)
    async with running(bus, port, journal=kept_in):
        station = await port.opened()
        station.says(b"<p1 A>", b"<p1 A>", b"<p1 A>", b"<p0 A>", b"<p0 A>")
        await asyncio.sleep(QUIET_S)
        assert [line["said"] for line in kept(path) if "said" in line] == [
            "<p1 A>",
            "<p0 A>",
        ]


def test_a_power_line_is_held_against_the_last_one_about_its_district(
    tmp_path: Path,
) -> None:
    asyncio.run(_power_line_is_held_against_the_last_one_about_its_district(tmp_path))


async def _power_line_is_held_against_the_last_one_about_its_district(
    tmp_path: Path,
) -> None:
    """One district at a time: the poll prints every district on one breath,
    so a line held against the last line of any district would keep one
    district's power and drop the rest."""
    bus, _ = bus_and_tap()
    port = Port()
    kept_in, path = journal(tmp_path)
    async with running(bus, port, journal=kept_in):
        station = await port.opened()
        station.says(b"<p1 A>", b"<p1 B>", b"<p1 A>", b"<p1 B>", b"<p0 B>")
        await asyncio.sleep(QUIET_S)
        assert [line["said"] for line in kept(path) if "said" in line] == [
            "<p1 A>",
            "<p1 B>",
            "<p0 B>",
        ]


def test_a_power_line_whose_district_was_set_to_another_mode_is_a_line(
    tmp_path: Path,
) -> None:
    asyncio.run(_power_line_whose_district_was_set_to_another_mode_is_a_line(tmp_path))


async def _power_line_whose_district_was_set_to_another_mode_is_a_line(
    tmp_path: Path,
) -> None:
    """What a line says is the line and not the station's words alone: the
    **mode** and the **limit** it carries are the part a reader cannot get
    back afterwards, so a district set to another mode says something new
    about itself in the same words (d.2 as amended)."""
    bus, _ = bus_and_tap()
    port = Port()
    kept_in, path = journal(tmp_path)
    async with running(bus, port, journal=kept_in):
        station = await port.opened()
        station.says(b"<= A MAIN>", b"<p1 A>", b"<= A MAIN A>", b"<p1 A>")
        await asyncio.sleep(QUIET_S)
        assert [line["mode"] for line in kept(path) if "said" in line] == [
            "MAIN",
            "MAIN_AUTO",
        ]


def test_a_track_diagnostic_is_a_line_every_time_the_station_says_it(
    tmp_path: Path,
) -> None:
    asyncio.run(_track_diagnostic_is_a_line_every_time_the_station_says_it(tmp_path))


async def _track_diagnostic_is_a_line_every_time_the_station_says_it(
    tmp_path: Path,
) -> None:
    """A flip said twice is two flips. Only the `<p…>` is held against the
    last one: a district that flipped, flipped again and tripped is a reading
    the page makes of how close together they were (d.3)."""
    bus, _ = bus_and_tap()
    port = Port()
    kept_in, path = journal(tmp_path)
    async with running(bus, port, journal=kept_in):
        station = await port.opened()
        station.says(INVERT, INVERT)
        await asyncio.sleep(QUIET_S)
        assert [line["said"] for line in kept(path) if "said" in line] == [
            INVERT.decode(),
            INVERT.decode(),
        ]


def test_the_first_power_line_after_the_link_came_back_is_a_line(
    tmp_path: Path,
) -> None:
    asyncio.run(_first_power_line_after_the_link_came_back_is_a_line(tmp_path))


async def _first_power_line_after_the_link_came_back_is_a_line(
    tmp_path: Path,
) -> None:
    """What the station last said goes with the link, here as everywhere
    else: the station on the far end of the next one may be another one, and
    the journal says what it is in rather than nothing at all
    (`_forget`)."""
    bus, _ = bus_and_tap()
    port = Port()
    kept_in, path = journal(tmp_path)
    async with running(bus, port, journal=kept_in):
        first = await port.opened()
        first.says(b"<p1 A>")
        await asyncio.sleep(QUIET_S)
        first.hangs_up()
        second = await port.opened(2)
        second.says(b"<p1 A>")
        await asyncio.sleep(QUIET_S)
        assert [line["said"] for line in kept(path) if "said" in line] == [
            "<p1 A>",
            "<p1 A>",
        ]


def test_the_first_power_line_after_a_restart_is_a_line(tmp_path: Path) -> None:
    asyncio.run(_first_power_line_after_a_restart_is_a_line(tmp_path))


async def _first_power_line_after_a_restart_is_a_line(tmp_path: Path) -> None:
    """The link did not go, so nothing else says the station came up again:
    a journal that dropped the first `<p…>` after a restart would say the
    district had been on across it (ADR-0021 d.4)."""
    bus, _ = bus_and_tap()
    port = Port()
    kept_in, path = journal(tmp_path)
    async with running(bus, port, journal=kept_in):
        station = await port.opened()
        station.says(b"<p1 A>")
        await asyncio.sleep(QUIET_S)
        station.says(EMPTY, b"<p1 A>")
        await asyncio.sleep(QUIET_S)
        assert [line["said"] for line in kept(path) if "said" in line] == [
            "<p1 A>",
            "<p1 A>",
        ]


def test_the_link_going_down_and_up_is_a_line_each(tmp_path: Path) -> None:
    asyncio.run(_link_going_down_and_up_is_a_line_each(tmp_path))


async def _link_going_down_and_up_is_a_line_each(tmp_path: Path) -> None:
    """The word moving and not every sentence about it: a connect retried
    against a station that is not there says `down` on the row each time and
    writes one line (d.2).

    A process that has just started has a link that is down and has not gone
    anywhere, so the first line is the first `up`.
    """
    bus, _ = bus_and_tap()
    port = Port()
    kept_in, path = journal(tmp_path)
    async with running(bus, port, journal=kept_in):
        first = await port.opened()
        first.says(b"<p1>")
        await asyncio.sleep(QUIET_S)
        first.hangs_up()
        second = await port.opened(2)
        second.says(b"<p1>")
        await asyncio.sleep(QUIET_S)
        assert [line.get("link") for line in kept(path) if "link" in line] == [
            "up",
            "down",
            "up",
        ]


def test_a_link_the_mirror_closed_says_so(tmp_path: Path) -> None:
    asyncio.run(_link_the_mirror_closed_says_so(tmp_path))


async def _link_the_mirror_closed_says_so(tmp_path: Path) -> None:
    """The connection to the mirror ended under a station that was
    answering: `why` is `closed`, which a container restart reads as."""
    bus, _ = bus_and_tap()
    port = Port()
    kept_in, path = journal(tmp_path)
    async with running(bus, port, journal=kept_in):
        first = await port.opened()
        first.says(b"<p1>")
        await asyncio.sleep(QUIET_S)
        first.hangs_up()
        await port.opened(2)
        assert kept(path)[-1] == {
            "at": AT,
            "railroad": "",
            "build": "",
            "link": "down",
            "why": "closed",
        }


def test_a_link_the_station_went_quiet_on_says_so(tmp_path: Path) -> None:
    asyncio.run(_link_the_station_went_quiet_on_says_so(tmp_path))


async def _link_the_station_went_quiet_on_says_so(tmp_path: Path) -> None:
    """Ten polls unanswered on a connection that stays open: `why` is
    `silent`, which a USB or power fault reads as."""
    bus, _ = bus_and_tap()
    port = Port()
    clock = [0.0]
    kept_in, path = journal(tmp_path)
    async with running(
        bus, port, poll_s=FAST_POLL_S, now=lambda: clock[0], journal=kept_in
    ):
        station = await port.opened()
        station.says(b"<p1>")
        await asyncio.sleep(QUIET_S)
        clock[0] = 10 * FAST_POLL_S
        await asyncio.sleep(QUIET_S)
        links = [line for line in kept(path) if "link" in line]
        assert [line["link"] for line in links] == ["up", "down"]
        assert links[-1]["why"] == "silent"


def test_a_link_this_app_let_go_of_says_so(tmp_path: Path) -> None:
    asyncio.run(_link_this_app_let_go_of_says_so(tmp_path))


async def _link_this_app_let_go_of_says_so(tmp_path: Path) -> None:
    """The app shutting down, which cancels the link: `why` is `stopped`.
    An `up` line carries no `why`."""
    bus, _ = bus_and_tap()
    port = Port()
    kept_in, path = journal(tmp_path)
    async with running(bus, port, journal=kept_in):
        station = await port.opened()
        station.says(b"<p1>")
        await asyncio.sleep(QUIET_S)
    links = [line for line in kept(path) if "link" in line]
    assert [line["link"] for line in links] == ["up", "down"]
    assert "why" not in links[0]
    assert links[-1]["why"] == "stopped"


def test_a_restart_is_a_line(tmp_path: Path) -> None:
    asyncio.run(_restart_is_a_line(tmp_path))


async def _restart_is_a_line(tmp_path: Path) -> None:
    """The stash read back empty, which every boot clears (ADR-0021 d.4).
    The link did not go, so nothing says it on the row: this is the only
    record that the station came up again."""
    bus, _ = bus_and_tap()
    port = Port()
    kept_in, path = journal(tmp_path)
    async with running(bus, port, journal=kept_in):
        station = await port.opened()
        station.says(b"<p1>")
        await asyncio.sleep(QUIET_S)
        station.says(EMPTY)
        await asyncio.sleep(QUIET_S)
        assert [line for line in kept(path) if "restart" in line] == [
            {"at": AT, "railroad": "", "build": "", "restart": True}
        ]


def test_with_no_journal_nothing_is_written(tmp_path: Path) -> None:
    asyncio.run(_with_no_journal_nothing_is_written(tmp_path))


async def _with_no_journal_nothing_is_written(tmp_path: Path) -> None:
    """A box given no file keeps no journal, and the app is the app it was:
    the station still hears the two questions, and nothing is created
    anywhere (ADR-0022 d.1)."""
    bus, _ = bus_and_tap()
    port = Port()
    async with running(bus, port):
        station = await port.opened()
        station.says(b"<p1 A>", INVERT)
        await asyncio.sleep(QUIET_S)
    assert list(tmp_path.iterdir()) == []


# -- the log: a line where start runs again (#364) -------------------------


def test_the_log_says_when_the_link_goes_and_comes_back(
    caplog: pytest.LogCaptureFixture,
) -> None:
    asyncio.run(_log_says_when_the_link_goes_and_comes_back(caplog))


async def _log_says_when_the_link_goes_and_comes_back(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """One line each, and none for a retry that changes only the detail:
    `start` runs on each connect, and the line explains its output."""
    bus, _ = bus_and_tap()
    port = Port()
    with caplog.at_level(logging.WARNING):
        async with running(bus, port):
            first = await port.opened()
            first.says(b"<p1>")
            await asyncio.sleep(QUIET_S)
            first.hangs_up()
            second = await port.opened(2)
            second.says(b"<p1>")
            await asyncio.sleep(QUIET_S)
            said = [record.getMessage() for record in caplog.records]
    assert [line.split(":")[0] for line in said] == [
        "the station answers, so start runs",
        "the link is down",
        "the station answers, so start runs",
    ]


def test_the_log_says_when_the_station_restarts(
    caplog: pytest.LogCaptureFixture,
) -> None:
    asyncio.run(_log_says_when_the_station_restarts(caplog))


async def _log_says_when_the_station_restarts(
    caplog: pytest.LogCaptureFixture,
) -> None:
    bus, _ = bus_and_tap()
    port = Port()
    with caplog.at_level(logging.WARNING):
        async with running(bus, port):
            station = await port.opened()
            station.says(b"<p1>")
            await asyncio.sleep(QUIET_S)
            caplog.clear()
            station.says(EMPTY)
            await asyncio.sleep(QUIET_S)
            assert [record.getMessage() for record in caplog.records] == [
                "the station restarted, so start runs again"
            ]
