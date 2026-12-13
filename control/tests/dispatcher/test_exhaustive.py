"""Every order in which sensors can read for two trains on a small railroad
(#1331, spec #1315).

The test keeps a model of the steel beside the lock table and drives the
table's transitions directly, with no bus. It visits every state reachable
from a case's placements once, keyed on the table together with the model,
and checks at each one that the table still describes the steel.

**The railroad.** `stub` is a terminal track: its A end is a buffer stop.
Its B end meets a turnout, whose two ways lead into `up` and `down` by their
A ends, and the B ends of `up` and `down` are joined, so the two make a loop.

        |[ stub ]=< points >=[ up   ]=\\
                            =[ down ]=/  loop

**The steel.** Each block is cut into seven pieces from A to B: the stretch
beyond the sensor at A, the sensor at A, three pieces between the sensors,
the sensor at B and the stretch beyond it. Each transit is one piece. A
sensor reads `occupied` while a train covers its piece, which is what a
truthful sensor gives (GOALS.md, **Tracks**). A train is the stretch of
pieces it covers, tail to head, and moves head first, one end one piece at a
time, covering between `lo` and `hi` pieces. A short train covers one or two
pieces, so it fits between a block's sensors; a long one covers four or five,
so it cannot, and it is still no longer than its block, sensor to sensor.

A train is driven as the dispatcher grants: its head goes as far as the far
sensor of the last block it was granted into, where `layout` stops it
(GOALS.md, **Driving**), and onto the stretch beyond only with a grant beyond.
It may stop anywhere short of that, so every relative speed of the two trains
is tried. A train given a route back out by the end its tail is towards runs
on the way it was going until it stops and turns, which is a step of its own:
`layout` holds such a move until the train has stopped.

**The steps.** From each state: a train's head or tail moving one piece on,
with the reading it causes taken by the table at once (`reading`, then
`opening`), and a run whose newest move ended at its route's last block
completing; a train stopping and turning; or any move the obstacle answer
allows: a route committed for a train with no run, from either end of its
block, with its first move granted as a launch does; or an active train's
next move. A move is granted without the increment beyond it and, where the
obstacle answer allows that too, with it, since the safety check may refuse
it.

**The false reading.** The search can add one more step (#1501): a sensor
reads `occupied` with nothing on the track there, and later `clear`. One is
outstanding at a time. A sensor then reads `occupied` while a train covers it
or the false reading is on it, and the table takes each change of that level.
So a false reading may start on a sensor a train covers, and may outlast the
train.

With that step a move is granted only where the dispatcher grants it: the
obstacle answer, and no launch or move out of a disputed block (#1496). A
reading that asks a move back (`WithdrawWanted`, #1499) is followed both
ways. Taken back, the table takes `withdrawing` and the train goes no further
than the far sensor of its block until the move is granted again. Not
answered, the move stands. The model does not stop a train whose head comes
into a block while that block's far sensor reads `occupied`, as `layout` does
(#1498): a train may stop anywhere, so that path is among those tried.

The step is tried on every sensor at every state, bar the two cases #1492
lists as limits ("What stays open"). There a reading on the sensor a train's
head is due at next is in order for the train and for anything else, and only
timing tells them apart:

- the entry sensor of a move, while the train's head is short of it and is
  not known to be short of the move's exit sensor;
- the far sensor of the block a train's head is in, while the whole train is
  not yet in, the head is short of that sensor and the train has no move out
  of the block.

The search decides both from the steel and does not ask the table
(`left_out`). The head is known to be short of a move's exit sensor when the
train came into its block by a move through the block's other end and that
sensor has not read `occupied` as the head came in or since, whatever made
the reading (`known_short`). A train placed in its block is not known to be
short. Every case starts with placed trains, so the step on an entry sensor
is first tried on a train's second move.

**The checks, at every state:** each piece a train covers is locked to that
train, so nothing was released under it and no two trains cover one piece;
`broken()` returns nothing (ADR-0076); a `clear` reading changed nothing
but what the reading table gives the move that expected it (`unexpected`);
and a run completes only with the whole train past its last block's entry
sensor, or with its head on that block's far sensor (`completed`).

Where every sensor is truthful there are two more: no block is disputed, and
no reading asked a move back. They say that trains running on granted moves
are never held by the rule for what explains a reading (#1492). With the
false reading a block may be disputed and a move may be asked back, but only
from a train whose head is short of the sensor it leaves its block by.

**The closing check.** A false reading changes nothing for good. From every
state the search with the false reading visits with no false reading
outstanding and every run complete, some sequence of steps with every sensor
truthful leads to a state the search of the same case without the false
reading visits (`lasting`). So every lock and every dispute a false reading
left behind ends as the train runs on.

One more step is allowed on the way: a train that has no run and stands in a
disputed block is placed again. #1492 says of an unexplained reading: "It
stays unexplained until the sensor reads `clear`, or until a train is placed
in its block." A train that ran on to its block's far sensor while a false
reading there was unexplained keeps that sensor from reading `clear` once the
false reading has ended, and #1496 holds the train in the disputed block
until it is placed. Every step on the way is checked as the search checks
its steps, bar the disputed block a false reading leaves.

**The faults.** The search keeps every fault it finds and goes on from a
state with one, so one fault does not hide another. Each case of two trains
is searched with every sensor truthful, asserts there is no fault and pins
the count of states visited.

For the false reading the railroad is made smaller: the second train is
removed. Two short trains with the step are about 2.7 million states, 250 s
and 7 GB, which is too much for the gate. One short train and one long train are
each searched whole with the step, on every sensor at every state, with no
fault and the count pinned, and the closing check is made on both. So a
false reading is tried against every
position and every move of one train, and not against a second train's
grants and locks.

Three more tests run a table changed for the worse and assert the search
finds it: a `reading` that releases too much; and, on two short trains with
the false reading, searched as far as the first such fault, a table that
never knows a head to be short of its exit sensor and a rule that releases a
block at its exit sensor reading `clear`.

**Left out:** the cases GOALS.md lists as not guarded, `unknown` sensors, the
deadlock check (#1331), readings reaching the dispatcher later than the
steel gave them, and two false readings at once.
"""

from collections import deque
from collections.abc import Collection, Iterator
from dataclasses import dataclass, field, replace
from functools import cache

import pytest

from tc49.dispatcher import table as lock_table
from tc49.dispatcher.table import (
    Effect,
    Following,
    Move,
    MoveEnded,
    Route,
    Table,
    WithdrawWanted,
    broken,
    committing,
    completing,
    granting,
    opening,
    placing,
    reading,
    withdrawing,
)
from tc49.lib.following import Facts, follow
from tc49.lib.layout import Layout, block_of, opposite_end, transit_ends

RAILROAD = Layout.from_document(
    {
        "layout": "stub-and-loop",
        "blocks": {
            "stub": {"length": 1000},
            "up": {"length": 1000},
            "down": {"length": 1000},
        },
        "connections": {
            "points": {
                "transits": {
                    "to_up": ["stub.B", "up.A"],
                    "to_down": ["stub.B", "down.A"],
                }
            },
            "loop": {"transits": {"join": ["up.B", "down.B"]}},
        },
    }
)
TRANSITS = frozenset(
    f"{connection.name}.{transit}"
    for connection in RAILROAD.connections.values()
    for transit in connection.transits
)
SENSORS = frozenset(f"{block}.{end}" for block in RAILROAD.blocks for end in "AB")
CUTS = ("a", "A", "1", "2", "3", "B", "b")  # a block's pieces, from A to B


def pieces(block: str, towards: str) -> list[str]:
    """The block's pieces in the order a train heading for end `towards`
    covers them."""
    ordered = [f"{block}.{cut}" for cut in CUTS]
    return ordered if towards == f"{block}.B" else ordered[::-1]


def resources(piece: str) -> frozenset[str]:
    """What a train covering `piece` must hold a lock on, one of: the block,
    or the transit over the piece. The stretch beyond a sensor is the block's,
    and also each transit at that end's, since a tail past an exit sensor has
    left the block and is on the transit (GOALS.md, the reading table)."""
    if piece in TRANSITS:
        return frozenset([piece])
    block, _, cut = piece.partition(".")
    if cut in ("a", "b"):
        end = f"{block}.{cut.upper()}"
        return frozenset([block, *(t for t, _ in RAILROAD.transits_at(end))])
    return frozenset([block])


@dataclass(frozen=True)
class Steel:
    """Where one train is: the pieces it covers, tail to head; the pieces it
    may still run on to; the end of its block its head is heading for; and,
    once it has been given a route back out the way it is heading from, that
    route's pieces, for it to take once it has stopped and turned.

    The last two fields are how its head came into the block it is in, which
    is what #1492 asks of a train to say its head is known to be short of a
    sensor. `entered` is the sensor the head came in by on a move, and empty
    for a train placed in the block. `far_read` is whether the block's other
    sensor has read `occupied` as the head came in or since, whatever made
    that reading."""

    stretch: tuple[str, ...]
    ahead: tuple[str, ...]
    facing: str
    turning: tuple[str, ...] = ()
    entered: str = ""
    far_read: bool = False


@dataclass(frozen=True)
class Case:
    """One train or two, each with the fewest and most pieces it covers, and
    where each is placed: the pieces it covers and the end it faces."""

    lengths: dict[str, tuple[int, int]]
    placed: dict[str, Steel]


SHORT, LONG = (1, 2), (4, 5)

# The lock table, the trains, and the sensor the false reading is on, empty
# where there is none.
State = tuple[Table, tuple[Steel, ...], str]


def routes(origin: str) -> Iterator[Route]:
    """Every route out of `origin`, by either end, of two or three blocks
    with none twice."""

    def onward(
        blocks: tuple[str, ...], transits: tuple[str, ...], end: str
    ) -> Iterator[Route]:
        for transit, across in RAILROAD.transits_at(end):
            into = block_of(across)
            if into in blocks:
                continue
            route = Route((*blocks, into), (*transits, transit))
            yield route
            if len(route.blocks) < 3:
                yield from onward(route.blocks, route.transits, opposite_end(across))

    for end in (f"{origin}.A", f"{origin}.B"):
        yield from onward((origin,), (), end)


def entry(block: str, transit: str) -> str:
    ends = transit_ends(RAILROAD, block, transit)
    assert ends is not None
    return ends[0]


def turned(head: str, piece: str, facing: str) -> str:
    """The end of its block a train's head heads for once it has moved from
    `head` onto `piece`."""
    if piece in TRANSITS:
        return facing
    block, _, cut = piece.partition(".")
    if block_of(head) == block and head not in TRANSITS:
        before = CUTS.index(head.partition(".")[2])
        return f"{block}.B" if CUTS.index(cut) > before else f"{block}.A"
    return f"{block}.B" if cut == "a" else f"{block}.A"


@dataclass(frozen=True)
class Fault:
    """Something a check found wrong. `train` and `piece` are given for a
    piece a train covers with no lock on it."""

    check: str
    detail: str
    train: str = ""
    piece: str = ""


Step = tuple[str, State, list[Fault]]


def sensed(
    case: Case,
    table: Table,
    steel: tuple[Steel, ...],
    sensor: str,
    occupied: bool,
    faults: list[Fault],
) -> tuple[Table, tuple[Steel, ...], list[WithdrawWanted]]:
    """A sensor's level changing, taken as the dispatcher takes a settled
    reading: the reading, a run whose newest move ended at its last block
    completing, then residue opening. `steel` is the trains as the change
    finds them, and comes back with `far_read` set for a train whose head
    came into the sensor's block by its other end. The moves the reading
    asked back come with it.

    What a clear reading changed that no move expecting it accounts for is a
    fault (`unexpected`), and so is a run that completes with its train not
    arrived (`completed`)."""
    new, effects = reading(table, sensor, occupied)
    if occupied:
        steel = tuple(
            (
                replace(each, far_read=True)
                if each.entered and opposite_end(each.entered) == sensor
                else each
            )
            for each in steel
        )
    else:
        faults += unexpected(table, new, sensor)
    new = _ended(case, new, steel, effects, faults)
    asked = [each for each in effects if isinstance(each, WithdrawWanted)]
    return opening(new)[0], steel, asked


def unexpected(table: Table, new: Table, sensor: str) -> list[Fault]:
    """What `sensor` reading clear changed, from `table` to `new`, that no
    move expecting it accounts for (GOALS.md, the reading table).

    A move out of X over T into Y expects its exit sensor to read clear once
    it has read occupied, and X may then be released where the head is in Y
    (#1492). It expects its entry sensor to read clear once the head is in: T
    may then be released, with what the train occupies behind it. Either may
    end the following of that move and of older ones. Anything else is a
    fault: a lock taken, any other lock released, the block the train is
    recorded in, its run or its crossing changed, or a move newer than those
    that expected the reading not followed as it was."""
    faults: list[Fault] = []
    for train, standing in table.block_of.items():
        following = table.following.get(train, [])
        on = table.occupied[train]
        may_release: set[str] = set()
        newer = list(following)
        for at, each in enumerate(following):
            if each.exit == sensor and each.exit_read:
                if each.head_in:
                    may_release.add(each.move.from_block)
            elif each.entry == sensor and each.head_in:
                if each.move.transit in on:
                    may_release.update(on[: on.index(each.move.transit) + 1])
            else:
                continue
            newer = list(following[at + 1 :])
        was, now = _held(table, train), _held(new, train)
        followed = list(new.following.get(train, []))
        wrong = [
            *(f"took {resource}" for resource in sorted(now - was)),
            *(f"released {resource}" for resource in sorted(was - now - may_release)),
        ]
        if new.block_of[train] != standing:
            wrong.append(f"stands in {new.block_of[train]}")
        if new.occupied[train] != [resource for resource in on if resource in now]:
            wrong.append(f"occupies {new.occupied[train]}")
        if (new.active.get(train), new.crossing.get(train)) != (
            table.active.get(train),
            table.crossing.get(train),
        ):
            wrong.append("has another run or crossing")
        if followed[len(followed) - len(newer) :] != newer:
            wrong.append(f"is followed as {followed}")
        faults += [Fault("clear", f"{sensor} clear: {train} {each}") for each in wrong]
    return faults


def _held(table: Table, train: str) -> set[str]:
    return {resource for resource, holder in table.locks.items() if holder == train}


def _ended(
    case: Case,
    table: Table,
    steel: tuple[Steel, ...],
    effects: list[Effect],
    faults: list[Fault],
) -> Table:
    """`dispatch._request_over` without cancellation: a run whose newest move
    ended in its route's last block completes. It is a fault where the train
    is not there (`_arrived`)."""
    names = sorted(case.placed)
    for effect in effects:
        if isinstance(effect, MoveEnded):
            active = table.active.get(effect.train)
            if (
                active is not None
                and active.outstanding is None
                and active.cur_index == len(active.route.blocks) - 1
            ):
                if not _arrived(active.route, steel[names.index(effect.train)]):
                    faults.append(
                        Fault(
                            "completed",
                            f"the run of {effect.train} completes with the train "
                            f"not in {active.route.arrival_block}",
                        )
                    )
                table = completing(table, effect.train)[0]
    return table


def _arrived(route: Route, each: Steel) -> bool:
    """Whether a train is where a run along `route` may complete: the whole
    train past the last block's entry sensor, or its head on that block's far
    sensor."""
    far = opposite_end(entry(route.arrival_block, route.transits[-1]))
    return each.stretch[-1] == far or all(
        piece in pieces(route.arrival_block, far)[2:] for piece in each.stretch
    )


def placed(case: Case) -> tuple[State, list[Fault]]:
    """The case's trains placed, then every sensor read as the steel has it."""
    names = sorted(case.placed)
    table = Table(RAILROAD, {}, {}, {})
    for train in names:
        table = placing(table, train, block_of(case.placed[train].stretch[0]))[0]
    steel = tuple(case.placed[train] for train in names)
    covered = {piece for each in steel for piece in each.stretch}
    faults: list[Fault] = []
    for sensor in sorted(SENSORS):
        table = sensed(case, table, steel, sensor, sensor in covered, faults)[0]
    return (table, steel, ""), faults


def known_short(each: Steel, exit: str) -> bool:
    """Whether the train's head is known to be short of `exit`, the sensor a
    move leaves the train's block by, in #1492's words: the train came into
    the block by a move through its other end, and `exit` has not read
    `occupied` as the head came in or since, whatever made that reading. A
    train placed in the block is not known to be short. The lock table is not
    asked."""
    return (
        each.entered != "" and opposite_end(each.entered) == exit and not each.far_read
    )


def left_out(steel: tuple[Steel, ...], sensor: str) -> bool:
    """Whether a false reading on `sensor` is one of the two cases #1492
    lists as limits ("What stays open"), decided from the steel alone.

    The entry sensor: `sensor` is the entry sensor of a move a train has been
    granted, the train's head is short of it, and the head is not known to be
    short of the move's exit sensor (`known_short`).

    The far sensor: `sensor` is the far sensor of the block a train's head
    came into by a move, the whole train is not yet in, the head is short of
    `sensor`, and the train has no move out of the block."""
    for each in steel:
        for entered, transit in _entries(each):
            if entered == sensor:
                ends = transit_ends(RAILROAD, block_of(sensor), transit)
                if ends is None or not known_short(each, ends[1]):
                    return True
        if each.entered and sensor == opposite_end(each.entered):
            inside = pieces(block_of(sensor), sensor)
            if (
                each.stretch[-1] in inside[1:5]
                and not all(piece in inside[2:] for piece in each.stretch)
                and not any(piece in TRANSITS for piece in each.ahead)
                and not each.turning
            ):
                return True
    return False


def _entries(each: Steel) -> Iterator[tuple[str, str]]:
    """The entry sensor of each move the train has been granted and whose
    entry sensor its head is short of, with the transit the move crosses.
    The transit is empty where the whole train is past it: the head is then
    past the move's exit sensor too."""
    path = (*each.stretch, *each.ahead)
    for at in range(len(each.stretch), len(path)):
        block, _, cut = path[at].partition(".")
        if path[at] in SENSORS and path[at - 1] == f"{block}.{cut.lower()}":
            crossed = path[at - 2] if at >= 2 else ""
            yield path[at], crossed if crossed in TRANSITS else ""
    if each.turning:
        yield each.turning[9], each.turning[7]


def steps(case: Case, state: State, false_readings: bool = False) -> Iterator[Step]:
    """Every next step from `state`, each with what it found wrong on the
    way. With `false_readings`, the false reading starting or ending is among
    them, and a step whose reading asks a move back is given twice: with the
    move standing, and with it taken back."""
    table, steel, false = state
    names = sorted(case.placed)
    covered = {piece for each in steel for piece in each.stretch}
    for i, train in enumerate(names):
        lo, hi = case.lengths[train]
        each = steel[i]
        if len(each.stretch) < hi and each.ahead:
            piece = each.ahead[0]
            yield from _moved(
                f"{train} head onto {piece}",
                case,
                state,
                i,
                _head_on(each, piece, covered | {false}),
                piece,
                True,
                false_readings,
            )
        if len(each.stretch) > lo:
            piece = each.stretch[0]
            yield from _moved(
                f"{train} tail off {piece}",
                case,
                state,
                i,
                replace(each, stretch=each.stretch[1:]),
                piece,
                False,
                false_readings,
            )
        if each.turning:
            yield (
                f"{train} stops and turns",
                (table, (*steel[:i], _turned(each), *steel[i + 1 :]), false),
                [],
            )
    for i, train in enumerate(names):
        active = table.active.get(train)
        if active is None:
            yield from _launches(state, i, train)
        elif (
            active.outstanding is None
            and active.cur_index < len(active.route.blocks) - 1
        ):
            yield from _grants(state, i, train)
    if not false_readings:
        return
    if false:
        label = f"the false reading on {false} ends"
        if false in covered:
            yield label, (table, steel, ""), []
        else:
            yield from _settled(label, case, (table, steel, ""), false, False, True)
        return
    for sensor in sorted(SENSORS):
        if left_out(steel, sensor):
            continue
        label = f"a false reading on {sensor}"
        if sensor in covered:
            yield label, (table, steel, sensor), []
        else:
            yield from _settled(label, case, (table, steel, sensor), sensor, True, True)


def _head_on(each: Steel, piece: str, occupied: set[str]) -> Steel:
    """The train with its head moved on to `piece`, where the sensors in
    `occupied` read so. A head that comes on to a sensor from the stretch
    beyond it has come into that sensor's block by a move, since a train runs
    on to a block only as granted, and the block's other sensor has read
    `occupied` where it reads so now. A head on a transit is in no block."""
    head = each.stretch[-1]
    entered, far_read = each.entered, each.far_read
    if piece in TRANSITS:
        entered, far_read = "", False
    elif piece in SENSORS and head.partition(".")[2] in ("a", "b"):
        entered, far_read = piece, opposite_end(piece) in occupied
    return replace(
        each,
        stretch=(*each.stretch, piece),
        ahead=each.ahead[1:],
        facing=turned(head, piece, each.facing),
        entered=entered,
        far_read=far_read,
    )


def _moved(
    label: str,
    case: Case,
    state: State,
    i: int,
    moved: Steel,
    piece: str,
    occupied: bool,
    false_readings: bool,
) -> Iterator[Step]:
    """A train's head moved on to `piece`, or its tail off it. A sensor
    reads `occupied` while a train covers it or the false reading is on it,
    and the table takes each change of that level."""
    table, steel, false = state
    others = {p for j, each in enumerate(steel) if j != i for p in each.stretch}
    after = (table, (*steel[:i], moved, *steel[i + 1 :]), false)
    if piece in SENSORS and piece not in others and piece != false:
        yield from _settled(label, case, after, piece, occupied, false_readings)
    else:
        yield label, after, []


def _settled(
    label: str,
    case: Case,
    state: State,
    sensor: str,
    occupied: bool,
    false_readings: bool,
) -> Iterator[Step]:
    """A step that changes a sensor's level, with the table taking the
    reading (`sensed`).

    A reading that asks a move back is a fault where every sensor is
    truthful. With `false_readings` it is one where the train's head is not
    short of the sensor it leaves its block by, since `layout` then stops it
    nowhere (`withdraw`). Any other is answered both ways: the step is given
    with the move standing, as where `layout` gives no answer, and again with
    the move taken back."""
    table, steel, false = state
    names = sorted(case.placed)
    faults: list[Fault] = []
    table, steel, asked = sensed(case, table, steel, sensor, occupied, faults)
    short = [
        each
        for each in asked
        if false_readings and _exit(each) in steel[names.index(each.train)].ahead
    ]
    faults += [
        Fault(
            "withdraw",
            f"{sensor}: the move of {each.train} out by {_exit(each)} is asked back",
        )
        for each in asked
        if each not in short
    ]
    yield label, (table, steel, false), faults
    for each in short:
        yield (
            f"{label}, and the move of {each.train} into {each.into} is taken back",
            (*_taken_back(case, table, steel, each), false),
            [],
        )


def _taken_back(
    case: Case, table: Table, steel: tuple[Steel, ...], asked: WithdrawWanted
) -> tuple[Table, tuple[Steel, ...]]:
    """`layout` taking back the move `asked` names (`withdrawing`). The
    train goes no further than the far sensor of the block it is in until
    the move is granted again: the pieces from the stretch beyond that
    sensor on are no longer ahead of it."""
    i = sorted(case.placed).index(asked.train)
    each = steel[i]
    back = replace(each, ahead=each.ahead[: each.ahead.index(_exit(asked)) + 1])
    return withdrawing(table, asked.train)[0], (*steel[:i], back, *steel[i + 1 :])


def _exit(asked: WithdrawWanted) -> str:
    """The exit sensor of the move `asked` names."""
    ends = transit_ends(RAILROAD, asked.into, asked.transit)
    assert ends is not None
    return ends[1]


def _free(table: Table, train: str, *wanted: str) -> bool:
    return all(table.obstacle(resource, train) is None for resource in wanted)


def _aheads(table: Table, train: str, route: Route, i: int) -> list[list[str]]:
    """The increments beyond a move out of `route.blocks[i]` it may be
    granted with: none, and the next where the obstacle answer allows it. A
    move granted again after it was taken back locks none the train still
    holds (#1499)."""
    if i + 1 >= len(route.transits):
        return [[]]
    beyond = [route.transits[i + 1], route.blocks[i + 2]]
    if all(table.locks.get(resource) == train for resource in beyond):
        return [[]]
    return [[], beyond] if _free(table, train, *beyond) else [[]]


def _launches(state: State, i: int, train: str) -> Iterator[Step]:
    """Each route a train with no run may be given, launched as `_launch`
    does: committed with its first increment, and that move granted. None out
    of a disputed block (#1496)."""
    table, steel, false = state
    each = steel[i]
    origin = table.block_of[train]
    if origin in table.disputed_blocks:
        return
    for route in routes(origin):
        first = [route.transits[0], route.blocks[1]]
        if not _free(table, train, *first):
            continue
        leaving = entry(origin, route.transits[0])
        path = (
            *pieces(origin, leaving),
            route.transits[0],
            *pieces(
                route.blocks[1], opposite_end(entry(route.blocks[1], route.transits[0]))
            )[:-1],
        )
        if each.facing == leaving:
            moved = _onto(each, each.stretch, path)
        else:
            moved = replace(each, turning=path)
        committed = committing(table, train, train, route, first)[0]
        for ahead in _aheads(committed, train, route, 0):
            move = Move(origin, route.transits[0], route.blocks[1], [], ahead)
            granted = granting(committed, train, move)[0]
            label = f"{train} launched {'-'.join(route.blocks)}" + (
                " with the increment beyond" if ahead else ""
            )
            yield label, (granted, (*steel[:i], moved, *steel[i + 1 :]), false), []


def _onto(each: Steel, stretch: tuple[str, ...], path: tuple[str, ...]) -> Steel:
    """The train covering `stretch`, heading along `path`, which starts in
    the block it stands in wholly: a train with no run stands in one block."""
    head = path.index(stretch[-1])
    assert path[head - len(stretch) + 1 : head + 1] == stretch, stretch
    block, _, cut = path[6].partition(".")
    return replace(
        each,
        stretch=stretch,
        ahead=path[head + 1 :],
        facing=f"{block}.{cut.upper()}",
        turning=(),
    )


def _turned(each: Steel) -> Steel:
    """A train given a route back out the way it came, once it has stopped:
    `layout` holds such a move until then (GOALS.md, **Driving**)."""
    return _onto(each, each.stretch[::-1], each.turning)


def _grants(state: State, i: int, train: str) -> Iterator[Step]:
    """An active train's next move, as `Incremental.grant` makes it. None out
    of a disputed block (#1496)."""
    table, steel, false = state
    active = table.active[train]
    route, at = active.route, active.cur_index
    transit, into = route.transits[at], route.blocks[at + 1]
    if route.blocks[at] in table.disputed_blocks:
        return
    if not _free(table, train, transit, into):
        return
    newly = [r for r in (transit, into) if table.locks.get(r) != train]
    each = steel[i]
    beyond = pieces(route.blocks[at], entry(route.blocks[at], transit))[-1]
    onward = (beyond, transit, *pieces(into, opposite_end(entry(into, transit)))[:-1])
    for ahead in _aheads(table, train, route, at):
        granted = granting(
            table, train, Move(route.blocks[at], transit, into, newly, ahead)
        )[0]
        moved = replace(each, ahead=(*each.ahead, *onward))
        label = f"{train} granted into {into}" + (
            " with the increment beyond" if ahead else ""
        )
        yield label, (granted, (*steel[:i], moved, *steel[i + 1 :]), false), []


def checked(case: Case, state: State, false_readings: bool = False) -> list[Fault]:
    """What the state breaks: a piece two trains cover (`collision`), a piece
    a train covers not locked to it (`lock`), the table's own rules
    (`broken`), and, where every sensor is truthful, a block that is disputed
    (`disputed`)."""
    table, steel, _ = state
    faults: list[Fault] = []
    covering: dict[str, str] = {}
    for train, each in zip(sorted(case.placed), steel):
        for piece in each.stretch:
            if piece in covering:
                faults.append(
                    Fault("collision", f"{train} and {covering[piece]} cover {piece}")
                )
            covering[piece] = train
            if not _locked(table, train, piece):
                faults.append(
                    Fault(
                        "lock",
                        f"{train} covers {piece}, which it holds no lock on",
                        train,
                        piece,
                    )
                )
    faults += [Fault("broken", line) for line in broken(table)]
    if not false_readings:
        faults += [
            Fault("disputed", f"{block} is disputed")
            for block in sorted(table.disputed_blocks)
        ]
    return faults


def _locked(table: Table, train: str, piece: str) -> bool:
    return any(table.locks.get(r) == train for r in resources(piece))


@dataclass(frozen=True)
class Found:
    """A fault, with the step that came to it: the state before, the step and
    the state after."""

    fault: Fault
    before: State
    step: str
    after: State


@dataclass
class Searched:
    visited: int
    faults: list[Found] = field(repr=False)
    parent: dict[State, tuple[State, str] | None] = field(repr=False)

    def reached(self, state: State) -> list[str]:
        """The steps that reach a state visited, in order."""
        labels: list[str] = []
        while (came := self.parent[state]) is not None:
            state, label = came
            labels.append(label)
        return labels[::-1]

    def told(self, found: Found) -> str:
        """A fault, with the steps that reach it."""
        return "\n".join([str(found.fault), *self.reached(found.before), found.step])


def searched(
    case: Case, false_readings: bool, stop_at: Collection[str] = ()
) -> Searched:
    """Every state reachable from the case's placements, breadth first, with
    every fault found on the way, so the first comes with the shortest
    sequence of steps that reaches it. A state with a fault is gone on from
    like any other, so one fault does not hide another behind it. A state
    where two trains cover one piece is the exception, since trains do not
    run through each other. The search ends at the first fault of a check
    named in `stop_at`."""
    start, faults = placed(case)
    faults += checked(case, start, false_readings)
    assert not faults, faults
    parent: dict[State, tuple[State, str] | None] = {start: None}
    found: list[Found] = []
    queue = deque([start])
    while queue:
        state = queue.popleft()
        for label, new, faults in steps(case, state, false_readings):
            if new not in parent:
                parent[new] = (state, label)
                faults += checked(case, new, false_readings)
                if not any(fault.check == "collision" for fault in faults):
                    queue.append(new)
            found += [Found(fault, state, label, new) for fault in faults]
            if any(fault.check in stop_at for fault in faults):
                return Searched(len(parent), found, parent)
    return Searched(len(parent), found, parent)


@cache
def search(name: str, false_readings: bool = False) -> Searched:
    """`searched` for a case of `CASES`, kept: with every sensor truthful,
    or with the false reading among the steps."""
    return searched(CASES[name], false_readings)


def settled(found: Searched) -> list[State]:
    """The states visited with no false reading outstanding and every run
    complete, nearest the placements first."""
    return [state for state in found.parent if not state[2] and not state[0].active]


def lasting(
    case: Case, truthful: Searched, found: Searched
) -> tuple[list[State], list[Found]]:
    """The states of `found`, a search with the false reading, that a false
    reading changed for good: the state is `settled`, and nothing that can
    follow with every sensor truthful leads from it to a state of `truthful`,
    the search of the same case without the false reading. What can follow is
    every step of `steps`, and a train placed again (`_placed_again`). With
    them, the faults of every step on the way, each state checked as
    `searched` checks it with the false reading among the steps."""
    before: dict[State, list[State]] = {}
    seen = set(settled(found))
    back: list[State] = []
    faults: list[Found] = []
    queue = deque(settled(found))
    while queue:
        state = queue.popleft()
        if state in truthful.parent:
            back.append(state)
            continue
        for label, new, stepped in (*steps(case, state), *_placed_again(case, state)):
            before.setdefault(new, []).append(state)
            if new not in seen:
                seen.add(new)
                stepped = [*stepped, *checked(case, new, True)]
                if not any(fault.check == "collision" for fault in stepped):
                    queue.append(new)
            faults += [Found(fault, state, label, new) for fault in stepped]
    leads = set(back)
    queue = deque(back)
    while queue:
        for state in before.get(queue.popleft(), ()):
            if state not in leads:
                leads.add(state)
                queue.append(state)
    return [state for state in settled(found) if state not in leads], faults


def _placed_again(case: Case, state: State) -> Iterator[Step]:
    """A person placing again each train that has no run and stands in a
    disputed block. #1492 says of an unexplained reading: "It stays
    unexplained until the sensor reads `clear`, or until a train is placed in
    its block." A train standing on the sensor keeps it from reading `clear`,
    and is granted no move out of a disputed block (#1496), so it stands
    there until it is placed."""
    table, steel, false = state
    for i, train in enumerate(sorted(case.placed)):
        block = table.block_of[train]
        if train not in table.active and block in table.disputed_blocks:
            again = replace(steel[i], entered="", far_read=False)
            yield (
                f"{train} placed again in {block}",
                (
                    placing(table, train, block)[0],
                    (*steel[:i], again, *steel[i + 1 :]),
                    false,
                ),
                [],
            )


def _steel(*cuts: str, facing: str) -> Steel:
    return Steel(tuple(cuts), (), facing)


CASES = {
    "a short and a long train": Case(
        {"s": SHORT, "l": LONG},
        {
            "s": _steel("stub.2", facing="stub.B"),
            "l": _steel("up.A", "up.1", "up.2", "up.3", facing="up.B"),
        },
    ),
    "two short trains": Case(
        {"s": SHORT, "t": SHORT},
        {
            "s": _steel("stub.2", facing="stub.B"),
            "t": _steel("up.2", facing="up.B"),
        },
    ),
    "two long trains": Case(
        {"l": LONG, "m": LONG},
        {
            "l": _steel("stub.A", "stub.1", "stub.2", "stub.3", facing="stub.B"),
            "m": _steel("up.A", "up.1", "up.2", "up.3", facing="up.B"),
        },
    ),
    "a train placed beyond the sensor it leaves by": Case(
        {"s": SHORT, "l": LONG},
        {
            "s": _steel("stub.b", facing="stub.B"),
            "l": _steel("down.2", "down.3", "down.B", "down.b", facing="down.B"),
        },
    ),
    "one short train": Case({"s": SHORT}, {"s": _steel("stub.2", facing="stub.B")}),
    "one long train": Case(
        {"l": LONG}, {"l": _steel("up.A", "up.1", "up.2", "up.3", facing="up.B")}
    ),
}


@pytest.mark.parametrize(
    ("name", "visited"),
    [
        ("a short and a long train", 53442),
        ("two short trains", 31148),
        ("two long trains", 71131),
        ("a train placed beyond the sensor it leaves by", 53188),
    ],
)
def test_no_reading_order_releases_track_under_a_train(name: str, visited: int) -> None:
    """No fault, and the count of states visited, so a change that shrinks
    the search shows. No fault includes no disputed block and no move asked
    back, at any state (#1492)."""
    found = search(name)

    assert not found.faults, found.told(found.faults[0])
    assert found.visited == visited


@pytest.mark.parametrize(
    ("name", "visited"),
    [("one short train", 110513), ("one long train", 164676)],
)
def test_no_false_reading_releases_track_under_a_train(name: str, visited: int) -> None:
    """The false reading among the steps, on every sensor at every state bar
    the two cases left out: no fault, and the count of states visited. One
    train, since two with the step are too many for the gate (the module
    docstring, **The faults**)."""
    found = search(name, True)

    assert not found.faults, found.told(found.faults[0])
    assert found.visited == visited


@pytest.mark.parametrize(
    ("name", "count"), [("one short train", 86), ("one long train", 220)]
)
def test_a_false_reading_changes_nothing_for_good(name: str, count: int) -> None:
    """The closing check: from every state with no false reading outstanding
    and every run complete, running on with every sensor truthful leads to a
    state the search without the false reading visits. A train held in a
    disputed block may be placed again on the way (`_placed_again`), and no
    step on the way has a fault. The count is of the states checked."""
    found = search(name, True)

    left, faults = lasting(CASES[name], search(name), found)

    assert len(settled(found)) == count
    assert not left, "\n".join(found.reached(left[0]))
    assert not faults, f"{faults[0].fault}\n{faults[0].step}"


def test_the_closing_check_finds_a_placement_that_locks_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A train placed again against a `placing` that leaves its block
    unlocked covers track it holds no lock on."""
    name = "one short train"
    truthful, found = search(name), search(name, True)
    taken = placing

    def careless(table: Table, train: str, block: str) -> tuple[Table, list[Effect]]:
        new, effects = taken(table, train, block)
        locks = {r: holder for r, holder in new.locks.items() if r != block}
        return replace(new, locks=locks), effects

    monkeypatch.setitem(globals(), "placing", careless)

    _, faults = lasting(CASES[name], truthful, found)

    assert "s placed again in stub" in {
        each.step for each in faults if each.fault.check == "lock"
    }


def test_the_search_finds_a_reading_that_releases_too_much(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A long train run out of its block against a `reading` that releases
    T with X when the tail leaves X. The train's head is in Y by then, so
    the clear reading was expected by the move and released X (#1492), and it
    did more than that move's line of the reading table says."""

    taken = reading

    def hasty(table: Table, sensor: str, occupied: bool) -> tuple[Table, list[Effect]]:
        new, effects = taken(table, sensor, occupied)
        left = {
            each.move.transit
            for following in table.following.values()
            for each in following
            if not occupied and each.exit == sensor and each.exit_read and each.head_in
        }
        locks = {r: holder for r, holder in new.locks.items() if r not in left}
        return replace(new, locks=locks), effects

    monkeypatch.setitem(globals(), "reading", hasty)
    case = CASES["a short and a long train"]
    state, _ = placed(case)
    found: list[Found] = []

    for label in [
        "l launched up-down",
        "l head onto up.B",
        "l tail off up.A",
        "l head onto up.b",
        "l tail off up.1",
        "l head onto loop.join",
        "l tail off up.2",
        "l head onto down.b",
        "l tail off up.3",
        "l head onto down.B",
        "l tail off up.B",
    ]:
        new, faults = next(
            (new, faults) for step, new, faults in steps(case, state) if step == label
        )
        faults += checked(case, new)
        found += [Found(fault, state, label, new) for fault in faults]
        state = new

    assert {each.step for each in found} == {"l tail off up.B"}
    assert {each.fault.check for each in found} == {"clear", "lock", "broken"}


def test_the_search_finds_a_table_that_never_knows_a_head_to_be_short(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A table that passes `short_of_exit` as false always takes a false
    reading on a move's entry sensor for the train's arrival, with the head
    still short of the sensor it leaves its block by. The model knows the
    head to be short there (`known_short`), so the step is tried, and the
    reading ending completes the run a block early or releases what the
    train stands on. A search that asked the table which entry-sensor steps
    to leave out would leave this one out and find nothing."""

    def never(*_: object) -> bool:
        return False

    monkeypatch.setattr(lock_table, "_short_of_exit", never)

    found = searched(CASES["two short trains"], True, stop_at=("completed", "lock"))

    assert {each.fault.check for each in found.faults} & {"completed", "lock"}


def test_the_search_finds_a_block_released_at_its_exit_sensor_reading_clear(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The rule before #1492: X is released when its exit sensor reads
    `clear` after `occupied`, with the head not in Y. A false reading on that
    sensor then releases X with the train standing in it."""

    def hasty(
        seen: Following,
        *,
        exit: str | None,
        entry: str,
        far: str,
        sensor: str,
        occupied: bool,
        short_of_exit: bool,
        entry_unknown: bool,
    ) -> tuple[Following, Facts]:
        new, facts = follow(
            seen,
            exit=exit,
            entry=entry,
            far=far,
            sensor=sensor,
            occupied=occupied,
            short_of_exit=short_of_exit,
            entry_unknown=entry_unknown,
        )
        if not occupied and sensor == exit and seen.exit_read:
            facts = replace(facts, tail_out=True)
        return new, facts

    monkeypatch.setattr(lock_table, "follow", hasty)

    found = searched(CASES["two short trains"], True, stop_at=("lock",))

    assert "lock" in {each.fault.check for each in found.faults}
