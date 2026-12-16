"""Reading a payload from outside, where both apps read the same one (#127).

Anything at all can be published on a topic a person's page writes, so a
payload is **read** rather than trusted, and reading it **never raises**
(ADR-0034): a field that is missing or the wrong shape fails the read whole,
and what a failed read is worth is the caller's — an answer where there is an
id to address, a drop where there is not.

The scheduler reads a gesture off `tc49/schedule/request_wanted`, the
dispatcher a request off `tc49/dispatch/request_submitted`. The two differ by
the id and the departure end the scheduler adds (ADR-0036) and agree on the
two fields a gesture is, so those two are read here and each app keeps its own
shape. The scheduler's other leaf, `tc49/schedule/reversal_wanted`, names a
train and nothing else, and is read here for the same reason: nothing raises.
The dispatcher's own leaf `tc49/dispatch/placement_wanted` is read here
beside them: which app reads a
gesture is not what decides where the reading lives — that nothing raises is
(#152).

`tc49/layout/state/power` is read here for that reason and not the first one:
no page writes it, but the layout binding is another process, and a dispatcher
that raised on a frame it sent would be taken down by that binding's bug the
moment the bus stops being in-process (#173). It is the one reader here that
answers a value rather than `None`, and `power` says why (#175).

A settled reading is read here beside it, so the whole layout role is read and
no frame that role publishes can take the dispatcher down (#181). The power enum
came first because it is the one whose *drop* would be unsafe, and the two
readers fail in opposite directions for that reason: a reading that cannot be
read is dropped, where `power` has no `None` (`settled_reading`).

The dispatcher's **announcements** are read here for the layout binding's
reason and not the browser's, one step further out (#259): the scheduler
keeps facing off `move_granted`, `route_chosen`, `train_placed` and
`train_removed`, and a payload proves nothing about its sender, so a frame
claiming to be one of those may not take the scheduler down. They are the
first payloads read here that no gesture writes, which is why they are read
by shape alone — `grant` and `chosen` say that names were named, and whether
those names name anything is the layout's (`lib.layout.transit_ends`).

The aspect of `move_granted` is read here beside `grant` and not on it, because
its readers want different fields of the one frame (#283): `granted_aspect`
says why.

The command that moves the train is read here too (#262): the layout
interface acts on `tc49/layout/move`, the topic names the interface because
the interface responds to it and says nothing about who published this frame,
and the process that publishes it today is the dispatcher, right after each
grant (#1664) — another container under MQTT, whose bug must not stop the
binding running the railroad. It is
the first payload here read by whatever drives the track rather than by an app
on the bus's other side, so the simulator and a hardware binding
read the one reading (ADR-0030).

The **sensor** report is read here for that same reason (#288): `layout` settles
what a detector states and passes it on, so the level and the reason it gives
for saying nothing are read on the way in, where the settled row that becomes is
read on the way out.

`align`, the other command, is read here beside it, and with it everything
else the core app `layout` is handed (#287): the power a page commands, the
aspects the dispatcher shows, and the two device rows the railroad's power is
folded from. They arrive from four different publishers and `layout` answers
none of them — it reports observations — so every one of them is a frame that
must be droppable. The simulator reads the power a page commands
and the `moving` row that ends a drain, answering the band's presses as
`layout` does (ADR-0070), and `align`, whose transit it lists as set at once
since it throws no points (#1425).

The throttle's **gestures** are read here for the first reason of them all
(#297): a person's page writes them, any number of pages may write each, and
`layout` acts on them with nothing to answer back to. The first two are the pair that
takes a train in a throttle and turns it, and `layout` is where the two meet
the roster and become a speed on a decoder — which is why neither reader knows
anything of a train beyond its name. Each now names the throttle by the id its
page minted, beside the `throttle_alive` that keeps its trains held and the
`state/taken` that says who holds which (ADR-0079): `wanted_take`,
`alive_throttle` and `taken`. A third gesture, `wanted_function`, switches
one of the train's functions by the name the catalogue gives it, and reaches
a decoder the same way (#849).

The **desired half of the device vocabulary** is read here from the other
side of the same seam (#289): `layout` writes those rows and a translator
acts on the ones it recognises, so the reading belongs where the writing's
does. A translator answers nothing either — it reports observations — and
there will be more than one of them, each reading the identical rows for the
hardware it drives, which is this module's first reason and its second at
once. `commanded_power` is the reader for `wanted/track`, the same word on
the same axis as the gesture that moved it, so the desired power is not read
twice.

**No translator is an app of this repository any more**, and those four
readers have no caller in `src/tc49`: `desired_speed`, `desired_function`,
`desired_position` and `desired_aspect` are imported through this package by
`dccex`, which left for
[`dccex`](https://github.com/rails49/rails49/tree/main/dccex) with #587. They are the
reading of rows `layout` here writes, and a second copy of it over there
would be the drift this module exists to prevent.

The scheduler's **retained facing** is read here for a third reason (#277):
it is the first payload here whose reader is also its writer. A retained value
is handed back at construction by a broker that outlived the app, it can be
hand-edited there, and rule 4 exempts no payload for having once been the
reader's own. What subscripting one gives is not a dropped frame but an app
that does not start at all, so the scheduler reads it and starts cold where it
cannot.

The dispatcher's **retained allocation picture** is the second of those, and
the same rule (#278). A retained value being a payload is not a property of
the topic it sits on: the two are read side by side here so that neither app
has its own way of reading its own last value, and the entry-at-a-time rule
they share is `_named`.

The dispatcher's **moving row** is read here beside the aspects, and for the
same reason one step on (#407): `layout` is handed it so that a drain ends
where the command is answered rather than on whoever sent it (ADR-0062,
ADR-0078).

A person's **throw by hand**, `tc49/dispatch/point_wanted`, is read here for
the first reason of all (ADR-0068): a page writes it and the dispatcher
answers nothing back. `wanted_point` reads it as the `Point` a way carries.

The **stamp** a state payload carries is read here for the first reason of
all (#240): it is a field like any other, arriving from another process,
and a reader that subscripted it would be taken down by whatever wrote it.
`Ordering` is the comparison a consumer makes with it, and it lives here
because this is where payloads are read — the stamping lives where the
binding publishes, in `bus.bus`.

The scheduler's **timetable** payloads are read here (#1345, #1352): the
gestures a page writes, `wanted_timetable`, `wanted_record`, `wanted_entry`,
`wanted_rename` (#1354) and `wanted_repeat` (#1368); the clock row
it moves the timetable's time by, `said_clock`; and, at a restart, the name
on its own retained row, `loaded_timetable`, and the requests the
allocation lists, `listed_requests`. One more gesture, `wanted_start`,
starts the loaded timetable, `wanted_stop` stops it (#1673), and
`rejected_for` reads why a request to a start block was rejected (#1353).
"""

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import cast

from bus.inventory import (
    AT,
    CLEAR,
    CLOSED,
    DRAINING,
    DRIVINGS,
    MANUAL,
    OCCUPIED,
    OFF,
    ON,
    POWERS,
    SUPPLY,
    THROWN,
    UNKNOWN,
    Link,
    is_state_topic,
)

from tc49.lib.layout import LEADING_ENDS, Point
from tc49.lib.rejection import Reason
from tc49.lib.settings import (
    arrival_allowance,
    clear_hold,
    confirm_time,
    on_or_off,
    point_gap,
    scale,
    sensor_silence,
    short_blocks,
    speed,
    throttle_silence,
    without_sensors,
)
from tc49.lib.timetable import Entry, read_entry, read_time


@dataclass(frozen=True)
class Gesture:
    """The train and arrival ends a payload names: a gesture whole, and the
    part of a request that is one."""

    train: str
    arrivals: tuple[str, ...]


def gesture(payload: object) -> Gesture | None:
    """The gesture the payload names, or None where it names none."""
    if not isinstance(payload, dict):
        return None
    train, dest = (
        cast(dict[str, object], payload).get(key) for key in ("train", "dest")
    )
    if not isinstance(train, str) or not isinstance(dest, list):
        return None
    ends = cast(list[object], dest)
    if not all(isinstance(end, str) for end in ends):
        return None
    return Gesture(train, tuple(cast(list[str], ends)))


def named_train(payload: object) -> str | None:
    """The train a payload naming one and nothing else states, or None where
    it names none.

    A train is the whole payload on `tc49/schedule/reversal_wanted`, where
    turning around at rest moves nothing so there is no destination to state
    and no departure end to choose, and on `tc49/dispatch/train_removed`,
    where a train off the layout stands in no block (ADR-0039). One shape,
    one reader: which topic it arrived on is the caller's.
    """
    if not isinstance(payload, dict):
        return None
    train = cast(dict[str, object], payload).get("train")
    return train if isinstance(train, str) else None


@dataclass(frozen=True)
class TimetableWanted:
    """What a `tc49/schedule/timetable_wanted` gesture asks for: the
    timetable `name` loaded, or, with `new`, a new one of that name made
    (#1345)."""

    name: str
    new: bool


def wanted_timetable(payload: object) -> TimetableWanted | None:
    """The timetable a `timetable_wanted` gesture asks for, or None where it
    asks for none.

    `timetable` is text and not empty. `new` is left out or `true`, and any
    other value drops the gesture. Whether the name is one a timetable
    document takes is `tc49.lib.timetable`'s to say.
    """
    if not isinstance(payload, dict):
        return None
    fields = cast(dict[str, object], payload)
    name = fields.get("timetable")
    if not isinstance(name, str) or not name:
        return None
    if "new" in fields and fields["new"] is not True:
        return None
    return TimetableWanted(name, "new" in fields)


def wanted_record(payload: object) -> bool | None:
    """What a `tc49/schedule/timetable_record_wanted` gesture switches
    Record to, or None where it says neither (#1345)."""
    if not isinstance(payload, dict):
        return None
    record = cast(dict[str, object], payload).get("record")
    return record if isinstance(record, bool) else None


@dataclass(frozen=True)
class EntryWanted:
    """What a `tc49/schedule/entry_wanted` gesture asks for: the entry that
    reads `was` changed to `now`, or deleted where `now` is None (#1345,
    #1354)."""

    was: Entry
    now: Entry | None


def wanted_entry(payload: object) -> EntryWanted | None:
    """The change a `tc49/schedule/entry_wanted` gesture asks for, or None
    where it asks for none.

    `was` and `now` are each an entry as `tc49.lib.timetable.read_entry`
    reads one: the document's fields and no other, so without the `state`,
    `request` and `ended` the state row lists with an entry. `now` is `null`
    to delete. A gesture that leaves `now` out is dropped.
    """
    if not isinstance(payload, dict):
        return None
    fields = cast(dict[str, object], payload)
    if "now" not in fields:
        return None
    try:
        was = read_entry(fields.get("was"))
        now = None if fields["now"] is None else read_entry(fields["now"])
    except (ValueError, TypeError):
        return None
    return EntryWanted(was, now)


def wanted_rename(payload: object) -> str | None:
    """The name a `tc49/schedule/timetable_rename_wanted` gesture gives the
    loaded timetable, or None where it gives none: `to`, text and not empty
    (#1345, #1354). Whether it is a name a timetable document takes is
    `tc49.lib.timetable`'s to say."""
    if not isinstance(payload, dict):
        return None
    to = cast(dict[str, object], payload).get("to")
    return to if isinstance(to, str) and to else None


def wanted_repeat(payload: object) -> int | None:
    """The length in seconds a `tc49/schedule/timetable_repeat_wanted`
    gesture gives the loaded timetable's repeat, or None where it gives
    none: `repeat`, a length in the time form greater than 0 (#1368)."""
    if not isinstance(payload, dict):
        return None
    try:
        repeat = read_time(cast(dict[str, object], payload).get("repeat"), "repeat")
    except ValueError:
        return None
    return repeat or None


def wanted_start(payload: object) -> bool:
    """Whether a `tc49/schedule/timetable_start_wanted` payload is the
    gesture: a mapping. It has no fields, and one given any is read the
    same (#1353)."""
    return isinstance(payload, dict)


def wanted_stop(payload: object) -> bool:
    """Whether a `tc49/schedule/timetable_stop_wanted` payload is the
    gesture: a mapping. It has no fields, and one given any is read the
    same (#1673)."""
    return isinstance(payload, dict)


def rejected_for(payload: object) -> Reason | None:
    """Why a `tc49/dispatch/request_rejected` says the request was
    rejected, or None where it names none of the dispatcher's reasons
    (`tc49.lib.rejection.Reason`)."""
    if not isinstance(payload, dict):
        return None
    why = cast(dict[str, object], payload).get("reason")
    if not isinstance(why, str) or why not in set(Reason):
        return None
    return Reason(why)


def readable_id(payload: object) -> str | None:
    """The id an answer would be addressed to, or None where there is none.

    Every rejection is addressed by id and broadcast, so a frame carrying no
    readable one is answered to nobody; it is dropped instead, and the trace
    line it already has is what keeps a client bug diagnosable (ADR-0034).
    """
    if not isinstance(payload, dict):
        return None
    rid = cast(dict[str, object], payload).get("id")
    return rid if isinstance(rid, str) and rid else None


@dataclass(frozen=True)
class Grant:
    """The move a grant authorises: which train, over which transit, into
    which block.

    The three fields every consumer of `tc49/dispatch/move_granted` acts on.
    The id correlates and the aspect says how far ahead is locked, and each
    is read beside this one by whoever wants it — `readable_id` and
    `granted_aspect`.
    """

    train: str
    transit: str
    into: str


def grant(payload: object) -> Grant | None:
    """The granted move the payload names, or None where it names none.

    The transit is the qualified `<connection>.<transit>` the inventory
    states, and is left whole: splitting it is the dispatcher's, and reading the
    end it crosses is `lib.layout`'s. Both need the layout or the connection
    to say anything, and neither is a question about the payload.
    """
    if not isinstance(payload, dict):
        return None
    fields = cast(dict[str, object], payload)
    train, transit, into = (fields.get(key) for key in ("train", "transit", "into"))
    if not all(isinstance(field, str) for field in (train, transit, into)):
        return None
    return Grant(cast(str, train), cast(str, transit), cast(str, into))


def granted_aspect(payload: object) -> str | None:
    """The aspect a grant shows, or None where it shows none.

    Beside `grant` rather than a field on it, as `readable_id` is: the
    scheduler reads the same frame for which way the train ends up facing and
    has no use for the aspect, so an aspect on `Grant` would cost it a facing
    it could have kept over a field it never looks at. The trace invariants
    read both.

    Whether the name is an aspect this build knows what to do with is the
    reader's question and not this one. `stop` reads perfectly well here and
    is no permission to move, and a name is the whole of what there is to
    read in a payload.
    """
    if not isinstance(payload, dict):
        return None
    aspect = cast(dict[str, object], payload).get("aspect")
    return aspect if isinstance(aspect, str) else None


@dataclass(frozen=True)
class Chosen:
    """The request a launch fixed a route for, and the route it fixed:
    the alternating sequence of block and transit names, a single block for
    the degenerate already-there case."""

    id: str
    route: tuple[str, ...]


def chosen(payload: object) -> Chosen | None:
    """The route choice the payload names, or None where it names none.

    The route is read as a sequence of names and not as a path: that the
    entries alternate, that each names something, and that the something is
    reachable are the layout's questions and the chooser's, and a reader that
    asked them would be re-deriving the route rather than reading it. How
    much of one a consumer needs is its own — the scheduler wants the first
    block and the transit off it, and stops there.

    `k_tried` is left behind with them: it is the sweep's own record, on the
    trace for the benchmark to count and read by nothing.
    """
    rid = readable_id(payload)
    if rid is None:
        return None
    route = cast(dict[str, object], payload).get("route")
    if not isinstance(route, list):
        return None
    legs = cast(list[object], route)
    if not all(isinstance(leg, str) for leg in legs):
        return None
    return Chosen(rid, tuple(cast(list[str], legs)))


def moving(payload: object) -> bool:
    """Whether a retained `tc49/dispatch/state/moving` value states that a
    train is moving: true while any train is **crossing** (GLOSSARY.md,
    **Moving**).

    A boolean rather than a value, as `link_up` is, because what reads it asks
    one question: whether `layout` may end a drain by switching the supply off
    (ADR-0078). It falls the other way from `link_up` and for the same reason
    of safety: a row that cannot be read — no object, no `moving`, or one that
    is not a boolean — reads as `true`, because cutting the supply under a
    train strands it (ADR-0062), and a drain left running a moment longer
    strands nothing.
    """
    if not isinstance(payload, dict):
        return True
    stated = cast(dict[str, object], payload).get("moving")
    return stated if isinstance(stated, bool) else True


def supply(payload: object) -> str:
    """What the hardware states about the supply on ``device/track``, for a
    payload that can be read as one; `off` for a payload that cannot.

    `power`'s opposite number on the observed half, and it fails the same way
    for the same reason: a supply that cannot be read is not one a train may
    move over, so there is no `None` here either.

    Its closed set is the two of ``SUPPLY`` and not the three `power` reads.
    A drain leaves the rails live, so a publisher reports `on` through one
    (ADR-0063); a frame that says otherwise says something no hardware can
    observe, and this refuses it as it refuses any other value outside the
    set. Whether the railroad is draining is `state/power`'s to carry and
    never this row's.
    """
    if not isinstance(payload, dict):
        return OFF
    stated = cast(dict[str, object], payload).get("power")
    if not isinstance(stated, str) or stated not in SUPPLY:
        return OFF
    return stated


def power(payload: object) -> str:
    """The value the layout states about its supply, for a payload that can be
    read as one; `off` for a payload that cannot.

    It fails in the opposite direction from every other reader here, and that
    is the point. A gesture that cannot be read is dropped, and dropping a
    press means doing nothing; dropping a *power* value would mean **not
    holding**, leaving the dispatcher committing over track whose state could
    not be read. So an unreadable payload is one of the "anything but `on`"
    cases the contract already has (DISPATCH.md) rather than an exception,
    and there is no `None` for a caller to have to think about.

    Which not-`on` value it is, is not a behavioural choice: the dispatcher
    routes only on `on` (ADR-0078), and the others differ only for the person
    recovering — who has an unreadable payload to recover from, not a drain
    or an emergency stop. `draining` is read as itself, the supply still on
    while the moving trains stop; the retired `stopped` is a word this reads
    as it reads any other outside the set, as `off`.

    This is `tc49/layout/state/power` alone. The observed row that folds into
    it is `supply`'s, and reads two values where this reads three.
    """
    if not isinstance(payload, dict):
        return OFF
    stated = cast(dict[str, object], payload).get("power")
    if not isinstance(stated, str) or stated not in POWERS:
        return OFF
    return stated


def commanded_power(payload: object) -> str | None:
    """The supply `layout` asks a translator for on ``wanted/track`` — `on`
    or `off` — or None where it asks for none.

    `power`'s opposite number on the command direction of the one axis
    (ADR-0051), and it fails the other way round. A *reading* that cannot be
    read must still hold the dispatcher, so `power` has no `None`; a **command**
    that cannot be read is dropped like every other gesture, because cutting
    the supply on a malformed frame would be `layout` writing `off` of its
    own accord, which it never does (#287). A gesture carries no id, so there
    is nothing to address a refusal to either (ADR-0034).
    """
    if not isinstance(payload, dict):
        return None
    wanted = cast(dict[str, object], payload).get("power")
    if not isinstance(wanted, str) or wanted not in SUPPLY:
        return None
    return wanted


def wanted_power(payload: object) -> str | None:
    """The word a press on `tc49/layout/power_wanted` asks for — `on`,
    `draining` or `off` — or None where it asks for none (ADR-0078).

    The person's switch, and not the row `layout` writes for the hardware:
    that is `wanted/track`, which `commanded_power` reads. The two differ by
    `draining`, which a person asks for and no translator is told — the
    supply stays on through a drain. A press that cannot be read is dropped
    for `commanded_power`'s reason.
    """
    if not isinstance(payload, dict):
        return None
    wanted = cast(dict[str, object], payload).get("power")
    if not isinstance(wanted, str) or wanted not in (ON, DRAINING, OFF):
        return None
    return wanted


def driving(payload: object) -> str:
    """The driving mode the layout states, for a payload that can be read as
    one; `manual` for a payload that cannot.

    `manual` because it is where the railroad comes up (ADR-0079), and
    because it is the one of the two that sets nothing moving: a train no
    throttle holds stands at its signal. Reading `automatic` into a frame that
    could not be read would have `layout` drive trains nobody handed it.
    """
    if not isinstance(payload, dict):
        return MANUAL
    stated = cast(dict[str, object], payload).get("driving")
    if not isinstance(stated, str) or stated not in DRIVINGS:
        return MANUAL
    return stated


def wanted_driving(payload: object) -> str | None:
    """The driving mode a gesture asks for, or None where it asks for none.

    `driving`'s opposite number in the command direction, dropped where it
    cannot be read like every other gesture: `layout` changes the railroad's
    mode only on a word a page wrote. A gesture carries no id, so there is
    nothing to address a refusal to either (ADR-0034).
    """
    if not isinstance(payload, dict):
        return None
    wanted = cast(dict[str, object], payload).get("driving")
    if not isinstance(wanted, str) or wanted not in DRIVINGS:
        return None
    return wanted


@dataclass(frozen=True)
class ClockSet:
    """What a person sets the fast clock to (ADR-0090, decision 2): a time
    in whole seconds since midnight of day 0, a speed-up, or both. None leaves
    that part of the clock as it is."""

    time: int | None
    speed_up: float | None


def wanted_clock(payload: object) -> ClockSet | None:
    """The setting a `clock_wanted` gesture asks for, or None where it asks
    for none.

    At least one of the two fields, and each one given in range, or the
    gesture is dropped whole: a good time beside a bad speed-up is not half
    taken. `time` is an integer, 0 or more, and `speed_up` a finite
    number greater than 0. A bool is neither, though Python counts it an
    integer.
    """
    if not isinstance(payload, dict):
        return None
    fields = cast(dict[str, object], payload)
    if "time" not in fields and "speed_up" not in fields:
        return None
    time: int | None = None
    if "time" in fields:
        stated = fields["time"]
        if isinstance(stated, bool) or not isinstance(stated, int):
            return None
        if stated < 0:
            return None
        time = stated
    speed_up: float | None = None
    if "speed_up" in fields:
        stated = fields["speed_up"]
        if isinstance(stated, bool) or not isinstance(stated, (int, float)):
            return None
        if not math.isfinite(stated) or not stated > 0:
            return None
        speed_up = float(stated)
    return ClockSet(time, speed_up)


def said_clock(payload: object) -> tuple[int, float] | None:
    """The time and the speed-up a `tc49/layout/state/clock` row says, or
    None where it does not say both. Each is read as `wanted_clock` reads it.
    The scheduler moves the loaded timetable's time by it (#1345)."""
    said = wanted_clock(payload)
    if said is None or said.time is None or said.speed_up is None:
        return None
    return said.time, said.speed_up


@dataclass(frozen=True)
class SettingsWanted:
    """What a person sets from the Settings dialog (#1126, #1131): the
    railroad's point gap, in seconds, the installation's throttle silence, sensor silence (#1149) and arrival
    allowance (#1188), in seconds, and the railroad's `short_blocks`, whether
    a route may use a block shorter than the train (#1286), and
    `without_sensors`, whether the railroad runs without sensors (#1316),
    and the installation's confirm time and clear hold, in seconds
    (rails49/.github#88), and its scale (rails49/.github#90). None leaves
    that setting as it is."""

    point_gap: float | None = None
    throttle_silence: float | None = None
    sensor_silence: float | None = None
    arrival_allowance: float | None = None
    short_blocks: bool | None = None
    without_sensors: bool | None = None
    confirm_time: float | None = None
    clear_hold: float | None = None
    scale: str | None = None


_SETTINGS_FIELDS = frozenset(
    {
        "point_gap",
        "throttle_silence",
        "sensor_silence",
        "arrival_allowance",
        "short_blocks",
        "without_sensors",
        "confirm_time",
        "clear_hold",
        "scale",
    }
)


def wanted_settings(payload: object) -> SettingsWanted | None:
    """The settings a `settings_wanted` gesture asks for, or None where it
    asks for none.

    At least one of `point_gap`, `throttle_silence`,
    `sensor_silence`, `arrival_allowance`, `short_blocks`,
    `without_sensors`, `confirm_time`, `clear_hold` and `scale`, nothing
    else, and each given in range (`lib.settings`), `short_blocks` and
    `without_sensors` each `true` or `false`, `scale` one of the eight as a
    string, or the gesture is dropped whole: a good gap beside a bad silence is not half taken.
    """
    if not isinstance(payload, dict):
        return None
    fields = cast(dict[str, object], payload)
    if not fields or not set(fields) <= _SETTINGS_FIELDS:
        return None
    gap: float | None = None
    if "point_gap" in fields:
        gap = point_gap(fields["point_gap"])
        if gap is None:
            return None
    silence: float | None = None
    if "throttle_silence" in fields:
        silence = throttle_silence(fields["throttle_silence"])
        if silence is None:
            return None
    sensor: float | None = None
    if "sensor_silence" in fields:
        sensor = sensor_silence(fields["sensor_silence"])
        if sensor is None:
            return None
    allowance: float | None = None
    if "arrival_allowance" in fields:
        allowance = arrival_allowance(fields["arrival_allowance"])
        if allowance is None:
            return None
    short: bool | None = None
    if "short_blocks" in fields:
        short = short_blocks(fields["short_blocks"])
        if short is None:
            return None
    without: bool | None = None
    if "without_sensors" in fields:
        without = without_sensors(fields["without_sensors"])
        if without is None:
            return None
    confirm: float | None = None
    if "confirm_time" in fields:
        confirm = confirm_time(fields["confirm_time"])
        if confirm is None:
            return None
    hold: float | None = None
    if "clear_hold" in fields:
        hold = clear_hold(fields["clear_hold"])
        if hold is None:
            return None
    wanted_scale: str | None = None
    if "scale" in fields:
        wanted_scale = scale(fields["scale"])
        if wanted_scale is None:
            return None
    return SettingsWanted(
        gap,
        silence,
        sensor,
        allowance,
        short,
        without,
        confirm,
        hold,
        wanted_scale,
    )


def said_short_blocks(payload: object) -> bool | None:
    """The `short_blocks` `tc49/layout/state/settings` says, whether a route
    may use a block shorter than the train, or None where the row says none:
    the field missing or not a bool (#1286)."""
    return _said_on_or_off(payload, "short_blocks")


def said_without_sensors(payload: object) -> bool | None:
    """The `without_sensors` `tc49/layout/state/settings` says, whether the
    railroad runs without sensors, or None where the row says none: the
    field missing or not a bool (#1316)."""
    return _said_on_or_off(payload, "without_sensors")


def said_point_gap(payload: object) -> float | None:
    """The `point_gap` `tc49/layout/state/settings` says, in seconds, or None
    where the row says none: the field missing or not a `point_gap` (#1427)."""
    if not isinstance(payload, dict):
        return None
    return point_gap(cast(dict[str, object], payload).get("point_gap"))


def _said_on_or_off(payload: object, field: str) -> bool | None:
    """`field` of a `tc49/layout/state/settings` row as `on_or_off` reads it,
    or None where the row is no object."""
    if not isinstance(payload, dict):
        return None
    return on_or_off(cast(dict[str, object], payload).get(field))


@dataclass(frozen=True)
class Throttle:
    """The lever a person is holding: which train, and how fast.

    A **signed** speed in scale km/h, `0` being stop, and signed for the
    *train* rather than for a locomotive — positive is the way the train
    points (GLOSSARY.md, **Throttle**, rails49/.github#90). Which decoder that
    reaches, which way round it stands and what fraction of its maximum the
    speed is, is `layout`'s: no throttle holds a roster and none names an
    address (#199).
    """

    train: str
    speed: float
    throttle: str | None = None
    """The id of the throttle turning the lever, minted by its page, or None
    where the frame names none (ADR-0079). Whether `layout` acts on a frame
    naming none is its own question (#825), not this reader's."""
    at_once: bool = False
    """Whether the speed is written at once, without momentum, rather than
    reached under it; `False` where the frame says nothing (#1851)."""
    braking: bool = False
    """Whether the throttle's brake is held (GLOSSARY.md, **Brake**); `False`
    where the frame says nothing (#1913)."""
    shunting: bool = False
    """Whether the throttle asks for shunting (GLOSSARY.md, **Shunting**);
    `False` where the frame says nothing (#1914)."""


def wanted_throttle(payload: object) -> Throttle | None:
    """The throttle a gesture turns, or None where it turns none.

    The speed is not read beside the train the way a `move`'s is read beside
    its four names: a throttle *is* a speed, so a frame that states none turns
    nothing and there is nothing left to act on. The speed is signed scale
    km/h and no range is checked: `layout` runs a train asked for more than
    its top speed at its top speed (rails49/.github#90). `at_once`,
    `braking` and `shunting` may each be absent, and a value other than a
    boolean fails the read (#1851, #1913, #1914).
    """
    if not isinstance(payload, dict):
        return None
    fields = cast(dict[str, object], payload)
    train, speed = fields.get("train"), _fraction(fields, "speed")
    at_once, braking = _flag(fields, "at_once"), _flag(fields, "braking")
    shunting = _flag(fields, "shunting")
    if not isinstance(train, str) or speed is None:
        return None
    if at_once is None or braking is None or shunting is None:
        return None
    throttle = _throttle_id(fields.get("throttle"))
    return Throttle(train, speed, throttle, at_once, braking, shunting)


@dataclass(frozen=True)
class Take:
    """A throttle taking a train, or the train being released: `throttle` is
    the id of the throttle that is to hold it, or `None` to release it
    whoever holds it (ADR-0079).

    The `None` here is the gesture's own and is not the `None` `wanted_take`
    answers with, which says the payload could not be read at all — the pair
    `Placement` carries on its block.
    """

    train: str
    throttle: str | None


def wanted_take(payload: object) -> Take | None:
    """The take a gesture asks for, or None where it asks for none.

    A **missing** `throttle` fails the read and an explicit `null` succeeds,
    the rule `placement` keeps on its block: a release takes a train out
    of a person's hands, too much to read into a frame that lost a field on
    the way. An id is a non-empty string, so an empty one fails too. Whether
    the take is applied — no other throttle holds the train — is `layout`'s.
    """
    if not isinstance(payload, dict):
        return None
    fields = cast(dict[str, object], payload)
    train = fields.get("train")
    if not isinstance(train, str) or "throttle" not in fields:
        return None
    stated = fields["throttle"]
    throttle = _throttle_id(stated)
    if stated is not None and throttle is None:
        return None
    return Take(train, throttle)


@dataclass(frozen=True)
class Tuning:
    """A throttle tuning the train it holds: its acceleration and
    deceleration, in scale km/h per second, and its full-power speed, in
    scale km/h, until the train is released (#1566, #1577)."""

    train: str
    throttle: str
    acceleration: float
    deceleration: float
    full_power_speed: float


def wanted_momentum(payload: object) -> Tuning | None:
    """The values a gesture tunes, or None where it tunes none: a train, a
    throttle id, and each rate and the full-power speed a finite number above
    0 and at most `SPEED_MAX_KMH`. Whether the throttle holds the train is
    `layout`'s."""
    if not isinstance(payload, dict):
        return None
    fields = cast(dict[str, object], payload)
    train = fields.get("train")
    throttle = _throttle_id(fields.get("throttle"))
    up, down = speed(fields.get("acceleration")), speed(fields.get("deceleration"))
    full_power = speed(fields.get("full_power_speed"))
    if not isinstance(train, str) or throttle is None:
        return None
    if up is None or down is None or full_power is None:
        return None
    return Tuning(train, throttle, up, down, full_power)


@dataclass(frozen=True)
class Switch:
    """A throttle switching one of its train's functions: which train, the
    throttle holding it, the function by the name the catalogue gives it, and
    whether it is to be on (#849).

    A name and never a number: which car and which number a name reaches is
    `layout`'s, the composition it makes for a speed (`Train.functions`).
    """

    train: str
    throttle: str
    function: str
    on: bool


def wanted_function(payload: object) -> Switch | None:
    """The function a gesture switches, or None where it switches none.

    Every field is required. The throttle is the one holding the train, and
    unlike a take's there is no `null` to read: nobody releases a light. The
    name is a non-empty string and the bit a boolean — `"on"` and `1` are not
    one, as they are not on the `wanted/function` row it becomes
    (`desired_function`). Whether the throttle holds the train is `layout`'s.
    """
    if not isinstance(payload, dict):
        return None
    fields = cast(dict[str, object], payload)
    train, throttle = fields.get("train"), _throttle_id(fields.get("throttle"))
    function, on = fields.get("function"), fields.get("on")
    if not isinstance(train, str) or throttle is None:
        return None
    if not isinstance(function, str) or not function or not isinstance(on, bool):
        return None
    return Switch(train, throttle, function, on)


def alive_throttle(payload: object) -> str | None:
    """The throttle a `throttle_alive` names, or None where it names none.

    Dropped where it cannot be read, which costs the throttle nothing: it says
    it again a second later, well inside the 5 s after which `layout`
    releases its trains (ADR-0079).
    """
    if not isinstance(payload, dict):
        return None
    return _throttle_id(cast(dict[str, object], payload).get("throttle"))


def taken(payload: object) -> dict[str, str]:
    """Which throttle holds each train, as `tc49/layout/state/taken` states
    it: a train the map does not name, no throttle holds.

    Read an entry at a time, so an unreadable entry costs its own train and
    nobody else's, and a payload that cannot be read at all holds nothing —
    which is what `layout` starts with, and a take of a train somebody does
    hold is refused where it is answered, not here.
    """
    if not isinstance(payload, dict):
        return {}
    stated = cast(dict[str, object], payload).get("taken")
    if not isinstance(stated, dict):
        return {}
    return {
        train: throttle
        for train, throttle in _named(cast(dict[object, object], stated)).items()
        if throttle
    }


def _throttle_id(stated: object) -> str | None:
    """A throttle id: the random string a page mints when it opens, so any
    non-empty string, and nothing else."""
    return stated if isinstance(stated, str) and stated else None


def reported_sensor(payload: object) -> str | None:
    """The sensor a report names, `<block>.<end>`, or None for a report that
    names none it could be: such a report is about nothing, and is dropped.
    Whether the railroad has that block is not asked here (`layout`, ADR-0048).
    """
    if not isinstance(payload, dict):
        return None
    return _sensor(cast(dict[str, object], payload).get("addr"))


def settled_reading(payload: object) -> tuple[str, bool] | None:
    """The sensor a `state/settled/sensor` row names and whether it reads
    occupied, or None for a row that states neither: such a row is dropped, and
    the last value stands (#1168). `unknown` is no value of this row."""
    sensor = reported_sensor(payload)
    level = detected(payload)
    if sensor is None or level == UNKNOWN:
        return None
    return sensor, level == OCCUPIED


def _sensor(stated: object) -> str | None:
    if not isinstance(stated, str):
        return None
    block, _dot, end = stated.partition(".")
    return stated if block and end in ("A", "B") else None


def unknown_sensors(payload: object) -> frozenset[str] | None:
    """The sensors `state/unknown_sensors` lists, or None for a row that cannot
    be read, which is dropped and leaves the last value standing (BUS.md).

    All of it or none: one entry that names no sensor drops the row, because a
    list read in part would put a block back in use that nobody has heard from.
    `reason` and `reported` are a person's, and nothing here branches on them.
    Whether the railroad has the block is not asked here, as in `reported_sensor`.
    """
    return _all_or_none(
        payload, "sensors", lambda entry: _sensor(_field(entry, "sensor"))
    )


def overdue(payload: object) -> frozenset[str] | None:
    """The trains `state/overdue` lists, or None for a row that cannot be read,
    which is dropped and leaves the last value standing (BUS.md).

    All of it or none, as `unknown_sensors` is: one entry that names no train
    drops the row. `into` and `reason` are the page's, and are not read here.
    """
    return _all_or_none(payload, "trains", lambda entry: _name(_field(entry, "train")))


def set_transits(payload: object) -> frozenset[str] | None:
    """The transits `state/set` lists, or None for a row that cannot be read,
    which is dropped and leaves the last value standing (BUS.md).

    All of it or none, as `overdue` is: one entry that is not a non-empty
    string drops the row (#1425).
    """
    return _all_or_none(payload, "transits", _name)


def published_lengths(payload: object) -> dict[str, int] | None:
    """Each block's length in mm that `state/block_lengths` names, or None
    for a row that cannot be read, which is dropped and leaves the last value
    standing (BUS.md).

    All of it or none, as `unknown_sensors` is: one entry whose name is no
    non-empty string or whose length is no whole number above 0 drops the
    row. Whether the railroad has the block is not asked here (#1899).
    """
    if not isinstance(payload, dict):
        return None
    lengths = cast(dict[str, object], payload).get("lengths")
    if not isinstance(lengths, dict):
        return None
    read: dict[str, int] = {}
    for block, length in cast(dict[object, object], lengths).items():
        if (
            _name(block) is None
            or not isinstance(length, int)
            or isinstance(length, bool)
            or length <= 0
        ):
            return None
        read[cast(str, block)] = length
    return read


def _all_or_none(
    payload: object, key: str, read: Callable[[object], str | None]
) -> frozenset[str] | None:
    """What `read` makes of each entry of the list under `key`, or None
    where the payload is no object, `key` is no list, or `read` makes None
    of any entry."""
    if not isinstance(payload, dict):
        return None
    entries = cast(dict[str, object], payload).get(key)
    if not isinstance(entries, list):
        return None
    listed: set[str] = set()
    for entry in cast(list[object], entries):
        name = read(entry)
        if name is None:
            return None
        listed.add(name)
    return frozenset(listed)


def _field(entry: object, name: str) -> object:
    """`name` of an entry that is an object, or None where it is not one."""
    if not isinstance(entry, dict):
        return None
    return cast(dict[str, object], entry).get(name)


def _name(stated: object) -> str | None:
    """A non-empty string, or None."""
    return stated if isinstance(stated, str) and stated else None


def detected(payload: object) -> str:
    """What one detector says it sees at the block end its report names:
    `occupied`, `clear` or `unknown`, and `unknown` for a report that cannot
    be read.

    The third reader here that answers a value rather than `None`, and it
    falls the way its own axis does. `power` falls to `off` and `link_up` to
    not-up because a supply or a link that cannot be read is not one a train
    may move on (#181). An occupancy row has a word of its own for exactly
    this — `unknown` is **no information** about that end, a value and not an
    absence (BUS.md, *what the hardware reports back*) — and a frame that
    cannot be read carries no information about that end either. So the read
    that fails says the thing the contract already has a word for, and what a
    consumer does with `unknown` is the one behaviour rather than two: it
    neither calls the end clear nor invents an edge, and the level it last
    held stands (#288).

    The `reason` beside it is free text for a person and is not read: a
    consumer branches on the level alone, and the frame carrying the reason is
    on the trace by virtue of having been published (ADR-0034).
    """
    if not isinstance(payload, dict):
        return UNKNOWN
    seen = cast(dict[str, object], payload).get("occupancy")
    if not isinstance(seen, str) or seen not in (OCCUPIED, CLEAR, UNKNOWN):
        return UNKNOWN
    return seen


def reported_reason(payload: object) -> str | None:
    """Why the hardware reports what it does, or None where it gives no
    reason — free text and optional, on the two observed rows that carry one:
    a detector's `unknown`, and the supply, where it says why the participant
    reporting it cannot reach it (`{power: off, reason: "…"}`, ADR-0059) or
    names a district the hardware cut itself (`{power: on, reason: "district B
    tripped"}`, #601).

    Read so that a person sees it, which is the whole of what it is for:
    nothing branches on it, and a reason that is not a string is no reason.
    """
    if not isinstance(payload, dict):
        return None
    why = cast(dict[str, object], payload).get("reason")
    return why if isinstance(why, str) else None


@dataclass(frozen=True)
class Placement:
    """The train a placement gesture names and where it says the train is:
    the block it stands in, or `None` for **off the layout**.

    One gesture in two directions, so nowhere is one of the places a train
    can be said to be (ADR-0039). No facing either way: the gesture says
    where, and `reversal_wanted` is the correction where the train lands the
    wrong way round (ADR-0019).

    The `None` here is the gesture's own, and is not the `None` `placement`
    answers with a line below: that one says the payload could not be read at
    all.
    """

    train: str
    block: str | None


def placement(payload: object) -> Placement | None:
    """The placement the payload names, or None where it names none.

    Two topics, one shape: the gesture on `tc49/dispatch/placement_wanted`,
    and `tc49/dispatch/train_placed`, the fact the dispatcher publishes once
    it has accepted one. The fact never carries a null block — a train taken
    off the layout is `train_removed`, which names the train alone — so a
    consumer of the fact reads a null the same way it reads a payload it
    could not read at all, and drops it.

    Whether the block exists, is free and fits the train is not read here:
    that is knowledge only the dispatcher holds, and it drops what it cannot
    accept. This says only that a train and a place were named.

    A **missing** `block` fails the read and an explicit `null` succeeds, so
    the key's presence is load-bearing. A gesture is read and never trusted,
    and a frame that lost a field on the way is indistinguishable from one
    that never carried it — taking a train off the layout is too much to read
    into an absence, where a `null` a page wrote is a positive statement that
    the train is nowhere. That is not a sentinel in the ADR's sense: the
    dispatcher's own record of off-the-layout is absence from `block_of`, and
    this is a gesture naming a destination, which has to have one.
    """
    if not isinstance(payload, dict):
        return None
    fields = cast(dict[str, object], payload)
    if "block" not in fields:
        return None
    train, block = fields.get("train"), fields.get("block")
    if not isinstance(train, str) or not (block is None or isinstance(block, str)):
        return None
    return Placement(train, block)


@dataclass(frozen=True)
class Command:
    """What a `move` command states: which train, over which connection's
    which transit, into which block, and `last`, whether that block is the
    last of the route of the train's request, so that the request ends with
    this move (#1681). It states no speed: `layout` works out every speed
    itself (#1659, #1664)."""

    train: str
    connection: str
    transit: str
    into: str
    last: bool

    @property
    def transit_id(self) -> str:
        """The transit qualified, `<connection>.<transit>`: the form the layout
        and the dispatcher name a transit by."""
        return f"{self.connection}.{self.transit}"


def command(payload: object) -> Command | None:
    """The move the payload commands, or None where it commands none.

    The transit is bare and the connection stands beside it, which is the
    shape the command has and the grant has not: the dispatcher splits the
    qualified transit, and a binding that has to ask the layout puts the two
    halves back together (`Command.transit_id`, asked of
    `lib.layout.transit_ends`). Whether they name anything
    on this railroad is that layout question and not this one — a name is all
    there is to read in a payload.

    A payload whose `last` is not a boolean commands none, as one with no
    `into` commands none (#1681).
    """
    if not isinstance(payload, dict):
        return None
    fields = cast(dict[str, object], payload)
    named = [fields.get(key) for key in ("train", "connection", "transit", "into")]
    last = fields.get("last")
    if not all(isinstance(name, str) for name in named) or not isinstance(last, bool):
        return None
    train, connection, transit, into = cast(list[str], named)
    return Command(train, connection, transit, into, last)


@dataclass(frozen=True)
class Withdrawal:
    """The move a `withdraw_wanted` asks `layout` to take back, and the one a
    `move_withdrawn` says it took back: a train, the transit it was to
    cross, qualified as a grant names it (#1068), and the block it was to
    enter, which tells a move still to come from one already carried out over
    the same transit (#1080)."""

    train: str
    transit: str
    into: str


def withdrawal(payload: object) -> Withdrawal | None:
    """The move the payload names, or None where it names none. One shape on
    two topics, the request and its answer."""
    if not isinstance(payload, dict):
        return None
    fields = cast(dict[str, object], payload)
    named = [fields.get(key) for key in ("train", "transit", "into")]
    if not all(isinstance(name, str) for name in named):
        return None
    train, transit, into = cast(list[str], named)
    return Withdrawal(train, transit, into)


@dataclass(frozen=True)
class TimedPass:
    """A pass `layout` timed (`tc49/layout/pass_timed`, rails49/.github#90):
    `train` ran through `block` at one steady speed, in at `entry`,
    `<block>.<A|B>`. `seconds` is the time from the entry sensor's first
    `occupied` report to the far sensor's first, `length` the block's length
    in mm, `cars` how many cars the train has, and `fraction` the speed last
    written to its one locomotive, at `addr`, signed as written."""

    train: str
    block: str
    entry: str
    seconds: float
    length: int
    cars: int
    addr: str
    fraction: float


def timed_pass(payload: object) -> TimedPass | None:
    """The pass the payload states, or None where it states none.

    `train`, `block` and `addr` are non-empty strings, and `entry` is an end
    of `block`. `seconds` is a finite number above 0, `length` a whole number
    above 0, `cars` a whole number from 1, and `fraction` a finite number
    from −1 to 1 and not 0. A bool is never a number, and a whole number
    written `2.0` is not one."""
    if not isinstance(payload, dict):
        return None
    fields = cast(dict[str, object], payload)
    train, block, addr = (_name(fields.get(key)) for key in ("train", "block", "addr"))
    if train is None or block is None or addr is None:
        return None
    entry = fields.get("entry")
    if entry not in (f"{block}.A", f"{block}.B"):
        return None
    seconds = _fraction(fields, "seconds")
    fraction = _fraction(fields, "fraction")
    if seconds is None or not math.isfinite(seconds) or not seconds > 0:
        return None
    if fraction is None or not -1 <= fraction <= 1 or fraction == 0:
        return None
    length, cars = fields.get("length"), fields.get("cars")
    if isinstance(length, bool) or not isinstance(length, int) or length < 1:
        return None
    if isinstance(cars, bool) or not isinstance(cars, int) or cars < 1:
        return None
    return TimedPass(
        train, block, cast(str, entry), seconds, length, cars, addr, fraction
    )


@dataclass(frozen=True)
class Alignment:
    """The route an `align` sets: the connection and the transit it names,
    and the points that transit's way needs thrown (ADR-0031).

    The transit is bare and the connection stands beside it, the shape
    `Command` has, because the two commands name a transit the same way.
    The points are `lib.layout.Point`, the pair the layout document already
    carries — an address, the position a way wants the point wearing in, and
    whether its address is reported (ADR-0097) — since what rides on `align`
    is exactly what was read off the layout.

    Both names are None for a throw by hand: the frame names no transit and
    carries the points a person asked for, which the dispatcher let through
    (ADR-0068). One None without the other is never read.
    """

    connection: str | None
    transit: str | None
    points: tuple[Point, ...]

    @property
    def transit_id(self) -> str | None:
        """The transit qualified, `<connection>.<transit>`, or None for a throw
        by hand, which names none."""
        if self.connection is None or self.transit is None:
            return None
        return f"{self.connection}.{self.transit}"


def alignment(payload: object) -> Alignment | None:
    """The alignment the payload commands, or None where it commands none.

    The other command, read at the same door as `command` and for the same
    reason (#287): the layout interface acts on it, the topic names the
    interface rather than whoever published this frame, and a binding that
    raised on one would be taken down by that publisher. The simulator reads
    it too, to list the transit it names as set (#1425).

    A pair that cannot be read fails the **whole** frame, where a retained
    map is read an entry at a time (`_named`). An alignment is one route:
    throwing the points that read and dropping the ones that did not would
    set a way half over, and a `move` would then be let onto it.

    Whether the connection and the transit name anything on this railroad is
    the layout's question, and whether a position is one a point can be in is
    the hardware's — a name is the whole of what there is to read in a
    payload. `points` is always present, `[]` where the way needs nothing
    thrown: the document is quiet and the wire explicit, so an absent list is
    a frame that lost a field rather than a way with no points on it.
    `reported` is on every point for the same reason, `true` or `false`:
    `layout` holds no table of points to look it up in (ADR-0097).

    `connection` and `transit` are both strings, or both `null` for a throw
    by hand (ADR-0068). A frame with only one of them `null` is half a route
    and not a throw either, so it reads as None like any other.
    """
    if not isinstance(payload, dict):
        return None
    fields = cast(dict[str, object], payload)
    connection, transit, stated = (
        fields.get(key) for key in ("connection", "transit", "points")
    )
    named = isinstance(connection, str) and isinstance(transit, str)
    if not named and (connection is not None or transit is not None):
        return None
    if not isinstance(stated, list):
        return None
    points: list[Point] = []
    for entry in cast(list[object], stated):
        if not isinstance(entry, dict):
            return None
        pair = cast(dict[str, object], entry)
        addr, position = pair.get("addr"), pair.get("position")
        reported = pair.get("reported")
        if not isinstance(addr, str) or not isinstance(position, str):
            return None
        if not isinstance(reported, bool):
            return None
        points.append(Point(addr, position, reported))
    return Alignment(
        cast(str | None, connection), cast(str | None, transit), tuple(points)
    )


def wanted_point(payload: object) -> Point | None:
    """The point a `tc49/dispatch/point_wanted` asks for, or None where it
    asks for none.

    A person's page writes it, so it is read here for this module's first
    reason (ADR-0068). The address must be a non-empty string and the
    position one of the two a point can be in: the gesture is a person's, and
    a word a way never wants is dropped here rather than handed on to a
    point. Whether any point on the railroad wears the address is the
    dispatcher's question, against the layout — a name is all there is to
    read in a payload.
    """
    if not isinstance(payload, dict):
        return None
    fields = cast(dict[str, object], payload)
    addr, position = fields.get("addr"), fields.get("position")
    if not isinstance(addr, str) or not addr:
        return None
    if position not in (CLOSED, THROWN):
        return None
    return Point(addr, cast(str, position))


@dataclass(frozen=True)
class Reorder:
    """A request moved in the list the dispatcher serves: `before` is the id
    of the request it goes in front of, or `None` for the end of the list
    (ADR-0080).

    The `None` here is the gesture's own and is not the `None`
    `wanted_reorder` answers with, which says the payload could not be read
    at all — the pair `Take` carries on its throttle.
    """

    id: str
    before: str | None


def wanted_reorder(payload: object) -> Reorder | None:
    """The move a `tc49/dispatch/reorder_wanted` asks for, or None where it
    asks for none.

    Both ids are non-empty strings, `before` may be an explicit `null`, and a
    **missing** `before` fails the read, the rule `wanted_take` keeps on its
    `throttle`. Whether either request is known, or has started, and whether
    the move would put a train's chained request before the one it follows,
    is the dispatcher's question, against the list.
    """
    rid = readable_id(payload)
    if rid is None:
        return None
    fields = cast(dict[str, object], payload)
    if "before" not in fields:
        return None
    before = fields["before"]
    if before is None:
        return Reorder(rid, None)
    if not isinstance(before, str) or not before:
        return None
    return Reorder(rid, before)


def shown_aspects(payload: object) -> dict[str, str] | None:
    """The aspects a `tc49/dispatch/state/aspects` value shows, block end to
    the aspect standing at it, or None where it shows none.

    Read an entry at a time, as `kept_facing` is and for the same reason: the
    value is the whole picture of the railroad's signals, so an entry that
    cannot be read costs that end its aspect and no other. The name is read
    as a name, and whether it is one of ``Aspect`` is left to the reader —
    what a signal makes of it is a translator's.

    Whether an end named here is one this railroad has, and whether a signal
    stands at it, is the layout's question (`Layout.signal_at`).
    """
    if not isinstance(payload, dict):
        return None
    shown = cast(dict[str, object], payload).get("aspects")
    if not isinstance(shown, dict):
        return None
    return _named(cast(dict[object, object], shown))


def link_up(payload: object) -> bool:
    """Whether a participant states that it can reach the hardware it drives.

    A boolean rather than a value, because the fold it feeds asks one
    question: the railroad has power only while every link that has ever been
    seen is up (#287). So anything that is not the word `up` — `down`, a word
    from outside the pair, a payload that is no object at all — reads as not
    up, which is `power`'s direction on the row beside it and for `power`'s
    reason (#181): a link a consumer cannot read is not a link it may call
    good. The id the row is keyed by is not read here: it is the topic's, and
    what the fold does with it is `layout`'s (ADR-0059).
    """
    if not isinstance(payload, dict):
        return False
    return cast(dict[str, object], payload).get("link") == Link.UP


def desired_speed(payload: object) -> float | None:
    """The speed a `wanted/traction` value asks a locomotive for, or None
    where it asks for none — a fraction of that locomotive's maximum, signed
    for direction along the track (GLOSSARY.md, **Traction**).

    The first of the **desired** half of the device vocabulary read here, and
    read for the reason a command is: a translator answers nothing, so a
    frame it cannot read is dropped and a translator that raised on one would
    be taken down by whatever published it (#289). `layout` is the single
    writer of every one of these rows and rule 4 exempts no payload for that
    — a retained value can be hand-edited, which is why the scheduler reads
    its own facing back.

    A **boolean is not a speed**, refused ahead of the numeric read the way a
    stamp refuses one: JSON `true` is an `int` in Python and would otherwise
    be taken for full speed forward. What a fraction past the range is worth
    is the translator's and not read here: the contract states −1.0 … 1.0 and
    there is nothing above a locomotive's maximum to ask for.
    """
    return _fraction(payload, "speed")


def _flag(fields: dict[str, object], field: str) -> bool | None:
    """One optional boolean field of a payload, `False` where it is absent,
    or None where it holds anything else."""
    stated = fields.get(field, False)
    return stated if isinstance(stated, bool) else None


def _fraction(payload: object, field: str) -> float | None:
    """One named number field of a payload, or None where the payload states
    no such thing.

    Shared by the two speeds — the one a `wanted/traction` value asks a
    locomotive for and the one a `move` asks of a train — because they fail
    the same way and differ only in whose speed they are. A **boolean is not
    a number**, refused ahead of the numeric read the way a stamp refuses
    one: JSON `true` is an `int` in Python and would otherwise be taken for
    full speed.
    """
    if not isinstance(payload, dict):
        return None
    stated = cast(dict[str, object], payload).get(field)
    if isinstance(stated, bool) or not isinstance(stated, (int, float)):
        return None
    return float(stated)


def desired_position(payload: object) -> str | None:
    """The position a `wanted/point` value asks a point for, or None where it
    asks for none. Whether the name is one the hardware has a packet for is
    the translator's, as an aspect's is."""
    return _stated(payload, "position")


def observed_position(payload: object) -> str | None:
    """The position a `device/point` value says a point lies in, or None
    where it says none this can read.

    `layout` waits on it for a reported point and stops a train on it
    (ADR-0097), so only the two positions a point can be in are read: a word
    a way never asks for is no report, rather than a report of "another
    position" that would stop a train on a translator's typo."""
    position = _stated(payload, "position")
    return position if position in (CLOSED, THROWN) else None


def desired_aspect(payload: object) -> str | None:
    """The aspect a `wanted/signal` value asks a signal for, or None where it
    asks for none. The name is read as a name here and what a head makes of
    it is the translator's, which is the same reading `shown_aspects` makes
    one end at a time."""
    return _stated(payload, "aspect")


def desired_function(payload: object) -> bool | None:
    """Whether a `wanted/function` value asks a function on, or None where it
    asks for nothing this can read.

    A **boolean**, and the one desired row that carries no name at all: a
    function is one bit on the wire wherever it was checked, so the row
    carries the bit itself and not a word out of a catalogue (ADR-0063). The
    strings `off` and `on` are no value — a payload stating one states
    nothing this reads, and is refused here rather than at a translator,
    which is where the value domain of a desired row is read for every
    translator at once.
    """
    if not isinstance(payload, dict):
        return None
    stated = cast(dict[str, object], payload).get("value")
    return stated if isinstance(stated, bool) else None


def _stated(payload: object, field: str) -> str | None:
    """One named string field of a device row, or None where the payload
    states no such thing. The two desired rows that carry a name rather than
    a number or a bit share it: each fails the same way, and the difference
    between them is which name they carry and who decides what it means."""
    if not isinstance(payload, dict):
        return None
    stated = cast(dict[str, object], payload).get(field)
    return stated if isinstance(stated, str) else None


def kept_facing(payload: object) -> dict[str, str] | None:
    """The facing a retained `tc49/schedule/state/facing` value states, train
    to the run it would make across its block, or None where it states none.

    The map is read one train at a time: a session's whole facing is in this
    one value, so an entry that cannot be read loses that train and no other,
    where a `None` here says there was no map to take an entry from. Whether
    a value that *is* a string spells a facing this build knows is
    `lib.layout`'s question — the `<block>.<A-to-B|B-to-A>` form is parsed
    there and nowhere else — and the scheduler asks it of what this answers.

    A train has a facing only where the row's `leading` map names it too,
    with `head` or `rear`. A row with no `leading` map gives no train a
    facing (#1510).
    """
    both = _facing_and_leading(payload)
    return None if both is None else both[0]


def kept_leading(payload: object) -> dict[str, str] | None:
    """The leading end a retained `tc49/schedule/state/facing` value states,
    train to `head` or `rear`, for each train `kept_facing` gives a facing,
    and None where `kept_facing` gives None (#1510)."""
    both = _facing_and_leading(payload)
    return None if both is None else both[1]


def _facing_and_leading(
    payload: object,
) -> tuple[dict[str, str], dict[str, str]] | None:
    """The two maps of a facing row, each keeping only the trains both name
    and whose leading end is one of ``LEADING_ENDS``."""
    if not isinstance(payload, dict):
        return None
    fields = cast(dict[str, object], payload)
    held = fields.get("facing")
    if not isinstance(held, dict):
        return None
    facing = _named(cast(dict[object, object], held))
    stated = fields.get("leading")
    named = (
        _named(cast(dict[object, object], stated)) if isinstance(stated, dict) else {}
    )
    leading = {
        train: end
        for train, end in named.items()
        if end in LEADING_ENDS and train in facing
    }
    return {train: run for train, run in facing.items() if train in leading}, leading


def loaded_timetable(payload: object) -> str | None:
    """The name of the timetable a retained `tc49/schedule/state/timetable`
    value says is loaded, or None where it says none is or names none.

    The scheduler reads the name first, to ask the store for that document.
    The rest of the row is read against the document by
    `tc49.scheduler.release.restarted` (#1345).
    """
    if not isinstance(payload, dict):
        return None
    name = cast(dict[str, object], payload).get("timetable")
    return name if isinstance(name, str) and name else None


def awaited_turns(payload: object) -> frozenset[str]:
    """The trains a `tc49/schedule/state/timetable` value lists a turn-round
    entry for that the scheduler has not applied yet: the row's `phase` is
    `running`, and the entry has `turn: true` and a `state` of `later` or
    `held` (#1345).

    Empty where the row says no timetable is loaded, reads another phase or
    cannot be read. An entry that cannot be read is passed over.
    """
    if not isinstance(payload, dict):
        return frozenset()
    fields = cast(dict[str, object], payload)
    entries = fields.get("entries")
    if fields.get("phase") != "running" or not isinstance(entries, list):
        return frozenset()
    trains: set[str] = set()
    for entry in cast(list[object], entries):
        if not isinstance(entry, dict):
            continue
        listed = cast(dict[str, object], entry)
        train = listed.get("train")
        if (
            isinstance(train, str)
            and listed.get("turn") is True
            and listed.get("state") in ("later", "held")
        ):
            trains.add(train)
    return frozenset(trains)


def recorded_starts(payload: object) -> dict[str, str]:
    """The facing a `tc49/schedule/state/timetable` value records for each
    train at its start block, train to `<at>.<facing>` (#1512). It is read
    off `stop.trains` where the row has `stop`, and off the row's `trains`
    otherwise (#1672). A train `stop.trains` does not name has none.

    Empty where the row says no timetable is loaded or cannot be read, and
    where its `stop` is no map or its `stop.trains` is no map. An entry that
    cannot be read is passed over.
    """
    if loaded_timetable(payload) is None:
        return {}
    fields = cast(dict[str, object], payload)
    if "stop" in fields:
        stop = fields["stop"]
        trains = (
            cast(dict[str, object], stop).get("trains")
            if isinstance(stop, dict)
            else None
        )
    else:
        trains = fields.get("trains")
    if not isinstance(trains, dict):
        return {}
    starts: dict[str, str] = {}
    for train, entry in cast(dict[object, object], trains).items():
        if not isinstance(train, str) or not isinstance(entry, dict):
            continue
        recorded = cast(dict[str, object], entry)
        at, facing = recorded.get("at"), recorded.get("facing")
        if isinstance(at, str) and isinstance(facing, str):
            starts[train] = f"{at}.{facing}"
    return starts


def positioning_requests(payload: object) -> frozenset[str]:
    """The ids of the requests to start blocks a
    `tc49/schedule/state/timetable` value lists in `positioning` (#1672).

    Empty where the row says no timetable is loaded or cannot be read. An id
    that is no text is passed over.
    """
    if loaded_timetable(payload) is None:
        return frozenset()
    listed = cast(dict[str, object], payload).get("positioning")
    if not isinstance(listed, list):
        return frozenset()
    return frozenset(one for one in cast(list[object], listed) if isinstance(one, str))


@dataclass(frozen=True)
class KeptAllocation:
    """The two maps a retained `tc49/dispatch/state/allocation` value states
    that a restart takes: where each train stood, and which transit was
    taking it out of the block it stands in.

    `occupied` is read here too: what each train occupies, tail to head, an
    entry at a time, none where the value has no such map (#1171).

    `locks` and `requests` are not here, and their absence is the adoption
    policy's rather than the reading's: a restart rebuilds the lock table one
    block per train and comes up with an empty queue (ADR-0033, #123), so
    nothing reads those two and a reader that asked their shape would refuse
    an allocation over a part nobody adopts.
    """

    trains: dict[str, str]  # train -> the block it is standing in
    crossing: dict[str, str]  # train -> the transit taking it out of there
    # train -> what it occupies, tail to head
    occupied: dict[str, tuple[str, ...]] = field(
        default_factory=dict[str, tuple[str, ...]]
    )


def kept_allocation(payload: object) -> KeptAllocation | None:
    """The allocation a restart takes from a retained allocation value, or
    None where that value states none.

    The dispatcher's own last value, and the second payload here whose reader
    is also its writer (#278): a bus binding that outlived the app hands it
    back at construction, where it can have been hand-edited, and rule 4
    exempts no payload for having once been the reader's own. Subscripting
    one gives not a dropped frame but an app that does not start at all, and the moment that value exists for is the
    recovery after a restart or a power cut — exactly when it is most likely
    to be damaged.

    The three maps have to be maps, and a value stating any of them otherwise
    states no allocation: they are one statement about where the railroad
    stood, and a value carrying part of it was written by something other
    than the contract. Within each, entries are read one train at a time as
    `kept_facing` reads them, so a value naming one train badly loses that
    train and keeps the rest. Whether a block or a transit named here is on
    this railroad is the layout's question and the dispatcher's, as it is for
    `placement`.
    """
    if not isinstance(payload, dict):
        return None
    fields = cast(dict[str, object], payload)
    trains, crossing = fields.get("trains"), fields.get("crossing")
    occupied = fields.get("occupied")
    if not all(isinstance(each, dict) for each in (trains, crossing, occupied)):
        return None
    return KeptAllocation(
        _named(cast(dict[object, object], trains)),
        _named(cast(dict[object, object], crossing)),
        _occupying(cast(dict[object, object], occupied)),
    )


def listed_requests(payload: object) -> dict[str, str] | None:
    """The requests a `tc49/dispatch/state/allocation` value lists, each id
    to its train, in the list's order, or None where the value has no
    `requests` list.

    The scheduler reads it once after a restart, to learn which requests
    ended while it was down (#1352). An entry is read by its `id` and
    `train` alone, and one that states either unreadably is left out.
    """
    if not isinstance(payload, dict):
        return None
    requests = cast(dict[str, object], payload).get("requests")
    if not isinstance(requests, list):
        return None
    listed: dict[str, str] = {}
    for one in cast(list[object], requests):
        request, train = readable_id(one), named_train(one)
        if request is not None and train is not None:
            listed[request] = train
    return listed


def _occupying(stated: dict[object, object]) -> dict[str, tuple[str, ...]]:
    """What each train occupies, per train and per entry: an entry that is no
    string costs itself, and a train whose value is no list costs that train."""
    return {
        train: tuple(
            entry for entry in cast(list[object], listed) if isinstance(entry, str)
        )
        for train, listed in stated.items()
        if isinstance(train, str) and isinstance(listed, list)
    }


def _named(stated: dict[object, object]) -> dict[str, str]:
    """The entries of a map that names a string against a string, in the
    order they were stated. What the two retained readers have in common: a
    map that is one session's whole record of something is read an entry at a
    time, so the unreadable ones cost their own subject and nobody else's.
    """
    return {
        subject: value
        for subject, value in stated.items()
        if isinstance(subject, str) and isinstance(value, str)
    }


def stamp(payload: object) -> float | None:
    """The instant a state payload states it was published at, or None where
    it states none — seconds since the session started, the run clock's own
    reading (`bus.clock`).

    A **boolean is not a stamp**, and is the one shape refused ahead of the
    numeric read: JSON `true` is an `int` in Python and would otherwise be
    taken for `1.0`, which is a real instant in a session's first second. An
    unreadable stamp is no stamp, and `Ordering` says what a value carrying
    none is worth.
    """
    if not isinstance(payload, dict):
        return None
    at = cast(dict[str, object], payload).get(AT)
    if isinstance(at, bool) or not isinstance(at, (int, float)):
        return None
    return float(at)


class Ordering:
    """The stamps a consumer holds, one per state topic: what it takes to
    keep the later of two values of one topic whichever order they arrive in
    (#240).

    MQTT promises order from one publisher on one topic, and not across that
    publisher's reconnect or a retransmission with more than one message in
    flight (ADR-0008). A state topic keeps the last message published on it,
    so a pair delivered backwards would leave the *older* value standing, and
    the broker would go on handing it to every late subscriber. The stamp is
    what tells the two apart, and it does not care who published: whoever wrote the later one
    wrote the value that is kept.

    State topics only. An event topic reports something that happened and is
    never replayed, so there is no held value for a late one to lose to, and
    the guard is off the gate a topic's own name gives (BUS.md, rule 2)
    rather than off whether a payload happens to carry a number.
    """

    def __init__(self) -> None:
        self._held: dict[str, float] = {}

    def accepts(self, topic: str, payload: object) -> bool:
        """Whether this value is the one to keep, and never raises.

        Later wins and equal replaces — two values of one instant are the
        publisher's own order, which the bus has already kept. An earlier
        stamp is ignored, and quietly: it is the case this exists for, not a
        fault to report.

        An **unstamped** value is accepted and clears the held stamp, so
        ordering restarts from the next stamped value. Keeping the old stamp
        would leave it refusing values whose own stamp is gone — a payload
        from a build that does not stamp, or one hand-edited on the way — and
        the publisher owns the value.
        """
        if not is_state_topic(topic):
            return True
        at = stamp(payload)
        if at is None:
            self._held.pop(topic, None)
            return True
        held = self._held.get(topic)
        if held is not None and at < held:
            return False
        self._held[topic] = at
        return True
