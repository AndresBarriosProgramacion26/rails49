"""Translate layout-bus device state over one connection to dccex-usb."""

import asyncio
import contextlib
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable
from typing import NamedTuple, cast

from bus.bus import Bus, Payload
from bus.inventory import MAIN, OFF, ON, device_topic, split_device

from dccex import commands, replies, script
from dccex.journal import Journal, Line
from dccex.rows import (
    CvRequest,
    clock,
    commanded_power,
    cv_request,
    desired_aspect,
    desired_function,
    desired_position,
    desired_speed,
    readable_id,
)
from dccex.store import Scripts, Unanswered

_log = logging.getLogger(__name__)

ID = "dccex"
"""What this app calls itself on its link row where it is started with no
other name: the package's, because a name has to come from somewhere. A
value and not a contract — the id is whatever the publisher calls itself, it
appears in no drawing, no configuration and no list of ours, and nothing but
`layout` reads the row it keys (control ADR-0059)."""

HOST = "mirror"
PORT = 2560
"""The mirror's address where this app is given no other: the service of that
name beside this one on the box, on the port `dccex-usb` listens on
(`compose.box.yaml`)."""

RAILROAD = "tc49/layout/state/railroad"

WANTED = "tc49/layout/state/wanted/#"

WANTED_TRACTION = "tc49/layout/state/wanted/traction"
WANTED_FUNCTION = "tc49/layout/state/wanted/function"
WANTED_POINT = "tc49/layout/state/wanted/point"
WANTED_SIGNAL = "tc49/layout/state/wanted/signal"
WANTED_TRACK = "tc49/layout/state/wanted/track"

ALIVE_CONFIRMED = "tc49/layout/alive_confirmed"
"""Published by `layout` once a second while it is up (rails49/control#716)."""

CLOCK = "tc49/layout/state/clock"
"""The fast clock, said by `layout` once a second while a railroad is loaded
and cleared when another is (control ADR-0090)."""

CV_ASKED = "tc49/layout/cv_asked"
"""A CV request (rails49/control#1612). An event: a request is not a desired
value, is not held and is never sent again."""

CV_ANSWERED = "tc49/layout/cv_answered"
"""The answer to a CV request (rails49/control#1612), an event like the
request."""

CV_LIMIT_S = 10.0
"""How long a programming command may go without a reply before its request
is answered `failed`. Counted from the moment the command is sent and checked
once a poll, so the answer comes 10 to 11 s after it."""

SCRIPT_ROW = {
    WANTED_TRACK: script.ROW_POWER,
    WANTED_POINT: script.ROW_POINT,
    WANTED_SIGNAL: script.ROW_SIGNAL,
    WANTED_TRACTION: script.ROW_TRACTION,
    WANTED_FUNCTION: script.ROW_FUNCTION,
}
"""What a script calls each row this app acts on. The bus carries the
railroad's power on `wanted/track` and a script is written about `power`: the
topic is the contract's word and the other is the one a person writes in a
document (`bus`'s `docs/BUS.md`, *Device vocabulary*, GLOSSARY.md
**script**)."""

WANTED_BY_ROW = {row: topic for topic, row in SCRIPT_ROW.items()}

REPORTED_EVENT = {
    script.ROW_POWER: script.REPORTED_POWER,
    script.ROW_POINT: script.REPORTED_POINT,
    script.DISTRICT: script.REPORTED_DISTRICT,
}
"""What the station reports that `t.reported` reads and a handler is keyed on
a change of, and the event each is: power, turnouts and a district's record.
Anything else is `reported_message` (ADR-0013 d.3 as amended by ADR-0029)."""

TEXT = "tc49/ui/state/text"
"""Where a text widget's text is posted, the widget's name the last level
(control ADR-0087, ADR-0029 d.1)."""

TRIPPED = "tripped"
ALERT = "alert"
UNKNOWN = "unknown"
"""The states a district's record carries beside `on` and `off`: cut by the
station, near its limit, and not read because the link is gone (ADR-0029
d.2)."""

DEVICE_TRACK = "tc49/layout/state/device/track"
DEVICE_LINK = "tc49/layout/state/device/link"
DEVICE_POINT = "tc49/layout/state/device/point"

UP = "up"
DOWN = "down"

UNREACHABLE_REASON = "DCC-EX not reachable"
"""The supply's reason while the link is down (#403)."""

STOPPED = "stopped"
CLOSED = "closed"
SILENT = "silent"
"""Why a link went down, as the journal's `down` line says it: this app
shutting down, the mirror closing the connection, or the station not
answering the poll (#367)."""

POLL_S = 1.0
"""How often the station is asked what it is doing, which bounds how long a
district switched by another throttle reads as it was and how long a fresh
connection reads as `down`. A second is far inside what a person recovering from
either would notice, and the two questions are two short lines on a port that
carries the whole railroad's traffic."""

MISSED_POLLS = 10
"""How many polls may go unanswered before the link is lowered, counted off
`poll_s` rather than held as a second number so the two cannot drift apart.

This is the number with teeth: `layout` folds any `down` to
`state/power: off`, so one that fires early stops the railroad in the middle
of a session. It can afford to be generous, because the mirror closes its
clients for a device it knows is away and that ends the session through the
path that already exists — what is left for this to catch is a station that
is powered, enumerated and mute, and ten seconds is well outside anything a
healthy station does with a status query under load (control ADR-0066)."""

STASH_POLLS = 10
"""How many polls of a link may go by with no answer about the stash before
the translator says so, once. A station whose firmware has no `<JM>` answers
nothing, and a restart on it is never seen — there is nothing else to read it
off and nothing else that would show it, so the log is where it shows
(ADR-0021 d.5). Ten is the first few seconds of a link rather than a number
with teeth: nothing is lowered and nothing is refused for it."""

SCRIPT_S = 5.0
"""How often the store is asked for the current railroad's script. It bounds
how long a script applied on the page waits before the railroad stands down
for it, and how long a store that was not up at start leaves the railroad
without handlers. A few seconds is one small request on a face that is
answering layouts and rosters besides (ADR-0015 d.3)."""

FIRST_BACKOFF_S = 0.5
MAX_BACKOFF_S = 8.0

READ_SIZE = 4096


Connect = Callable[[], Awaitable[tuple[asyncio.StreamReader, asyncio.StreamWriter]]]
"""How a connection is made, injected so a test drives a socket pair rather
than hardware: nothing in the gate may need a command station."""

Now = Callable[[], float]
"""Where the silence is measured against, injected for the same reason: a
suite that had to wait out ten real poll intervals would be asserting the
machine's scheduler as much as this app."""


class Asked(NamedTuple):
    """A store result: script text, None for no script, or a fetch failure."""

    text: str | None
    away: str | None


class Sent(NamedTuple):
    request: CvRequest
    number: int
    at: float


class Wanted(NamedTuple):
    """A desired bus value with its already-built station command."""

    row: str
    address: str
    payload: Payload
    default: bytes


class District(NamedTuple):
    """A district’s last observed state; limit is in mA, not amps."""

    state: str | None
    mode: str | None
    limit: int | None


UNREAD = District(UNKNOWN, None, None)
"""A district whose station this app can no longer hear."""


class Event:
    """A single firing and its command context. Do not retain it between
    firings.
    """

    def __init__(
        self,
        row: str,
        address: str | None,
        *,
        sends: Callable[[bytes], None],
        texts: Callable[[str, str], None],
        points: Callable[[str, str], None],
        default: bytes | None,
        wanted: dict[str, "Wanted"],
        reported: dict[tuple[str, str], object],
        message: str | None = None,
    ) -> None:
        self.row = row
        """The row this event is on, in the script's words."""
        self.address = address
        """The address on it, and None where the row has none."""
        self.message = message
        """The station's message verbatim on `reported_message`, `<` and `>`
        included, and None on every other event (ADR-0029 d.3)."""
        self.sent_default = False
        """Whether this app's own command for the value has gone out."""
        self._sends = sends
        self._texts = texts
        self._points = points
        self._default = default
        self._wanted = wanted
        self._reported = reported

    def default(self) -> None:
        """Send the default once per firing; reports and start have no
        default.
        """
        if self.sent_default or self._default is None:
            return
        self.sent_default = True
        self._sends(self._default)

    def send(self, text: str) -> None:
        """Strip whitespace before sending a raw station message."""
        self._sends(text.strip().encode())

    def text(self, name: str, value: str) -> None:
        """Publish retained UTF-8 only when changed. Invalid topic names
        raise.
        """
        self._texts(name, value)

    def point(self, address: str, position: str) -> None:
        """Publish only changed closed/thrown positions, without a station
        command. Invalid address or position raises.
        """
        self._points(address, position)

    def desired(self, row: str, address: str | None = None) -> object | None:
        """Return the latest decoded value, or None if unheard; an unknown
        row raises.
        """
        if row not in script.DESIRED_ROWS:
            raise ValueError(
                f"'{row}' is no desired value: the rows are"
                f" {', '.join(script.DESIRED_ROWS)}"
            )
        held = self._wanted.get(_topic(row, address))
        return None if held is None else _value(held)

    def reported(self, row: str, address: str | None = None) -> object | None:
        """Use the station id for points and an empty track id for all
        tracks. Unread districts are unknown.
        """
        if row not in REPORTED_EVENT:
            raise ValueError(
                f"'{row}' is nothing the station reports: the rows are"
                f" {', '.join(REPORTED_EVENT)}"
            )
        return self._reported.get((row, address or ""))


class DccEx:
    """Retain desired values through outages; discard observations with the
    link.
    """

    def __init__(
        self,
        bus: Bus,
        host: str = HOST,
        port: int = PORT,
        *,
        id: str = ID,
        connect: Connect | None = None,
        now: Now = time.monotonic,
        scripts: Scripts | None = None,
        journal: Journal | None = None,
        poll_s: float = POLL_S,
        cv_limit_s: float = CV_LIMIT_S,
        script_s: float = SCRIPT_S,
        first_backoff_s: float = FIRST_BACKOFF_S,
        max_backoff_s: float = MAX_BACKOFF_S,
    ) -> None:
        self._bus = bus
        self._id = id
        self._where = f"{host}:{port}"
        self._connect: Connect = connect or (
            lambda: asyncio.open_connection(host, port)
        )
        self._now = now
        self._scripts = scripts
        self._journal = journal
        self._script_s = script_s
        self._poll_s = poll_s
        self._cv_limit_s = cv_limit_s
        self._first_backoff_s = first_backoff_s
        self._max_backoff_s = max_backoff_s
        self._writer: asyncio.StreamWriter | None = None
        # Keep first-seen topic order even when a value is replaced.
        self._wanted: dict[str, Wanted] = {}
        # Do not discard commanded locomotives on disconnect: the station can
        # resume them.
        self._commanded: dict[str, None] = {}
        self._answered = False
        self._stashed = False
        self._last_heard: float | None = None
        self._tracks: dict[str, bool] = {}
        self._every: bool | None = None
        self._modes: dict[str, str] = {}
        self._limits: dict[str, int] = {}
        self._build = ""
        self._kept_power: dict[str, Line] = {}
        self._tripped: set[str] = set()
        self._alerted: set[str] = set()
        self._paused = False
        self._reported: dict[tuple[str, str], object] = {}
        self._posted: dict[str, str] = {}
        self._positions: dict[str, str] = {}
        self._railroad = ""
        self._script: script.Script | None = None
        self._text: str | None = None
        self._refused: str | None = None
        self._refusal: str | None = None
        self._trouble: str | None = None
        self._changed = False
        self._track: tuple[str, str | None] | None = None
        self._link: tuple[bool, str] | None = None
        self._clocked: bytes | None = None
        self._cv_queue: deque[CvRequest] = deque()
        self._cv_sent: Sent | None = None
        # Never reset the counter: a late reply could match a new command.
        self._cv_number = 0
        self._reached = (False, f"not connected to {self._where}")
        # Publish the initial dark/unreachable state for clients joining before
        # connection.
        self._said_link()
        self._publish_track()
        bus.subscribe(WANTED, self._on_wanted)
        bus.subscribe(RAILROAD, self._on_railroad)
        bus.subscribe(ALIVE_CONFIRMED, self._on_alive)
        bus.subscribe(CLOCK, self._on_clock)
        bus.subscribe(CV_ASKED, self._on_cv_asked)

    def _on_alive(self, topic: str, payload: Payload) -> None:
        self._send(commands.HOST_TIMEOUT)

    def _on_clock(self, topic: str, payload: Payload) -> None:
        """Send the clock only when its minute or rate changes."""
        said = clock(payload)
        if said is None:
            return
        built = commands.clock(*said)
        if built != self._clocked:
            self._clocked = built
            self._send(built)

    def _on_wanted(self, topic: str, payload: Payload) -> None:
        """The topic owns the address. Unbuildable values are neither sent
        nor kept.
        """
        split = split_device(topic)
        if split is None:
            return
        row, address = split
        if not self._recognises(row, address):
            return
        default = _built(row, address, payload)
        if default is None:
            return
        wanted = Wanted(row, address, payload, default)
        self._wanted[topic] = wanted
        if self._writer is not None:
            self._act(wanted)

    def _on_cv_asked(self, topic: str, payload: Payload) -> None:
        """Fail invalid requests with readable IDs; drop those without IDs.
        Main-track writes are echoed without waiting for a station reply.
        """
        request = cv_request(payload)
        if request is None:
            rid = readable_id(payload)
            if rid is not None:
                said: Payload = {"id": rid, "failed": "the request could not be read"}
                self._bus.publish(CV_ANSWERED, said)
            return
        command = None
        if request.track == MAIN:
            if request.value is None:
                self._cv_failed(request, "a CV cannot be read on the main")
                return
            if request.addr is None:
                self._cv_failed(request, "a write on the main needs an address")
                return
            command = commands.cv_write_main(request.addr, request.cv, request.value)
            if command is None:
                self._cv_failed(
                    request,
                    f"'{request.addr}' is no locomotive address: the station"
                    f" takes 1 to {commands.ADDRESS_MAX}",
                )
                return
        elif request.addr is not None:
            self._cv_failed(
                request, "a request on the programming track takes no address"
            )
            return
        if not self._answered:
            self._cv_failed(request, UNREACHABLE_REASON)
            return
        if command is not None:
            self._send(command)
            self._cv_answer(request, {"value": request.value})
            return
        self._cv_queue.append(request)
        self._cv_next()

    def _cv_next(self) -> None:
        """Send at most one outstanding programming-track command."""
        while self._cv_sent is None and self._cv_queue:
            request = self._cv_queue.popleft()
            number = commands.cv_number_after(self._cv_number)
            if request.value is None:
                command = commands.cv_read(request.cv, number)
            else:
                command = commands.cv_write(request.cv, request.value, number)
            if command is None:
                self._cv_failed(request, "the station cannot take these numbers")
                continue
            self._cv_number = number
            self._send(command)
            self._cv_sent = Sent(request, number, self._now())

    def _cv_replied(self, told: replies.Programmed) -> None:
        """Only a reply matching both the command number and CV can complete
        it.
        """
        sent = self._cv_sent
        if sent is None or (told.number, told.cv) != (sent.number, sent.request.cv):
            return
        if 0 <= told.value <= commands.VALUE_MAX:
            self._cv_ended(sent, {"value": told.value})
        else:
            self._cv_ended(sent, {"failed": _cv_failure(sent.request, told.value)})

    def _cv_refused(self) -> None:
        """An <X> has no request id, so it fails whichever command is
        outstanding.
        """
        sent = self._cv_sent
        if sent is None:
            return
        self._cv_ended(sent, {"failed": "the station refused the command"})

    def _cv_overdue(self) -> None:
        sent = self._cv_sent
        if sent is None or self._now() - sent.at < self._cv_limit_s:
            return
        self._cv_ended(
            sent,
            {"failed": f"no reply from the station within {self._cv_limit_s:g} s"},
        )

    def _cv_ended(self, sent: Sent, said: Payload) -> None:
        self._cv_sent = None
        self._cv_answer(sent.request, said)
        self._cv_next()

    def _cv_lost(self) -> None:
        """Fail the active request and its queue; never replay them on
        reconnect.
        """
        lost = [self._cv_sent.request] if self._cv_sent is not None else []
        lost.extend(self._cv_queue)
        self._cv_sent = None
        self._cv_queue.clear()
        for request in lost:
            self._cv_failed(request, "the station stopped answering or restarted")

    def _cv_failed(self, request: CvRequest, why: str) -> None:
        self._cv_answer(request, {"failed": why})

    def _cv_answer(self, request: CvRequest, said: Payload) -> None:
        self._bus.publish(CV_ANSWERED, {"id": request.id, "cv": request.cv, **said})

    def _recognises(self, row: str, address: str) -> bool:
        """Check topic shape only; station address support is checked when
        building.
        """
        levels = address.split("/")
        if row == WANTED_TRACK:
            return True
        if row == WANTED_TRACTION:
            return len(levels) == 1 and bool(address)
        if row == WANTED_FUNCTION:
            return len(levels) == 2 and all(levels)
        if row in (WANTED_POINT, WANTED_SIGNAL):
            return bool(address)
        return False

    def _act(self, wanted: Wanted) -> None:
        """Handlers replace the default command. Power ON requires a script."""
        row = SCRIPT_ROW[wanted.row]
        power = commanded_power(wanted.payload) if row == script.ROW_POWER else None
        if power == ON and self._script is None:
            _log.warning("power ON refused: %s", self._trouble or "no script")
            return
        if power == OFF:
            self._tripped.clear()
            self._alerted.clear()
        if wanted.row == WANTED_TRACTION:
            self._commanded[wanted.address] = None
        address = wanted.address or None
        handlers = self._handlers(row, address)
        if not handlers:
            self._send(wanted.default)
            return
        self._ran(handlers, self._firing(row, address, wanted.default))

    def _handlers(self, row: str, address: str | None) -> list[script.Handler]:
        loaded = self._script
        return [] if loaded is None else loaded.handlers(row, address)

    def _firing(
        self,
        row: str,
        address: str | None,
        default: bytes | None,
        message: str | None = None,
    ) -> Event:
        return Event(
            row,
            address,
            sends=self._send,
            texts=self._text_posted,
            points=self._point_reported,
            default=default,
            wanted=self._wanted,
            reported=self._reported,
            message=message,
        )

    def _text_posted(self, name: str, value: str) -> None:
        given, said = cast(object, name), cast(object, value)
        if not isinstance(given, str) or not given or any(c in given for c in "/+#"):
            raise ValueError(f"{given!r} is no widget name")
        if not isinstance(said, str):
            raise TypeError(f"a widget's text is a string, and {said!r} is not")
        if self._posted.get(given) == said:
            return
        self._posted[given] = said
        self._bus.publish_text(f"{TEXT}/{given}", said)

    def _point_reported(self, address: str, position: str) -> None:
        given, said = cast(object, address), cast(object, position)
        if not isinstance(given, str) or not given or any(c in given for c in "/+#"):
            raise ValueError(f"{given!r} is no point address")
        if said not in (commands.CLOSED, commands.THROWN):
            raise ValueError(f"{said!r} is no position")
        if self._positions.get(given) == said:
            return
        self._positions[given] = said
        frame: Payload = {"addr": given, "position": said}
        self._bus.publish(device_topic(DEVICE_POINT, given), frame)

    def _ran(self, handlers: list[script.Handler], firing: Event) -> None:
        """On a handler error, send its default only if it did not already do
        so.
        """
        raised = False
        for handler in handlers:
            try:
                handler(firing)
            except Exception:  # noqa: BLE001 - a handler is a person's Python
                raised = True
                _log.exception(
                    "the handler %s raised on %s",
                    getattr(handler, "__name__", handler),
                    firing.row,
                )
        if raised:
            firing.default()

    def _started(self) -> None:
        """Mark the station before start, query journal metadata after start,
        then replay desired values except power and send the clock last.
        """
        self._send(commands.MARK)
        handlers = self._handlers(script.START, None)
        if handlers:
            self._ran(handlers, self._firing(script.START, None, None))
        self._send(commands.MODES)
        self._send(commands.LIMITS)
        for wanted in self._applied():
            self._act(wanted)
        self._clocked = None
        self._on_clock(CLOCK, self._bus.last_values.get(CLOCK, {}))

    def _applied(self) -> list[Wanted]:
        """Replay in first-seen topic order, excluding power."""
        return [w for w in self._wanted.values() if w.row != WANTED_TRACK]

    @property
    def railroad(self) -> str:
        """The current railroad name, or the empty string before it is
        chosen.
        """
        return self._railroad

    @property
    def changed(self) -> bool:
        """True when the script has changed and the process must end."""
        return self._changed

    def _on_railroad(self, topic: str, payload: Payload) -> None:
        """Changing railroad affects the script, not the station connection."""
        name = payload.get("name")
        if isinstance(name, str):
            self._railroad = name
        # Clear the cached clock so that the next railroad's clock is sent.
        self._clocked = None

    def load(self, text: str | None) -> None:
        """Run script source, not a path; None clears handlers. A failed
        source is remembered and not retried unchanged.
        """
        if text is None:
            self._script, self._text, self._refused = script.Script(), None, None
            self._trouble = None
        else:
            try:
                loaded = script.load(text)
            except Exception as broken:  # noqa: BLE001 - so is loading one
                _log.exception("the script for '%s' does not load", self._railroad)
                self._script, self._refused = None, text
                self._trouble = self._refusal = (
                    f"the script for '{self._railroad}' does not load: {broken}"
                )
            else:
                self._script, self._text, self._refused = loaded, text, None
                self._trouble = None
        self._said_link()
        self._publish_track()

    def asks(self) -> bool:
        """Ask once before connecting, on the caller’s thread. True means
        exit.
        """
        scripts = self._scripts
        if scripts is None:
            return False
        return self._took(_asked(scripts, self._railroad))

    async def following(self) -> None:
        """Return on changed text; no hot reload. Fetch off-thread but apply
        on the bus loop.
        """
        while True:
            await asyncio.sleep(self._script_s)
            scripts = self._scripts
            if scripts is None:
                continue
            said = await asyncio.to_thread(_asked, scripts, self._railroad)
            if self._took(said):
                return

    def _took(self, said: "Asked") -> bool:
        """Report store failures only until a script has been loaded."""
        if said.away is not None:
            self._without(said.away)
            return False
        return self._read(said.text)

    def _read(self, text: str | None) -> bool:
        """First load starts and replays on an open link. Only changed script
        text, not a changed railroad name, calls for exit.
        """
        if self._script is not None:
            if text == self._text:
                return False
            self._changed = True
            return True
        if text is not None and text == self._refused:
            if self._trouble != self._refusal:
                self._trouble = self._refusal
                self._said_link()
                self._publish_track()
            return False
        self.load(text)
        if text is not None and self._script is not None and self._writer is not None:
            self._started()
        return False

    def _without(self, why: str) -> None:
        if self._script is not None:
            return
        trouble = f"no script: {why}"
        if trouble == self._trouble:
            return
        _log.warning("%s", trouble)
        self._trouble = trouble
        self._said_link()
        self._publish_track()

    async def run(self) -> None:
        backoff = self._first_backoff_s
        while True:
            try:
                reader, writer = await self._connect()
            except OSError as away:
                self._publish_link(False, f"connecting to {self._where}: {away}")
                self._publish_track()
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, self._max_backoff_s)
                continue
            spoke = await self._session(reader, writer)
            # A connection without a reply must not reset backoff.
            if spoke:
                backoff = self._first_backoff_s
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, self._max_backoff_s)

    async def shutdown(self) -> None:
        """Zero commanded locomotives before cutting track power. Await the
        sends before stopping the loop; a closed link gets nothing.
        """
        for addr in self._commanded:
            self._send(commands.traction(addr, 0.0))
        self._send(commands.track(OFF))
        # Widget text is retained by the bus after this process exits.
        self._unread(self._districts_reported())
        writer = self._writer
        if writer is not None:
            with contextlib.suppress(OSError):
                await writer.drain()

    async def _session(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> bool:
        """Return whether the station was still answering at the end, for
        backoff.
        """
        self._writer = writer
        self._stashed = False
        self._started()
        polling = asyncio.create_task(self._poll())
        why = CLOSED
        try:
            await self._listen(reader)
        except asyncio.CancelledError:
            why = STOPPED
            raise
        finally:
            polling.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await polling
            self._writer = None
            spoke = self._answered
            self._forget()
            writer.close()
            with contextlib.suppress(OSError):
                await writer.wait_closed()
            self._publish_link(False, f"the link to {self._where} closed", why)
            self._publish_track()
        return spoke

    async def _listen(self, reader: asyncio.StreamReader) -> None:
        buffered = b""
        try:
            while True:
                arrived = await reader.read(READ_SIZE)
                if not arrived:
                    return
                buffered, whole = replies.messages(buffered, arrived)
                for message in whole:
                    self._heard(message)
        except (ConnectionError, OSError):
            return

    async def _poll(self) -> None:
        """Poll read-only commands only: every command here repeats for the
        whole link.
        """
        polls = 0
        while True:
            await asyncio.sleep(self._poll_s)
            self._lower_if_silent()
            self._cv_overdue()
            self._send(commands.STATUS)
            self._send(commands.STASH)
            polls += 1
            if polls == STASH_POLLS and not self._stashed:
                _log.warning(
                    "the station at %s has not answered %s in %d polls:"
                    " a restart will not be seen",
                    self._where,
                    commands.STASH.decode(),
                    STASH_POLLS,
                )

    def _lower_if_silent(self) -> None:
        """Silence clears observations, not the socket. The next reply raises
        the link.
        """
        last = self._last_heard
        if last is None:
            return
        silent = self._now() - last
        if silent < MISSED_POLLS * self._poll_s:
            return
        self._forget()
        self._publish_link(
            False,
            f"the station at {self._where} has not answered for {silent:g}s",
            SILENT,
        )
        self._publish_track()

    def _heard(self, message: bytes) -> None:
        """Any complete station message raises the link, even if not
        recognized.
        """
        told = replies.reply(message)
        if isinstance(told, replies.Stash):
            self._stashed = True
        # An empty stash after marking it indicates a station reboot.
        restarted = isinstance(told, replies.Stash) and not told.held
        if restarted:
            # Journal the restart before discarding the last reported firmware
            # build.
            self._journalled({"restart": True})
            _log.warning("the station restarted, so start runs again")
            self._forget()
        if isinstance(told, replies.Power):
            if told.track:
                self._tracks[told.track] = told.on
            else:
                # An unqualified power report is sent only when all tracks
                # agree.
                self._every = told.on
                self._tracks = {name: told.on for name in self._tracks}
            if told.on:
                # Power can be restored externally without a preceding NORMAL
                # message.
                if told.track:
                    self._tripped.discard(told.track)
                    self._alerted.discard(told.track)
                else:
                    self._tripped.clear()
                    self._alerted.clear()
        elif isinstance(told, replies.Diagnostic):
            self._diagnosed(told)
        elif isinstance(told, replies.Lock):
            # The lock is reported here, not set or lifted.
            self._paused = told.locked
        elif isinstance(told, replies.Mode):
            self._modes[told.track] = told.mode
        elif isinstance(told, replies.Limits):
            # Each line covers every track from A onward; replace rather than
            # merge.
            self._limits = dict(zip(replies.TRACKS, told.milliamps, strict=False))
        elif isinstance(told, replies.Banner):
            self._build = told.build
        elif isinstance(told, replies.Programmed):
            self._cv_replied(told)
        elif isinstance(told, replies.Refused):
            self._cv_refused()
        self._answered = True
        self._last_heard = self._now()
        self._publish_link(True, f"connected to {self._where}")
        self._publish_track()
        self._journalled_said(message)
        self._reports(told)
        handlers = self._handlers(script.REPORTED_MESSAGE, None)
        if handlers:
            said = message.decode(errors="replace")
            self._ran(handlers, self._firing(script.REPORTED_MESSAGE, None, None, said))
        if restarted:
            self._started()

    def _diagnosed(self, told: replies.Diagnostic) -> None:
        """A retry does not clear a trip; the station must report recovery."""
        district = told.track
        if told.kind == replies.TRIP:
            self._tripped.add(district)
            self._alerted.discard(district)
        elif told.kind == replies.NORMAL:
            self._tripped.discard(district)
            self._alerted.discard(district)
        elif told.kind == replies.ALERT and district not in self._tripped:
            self._alerted.add(district)

    def _reports(self, told: replies.Told | None) -> None:
        """Fire only on changed observations; each line can change a district
        field.
        """
        if isinstance(told, replies.Power):
            self._reported_by(script.ROW_POWER, told.track, ON if told.on else OFF)
        elif isinstance(told, replies.Turnout):
            self._reported_by(
                script.ROW_POINT,
                told.point,
                commands.THROWN if told.thrown else commands.CLOSED,
            )
        named = set(self._tracks) | self._tripped | self._alerted
        for district in sorted(named | set(self._modes) | set(self._limits)):
            self._reported_by(script.DISTRICT, district, self._district(district))

    def _district(self, district: str) -> District:
        """Keep a trip or alert until the station reports recovery or power
        on.
        """
        if district in self._tripped:
            state = TRIPPED
        elif district in self._alerted:
            state = ALERT
        elif district in self._tracks:
            state = ON if self._tracks[district] else OFF
        else:
            state = None
        return District(state, self._modes.get(district), self._limits.get(district))

    def _districts_reported(self) -> list[str]:
        return [address for row, address in self._reported if row == script.DISTRICT]

    def _unread(self, districts: list[str]) -> None:
        for district in districts:
            self._reported_by(script.DISTRICT, district, UNREAD)

    def _reported_by(self, row: str, address: str, value: object) -> None:
        if self._reported.get((row, address)) == value:
            return
        self._reported[(row, address)] = value
        event = REPORTED_EVENT[row]
        handlers = self._handlers(event, address)
        if handlers:
            self._ran(handlers, self._firing(event, address, None))

    def _forget(self) -> None:
        """Clear observations, not desired state. Previously reported
        districts become unknown.
        """
        districts = self._districts_reported()
        self._answered = False
        self._last_heard = None
        self._tracks.clear()
        self._every = None
        self._tripped.clear()
        self._alerted.clear()
        self._paused = False
        self._reported.clear()
        self._modes.clear()
        self._limits = {}
        self._build = ""
        # Keep the first power line of each link: the station might have
        # changed.
        self._kept_power.clear()
        self._unread(districts)
        self._cv_lost()

    def _send(self, message: bytes) -> None:
        """Drop commands while down rather than queueing them for reconnect."""
        writer = self._writer
        if writer is not None:
            writer.write(message)

    def _observed(self) -> str:
        """Unread power is off; emergency stop alone does not turn the rails
        off.
        """
        if not self._answered:
            return OFF
        named = set(self._tracks) | self._tripped | self._alerted
        if named:
            powered = any(
                district in self._alerted or self._tracks.get(district, False)
                for district in named - self._tripped
            )
        else:
            powered = self._every is True
        if not powered:
            return OFF
        return ON

    def _reason(self) -> str | None:
        """An unreachable station’s detailed cause stays on the link row."""
        if self._link is not None and not self._link[0]:
            return UNREACHABLE_REASON
        parts: list[str] = []
        if self._tripped:
            districts = sorted(self._tripped)
            named = "district" if len(districts) == 1 else "districts"
            parts.append(f"{named} {', '.join(districts)} tripped")
        if self._paused:
            parts.append("emergency stop locked at the station")
        return "; ".join(parts) or None

    def _publish_track(self) -> None:
        """Publish only a changed state/reason pair, after updating the link."""
        said = (self._observed(), self._reason())
        if said == self._track:
            return
        self._track = said
        observed, why = said
        frame: Payload = {"power": observed}
        if why is not None:
            frame["reason"] = why
        self._bus.publish(DEVICE_TRACK, frame)

    def _publish_link(self, up: bool, detail: str, why: str | None = None) -> None:
        """Detail-only changes republish the row but do not write a journal
        line.
        """
        if up != self._reached[0]:
            line: Line = {"link": UP if up else DOWN}
            if why is not None:
                line["why"] = why
            self._journalled(line)
            # Log before the output of the script's start handlers.
            if up:
                _log.warning("the station answers, so start runs: %s", detail)
            else:
                _log.warning("the link is down: %s", detail)
        self._reached = (up, detail)
        self._said_link()

    def _said_link(self) -> None:
        """Script trouble changes only the detail, not station reachability."""
        up, detail = self._reached
        if self._trouble is not None:
            detail = f"{detail}; {self._trouble}"
        said = (up, detail)
        if said == self._link:
            return
        self._link = said
        frame: Payload = {"id": self._id, "link": UP if up else DOWN, "detail": detail}
        self._bus.publish(device_topic(DEVICE_LINK, self._id), frame)

    def _journalled_said(self, message: bytes) -> None:
        """Keep diagnostic lines verbatim. Deduplicate power by district,
        line, mode and limit.
        """
        kept = replies.kept(message)
        if kept is None:
            return
        line: Line = {"said": message.decode(errors="replace")}
        if kept.district:
            line["district"] = kept.district
            line["mode"] = self._modes.get(kept.district)
            line["limit"] = self._limits.get(kept.district)
        if kept.power:
            if line == self._kept_power.get(kept.district):
                return
            self._kept_power[kept.district] = line
        self._journalled(line)

    def _journalled(self, line: Line) -> None:
        """A journal line carries the railroad and build; Journal adds its
        timestamp.
        """
        journal = self._journal
        if journal is None:
            return
        journal.wrote({"railroad": self._railroad, "build": self._build, **line})


def _asked(scripts: Scripts, railroad: str) -> Asked:
    """An unnamed railroad requires no store request."""
    if not railroad:
        return Asked(None, f"no railroad is named on {RAILROAD}")
    try:
        return Asked(scripts.text(railroad), None)
    except Unanswered as away:
        return Asked(None, str(away))


CV_READ_FAILED = {
    replies.NO_ACK: "no acknowledgement from the locomotive",
    replies.NO_CURRENT: "the programming track cannot measure current",
    replies.NO_TRACK: "the station has no programming track",
}
"""Why a read on the programming track failed, by the value its reply
carried."""

CV_WRITE_FAILED = (
    "the write was not acknowledged: no acknowledgement from the locomotive,"
    " no programming track, or a programming track that cannot measure current"
)
"""Why a write on the programming track failed. A write fails with `-1`
whatever the cause, so the text names all three."""


def _cv_failure(request: CvRequest, value: int) -> str:
    if request.value is None and value in CV_READ_FAILED:
        return CV_READ_FAILED[value]
    if request.value is not None and value == replies.NO_ACK:
        return CV_WRITE_FAILED
    return f"the station answered {value}"


def _topic(row: str, address: str | None) -> str:
    """The power row is a singleton with no address level."""
    topic = WANTED_BY_ROW[row]
    return f"{topic}/{address}" if address else topic


def _value(wanted: Wanted) -> object | None:
    """Decode using the bus readers so scripts see values, not wire fields."""
    row, payload = wanted.row, wanted.payload
    if row == WANTED_TRACTION:
        return desired_speed(payload)
    if row == WANTED_FUNCTION:
        return desired_function(payload)
    if row == WANTED_POINT:
        return desired_position(payload)
    if row == WANTED_SIGNAL:
        return desired_aspect(payload)
    return commanded_power(payload)


def _built(row: str, address: str, payload: Payload) -> bytes | None:
    """Return None for an invalid frame or an unsupported station command."""
    if row == WANTED_TRACTION:
        speed = desired_speed(payload)
        return None if speed is None else commands.traction(address, speed)
    if row == WANTED_FUNCTION:
        addr, number = address.split("/")
        value = desired_function(payload)
        return None if value is None else commands.function(addr, number, value)
    if row == WANTED_POINT:
        position = desired_position(payload)
        return None if position is None else commands.point(address, position)
    if row == WANTED_SIGNAL:
        aspect = desired_aspect(payload)
        return None if aspect is None else commands.signal(address, aspect)
    power = commanded_power(payload)
    return None if power is None else commands.track(power)
