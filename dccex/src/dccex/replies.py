"""What the station says, and the facts this app reads out of it.

The station writes `<…>` messages to every client, replies and unasked
broadcasts alike, and one byte stream cannot say which a line is —
`dccex-usb` fans the whole conversation to everybody and routes nothing
(control ADR-0043). So what arrives here is everything the station has to say to
anyone, and the reading is deliberately narrow: the power each track is in,
whether the emergency-stop lock is on, the diagnostic lines that say a district
tripped (ADR-0016), the stash entry a boot clears (ADR-0021), what each track
is set to and the most each may draw, the **build** off the banner's `G-`
field, the turnouts the station keeps of its own, which are read for a
**script** to be keyed on and for nothing else
(ADR-0013 d.3), the reply to a programming command of this app's, and the
refusal line `<X>`. Everything else — a slot's speed, a sensor it
polls, a fast clock — is another client's business and is passed over unread.

The mode, the limit and the build are read for the **journal**, which stamps
what a district was set to and allowed when a line about it arrived
(ADR-0022 d.2). `kept` is the other half of that: which messages the journal
keeps, the district each names and which of the two kinds it is, which is a
wider reading than `reply`'s — a `<* TRACK C INVERT (fast) *>` is a line the
journal keeps whole and no fact this app acts on.

Pure, all of them. `messages` is the framing rule, bytes in and whole
messages out; `reply` is one message read into a fact or into `None`. Neither
raises, and a message this app does not recognise is not an error: it is the
ordinary case, most of the traffic on the port being somebody else's.

`dccex-usb` frames the same `<…>` delimiters and this is not shared with it.
Apps import `tc49.lib` and themselves, never each other (control ADR-0013), and
the delimiters are the hardware's rather than a contract of ours — `dccex-usb`
mirrors a device and holds its own copy for the same reason it imports nothing
else of ours.
"""

import re
from dataclasses import dataclass

from dccex.commands import CV_ID, STASH_ID

MAX_MESSAGE = 1024
"""How long a message may grow before it is taken for a broken sender. The
station's longest line is its status banner; nothing it says approaches this,
so a buffer that passes it is a stream that has lost its `>` and is dropped
rather than grown without bound."""

START = ord("<")
END = ord(">")

TRACKS = "ABCDEFGH"
"""The letters a track can be called. A `<p…>` line naming anything else —
`MAIN`, `PROG`, `JOIN` — is naming a **mode** rather than a district, and is
passed over: reading it as a track would put a district on the railroad that
the hardware does not have and leave the power reading `off` for good."""


@dataclass(frozen=True)
class Power:
    """What one `<p…>` line says: which track, and whether it reads on.

    `track` is empty on the line that names none, which the station sends
    only when every track is on or none is. The digit is `1` only for a track
    that is fully on — one that is powered but watching a rising current, and
    one that has tripped, both print `0`. The diagnostic lines tell those two
    apart (`Diagnostic`, ADR-0016).
    """

    track: str
    on: bool


@dataclass(frozen=True)
class Turnout:
    """What one `<H…>` line says: which turnout the station named, and
    whether it reads thrown.

    The station keeps turnouts of its own and this app commands none of them
    — a point is thrown with a stateless accessory packet, and the position
    the station answers with is one it faked (control ADR-0022). So this is
    never read back as an observation and is not what `device/point` is
    published from (ADR-0030). It is read because a **script** may be keyed
    on it: a throw from JMRI or a hand-held throttle reaches a railroad's own
    commands only this way, after the station has acted (ADR-0013 d.3).

    The id is the station's own turnout number, which is what its table is
    keyed by and not the accessory number a `point` is commanded with.
    """

    point: str
    thrown: bool


@dataclass(frozen=True)
class Lock:
    """Whether the station says its emergency-stop lock is on: `<!PAUSED>`
    and `<!RESUMED>`, which it broadcasts on the lock changing and on being
    asked. It is named in the `device/track` reason and leaves `power` as it
    is (#290)."""

    locked: bool


TRIP = "trip"
RESTORE = "restore"
NORMAL = "normal"
ALERT = "alert"
"""The kinds of `<* TRACK X … *>` line this app reads (ADR-0016)."""

_DIAGNOSTIC = re.compile(
    rb"\* TRACK ([A-H]) "
    rb"(?:(?P<trip>POWER OVERLOAD|FAST OVERLOAD|FAULT PIN detected)"
    rb"|(?P<restore>POWER RESTORE)|(?P<normal>NORMAL)|(?P<alert>ALERT))\b"
)
"""The station's words, as rails49/CommandStation-EX lists them in
`docs/commands.md#diagnostics`. `FAST OVERLOAD` is the cut the Guard makes: on
rails49 every DCC track is guarded while powered, so it is most cuts and it
comes with no `ALERT` before it (#251). The rails49 fork owns them (ADR-0016
d.3 as amended, consequences)."""


_STASH = str(STASH_ID).encode()
"""The one stash entry this app reads, as the station writes it. The number is
`commands`' because it is this app's to choose; the rest of the station's
stash is EXRAIL's and other clients' (ADR-0021 d.1)."""


@dataclass(frozen=True)
class Stash:
    """What one `<jM 32000 …>` line says: whether the entry this app set is
    still there.

    A stash is held in the station's RAM and is empty after every boot
    (`Stash.cpp`), so `held` is false for a station that has restarted since
    the entry was set (ADR-0021 d.4). The value the station answers with is a
    locomotive id and names nothing here: anything that is not `0` is the
    mark.
    """

    held: bool


@dataclass(frozen=True)
class Diagnostic:
    """What one `<* TRACK X … *>` line says about district X: it tripped,
    the station is retrying it, it is back to normal, or its current is
    rising (ADR-0016 d.3, d.4)."""

    track: str
    kind: str


_MODIFIERS = {b"A": "AUTO", b"I": "INV", b"A I": "AUTO_INV"}
"""The letters the station puts after MAIN or BOOST, and the word the `<=`
command takes for them. A reversed auto-reverse track is `A I`."""

_MODE = re.compile(rb"= ([A-H]) (?:(MAIN|BOOST) (A I|A|I)|([A-Z]+)(?: \d+)?)$")
"""What a track is set to, as the station answers `<=>`: `<= A MAIN>`. A DC
track carries its cab after the mode (`<= C DC 3>`) and the cab is left on the
line; MAIN and BOOST carry modifiers where they have them (`<= C MAIN A I>`).
The page reads the same line the same way (`ui/src/decoder.js`), and neither
reads the other's copy — the `<…>` syntax is the hardware's."""

_LIMITS = re.compile(rb"jG((?: -?\d+)+)$")
"""The most each track may draw, in milliamps and track A first, as the
station answers `<JG>`: `<jG 1233 1233 250 250>`. The letter says which `j`
line it is; `<jI …>` is the current each is drawing and is not read here."""

_BANNER = re.compile(rb"iDCC-EX V-\S+ / \S+ / \S+ G-(\S+)$")
"""The banner, for the one field this app reads off it: `G-` is the **build**
(GLOSSARY.md). A banner without one is no reading — the station would be saying
it came up without saying as what."""


@dataclass(frozen=True)
class Mode:
    """What one `<= X MODE>` line says: which track, and the word the `<=`
    command takes for what it is set to.

    Read for the **journal**, which stamps a district's mode on a line about
    it (ADR-0022 d.2). Nothing else here acts on a mode: which mode a track
    is set to is the railroad's **script**'s to decide (ADR-0013).
    """

    track: str
    mode: str


@dataclass(frozen=True)
class Limits:
    """What one `<jG …>` line says: the most each track may draw, in
    milliamps, track A first.

    One line carries every track, so this is the list and not a pair. Read
    for the **journal** (ADR-0022 d.2).
    """

    milliamps: tuple[int, ...]


@dataclass(frozen=True)
class Banner:
    """What the station says it is running: the `G-` field of the banner it
    sends when it comes up and answers `<s>` with.

    The **build**, which is a fact reported by the hardware and goes with the
    **link** (GLOSSARY.md). Read for the **journal**, which carries it on every
    line (ADR-0022 d.2); the row this app publishes carries no build, which
    went to the mirror's face with the flash (control#567).
    """

    build: str


@dataclass(frozen=True)
class Kept:
    """What the **journal** keeps one message for: the district it names, and
    which of the two kinds it is.

    A wider reading than the facts above and a shallower one. The journal
    keeps every `<* TRACK … *>` whole and decides nothing about it
    (ADR-0022 d.2, d.3), so a line this app acts on nothing out of —
    `<* TRACK C INVERT (fast) *>`, which is a reverser doing its job — is kept
    all the same, and the district is read off it so that a reader of the
    journal can count by district without reading the station's words again.
    `district` is the empty string on a `<* … *>` line about something other
    than a track.

    `power` says the message is a `<p…>`, which the journal keeps only where
    it says something different from the last one about the same district
    (`DccEx._journalled_said`). Which kind a line is is read here, the `<…>`
    syntax being known in this module and not in the app.
    """

    district: str
    power: bool


def messages(buffered: bytes, arrived: bytes) -> tuple[bytes, list[bytes]]:
    """Fold `arrived` into `buffered`: what is still partial, and the
    messages that completed, delimiters included and in the order they
    closed.

    Bytes outside a message are dropped — before a `<` there is nothing for
    them to belong to, and after a `>` the same — and a `<` inside a message
    starts it over, what came before never having been one.
    """
    partial = buffered
    whole: list[bytes] = []
    for byte in arrived:
        if byte == START:
            partial = b"<"
        elif not partial:
            continue
        elif byte == END:
            whole.append(partial + b">")
            partial = b""
        else:
            partial += bytes((byte,))
            if len(partial) > MAX_MESSAGE:
                partial = b""
    return partial, whole


NO_ACK = -1
"""A reply to a programming command: no acknowledgement from the locomotive
after two retries (rails49/CommandStation-EX `DCC.cpp`, `DCCACK.cpp`). On a
write it is also what every other failure reads as."""

NO_CURRENT = -2
"""A reply to a programming command: the programming track cannot measure
current (rails49/CommandStation-EX `DCCACK.cpp`)."""

NO_TRACK = -3
"""A reply to a programming command: the station has no programming track
(rails49/CommandStation-EX `DCCACK.cpp`)."""

_PROGRAMMED = re.compile(rb"r(\d+)\|(\d+)\|(\d+) (-?\d+)$")
"""The reply to a read or a write on the programming track:
`<rn1|n2|cv value>`, with no space after `r` (`DCCEXParser.cpp`)."""


@dataclass(frozen=True)
class Programmed:
    """What one `<r32000|number|cv value>` line says: the reply to a read or
    a write on the programming track that this app sent.

    `number` is the second of the two numbers the command carried
    (`commands.CV_NUMBERS`). `value` is as the station said it: the value
    read or written, or one of `NO_ACK`, `NO_CURRENT` and `NO_TRACK`.
    """

    number: int
    cv: int
    value: int


@dataclass(frozen=True)
class Refused:
    """The line `<X>`: the station refused a command. It names neither the
    command nor the client that sent it."""


Told = (
    Power
    | Lock
    | Turnout
    | Diagnostic
    | Stash
    | Mode
    | Limits
    | Banner
    | Programmed
    | Refused
)
"""Everything one message can be read into. Named because the union is what
the translator holds a message as, and what it does with each is one place
(`DccEx._heard`)."""


def reply(message: bytes) -> Told | None:
    """The fact one whole message states, or None where it states none of
    those this app reads."""
    body = message[1:-1]
    if body.startswith(b"jM "):
        return _stash(body[3:])
    if body.startswith(b"jG"):
        return _limits(body)
    if body.startswith(b"*"):
        return _diagnostic(body)
    if body.startswith(b"="):
        return _mode(body)
    if body.startswith(b"i"):
        return _banner(body)
    if body == b"!PAUSED":
        return Lock(locked=True)
    if body == b"!RESUMED":
        return Lock(locked=False)
    if body.startswith(b"H "):
        return _turnout(body[2:])
    if body == b"X":
        return Refused()
    if body.startswith(b"r"):
        return _programmed(body)
    if not body.startswith((b"p0", b"p1")):
        return None
    named = body[2:].strip().decode(errors="replace")
    if named == "":
        return Power(track="", on=body[1:2] == b"1")
    if len(named) == 1 and named in TRACKS:
        return Power(track=named, on=body[1:2] == b"1")
    return None


def _stash(named: bytes) -> Stash | None:
    """A `<jM id loco>` line read, or None where it is no such line or names
    another entry.

    An id and a value: the station answers one entry per line, and the longer
    forms it prints for `<JM>` with no id name more or fewer fields. An id
    that is not this app's is another client's entry and no fact of ours.
    """
    fields = named.split()
    if len(fields) != 2 or fields[0] != _STASH or not fields[1].isdigit():
        return None
    return Stash(held=fields[1] != b"0")


def _programmed(body: bytes) -> Programmed | None:
    """A `<r32000|number|cv value>` line read, or None where it is no such
    line or carries another first number, which is another client's. The
    other `<r…>` forms answer commands this app does not send."""
    found = _PROGRAMMED.match(body)
    if found is None or int(found.group(1)) != CV_ID:
        return None
    return Programmed(
        number=int(found.group(2)), cv=int(found.group(3)), value=int(found.group(4))
    )


def _turnout(named: bytes) -> Turnout | None:
    """A `<H id state>` line read, or None where it is no such line.

    Two fields and a digit: `1` is thrown, the polarity a `point` is
    commanded with. The station's longer forms — a turnout's description, the
    `<H>` list it sends when asked — carry more fields or a word where the
    digit goes, and this app reads neither: a line it does not recognise is
    the ordinary case here (control ADR-0050).
    """
    fields = named.split()
    if len(fields) != 2 or fields[1] not in (b"0", b"1"):
        return None
    point = fields[0].decode(errors="replace")
    return Turnout(point=point, thrown=fields[1] == b"1")


def _diagnostic(body: bytes) -> Diagnostic | None:
    """A `<* TRACK X … *>` line read, or None where it is any other
    diagnostic."""
    found = _DIAGNOSTIC.match(body)
    if found is None:
        return None
    kind = next(name for name, said in found.groupdict().items() if said)
    return Diagnostic(track=found.group(1).decode(), kind=kind)


def _mode(body: bytes) -> Mode | None:
    """A `<= X MODE>` line read, or None where it is no such line. The longer
    forms `<=>` is answered with for a track it has nothing to say about name
    more or fewer fields and are not read."""
    found = _MODE.match(body)
    if found is None:
        return None
    named = found.group(4)
    if named is None:
        named = f"{found.group(2).decode()}_{_MODIFIERS[found.group(3)]}".encode()
    return Mode(track=found.group(1).decode(), mode=named.decode())


def _limits(body: bytes) -> Limits | None:
    """A `<jG …>` line read, or None where it is no such line."""
    found = _LIMITS.match(body)
    if found is None:
        return None
    return Limits(milliamps=tuple(int(said) for said in found.group(1).split()))


def _banner(body: bytes) -> Banner | None:
    """The banner read for its `G-` field, or None where the line carries
    none. The link is the station having answered and never the parse, so a
    banner that reads as nothing here raises it just the same
    (`DccEx._heard`)."""
    found = _BANNER.match(body)
    if found is None:
        return None
    return Banner(build=found.group(1).decode(errors="replace"))


def kept(message: bytes) -> Kept | None:
    """Whether the **journal** keeps this message, and the district it names,
    or None where the journal keeps it not at all.

    Every `<* TRACK … *>`, and every `<p…>` that names a district
    (ADR-0022 d.2 as amended). The district is the letter either kind names;
    a `<* … *>` line the station wrote about something other than a track
    names none.

    **A `<p…>` naming no district is kept not at all**: the bare `<p0>` and
    `<p1>`, and the ones naming `MAIN`, `PROG` or `JOIN`, which are naming a
    **mode**. The station prints them in `broadcastPower()` alone, always
    after a `<pN X>` line for each district, so they say nothing the lines
    beside them do not (rails49/CommandStation-EX,
    `CommandDistributor::broadcastPower`, #269).
    """
    body = message[1:-1]
    if body.startswith(b"p"):
        district = _district(body[2:])
        return Kept(district=district, power=True) if district else None
    if body.startswith(b"* TRACK "):
        return Kept(district=_district(body[8:]), power=False)
    return None


def _district(rest: bytes) -> str:
    """The district the first field of `rest` names, or the empty string
    where it names none: one letter, and one the hardware can have."""
    named = rest.split()[:1]
    letter = named[0].decode(errors="replace") if named else ""
    return letter if len(letter) == 1 and letter in TRACKS else ""
