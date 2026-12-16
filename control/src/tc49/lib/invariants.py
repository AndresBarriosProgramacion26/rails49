"""The invariants: what an ADR says the bus shows, read off the retained values
(ADR-0096).

An **invariant** reads only what the bus shows, never an app's internal state,
so it describes the railroad rather than the code and holds through a rewrite
of the app that keeps it (GLOSSARY.md, **Invariant**). Each one here is a
function named for the ADR that states it, `adr_<nnnn>_<short_name>`, and the
module is the list of which ADRs state invariants: an issue that adds an ADR
stating one adds its function to `INVARIANTS`.

A function takes a `View` — the retained rows, the loaded drawing and its
roster — and answers one line per breach, `[]` where it holds. Like every
reader of a payload it never raises (BUS.md, rule 4): a row that cannot be
read is read as the readers in `tc49.lib.payload` read it, and a name the
drawing does not hold is a breach where the rule is about the drawing and is
passed over where it is not.

When one is checked is the caller's, and `cross_app` is what it decides by:
an invariant over one app's rows holds after every message, one over several
apps' only once nothing is left to deliver (ADR-0096, decision 3). Nothing
here runs on the railroad: the property suite and the stateful tests call
these (decision 4).

A **history invariant** reads what the messages so far have said as well: a
`Record` kept by observing each one, since some of what a rule is about — what
a move's sensors have read so far, for one — no retained row holds (ADR-0096,
decision 1). Its
function is handed the record, the view and the message, before the record
observes it, and once with `QUIET` when nothing is left to deliver, which is
where a rule that one message is followed by another is breached. One over
several apps' topics is checked only where every subscriber sees one order
(decision 3). The record is checked with one message per delivery: from the
bus alone it cannot know what an app had heard when it acted, so with two
inputs queued the answer to the first lands behind the second and the bus
shows an order the dispatcher did not act in. The record does not accept
either order for messages within one delivery.

The rules over `layout`'s rows — traction, points, the track and who holds
a train — are here as well. Those over traction allow a speed that changes in
steps, as momentum makes it: what a speed starts is read where a car leaves
rest (rails49/.github#90). ADR-0089's, that no throttle holds two trains,
holds since `layout` releases a throttle's train before it takes another
(#1050). One is not here: ADR-0085's "while `railroad` says `built:
false`, power does not come on" is not an invariant over the bus: the page
refuses ON, and `layout` answers it so a person can power an unfinished track
plan to test part of it (#889, #1049).

The invariants that assume a reading or a move read `without_sensors` off
`tc49/layout/state/settings` and state their rule for both values (#1314).
On a railroad run without sensors the dispatcher ignores readings, locks a
request's whole route at its launch, grants no move, and ends the run on a
person's word, so `moving` reads false, no block is disputed or out of use,
and a block reading occupied is no obstacle. The `Record` holds the value it
last heard that read, `false` until one does, and a change of it ends every
move it follows. A `View` carries the value the `Record` holds.

Two state what a signal waits for (#1425), named for ADR-0093.
`adr_0093_points_asked_for_a_proceed`: every end shown as anything but `stop`
has the points of the transit past it wanted at the position that transit
needs, and reported there where the drawing says the point reports.
`adr_0093_points_had_their_gap`: an end leaves `stop` only a point gap after
the last move of each of those points. The `Record` keeps, per address, the
stamp of the last `wanted/point` that changed the position, and the
`point_gap` `state/settings` last said. Both read `wanted/point` and
`device/point`, not `layout`'s word on which transits are set.

Two state how a train's leading end is kept beside its facing (#1509), named
for ADR-0019 as the facing rule is.
`adr_0019_facing_and_leading_name_the_same_trains`: the two maps of the facing
row name the same trains, each leading end `head` or `rear`.
`adr_0019_leading_end_changes_only_with_a_turn`: a leading end changes only in
a facing row that also turns the train at rest, or after a
`leading_end_wanted` naming the train, and never on a move. The `Record`
counts the `leading_end_wanted` heard for each train, less one for each change
of its leading end that is no turn at rest.

`ADR-0026` holds only where the dispatcher locks `Incremental`. The strategy
is not on the bus, so the `View` carries no field for it and the caller that
knows it leaves that invariant out.
"""

from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, replace
from typing import cast

from bus.bus import Payload
from bus.inventory import (
    AUTOMATIC,
    DRAINING,
    MANUAL,
    OCCUPIED,
    OFF,
    ON,
    UNKNOWN,
    Aspect,
    device_topic,
    is_state_topic,
    split_device,
)

from tc49.lib.layout import (
    FACINGS,
    HEAD,
    LEADING_ENDS,
    Layout,
    Point,
    block_of,
    end_letter,
    facing_ends,
    opposite_end,
    transit_ends,
)
from tc49.lib.payload import (
    Command,
    Grant,
    alignment,
    awaited_turns,
    chosen,
    command,
    commanded_power,
    desired_position,
    desired_speed,
    detected,
    driving,
    grant,
    granted_aspect,
    kept_allocation,
    kept_facing,
    kept_leading,
    link_up,
    moving,
    named_train,
    observed_position,
    overdue,
    placement,
    positioning_requests,
    power,
    published_lengths,
    readable_id,
    recorded_starts,
    rejected_for,
    reported_sensor,
    said_point_gap,
    said_without_sensors,
    set_transits,
    shown_aspects,
    stamp,
    supply,
    taken,
    unknown_sensors,
    wanted_power,
    wanted_throttle,
    withdrawal,
)
from tc49.lib.rejection import Reason
from tc49.lib.roster import FORWARD, Roster

ALLOCATION = "tc49/dispatch/state/allocation"
ASPECTS = "tc49/dispatch/state/aspects"
MOVING = "tc49/dispatch/state/moving"
UNFIT = "tc49/dispatch/state/unfit"
FACING = "tc49/schedule/state/facing"
POWER = "tc49/layout/state/power"
SENSOR = "tc49/layout/sensor"
UNKNOWN_SENSORS = "tc49/layout/state/unknown_sensors"
OVERDUE = "tc49/layout/state/overdue"
SET = "tc49/layout/state/set"
SETTLED_SENSOR = "tc49/layout/state/settled/sensor"
DISPUTED = "tc49/dispatch/state/disputed"
ROUTE_CHOSEN = "tc49/dispatch/route_chosen"
MOVE_GRANTED = "tc49/dispatch/move_granted"
LOCK_GRANTED = "tc49/dispatch/lock_granted"
LOCK_RELEASED = "tc49/dispatch/lock_released"
TRAIN_PLACED = "tc49/dispatch/train_placed"
TRAIN_REMOVED = "tc49/dispatch/train_removed"
REQUEST_COMPLETED = "tc49/dispatch/request_completed"
REQUEST_CANCELLED = "tc49/dispatch/request_cancelled"
REQUEST_REJECTED = "tc49/dispatch/request_rejected"
REQUEST_SUBMITTED = "tc49/dispatch/request_submitted"
CANCEL_WANTED = "tc49/dispatch/cancel_wanted"
PLACEMENT_WANTED = "tc49/dispatch/placement_wanted"
PLACEMENT_REFUSED = "tc49/dispatch/placement_refused"
REVERSAL_WANTED = "tc49/schedule/reversal_wanted"
LEADING_END_WANTED = "tc49/schedule/leading_end_wanted"
TIMETABLE = "tc49/schedule/state/timetable"
POWER_WANTED = "tc49/layout/power_wanted"
ALIGN = "tc49/layout/align"
MOVE = "tc49/layout/move"
WITHDRAW_WANTED = "tc49/layout/withdraw_wanted"
MOVE_WITHDRAWN = "tc49/layout/move_withdrawn"
RAILROAD = "tc49/layout/state/railroad"
DRIVING = "tc49/layout/state/driving"
TAKEN = "tc49/layout/state/taken"
THROTTLE_WANTED = "tc49/layout/throttle_wanted"
WANTED_TRACTION = "tc49/layout/state/wanted/traction"
WANTED_POINT = "tc49/layout/state/wanted/point"
WANTED_TRACK = "tc49/layout/state/wanted/track"
DEVICE_TRACK = "tc49/layout/state/device/track"
DEVICE_LINK = "tc49/layout/state/device/link"
DEVICE_POINT = "tc49/layout/state/device/point"
SETTINGS = "tc49/layout/state/settings"
BLOCK_LENGTHS = "tc49/occupancy/state/block_lengths"

EVERY_TRACTION = f"{WANTED_TRACTION}/+"
EVERY_SETTLED = f"{SETTLED_SENSOR}/+"
EVERY_POINT = f"{WANTED_POINT}/+"
EVERY_LINK = f"{DEVICE_LINK}/+"
EVERY_REPORT = f"{DEVICE_POINT}/+"
"""The addressed rows a rule reads, one per address, as the filter that
matches them all: a rule about traction reads every car's row."""

ENDED = (REQUEST_COMPLETED, REQUEST_CANCELLED, REQUEST_REJECTED)
"""The three ways a request ends without a placement (ADR-0049)."""

WRITERS = ("tc49/dispatch/", "tc49/schedule/", "tc49/layout/")
"""The prefix each writing app's topics carry: the dispatcher's, the
scheduler's and `layout`'s (BUS.md, rule 1)."""


@dataclass(frozen=True)
class View:
    """What an invariant reads: the retained values — `bus.last_values` — and
    the drawing and roster the run was built on, which no row carries, and
    `without_sensors` as the `Record` of the same messages holds it."""

    rows: Mapping[str, Payload]
    layout: Layout
    roster: Roster
    without_sensors: bool = False


@dataclass(frozen=True)
class Invariant:
    adr: str  # "0093"
    states: str  # the rule, one plain sentence
    reads: tuple[str, ...]  # the topics it reads
    breaches: Callable[[View], list[str]]  # one line per breach; [] when it holds


def cross_app(invariant: "Invariant | HistoryInvariant") -> bool:
    """True when `reads` names topics of more than one writing app: tc49/dispatch/ is
    the dispatcher's, tc49/schedule/ the scheduler's, tc49/layout/ layout's (BUS.md, rule 1).
    """
    writers = {
        prefix
        for topic in invariant.reads
        for prefix in WRITERS
        if topic.startswith(prefix)
    }
    return len(writers) > 1


# -- reading the rows ---------------------------------------------------------


@dataclass(frozen=True)
class _Request:
    """One entry of the allocation's `requests`, as far as it can be read."""

    id: str
    train: str
    dest: tuple[str, ...]
    after: str | None
    route: tuple[str, ...] | None  # interleaved block, transit, block, ...
    refused: bool  # carries a `refused`, so it was refused since its last grant


def _fields(payload: object) -> dict[str, object]:
    return cast(dict[str, object], payload) if isinstance(payload, dict) else {}


def _trains(view: View) -> dict[str, str]:
    kept = kept_allocation(view.rows.get(ALLOCATION))
    return kept.trains if kept is not None else {}


def _crossing(view: View) -> dict[str, str]:
    kept = kept_allocation(view.rows.get(ALLOCATION))
    return kept.crossing if kept is not None else {}


def _occupied(view: View) -> dict[str, tuple[str, ...]]:
    kept = kept_allocation(view.rows.get(ALLOCATION))
    return kept.occupied if kept is not None else {}


def _locks(view: View) -> dict[str, str]:
    """The allocation's lock table, resource to holder, an entry at a time as
    `kept_allocation` reads its two maps."""
    return _locks_in(view.rows.get(ALLOCATION))


def _locks_in(allocation: object) -> dict[str, str]:
    locks = _fields(allocation).get("locks")
    if not isinstance(locks, dict):
        return {}
    return {
        resource: holder
        for resource, holder in cast(dict[object, object], locks).items()
        if isinstance(resource, str) and isinstance(holder, str)
    }


def _strings(value: object) -> tuple[str, ...] | None:
    if not isinstance(value, list):
        return None
    items = cast(list[object], value)
    if not all(isinstance(item, str) for item in items):
        return None
    return tuple(cast(list[str], items))


def _requests(view: View) -> list[_Request]:
    """The allocation's requests in list order, each one that cannot be read
    passed over."""
    return _requests_in(view.rows.get(ALLOCATION))


def _requests_in(allocation: object) -> list[_Request]:
    listed = _fields(allocation).get("requests")
    if not isinstance(listed, list):
        return []
    read: list[_Request] = []
    for entry in cast(list[object], listed):
        fields = _fields(entry)
        rid, train, after = fields.get("id"), fields.get("train"), fields.get("after")
        dest = _strings(fields.get("dest"))
        if not isinstance(rid, str) or not isinstance(train, str) or dest is None:
            continue
        read.append(
            _Request(
                rid,
                train,
                dest,
                after if isinstance(after, str) else None,
                _strings(fields.get("route")),
                fields.get("refused") is not None,
            )
        )
    return read


def _unfit(view: View) -> list[str]:
    """The trains `state/unfit` lists."""
    listed = _fields(view.rows.get(UNFIT)).get("trains")
    if not isinstance(listed, list):
        return []
    return [
        train
        for entry in cast(list[object], listed)
        if isinstance(train := _fields(entry).get("train"), str)
    ]


@dataclass(frozen=True)
class _Journey:
    """A started request's route, split, with where its train is recorded."""

    train: str
    blocks: tuple[str, ...]
    transits: tuple[str, ...]
    standing: int  # index into `blocks` of the block the train is recorded in
    refused: bool  # its request was refused since its last grant


def _journeys(view: View) -> Iterator[_Journey]:
    """Every started request whose train is recorded in a block of its route.
    A route alternates block and transit, from the block it starts in to the
    one it arrives in (BUS.md, `state/allocation`)."""
    trains = _trains(view)
    for request in _requests(view):
        route = request.route
        if route is None or len(route) % 2 == 0:
            continue
        blocks, transits = route[0::2], route[1::2]
        recorded = trains.get(request.train)
        if recorded in blocks:
            yield _Journey(
                request.train,
                blocks,
                transits,
                blocks.index(recorded),
                request.refused,
            )


def _listed(view: View) -> frozenset[str]:
    return unknown_sensors(view.rows.get(UNKNOWN_SENSORS)) or frozenset()


def _overdue(view: View) -> frozenset[str]:
    """The trains `state/overdue` lists, none for no row or an unreadable one."""
    return overdue(view.rows.get(OVERDUE)) or frozenset()


def _locked_ahead(
    locks: Mapping[str, str],
    journey: _Journey,
    index: int,
    listed: frozenset[str],
    out_of_use: frozenset[str] = frozenset(),
    disputed: frozenset[str] = frozenset(),
) -> int:
    """How many blocks of the route past `index` are locked to its train with
    the transit into them and may be entered, counted until the first that is
    not locked with its transit, whose transit is not in `listed`, or that is
    out of use or disputed, and none at all where the block at `index` is out
    of use or disputed (#1152, #1160, #1164, #1230, #1425, #1496)."""
    if journey.blocks[index] in out_of_use or journey.blocks[index] in disputed:
        return 0
    depth = 0
    for block, transit in zip(
        journey.blocks[index + 1 :], journey.transits[index:], strict=True
    ):
        if (
            locks.get(block) != journey.train
            or locks.get(transit) != journey.train
            or transit not in listed
            or block in out_of_use
            or block in disputed
        ):
            break
        depth += 1
    return depth


def _proceeding(view: View) -> dict[str, str]:
    """Each end a train's route leaves a block by, to the transit it runs
    through there, where that transit is locked to the train."""
    locks = _locks(view)
    through: dict[str, str] = {}
    for journey in _journeys(view):
        for block, transit in zip(journey.blocks, journey.transits, strict=False):
            ends = transit_ends(view.layout, block, transit)
            if ends is not None and locks.get(transit) == journey.train:
                through[ends[0]] = transit
    return through


def _points(layout: Layout, transit: str) -> tuple[Point, ...]:
    """The points a transit's way needs, `()` for one the drawing has not."""
    name, _, way = transit.partition(".")
    connection = layout.connections.get(name)
    return connection.points.get(way, ()) if connection else ()


def _known_transit(layout: Layout, transit: str) -> bool:
    connection, _, name = transit.partition(".")
    held = layout.connections.get(connection)
    return held is not None and name in held.transits


def _addresses(roster: Roster, train: str) -> tuple[tuple[str, str], ...]:
    """Each car of the train that has an address, with the way round it is
    coupled, in the train's order: what `layout` writes traction to
    (ADR-0045). `()` for a train the roster does not name."""
    made_up = roster.trains.get(train)
    return tuple(
        (coupled.car.addr, coupled.orientation)
        for coupled in (made_up.cars if made_up is not None else ())
        if coupled.car.addr is not None
    )


def _written(topic: str, payload: object) -> tuple[str, float] | None:
    """The address a `wanted/traction` row is for, from its topic, and the
    speed it asks for; None for any other topic, or a speed that cannot be
    read."""
    split = split_device(topic)
    if split is None or split[0] != WANTED_TRACTION:
        return None
    speed = desired_speed(payload)
    return None if speed is None else (split[1], speed)


def _traction(rows: Mapping[str, Payload]) -> dict[str, float]:
    """Every `wanted/traction` row's speed by address, each that cannot be
    read passed over."""
    return {
        written[0]: written[1]
        for topic, payload in rows.items()
        if (written := _written(topic, payload)) is not None
    }


def _dead(rows: Mapping[str, Payload]) -> bool:
    """Whether the hardware reports the supply off or any link down."""
    if DEVICE_TRACK in rows and supply(rows[DEVICE_TRACK]) == OFF:
        return True
    return any(
        not link_up(payload)
        for topic, payload in rows.items()
        if topic.startswith(f"{DEVICE_LINK}/")
    )


# -- the invariants -----------------------------------------------------------


def adr_0001_pass_through(view: View) -> list[str]:
    """A route enters each block by one end and leaves by the other, so a
    terminal block is only first or last on a route
    ([ADR-0001](../../../docs/adr/0001-no-reversal-within-a-route.md))."""
    lines: list[str] = []
    for request in _requests(view):
        route = request.route
        if route is None:
            continue
        blocks, transits = route[0::2], route[1::2]
        for i, block in enumerate(blocks[1:-1], start=1):
            if block in view.layout.terminal_blocks:
                lines.append(f"{request.id} passes through terminal block {block}")
            entered = transit_ends(view.layout, block, transits[i - 1])
            left = transit_ends(view.layout, block, transits[i])
            if entered is None or left is None:
                lines.append(f"{request.id} has a transit that misses {block}")
            elif entered[0] == left[0]:
                lines.append(f"{request.id} enters and leaves {block} by {left[0]}")
    return lines


def adr_0006_no_conflicting_transits(view: View) -> list[str]:
    """No two trains hold transits that conflict: a pair not listed
    `concurrent` at their connection
    ([ADR-0006](../../../docs/adr/0006-conflicts-declared-by-inversion.md))."""
    held = sorted(
        (resource, holder)
        for resource, holder in _locks(view).items()
        if _known_transit(view.layout, resource)
    )
    lines: list[str] = []
    for i, (one, by) in enumerate(held):
        for other, also in held[i + 1 :]:
            if by != also and view.layout.conflicts(one, other):
                lines.append(f"{one} held by {by} conflicts with {other} of {also}")
    return lines


def adr_0007_route_ends_at_an_arrival(view: View) -> list[str]:
    """A started request's route ends at one of the arrival ends the request
    named ([ADR-0007](../../../docs/adr/0007-requests-name-a-set-of-arrival-ends.md)).
    """
    lines: list[str] = []
    for request in _requests(view):
        route = request.route
        if route is None or len(route) < 3:
            continue
        ends = transit_ends(view.layout, route[-1], route[-2])
        arrival = ends[0] if ends is not None else None
        if arrival not in request.dest:
            lines.append(
                f"{request.id} arrives by {arrival}, not one of {list(request.dest)}"
            )
    return lines


def adr_0019_facing_and_leading_name_the_same_trains(view: View) -> list[str]:
    """In the `tc49/schedule/state/facing` row, every train `facing` names is
    named by `leading` with `head` or `rear`, and every train `leading` names
    is named by `facing` (#1509). Named for
    [ADR-0019](../../../docs/adr/0019-facing-is-scheduler-state.md), as the
    facing rule is.

    The row's two maps are read as they are. `kept_facing` leaves out a train
    they disagree on."""
    row = _fields(view.rows.get(FACING))
    facing, leading = _fields(row.get("facing")), _fields(row.get("leading"))
    lines: list[str] = []
    for train in sorted(facing, key=str):
        if train not in leading:
            lines.append(f"{train} has a facing and no leading end")
        elif leading[train] not in LEADING_ENDS:
            lines.append(f"{train} has the leading end {leading[train]!r}")
    lines += [
        f"{train} has a leading end and no facing"
        for train in sorted(leading, key=str)
        if train not in facing
    ]
    return lines


def adr_0022_points_set_for_the_crossing(view: View) -> list[str]:
    """While a train crosses a transit, every addressed point that transit
    needs is wanted at the position it needs
    ([ADR-0022](../../../docs/adr/0022-a-symbol-carries-its-hardware-address.md),
    with ADR-0031 and ADR-0068).

    The transit crossed and not every one held: a transit locked ahead of a
    train may still wait for its `align`, held back by a transit of the same
    route it conflicts with (#1430)."""
    lines: list[str] = []
    for train, transit in sorted(_crossing(view).items()):
        name, _, way = transit.partition(".")
        connection = view.layout.connections.get(name)
        for point in connection.points.get(way, ()) if connection else ():
            wanted = desired_position(
                view.rows.get(device_topic(WANTED_POINT, point.addr))
            )
            if wanted != point.position:
                lines.append(
                    f"{train} crosses {transit} with point {point.addr}"
                    f" wanted {wanted or 'nowhere'}, not {point.position}"
                )
    return lines


def adr_0026_two_blocks_ahead(view: View) -> list[str]:
    """Under `Incremental`, no train holds more than two blocks beyond the
    block it is recorded in
    ([ADR-0026](../../../docs/adr/0026-two-blocks-ahead-is-full-speed.md)).
    A block on the train's `occupied` list is held for its own cars, not
    ahead of it (#1230): a route back through the blocks its tail still
    covers holds them all and is granted no deeper for it."""
    locks = _locks(view)
    occupied = _occupied(view)
    lines: list[str] = []
    for journey in _journeys(view):
        cars = occupied.get(journey.train, ())
        ahead = [
            block
            for block in journey.blocks[journey.standing + 1 :]
            if locks.get(block) == journey.train and block not in cars
        ]
        if len(ahead) > 2:
            lines.append(f"{journey.train} holds {ahead} ahead")
    return lines


def adr_0029_block_with_its_transit(view: View) -> list[str]:
    """A block held ahead of a train is held together with the transit that
    leads into it
    ([ADR-0029](../../../docs/adr/0029-a-lock-held-ahead-is-a-block-the-check-must-see.md)).
    A block on the train's `occupied` list is one it occupies, not one it
    holds ahead (#1230)."""
    locks = _locks(view)
    occupied = _occupied(view)
    lines: list[str] = []
    for journey in _journeys(view):
        occupies = occupied.get(journey.train, ())
        for i in range(journey.standing + 1, len(journey.blocks)):
            block, transit = journey.blocks[i], journey.transits[i - 1]
            if (
                locks.get(block) == journey.train
                and locks.get(transit) != journey.train
                and block not in occupies
            ):
                lines.append(f"{journey.train} holds {block} ahead without {transit}")
    return lines


def adr_0039_unplaced_has_no_facing(view: View) -> list[str]:
    """A train that is not placed has no facing
    ([ADR-0039](../../../docs/adr/0039-a-train-may-be-off-the-layout.md))."""
    facing = kept_facing(view.rows.get(FACING)) or {}
    trains = _trains(view)
    return [
        f"{train} faces {held} and is not placed"
        for train, held in sorted(facing.items())
        if train not in trains
    ]


def _both_listed(
    layout: Layout,
    entering: Mapping[str, str],
    transit: str,
    listed: frozenset[str],
) -> bool:
    """Whether both sensors of the block a route's `transit` enters are listed.
    A crossing no route carries is a restored hint, and `layout` drives no move
    for it to have stopped."""
    into = entering.get(transit)
    ends = None if into is None else transit_ends(layout, into, transit)
    return ends is not None and ends[0] in listed and opposite_end(ends[0]) in listed


def adr_0062_moving_while_crossing(view: View) -> list[str]:
    """`moving` is true whenever a train is crossing, unless both sensors of the
    block it is crossing into are listed and `state/taken` does not name the
    train, which `layout` has stopped it at, or `state/overdue` lists the train
    ([ADR-0062](../../../docs/adr/0062-track-power-is-cut-only-when-nothing-is-moving-and-the-layout-checks.md),
    as narrowed by #844, #1152, #1171, #1191 and #1187). A train a throttle
    holds runs on between two unknown sensors, so it counts. The other
    direction needs the readings: `adr_0062_moving_to_the_tail`.

    On a railroad run without sensors the dispatcher follows no move, so
    `moving` reads false whoever is crossing, and a row that reads true is the
    breach (#1314)."""
    if view.without_sensors:
        if MOVING in view.rows and moving(view.rows[MOVING]):
            return ["moving reads true on a railroad run without sensors"]
        return []
    if moving(view.rows.get(MOVING)):
        return []
    listed = _listed(view)
    overdue_trains = _overdue(view)
    held = taken(view.rows.get(TAKEN))
    entering = {
        journey.train: dict(zip(journey.transits, journey.blocks[1:]))
        for journey in _journeys(view)
    }
    crossing = sorted(
        train
        for train, transit in _crossing(view).items()
        if train not in overdue_trains
        and (
            train in held
            or not _both_listed(view.layout, entering.get(train, {}), transit, listed)
        )
    )
    return [f"moving reads false with {crossing} crossing"] if crossing else []


def adr_0063_power_follows_the_hardware(view: View) -> list[str]:
    """Power does not read `on` while `device/track` reads `off` or a
    `device/link` reads `down`
    ([ADR-0063](../../../docs/adr/0063-the-desired-half-may-ask-for-what-the-observed-half-cannot-report.md),
    as amended by ADR-0078). `draining` is held over the fold until the drain
    ends (BUS.md, `state/power`), so it is not read as `on`."""
    if power(view.rows.get(POWER)) != ON or not _dead(view.rows):
        return []
    return ["power reads on while the hardware reports it off or a link down"]


def adr_0071_placed_in_the_drawing(view: View) -> list[str]:
    """Every placed train stands in a block of the loaded drawing
    ([ADR-0071](../../../docs/adr/0071-a-rebuild-under-the-same-name-keeps-the-placements.md)).
    Length is not asked (#1287): a train sent into a shorter block while the
    railroad's settings say `short_blocks` still stands there once a person
    turns the setting off, and a breach would drain the railroad. Neither a
    placement nor a restore judges length either (#1597)."""
    return [
        f"{train} stands in {block}, which the drawing has not"
        for train, block in sorted(_trains(view).items())
        if block not in view.layout.blocks
    ]


def adr_0071_unfit_is_not_placed(view: View) -> list[str]:
    """A train listed on `unfit` is not placed
    ([ADR-0071](../../../docs/adr/0071-a-rebuild-under-the-same-name-keeps-the-placements.md)).
    """
    trains = _trains(view)
    return [
        f"{train} is unfit and placed in {trains[train]}"
        for train in _unfit(view)
        if train in trains
    ]


def adr_0076_placed_holds_its_block(view: View) -> list[str]:
    """A placed train holds the lock on the block it stands in
    ([ADR-0076](../../../docs/adr/0076-a-broken-lock-table-holds-the-run.md))."""
    locks = _locks(view)
    return [
        f"{train} stands in {block}, which is locked to {locks.get(block, 'nobody')}"
        for train, block in sorted(_trains(view).items())
        if locks.get(block) != train
    ]


def adr_0076_crossing_is_placed(view: View) -> list[str]:
    """A crossing train is placed
    ([ADR-0076](../../../docs/adr/0076-a-broken-lock-table-holds-the-run.md))."""
    trains = _trains(view)
    return [
        f"{train} is crossing {transit} and not placed"
        for train, transit in sorted(_crossing(view).items())
        if train not in trains
    ]


def adr_0076_occupied_is_locked(view: View) -> list[str]:
    """Each entry on `occupied` is locked to that train, and each train's block
    in `trains` is on its list unless it is crossing
    ([ADR-0076](../../../docs/adr/0076-a-broken-lock-table-holds-the-run.md),
    #1171)."""
    row = view.rows.get(ALLOCATION)
    kept = kept_allocation(row)
    if kept is None:
        return []
    locks = _locks_in(row)
    lines = [
        f"{train} occupies {entry}, which is locked to {locks.get(entry, 'nobody')}"
        for train, listed in sorted(kept.occupied.items())
        for entry in listed
        if locks.get(entry) != train
    ]
    lines += [
        f"{train} stands in {block}, which is not on its list"
        for train, block in sorted(kept.trains.items())
        if train not in kept.crossing and block not in kept.occupied.get(train, ())
    ]
    return lines


def adr_0080_after_follows(view: View) -> list[str]:
    """A request chained with `after` is listed after the request it follows
    ([ADR-0080](../../../docs/adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)).
    """
    requests = _requests(view)
    place = {request.id: i for i, request in enumerate(requests)}
    return [
        f"{request.id} follows {request.after} and is listed before it"
        for i, request in enumerate(requests)
        if request.after is not None and place.get(request.after, -1) > i
    ]


def adr_0089_one_train_a_throttle(view: View) -> list[str]:
    """No throttle id holds two trains
    ([ADR-0089](../../../docs/adr/0089-a-throttle-holds-one-train.md))."""
    held = Counter(taken(view.rows.get(TAKEN)).values())
    return [
        f"{throttle} holds {count} trains"
        for throttle, count in sorted(held.items())
        if count > 1
    ]


def _aspect_of(depth: int) -> str:
    if depth >= 2:
        return Aspect.CLEAR
    return Aspect.CAUTION if depth else Aspect.STOP


def adr_0093_stop_without_power(view: View) -> list[str]:
    """While power is not `on`, every signal shows `stop`
    ([ADR-0093](../../../docs/adr/0093-every-signal-along-a-trains-locked-blocks-shows-its-aspect-and-a-passed-signal-shows-stop.md),
    with [ADR-0078](../../../docs/adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md)).
    """
    stated = power(view.rows.get(POWER))
    if stated == ON:
        return []
    shown = shown_aspects(view.rows.get(ASPECTS)) or {}
    return [
        f"{end} shows {aspect} with power {stated}"
        for end, aspect in sorted(shown.items())
        if aspect != Aspect.STOP
    ]


def adr_0093_points_asked_for_a_proceed(view: View) -> list[str]:
    """Every end `aspects` shows as anything but `stop` has the points of the
    transit the train runs through it wanted at the position that transit
    needs, and each reported point reporting that position
    ([ADR-0093](../../../docs/adr/0093-every-signal-along-a-trains-locked-blocks-shows-its-aspect-and-a-passed-signal-shows-stop.md),
    with ADR-0097, #1425).

    The transit is the one a train's route leaves the end's block by, locked
    to that train. It reads `wanted/point` and `device/point`, not what
    `layout` says is set."""
    shown = shown_aspects(view.rows.get(ASPECTS)) or {}
    through = _proceeding(view)
    lines: list[str] = []
    for end, aspect in sorted(shown.items()):
        transit = through.get(end)
        if aspect == Aspect.STOP or transit is None:
            continue
        for point in _points(view.layout, transit):
            wanted = desired_position(
                view.rows.get(device_topic(WANTED_POINT, point.addr))
            )
            if wanted != point.position:
                lines.append(
                    f"{end} shows {aspect} over {transit} with point {point.addr}"
                    f" wanted {wanted or 'nowhere'}, not {point.position}"
                )
            lies = observed_position(
                view.rows.get(device_topic(DEVICE_POINT, point.addr))
            )
            if point.reported and lies != point.position:
                lines.append(
                    f"{end} shows {aspect} over {transit} with point {point.addr}"
                    f" reporting {lies or 'nothing'}, not {point.position}"
                )
    return lines


INVARIANTS: tuple[Invariant, ...] = (
    Invariant(
        "0001",
        "A route enters each block by one end and leaves by the other, so a"
        " terminal block is only first or last on a route.",
        (ALLOCATION,),
        adr_0001_pass_through,
    ),
    Invariant(
        "0006",
        "No two trains hold transits that conflict (a pair not listed"
        " `concurrent` at their connection).",
        (ALLOCATION,),
        adr_0006_no_conflicting_transits,
    ),
    Invariant(
        "0007",
        "A started request's route ends at one of the arrival ends the request"
        " named.",
        (ALLOCATION,),
        adr_0007_route_ends_at_an_arrival,
    ),
    Invariant(
        "0019",
        "In the facing row, every train `facing` names is named by `leading`"
        " with `head` or `rear`, and every train `leading` names is named by"
        " `facing`.",
        (FACING,),
        adr_0019_facing_and_leading_name_the_same_trains,
    ),
    Invariant(
        "0022",
        "While a train crosses a transit, every addressed point that transit"
        " needs is wanted at the position it needs.",
        (ALLOCATION, EVERY_POINT),
        adr_0022_points_set_for_the_crossing,
    ),
    Invariant(
        "0026",
        "Under `Incremental`, no train holds more than two blocks beyond the"
        " block it is recorded in.",
        (ALLOCATION,),
        adr_0026_two_blocks_ahead,
    ),
    Invariant(
        "0029",
        "A block held ahead of a train is held together with the transit that"
        " leads into it.",
        (ALLOCATION,),
        adr_0029_block_with_its_transit,
    ),
    Invariant(
        "0039",
        "A train that is not placed has no facing.",
        (FACING, ALLOCATION),
        adr_0039_unplaced_has_no_facing,
    ),
    Invariant(
        "0062",
        "`moving` is true whenever a train is crossing, unless both sensors of"
        " the block it is crossing into are listed and `state/taken` does not"
        " name the train, or `state/overdue` lists the train; on a railroad"
        " run without sensors it is false.",
        (MOVING, ALLOCATION, UNKNOWN_SENSORS, OVERDUE, TAKEN, SETTINGS),
        adr_0062_moving_while_crossing,
    ),
    Invariant(
        "0063",
        "Power does not read `on` while `device/track` reads `off` or a"
        " `device/link` reads `down`.",
        (POWER, DEVICE_TRACK, EVERY_LINK),
        adr_0063_power_follows_the_hardware,
    ),
    Invariant(
        "0071",
        "Every placed train stands in a block of the loaded drawing.",
        (ALLOCATION,),
        adr_0071_placed_in_the_drawing,
    ),
    Invariant(
        "0071",
        "A train listed on `unfit` is not placed.",
        (UNFIT, ALLOCATION),
        adr_0071_unfit_is_not_placed,
    ),
    Invariant(
        "0076",
        "A placed train holds the lock on the block it stands in.",
        (ALLOCATION,),
        adr_0076_placed_holds_its_block,
    ),
    Invariant(
        "0076",
        "A crossing train is placed.",
        (ALLOCATION,),
        adr_0076_crossing_is_placed,
    ),
    Invariant(
        "0076",
        "Each entry on `occupied` is locked to that train, and each train's"
        " block in `trains` is on its list unless it is crossing.",
        (ALLOCATION,),
        adr_0076_occupied_is_locked,
    ),
    Invariant(
        "0080",
        "A request chained with `after` is listed after the request it follows.",
        (ALLOCATION,),
        adr_0080_after_follows,
    ),
    Invariant(
        "0089",
        "No throttle id holds two trains.",
        (TAKEN,),
        adr_0089_one_train_a_throttle,
    ),
    Invariant(
        "0093",
        "While power is not `on`, every signal shows `stop`.",
        (ASPECTS, POWER),
        adr_0093_stop_without_power,
    ),
    Invariant(
        "0093",
        "Every end shown as anything but `stop` has the points of the transit"
        " the train runs through it wanted at the position that transit needs,"
        " and each reported point reporting that position.",
        (ASPECTS, ALLOCATION, EVERY_POINT, EVERY_REPORT),
        adr_0093_points_asked_for_a_proceed,
    ),
)


# -- the record of the messages -----------------------------------------------

QUIET = ""
"""The topic a history invariant is handed once nothing is left to deliver: a
rule that one message is followed by another is breached when the bus goes
quiet without it."""


@dataclass(frozen=True)
class _Going:
    """How far a move has come by its block's two sensors (#1169), read in the
    order the train reaches them (#1492): an `occupied` on the entry sensor
    while the head is known to be short of `exit`, or on the far sensor before
    the head is in, is not the train, bar a sensor `state/unknown_sensors`
    lists.

    A move whose `move` says the train's request ends in the block it
    enters (`last`), into a `centered` block by a train the roster names,
    shorter than the block, ends with the whole train in (`centered`, #1663,
    #1681): the train stops short of the far sensor, which is kept, so the
    next move out by that sensor knows the head is short of it. Every other
    move ends at its far sensor."""

    far: str  # the sensor it stops at; the one across the block is its entry
    head_in: bool = False  # the entry sensor has settled occupied
    tail_in: bool = False  # and has then settled clear
    reached: bool = False  # the far sensor has settled occupied
    far_said: bool = False  # the far sensor has reported occupied
    # the entry sensor has reported occupied with the head not known short of
    # `exit`
    entry_said: bool = False
    # the far sensor of the move before, which the head is known to be short
    # of: until that sensor reports `occupied`
    exit: str | None = None
    centered: bool = False  # the move ends with the whole train in

    @property
    def stopped_short(self) -> bool:
        """Whether the move ended with the whole train in, short of the far
        sensor (`centered`)."""
        return self.centered and self.tail_in

    def read(self, end: str, occupied: bool, listed: frozenset[str]) -> "_Going":
        """This, with one sensor's settled level heard, `listed` being what
        `state/unknown_sensors` says."""
        entry = opposite_end(self.far)
        if end == self.exit and occupied:
            return replace(self, exit=None)
        if occupied and (
            (end == entry and self.exit is not None and self.exit not in listed)
            or (end == self.far and not self.head_in and entry not in listed)
        ):
            return self
        if end == self.far:
            return replace(self, reached=self.reached or occupied)
        if end != entry:
            return self
        if occupied:
            return replace(self, head_in=True)
        return replace(self, tail_in=self.tail_in or self.head_in)

    def reported(self, end: str) -> "_Going":
        """This, with an `occupied` report from `end` heard: one from `exit`
        says the head is no longer known to be short of it."""
        if end == self.exit:
            return replace(self, exit=None)
        if end == self.far:
            return replace(self, far_said=True)
        if end == opposite_end(self.far) and self.exit is None:
            return replace(self, entry_said=True)
        return self

    def over(self, listed: frozenset[str]) -> bool:
        """Whether this says the move has arrived, the sensors listed being on
        `state/unknown_sensors`."""
        return self.reached or (self.tail_in and self.far in listed)


@dataclass(frozen=True)
class _Started:
    """A move `layout` has begun, its traction written or its head in the
    block, until it arrives."""

    into: str
    going: _Going
    signs: dict[str, float]  # addr -> +1.0 or -1.0, the sign the move gives it
    reported: tuple[tuple[str, str], ...] = ()  # its align's reported points
    # its far sensor has reported `occupied` while a throttle held the train,
    # or the head came in while it read `occupied`, or its level stood with
    # only an entry report, and no nonzero speed was written to the train
    # since, bar its throttle's
    at_far: bool = False

    @property
    def far(self) -> str:
        """The far sensor of the block it enters, where it owes its 0."""
        return self.going.far


@dataclass(frozen=True)
class _Move:
    """A move granted whose readings are still expected (#1171). Its sensors are
    `""` where the drawing has no such transit, and no reading names those.

    The train reaches them in order: `exit`, then `entry`, then `far`
    (#1492). An `occupied` reading out of that order is not the train and
    changes nothing here (`out_of_order`)."""

    id: str
    transit: str
    into: str
    origin: str | None  # the block it leaves, read off the drawing
    exit: str = ""
    entry: str = ""
    far: str = ""
    exit_read: bool = False  # `exit` has read occupied
    exit_clear: bool = False  # and then clear, and not occupied since
    # the tail has left: `exit` clear after occupied and the head in, at
    # whichever came last
    left: bool = False
    head_in: bool = False  # `entry` has read occupied, or `far` in its order
    tail_in: bool = False  # `entry` has then read clear
    at_far: bool = False  # `far` has read occupied in its order
    asked_back: bool = False  # a `withdraw_wanted` has named it

    def out_of_order(
        self, sensor: str, short_of_exit: bool, entry_unknown: bool
    ) -> bool:
        """Whether `sensor` reading `occupied` comes out of the order the
        train reaches this move's sensors: `entry` while the head is known to
        be short of `exit`, or `far` before the head is in, unless `entry`
        is on `state/unknown_sensors`."""
        return (sensor == self.entry and short_of_exit) or (
            sensor == self.far and not self.head_in and not entry_unknown
        )

    def read(
        self, sensor: str, occupied: bool, short_of_exit: bool, entry_unknown: bool
    ) -> "_Move":
        """This, with one sensor's changed level heard."""
        if sensor == self.exit:
            if occupied:
                return replace(self, exit_read=True, exit_clear=False)
            return replace(
                self,
                exit_clear=self.exit_read,
                left=self.left or (self.exit_read and self.head_in),
            )
        if occupied and self.out_of_order(sensor, short_of_exit, entry_unknown):
            return self
        left = self.left or (self.exit_clear and not self.head_in)
        if sensor == self.entry:
            if occupied:
                return replace(self, head_in=True, left=left)
            return replace(self, tail_in=self.tail_in or self.head_in)
        if sensor == self.far and occupied:
            return replace(self, head_in=True, at_far=True, left=left)
        return self

    def between(self, listed: frozenset[str]) -> bool:
        """Whether it lies between its grant and its `entry` clearing or its
        `far` reading occupied, `layout` having stopped no train with both those
        sensors on `state/unknown_sensors`."""
        return not (
            self.tail_in or self.at_far or (self.entry in listed and self.far in listed)
        )


@dataclass(frozen=True)
class _Came:
    """A block a move brought a train into (#1492): the move's entry and far
    sensors; whether the entry sensor has read clear since the head came
    in, which is the tail seen in; and whether the far sensor has read
    occupied as the head came in or since."""

    entry: str
    far: str
    tail_in: bool = False
    far_read: bool = False


def _held(payload: object) -> tuple[str, list[str]] | None:
    """The train and resources a `lock_granted` or `lock_released` names."""
    fields = _fields(payload)
    train, resources = fields.get("train"), _strings(fields.get("resources"))
    if not isinstance(train, str) or resources is None:
        return None
    return train, list(resources)


def _disputed(payload: object) -> list[str] | None:
    """The blocks a `state/disputed` value lists, or None for a value that is
    not that row: it has no `trains` (#1164)."""
    fields = _fields(payload)
    blocks = _strings(fields.get("blocks"))
    if blocks is None or "trains" in fields:
        return None
    return list(blocks)


def _leading_changed(before: object, after: object) -> frozenset[str]:
    """The trains whose leading end a `state/facing` value changes, `before`
    being the row it replaces: each train both name, with the other leading
    end."""
    led, leads = kept_leading(before) or {}, kept_leading(after) or {}
    return frozenset(
        train for train in led.keys() & leads.keys() if led[train] != leads[train]
    )


def _turned_at_rest(before: object, after: object) -> frozenset[str]:
    """The trains a `state/facing` value turns at rest, `before` being the
    row it replaces: the train's facing names the same block and the other
    run, and its leading end changes to the other value (#1509)."""
    old, new = kept_facing(before) or {}, kept_facing(after) or {}
    return frozenset(
        train
        for train in _leading_changed(before, after)
        if block_of(old[train]) == block_of(new[train])
        and {end_letter(old[train]), end_letter(new[train])} == set(FACINGS)
    )


class Record:
    """What the messages so far have said, kept by observing every one.

    It starts from the retained rows and keeps them as it hears them, so a
    `View` over `rows` is the bus as an observer of these messages saw it.
    The lock table, the placements and the crossing trains are the last
    allocation's, carried forward by every event that moves them, since the
    allocation follows the events of a sweep rather than leading them.
    What each sensor reads is folded from `state/settled/sensor`, each change
    taken against the moves that expect it, as the dispatcher takes it (#1171).

    Each reading that changes to `occupied` is judged as it is heard, by the
    rule the lock table judges it by (`explains`, #1492), and a sensor whose
    reading no train explained is kept on `unexplained` until it reads
    `clear` or a train is placed in its block. For that rule the record
    follows which blocks a move brought each train into (`came`): from the
    move's head coming in until the block is released, the train is placed or
    removed, or `without_sensors` changes. A train counts as placed in every
    other block it occupies. A reading heard before a `move_granted` and
    since the last quiet is one the dispatcher took after that grant, so the
    move explains it where it expects the sensor and its order allows the
    reading.

    A move takes a reading in the order its train reaches its sensors, as
    the lock table does (#1492). An `occupied` reading on the entry sensor is
    not the train while its head is known to be short of the exit sensor
    (`_short`), nor is one on the far sensor before the head is in, unless
    the entry sensor is on `state/unknown_sensors`. Such a reading changes
    nothing of the move and line 1 of `explains` does not hold for it. The
    tail has left the block a move leaves only once the head is in the next.

    A move `layout` takes back ends at its `move_withdrawn`: it is followed
    no more and explains no reading, and its train is no longer crossing.
    The record takes a `move_withdrawn` as the dispatcher does, where it
    names the train's newest move and that move's request was cancelled
    while it ran, or a `withdraw_wanted` has named that move (#1068, #1499).
    Any other is dropped.

    What `layout` writes is followed as well. A `wanted/traction` row names
    an address and not a train, so a nonzero speed on a car at rest, of a
    train no throttle holds, with a `move` for that train heard and not yet
    driven, is that move's start; the roster says which cars a train has. A
    car is at rest until a nonzero speed is written on it, and again from its
    next 0: under momentum a speed changes in steps, and a step of a train
    already running starts no move. A `move` heard for a running train that
    takes it on through the far end of the move it has begun is begun as it
    is heard, whoever drives the train, bar one waiting for a reported point.

    The raw report, `tc49/layout/sensor`, is followed too: per train with a
    move begun, whether the far sensor of that move has reported `occupied`
    since it began while a throttle held the train, or the head came in
    while that sensor read `occupied`, or that sensor's `occupied` stood with
    only a report from the entry sensor, which is no arrival (`at_far`). A nonzero speed written to
    one of the train's cars clears it, bar one written while a throttle holds
    the train, and so does the end of the move. A `move` heard and not yet
    driven counts the same from the far sensor's `occupied` report, and from
    the start where that sensor's last report was `occupied`, its level had
    not yet stood and a throttle held the train when the `move` was heard. A
    train no throttle holds at the report runs on until the level has stood.

    A `move` heard for a train ends what its cars are owed at a far sensor:
    `layout` gives the train its speed limit from the speed it has, or holds
    a move back out until the 0.
    """

    def __init__(
        self,
        layout: Layout,
        rows: Mapping[str, Payload] | None = None,
        roster: Roster | None = None,
    ):
        self.layout = layout
        self.roster = roster if roster is not None else Roster("", {})
        self.rows: dict[str, Payload] = {}
        self.readings: dict[str, bool] = {}  # sensor -> its last reading
        # sensors whose `occupied` no train explained as it was heard (#1492)
        self.unexplained: set[str] = set()
        # train -> block -> the move that brought it in, while it occupies it
        self.came: dict[str, dict[str, _Came]] = {}
        # sensor and level, each changed reading since the last quiet: one a
        # grant could have crossed (#1154)
        self.since: set[tuple[str, bool]] = set()
        # sensors whose first reading was heard since the last quiet
        self.first: set[str] = set()
        self.trains: dict[str, str] = {}
        self.occupied: dict[str, tuple[str, ...]] = {}  # the allocation's lists
        self.crossing: dict[str, str] = {}
        self.locks: dict[str, str] = {}
        self.residue: set[str] = set()  # what a removal left held, until released
        self.requests: dict[str, str] = {}  # id -> train, until it ends
        self.submitted: dict[str, str] = {}  # id -> train, as submitted, until it ends
        # trains a request to a start block rejected `unreachable` allows one
        # turn at rest, until that turn or the train's next request (#1672)
        self.unreachable: set[str] = set()
        self.listed: tuple[str, ...] = ()  # the last allocation's ids, in order
        self.routes: dict[str, tuple[str, ...]] = {}  # id -> route, once chosen
        self.moves: dict[str, list[_Move]] = {}  # train -> those expected, oldest first
        self.going: dict[str, _Going] = {}  # train -> its last grant, until there
        self.placing: dict[str, list[_Move]] = {}  # train -> its moves, while placed
        self.cancelled: set[str] = set()  # ids cancelled while a move ran
        self.turns: Counter[str] = Counter()  # facing changes a train is owed
        # `leading_end_wanted` heard for a train, less its leading end
        # changes that are no turn at rest
        self.fronts: Counter[str] = Counter()
        self.heard_occupied: set[str] = set()  # read so at the last quiet, and since
        self.overrun: set[str] = set()  # trains a reading crossed the grant of
        self.placed_over: dict[str, str] = {}  # a block left, to its holder
        self.awaited: dict[str, str] = {}  # end -> aspect a grant showed
        self.cut_wanted = False  # `power_wanted: off` since power changed
        self.drain_wanted = False  # `power_wanted: draining` likewise
        self.pressed: str | None = None  # the last `power_wanted` word, likewise
        self.granted: dict[str, tuple[str, str | None]] = {}  # train -> transit, aspect
        # transits an `align` named, not yet driven -> the position it asked
        # of each reported point (ADR-0097)
        self.aligned: dict[str, dict[str, str]] = {}
        self.commanded: dict[str, Command] = {}  # train -> a `move` not yet driven
        # train -> the transit and block of a `move` withdrawn before it came,
        # which `layout` drops when it does (#1080)
        self.withdrawn: dict[str, tuple[str, str]] = {}
        self.started: dict[str, _Started] = {}  # train -> the move driven, until in
        self.signs: dict[str, float] = {}  # addr -> its last nonzero speed, until 0
        self.resting: set[str] = set()  # addrs owed a 0 since `layout` came up
        self.starting: set[str] = set()  # topics owed an `off` since then
        self.cut = False  # the supply cut, until `power_wanted: on`
        self.removed: dict[str, str] = {}  # addr -> train taken off, owed a 0
        self.arrived: dict[str, str] = {}  # addr -> train at its sensor, owed a 0
        self.released: dict[str, str] = {}  # addr -> train let go of, owed a 0
        self.keeps: set[str] = set()  # trains let go of mid-move in automatic
        # train let go of mid-move in automatic while it ran the other way from
        # its move, until its next 0 or take -> whether its lever was at 0
        self.backing: dict[str, bool] = {}
        # sensors whose last report said `occupied`, until their level stands
        self.counting: set[str] = set()
        # the last level each sensor reported, `occupied` True, `unknown` aside
        self.last_said: dict[str, bool] = {}
        # trains whose `move`, heard and not yet driven, has had its far
        # sensor counting while a throttle held the train, with no nonzero
        # speed written to the train since, bar its throttle's
        self.stands: set[str] = set()
        # trains whose `move`, heard and not yet driven, goes back out while
        # their move under way ran: `layout` holds it until the arrival
        self.held_back: set[str] = set()
        # addrs at 0 at an `occupied` report from their train's far sensor, or
        # written 0 since, until `layout` gives the train a speed or its move
        # ends
        self.zeroed: set[str] = set()
        self.lies: dict[str, str] = {}  # addr -> where `device/point` says
        self.halted: set[str] = set()  # trains a wrong report stopped
        # train -> the speed the throttle that holds it last asked of it
        self.levers: dict[str, float] = {}
        self.without_sensors = False  # what `state/settings` last said that read
        self.point_gap = 0.0  # likewise; none asked until the row says one
        # block -> its length as `state/block_lengths` last said it that read
        self.lengths: dict[str, int] = {}
        self.moved: dict[str, float] = {}  # addr -> stamp of its last move
        # end -> the stamp of the `aspects` it left `stop` at, since the last
        # quiet
        self.left_stop: dict[str, float] = {}
        # train -> the last block of the route it completed without sensors,
        # until its placement, its removal or the next allocation (#1314)
        self.arrivals: dict[str, str] = {}
        for topic, payload in (rows or {}).items():
            self.rows[topic] = payload
            if topic == ALLOCATION:
                self._allocation(payload)
            elif topic == SETTINGS:
                self.without_sensors = said_without_sensors(payload) is True
                self.point_gap = said_point_gap(payload) or 0.0
            elif topic == BLOCK_LENGTHS:
                lengths = published_lengths(payload)
                self.lengths = {} if lengths is None else lengths
        # A lock is a placed train's or residue, so a train off the layout in
        # the rows it starts from holds only that.
        self.residue = {
            resource
            for resource, holder in self.locks.items()
            if holder not in self.trains
        }

    def disputed_blocks(self) -> frozenset[str]:
        """The blocks of the sensors whose `occupied` reading no train
        explained when it was heard (`explains`), each until the sensor reads
        `clear` or a train is placed in the block (#1492); and the blocks that
        read occupied where nothing explains a reading by the wider rule
        (`_accounts`): whatever explained the reading has ended. None on a
        railroad run without sensors, whose readings are ignored (#1314)."""
        if self.without_sensors:
            return frozenset()
        return frozenset(block_of(sensor) for sensor in self.unexplained) | {
            block for block in self._reading_occupied() if not self._accounts(block)
        }

    def _restored(self, block: str) -> bool:
        """Line 6 of `explains`: `block` is left held by a removal, or is at
        either end of the transit a restored crossing names."""
        if block in self.residue:
            return True
        for train, transit in self.crossing.items():
            if not self.moves.get(train):
                connection, _, name = transit.partition(".")
                held = self.layout.connections.get(connection)
                if held is not None and block in (
                    block_of(end) for end in held.transits.get(name, ())
                ):
                    return True
        return False

    def _occupying(self, block: str) -> list[str]:
        """The trains that occupy `block`."""
        return [
            train
            for train, standing in self.trains.items()
            if block == standing
            or block in self.occupied.get(train, ())
            or block in self.came.get(train, {})
        ]

    def _accounts(self, block: str) -> bool:
        """Whether a train explains a reading in `block` by the wider rule of
        `explains`: line 6 holds, a train occupies `block`, or a train is
        followed on a move into it."""
        return (
            self._restored(block)
            or bool(self._occupying(block))
            or any(
                move.into == block for moves in self.moves.values() for move in moves
            )
        )

    def explains(self, sensor: str) -> bool:
        """Whether a train explains `sensor`, of block B, reading `occupied`,
        as the record stands when the reading is heard (#1492). One of these
        has to hold:

        1. a move still followed expects the sensor, as its exit, entry or
           far sensor, and the order the train reaches them in allows the
           reading (`_Move.out_of_order`). The exit sensor counts only while
           the train occupies the block it leaves;
        2. `state/taken` names a train that occupies B;
        3. a train occupies B, a move brought it in, and the sensor is that
           move's far sensor;
        4. a train occupies B, a move brought it in, the sensor is that
           move's entry sensor, and the train's tail has not been seen in;
        5. a train occupies B and no move brought it in: it counts as placed
           there, and explains both sensors;
        6. B is left held by a removal, or is at either end of the transit a
           restored crossing names.

        Two readings are judged by a wider rule, as the lock table judges
        them: the first one heard for a sensor, and one heard while
        `state/unknown_sensors` lists the sensor. By it line 6 holds, and any
        train that occupies B, or is followed on a move into it, explains the
        reading, whatever the order of that move's sensors (`_accounts`)."""
        block = block_of(sensor)
        listed = unknown_sensors(self.rows.get(UNKNOWN_SENSORS)) or frozenset()
        if sensor in listed or sensor not in self.readings:
            return self._accounts(block)
        if self._restored(block):
            return True
        occupying = self._occupying(block)
        if any(
            sensor in (move.exit, move.entry, move.far)
            and (sensor != move.exit or train in occupying)
            and not move.out_of_order(
                sensor, self._short(train, move), move.entry in listed
            )
            for train, moves in self.moves.items()
            for move in _still_followed(moves)
        ):
            return True
        throttled = taken(self.rows.get(TAKEN))
        for train in occupying:
            came = self.came.get(train, {}).get(block)
            if (
                train in throttled
                or came is None
                or sensor == came.far
                or (sensor == came.entry and not came.tail_in)
            ):
                return True
        return False

    def _short(self, train: str, move: _Move) -> bool:
        """Whether the head of `train` is known to be short of the exit
        sensor of `move` (#1492): a move brought the train into the block
        `move` leaves through that block's other end, and that move's far
        sensor, which is this one's exit sensor, has not read occupied as
        the head came in or since and is not on `state/unknown_sensors`."""
        came = self.came.get(train, {}).get(move.origin or "")
        listed = unknown_sensors(self.rows.get(UNKNOWN_SENSORS)) or frozenset()
        return (
            came is not None
            and came.far == move.exit
            and not came.far_read
            and move.exit not in listed
        )

    def _brought(self, train: str, before: _Move, now: _Move) -> None:
        """What one move's progress says of the block it brought `train`
        into: the head in makes it one, its far sensor read where it reads
        occupied then, and the tail in is kept with it."""
        if now.head_in and not before.head_in:
            self.came.setdefault(train, {})[now.into] = _Came(
                now.entry, now.far, far_read=self.readings.get(now.far) is True
            )
        came = self.came.get(train, {}).get(now.into)
        if (
            now.tail_in
            and not before.tail_in
            and came is not None
            and came.entry == now.entry
        ):
            self.came[train][now.into] = replace(came, tail_in=True)

    def _reading_occupied(self) -> frozenset[str]:
        """The blocks either of whose sensors last read occupied."""
        return frozenset(
            block_of(sensor) for sensor, occupied in self.readings.items() if occupied
        )

    def observe(self, topic: str, payload: Payload) -> None:
        if topic == QUIET:
            self.heard_occupied = set(self._reading_occupied())
            self.since.clear()
            self.first.clear()
            self.left_stop.clear()
        elif topic == ALLOCATION:
            self._allocation(payload)
        elif topic == ROUTE_CHOSEN:
            found = chosen(payload)
            if found is not None:
                self.routes.setdefault(found.id, found.route)
        elif topic == MOVE_GRANTED:
            self._granted(payload)
        elif topic == LOCK_GRANTED:
            held = _held(payload)
            if held is not None:
                self.locks.update(dict.fromkeys(held[1], held[0]))
        elif topic == LOCK_RELEASED:
            self._released(payload)
        elif topic == TRAIN_PLACED:
            self._placed(payload)
        elif topic == TRAIN_REMOVED:
            train = named_train(payload)
            if train is not None:
                # What it gave up went in `lock_released` ahead of this.
                self.residue.update(
                    resource
                    for resource, holder in self.locks.items()
                    if holder == train
                )
                self.trains.pop(train, None)
                self.crossing.pop(train, None)
                self.occupied.pop(train, None)
                self.moves.pop(train, None)
                self.came.pop(train, None)
                self.placing.pop(train, None)
                self.commanded.pop(train, None)
                self.withdrawn.pop(train, None)
                self.started.pop(train, None)
                self.going.pop(train, None)
                self.keeps.discard(train)
                self.arrivals.pop(train, None)
                for addr, _orientation in _addresses(self.roster, train):
                    self.removed[addr] = train
        elif topic == PLACEMENT_WANTED:
            # A placement ends the train's moves by hand, not on their readings,
            # and one the dispatcher refuses leaves them running (#1062).
            wanted = placement(payload)
            if wanted is not None:
                moves = self.moves.pop(wanted.train, None)
                if moves is not None:
                    self.placing[wanted.train] = moves
        elif topic == PLACEMENT_REFUSED:
            train = named_train(payload)
            moves = None if train is None else self.placing.pop(train, None)
            if train is not None and moves is not None:
                self.moves[train] = moves
        elif topic == REQUEST_SUBMITTED:
            rid, train = readable_id(payload), named_train(payload)
            if rid is not None and train is not None:
                self.submitted[rid] = train
                self.unreachable.discard(train)
        elif topic in ENDED:
            if topic == REQUEST_COMPLETED and self.without_sensors:
                self._arrived(readable_id(payload))
            rid = readable_id(payload)
            train = self.submitted.get(rid) if rid is not None else None
            if (
                topic == REQUEST_REJECTED
                and train is not None
                and rejected_for(payload) == Reason.UNREACHABLE
                and rid in positioning_requests(self.rows.get(TIMETABLE))
            ):
                self.unreachable.add(train)
            self._ended(rid)
        elif topic == WITHDRAW_WANTED:
            # The dispatcher asks `layout` to take back the train's newest
            # move: for a cancel, or for an unexplained reading ahead of a
            # train whose head is short of its exit sensor (#1499).
            withdrawn = withdrawal(payload)
            moves = None if withdrawn is None else self.moves.get(withdrawn.train)
            if (
                withdrawn is not None
                and moves
                and moves[-1].transit == withdrawn.transit
                and moves[-1].into == withdrawn.into
            ):
                self.moves[withdrawn.train] = [
                    *moves[:-1],
                    replace(moves[-1], asked_back=True),
                ]
        elif topic == MOVE_WITHDRAWN:
            # `layout` took back a move of a cancelled request, or one the
            # dispatcher asked back, so it ends on that answer and not on its
            # readings, and its train is no longer crossing (#1068, #1499).
            # One whose head is in is outstanding no more, and the dispatcher
            # drops the answer. One taken back before its `move` came drops
            # that `move` when it does, as `layout` drops it (#1080). One
            # `layout` had begun was taken back from a running train short of
            # its block's far sensor: the train runs on to that sensor, its
            # head in the block, under way and owing its stop there (#1495).
            withdrawn = withdrawal(payload)
            moves = None if withdrawn is None else self.moves.get(withdrawn.train)
            move = moves[-1] if moves else None
            if (
                withdrawn is not None
                and move is not None
                and move.transit == withdrawn.transit
                and move.into == withdrawn.into
                and not move.head_in
                and (move.id in self.cancelled or move.asked_back)
            ):
                train = withdrawn.train
                self.moves[train] = self.moves[train][:-1]
                self.crossing.pop(train, None)
                commanded = self.commanded.pop(train, None)
                started = self.started.pop(train, None)
                begun = started is not None and started.into == withdrawn.into
                if not begun and (
                    commanded is None or commanded.transit_id != withdrawn.transit
                ):
                    self.withdrawn[train] = (withdrawn.transit, withdrawn.into)
                self.going.pop(train, None)
                ends = transit_ends(self.layout, withdrawn.into, withdrawn.transit)
                if started is not None and begun and ends is not None:
                    going = _Going(ends[1], head_in=True)
                    self.going[train] = going
                    self.started[train] = _Started(
                        block_of(ends[1]), going, started.signs
                    )
        elif topic == CANCEL_WANTED:
            rid = readable_id(payload)
            if any(move.id == rid for moves in self.moves.values() for move in moves):
                self.cancelled.add(cast(str, rid))
        elif topic == REVERSAL_WANTED:
            train = named_train(payload)
            if train is not None:
                self.turns[train] += 1
        elif topic == LEADING_END_WANTED:
            train = named_train(payload)
            if train is not None:
                self.fronts[train] += 1
        elif topic == FACING:
            before = self.rows.get(FACING)
            old = kept_facing(before) or {}
            new = kept_facing(payload) or {}
            turned = _turned_at_rest(before, payload)
            self.unreachable -= turned
            for train in _leading_changed(before, payload) - turned:
                if self.fronts[train] > 0:
                    self.fronts[train] -= 1
            for train in old.keys() & new.keys():
                if train in turned and self.turns_out(train):
                    # The grant still owes the facing change of the arrival.
                    continue
                if old[train] != new[train] and self.turns[train] > 0:
                    self.turns[train] -= 1
        elif topic == ASPECTS:
            self.awaited.clear()
            self._left_stop(payload)
        elif topic == POWER_WANTED:
            wanted = wanted_power(payload)
            self.pressed = wanted or self.pressed
            if wanted == OFF:
                self.cut_wanted = True
                self.keeps.clear()
            elif wanted == DRAINING:
                self.drain_wanted = True
            elif wanted == ON:
                self.cut = False
        elif topic == POWER:
            self.cut = self.cuts(payload) or (self.cut and power(payload) == OFF)
            self.cut_wanted = self.drain_wanted = False
            self.pressed = None
            self.starting.discard(POWER)
        elif topic == ALIGN:
            aligning = alignment(payload)
            if aligning is not None and aligning.transit_id is not None:
                asked: dict[str, str] = {}
                for each in aligning.points:
                    asked.setdefault(each.addr, each.position)
                self.aligned[aligning.transit_id] = {
                    each.addr: asked[each.addr]
                    for each in aligning.points
                    if each.reported
                }
        elif topic == MOVE:
            self._commanded(payload)
        elif topic == RAILROAD and payload != self.rows.get(RAILROAD):
            # A value the record already holds is the retained row handed to
            # a late subscriber, and not `layout` coming up.
            self.resting = {
                addr for addr, speed in _traction(self.rows).items() if speed != 0.0
            }
            self.starting = {POWER, WANTED_TRACK}
        elif topic == WANTED_TRACK:
            self.starting.discard(WANTED_TRACK)
        elif topic == TAKEN:
            self._let_go(payload)
        elif topic == THROTTLE_WANTED:
            turned = wanted_throttle(payload)
            holders = taken(self.rows.get(TAKEN))
            if turned is not None and holders.get(turned.train) == turned.throttle:
                self.levers[turned.train] = turned.speed
        elif topic == SENSOR:
            self._report(payload)
        elif topic == UNKNOWN_SENSORS:
            self._over(unknown_sensors(payload) or frozenset())
        elif topic == SETTINGS:
            self._settings(payload)
        elif topic == BLOCK_LENGTHS:
            lengths = published_lengths(payload)
            if lengths is not None:
                self.lengths = lengths
        elif (split := split_device(topic)) is not None and split[0] == DEVICE_POINT:
            self._lies(split[1], payload)
        elif split is not None and split[0] == SETTLED_SENSOR:
            self._sensor(split[1], payload)
        elif split is not None and split[0] == WANTED_POINT:
            self._point(split[1], topic, payload)
        elif (written := _written(topic, payload)) is not None:
            self._wrote(*written)
        if is_state_topic(topic):
            self.rows[topic] = payload

    def _allocation(self, payload: object) -> None:
        kept = kept_allocation(payload)
        if kept is not None:
            self.trains, self.crossing = dict(kept.trains), dict(kept.crossing)
            self.occupied = dict(kept.occupied)
        self.locks = _locks_in(payload)
        listed = _requests_in(payload)
        self.requests = {request.id: request.train for request in listed}
        self.listed = tuple(request.id for request in listed)
        self.routes = {
            request.id: request.route or self.routes[request.id]
            for request in listed
            if request.route is not None or request.id in self.routes
        }
        self.placed_over.clear()
        self.arrivals.clear()

    def _left_stop(self, payload: object) -> None:
        """An `aspects`: each end it shows as anything but `stop` that the row
        before showed at `stop` left it at this row's stamp (#1427)."""
        at = stamp(payload)
        if at is None:
            return
        old = shown_aspects(self.rows.get(ASPECTS)) or {}
        for end, aspect in (shown_aspects(payload) or {}).items():
            if aspect != Aspect.STOP and old.get(end, Aspect.STOP) == Aspect.STOP:
                self.left_stop.setdefault(end, at)

    def _point(self, addr: str, topic: str, payload: object) -> None:
        """A `wanted/point`: one at another position than the row showed
        moves the point at its stamp, and one at the same position moves
        nothing (#1427)."""
        position, at = desired_position(payload), stamp(payload)
        if (
            position is not None
            and at is not None
            and position != desired_position(self.rows.get(topic))
        ):
            self.moved[addr] = at

    def _settings(self, payload: object) -> None:
        """A `state/settings`: a `point_gap` or `without_sensors` that reads
        is the value held, and one that does not leaves it. A change of
        `without_sensors` ends every request, so the dispatcher follows no
        move any more, and every train counts as placed in what it occupies;
        what `layout` drives is kept (#1314)."""
        gap = said_point_gap(payload)
        if gap is not None:
            self.point_gap = gap
        said = said_without_sensors(payload)
        if said is None or said == self.without_sensors:
            return
        self.without_sensors = said
        self.moves.clear()
        self.came.clear()
        self.placing.clear()
        self.cancelled.clear()

    def _read(self, sensor: str, occupied: bool) -> None:
        """A reading, which changes something only where it changes the level
        (BUS.md, a consumer treats an equal level as a repeat). One that
        changes to `occupied` is judged before any move takes it, and is kept
        with each block a move brought a train into whose far sensor it is
        on. The moves a placement not yet answered holds take it too, so a
        refused placement gives them back with it."""
        if self.readings.get(sensor) == occupied:
            return
        self.unexplained.discard(sensor)
        if occupied and not self.explains(sensor):
            self.unexplained.add(sensor)
        if sensor not in self.readings:
            self.first.add(sensor)
        self.readings[sensor] = occupied
        self.since.add((sensor, occupied))
        self.heard_occupied &= self._reading_occupied()
        listed = unknown_sensors(self.rows.get(UNKNOWN_SENSORS)) or frozenset()
        for held in (self.moves, self.placing):
            for train, moves in held.items():
                heard = [
                    move.read(
                        sensor, occupied, self._short(train, move), move.entry in listed
                    )
                    for move in moves
                ]
                for before, now in zip(moves, heard):
                    self._brought(train, before, now)
                held[train] = heard
        if occupied:
            for blocks in self.came.values():
                for block, came in blocks.items():
                    if came.far == sensor:
                        blocks[block] = replace(came, far_read=True)

    def _sensor(self, end: str, payload: object) -> None:
        """A sensor's settled level (#1168): how far each move has come, and
        the far sensor's being occupied is the arrival, where `layout` stops
        the train. A car at 0 since the sensor's `occupied` report and running
        now was driven on by its throttle, and is owed nothing (`zeroed`). A
        further move replaces `started`, so nothing is owed for the block it
        passed through (#1169).

        A move still waiting to start whose head is in its block has begun,
        whoever was driving: no speed written from here is its start, the train
        being past its near end (a train a throttle held, then released). Bar
        one waiting for a reported point, which `layout` has not started however
        far a person ran the train (ADR-0097, decision 6, #1170), until the
        point reports (`_lies`)."""
        level = detected(payload)
        if level == UNKNOWN:
            return
        self.counting.discard(end)
        occupied = level == OCCUPIED
        self._read(end, occupied)
        for train, commanded in list(self.commanded.items()):
            ends = transit_ends(self.layout, commanded.into, commanded.transit_id)
            if (
                occupied
                and ends is not None
                and ends[0] == end
                and not self._reverses(train, commanded)
                and not self.waits(train)
            ):
                self._begun(train, commanded)
        listed = unknown_sensors(self.rows.get(UNKNOWN_SENSORS)) or frozenset()
        self.going = {
            train: going.read(end, occupied, listed)
            for train, going in self.going.items()
        }
        speeds = _traction(self.rows)
        for train, started in list(self.started.items()):
            going = started.going.read(end, occupied, listed)
            # The far level standing with only an entry report: no arrival,
            # and `layout` stops the train there (`_blocked`).
            blocked = (
                occupied and end == going.far and not going.reached and going.entry_said
            )
            self.started[train] = replace(
                started,
                going=going,
                reported=() if going.tail_in else started.reported,
                at_far=started.at_far or blocked,
            )
            if going.reached:
                for addr, _orientation in _addresses(self.roster, train):
                    driven_on = started.at_far and addr in self.zeroed
                    if speeds.get(addr, 0.0) != 0.0 and not driven_on:
                        self.arrived[addr] = train
                    self.zeroed.discard(addr)
        self._over(unknown_sensors(self.rows.get(UNKNOWN_SENSORS)) or frozenset())

    def _report(self, payload: object) -> None:
        """A sensor's report, before its level has stood: an `occupied` from
        the far sensor of a move begun, or heard and not yet driven, puts its
        train at that sensor where a throttle holds the train. A train no
        throttle holds runs on until the level has stood. An `occupied` from
        the entry sensor that brings the head in while the far sensor reads
        `occupied` puts the train there too (`_blocks`). One that repeats a
        level which has stood starts no count in `layout` and puts no train
        there, bar a sensor `state/unknown_sensors` lists."""
        level, end = detected(payload), reported_sensor(payload)
        if level == UNKNOWN or end is None:
            return
        self.last_said[end] = level == OCCUPIED
        if level != OCCUPIED:
            self.counting.discard(end)
            return
        self.going = {train: going.reported(end) for train, going in self.going.items()}
        self.started = {
            train: replace(started, going=started.going.reported(end))
            for train, started in self.started.items()
        }
        listed = unknown_sensors(self.rows.get(UNKNOWN_SENSORS)) or frozenset()
        if self.readings.get(end) is True and end not in listed:
            return
        self.counting.add(end)
        held = taken(self.rows.get(TAKEN))
        stopped = {
            train
            for train, started in self.started.items()
            if (started.far == end and train in held)
            or self._blocks(started, end, train in held)
        }
        self.started = {
            train: replace(started, at_far=started.at_far or train in stopped)
            for train, started in self.started.items()
        }
        heard = {
            train
            for train, commanded in self.commanded.items()
            if self._far(commanded) == end and train in held
        }
        self.stands |= heard
        for train in stopped | heard:
            self._at_0(train)

    def _blocks(self, started: _Started, end: str, held: bool) -> bool:
        """Whether an `occupied` report from `end` brings the head of this
        move in while its far sensor reads `occupied`, which is not this
        train (#1492): the entry sensor's report, its head not yet in and not
        known to be short of the sensor it leaves by. The far sensor reads
        `occupied` by its level that has stood, and for a train a throttle
        holds by the last level it reported, as `layout` reads it. `layout`
        stops the train there, and it stands until the far sensor's `clear`
        has stood."""
        going = started.going
        if held:
            occupied = self.last_said.get(going.far, self.readings.get(going.far))
        else:
            occupied = self.readings.get(going.far)
        return (
            end == opposite_end(going.far)
            and not going.head_in
            and going.exit is None
            and occupied is True
        )

    def _at_0(self, train: str) -> None:
        """The train's cars now at 0 kept as `zeroed`, its far sensor's last
        report being `occupied`."""
        speeds = _traction(self.rows)
        self.zeroed |= {
            addr
            for addr, _orientation in _addresses(self.roster, train)
            if speeds.get(addr, 0.0) == 0.0
        }

    def _far(self, commanded: Command) -> str | None:
        """The far sensor of the block this `move` enters, None where the
        drawing has no such transit."""
        ends = transit_ends(self.layout, commanded.into, commanded.transit_id)
        return None if ends is None else opposite_end(ends[0])

    def at_far(self, train: str) -> bool:
        """Whether the far sensor of the move the train has begun has reported
        `occupied` since it began while a throttle held the train, or the head
        came in while that sensor read `occupied` (`_blocks`), with no
        nonzero speed written to the train's cars since that report bar its
        throttle's. `layout` stops a held train there before the level has
        stood, and gives it no speed until the level has stood or the sensor
        has read `clear` for the clear hold. A `move` heard and not yet driven
        counts the same, from that report or from the start where the far
        sensor's `occupied` had not yet stood as it was heard and a throttle
        held the train."""
        started = self.started.get(train)
        if started is not None and started.at_far:
            return True
        return train in self.commanded and train in self.stands

    def _over(self, listed: frozenset[str]) -> None:
        """Every move that has now arrived forgotten, `listed` being what
        `state/unknown_sensors` says. One that ended with the whole train in
        a `centered` block is no longer `started`, and its `going` is kept
        until its far sensor settles `occupied` or the next grant, for what
        that grant knows of the head (`_Going.stopped_short`,
        `_ends_whole_in`, #1663)."""
        self.going = {
            train: going
            for train, going in self.going.items()
            if not going.over(listed)
        }
        self.started = {
            train: started
            for train, started in self.started.items()
            if not (started.going.over(listed) or started.going.stopped_short)
        }

    def _granted(self, payload: object) -> None:
        granted, rid = grant(payload), readable_id(payload)
        if granted is None or rid is None:
            return
        ends = transit_ends(self.layout, granted.into, granted.transit)
        # None is sent into a block with a sensor reading occupied, so a reading
        # that says so now was in flight when the grant was made, and the
        # dispatcher hears it after: for this move too (#1154). Occupancy is
        # anonymous, so it takes the second for the head in and its picture runs
        # ahead of the steel: what the picture says of where this move starts is
        # not a judgement on `layout`, which drives from where the train is.
        crossed = granted.into in self._reading_occupied()
        moves = [move for move in self.moves.get(granted.train, []) if not move.at_far]
        move = self._followed(rid, granted, ends)
        self.moves[granted.train] = [*moves, move]
        self._brought(
            granted.train, _Move(rid, granted.transit, granted.into, None), move
        )
        # What the move explains of the readings it crossed: its exit sensor,
        # its entry sensor unless the head is known to be short of the exit
        # sensor, and its far sensor where the head is in. A sensor's first
        # reading is explained whatever the order (`explains`).
        self.unexplained -= {
            sensor
            for sensor, in_order in (
                (move.exit, True),
                (move.entry, not self._short(granted.train, move)),
                (move.far, move.head_in),
            )
            if (in_order or sensor in self.first) and (sensor, True) in self.since
        }
        if crossed:
            self.overrun.add(granted.train)
        else:
            self.overrun.discard(granted.train)
        self.granted[granted.train] = (granted.transit, granted_aspect(payload))
        self.crossing[granted.train] = granted.transit
        self.turns[granted.train] += 1
        if not self.under_way(granted.train):
            # Its last move ended, at a 0 or standing at its far sensor.
            self.keeps.discard(granted.train)
        if ends is None:
            self.going.pop(granted.train, None)
        else:
            self.going[granted.train] = self._going_into(granted.train, ends)
        aspect = granted_aspect(payload)
        if ends is not None and aspect is not None:
            shown = shown_aspects(self.rows.get(ASPECTS)) or {}
            if shown.get(ends[1], Aspect.STOP) != aspect:
                self.awaited[ends[1]] = aspect

    def _followed(
        self, rid: str, granted: Grant, ends: tuple[str, str] | None
    ) -> _Move:
        """The move a grant starts, with what the dispatcher may yet hear of the
        readings already heard: each one since the last quiet could have crossed
        this grant (#1154). They are taken in the order the train reaches the
        move's sensors: the exit sensor's clear, then the entry sensor, then
        the far sensor."""
        move = _Move(rid, granted.transit, granted.into, None)
        if ends is None:
            return move
        entry, leaving = ends
        move = replace(
            move,
            origin=block_of(leaving),
            exit=leaving,
            entry=entry,
            far=opposite_end(entry),
            exit_read=self.readings.get(leaving) is True,
            exit_clear=(leaving, False) in self.since,
        )
        short = self._short(granted.train, move)
        listed = unknown_sensors(self.rows.get(UNKNOWN_SENSORS)) or frozenset()
        for sensor in (entry, move.far):
            if self.readings.get(sensor) is True or (sensor, True) in self.since:
                move = move.read(sensor, True, short, entry in listed)
        if (entry, False) in self.since:
            move = move.read(entry, False, short, entry in listed)
        return move

    def _released(self, payload: object) -> None:
        held = _held(payload)
        if held is None:
            return
        train, resources = held
        for resource in resources:
            self.residue.discard(resource)
            if self.locks.get(resource) == train:
                del self.locks[resource]
            if self.placed_over.get(resource) == train:
                del self.placed_over[resource]
        if self.crossing.get(train) in resources:
            del self.crossing[train]
        for resource in resources:
            self.came.get(train, {}).pop(resource, None)
        moves = self.moves.get(train)
        if moves:
            self.moves[train] = _still_expected(moves, resources)

    def _placed(self, payload: object) -> None:
        placed = placement(payload)
        if placed is not None:
            self.withdrawn.pop(placed.train, None)
            self.arrivals.pop(placed.train, None)
        if placed is None or placed.block is None:
            return
        self.started.pop(placed.train, None)
        self.going.pop(placed.train, None)
        train, block = placed.train, placed.block
        before = self.trains.get(train)
        if before is not None:
            holder = self.locks.get(before)
            if holder == train:
                del self.locks[before]
            elif holder is not None:
                self.placed_over[before] = holder
        self.locks[block] = train
        self.trains[train] = block
        self.occupied[train] = (block,)
        self.residue.discard(block)
        self.crossing.pop(train, None)
        self.moves.pop(train, None)
        self.came.pop(train, None)
        self.unexplained -= {
            sensor for sensor in self.unexplained if block_of(sensor) == block
        }
        self.placing.pop(train, None)
        self.turns[train] += 1

    def _arrived(self, rid: str | None) -> None:
        """A request completed without sensors: a person said its train is in
        its route's last block, where `train_placed` stands it next (#1314)."""
        train = None if rid is None else self.requests.get(rid)
        route = None if rid is None else self.routes.get(rid)
        if train is not None and route:
            self.arrivals[train] = route[-1]

    def _ended(self, rid: str | None) -> None:
        if rid is None:
            return
        self.requests.pop(rid, None)
        self.submitted.pop(rid, None)
        self.routes.pop(rid, None)
        self.cancelled.discard(rid)

    def cuts(self, payload: object) -> bool:
        """Whether this `state/power` is the supply cut: `off` with
        `power_wanted: off` or `draining` the last word pressed, or ending a
        drain. Not `off` after `on` was pressed, nor from `on` with nothing
        pressed: that is the hardware reading the supply off, which no person
        asked for."""
        if power(payload) != OFF or POWER not in self.rows:
            return False
        was = power(self.rows[POWER])
        if was == OFF or self.pressed == ON:
            return False
        return self.pressed in (OFF, DRAINING) or was == DRAINING

    def _lies(self, addr: str, payload: object) -> None:
        """A point saying where it lies: a position other than the one a
        move's `align` asked of it stops that train, which is then no longer
        kept running by a release (ADR-0097, decision 7). The move may have
        started. It may also be one heard and no longer waiting for its
        reported points, whose train a throttle holds before it left (#1644).
        The train stays halted until a new `move` for it is heard.

        The report a move waited for begins it where a person has already run
        the train's head in: `_sensor` left it for this, and no speed from
        `layout` will. A train this app drives is left alone, its speed write
        being the start (#1179)."""
        position = observed_position(payload)
        if position is None or self.lies.get(addr) == position:
            return
        let_through = {train for train in self.commanded if not self.waits(train)}
        self.lies[addr] = position
        for train in let_through:
            asked = self.aligned.get(self.commanded[train].transit_id, {})
            if asked.get(addr, position) != position:
                self.halted.add(train)
        for train, started in self.started.items():
            if any(
                each == addr and asked != position for each, asked in started.reported
            ):
                self.halted.add(train)
                self.keeps.discard(train)
        holders = taken(self.rows.get(TAKEN))
        for train, commanded in list(self.commanded.items()):
            ends = transit_ends(self.layout, commanded.into, commanded.transit_id)
            if (
                train in holders
                and ends is not None
                and self.readings.get(ends[0]) is True
                and not self._reverses(train, commanded)
                and not self.waits(train)
            ):
                self._begun(train, commanded)

    def waits(self, train: str) -> bool:
        """Whether the train's `move`, heard and not yet driven, waits for a
        reported point of its transit's `align` to report the position asked
        for (ADR-0097, decision 6)."""
        commanded = self.commanded.get(train)
        if commanded is None:
            return False
        asked = self.aligned.get(commanded.transit_id, {})
        return any(self.lies.get(addr) != position for addr, position in asked.items())

    def under_way(self, train: str) -> bool:
        """Whether the train has a move under way, by rule 11: from the grant
        until the far sensor settles occupied, or the entry sensor has settled
        occupied then clear with the far sensor on `state/unknown_sensors`, or
        the next move, placement or removal (#1169). A move that ends its
        train's request, into a `centered` block by a train shorter than it,
        ends when the entry sensor has settled occupied then clear
        (`_ends_whole_in`, #1663, #1681). A move `layout` had begun
        and took back leaves the train under way to the far sensor of the
        block it is in (#1495)."""
        going = self.going.get(train)
        return going is not None and not going.stopped_short

    def turns_out(self, train: str) -> bool:
        """Whether the scheduler turns `train` at rest for a move out of a
        terminal block: the nose of the facing it holds is at an end no
        transit leaves, and the move granted to it that is outstanding leaves
        by the other end of that block (#1509). A train is not turned on its
        arrival there (#1518)."""
        facing = (kept_facing(self.rows.get(FACING)) or {}).get(train)
        going = self.going.get(train)
        if facing is None or end_letter(facing) not in FACINGS or going is None:
            return False
        tail, nose = facing_ends(facing)
        return not self.layout.transits_at(nose) and opposite_end(going.far) in {
            across for _, across in self.layout.transits_at(tail)
        }

    def starts(self, addr: str) -> list[tuple[str, Command]]:
        """The moves a nonzero speed on `addr` starts: each `move` heard and
        not yet driven, of a train no throttle holds whose cars carry `addr`,
        bar one held for reversing, a change of speed at an entry sensor not
        being its start
        (#1169). None where the car is not at rest: a nonzero speed has been
        written on it since its last 0, and a step of a train already running
        starts no move."""
        if addr in self.signs:
            return []
        holders = taken(self.rows.get(TAKEN))
        return [
            (train, commanded)
            for train, commanded in sorted(self.commanded.items())
            if train not in holders
            and any(each == addr for each, _ in _addresses(self.roster, train))
            and not self._reverses(train, commanded)
        ]

    def _reverses(self, train: str, commanded: Command) -> bool:
        """Whether this move goes back out by the end the train's move still
        under way came in at, which `layout` holds until that one arrives. Bar
        a train standing at its far sensor (`at_far`) as the move is heard: it
        has stopped, and the move is acted on at once. One heard while the
        train ran stays held after a stop at that sensor (`held_back`)."""
        started = self.started.get(train)
        ends = transit_ends(self.layout, commanded.into, commanded.transit_id)
        return (
            started is not None
            and (train in self.held_back or not started.at_far)
            and ends is not None
            and ends[1] == opposite_end(started.far)
        )

    def _backs(self, train: str) -> bool:
        """Whether the train runs the other way from its move under way."""
        commanded, started = self.commanded.get(train), self.started.get(train)
        signs = None if started is None else started.signs
        if commanded is not None:
            ends = transit_ends(self.layout, commanded.into, commanded.transit_id)
            signs = None if ends is None else self.composed(train, ends[1])
        return any(
            addr in self.signs and (self.signs[addr] > 0.0) != (sign > 0.0)
            for addr, sign in (signs or {}).items()
        )

    def composed(self, train: str, near: str) -> dict[str, float] | None:
        """The sign each addressed car of `train` is given by a move departing
        through `near`: positive where the movement is head first and the car
        `forward`, or rear first and `reverse` (ADR-0052). The movement is
        head first where the move is nose-first and the train's leading end is
        `head`, or propelled and `rear` (#1509). None where the facing does
        not name the block departed (ADR-0095)."""
        row = self.rows.get(FACING)
        facing = (kept_facing(row) or {}).get(train)
        if (
            facing is None
            or end_letter(facing) not in FACINGS
            or block_of(facing) != block_of(near)
        ):
            return None
        nose_first = facing_ends(facing)[1] == near
        head_first = nose_first == ((kept_leading(row) or {})[train] == HEAD)
        return {
            addr: 1.0 if (orientation == FORWARD) == head_first else -1.0
            for addr, orientation in _addresses(self.roster, train)
        }

    def _commanded(self, payload: object) -> None:
        commanded = command(payload)
        if commanded is None:
            return
        withdrawn = self.withdrawn.pop(commanded.train, None)
        if withdrawn == (commanded.transit_id, commanded.into):
            return
        self.resting.clear()
        for addr, _orientation in _addresses(self.roster, commanded.train):
            self.arrived.pop(addr, None)
        self.granted.pop(commanded.train, None)
        self.halted.discard(commanded.train)
        self.commanded[commanded.train] = commanded
        going = self.going.get(commanded.train)
        if going is not None and going.far == self._far(commanded):
            self.going[commanded.train] = replace(
                going, centered=self._ends_whole_in(commanded)
            )
        self.held_back.discard(commanded.train)
        if self._reverses(commanded.train, commanded):
            self.held_back.add(commanded.train)
        if self._far(commanded) in self.counting and commanded.train in taken(
            self.rows.get(TAKEN)
        ):
            self.stands.add(commanded.train)
            self._at_0(commanded.train)
        else:
            self.stands.discard(commanded.train)
        if self._onward(commanded.train, commanded):
            self._begun(commanded.train, commanded)

    def _onward(self, train: str, commanded: Command) -> bool:
        """Whether this `move`, as it is heard, carries a running train on
        through the far end of the move it has begun. `layout` acts on it at
        once, whoever drives the train, and changes the train's speed from the
        one it has. Bar a move waiting for a reported point (`waits`)."""
        started = self.started.get(train)
        ends = transit_ends(self.layout, commanded.into, commanded.transit_id)
        return (
            started is not None
            and ends is not None
            and ends[1] == started.far
            and any(addr in self.signs for addr, _ in _addresses(self.roster, train))
            and not self.waits(train)
        )

    def _wrote(self, addr: str, speed: float) -> None:
        """A speed `layout` wrote on `addr`: whatever stop it owed is written,
        and a nonzero one starts each move it is the start of. A 0 ends a
        train's being kept running by a release, bar one at its far sensor,
        which is kept running again from the next nonzero speed. A nonzero
        one ends a train's standing at its far sensor (`at_far`), bar a train
        a throttle holds: that speed is the person's, and `layout` stops the
        train no second time for that sensor."""
        for owed in (self.removed, self.released, self.arrived):
            owed.pop(addr, None)
        self.resting.discard(addr)
        carried = {
            train
            for train in self.started.keys() | self.commanded.keys()
            if any(each == addr for each, _ in _addresses(self.roster, train))
        }
        if speed == 0.0:
            if any(self.at_far(train) for train in carried):
                self.zeroed.add(addr)
            self.signs.pop(addr, None)
            for train in carried:
                self.backing.pop(train, None)
            self.keeps -= {
                train
                for train in self.keeps
                if any(each == addr for each, _ in _addresses(self.roster, train))
                and not self.at_far(train)
            }
            return
        starts = self.starts(addr)
        self.signs[addr] = speed
        given = carried - taken(self.rows.get(TAKEN)).keys()
        if given or not carried:
            self.zeroed.discard(addr)
        self.started = {
            train: replace(started, at_far=False) if train in given else started
            for train, started in self.started.items()
        }
        self.stands -= given
        for train, commanded in starts:
            self._begun(train, commanded)

    def _going_into(self, train: str, ends: tuple[str, str]) -> _Going:
        """A move over `ends` that has come nowhere yet. Its head is known to
        be short of `ends[1]` where the train's move before ends at that
        sensor, which has neither read nor reported `occupied` (#1492). It
        ends at its far sensor until its `move` says otherwise
        (`_ends_whole_in`)."""
        started = self.started.get(train)
        before = self.going.get(train) or (None if started is None else started.going)
        short = (
            before is not None
            and before.far == ends[1]
            and not (before.reached or before.far_said)
        )
        return _Going(opposite_end(ends[0]), exit=ends[1] if short else None)

    def _ends_whole_in(self, commanded: Command) -> bool:
        """Whether this `move` ends with the whole train in: it says the
        train's request ends in the block it enters (`last`), that block is
        `centered`, and the roster names the train, shorter than the block
        (#1663, #1681). Every other move ends at its far sensor. The block's
        length is the one `state/block_lengths` last gave it, and the
        drawing's where that row does not name it, as `layout` takes it
        (#1899)."""
        made_up = self.roster.trains.get(commanded.train)
        return commanded.last and self.layout.stops_centered(
            commanded.into,
            None if made_up is None else made_up.length,
            self.lengths.get(commanded.into, self.layout.blocks.get(commanded.into, 0)),
        )

    def _begun(self, train: str, commanded: Command) -> None:
        """The move is `layout`'s to finish from here, so it owes its stop at
        its far sensor, and its reported points are checked until its tail is
        in (ADR-0097)."""
        del self.commanded[train]
        asked = self.aligned.pop(commanded.transit_id, {})
        if train not in self.stands:
            self.zeroed -= {addr for addr, _ in _addresses(self.roster, train)}
        ends = transit_ends(self.layout, commanded.into, commanded.transit_id)
        if ends is None:
            self.started.pop(train, None)
            return
        signs = self.composed(train, ends[1])
        going = self.going.get(train)
        if going is None or going.far != opposite_end(ends[0]):
            going = replace(
                self._going_into(train, ends),
                centered=self._ends_whole_in(commanded),
            )
        self.started[train] = _Started(
            commanded.into,
            going,
            signs or {},
            () if going.tail_in else tuple(asked.items()),
            train in self.stands,
        )

    def _let_go(self, payload: object) -> None:
        """A `state/taken`: each train it no longer names was let go of, and
        in `automatic` is owed a 0 unless it is mid-move over live rails, when
        it keeps running (ADR-0081, ADR-0083). Not mid-move is a move waiting
        for a reported point. It is also a train that stands after a wrong
        report stopped it (`_lies`): one whose move had started, and one a
        throttle held after its move was let through and before it left
        (ADR-0097, #1644). A train still slowing to its lever's `0` counts as
        standing there, as `layout` takes it (#1909)."""
        before, after = taken(self.rows.get(TAKEN)), taken(payload)
        levers = self.levers
        self.levers = {
            train: speed
            for train, speed in levers.items()
            if after.get(train) == before.get(train)
        }
        self.keeps -= after.keys()
        for train in after:
            self.backing.pop(train, None)
        if driving(self.rows.get(DRIVING)) != AUTOMATIC:
            return
        live = power(self.rows.get(POWER)) != OFF
        for train in sorted(before.keys() - after.keys()):
            addrs = [addr for addr, _orientation in _addresses(self.roster, train)]
            speeds = _traction(self.rows)
            standing = levers.get(train) == 0.0 or not any(
                speeds.get(addr, 0.0) != 0.0 for addr in addrs
            )
            if (
                addrs
                and live
                and self.under_way(train)
                and not self.waits(train)
                and not (train in self.halted and standing)
            ):
                self.keeps.add(train)
                if self._backs(train):
                    self.backing[train] = levers.get(train) == 0.0
            else:
                self.released.update(dict.fromkeys(addrs, train))


def _still_followed(moves: list[_Move]) -> list[_Move]:
    """Those of a train's moves the dispatcher still follows: the ones newer
    than the last whose tail has been seen in, which it drops with every
    older one as that reading comes."""
    last = max((i for i, move in enumerate(moves) if move.tail_in), default=-1)
    return moves[last + 1 :]


def _still_expected(moves: list[_Move], released: list[str]) -> list[_Move]:
    """A train's moves after a release: a transit given up takes its move and
    those older with it, and a block given up the moves older than the one out
    of it that came into it."""
    last = max(
        (i for i, move in enumerate(moves) if move.transit in released), default=-1
    )
    kept = moves[last + 1 :]
    leaving = max(
        (i for i, move in enumerate(kept) if move.origin in released), default=-1
    )
    return [
        move
        for i, move in enumerate(kept)
        if not (i < leaving and move.into in released)
    ]


@dataclass(frozen=True)
class HistoryInvariant:
    adr: str
    states: str
    reads: tuple[str, ...]
    # Called on each message, before `Record.observe`, and with `QUIET`.
    breaches: Callable[[Record, View, str, Payload], list[str]]


def _owed(owed: Mapping[str, str], why: str) -> list[str]:
    """One line per train with cars still owed a 0, which `why`."""
    trains: dict[str, list[str]] = {}
    for addr, train in sorted(owed.items()):
        trains.setdefault(train, []).append(addr)
    return [
        f"{train} {why} and {addrs} were never written 0"
        for train, addrs in sorted(trains.items())
    ]


# -- the history invariants ---------------------------------------------------


def adr_0002_route_is_fixed(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """Once a request has a route, the route does not change until the
    request ends
    ([ADR-0002](../../../docs/adr/0002-fixed-route-per-request.md))."""
    stated: list[tuple[str, tuple[str, ...]]] = []
    if topic == ROUTE_CHOSEN:
        found = chosen(payload)
        if found is not None:
            stated.append((found.id, found.route))
    elif topic == ALLOCATION:
        stated = [
            (request.id, request.route)
            for request in _requests_in(payload)
            if request.route is not None
        ]
    return [
        f"{rid} was routed {list(record.routes[rid])} and is now {list(route)}"
        for rid, route in stated
        if record.routes.get(rid, route) != route
    ]


def adr_0019_facing_turns_on_a_move(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """A train's facing changes only when it makes a move, is turned at rest
    or is placed, never when a route is chosen
    ([ADR-0019](../../../docs/adr/0019-facing-is-scheduler-state.md)).

    A train is turned at rest by a `reversal_wanted` gesture or by a
    turn-round entry of the loaded timetable. The scheduler applies such an
    entry with no gesture (#1353). So a facing change is also allowed for a
    train where the last `tc49/schedule/state/timetable` row reads `running`
    and lists a turn-round entry for that train as `later` or `held`. The
    facing row is published before the row that lists the entry as `ended`.
    While such an entry waits, any change of that train's facing is allowed.

    The scheduler also turns a train at rest itself, in three cases. A turn
    at rest is a facing row in which the train's facing names the same
    block and the other run, and its leading end changes to the other value.

    - Out of a terminal block (#1509): the nose of the facing the train held
      is at an end no transit leaves, and a move granted to the train out of
      that block by its other end is outstanding (`Record.turns_out`). The
      grant still allows the facing change of the arrival. The grant of the
      move into the block allows no turn (#1518).
    - In a timetable start block (#1509): the last
      `tc49/schedule/state/timetable` row records the new facing for the
      train at its start block. That is `stop.trains` where the row has
      `stop`, and the row's `trains` otherwise (`recorded_starts`, #1672).
    - After a `tc49/dispatch/request_rejected` with reason `unreachable`, for
      a request the last timetable row lists in `positioning`: one turn at
      rest of the request's train, read off its
      `tc49/dispatch/request_submitted` (#1672). The allowance ends with that
      turn, and when a request is next submitted for the train.
    """
    if topic != FACING:
        return []
    old = kept_facing(record.rows.get(FACING)) or {}
    new = kept_facing(payload) or {}
    turning = awaited_turns(record.rows.get(TIMETABLE))
    starts = recorded_starts(record.rows.get(TIMETABLE))
    turned = _turned_at_rest(record.rows.get(FACING), payload)
    return [
        f"{train} turned from {old[train]} to {new[train]} with no move"
        for train in sorted(old.keys() & new.keys())
        if old[train] != new[train]
        and record.turns[train] == 0
        and train not in turning
        and not (
            train in turned
            and (
                record.turns_out(train)
                or starts.get(train) == new[train]
                or train in record.unreachable
            )
        )
    ]


def adr_0019_leading_end_changes_only_with_a_turn(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """A train's leading end changes only in a `state/facing` message that
    also turns the train at rest, or after a `leading_end_wanted` naming the
    train. It never changes on a move (#1509). Named for
    [ADR-0019](../../../docs/adr/0019-facing-is-scheduler-state.md), as the
    facing rule is.

    Read of each train the row named before the message and names after it.
    A train the row did not name before gains a leading end with its facing,
    and is not judged. A turn at rest is a message in which the train's facing
    names the same block and the other run. Each `leading_end_wanted` allows
    one change (`Record.fronts`). A message that moves the train's facing to
    another block and changes its leading end is a breach, whatever was heard.
    """
    if topic != FACING:
        return []
    before = record.rows.get(FACING)
    old, new = kept_facing(before) or {}, kept_facing(payload) or {}
    led, leads = kept_leading(before) or {}, kept_leading(payload) or {}
    turned = _turned_at_rest(before, payload)
    lines: list[str] = []
    for train in sorted(_leading_changed(before, payload) - turned):
        changed = f"{train}'s leading end changed from {led[train]} to {leads[train]}"
        if block_of(old[train]) != block_of(new[train]):
            lines.append(
                f"{changed} as its facing moved from {old[train]} to {new[train]}"
            )
        elif record.fronts[train] == 0:
            lines.append(f"{changed} with no turn at rest and no leading_end_wanted")
    return lines


def adr_0025_grant_shows_its_aspect(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """A grant's aspect equals the aspect `aspects` shows at the end the move
    leaves by
    ([ADR-0025](../../../docs/adr/0025-a-signal-is-what-the-dispatcher-tells-the-driver.md),
    with ADR-0093): the one already shown, or the next one shown."""
    if topic != ASPECTS:
        return []
    shown = shown_aspects(payload) or {}
    return [
        f"{end} shows {shown.get(end, Aspect.STOP)}, a grant from it {aspect}"
        for end, aspect in sorted(record.awaited.items())
        if shown.get(end, Aspect.STOP) != aspect
    ]


def adr_0025_move_follows_its_grant(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """Each `move` follows a grant that names the same train and transit,
    and a grant at `stop` gets no `move`
    ([ADR-0025](../../../docs/adr/0025-a-signal-is-what-the-dispatcher-tells-the-driver.md),
    #1664)."""
    commanded = command(payload) if topic == MOVE else None
    if commanded is None:
        return []
    train, transit = commanded.train, commanded.transit_id
    granted = record.granted.get(train)
    if granted is None or granted[0] != transit:
        return [f"{train} moves over {transit} with no grant for it"]
    if granted[1] == Aspect.STOP:
        return [f"{train} moves over {transit} on a grant at stop"]
    return []


def adr_0031_no_traction_before_align(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """No traction is written for a move before the `align` naming its
    transit
    ([ADR-0031](../../../docs/adr/0031-the-layout-carries-the-points-a-transit-needs.md)).
    Read of a train's start from rest (`Record.starts`)."""
    written = _written(topic, payload)
    if written is None or written[1] == 0.0:
        return []
    return [
        f"{train} driven over {commanded.transit_id} before an align named it"
        for train, commanded in record.starts(written[0])
        if commanded.transit_id not in record.aligned
    ]


def adr_0097_no_departure_before_the_report(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """No train is given a non-zero speed for a move across a transit while a
    reported point of that transit's `align` has not reported the position
    asked for
    ([ADR-0097](../../../docs/adr/0097-a-reported-point-lies-where-device-point-says-and-a-train-waits-for-it.md)).
    Read of a train's start from rest (`Record.starts`)."""
    written = _written(topic, payload)
    if written is None or written[1] == 0.0:
        return []
    lines: list[str] = []
    for train, commanded in record.starts(written[0]):
        asked = record.aligned.get(commanded.transit_id, {})
        for addr, position in sorted(asked.items()):
            lies = record.lies.get(addr)
            if lies != position:
                lines.append(
                    f"{train} driven over {commanded.transit_id} with point {addr}"
                    f" reporting {lies}, not {position}"
                )
    return lines


def adr_0047_no_grant_while_crossing(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """No `move_granted` for a train the allocation lists as crossing
    ([ADR-0047](../../../docs/adr/0047-the-dispatcher-grants-on-events-and-the-boundary-leaves-the-contract.md)).
    A train whose move `layout` took back is no longer crossing from that
    `move_withdrawn`, and its request, where it was not cancelled, is granted
    the move again (`Record`, #1499)."""
    granted = grant(payload) if topic == MOVE_GRANTED else None
    if granted is None or granted.train not in record.crossing:
        return []
    crossing = record.crossing[granted.train]
    return [f"{granted.train} granted {granted.transit} while crossing {crossing}"]


def adr_0047_traction_from_the_near_end(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """`layout` writes traction for a move only if the train stands at the
    transit's near end
    ([ADR-0047](../../../docs/adr/0047-the-dispatcher-grants-on-events-and-the-boundary-leaves-the-contract.md)).
    Read of a train's start from rest (`Record.starts`)."""
    written = _written(topic, payload)
    if written is None or written[1] == 0.0:
        return []
    lines: list[str] = []
    for train, commanded in record.starts(written[0]):
        if train in record.overrun:
            continue
        ends = transit_ends(view.layout, commanded.into, commanded.transit_id)
        near = None if ends is None else block_of(ends[1])
        standing = record.trains.get(train)
        if near is None or standing != near:
            lines.append(
                f"{train} driven over {commanded.transit_id} from {standing},"
                f" not its near end in {near}"
            )
    return lines


def adr_0048_disputed_lists_contradictions(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """`disputed` lists exactly the blocks with a sensor whose `occupied`
    reading no train explained when it came (`Record.explains`), a move
    explaining a reading only in the order its train reaches its sensors,
    each until
    that sensor reads `clear` or a train is placed in the block, and the
    blocks that read `occupied` where nothing explains a reading by the wider
    rule (`Record.disputed_blocks`), at every
    power value, and the row has no `trains` (#1154, #1164, #1492, amending
    [ADR-0048](../../../docs/adr/0048-an-unexplained-reading-holds-the-run.md)).
    A move `layout` took back explains no reading heard after its
    `move_withdrawn` (#1499).
    On a railroad run without sensors that is none: readings are ignored
    (#1314)."""
    if topic != QUIET or DISPUTED not in record.rows:
        return []
    listed = _disputed(record.rows[DISPUTED])
    if listed is None:
        return ["disputed cannot be read"]
    expected = sorted(record.disputed_blocks())
    if listed == expected:
        return []
    return [f"disputed lists {listed}, not {expected}"]


def adr_0049_placed_has_no_request(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """When `train_placed` or `train_removed` is published, the train has no
    request left in the allocation
    ([ADR-0049](../../../docs/adr/0049-a-request-ends-by-cancellation-as-well-as-by-arrival.md)).

    On a railroad run without sensors, "arrived" completes a request and then
    places its train in the route's last block, while a request chained after
    it is still listed and not started. So a `train_placed` naming the train
    and block of a `request_completed` since the last allocation leaves out
    that train's requests with no route (#1314)."""
    if topic not in (TRAIN_PLACED, TRAIN_REMOVED):
        return []
    train = named_train(payload)
    placed = placement(payload) if topic == TRAIN_PLACED else None
    arrived = (
        placed is not None
        and placed.block is not None
        and record.arrivals.get(placed.train) == placed.block
    )
    return [
        f"{train} is {topic.rsplit('_', 1)[-1]} with {rid} left"
        for rid, holder in sorted(record.requests.items())
        if holder == train and not (arrived and rid not in record.routes)
    ]


def adr_0049_no_grant_after_cancel(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """A request cancelled while its move is outstanding gets no further
    grant
    ([ADR-0049](../../../docs/adr/0049-a-request-ends-by-cancellation-as-well-as-by-arrival.md)).
    """
    rid = readable_id(payload) if topic == MOVE_GRANTED else None
    if rid is None or rid not in record.cancelled:
        return []
    return [f"{rid} was granted a move after it was cancelled"]


def adr_0052_sign_composed(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """A car's traction is positive when the movement is head first and the
    car is `forward`, or rear first and `reverse`, and negative otherwise
    ([ADR-0052](../../../docs/adr/0052-layout-reads-facing-and-composes-the-sign-of-a-speed.md)).
    The movement is head first when the move is nose-first and the train's
    leading end is `head`, or propelled and `rear` (#1509).

    Read of the speeds a move gives a train no throttle holds: its start
    from rest, and each speed written before it arrives. A lever's sign is
    the person's, and stays theirs after a release until the train's next
    `0.0` (`Record.backing`, #1909)."""
    written = _written(topic, payload)
    if written is None or written[1] == 0.0:
        return []
    addr, speed = written
    expected: list[tuple[str, float]] = []
    for train, commanded in record.starts(addr):
        ends = transit_ends(view.layout, commanded.into, commanded.transit_id)
        signs = None if ends is None else record.composed(train, ends[1])
        if signs is not None and addr in signs:
            expected.append((train, signs[addr]))
    if not expected:
        holders = taken(record.rows.get(TAKEN))
        expected = [
            (train, started.signs[addr])
            for train, started in sorted(record.started.items())
            if addr in started.signs
            and train not in holders
            and train not in record.backing
        ]
    return [
        f"{train}'s car {addr} is written {speed}, the move gives it {sign:+.0f}"
        for train, sign in expected
        if (speed > 0.0) != (sign > 0.0)
    ]


def adr_0052_no_traction_without_facing(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """An addressed train gets no traction from a move until facing names
    the block it departs
    ([ADR-0052](../../../docs/adr/0052-layout-reads-facing-and-composes-the-sign-of-a-speed.md),
    as amended by ADR-0095). Read of a train's start from rest
    (`Record.starts`)."""
    written = _written(topic, payload)
    if written is None or written[1] == 0.0:
        return []
    lines: list[str] = []
    for train, commanded in record.starts(written[0]):
        if train in record.overrun:
            continue
        ends = transit_ends(view.layout, commanded.into, commanded.transit_id)
        if ends is not None and record.composed(train, ends[1]) is None:
            facing = (kept_facing(record.rows.get(FACING)) or {}).get(train)
            lines.append(f"{train} driven out of {block_of(ends[1])} facing {facing}")
    return lines


def adr_0054_traction_zeroed_at_start(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """When `layout` starts, every retained traction row is set to 0 before
    any move
    ([ADR-0054](../../../docs/adr/0054-the-railroad-comes-up-at-rest-and-points-replay.md)).
    `layout` starting is its `state/railroad`, the first thing it says."""
    if topic != MOVE or not record.resting:
        return []
    return [f"a move with {sorted(record.resting)} not zeroed since the start"]


def adr_0060_new_railroad_only_while_off(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """`railroad` names a new railroad only while power reads `off`, except
    on a box with none loaded yet
    ([ADR-0060](../../../docs/adr/0060-the-railroad-is-chosen-while-the-apps-run-not-at-startup.md)).
    """
    if topic != RAILROAD:
        return []
    was = _fields(record.rows.get(RAILROAD)).get("name")
    name = _fields(payload).get("name")
    if not was or not isinstance(name, str) or name in ("", was):
        return []
    stated = power(record.rows.get(POWER))
    if stated == OFF:
        return []
    return [f"{name} loaded over {was} with power {stated}"]


def adr_0062_moving_to_the_tail(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """`moving` reads false only where no granted move lies between its grant and
    its `entry` clear or `far` occupied, both those sensors listed aside for a
    train `state/taken` does not name, and every move of a train
    `state/overdue` lists aside
    ([ADR-0062](../../../docs/adr/0062-track-power-is-cut-only-when-nothing-is-moving-and-the-layout-checks.md),
    #1171, #1191, #1187). `far` occupied counts in the order of the move's
    sensors: once the head is in, or with `entry` listed (#1492). A train a
    throttle holds runs on between two unknown
    sensors, so its move is owed `moving`. Once the bus is quiet: the row
    follows the sweep a reading runs. A change of `without_sensors` ends every
    move followed, and on a railroad run without sensors none is granted
    (#1314). A move taken back ends at its `move_withdrawn`, whether its train
    stands or runs on to the far sensor of the block it is in, and whether
    its request was cancelled or the dispatcher asked the move back for an
    unexplained reading ahead of the train (#1068, #1495, #1499)."""
    if topic != QUIET or moving(view.rows.get(MOVING)):
        return []
    listed = _listed(view)
    overdue_trains = _overdue(view)
    held = taken(view.rows.get(TAKEN))
    return [
        f"moving reads false with {train}'s move over {move.transit} under way"
        for train, moves in sorted(record.moves.items())
        if train not in overdue_trains
        for move in moves
        if move.between(frozenset() if train in held else listed)
    ]


def adr_0062_drain_ends_at_a_stand(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """`layout` writes `wanted/track: off` only while `moving` reads
    `false`, unless `power_wanted: off` was pressed or `layout` is coming up
    ([ADR-0062](../../../docs/adr/0062-track-power-is-cut-only-when-nothing-is-moving-and-the-layout-checks.md),
    as amended by ADR-0078)."""
    if topic != WANTED_TRACK or commanded_power(payload) != OFF:
        return []
    if record.cut_wanted or WANTED_TRACK in record.starting:
        return []
    if not moving(record.rows.get(MOVING)):
        return []
    return ["wanted/track written off while moving"]


def adr_0069_removed_is_stopped(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """On `train_removed`, `layout` writes speed 0 for every addressed car of
    that train
    ([ADR-0069](../../../docs/adr/0069-a-train-comes-off-while-running-and-its-track-opens-when-it-reads-clear.md)).
    """
    if topic != QUIET:
        return []
    return _owed(record.removed, "was taken off")


def adr_0074_comes_up_off(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """The railroad comes up with power `off` and `wanted/track` `off`
    ([ADR-0074](../../../docs/adr/0074-a-person-commands-track-power-and-it-is-cut-when-layout-goes-silent.md),
    as amended by ADR-0078)."""
    if topic not in record.starting:
        return []
    said = power(payload) if topic == POWER else commanded_power(payload)
    return [] if said == OFF else [f"layout came up with {topic} {said}"]


def adr_0077_not_into_occupied(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """No move is granted into, and no lock taken on, a block with a sensor heard
    reading occupied, whoever holds it, unless the train occupies it
    ([ADR-0077](../../../docs/adr/0077-a-train-is-not-sent-into-a-block-that-reads-occupied-and-a-move-ends-on-both-readings.md),
    #1171).

    A reading counts once the bus has gone quiet over it, so every app has
    heard it: a grant can cross one still in flight, and with no drain to stop
    the sweeps that is an ordinary order of delivery (#1154). A stuck detector
    is what this catches, and it stays stuck.

    On a railroad run without sensors it asks nothing: readings are ignored,
    and a block reading occupied is no obstacle (#1314).
    """
    if record.without_sensors:
        return []
    if topic == MOVE_GRANTED:
        granted = grant(payload)
        if (
            granted is not None
            and granted.into in record.heard_occupied
            and granted.into not in record.occupied.get(granted.train, ())
        ):
            return [
                f"{granted.train} granted into {granted.into}, which reads occupied"
            ]
    elif topic == LOCK_GRANTED:
        held = _held(payload)
        if held is not None:
            return [
                f"{held[0]} locked {resource}, which reads occupied"
                for resource in held[1]
                if resource in record.heard_occupied
                and resource not in record.occupied.get(held[0], ())
            ]
    return []


def adr_0077_released_on_the_tail(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """A block leaves a train's move only after its `exit` read occupied then
    clear and the head is in the block entered, at whichever comes last, or
    at a later `entry` clear; a transit only at its own `entry` clear or a
    later one; a request completes only at `entry` clear, or at `far`
    occupied once the head is in or with `entry` on `state/unknown_sensors`
    (#1165, #1171, #1492, amending
    [ADR-0077](../../../docs/adr/0077-a-train-is-not-sent-into-a-block-that-reads-occupied-and-a-move-ends-on-both-readings.md)).
    The head is in at `entry` occupied, bar a reading that comes while the
    head is known to be short of `exit` (`Record._short`).
    A placement, a removal and a cancel are outside it, and so is a move
    granted before a change of `without_sensors`, which ends every move
    followed; on a railroad run without sensors none is granted (#1314). A
    move taken back leaves the train's earlier moves to their own readings,
    its train running on to the far sensor of the block it is in or not, and
    its request cancelled or not (#1495, #1499)."""
    lines: list[str] = []
    if topic == LOCK_RELEASED:
        held = _held(payload)
        train, resources = held if held is not None else ("", [])
        moves = record.moves.get(train, [])
        for i, move in enumerate(moves):
            tail_in = any(later.tail_in for later in moves[i:])
            if move.transit in resources and not tail_in:
                lines.append(
                    f"{train} gave up {move.transit} before {move.entry} cleared"
                )
            if move.origin in resources and not (move.left or tail_in):
                lines.append(
                    f"{train} gave up {move.origin} before {move.exit} cleared"
                    f" with its head in {move.into}"
                )
    elif topic == REQUEST_COMPLETED:
        rid = readable_id(payload)
        for train, moves in sorted(record.moves.items()):
            last = [move for move in moves if move.id == rid][-1:]
            if last and not (last[0].tail_in or last[0].at_far):
                lines.append(
                    f"{rid} of {train} completed before {last[0].entry} cleared"
                    f" or {last[0].far} read occupied"
                )
    return lines


def adr_0077_placement_releases_its_own(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """A placement releases the train's previous block only if the train held
    it
    ([ADR-0077](../../../docs/adr/0077-a-train-is-not-sent-into-a-block-that-reads-occupied-and-a-move-ends-on-both-readings.md)).
    """
    if topic != ALLOCATION:
        return []
    locks = _locks_in(payload)
    return [
        f"{block} of {holder} was released by a placement"
        for block, holder in sorted(record.placed_over.items())
        if locks.get(block) != holder
    ]


def adr_0078_nothing_commits_without_power(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """While power reads `draining` or `off`, no route is chosen and no move
    granted
    ([ADR-0078](../../../docs/adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md)).
    """
    if topic not in (ROUTE_CHOSEN, MOVE_GRANTED):
        return []
    stated = power(record.rows.get(POWER))
    if stated == ON:
        return []
    return [f"{topic.rsplit('/', 1)[-1]} {readable_id(payload)} with power {stated}"]


def adr_0078_cut_leaves_the_railroad_at_rest(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """From the supply cut until `power_wanted: on`, `wanted/track` reads
    `off` and every traction row reads 0
    ([ADR-0078](../../../docs/adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md),
    with ADR-0081). A cut is `off` after `power_wanted: off` or at the end
    of a drain; the hardware reading the supply off is not one."""
    if topic == POWER and record.cuts(payload):
        lines = [
            f"car {addr} reads {speed} as the supply is cut"
            for addr, speed in sorted(_traction(record.rows).items())
            if speed != 0.0
        ]
        track = record.rows.get(WANTED_TRACK)
        if track is not None and commanded_power(track) != OFF:
            lines.append(f"wanted/track reads {commanded_power(track)} as it is cut")
        return lines
    if not record.cut:
        return []
    written = _written(topic, payload)
    if written is not None and written[1] != 0.0:
        return [f"car {written[0]} written {written[1]} with the supply cut"]
    if topic == WANTED_TRACK and commanded_power(payload) == ON:
        return ["wanted/track written on with the supply cut"]
    return []


def adr_0079_manual_untaken_stands(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """In `manual`, a placed train no throttle holds has traction 0 unless it
    has a move under way, finishing the move it had when the railroad went to
    `manual`
    ([ADR-0079](../../../docs/adr/0079-the-railroad-has-one-driving-mode-and-a-train-one-throttle.md),
    as amended by ADR-0081). A history invariant because a train running on to
    its far sensor has left the dispatcher's crossing (#1169). A train whose
    move was taken back as it ran is under way to the far sensor of the block
    it is in (`Record.under_way`, #1495)."""
    if topic != QUIET or driving(view.rows.get(DRIVING)) != MANUAL:
        return []
    holders = taken(view.rows.get(TAKEN))
    speeds = _traction(view.rows)
    lines: list[str] = []
    for train in sorted(_trains(view)):
        if train in holders or record.under_way(train):
            continue
        running = {
            addr: speeds[addr]
            for addr, _orientation in _addresses(view.roster, train)
            if speeds.get(addr, 0.0) != 0.0
        }
        if running:
            lines.append(f"{train} stands in manual with no throttle at {running}")
    return lines


def adr_0079_holder_changes_by_release(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """The throttle holding a train never changes to another without a
    release
    ([ADR-0079](../../../docs/adr/0079-the-railroad-has-one-driving-mode-and-a-train-one-throttle.md)).
    """
    if topic != TAKEN:
        return []
    before, after = taken(record.rows.get(TAKEN)), taken(payload)
    return [
        f"{train} went from {before[train]} to {after[train]} with no release"
        for train in sorted(before.keys() & after.keys())
        if before[train] != after[train]
    ]


def adr_0080_listed_by_priority(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """A new request goes in after every waiting request of the same or
    higher priority
    ([ADR-0080](../../../docs/adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)).
    A train the roster does not hold has no priority to compare."""
    if topic != ALLOCATION:
        return []
    trains = view.roster.trains
    requests = _requests_in(payload)
    lines: list[str] = []
    for i, new in enumerate(requests):
        if new.id in record.listed or new.route is not None or new.train not in trains:
            continue
        key = trains[new.train].priority_key
        lines += [
            f"{new.id} is listed before {waiting.id}"
            for waiting in requests[i + 1 :]
            if waiting.id in record.listed
            and waiting.route is None
            and waiting.train in trains
            and trains[waiting.train].priority_key <= key
        ]
    return lines


def adr_0080_placed_into_a_free_block(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """A train is placed only into a free block: no other train's lock on it,
    on no other active train's remaining route
    ([ADR-0080](../../../docs/adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)).
    Its own locks are no claim: its route (ADR-0049), its residue (ADR-0069)
    and the block it stands in (#1440)."""
    placed = placement(payload) if topic == TRAIN_PLACED else None
    if placed is None or placed.block is None:
        return []
    train, block = placed.train, placed.block
    lines: list[str] = []
    holder = record.locks.get(block)
    if holder is not None and holder != train:
        lines.append(f"{train} placed into {block}, which {holder} holds")
    for rid, route in sorted(record.routes.items()):
        mover = record.requests.get(rid)
        if mover is None or mover == train:
            continue
        blocks = route[0::2]
        standing = record.trains.get(mover)
        ahead = blocks[blocks.index(standing) :] if standing in blocks else blocks
        if block in ahead:
            lines.append(f"{train} placed into {block}, on the route of {rid}")
    return lines


def adr_0081_arrival_stops_the_train(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """By the time the far sensor of a move `layout` drove has read
    `occupied` for the confirm time, each car of the train is at 0, whoever
    drives the train
    ([ADR-0081](../../../docs/adr/0081-a-throttle-drives-outside-a-grant-and-a-release-keeps-its-speed.md)).
    The reading counts once the head is in, the sensors read in the order the
    train reaches them (`_Going`, #1492).
    The 0 is written then, before any other speed on its cars, or was written
    since the sensor's first `occupied` report: a car already at 0 when the
    settled row arrives is owed nothing, and a speed after such a 0 with no
    settled row breaches nothing. A car of a held train that its throttle
    drove on after such a 0 is owed none either: the train is stopped once
    for its far sensor (rails49/.github#88). A further `move` heard for the
    train ends what is owed (rails49/.github#90)."""
    written = _written(topic, payload)
    if written is not None and written[1] != 0.0 and written[0] in record.arrived:
        train = record.arrived[written[0]]
        return [f"{train}'s car {written[0]} written {written[1]} at its far sensor"]
    if topic != QUIET:
        return []
    return _owed(record.arrived, "reached its far sensor")


def adr_0098_a_far_report_that_has_not_stood_stops_nothing(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """A train `layout` drives, no throttle holding it, runs on through its
    far sensor's first `occupied` report: a `0.0` written to it while its
    move is begun, the train running and that report not yet stood, is a
    stop mid-move (#1687). Bar a train at its far sensor (`Record.at_far`),
    a train `state/overdue` lists, and the supply not `on`. Bar too a train
    a reported point of its transit stopped by saying another position than
    its `align` asked (`Record.halted`, ADR-0097 decision 7), until a new
    `move` for it is heard, and every train once `power_wanted: off` is
    pressed and `state/power` has not answered (`Record.cut_wanted`,
    ADR-0078) (#1730)."""
    written = _written(topic, payload)
    if written is None or written[1] != 0.0:
        return []
    addr = written[0]
    if (
        driving(view.rows.get(DRIVING)) != AUTOMATIC
        or power(view.rows.get(POWER)) != ON
        or record.cut_wanted
    ):
        return []
    held = taken(view.rows.get(TAKEN))
    listed = overdue(view.rows.get(OVERDUE)) or frozenset()
    speeds = _traction(record.rows)
    return [
        f"{train} stopped on a far report that has not stood"
        for train, started in sorted(record.started.items())
        if train not in held
        and train not in listed
        and train not in record.halted
        and started.going.far in record.counting
        and not record.at_far(train)
        and speeds.get(addr, 0.0) != 0.0
        and any(each == addr for each, _ in _addresses(view.roster, train))
    ]


def adr_0081_release_in_automatic(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """A train released in `automatic` gets 0 with no move outstanding or
    with dead rails; with a move outstanding and live rails it keeps a
    nonzero speed
    ([ADR-0081](../../../docs/adr/0081-a-throttle-drives-outside-a-grant-and-a-release-keeps-its-speed.md),
    with ADR-0083). The rails are dead while `state/power` reads `off`,
    whatever turned it off, and a 0 is judged by the power as it is written:
    one written once the rails are live again is a stop mid-move (#1968).
    Bar a train `state/overdue` lists: `layout` stopped it for
    not arriving within the allowance, and the row goes out before the `0.0`
    (ADR-0040, #1190). The zeros that end a drain count as dead rails: with
    a drain under way or just pressed and nothing moving, `layout` writes them
    before `state/power: off` (ADR-0078, #1413).

    Bar a train a throttle held at its far sensor's first `occupied` report,
    or whose head came in while that sensor read `occupied`, standing from
    then until the next speed `layout` gives it: a `0.0` in that time is no
    stop mid-move, and the train is not one left standing (`Record.at_far`). A train no throttle held at that report runs
    on until the level has stood, so a `0.0` before then is a stop
    mid-move.

    Bar too the `0.0` of a train let go of with its lever at 0 while it ran
    the other way from its move: `layout` takes it up through that `0.0`
    (`Record.backing`, #1909)."""
    overdue_trains = overdue(record.rows.get(OVERDUE)) or frozenset()
    written = _written(topic, payload)
    if written is not None:
        addr, speed = written
        if speed != 0.0 and addr in record.released:
            return [f"{record.released[addr]}'s car {addr} written {speed}"]
        stated = power(view.rows.get(POWER))
        if stated == OFF:
            return []
        draining = record.drain_wanted or stated == DRAINING
        if draining and not moving(view.rows.get(MOVING)):
            return []
        return [
            f"{train} released mid-move and stopped"
            for train in sorted(record.keeps - overdue_trains)
            if speed == 0.0
            and record.under_way(train)
            and not record.at_far(train)
            and not record.backing.get(train)
            and any(each == addr for each, _ in _addresses(view.roster, train))
        ]
    if topic != QUIET:
        return []
    speeds = _traction(record.rows)
    return _owed(record.released, "was released") + [
        f"{train} released mid-move and left standing"
        for train in sorted(record.keeps - overdue_trains)
        if record.under_way(train)
        and not record.at_far(train)
        and not any(
            speeds.get(addr, 0.0) != 0.0
            for addr, _orientation in _addresses(view.roster, train)
        )
    ]


def adr_0084_sign_changes_through_zero(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """A car's traction never changes sign without a 0 written in between
    ([ADR-0084](../../../docs/adr/0084-a-reverser-moves-only-with-the-lever-at-0.md),
    with ADR-0088)."""
    written = _written(topic, payload)
    if written is None or written[1] == 0.0:
        return []
    addr, speed = written
    last = record.signs.get(addr)
    if last is None or (last > 0.0) == (speed > 0.0):
        return []
    return [f"car {addr} went from {last} to {speed} with no 0 between"]


def adr_0093_aspects_along_the_locks(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """With power `on`, the exit signal of every block from the one a train is
    recorded in to its last locked block shows `clear` with two or more blocks
    beyond locked, `caution` with one, `stop` with none, depth counting only up
    to a block out of use (#1152) or disputed (#1164) and only through
    transits `state/set` lists (#1425), and none out of a block out of use or
    disputed (#1496); a train refused its next move lights nothing (#1160);
    every other end shows `stop`
    ([ADR-0093](../../../docs/adr/0093-every-signal-along-a-trains-locked-blocks-shows-its-aspect-and-a-passed-signal-shows-stop.md)).
    A history invariant because the record says which blocks are disputed, and
    `adr_0048` holds the row to it. On a railroad run without sensors no block
    is out of use, whatever `state/unknown_sensors` lists, and none is
    disputed (#1314).
    """
    if topic != QUIET or power(view.rows.get(POWER)) != ON:
        return []
    shown = shown_aspects(view.rows.get(ASPECTS))
    if shown is None:
        return ["no aspects are shown"]
    expected = {end: str(Aspect.STOP) for end in view.layout.end_connection}
    locks = _locks(view)
    out = (
        frozenset[str]()
        if record.without_sensors
        else frozenset(block_of(sensor) for sensor in _listed(view))
    )
    disputed = record.disputed_blocks()
    listed = set_transits(view.rows.get(SET)) or frozenset()

    for journey in _journeys(view):
        if journey.refused:
            continue
        held = frozenset(journey.transits)
        last = journey.standing + _locked_ahead(
            locks, journey, journey.standing, held, out, disputed
        )
        for i in range(journey.standing, min(last + 1, len(journey.transits))):
            ends = transit_ends(view.layout, journey.blocks[i], journey.transits[i])
            if ends is not None:
                depth = _locked_ahead(locks, journey, i, listed, out, disputed)
                expected[ends[0]] = _aspect_of(depth)
    return [
        f"{end} shows {shown.get(end, 'nothing')}, not {expected.get(end, 'stop')}"
        for end in sorted(expected.keys() | shown.keys())
        if shown.get(end, Aspect.STOP) != expected.get(end, Aspect.STOP)
    ]


def adr_0093_points_had_their_gap(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """When an end's aspect leaves `stop`, each point of the transit the
    train runs through it last moved at least one point gap earlier
    ([ADR-0093](../../../docs/adr/0093-every-signal-along-a-trains-locked-blocks-shows-its-aspect-and-a-passed-signal-shows-stop.md),
    #1425). A `wanted/point` at the position the row already showed moves
    nothing. The times are the rows' stamps and the gap is `state/settings`'s
    `point_gap`.

    Checked when nothing is left to deliver, over the ends that left `stop`
    since the last such check."""
    if topic != QUIET:
        return []
    through = _proceeding(view)
    lines: list[str] = []
    for end, at in sorted(record.left_stop.items()):
        transit = through.get(end)
        for point in _points(view.layout, transit) if transit else ():
            moved = record.moved.get(point.addr)
            if moved is not None and at < moved + record.point_gap:
                lines.append(
                    f"{end} left stop at {at} over {transit} with point"
                    f" {point.addr} moved at {moved}, the gap {record.point_gap}"
                )
    return lines


HISTORY_INVARIANTS: tuple[HistoryInvariant, ...] = (
    HistoryInvariant(
        "0002",
        "Once a request has a route, the route does not change until the"
        " request ends.",
        (ALLOCATION, ROUTE_CHOSEN, *ENDED),
        adr_0002_route_is_fixed,
    ),
    HistoryInvariant(
        "0019",
        "A train's facing changes only when it makes a move, is turned at rest"
        " or is placed, never when a route is chosen; the scheduler turns a"
        " train at rest itself when a move out of a terminal block is granted"
        " to a train whose nose is at the end no transit leaves, to the"
        " facing `state/timetable` records for a train in its start block,"
        " and once after a request it lists in `positioning` is rejected"
        " `unreachable`.",
        (
            FACING,
            MOVE_GRANTED,
            REVERSAL_WANTED,
            REQUEST_SUBMITTED,
            REQUEST_REJECTED,
            ROUTE_CHOSEN,
            TIMETABLE,
            TRAIN_PLACED,
            EVERY_SETTLED,
            UNKNOWN_SENSORS,
            MOVE_WITHDRAWN,
            TRAIN_REMOVED,
        ),
        adr_0019_facing_turns_on_a_move,
    ),
    HistoryInvariant(
        "0019",
        "A train's leading end changes only in a facing row that also turns"
        " the train at rest, or after a `leading_end_wanted` naming the train,"
        " and never on a move.",
        (FACING, LEADING_END_WANTED),
        adr_0019_leading_end_changes_only_with_a_turn,
    ),
    HistoryInvariant(
        "0025",
        "A grant's aspect equals the aspect `aspects` shows at the end the move"
        " leaves by.",
        (MOVE_GRANTED, ASPECTS),
        adr_0025_grant_shows_its_aspect,
    ),
    HistoryInvariant(
        "0025",
        "Each `move` follows a grant that names the same train and transit,"
        " and a grant at `stop` gets no `move`.",
        (MOVE_GRANTED, MOVE),
        adr_0025_move_follows_its_grant,
    ),
    HistoryInvariant(
        "0031",
        "No traction is written for a move before the `align` naming its" " transit.",
        (ALIGN, MOVE, EVERY_TRACTION, TAKEN),
        adr_0031_no_traction_before_align,
    ),
    HistoryInvariant(
        "0097",
        "No train is given a non-zero speed for a move across a transit while"
        " a reported point of that transit's `align` has not reported the"
        " position asked for.",
        (ALIGN, MOVE, EVERY_TRACTION, TAKEN, EVERY_REPORT),
        adr_0097_no_departure_before_the_report,
    ),
    HistoryInvariant(
        "0047",
        "No `move_granted` for a train the allocation lists as crossing, bar"
        " one whose move `layout` has taken back since.",
        (MOVE_GRANTED, ALLOCATION, LOCK_RELEASED, TRAIN_PLACED, TRAIN_REMOVED)
        + (CANCEL_WANTED, WITHDRAW_WANTED, MOVE_WITHDRAWN),
        adr_0047_no_grant_while_crossing,
    ),
    HistoryInvariant(
        "0047",
        "`layout` writes traction for a move only if the train stands at the"
        " transit's near end.",
        (MOVE, EVERY_TRACTION, TAKEN, ALLOCATION, TRAIN_PLACED, TRAIN_REMOVED),
        adr_0047_traction_from_the_near_end,
    ),
    HistoryInvariant(
        "0048",
        "`disputed` lists exactly the blocks with a sensor whose `occupied`"
        " reading no train explained when it came, a move explaining a reading"
        " only in the order its train reaches its sensors, until that sensor"
        " reads `clear` or a train is placed in the block, at every power"
        " value, and has no `trains`; on a railroad run without sensors it"
        " lists none.",
        (DISPUTED, ALLOCATION, POWER, EVERY_SETTLED, SETTINGS)
        + (LOCK_GRANTED, LOCK_RELEASED, MOVE_GRANTED, TRAIN_PLACED, TRAIN_REMOVED)
        + (TAKEN, UNKNOWN_SENSORS, CANCEL_WANTED, WITHDRAW_WANTED, MOVE_WITHDRAWN),
        adr_0048_disputed_lists_contradictions,
    ),
    HistoryInvariant(
        "0049",
        "When `train_placed` or `train_removed` is published, the train has no"
        " request left in the allocation; on a railroad run without sensors, a"
        " `train_placed` into the last block of the route it has just completed"
        " leaves out its requests with no route.",
        (TRAIN_PLACED, TRAIN_REMOVED, ALLOCATION, ROUTE_CHOSEN, *ENDED, SETTINGS),
        adr_0049_placed_has_no_request,
    ),
    HistoryInvariant(
        "0049",
        "A request cancelled while its move is outstanding gets no further" " grant.",
        (CANCEL_WANTED, MOVE_GRANTED, LOCK_RELEASED, *ENDED),
        adr_0049_no_grant_after_cancel,
    ),
    HistoryInvariant(
        "0052",
        "A car's traction is positive when the movement is head first and the"
        " car is `forward`, or rear first and `reverse`, and negative"
        " otherwise; the movement is head first when the move is nose-first"
        " and the train's leading end is `head`, or propelled and `rear`.",
        (EVERY_TRACTION, MOVE, FACING, TAKEN, EVERY_SETTLED, TRAIN_REMOVED, SENSOR),
        adr_0052_sign_composed,
    ),
    HistoryInvariant(
        "0052",
        "An addressed train gets no traction from a move until facing names"
        " the block it departs.",
        (EVERY_TRACTION, MOVE, FACING, TAKEN),
        adr_0052_no_traction_without_facing,
    ),
    HistoryInvariant(
        "0054",
        "When `layout` starts, every retained traction row is set to 0 before"
        " any move.",
        (RAILROAD, EVERY_TRACTION, MOVE),
        adr_0054_traction_zeroed_at_start,
    ),
    HistoryInvariant(
        "0060",
        "`railroad` names a new railroad only while power reads `off`, except"
        " on a box with none loaded yet.",
        (RAILROAD, POWER),
        adr_0060_new_railroad_only_while_off,
    ),
    HistoryInvariant(
        "0062",
        "`moving` reads false only where no granted move lies between its grant"
        " and its `entry` clear or `far` occupied, both those sensors listed"
        " aside for a train `state/taken` does not name, and every move of a"
        " train `state/overdue` lists aside, and every move granted before the"
        " railroad was last set to run with or without sensors.",
        (MOVING, MOVE_GRANTED, EVERY_SETTLED, UNKNOWN_SENSORS, OVERDUE, TAKEN)
        + (LOCK_RELEASED, SETTINGS, WITHDRAW_WANTED)
        + (MOVE_WITHDRAWN, PLACEMENT_WANTED, TRAIN_PLACED, TRAIN_REMOVED),
        adr_0062_moving_to_the_tail,
    ),
    HistoryInvariant(
        "0062",
        "`layout` writes `wanted/track: off` only while `moving` reads"
        " `false`, unless `power_wanted: off` was pressed or `layout` is"
        " coming up.",
        (WANTED_TRACK, MOVING, POWER_WANTED, RAILROAD),
        adr_0062_drain_ends_at_a_stand,
    ),
    HistoryInvariant(
        "0069",
        "On `train_removed`, `layout` writes speed 0 for every addressed car"
        " of that train.",
        (TRAIN_REMOVED, EVERY_TRACTION),
        adr_0069_removed_is_stopped,
    ),
    HistoryInvariant(
        "0074",
        "The railroad comes up with power `off` and `wanted/track` `off`.",
        (RAILROAD, POWER, WANTED_TRACK),
        adr_0074_comes_up_off,
    ),
    HistoryInvariant(
        "0077",
        "No move is granted into, and no lock taken on, a block with a sensor"
        " heard reading occupied, whoever holds it, unless the train occupies"
        " it; on a railroad run without sensors, nothing is asked.",
        (MOVE_GRANTED, LOCK_GRANTED, EVERY_SETTLED, ALLOCATION, SETTINGS),
        adr_0077_not_into_occupied,
    ),
    HistoryInvariant(
        "0077",
        "A block leaves a train's move only after its `exit` read occupied then"
        " clear and the head is in the block entered, at whichever comes last,"
        " or at a later `entry` clear; a transit only at its own `entry` clear"
        " or a later one; a request completes only at `entry` clear, or at"
        " `far` occupied once the head is in or with `entry` not reporting; a"
        " move granted before the railroad was last set to run with or without"
        " sensors is outside it.",
        (EVERY_SETTLED, MOVE_GRANTED, LOCK_RELEASED, REQUEST_COMPLETED)
        + (PLACEMENT_WANTED, PLACEMENT_REFUSED, MOVE_WITHDRAWN, SETTINGS)
        + (UNKNOWN_SENSORS, TRAIN_PLACED, TRAIN_REMOVED, WITHDRAW_WANTED),
        adr_0077_released_on_the_tail,
    ),
    HistoryInvariant(
        "0077",
        "A placement releases the train's previous block only if the train held" " it.",
        (TRAIN_PLACED, ALLOCATION, LOCK_RELEASED),
        adr_0077_placement_releases_its_own,
    ),
    HistoryInvariant(
        "0078",
        "While power reads `draining` or `off`, no route is chosen and no move"
        " granted.",
        (ROUTE_CHOSEN, MOVE_GRANTED, POWER),
        adr_0078_nothing_commits_without_power,
    ),
    HistoryInvariant(
        "0078",
        "From the supply cut until `power_wanted: on`, `wanted/track` reads"
        " `off` and every traction row reads 0.",
        (POWER, POWER_WANTED, WANTED_TRACK, EVERY_TRACTION),
        adr_0078_cut_leaves_the_railroad_at_rest,
    ),
    HistoryInvariant(
        "0079",
        "In `manual`, a placed train no throttle holds has traction 0 unless it"
        " has a move under way.",
        (DRIVING, TAKEN, EVERY_TRACTION, ALLOCATION, MOVE_GRANTED, EVERY_SETTLED)
        + (UNKNOWN_SENSORS, MOVE_WITHDRAWN, TRAIN_PLACED, TRAIN_REMOVED)
        + (MOVE, SENSOR, WITHDRAW_WANTED),
        adr_0079_manual_untaken_stands,
    ),
    HistoryInvariant(
        "0079",
        "The throttle holding a train never changes to another without a" " release.",
        (TAKEN,),
        adr_0079_holder_changes_by_release,
    ),
    HistoryInvariant(
        "0080",
        "A new request goes in after every waiting request of the same or"
        " higher priority.",
        (ALLOCATION,),
        adr_0080_listed_by_priority,
    ),
    HistoryInvariant(
        "0080",
        "A train is placed only into a free block: no other train's lock on"
        " it, on no other active train's remaining route.",
        (TRAIN_PLACED, ALLOCATION, ROUTE_CHOSEN, LOCK_GRANTED, LOCK_RELEASED) + ENDED,
        adr_0080_placed_into_a_free_block,
    ),
    HistoryInvariant(
        "0081",
        "By the time the far sensor of a move `layout` drove has read `occupied`"
        " for the confirm time, each car of the train is at 0, written then or"
        " since the sensor's first `occupied` report, whoever drives the train,"
        " bar a car its throttle drove on after that 0. A further `move` heard"
        " for the train ends what is owed.",
        (MOVE, EVERY_TRACTION, TAKEN, EVERY_SETTLED, UNKNOWN_SENSORS, TRAIN_REMOVED)
        + (SENSOR,),
        adr_0081_arrival_stops_the_train,
    ),
    HistoryInvariant(
        "0081",
        "A train released in `automatic` gets 0 with no move outstanding or"
        " with dead rails; with a move outstanding and live rails it keeps a"
        " nonzero speed, bar a train a throttle held at its far sensor's first"
        " `occupied` report, standing between that report and the next speed"
        " `layout` gives it.",
        (TAKEN, DRIVING, POWER, POWER_WANTED, EVERY_TRACTION, MOVING, SENSOR)
        + (MOVE_GRANTED, EVERY_SETTLED, UNKNOWN_SENSORS, TRAIN_REMOVED, OVERDUE)
        + (THROTTLE_WANTED,),
        adr_0081_release_in_automatic,
    ),
    HistoryInvariant(
        "0084",
        "A car's traction never changes sign without a 0 written in between.",
        (EVERY_TRACTION,),
        adr_0084_sign_changes_through_zero,
    ),
    HistoryInvariant(
        "0093",
        "With power `on`, the exit signal of every block from the one a train"
        " is recorded in to its last locked block shows `clear` with two or"
        " more blocks beyond locked, `caution` with one, `stop` with none,"
        " depth counting only through transits whose points are set and only"
        " up to a block out of use or disputed, and none out of such a block,"
        " of which there is none on a railroad run without sensors; every"
        " other end shows `stop`.",
        (ASPECTS, ALLOCATION, POWER, UNKNOWN_SENSORS, SETTINGS, SET)
        + (EVERY_SETTLED, MOVE_GRANTED, TRAIN_PLACED, TRAIN_REMOVED),
        adr_0093_aspects_along_the_locks,
    ),
    HistoryInvariant(
        "0093",
        "When an end's aspect leaves `stop`, each point of the transit the"
        " train runs through it last moved at least one point gap earlier.",
        (ASPECTS, ALLOCATION, EVERY_POINT, SETTINGS),
        adr_0093_points_had_their_gap,
    ),
    HistoryInvariant(
        "0098",
        "A train `layout` drives, no throttle holding it, is not written 0"
        " while its far sensor's first `occupied` report has not stood, bar"
        " a train the overdue row lists, the supply not on, a train a"
        " reported point stopped by saying another position than its align"
        " asked, until its next move, and any train once power off is pressed"
        " and the supply has not answered.",
        (MOVE, EVERY_TRACTION, TAKEN, DRIVING, POWER, OVERDUE, SENSOR)
        + (MOVE_GRANTED, EVERY_SETTLED, UNKNOWN_SENSORS, TRAIN_REMOVED)
        + (POWER_WANTED, ALIGN, EVERY_REPORT),
        adr_0098_a_far_report_that_has_not_stood_stops_nothing,
    ),
)
