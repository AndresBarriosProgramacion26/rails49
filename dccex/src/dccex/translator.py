"""dccex: the translator between the device vocabulary and the command station.

The first of the thin apps that hang under `layout` (control ADR-0043). Above
it the bus carries the **device vocabulary** — what each device should do, and
what each is observed to do — and below it is one TCP connection to
`dccex-usb`, which owns the command station's serial device and serves it on
port 2560 so that JMRI and hand-held throttles share the same command station.
That mirror is the other app in this repository (`src/dccex_usb`) and this one
is a client of its port beside the others; the USB device is never opened here.

*Subscribes* `tc49/layout/state/wanted/#`, `tc49/layout/alive_confirmed`,
`tc49/layout/state/clock` and `tc49/layout/cv_asked`.
*Publishes* `tc49/layout/state/device/track`,
`tc49/layout/state/device/link/<id>`, where the id is the one this app is
started with (control ADR-0059), and `tc49/layout/cv_answered`, and a script
posts on
`tc49/ui/state/text/<name>` (ADR-0029 d.1) and reports on
`tc49/layout/state/device/point/<address>` (ADR-0030).

The `<…>` syntax is this app's private business — it appears on no bus topic,
in no other package and in no normative document — and
[docs/dccex/README.md](../../docs/dccex/README.md) is where it is written
down. What each of the rules below is for is on that page and in the decision
beside it; what is here is where in this module it is kept.

**It acts on an address only if it recognises it**, and there is no ownership
table anywhere (`_recognises`, control ADR-0059).

**On connect it marks stash `32000`, runs the script's `start`, then applies
the retained desired state, power excepted**, and does the same when the
station restarts (`_started`, ADR-0013 d.6, ADR-0018, ADR-0021 d.2).

**A restart is that stash read back empty**, which every boot clears: the poll
asks for it beside the status, and a station that never answers is logged once
a link (`_poll`, `_heard`, ADR-0021).

**The station's fast clock follows `layout`'s**, told once a fast minute and
again on connect and after a restart. Nothing the station says about its clock
reaches the bus (`_on_clock`, #348).

**It serves CV requests**, one programming-track command at a time and the
rest queued in order of arrival. Each reply is matched by the two numbers the
command carried, and a request is never sent again: not on a connect and not
after a restart (`_on_cv_asked`, `_cv_next`, `_cv_overdue`, #431).

**It runs one railroad's script**: a handler keyed on a desired value runs in
place of the command this app would have sent, one keyed on something the
station reported runs after the fact, and a script that will not load is a
railroad whose rails may not be made live (`_act`, `load`, ADR-0013,
ADR-0015). A district's record and every message the station sends are
events too (`_reports`, `_heard`, ADR-0029).

**A new script text ends the process** rather than being loaded in place
(`following`, ADR-0015 d.3).

One rule is not a row of the mapping table. **A trip is read from the
station's diagnostics**, which the mirror passes to every client; the poll
restates every district's power (`_diagnosed`, `commands.STATUS`, ADR-0016).

**A clean exit stands the railroad down**: zero to every locomotive this app
has commanded, then the track off. Whoever constructs this app calls it before
letting the loop go (`shutdown`, `__main__.py`).

**`device/point` is published only where a script reports it**, this
railroad's turnouts having no feedback and the station's answer to a throw
being one it faked (`_point_reported`, `_reports`, ADR-0030, control ADR-0022,
control ADR-0097).

**`device/link` is the station answering and not the socket being open**, so
ten intervals of silence lower it with the connection still there
(`_said_link`, `_lower_if_silent`, control ADR-0066).

**It keeps the journal** where it is given a file for one: every
`<* TRACK … *>` the station sends, every `<p…>` that says something different
from the last one about the same district, the link going down and up, and a
restart, each stamped with when it arrived (`_journalled`, `journal.py`,
ADR-0022). It decides nothing about a line (d.3).

The framing and the mapping are pure and live in `replies` and `commands`;
what is here is the connection and the state that a connection is made of.
"""

import asyncio
import contextlib
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable
from typing import NamedTuple, cast

from tc49.lib.bus import Bus, Payload
from tc49.lib.inventory import MAIN, OFF, ON, device_topic, split_device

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
document (`control`'s `docs/BUS.md`, *Device vocabulary*, GLOSSARY.md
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
    """What one ask of the store came back with: the script's text, `None`
    where the railroad has none, or why the store did not answer.

    A value rather than an exception, because the ask is made on a thread of
    its own and what is done about it is done on the loop thread
    (`DccEx.following`)."""

    text: str | None
    away: str | None


class Sent(NamedTuple):
    """The one programming command outstanding: the request it serves, the
    second of the two numbers it carried, and when it was sent."""

    request: CvRequest
    number: int
    at: float


class Wanted(NamedTuple):
    """One desired value as this app holds it: the row and the address, which
    are the topic's, the payload that arrived on it, and the command it
    becomes.

    The command is built where the value arrives and kept, so it is built once
    per value rather than again on every firing; a value that becomes no
    command is not held at all (`DccEx._on_wanted`). The payload is kept
    beside it because what a handler reads is the value and never the bytes
    (`Event.desired`)."""

    row: str
    address: str
    payload: Payload
    default: bytes


class District(NamedTuple):
    """What the station last said about one district, as `reported_district`
    hands it to a script (ADR-0029 d.2). Each field is None where the station
    has not said.

    `state` is `on`, `off`, `tripped`, `alert` or `unknown`. `mode` is the
    word `<=` takes, so `MAIN_AUTO_INV` is a reverser set the other way and a
    joined PROG track reads `MAIN`. `limit` is the most it may draw, in mA."""

    state: str | None
    mode: str | None
    limit: int | None


UNREAD = District(UNKNOWN, None, None)
"""A district whose station this app can no longer hear."""


class Event:
    """What a handler is handed: the event that fired, and the six things a
    handler may do about it.

    A handler sends raw `<…>`, reads the desired picture and the last
    reports, posts a widget's text and reports where a point lies. The last
    two are what it publishes on the bus (ADR-0013 d.4 as amended by
    ADR-0029 d.1 and ADR-0030 d.1). What it is given
    is the two pictures as this app holds them, so a handler sets everything
    it depends on from the desired values each time it runs rather than from
    what an earlier handler sent (d.5).

    Built per firing and not held: `default()` sends once whichever handler
    of the event asks for it, and `sent_default` is what the translator reads
    to decide whether a handler that raised has left its command unsent
    (d.8).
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
        """Send this app's own command for the value that fired.

        A handler runs **in place of** that command, so this is how a script
        keeps it and adds to it — the power-on that then sets its districts'
        limits (ADR-0013 d.2). Once per firing whoever asks: two handlers on
        one value both calling it is one command, not two. It sends nothing
        for something the station reported: a report has already happened
        and replaces nothing (d.3).
        """
        if self.sent_default or self._default is None:
            return
        self.sent_default = True
        self._sends(self._default)

    def send(self, text: str) -> None:
        """One raw message to the station, as typed.

        This is the point of a script: what a railroad needs of its station
        that the bus has no word for is written in the station's own
        language, and this app grows no vocabulary for it (ADR-0013).
        """
        self._sends(text.strip().encode())

    def text(self, name: str, value: str) -> None:
        """Post `value` as the text the widget `name` shows, on
        `tc49/ui/state/text/<name>` and nowhere else: raw UTF-8, retained,
        and only where it differs from the last text posted under that name
        (ADR-0029 d.1). A name that is empty or holds `/`, `+` or `#` raises.
        """
        self._texts(name, value)

    def point(self, address: str, position: str) -> None:
        """Report that the point at `address` lies `closed` or `thrown`, on
        `tc49/layout/state/device/point/<address>` and nowhere else: retained,
        and only where it differs from the last position reported for that
        address. It sends nothing to the station, and `reported` still reads
        what the station said (ADR-0030). An address that is empty or holds
        `/`, `+` or `#` raises, and so does any other position.
        """
        self._points(address, position)

    def desired(self, row: str, address: str | None = None) -> object | None:
        """What the bus last wanted of one device, or None where it has not
        said. The rows are the script's: `power`, `point`, `signal`,
        `traction`, `function`.

        The value and not the frame: a position, an aspect, a speed, a
        function's bit, or the word the power is wanted in. A row this app
        does not act on raises, so a typo in a script is a handler that says
        so in the log rather than one that reads None for ever.
        """
        if row not in script.DESIRED_ROWS:
            raise ValueError(
                f"'{row}' is no desired value: the rows are"
                f" {', '.join(script.DESIRED_ROWS)}"
            )
        held = self._wanted.get(_topic(row, address))
        return None if held is None else _value(held)

    def reported(self, row: str, address: str | None = None) -> object | None:
        """What the station last said about one thing, or None where it has
        said nothing this session. `power`, by the track it named, `point`,
        by the id it named, and `district`, by its letter.

        `on` and `off` for a track, `closed` and `thrown` for a turnout, and
        a `District` for a district. The picture goes with the link: a
        reading nobody can take is not the last one taken, and a district
        reads `unknown` until the station speaks again.

        The track a `<p…>` line names, which is the empty address where it
        names none; that line is sent only when every track is on or none is.
        A turnout's id is the station's own, which is the one a throw from
        JMRI or a throttle is reported under and not the accessory number a
        `point` is commanded by.
        """
        if row not in REPORTED_EVENT:
            raise ValueError(
                f"'{row}' is nothing the station reports: the rows are"
                f" {', '.join(REPORTED_EVENT)}"
            )
        return self._reported.get((row, address or ""))


class DccEx:
    """The translator, on the bus and on one connection to `dccex-usb`.

    `run()` is the whole of the connection: it connects, applies the retained
    desired state, reads what the station says until the link goes, and
    reconnects with backoff, publishing `device/link: down` for the whole
    outage. The bus half needs none of it — a desired value that arrives
    while the link is down is remembered and applied on the next connect,
    which is the same thing that happens to the retained value at startup.

    `following()` is the script: the store asked again on a cadence of its
    own, and a coroutine that comes back where the text has changed and the
    process is to end (ADR-0015 d.3). `asks()` is one of those asks, made by
    whoever assembles this app before the link is opened, and `load()` takes
    a script's text directly.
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
        # Where the journal is kept, and `None` where this app keeps none:
        # a box given no file writes nothing (ADR-0022 d.1).
        self._journal = journal
        self._script_s = script_s
        self._poll_s = poll_s
        self._cv_limit_s = cv_limit_s
        self._first_backoff_s = first_backoff_s
        self._max_backoff_s = max_backoff_s
        self._writer: asyncio.StreamWriter | None = None
        # The desired picture, one entry per topic in the order each topic
        # was first heard: what a connection is handed.
        self._wanted: dict[str, Wanted] = {}
        # Every locomotive this app has commanded, in that order — what a
        # clean exit sends zero to. The link does not outlive it: the station
        # keeps a slot per locomotive and resumes it, so one commanded before
        # an outage is one that resumes after it.
        self._commanded: dict[str, None] = {}
        # What the station says about itself, and forgotten with the link:
        # an outage is not an observation, and what cannot be read may not be
        # called good (control#181).
        self._answered = False
        # Whether the station has answered about the stash on this link, which
        # says its firmware has one at all. Per link and not forgotten with
        # the readings: it is a fact about the firmware, which neither an
        # outage nor a restart changes (ADR-0021 d.5).
        self._stashed = False
        # When the station last said anything, and `None` where it has said
        # nothing this app has heard. What the poll measures its silence
        # against: the link is the station answering, so a station that has
        # stopped answering is one this app has to stop calling reachable,
        # however open the socket underneath stays (control ADR-0066).
        self._last_heard: float | None = None
        self._tracks: dict[str, bool] = {}
        self._every: bool | None = None
        # What each track is set to and the most each may draw, as the
        # station last said, and the build off its banner. Asked for once a
        # connect and read for the journal, which stamps a district's mode
        # and limit on a line about it and the build on every line
        # (ADR-0022 d.2).
        self._modes: dict[str, str] = {}
        self._limits: dict[str, int] = {}
        self._build = ""
        # The last `<p…>` line the journal kept about each district, which
        # the next one about it is held against: the station answers the poll
        # with a line per district every second, and a journal that kept them
        # all would be half a million lines a day on a railroad where nothing
        # happened (ADR-0022 d.2 as amended, #269).
        self._kept_power: dict[str, Line] = {}
        # Districts the station said it cut, and districts it said are near
        # their limit with no trip since (ADR-0016 d.3, d.4).
        self._tripped: set[str] = set()
        self._alerted: set[str] = set()
        self._paused = False
        # The last report the station made of each thing a handler can be
        # keyed on, by row and address. What a report event fires on a change
        # of, and what `Event.reported` reads. Forgotten with the link, like
        # everything else the station told us, but for a district's record,
        # which reads `unknown` until the station speaks again.
        self._reported: dict[tuple[str, str], object] = {}
        # The last text posted under each widget name, which a repeat of it
        # is not posted against (ADR-0029 d.1).
        self._posted: dict[str, str] = {}
        # The last position a script reported for each point, which a repeat
        # of it is not published against (ADR-0030).
        self._positions: dict[str, str] = {}
        # The railroad this broker runs, as the row names it, and the script
        # it is running. `None` where no script is loaded, which is a
        # railroad this app carries out OFF, STOP and speeds for and refuses
        # power ON (ADR-0015 d.4); `_text` is what the running script was
        # loaded from, `_refused` the text that would not load and `_refusal`
        # what the row said about it.
        self._railroad = ""
        self._script: script.Script | None = None
        self._text: str | None = None
        self._refused: str | None = None
        self._refusal: str | None = None
        self._trouble: str | None = None
        self._changed = False
        # What was last said on each of the two rows this app writes. The
        # supply carries why it is off where this app cannot reach the
        # station, so what is held is the pair rather than the word.
        self._track: tuple[str, str | None] | None = None
        self._link: tuple[bool, str] | None = None
        # The last `<JC>` sent; an equal one is not sent again.
        self._clocked: bytes | None = None
        # Programming-track requests not yet sent, in order of arrival, and
        # the one command outstanding. The station takes one at a time.
        self._cv_queue: deque[CvRequest] = deque()
        self._cv_sent: Sent | None = None
        # The last second number sent. Never reset, so a late reply to an
        # earlier command cannot carry the number of a later one.
        self._cv_number = 0
        # The station's own half of the link row, before the script's trouble
        # is said beside it.
        self._reached = (False, f"not connected to {self._where}")
        # The railroad is dark and the station unreached, which is what is
        # true before anything is connected, and a client joining now is
        # served that rather than an absence (control ADR-0032).
        self._said_link()
        self._publish_track()
        bus.subscribe(WANTED, self._on_wanted)
        bus.subscribe(RAILROAD, self._on_railroad)
        bus.subscribe(ALIVE_CONFIRMED, self._on_alive)
        bus.subscribe(CLOCK, self._on_clock)
        bus.subscribe(CV_ASKED, self._on_cv_asked)

    # -- the bus: what the hardware should do --------------------------------

    def _on_alive(self, topic: str, payload: Payload) -> None:
        """`layout` is up: restart the station's host timeout. Dropped with no
        link, like any command."""
        self._send(commands.HOST_TIMEOUT)

    def _on_clock(self, topic: str, payload: Payload) -> None:
        """The fast clock, sent where its minute or its rate moved."""
        said = clock(payload)
        if said is None:
            return
        built = commands.clock(*said)
        if built != self._clocked:
            self._clocked = built
            self._send(built)

    def _on_wanted(self, topic: str, payload: Payload) -> None:
        """One desired value, remembered and — if the link is up — applied.

        The row and the address come from the **topic**, which is where a
        device topic states them; the payload repeats the address so a trace
        line reads on its own, and a repetition is not a second authority.

        A value that cannot be turned into a message is not remembered either:
        it is dropped whole, so a connect does not replay something that sent
        nothing when it arrived. Dropped silently and to the trace, the frame
        being on it by virtue of having been published — this app answers
        nothing, so a refusal would have nowhere to go (control ADR-0034).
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
        """One CV request, answered at once or sent to the station.

        A request that cannot be read is answered `failed` where its `id`
        reads, and dropped where it does not. One that `layout` refuses, an
        address the station cannot take, and any request while the link is
        down are answered `failed` and nothing is sent. A write on the main
        is sent and answered with the value as sent: the station sends no
        reply to it and takes it while a programming command runs. A request
        on the programming track joins the queue.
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
        """Send the first queued request, where no command is outstanding."""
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
        """A reply to a programming command, answered where its number and
        CV are the outstanding command's and passed over otherwise."""
        sent = self._cv_sent
        if sent is None or (told.number, told.cv) != (sent.number, sent.request.cv):
            return
        if 0 <= told.value <= commands.VALUE_MAX:
            self._cv_ended(sent, {"value": told.value})
        else:
            self._cv_ended(sent, {"failed": _cv_failure(sent.request, told.value)})

    def _cv_refused(self) -> None:
        """An `<X>`, which fails the outstanding command. It cannot be told
        from one that answers another client or another command, so any `<X>`
        that arrives while a command is outstanding fails it."""
        sent = self._cv_sent
        if sent is None:
            return
        self._cv_ended(sent, {"failed": "the station refused the command"})

    def _cv_overdue(self) -> None:
        """Fail the outstanding command where it has had no reply within the
        limit, and send the next."""
        sent = self._cv_sent
        if sent is None or self._now() - sent.at < self._cv_limit_s:
            return
        self._cv_ended(
            sent,
            {"failed": f"no reply from the station within {self._cv_limit_s:g} s"},
        )

    def _cv_ended(self, sent: Sent, said: Payload) -> None:
        """End the outstanding command `sent` with the answer `said`, and send
        the next."""
        self._cv_sent = None
        self._cv_answer(sent.request, said)
        self._cv_next()

    def _cv_lost(self) -> None:
        """Fail the outstanding command and every queued request, in order:
        the station no longer holds the command and nothing is carried to
        the next connection."""
        lost = [self._cv_sent.request] if self._cv_sent is not None else []
        lost.extend(self._cv_queue)
        self._cv_sent = None
        self._cv_queue.clear()
        for request in lost:
            self._cv_failed(request, "the station stopped answering or restarted")

    def _cv_failed(self, request: CvRequest, why: str) -> None:
        self._cv_answer(request, {"failed": why})

    def _cv_answer(self, request: CvRequest, said: Payload) -> None:
        """The answer to `request` on `cv_answered`: its `id` and `cv`, then
        `said`."""
        self._bus.publish(CV_ANSWERED, {"id": request.id, "cv": request.cv, **said})

    def _recognises(self, row: str, address: str) -> bool:
        """Whether this app answers for the address, which is the whole of
        what it decides for itself. There is no ownership table: a translator
        recognises its own addresses and everything else is somebody's or
        nobody's, and an address nobody answers to does no harm.

        An address names no system (control ADR-0059), so a point or signal
        address is **every** one this app hears: it is the string the drawing
        carries and the hardware answers to, and an address this station has no
        packet for falls away where the packet is built, not here. Traction is
        one level and a function two — the decoder and the function number —
        which is the shape of the row rather than anyone's claim on it.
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
        """What one desired value asks of the station: the script's handlers
        for it, or this app's own command where the script has none.

        Every handler keyed on the event runs, in the order the script
        registered them, in place of that command; the power is the row a
        handler runs on every value of (ADR-0013 d.2, d.7). Power ON with no
        script is refused (ADR-0015 d.4).

        A locomotive is remembered as commanded whether a handler or this app
        sent the speed: what a clean exit sends zero to is every locomotive
        this app has driven, however the bytes were composed.
        """
        row = SCRIPT_ROW[wanted.row]
        power = commanded_power(wanted.payload) if row == script.ROW_POWER else None
        if power == ON and self._script is None:
            _log.warning("power ON refused: %s", self._trouble or "no script")
            return
        if power == OFF:
            # A commanded OFF ends every trip (ADR-0016 d.3).
            self._tripped.clear()
            self._alerted.clear()
        if wanted.row == WANTED_TRACTION:
            self._commanded[wanted.address] = None
        # The power's topic has no address under it, which is the row having
        # one thing in it rather than an address that is the empty string.
        address = wanted.address or None
        handlers = self._handlers(row, address)
        if not handlers:
            self._send(wanted.default)
            return
        self._ran(handlers, self._firing(row, address, wanted.default))

    def _handlers(self, row: str, address: str | None) -> list[script.Handler]:
        """The script's handlers for one event, and none at all where no
        script is loaded."""
        loaded = self._script
        return [] if loaded is None else loaded.handlers(row, address)

    def _firing(
        self,
        row: str,
        address: str | None,
        default: bytes | None,
        message: str | None = None,
    ) -> Event:
        """One event, as a handler is handed it."""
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
        """A widget's text, posted where it differs from the last one posted
        under that name (ADR-0029 d.1). The name is a script's, so it is read
        and never trusted: one that would reach another topic raises."""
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
        """Where a script says a point lies (ADR-0030). The address and the
        position are a script's, so they are read and never trusted."""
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
        """Run the handlers of one event, and send the default behind a
        handler that raised.

        A handler is a person's Python, so anything at all comes out of it:
        it is logged, and the command it was standing in for is sent unless it
        had already asked for it (ADR-0013 d.8).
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
        """The station as this app has not set it: on a connect, and after
        the station restarts.

        The mark goes out first, so a station that restarts in the middle of
        the lines that follow is one the next poll still reads as restarted
        (ADR-0021 d.2). Then the script's `start`, then every desired value
        but the power, so a point handler that sets a district's mode runs
        after `start` set them all (ADR-0018 d.3). `start` has no default
        (d.4).

        The two questions the **journal** needs go between them, once a
        connect: `start` is where a railroad sets its modes and limits, so
        what comes back is the picture it has just established
        (`commands.MODES`, ADR-0022 d.2).

        The fast clock goes last, where the bus holds one (#348).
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
        """The desired picture in the order a fresh connection is handed it:
        every row but the power, in the order the topics were first heard.

        The power is the one desired value a connect does not carry out
        (ADR-0013 d.6). Every other value goes out through its handler, which
        is what makes a connect the same path as a value arriving live.
        """
        return [w for w in self._wanted.values() if w.row != WANTED_TRACK]

    # -- the script: the railroad's own commands -----------------------------

    @property
    def railroad(self) -> str:
        """The railroad the bus names, whose script this app runs. Empty
        where none is named, which is an ordinary state of a box that has
        chosen none (control ADR-0060)."""
        return self._railroad

    @property
    def changed(self) -> bool:
        """Whether the script's text has changed under this process, which is
        what ends it."""
        return self._changed

    def _on_railroad(self, topic: str, payload: Payload) -> None:
        """The railroad named on the row. Nothing is rebuilt on it — the link
        this app has and the supply it reports are the command station's, and
        the station is the same station — it is the script that is that
        railroad's and is asked for again (ADR-0015 d.3)."""
        name = payload.get("name")
        if isinstance(name, str):
            self._railroad = name
        # A load clears the clock row; the next railroad's clock goes out.
        self._clocked = None

    def load(self, text: str | None) -> None:
        """Run `text` and hold the handlers it registered.

        The **text** and not a path or a URL, which is what lets the tests
        load the sample directly (ADR-0015 d.2). `None` is a railroad with no
        script: an empty script, and every desired value sends what this app
        sends with no script at all.

        A text that raises leaves this app with no handlers and the link row
        saying so, and the text is remembered as refused so that the same one
        is not run again on every ask. The person who has to fix it reads the
        log and the row (control ADR-0050).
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
        """Ask the store for the current railroad's script, once, on the
        caller's own thread. Says whether the process has to end.

        The first ask is made before the link is opened, so that a connect
        replays the desired picture through the handlers it is going to run
        (`__main__`). After that it is `following` that asks.

        Nothing is waited for and nothing is retried here: a store that is
        not up yet is an ordinary state, and what this app does about it is
        run with no handlers and ask again (ADR-0015 d.4).
        """
        scripts = self._scripts
        if scripts is None:
            return False
        return self._took(_asked(scripts, self._railroad))

    async def following(self) -> None:
        """Ask again every `script_s`, until the text has changed.

        Returning is this app saying the process should end: a new text takes
        effect through a restart and never in place, so the railroad is stood
        down and compose brings it up on the new script (ADR-0015 d.3).

        **The request goes on a thread of its own.** A store that has accepted
        a connection and gone quiet would otherwise stop the poll and the drain
        for as long as it takes to time out, and the loop that drives the
        railroad waits for nothing but the railroad. The one other thing off
        the loop thread is the wait for the bus (`__main__._driving`), which
        delivers nothing. What the answer is made of happens back here, on the
        loop, because the bus is the loop thread's — one binding of it is
        single-threaded by contract (`tc49.lib.bus`) and this app's own rows
        are published from whichever thread drains it.

        Where there is no store there is nothing to ask and this never comes
        back: what was loaded is what runs.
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
        """What the store said, taken.

        A store that did not answer is said on the link row while there is no
        script, and changes nothing once one is loaded: the script goes on
        running and the row goes on saying what the station is doing
        (ADR-0015 d.4).
        """
        if said.away is not None:
            self._without(said.away)
            return False
        return self._read(said.text)

    def _read(self, text: str | None) -> bool:
        """What the store answered, taken: a first script loaded, a text that
        has changed reported as the end of this process, and anything else
        nothing at all.

        A first script that loads with the link already up runs `start` and
        the replay, as a connect does: `layout` can name the railroad after
        this app has connected (ADR-0024).

        A railroad change that gives the same text, or no script both times,
        changes nothing — the comparison is the text and never the name
        (ADR-0015 d.3).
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
        """A store that did not answer, said on the link row — while there is
        no script. Once one is loaded a fetch that fails changes nothing: the
        script goes on running and the row goes on saying what the station is
        doing (ADR-0015 d.4)."""
        if self._script is not None:
            return
        trouble = f"no script: {why}"
        if trouble == self._trouble:
            return
        _log.warning("%s", trouble)
        self._trouble = trouble
        self._said_link()
        self._publish_track()

    # -- the link: what the hardware reports ---------------------------------

    async def run(self) -> None:
        """Keep the link to the station, until cancelled."""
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
            # Opening is not proof the station is there. A session that ended
            # without a word keeps the backoff it was reached with, so a port
            # that accepts and drops is not a hot loop.
            if spoke:
                backoff = self._first_backoff_s
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, self._max_backoff_s)

    async def shutdown(self) -> None:
        """Stand the railroad down: zero to every locomotive this app has
        commanded, then the track off. The zeros come first because the
        station keeps a speed per locomotive and resumes it
        ([docs/dccex/README.md](../../docs/dccex/README.md)).

        Sent on whatever link is open and nothing at all where none is — a
        railroad this app cannot reach is one it was not driving — and
        awaited out, because the next thing to happen is the process ending
        and a buffer nobody flushed is a command nobody sent.
        """
        for addr in self._commanded:
            self._send(commands.traction(addr, 0.0))
        self._send(commands.track(OFF))
        # A widget's text outlives the process, so it says the district is
        # no longer read rather than what it was (ADR-0029 d.2).
        self._unread(self._districts_reported())
        writer = self._writer
        if writer is not None:
            with contextlib.suppress(OSError):
                await writer.drain()

    async def _session(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> bool:
        """One connection, from the desired state going out to the link
        going down.

        Says whether the station was answering when it ended, which is what
        the backoff is reset on. A session the poll timed out reads as one
        that heard nothing — the silence is what `_forget` already recorded —
        so a station that wedged and then dropped is retried on the same
        lengthening interval as a port that accepts and drops.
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
        """Read the station until it stops talking to us."""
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
        """Ask the station what it is doing, for as long as the link lasts.

        The first question waits out the interval rather than going with the
        desired state: a connect applies that and nothing else, and a status
        the station volunteers on being commanded arrives sooner than a poll
        would anyway.

        Two questions, and both only ask (ADR-0021 d.3). A poll runs for as
        long as the link does, so anything sent here that a station acts on
        rather than answers is acted on for as long as the railroad is up —
        which is what a lock query was, on a station whose `!` opcode takes no
        suffix: an emergency stop every second, and a train that moved a few
        centimetres and stood (control#463). `<s>` restates the power and
        `<JM 32000>` reads the stash back; neither changes anything, which is
        the property a polled command has to have.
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
        """Lower the link where the station has gone quiet on us, which the
        poll is the natural place to notice: it is already the thing asking.

        A socket that stays open is not the station answering. `dccex-usb`
        holds its clients through an outage it thinks is brief and drops
        their bytes, and a station that is powered, enumerated and mute
        leaves the mirror nothing to report at all — so the far end noticing
        that ten questions went unanswered is the only thing that catches a
        wedged station (control ADR-0066).

        What goes is everything the station told us, the same `_forget` a link
        that closed runs: a reading nobody can take is not the last one taken.
        The session itself stays — this is an observation being published, not
        the transport being torn down — so an answer arriving afterwards raises
        the link by the one path that raises it, a message read.

        A station that has not answered *yet* is left alone: that link is
        already `down` and already says why.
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
        """One whole message from the station: the link is up, and the two
        facts this app reads may have moved. Everything else on the port is
        another client's conversation and is passed over.

        The link is the station having answered and never the parse: a
        message this app reads nothing out of — a slot's speed, a sensor it
        polls — raises it just the same.
        """
        told = replies.reply(message)
        if isinstance(told, replies.Stash):
            self._stashed = True
        # The mark this app set, read back empty: every boot clears the stash,
        # so the station on the far end is not the one that was marked
        # (ADR-0021 d.4).
        restarted = isinstance(told, replies.Stash) and not told.held
        if restarted:
            # Written before the link's readings go, so the line carries the
            # build the station was last saying it ran (ADR-0022 d.2).
            self._journalled({"restart": True})
            _log.warning("the station restarted, so start runs again")
            # What it said before the restart is no longer true of it, and a
            # handler `start` replays reads its reports (ADR-0018 d.3).
            self._forget()
        if isinstance(told, replies.Power):
            if told.track:
                self._tracks[told.track] = told.on
            else:
                # The line naming no track is sent only when every one of
                # them is on, or none is, so it says the same of each.
                self._every = told.on
                self._tracks = {name: told.on for name in self._tracks}
            if told.on:
                # `1` is printed only for a district that is on, which ends a
                # trip or an alert the station said no `NORMAL` for: power
                # switched off and on by another throttle (ADR-0016 d.3).
                if told.track:
                    self._tripped.discard(told.track)
                    self._alerted.discard(told.track)
                else:
                    self._tripped.clear()
                    self._alerted.clear()
        elif isinstance(told, replies.Diagnostic):
            self._diagnosed(told)
        elif isinstance(told, replies.Lock):
            # A lock this app never sets and never lifts. `_reason` names it.
            self._paused = told.locked
        elif isinstance(told, replies.Mode):
            self._modes[told.track] = told.mode
        elif isinstance(told, replies.Limits):
            # One line carries every track, A first, so the answer replaces
            # what was held rather than adding to it.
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
        """A district tripped, back to normal, or near its limit
        (ADR-0016 d.3, d.4). A retry changes nothing: the district stays
        tripped until the station says it is normal."""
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
        """The script's handlers for what the station just reported, run after
        the fact.

        A report replaces nothing — the station has already done it — and
        fires on a **change** rather than on every answer to the poll
        (ADR-0013 d.3).

        Power is the word the bus uses for it, and a turnout's position is
        the two words a point is commanded with, so a script compares against
        what it wrote rather than against a digit.

        Every district the station has named is held against its record
        after each message, whichever message it was: a trip, a mode and a
        limit each arrive on a line of their own (ADR-0029 d.2).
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
        """One district's record, from what the station last said: tripped
        until it is normal or on again, near its limit until then, and
        otherwise what its digit says (ADR-0016 d.3, d.4)."""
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
        """The districts a record has been reported for."""
        return [address for row, address in self._reported if row == script.DISTRICT]

    def _unread(self, districts: list[str]) -> None:
        """Each of `districts` reported `unknown`, the station no longer being
        read (ADR-0029 d.2)."""
        for district in districts:
            self._reported_by(script.DISTRICT, district, UNREAD)

    def _reported_by(self, row: str, address: str, value: object) -> None:
        """One report, held and — where it differs from the last one heard —
        handed to the handlers keyed on it."""
        if self._reported.get((row, address)) == value:
            return
        self._reported[(row, address)] = value
        event = REPORTED_EVENT[row]
        handlers = self._handlers(event, address)
        if handlers:
            self._ran(handlers, self._firing(event, address, None))

    def _forget(self) -> None:
        """Let go of everything the station told us, the link having gone.

        What cannot be read is not what was last read: a district that
        tripped while we were away, or a stop somebody cleared by hand, would
        otherwise stand as an observation nobody made. The reports a script
        reads go with them, so the first thing the station says on the next
        link is a change and a handler keyed on it runs — the station on the
        far end may be one that has just come up. A district a record was
        reported for is reported `unknown`, which is also a change from
        whatever the next link says (ADR-0029 d.2)."""
        districts = self._districts_reported()
        self._answered = False
        self._last_heard = None
        self._tracks.clear()
        self._every = None
        self._tripped.clear()
        self._alerted.clear()
        self._paused = False
        self._reported.clear()
        # What a track is set to, what it may draw and what the station says
        # it is running are the station's too: the build is empty whenever it
        # is not answering (GLOSSARY.md, **build**), and a connect asks the
        # other two again.
        self._modes.clear()
        self._limits = {}
        self._build = ""
        # And what the journal last kept about each district goes with them,
        # so the first `<p…>` of the next link is a line: the station on the
        # far end may be another one.
        self._kept_power.clear()
        self._unread(districts)
        self._cv_lost()

    def _send(self, message: bytes) -> None:
        """One whole message to the station, or nothing at all because the
        link is down. Dropped and never queued: a command is honoured now or
        ignored, and the desired value is held for the next connect, which is
        where a picture is restored rather than a backlog replayed."""
        writer = self._writer
        if writer is not None:
            writer.write(message)

    # -- the bus: what the hardware is observed to do ------------------------

    def _observed(self) -> str:
        """The power this app can say it sees, folded from what the station
        has reported.

        `on` where at least one district is powered and not tripped. A district
        is tripped from the station's trip line until its `NORMAL` or a `1`,
        powered while near its limit, and otherwise what its digit says
        (ADR-0016 d.3-d.5). A station that has said nothing reads `off` too,
        which is the direction a state topic must fail in (control#181) — a
        supply that cannot be read is not one a train may move over.

        An emergency stop leaves the rails live, so it reads `on` (control
        ADR-0063). A lock the station reports is said in the reason instead
        (#290).
        """
        if not self._answered:
            return OFF
        named = set(self._tracks) | self._tripped | self._alerted
        if named:
            # Powered is a district near its limit or one whose digit reads
            # `1`, and not tripped. A district that is off is one this
            # railroad may not use, and says nothing about the rest.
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
        """Why the supply reads as it does, or None where there is nothing
        to say.

        Where this app cannot reach the station it is `UNREACHABLE_REASON`,
        and the cause stays on the link row (#403). Otherwise it names the
        districts the station tripped (ADR-0016 d.5) and a lock the station
        reports (#290).
        """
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
        """The supply, on a last-value topic and only when the fold moves —
        the word or the reason beside it: a state topic republishing what it
        already holds is noise on the trace and news to nobody. Published
        after the link, so the reason a frame carries is the current one."""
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
        """What the station is doing, which is what the link row is: said
        again whenever it moves, and written to the **journal** where the
        word itself moves.

        The row is republished when only the detail changes — a connect
        retried against a station that is not there says so each time — and
        the journal keeps the link going down and coming up rather than every
        sentence about it (ADR-0022 d.2). The log gets a line where the
        journal does. A process that has just started has a link that is
        down and has not gone anywhere, which is why the
        constructor says the row without coming through here.

        `why` goes on a `down` line: `STOPPED`, `CLOSED` or `SILENT`.
        """
        if up != self._reached[0]:
            line: Line = {"link": UP if up else DOWN}
            if why is not None:
                line["why"] = why
            self._journalled(line)
            # The line in the log that explains the output that follows:
            # `start` runs again on a link that comes back (#364).
            if up:
                _log.warning("the station answers, so start runs: %s", detail)
            else:
                _log.warning("the link is down: %s", detail)
        self._reached = (up, detail)
        self._said_link()

    def _said_link(self) -> None:
        """This app's link to the station, keyed by the id it was started
        with, with the script's trouble said beside it. Republished when the
        detail changes as well as the word: while an outage lasts the row
        goes on saying so, and *why* is what a person reads
        (control ADR-0050).

        The word is the **station** answering and nothing else, so a script
        that will not load rides on the detail and leaves the word alone
        (control ADR-0066, ADR-0015 d.4 and consequences).
        """
        up, detail = self._reached
        if self._trouble is not None:
            detail = f"{detail}; {self._trouble}"
        said = (up, detail)
        if said == self._link:
            return
        self._link = said
        frame: Payload = {"id": self._id, "link": UP if up else DOWN, "detail": detail}
        self._bus.publish(device_topic(DEVICE_LINK, self._id), frame)

    # -- the journal: what the station said, kept (ADR-0022) -----------------

    def _journalled_said(self, message: bytes) -> None:
        """One message the **journal** keeps, as a line of it.

        Every `<* TRACK … *>` whole and verbatim, `<` and `>` included, so
        that a rule changed later is run over the station's own words rather
        than over a reading this app made of them (d.2, d.3). Where the line
        names a district it carries that district's **mode** and **limit** as
        the station last reported them, which is the one thing a reader
        cannot get back afterwards: the file says what a district was set to
        and allowed at the moment the line arrived.

        `null` where the station has not said either yet. A field that is
        absent is a reading nobody took, and the empty picture is an ordinary
        state of the first second of a link.

        **A `<p…>` only where it says something different from the last one
        about the same district**, which is the rule the link row is already
        on (d.2 as amended, #269). The whole line is what is held, the mode
        and the limit with the words: a district set to another mode says
        something new about itself in the same words. Which messages are
        `<p…>` at all is `replies.kept`'s, and a `<p…>` naming no district is
        not one of them.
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
        """One line of the journal, where this app is keeping one.

        The railroad and the build go on every line (d.2): a file read a week
        later is read without a second one beside it saying which railroad
        was loaded and what the station was running. `at` is the journal's,
        stamped as the line is written (`journal.Journal`).
        """
        journal = self._journal
        if journal is None:
            return
        journal.wrote({"railroad": self._railroad, "build": self._build, **line})


def _asked(scripts: Scripts, railroad: str) -> Asked:
    """One ask of the store, and the only thing here that blocks.

    A module function and not a method, because what it may touch is what it
    is handed: it runs on a thread of its own and the app's state is the loop
    thread's (`DccEx.following`).

    A railroad nobody has named is nothing to ask about rather than a route
    with an empty name: a box that has chosen no railroad is an ordinary
    state of one (control ADR-0060, control#564).
    """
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
    """Why the station's reply `value` to `request` is no value."""
    if request.value is None and value in CV_READ_FAILED:
        return CV_READ_FAILED[value]
    if request.value is not None and value == replies.NO_ACK:
        return CV_WRITE_FAILED
    return f"the station answered {value}"


def _topic(row: str, address: str | None) -> str:
    """Where one desired value sits, from the script's word for its row and
    the address on it. A row with one thing in it — the railroad's power —
    has no address and no level under the topic."""
    topic = WANTED_BY_ROW[row]
    return f"{topic}/{address}" if address else topic


def _value(wanted: Wanted) -> object | None:
    """The value one desired frame states, as a script reads it: a position,
    an aspect, a speed, a function's bit, or the word the power is wanted in.

    The value and not the frame, and read with the library's own readers, so
    a handler compares against the same words the contract carries and never
    against a key of a payload (`control`'s `docs/BUS.md`, rule 4)."""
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
    """The message one desired value becomes, or None where it becomes none
    — a payload that cannot be read, or a value this hardware has no packet
    for. The track row answers the power alone: what a railroad wants around
    a power-on is its script's and not this value's.

    The row, the address and the payload rather than a `Wanted`, because a
    `Wanted` holds what this returns.
    """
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
