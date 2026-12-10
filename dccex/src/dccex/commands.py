"""The mapping: one desired value in, the exact bytes the station is sent out.

Every row of the device vocabulary this app recognises has a function here,
and each is **pure** — no socket, no state, no clock — so the whole protocol
is asserted as "this value, these bytes" on a machine with nothing plugged
in. The `<…>` syntax is this app's private business and appears nowhere else
in the repository (control ADR-0043);
[docs/dccex/README.md](../../docs/dccex/README.md) is where it is written down.

The three CV commands a request on `tc49/layout/cv_asked` becomes are here
too: a read and a write on the programming track, and a write on the main.

Six of the eleven functions answer `None`. A value this app cannot put on a
wire — a position that is neither `closed` nor `thrown`, an aspect no head
here is wired for, a function value the station's binary `<F>` cannot express,
a CV number or value the station cannot take — sends **nothing** rather than
something near it: a translator that guessed
would move a turnout the layout did not ask for, and a faked action is worse
than silence, which is the same rule that keeps a commanded position from
being echoed back as a measured one (control ADR-0022, control ADR-0050).

The words that are not table rows are here too — `STATUS` and `STASH`, the
two a poll is made of, `MARK`, which sets the stash a restart is read off
(ADR-0021), and `MODES` and `LIMITS`, the two a connect asks for the
**journal** (ADR-0022) — because they are bytes on the same wire and belong
beside the rest of the protocol. What a railroad wants of its station that no
row here covers — a track's mode, a district's current limit — is its
**script**'s and is written in the station's own language, so nothing here
has a vocabulary for setting either; the two that ask are the station's own
questions and name no mode and no number (ADR-0013, `script.py`).
"""

from tc49.lib.inventory import OFF, ON

STEPS = 126
"""What a speed's magnitude is scaled to. The station takes `0..126` and
maps `1..126` onto DCC steps `2..127`, keeping step 1 for the emergency stop
it sends itself; `0` is the ordinary stop and is what a `speed` of `0.0`
becomes."""

FORWARD = 1
REVERSE = 0
"""The station's direction bit: `1` is forward. A speed is signed for
direction along the track and its magnitude is the fraction of the
locomotive's maximum, so the sign is read off here and never reaches the wire
as a number."""

CLOSED = "closed"
THROWN = "thrown"
"""The two positions a point takes. `thrown` writes a `1` into the accessory
packet, which is the polarity the station's own throttles and JMRI use."""

ASPECTS = {"stop": 0, "caution": 1, "clear": 2}
"""What each aspect this system shows is worth to the head wired to it.
`stop` is `0` because the extended accessory packet reserves it for stop; the
other two are this railroad's wiring and nothing above the layout interface
knows them, an aspect being a name rather than an enum. A name absent from
here is a head this translator cannot show it on, so nothing is sent."""

LINEAR_MAX = 2044
"""The accessory numbers a basic packet reaches, `1` upward: four
sub-addresses under each of 511 decoder addresses. What the drawing types on
a turnout is this number, the one a throttle and DecoderPro show, and
splitting it into the packet's address and sub-address is this app's."""

EXTENDED_MAX = 2044
"""The addresses the station takes for an extended accessory packet, `0`
upward. The station adds the RCN-213 offset of 3 to the address it is given,
and the packet's address field is eleven bits, so the last address that fits
is `2044` and `<A 2045 0>` is answered `<X>` (#252, rails49/CommandStation-EX
`docs/commands.md`, *Accessories*). A signal is addressed in that space and
not in the linear one: it takes an aspect rather than a pair of positions, so
nothing is split off it."""

STATUS = b"<s>"
"""One half of a poll, `STASH` the other. `<s>` makes the station restate
every track's power. A trip is read from the station's diagnostics, which the
mirror passes on, and not from the poll: the digit reads `0` for a tripped
district and for a powered one near its limit (ADR-0016).

Nothing else is asked, because a station is polled only for what it can
answer. A poll is this and the stash whatever build the station runs. The lock
is not asked about, for the reasons `track()` and control#464 give. The lock is
one firmware branch's command, so this app does not use it, and on a station
older than the lock `<!Q>` is read as `<!>`, the emergency stop itself
(control#463). A lock another throttle sets is still read, off the station's
`<!PAUSED>` and `<!RESUMED>` broadcasts (`replies.Lock`)."""

STASH_ID = 32000
"""The stash entry this app owns, and the only one it writes or reads
(ADR-0021 d.1). A stash is held in the station's RAM and is empty after every
boot, so an entry this app set and finds empty is a station that has
restarted. The parser takes `<JM>` in every build, EXRAIL or not."""

MARK = f"<JM {STASH_ID} 1>".encode()
"""What sets the entry, sent before anything else on a connect and after a
restart (ADR-0021 d.2). The value is a locomotive id to the station and names
nothing here: what is read back is whether there is one at all, so `1` is the
smallest thing that is not empty."""

STASH = f"<JM {STASH_ID}>".encode()
"""The other half of a poll. `<JM id>` answers `<jM id loco>`, `0` where the
entry is unset, and sets nothing — the property a polled command has to have
(`STATUS`)."""

MODES = b"<=>"
LIMITS = b"<JG>"
"""The two asked once on a connect, after `start` (ADR-0022 d.2). `<=>` makes
the station name what every track is set to and `<JG>` the most each may
draw, which are the two fields a journal line about a district carries beside
it. They are asked after `start` because `start` is where a railroad sets
both, so what comes back is the picture the script has just established and
not the one it replaced.

Not in the poll. The station broadcasts a mode the moment it changes
(`TrackManager.cpp`), a limit is a railroad's own setting and changes when its
script does, and a poll is for what moves on its own (`STATUS`)."""

HOST_TIMEOUT = b"<G 3>"
"""Sent on each `tc49/layout/alive_confirmed`. The station cuts track power
3 s after the last one (rails49/CommandStation-EX#5)."""

RATE_MAX = 63
"""The fastest fast clock the station is told: the most RCN-122 allows."""


def traction(addr: str, speed: float) -> bytes:
    """A locomotive's speed: `<t addr step dir>`.

    The magnitude is the fraction of that locomotive's maximum, so a fraction
    past `1.0` is full speed and never more — there is nothing above the
    maximum to ask for, and clamping is the one reading that cannot invent
    motion. `0.0` is step `0`, the ordinary stop, and takes the forward bit
    because a train standing still has no direction to state.

    Never `None`: `speed` is a number by the time it reaches here, and every
    number names a speed this station can be told.
    """
    magnitude = min(abs(speed), 1.0)
    direction = REVERSE if speed < 0 else FORWARD
    return f"<t {addr} {round(magnitude * STEPS)} {direction}>".encode()


def function(addr: str, number: str, value: bool) -> bytes:
    """A locomotive's function: `<F addr n 0|1>`.

    The station's function is a **switch** and so is the row that reaches it: a
    function is one bit here as it was everywhere else it was checked (control
    ADR-0063). So every value the row can carry is one this station can be told,
    and this is **never `None`** for the reason `traction` is not — there is
    nothing left to refuse. What people mean by a range is decoder
    configuration, which is a different capability and no packet of this shape.
    """
    return f"<F {addr} {number} {int(value)}>".encode()


def point(addr: str, position: str) -> bytes | None:
    """A turnout's position, as a **stateless** accessory packet:
    `<a addr sub act>`.

    Stateless is the point of it. The station also keeps turnouts of its own and
    answers a throw with a position it has faked, and this app wants neither:
    `align` carries the points its transit needs every time, so a translator
    throws what it is told and holds no table (control ADR-0031, control
    ADR-0043), and a faked reply is what `device/point` is never published from.

    The address the drawing types is the accessory number a throttle shows,
    `1` upward; the packet wants a decoder address and a sub-address, so the
    number is split into them here — four sub-addresses to a decoder, the
    same arithmetic the station does for the one-argument form of the same
    command.
    """
    linear = _number(addr, LINEAR_MAX, least=1)
    if linear is None or position not in (CLOSED, THROWN):
        return None
    decoder, sub = divmod(linear - 1, 4)
    return f"<a {decoder + 1} {sub} {int(position == THROWN)}>".encode()


def signal(addr: str, aspect: str) -> bytes | None:
    """A signal head's aspect, as an extended accessory packet:
    `<A addr aspect>`.

    Extended and not basic, because a head shows three aspects where a basic
    packet has two positions. What each aspect is worth to the head is
    `ASPECTS` and is wiring, not contract: the dispatcher publishes a name
    and what a signal makes of it is a translator's (control#203).
    """
    address = _number(addr, EXTENDED_MAX, least=0)
    if address is None or aspect not in ASPECTS:
        return None
    return f"<A {address} {ASPECTS[aspect]}>".encode()


def track(power: str) -> bytes:
    """The railroad's power, in the one word the whole railroad shares.

    `on` and `off` reach every track the station has, a power district being
    a hardware fact that does not reach the bus: there is one railroad-wide
    desired power and a translator maps it onto however many districts its
    hardware drives (`control`'s `docs/BUS.md`, *Device vocabulary*).
    """
    if power == ON:
        return b"<1>"
    assert power == OFF, power
    return b"<0>"


def clock(time: int, speed_up: float) -> bytes:
    """The fast clock: `<JC minute rate>`.

    `time`'s seconds are dropped, the station counting minutes. `speed_up`
    is rounded and held to `1..63`.
    """
    rate = min(max(round(speed_up), 1), RATE_MAX)
    return f"<JC {time // 60} {rate}>".encode()


ADDRESS_MAX = 10239
"""The highest locomotive address the station takes
(rails49/CommandStation-EX `DCCEXParser.cpp`)."""

CV_MAX = 1024
"""The highest CV number; the lowest is 1."""

VALUE_MAX = 255
"""The highest value a CV holds; the lowest is 0."""

CV_ID = STASH_ID
"""The first of the two numbers a programming command carries and its reply
repeats. It is this app's own, the same number as its stash entry, and fixed:
a reply with another first number is another client's."""

CV_NUMBERS = 32767
"""The second of the two numbers runs from 1 to this and starts again at 1.
The station reads a parameter as a 16-bit signed number."""


def cv_number_after(last: int) -> int:
    """The second number after `last`, `0` being the one held before any
    command was sent."""
    return last % CV_NUMBERS + 1


def cv_read(cv: int, number: int) -> bytes | None:
    """A read on the programming track: `<R cv 32000 number>`."""
    if not 1 <= cv <= CV_MAX or not 1 <= number <= CV_NUMBERS:
        return None
    return f"<R {cv} {CV_ID} {number}>".encode()


def cv_write(cv: int, value: int, number: int) -> bytes | None:
    """A write on the programming track: `<W cv value 32000 number>`.

    Always four parameters. The station takes its busy flag before it counts
    them, so a `<W>` with three, or five or more, is refused with the flag
    still set, and every programming command after it is refused until the
    station restarts (`DCCEXParser.cpp`).
    """
    if (
        not 1 <= cv <= CV_MAX
        or not 0 <= value <= VALUE_MAX
        or not 1 <= number <= CV_NUMBERS
    ):
        return None
    return f"<W {cv} {value} {CV_ID} {number}>".encode()


def cv_write_main(addr: str, cv: int, value: int) -> bytes | None:
    """A write on the main to the locomotive at `addr`: `<w addr cv value>`.

    The station checks none of the three: address `0` is the broadcast
    address, a CV over 1024 wraps and the value is cut to a byte, so this is
    where each stops.
    """
    address = _number(addr, ADDRESS_MAX, least=1)
    if address is None or not 1 <= cv <= CV_MAX or not 0 <= value <= VALUE_MAX:
        return None
    return f"<w {address} {cv} {value}>".encode()


def _number(addr: str, most: int, *, least: int) -> int | None:
    """An address as the station's own number, or None where it is no such
    address. Read and never trusted like any other field (`control`'s
    `docs/BUS.md`, rule 4): the drawing types a plain string and nothing
    checks its shape there, so this is where a string that is no accessory
    number stops."""
    if not addr.isdigit():
        return None
    number = int(addr)
    return number if least <= number <= most else None
