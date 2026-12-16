"""Layout: blocks, connections, transits, conflicts, terminal blocks.

The validated in-memory form of a layout document (LAYOUT.md). Validation
happens at construction — a mistyped end is a load-time error naming the
fault, never a ``KeyError`` mid-run. The conflict matrix is expanded from
``concurrent`` by inversion (ADR-0006): every pair of transits at a
connection conflicts unless declared, and transits are self-exclusive.
Terminal blocks are derived, never declared. A connection also carries the
``points`` each of its transits needs thrown (ADR-0031), and a block end the
address of the **signal** standing there where one does (``signal_at``,
ADR-0022): between them the whole of the hardware the layout knows about. A
block carries its passing speed, stopping speed and stop position
(``passing_speed``, ``stopping_speed``, ``stop_position``), where it gives
one; one set holds for both directions.
Routing stays outside — Layout is a data structure, not a policy.

The ``check_*`` helpers are shared with the scenario validation in
``store.py``. The ``<block>.<A|B>`` end form is parsed here and nowhere else:
``check_end`` validates one, ``block_of``, ``end_letter`` and ``opposite_end``
take one apart, ``transit_ends`` reads both ends off a transit, the one on a
given block first and the one across it second, ``connected_end`` says which
end of a block a connection holds, and ``departure_end`` composes that over
``opposite_end`` into the end a train leaves a block by. The
``<block>.<A-to-B|B-to-A>`` **facing** form is
parsed beside it and nowhere else: ``FACINGS`` is the vocabulary,
``facing_ends`` takes one apart into the two ends it runs between, and
``facing_towards`` writes one from the end a train's nose points at.
"""

from collections.abc import Container
from dataclasses import dataclass, field
from typing import Any, cast


@dataclass(frozen=True)
class Point:
    """An address and the position a way wants the point wearing it in.

    With the signal address at a block end (``signal_at``), the whole of the
    hardware the layout knows about (ADR-0031): never a shape, a place on the
    canvas, or a switching time. Two points may share an address and then move
    together, so a way can name one address twice. ``reported`` says the
    hardware reports where the point at this address lies (ADR-0097).
    """

    addr: str
    position: str
    reported: bool = False


@dataclass(frozen=True)
class Connection:
    name: str
    transits: dict[str, tuple[str, str]]  # transit name -> unordered end pair
    concurrent: frozenset[frozenset[str]]  # declared exceptions, by transit name
    points: dict[str, tuple[Point, ...]]  # transit name -> the points its way needs


@dataclass(frozen=True)
class Layout:
    name: str
    blocks: dict[str, int]  # block name -> length
    connections: dict[str, Connection]
    terminal_blocks: frozenset[str]
    end_connection: dict[str, str]  # block end -> the one connection holding it
    # Block end -> the address of the signal standing at it, for the ends that
    # carry one. Written in the same '<block>.<A|B>' form as every other end
    # here, so a caller holding an end asks with what it already has.
    signal_at: dict[str, str] = field(default_factory=dict[str, str])
    # Block name -> its passing speed, stopping speed (scale km/h) and stop
    # position, for the blocks that give one; one set holds for both
    # directions. A caller asks `passing_speed.get(block)` (None: no limit),
    # `stopping_speed.get(block, STOPPING_SPEED_KMH)` and
    # `stop_position.get(block, FAR)`.
    passing_speed: dict[str, float] = field(default_factory=dict[str, float])
    stopping_speed: dict[str, float] = field(default_factory=dict[str, float])
    stop_position: dict[str, str] = field(default_factory=dict[str, str])

    @classmethod
    def from_document(cls, doc: Any) -> "Layout":
        check_keys(
            doc, "layout document", {"layout", "blocks", "connections"}, {"units"}
        )
        name = doc["layout"]
        check_name(name, "layout")

        blocks: dict[str, int] = {}
        signal_at: dict[str, str] = {}
        passing_speed: dict[str, float] = {}
        stopping_speed: dict[str, float] = {}
        stop_position: dict[str, str] = {}
        for block, spec in as_mapping(
            doc["blocks"], f"layout '{name}': blocks"
        ).items():
            check_name(block, f"layout '{name}': block")
            check_keys(
                spec,
                f"block '{block}'",
                {"length"},
                {"signals"} | BLOCK_SPEED_KEYS,
            )
            where = f"layout '{name}': block '{block}'"
            blocks[block] = check_length(spec["length"], where)
            signal_at.update(check_signals(spec.get("signals"), block, where))
            if "passing_speed" in spec:
                passing_speed[block] = check_block_speed(
                    spec["passing_speed"], "passing_speed", where
                )
            if "stopping_speed" in spec:
                stopping_speed[block] = check_block_speed(
                    spec["stopping_speed"], "stopping_speed", where
                )
            if "stop_position" in spec:
                stop_position[block] = check_stop_position(spec["stop_position"], where)

        connections: dict[str, Connection] = {}
        end_owner: dict[str, str] = {}  # block end -> owning connection
        for conn, spec in as_mapping(
            doc["connections"], f"layout '{name}': connections"
        ).items():
            check_name(conn, f"layout '{name}': connection")
            where = f"layout '{name}': connection '{conn}'"
            check_keys(spec, where, {"transits"}, {"concurrent", "points"})

            transits: dict[str, tuple[str, str]] = {}
            for transit, raw_ends in as_mapping(
                spec["transits"], f"{where}: transits"
            ).items():
                check_name(transit, f"{where}: transit")
                if (
                    not isinstance(raw_ends, list)
                    or len(cast(list[Any], raw_ends)) != 2
                ):
                    raise ValueError(
                        f"{where}: transit '{transit}' must join two distinct"
                        f" ends, got {raw_ends!r}"
                    )
                ends = [
                    check_end(end, blocks, f"{where}: transit '{transit}'")
                    for end in cast(list[Any], raw_ends)
                ]
                if ends[0] == ends[1]:
                    raise ValueError(
                        f"{where}: transit '{transit}' must join two distinct"
                        f" ends, got {raw_ends!r}"
                    )
                for end in ends:
                    owner = end_owner.setdefault(end, conn)
                    if owner != conn:
                        raise ValueError(
                            f"layout '{name}': end '{end}' belongs to both"
                            f" connection '{owner}' and '{conn}' — a block end"
                            f" belongs to at most one connection"
                        )
                transits[transit] = (ends[0], ends[1])

            connections[conn] = Connection(
                conn,
                transits,
                check_concurrent(spec.get("concurrent"), transits, where),
                check_points(spec.get("points"), transits, where),
            )

        terminals = frozenset(
            block
            for block in blocks
            if (f"{block}.A" in end_owner) != (f"{block}.B" in end_owner)
        )
        return cls(
            name,
            blocks,
            connections,
            terminals,
            end_owner,
            signal_at,
            passing_speed,
            stopping_speed,
            stop_position,
        )

    def transits_at(self, end: str) -> list[tuple[str, str]]:
        """The transits crossing `end`, as (qualified transit id, end across)."""
        conn = self.end_connection.get(end)
        if conn is None:
            return []
        result: list[tuple[str, str]] = []
        for transit, (a, b) in self.connections[conn].transits.items():
            if end in (a, b):
                result.append((f"{conn}.{transit}", b if end == a else a))
        return result

    def stops_centered(self, block: str, length: float | None, within: float) -> bool:
        """Whether a train `length` mm long whose request ends in `block`,
        `within` mm long, stops centered there (#1663, #1681): the block's
        stop position is `centered` and the train is shorter than the block.
        A train of no known length, and one as long as the block or longer,
        stop at the far sensor, as does a train whose route goes on."""
        return (
            self.stop_position.get(block) == CENTERED
            and length is not None
            and length < within
        )

    def conflicts(self, a: str, b: str) -> bool:
        """Whether transits `a` and `b` (as 'connection.transit') exclude
        each other."""
        conn_a, transit_a = self._resolve(a)
        conn_b, transit_b = self._resolve(b)
        if conn_a != conn_b:
            return False
        if transit_a == transit_b:
            return True
        pair = frozenset((transit_a, transit_b))
        return pair not in self.connections[conn_a].concurrent

    def _resolve(self, transit_id: str) -> tuple[str, str]:
        conn, _, transit = transit_id.partition(".")
        if (
            conn not in self.connections
            or transit not in self.connections[conn].transits
        ):
            raise ValueError(f"layout '{self.name}': unknown transit '{transit_id}'")
        return conn, transit


def as_mapping(value: Any, what: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise TypeError(f"{what} must be a mapping, got {type(value).__name__}")
    return cast(dict[str, Any], value)


def check_required(doc: Any, what: str, required: set[str]) -> dict[str, Any]:
    """The keys a document must carry, saying nothing about the ones it
    carries as well.

    That is what a stock document needs: an unknown key there is a field
    someone added for a manufacturer or a shelf number, and the reader
    ignores it rather than refusing the file (#285). The drawing and the
    scenario stay strict, and say so by calling `check_keys`.
    """
    mapping = as_mapping(doc, what)
    if missing := required - set(mapping):
        raise ValueError(f"{what}: missing key(s) {sorted(missing)}")
    return mapping


def check_keys(
    doc: Any, what: str, required: set[str], optional: set[str] | None = None
) -> None:
    as_mapping(doc, what)
    if unknown := set(doc) - required - (optional or set()):
        raise ValueError(f"{what}: unknown key(s) {sorted(unknown)}")
    check_required(doc, what, required)


def check_name(name: Any, what: str) -> None:
    if not isinstance(name, str) or not name or "." in name or "/" in name:
        raise ValueError(f"{what} name {name!r} must be a string without '.' or '/'")


def check_length(length: Any, where: str) -> int:
    if not isinstance(length, int) or length <= 0:
        raise ValueError(f"{where}: length must be a positive integer, got {length!r}")
    return length


def check_concurrent(
    spec: Any, transits: Container[str], where: str
) -> frozenset[frozenset[str]]:
    """Validate a `concurrent` declaration against the transits it may name.
    A layout's connections and a drawing's symbols declare concurrency in the
    same shape, one level apart, so they share the check."""
    concurrent: set[frozenset[str]] = set()
    for raw_pair in cast(list[Any], spec or []):
        pair = (
            [str(t) for t in cast(list[Any], raw_pair)]
            if isinstance(raw_pair, list)
            else []
        )
        if len(pair) != 2 or pair[0] == pair[1]:
            raise ValueError(
                f"{where}: concurrent entry must pair two distinct transits,"
                f" got {raw_pair!r}"
            )
        for transit in pair:
            if transit not in transits:
                raise ValueError(
                    f"{where}: concurrent names unknown transit '{transit}'"
                )
        concurrent.add(frozenset(pair))
    return frozenset(concurrent)


def check_points(
    spec: Any, transits: Container[str], where: str
) -> dict[str, tuple[Point, ...]]:
    """Validate a `points` declaration against the transits it may name.

    It is an appendix to the transits, not a second level of description, so
    every key is a transit of the same connection and a transit with nothing
    to throw is absent rather than empty (ADR-0031).
    """
    points: dict[str, tuple[Point, ...]] = {}
    for transit, raw in as_mapping(spec or {}, f"{where}: points").items():
        if transit not in transits:
            raise ValueError(f"{where}: points names unknown transit '{transit}'")
        entries: list[Point] = []
        for entry in cast(list[Any], raw if isinstance(raw, list) else []):
            check_keys(
                entry,
                f"{where}: transit '{transit}': point",
                {"addr", "position"},
                {"reported"},
            )
            position = entry["position"]
            if position not in ("closed", "thrown"):
                raise ValueError(
                    f"{where}: transit '{transit}': position must be 'closed' or"
                    f" 'thrown', got {position!r}"
                )
            if "reported" in entry and entry["reported"] is not True:
                raise ValueError(
                    f"{where}: transit '{transit}': reported is written true or"
                    f" left out, got {entry['reported']!r}"
                )
            entries.append(Point(str(entry["addr"]), position, "reported" in entry))
        if not entries:
            raise ValueError(
                f"{where}: transit '{transit}' lists no point — a transit with"
                f" nothing to throw is left out of points"
            )
        points[transit] = tuple(entries)
    return points


def check_signals(spec: Any, block: str, where: str) -> dict[str, str]:
    """Validate a block's `signals` declaration and return it keyed by end.

    A signal stands at one end of one block and the drawing carries the
    address it answers to (ADR-0022), so the document says it where the block
    is said, keyed by the end letter, and the layout keys it by the
    `<block>.<A|B>` end the rest of the system names an end by. An end
    carrying no signal is absent rather than empty: an end nothing ever leaves
    has none, a signal that could only show `stop` being furniture (GLOSSARY.md,
    **Signal**). A key that is no end of a block is refused, naming the block.

    Two ends may share an address, as two points may (ADR-0031): two signals
    on one address show one aspect together, which is a wiring fact and not a
    fault.
    """
    signals: dict[str, str] = {}
    for end, addr in as_mapping(spec or {}, f"{where}: signals").items():
        if end not in ("A", "B"):
            raise ValueError(
                f"{where}: signals names '{end}', which is no end of a block"
                f" — a block has the ends ['A', 'B']"
            )
        signals[f"{block}.{end}"] = str(addr)
    return signals


STOPPING_SPEED_KMH = 30.0
CREEP_SPEED_KMH = 10.0
"""Creep speed, in scale km/h: what a train stopping at its far sensor runs
at from the creep point to that sensor (GLOSSARY.md, **Creep speed**,
`tc49.layout.momentum`, #1662)."""
COASTING_RATE_KMH_S = 5.0
"""The coasting rate, in scale km/h per second: what every train slows at
towards a lower speed its throttle's lever asks (GLOSSARY.md, **Coasting
rate**, `tc49.layout.momentum`, #1912)."""
SHUNTING_SPEED_KMH = 30.0
"""The shunting speed, in scale km/h: the fastest a throttle runs a train in
shunting (GLOSSARY.md, **Shunting speed**, `tc49.layout.momentum`, #1914)."""
SHUNTING_ACCELERATION_KMH_S = 30.0
"""Shunting's acceleration, in scale km/h per second, the same for every train
(GLOSSARY.md, **Shunting**, #1914)."""
SHUNTING_DECELERATION_KMH_S = 45.0
"""Shunting's deceleration, in scale km/h per second, the same for every train
(GLOSSARY.md, **Shunting**, #1914)."""
BLOCK_SPEED_MAX_KMH = 500.0
FAR = "far"
CENTERED = "centered"
BLOCK_SPEED_KEYS = {"passing_speed", "stopping_speed", "stop_position"}


def check_block_speed(value: Any, key: str, where: str) -> float:
    """Validate a block's `passing_speed` or `stopping_speed`: a number of
    scale km/h above 0 and at most `BLOCK_SPEED_MAX_KMH`, read as a float.
    The drawing and the layout both read the keys through here."""
    if (
        not isinstance(value, int | float)
        or isinstance(value, bool)
        or not 0 < value <= BLOCK_SPEED_MAX_KMH
    ):
        raise ValueError(
            f"{where}: {key} must be a number of scale km/h above 0 and at"
            f" most {BLOCK_SPEED_MAX_KMH:g}, got {value!r}"
        )
    return float(value)


def check_stop_position(value: Any, where: str) -> str:
    """Validate a block's `stop_position`: `far` or `centered`. The drawing
    and the layout both read the key through here."""
    if value not in (FAR, CENTERED):
        raise ValueError(
            f"{where}: stop_position must be '{FAR}' or '{CENTERED}', got {value!r}"
        )
    return value


def check_end(end: Any, blocks: dict[str, int], where: str) -> str:
    """Validate an '<block>.<A|B>' end reference and return it as a string."""
    block, dot, letter = str(end).partition(".")
    if not dot or letter not in ("A", "B"):
        raise ValueError(f"{where}: end '{end}' must be '<block>.A' or '<block>.B'")
    if block not in blocks:
        raise ValueError(f"{where}: end '{end}' names unknown block '{block}'")
    return str(end)


def block_of(end: str) -> str:
    """The block a validated '<block>.<A|B>' end reference belongs to, and a
    bare block name unchanged: partitioning on a dot that is not there gives
    the whole string back, so a caller reading either says it the one way."""
    return end.partition(".")[0]


def end_letter(end: str) -> str:
    """The 'A' or 'B' of a validated '<block>.<A|B>' end reference, and — a
    facing being written the same way — the 'A-to-B' or 'B-to-A' of one."""
    return end.partition(".")[2]


def opposite_end(end: str) -> str:
    """The other end of the same block: a block has exactly A and B."""
    return f"{block_of(end)}.{'B' if end_letter(end) == 'A' else 'A'}"


def connected_end(layout: Layout, candidate: str) -> str:
    """The end of `candidate`'s block that a connection holds: `candidate`
    itself where one holds it, the block's other end otherwise.

    A pure layout question, and the reason it is asked is that a **terminal
    block** is defined as a block with only one connected end. A terminal
    block is the only block where the candidate can be a wall and a connected
    end still exists, and it has exactly one of those, so the answer is never
    a second wall. A train whose nose points at a stub's buffer departs by
    the one connected end (#1489), and the scheduler turns it when that move
    is granted, so it leaves nose-first (#1518). Both the scheduler, which
    composes a drag from facing, and the dispatcher, which supplies a
    departure end for a request queued behind a route it has yet to choose
    (#135), ask the same
    question, so it is answered once here.
    """
    return candidate if candidate in layout.end_connection else opposite_end(candidate)


def departure_end(layout: Layout, lie: str) -> str:
    """The end a train lying `lie` in its block leaves it by: the other end
    of that block, or a terminal block's one connected end.

    `lie` is the way the train lies said either way — the end it came in
    through, `'<block>.A'`, or the **facing** it holds, `'<block>.A-to-B'`.
    The two are one trajectory: a train that came in at A nose-first and a
    train facing A-to-B both leave by B. The dispatcher holds the entered
    end and the scheduler the facing (#241). A facing whose nose is at a
    terminal block's buffer gives the connected end, where its tail is
    (#1489). The scheduler turns such a train when the move out is granted,
    so it leaves nose-first (#1518).

    The composed rule — `connected_end` applied to the far side of the end
    the train came in through — and the whole of what a strict pass-through
    means for one block (ADR-0001, GLOSSARY.md **facing**). Everything that
    settles where a train goes out asks it: the scheduler of a move it saw
    granted, the dispatcher of the route it has just committed to. It takes
    the end and not a route, since `lib` has no reason to know what a `Route`
    is and one of those callers does not have one to pass — reading the
    entered end off a route stays with the dispatcher (#155).
    """
    entered = lie if end_letter(lie) in ("A", "B") else facing_ends(lie)[0]
    return connected_end(layout, opposite_end(entered))


FACINGS = ("A-to-B", "B-to-A")
"""The two ways a train lies in its block, each written as the run from the
end its tail stands at to the end its nose points at: a train facing 'A-to-B'
has its nose at B. In a terminal block B may be the end no connection holds.

The whole vocabulary of a **facing** value, which is written `<block>.A-to-B`
on `tc49/schedule/state/facing` and bare in a scenario's placement, the block
being the `at` beside it. Stated as the run and not as the end reached because
the end alone cannot be read without the convention in front of you (#241)."""

HEAD = "head"
REAR = "rear"
LEADING_ENDS = (HEAD, REAR)
"""The two values of a train's **leading end**: which end of the train, in
its roster entry's car order, goes first when it runs the way it faces.
Written beside each facing on `tc49/schedule/state/facing` (#1510)."""


def facing_ends(facing: str) -> tuple[str, str]:
    """The two ends a facing runs between, tail first: a train facing
    '<block>.A-to-B' stands with its tail at '<block>.A' and its nose at
    '<block>.B', which may be a terminal block's buffer."""
    tail, _, nose = end_letter(facing).partition("-to-")
    return f"{block_of(facing)}.{tail}", f"{block_of(facing)}.{nose}"


def facing_towards(end: str) -> str:
    """The facing of a train whose nose points at `end`.

    The inverse of `facing_ends`'s nose, and how every site that settles a
    facing writes one down: what the layout answers is an end, and what the
    scheduler holds is a facing (ADR-0019)."""
    return f"{block_of(end)}.{'A-to-B' if end_letter(end) == 'B' else 'B-to-A'}"


def transit_ends(layout: Layout, block: str, transit: str) -> tuple[str, str] | None:
    """The two ends `transit` joins, the end on `block` first and the end
    across it second, or None where the layout holds no such transit or that
    transit crosses neither end of `block`.

    `transit` is qualified, `<connection>.<transit>`: the form
    `Layout.transits_at` gives, `Layout.conflicts` takes and the dispatcher
    holds in routes and locks. A connection the layout does not hold, a
    transit no connection here declares, an unqualified name and a block the
    transit does not reach all answer None.

    The end on `block` does not depend on which way a train is going over the
    transit: leaving, it is the departure end the train goes out through, and
    so the signal the aspect belongs to; entering, it is the arrival end the
    train comes in through. Neither is on the bus — `move_granted` names the
    transit and the block, and `route_chosen` names the route — so the
    dispatcher and the scheduler both read it from the layout here. The end
    across is what a binding handed a `move` asks: the command names the block
    the train is to end up in, and the block across the transit from there is
    the one it must be standing in now (ADR-0047). "Across" names the axis it
    reads along: the far end of a *block* is its second sensor, the one a
    train trips after the near one as it enters, so the name this lookup
    carried until #279 said a different axis in the very module a hardware
    binding reads.

    A consumer may not raise on a payload (BUS.md, rule 4), so names that came
    off the bus answer None rather than a `KeyError`. The pair is read
    together because a grant names both and neither is meaningful alone: a
    transit crossing no end of the block named leaves no end to face away
    from, and answering the other block's end instead would carry a frame the
    layout contradicts into facing. Nor is there a near end for a run there is
    no track for, and a command describing something the layout does not do
    has nothing to execute (#276).

    Where both ends of the transit are on `block` the pair comes back in the
    order the layout stores it.
    """
    connection, _, name = transit.partition(".")
    held = layout.connections.get(connection)
    ends = held.transits.get(name) if held is not None else None
    if ends is None:
        return None
    first, second = ends
    if block_of(first) == block:
        return first, second
    if block_of(second) == block:
        return second, first
    return None
