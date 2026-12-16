"""The railroad the layout app's suite drives, and the wiring around it.

Drawn here rather than taken from `layouts/`: this is the first app to act on
the hardware a drawing carries, and no committed railroad signals an end
(#286) — what the signals on the bench answer to is a fact of the physical
railroad, and the drawing is its record (ADR-0030). So the suite draws a
railroad that has some, with two ways through one connection and a point
shared between them the way a real crossover shares one.
"""

from collections.abc import Callable
from typing import Any

from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import AUTOMATIC

from tc49.layout import LayoutInterface
from tc49.layout.interface import (
    ARRIVAL_ALLOWANCE_S,
    SENSOR_SILENCE_S,
    THROTTLE_SILENCE_S,
)
from tc49.layout.momentum import STEP_S
from tc49.lib.layout import Layout
from tc49.lib.roster import (
    FORWARD,
    KEPT_OFF,
    LATCHING,
    MOMENTARY,
    REVERSE,
    Car,
    Colour,
    Coupled,
    Function,
    Roster,
    Train,
)
from tc49.lib.settings import (
    CLEAR_HOLD_S,
    CONFIRM_TIME_S,
    POINT_GAP_S,
    SCALE,
    mm_per_s,
)
from tc49.lib.speed_curve import (
    Points,
    SpeedCurve,
    curve_topic,
    said_curve,
)

ALIGN = "tc49/layout/align"
MOVE = "tc49/layout/move"
POWER_WANTED = "tc49/layout/power_wanted"
DRIVING_WANTED = "tc49/layout/driving_wanted"
TAKE_WANTED = "tc49/layout/take_wanted"
FUNCTION_WANTED = "tc49/layout/function_wanted"
THROTTLE_ALIVE = "tc49/layout/throttle_alive"
THROTTLE_WANTED = "tc49/layout/throttle_wanted"
MOMENTUM_WANTED = "tc49/layout/momentum_wanted"
PLACED = "tc49/dispatch/train_placed"
REMOVED = "tc49/dispatch/train_removed"
ASPECTS = "tc49/dispatch/state/aspects"
MOVING = "tc49/dispatch/state/moving"
ALLOCATION = "tc49/dispatch/state/allocation"
FACING = "tc49/schedule/state/facing"

RAILROAD = "tc49/layout/state/railroad"
POWER = "tc49/layout/state/power"
DRIVING = "tc49/layout/state/driving"
TAKEN = "tc49/layout/state/taken"
FUNCTIONS = "tc49/layout/state/functions"
SETTINGS = "tc49/layout/state/settings"
SETTINGS_WANTED = "tc49/layout/settings_wanted"
SENSOR = "tc49/layout/sensor"
UNKNOWN_SENSORS = "tc49/layout/state/unknown_sensors"
OVERDUE = "tc49/layout/state/overdue"
SET = "tc49/layout/state/set"
SPEEDS = "tc49/layout/state/speeds"
SETTLED_SENSOR = "tc49/layout/state/settled/sensor"
WANTED_TRACTION = "tc49/layout/state/wanted/traction"
WANTED_FUNCTION = "tc49/layout/state/wanted/function"
WANTED_POINT = "tc49/layout/state/wanted/point"
WANTED_SIGNAL = "tc49/layout/state/wanted/signal"
WANTED_TRACK = "tc49/layout/state/wanted/track"
DEVICE_TRACK = "tc49/layout/state/device/track"
DEVICE_LINK = "tc49/layout/state/device/link"
DEVICE_POINT = "tc49/layout/state/device/point"

POINTS: dict[str, list[dict[str, str]]] = {
    # The way over the crossover throws two, one of which the straight way
    # wants the other way about.
    "to_dn": [
        {"addr": "12", "position": "thrown"},
        {"addr": "13", "position": "thrown"},
    ],
    "straight": [{"addr": "12", "position": "closed"}],
}


def document() -> dict[str, Any]:
    """A layout document with signals at three ends and points on both ways."""
    return {
        "layout": "bench",
        "units": "mm",
        "blocks": {
            "up_w": {"length": 1000, "signals": {"B": "40"}},
            "up_e": {"length": 1000, "signals": {"A": "41"}},
            "dn_e": {"length": 1000, "signals": {"A": "41"}},
        },
        "connections": {
            "crossover": {
                "transits": {
                    "straight": ["up_w.B", "up_e.A"],
                    "to_dn": ["up_w.B", "dn_e.A"],
                },
                "points": POINTS,
            }
        },
    }


def railroad() -> Layout:
    return Layout.from_document(document())


BENCH_UP_KMH_S = 10.0
"""The bench locomotives' acceleration, in scale km/h per second. They state
the old 10, the rate every train had before #1564, so the existing timing
tests keep their numbers."""
BENCH_DOWN_KMH_S = 15.0
"""The bench locomotives' deceleration, in scale km/h per second. They state
the old 15, the rate every train had before #1564, so the existing timing
tests keep their numbers."""
BENCH_MAX_KMH = 500.0
"""The bench locomotives' maximum speed, in scale km/h: the highest a person
may set, so the existing timing tests are held to no maximum speed and keep
their numbers."""
BENCH_FULL_POWER = 100.0
"""The bench locomotives' full-power speed, as a percentage of their maximum
speed: all of it, so they gain speed at one rate up to any speed, as every
train did before #1575, and the existing timing tests keep their numbers."""


def loco(addr: str | None) -> Car:
    """One locomotive of the bench's stock, addressed or not. A car with no
    `addr` has no decoder and can be told nothing, which is a real car and the
    only kind the library rosters hold (ADR-0045)."""
    return Car(
        "bench-600",
        "locomotive",
        600,
        addr=addr,
        acceleration=BENCH_UP_KMH_S,
        deceleration=BENCH_DOWN_KMH_S,
        max_speed=BENCH_MAX_KMH,
        full_power=BENCH_FULL_POWER,
    )


def lit(addr: str | None, functions: dict[str, str]) -> Car:
    """A car of a model with functions, number to name as a catalogue writes
    them and in the order it declares them: the bench's lit stock (#849).
    Its horn is momentary (#975), its shunting `off` (rails49/.github#116)
    and every other function latching."""
    return Car(
        "bench-lit",
        "locomotive",
        600,
        functions={
            number: Function(
                name, {"horn": MOMENTARY, "shunting": KEPT_OFF}.get(name, LATCHING)
            )
            for number, name in functions.items()
        },
        addr=addr,
        acceleration=BENCH_UP_KMH_S,
        deceleration=BENCH_DOWN_KMH_S,
        max_speed=BENCH_MAX_KMH,
        full_power=BENCH_FULL_POWER,
    )


def stock() -> Roster:
    """The trains this railroad owns, drawn here as the railroad is: no
    committed roster addresses a car, the addresses being a fact of the
    physical stock rather than of a document anyone shares (ADR-0030).

    `freight_1` is the suite's ordinary train and carries **no** address —
    what most of these suites drive is a train nothing can be sent to, which
    is the case the traction write leaves alone. The three below it are what
    the traction suite drives: one addressed locomotive, a top-and-tail set
    with a `reverse` locomotive at the tail, and a set whose van has no
    decoder.

    `lit` is what the function suite drives: a coach with no decoder whose
    model declares headlights ahead of a locomotive that declares them too,
    with its momentary horn on two numbers, and a `reverse` locomotive at the
    tail with a bell.
    """
    return Roster(
        "bench",
        {
            "freight_1": Train((Coupled(loco(None)),), colour=Colour.ORANGE),
            "single": Train((Coupled(loco("3")),), colour=Colour.ORANGE),
            "topped": Train(
                (Coupled(loco("8")), Coupled(loco("4"), REVERSE)), colour=Colour.ORANGE
            ),
            "van": Train(
                (Coupled(loco("9")), Coupled(loco(None), FORWARD)), colour=Colour.ORANGE
            ),
            "lit": Train(
                (
                    Coupled(lit(None, {"0": "headlights"})),
                    Coupled(lit("5", {"0": "headlights", "3": "horn", "2": "horn"})),
                    Coupled(lit("6", {"0": "headlights", "1": "bell"}), REVERSE),
                ),
                colour=Colour.ORANGE,
            ),
        },
    )


class Unstamped(InProcessBus):
    """A bus that stamps nothing, so a value carries the stamp it was handed.

    What a binding on the other side of a broker can put on a topic, and what
    it takes to stage the reordering MQTT permits: the in-process bus stamps
    from a clock that only goes forwards, so a pair cannot arrive backwards
    on it (ADR-0008, #240). Two suites stage it — the aspects and the sensor
    rows — so it lives here beside the rest of the wiring.
    """

    def _stamped(self, payload: Payload) -> Payload:
        return payload


def settings_row(
    point_gap: float = POINT_GAP_S,
    throttle_silence: float = THROTTLE_SILENCE_S,
    sensor_silence: float = SENSOR_SILENCE_S,
    arrival_allowance: float = ARRIVAL_ALLOWANCE_S,
    short_blocks: bool = False,
    without_sensors: bool = False,
    confirm_time: float = CONFIRM_TIME_S,
    clear_hold: float = CLEAR_HOLD_S,
    scale: str = SCALE,
) -> Payload:
    """What `state/settings` says, less its stamp, for an app with this gap,
    these silences, this arrival allowance, this `short_blocks`, this
    `without_sensors`, this confirm time, this clear hold and this scale
    (#1125, #1130, #1149, #1188, #1286, #1316, rails49/.github#88,
    rails49/.github#90)."""
    return {
        "point_gap": point_gap,
        "short_blocks": short_blocks,
        "without_sensors": without_sensors,
        "throttle_silence": throttle_silence,
        "sensor_silence": sensor_silence,
        "arrival_allowance": arrival_allowance,
        "confirm_time": confirm_time,
        "clear_hold": clear_hold,
        "scale": scale,
    }


def wired(
    driving: str = AUTOMATIC,
    throttle_silence_s: float = THROTTLE_SILENCE_S,
    allocated: dict[str, str] | None = None,
    reread: Callable[[], Roster | None] | None = None,
    point_gap: float = 0.0,
    sensor_silence_s: float = SENSOR_SILENCE_S,
    reporting: bool = True,
    arrival_allowance_s: float = ARRIVAL_ALLOWANCE_S,
    confirm_time_s: float = CONFIRM_TIME_S,
    clear_hold_s: float = CLEAR_HOLD_S,
    scale: str = SCALE,
    layout: Layout | None = None,
) -> tuple[InProcessBus, LayoutInterface, Clock]:
    """A fresh app on a fresh bus with the clock the two of them share, its
    startup cascade delivered: the railroad is up, dark, and has heard nothing
    from the hardware.

    `allocated`: where the dispatcher's retained allocation says each train
    stands, held on the bus before the app is built, as a broker that
    outlived the last `layout` holds it (#960).

    `reread`: how the app reads the roster again for a train `stock()` lacks,
    the store's answer as `__main__` hands it over (ADR-0092, decision 2).

    `point_gap`: the wait after each point command (#1127), none unless a
    suite asks: what most of these suites drive has no business with how
    long a point takes to move, and `test_point_gap.py` drives the rest.

    `sensor_silence_s`: how long a sensor may go unheard before it reads
    unknown (#1151).

    `arrival_allowance_s`: how long a move this app drives may run without
    arriving before it is stopped and listed overdue (#1190).

    `confirm_time_s` and `clear_hold_s`: how long an `occupied` or `unknown`
    reading, and a `clear` one, must stand (rails49/.github#88).

    `scale`: the installation's scale, which turns scale km/h into mm/s on
    the track (rails49/.github#90).

    `layout`: the railroad, the bench (`railroad`) where not given.

    `reporting`: every sensor having reported `clear` and that level having
    stood, so a train this app drives is not stopped for a sensor nobody has
    heard (#1151). False for a suite asking what an app that has heard nothing
    does, or one whose fold starts from no level.

    Switched to `automatic` unless `driving` says otherwise. The app comes up
    `manual` (ADR-0079), where it writes no traction for a train no throttle
    holds, and what most of these suites drive is the grant this app turns
    into a speed.

    The clock comes back because the confirm time and the clear hold are
    measured against it and the suite drives it directly — nothing here
    sleeps (#288)."""
    clock = Clock()
    bus = InProcessBus(clock)
    if allocated is not None:
        bus.publish(ALLOCATION, {"trains": allocated, "crossing": {}, "occupied": {}})
    app = LayoutInterface(
        bus,
        layout or railroad(),
        stock(),
        clock,
        throttle_silence_s,
        reread=reread,
        point_gap=point_gap,
        sensor_silence_s=sensor_silence_s,
        arrival_allowance_s=arrival_allowance_s,
        confirm_time_s=confirm_time_s,
        clear_hold_s=clear_hold_s,
        scale=scale,
    )
    bus.drain()
    if reporting:
        report(bus)
        settle(bus, app, clock, max(confirm_time_s, clear_hold_s))
        # Back to where it started, these suites reading times from zero: the
        # reports stand as heard at zero, and the silence runs from there.
        clock.now = 0.0
    if driving == AUTOMATIC:
        switches(bus, AUTOMATIC)
    return bus, app, clock


def unhurried(
    driving: str = AUTOMATIC, layout: Layout | None = None
) -> tuple[InProcessBus, LayoutInterface, Clock]:
    """`wired`, with no sensor and no throttle ever silent: for a test whose
    speeds take longer to reach under momentum than the installation's
    silences last (`runs`, rails49/.github#90)."""
    return wired(
        driving=driving,
        throttle_silence_s=NEVER_SILENT_S,
        sensor_silence_s=NEVER_SILENT_S,
        layout=layout,
    )


def build(driving: str = AUTOMATIC) -> tuple[InProcessBus, LayoutInterface]:
    """The same, for a suite with no business with time."""
    bus, app, _clock = wired(driving=driving)
    return bus, app


def heard(bus: InProcessBus, topic_filter: str) -> list[tuple[str, Payload]]:
    """Everything published under `topic_filter` from here on, in order —
    plus whatever retained value a state filter is owed on subscribing."""
    seen: list[tuple[str, Payload]] = []
    bus.subscribe(topic_filter, lambda topic, payload: seen.append((topic, payload)))
    return seen


def commanded(bus: InProcessBus) -> list[tuple[str, Payload]]:
    """Every traction write from here on, in order."""
    return heard(bus, WANTED_TRACTION + "/#")


def speeds(written: list[tuple[str, Payload]]) -> list[tuple[str, float]]:
    """Those writes as address and speed, which is what these suites assert:
    the stamp and the repeated address are the row's shape rather than this
    write's news, and the address on the topic is the one in the payload."""
    return [
        (str(payload["addr"]), float(payload["speed"])) for _topic, payload in written
    ]


def levels(bus: InProcessBus) -> list[tuple[str, object]]:
    """Each sensor's settled level from here on, as a list that grows, in order:
    the sensor and the level, on `state/settled/sensor`. What the rows already
    retained hand over on subscribing is not from here on."""
    seen: list[tuple[str, object]] = []
    bus.subscribe(
        SETTLED_SENSOR + "/#",
        lambda _topic, row: seen.append((str(row["addr"]), row["occupancy"])),
    )
    bus.drain()
    seen.clear()
    return seen


def energised(bus: InProcessBus) -> None:
    """The hardware reporting a live railroad, which is the only thing that
    puts `state/power` on `on`."""
    bus.publish(DEVICE_TRACK, {"power": "on"})
    bus.drain()


def drains(bus: InProcessBus) -> None:
    """A person asking for a drain: the supply stays on while each moving
    train stops (ADR-0078)."""
    bus.publish(POWER_WANTED, {"power": "draining"})
    bus.drain()


def moves(bus: InProcessBus, moving: bool) -> None:
    """The dispatcher stating whether any train is moving — the row a drain
    ends on (ADR-0078)."""
    bus.publish(MOVING, {"moving": moving})
    bus.drain()


def stand(bus: InProcessBus, train: str, block: str) -> None:
    """A hand put a train down and the dispatcher accepted it."""
    bus.publish(PLACED, {"train": train, "block": block})
    bus.drain()


def removed(bus: InProcessBus, train: str) -> None:
    """A hand lifted the train off and the dispatcher accepted it."""
    bus.publish(REMOVED, {"train": train})
    bus.drain()


def faces(bus: InProcessBus, **facing: str) -> None:
    """The scheduler saying which way each train points, as it holds it: the
    run each would make across its block (ADR-0019). The whole map, since that
    is what the state topic carries, and each train leading with its head
    (#1510)."""
    bus.publish(
        FACING, {"facing": dict(facing), "leading": dict.fromkeys(facing, "head")}
    )
    bus.drain()


def leads(bus: InProcessBus, facing: dict[str, str], leading: dict[str, str]) -> None:
    """The scheduler's facing row with each train's leading end as stated,
    `head` or `rear` (#1513)."""
    bus.publish(FACING, {"facing": facing, "leading": leading})
    bus.drain()


def line(kmh: float) -> Points:
    """The points of a straight line to `kmh` scale km/h at fraction 1, in N."""
    return ((1.0, mm_per_s(kmh, "N")),)


def curve(addr: str, points: Points) -> Payload:
    """The speed curve row of the locomotive at `addr`, less its stamp,
    measured up to its top (rails49/.github#90, #1534)."""
    top = points[-1][1]
    return said_curve(SpeedCurve(addr, points, top, 1, top))


def fitted(bus: InProcessBus, addr: str, points: Points) -> None:
    """`curves` saying the speed curve of the locomotive at `addr`."""
    bus.publish(curve_topic(addr), curve(addr, points))
    bus.drain()


THROTTLE = "t-1"
"""The id the suite's throttle minted when its page opened."""

NEVER_SILENT_S = 1e9
"""A sensor silence or a throttle silence no run here outlasts, for a suite
whose speeds take longer to reach than the installation's silences
(`runs`)."""


def switches(bus: InProcessBus, driving: str) -> None:
    """A person switching the railroad's driving mode (ADR-0079)."""
    bus.publish(DRIVING_WANTED, {"driving": driving})
    bus.drain()


def takes(bus: InProcessBus, train: str, throttle: str = THROTTLE) -> None:
    """A throttle taking a train (ADR-0079)."""
    bus.publish(TAKE_WANTED, {"train": train, "throttle": throttle})
    bus.drain()


def gives(bus: InProcessBus, train: str) -> None:
    """The train released, whoever holds it: the gesture a throttle makes
    letting go and a panel makes forcing it."""
    bus.publish(TAKE_WANTED, {"train": train, "throttle": None})
    bus.drain()


def switches_function(
    bus: InProcessBus,
    train: str,
    function: str,
    on: bool,
    throttle: str | None = THROTTLE,
) -> None:
    """A person pressing one of the train's functions on their throttle, by
    the name the catalogue gives it (#849). A `throttle` of None is the frame
    that names none."""
    payload: Payload = {"train": train, "function": function, "on": on}
    if throttle is not None:
        payload["throttle"] = throttle
    bus.publish(FUNCTION_WANTED, payload)
    bus.drain()


def alive(bus: InProcessBus, throttle: str = THROTTLE) -> None:
    """A throttle saying it is still there."""
    bus.publish(THROTTLE_ALIVE, {"throttle": throttle})
    bus.drain()


def turns(
    bus: InProcessBus,
    train: str,
    speed: float,
    throttle: str = THROTTLE,
    at_once: bool | None = None,
    braking: bool | None = None,
    shunting: bool | None = None,
) -> None:
    """A person's lever, signed for the train — positive is the way the train
    points, whichever way round its locomotives are wired. `at_once` (#1851),
    `braking` (#1913) and `shunting` (#1914) go in the frame where given."""
    payload: Payload = {"train": train, "speed": speed, "throttle": throttle}
    if at_once is not None:
        payload["at_once"] = at_once
    if braking is not None:
        payload["braking"] = braking
    if shunting is not None:
        payload["shunting"] = shunting
    bus.publish(THROTTLE_WANTED, payload)
    bus.drain()


def tunes(
    bus: InProcessBus,
    train: str,
    up: float,
    down: float,
    full_power: float,
    throttle: str = THROTTLE,
) -> None:
    """A person tuning the train's acceleration and deceleration on their
    throttle, in scale km/h per second, and its full-power speed, in scale
    km/h (#1566, #1577)."""
    bus.publish(
        MOMENTUM_WANTED,
        {
            "train": train,
            "throttle": throttle,
            "acceleration": up,
            "deceleration": down,
            "full_power_speed": full_power,
        },
    )
    bus.drain()


def align(
    bus: InProcessBus,
    connection: str,
    transit: str,
    reported: tuple[str, ...] = (),
) -> None:
    """The command the dispatcher sends before each grant, carrying the points
    the way needs — read off the layout, as the dispatcher reads them. A point
    is reported where its address is in `reported`, none by default
    (ADR-0097)."""
    bus.publish(
        ALIGN,
        {
            "connection": connection,
            "transit": transit,
            "points": [
                {**point, "reported": point["addr"] in reported}
                for point in POINTS.get(transit, [])
            ],
        },
    )
    bus.drain()


def lies(bus: InProcessBus, addr: str, position: str) -> None:
    """A translator saying where the point at `addr` lies (ADR-0097)."""
    bus.publish(f"{DEVICE_POINT}/{addr}", {"addr": addr, "position": position})
    bus.drain()


def move(
    bus: InProcessBus,
    train: str,
    connection: str,
    transit: str,
    into: str,
    *,
    last: bool,
) -> None:
    """The command the dispatcher sends: a train across a transit into a block.
    How fast is the interface's to work out, from the block the train's
    front is in and its far signal (#1659). `last` is whether the train's
    request ends in that block (#1681)."""
    bus.publish(
        MOVE,
        {
            "train": train,
            "connection": connection,
            "transit": transit,
            "into": into,
            "last": last,
        },
    )
    bus.drain()


def reads(bus: InProcessBus, end: str, level: str, reason: str | None = None) -> None:
    """One detector saying what it sees at the block end it watches. A
    `reason` is free text a person reads and rides only with `unknown`."""
    payload: Payload = {"addr": end, "occupancy": level}
    if reason is not None:
        payload["reason"] = reason
    bus.publish(SENSOR, payload)
    bus.drain()


def sensors() -> list[str]:
    """Every sensor of the bench railroad, sorted as the row sorts them."""
    return sorted(f"{block}.{end}" for block in document()["blocks"] for end in "AB")


def unheard() -> list[Payload]:
    """What the row says of the bench railroad with nothing heard (#1151)."""
    return [
        {"sensor": end, "reason": "no report since start", "reported": False}
        for end in sensors()
    ]


def report(bus: InProcessBus, level: str = "clear", but: tuple[str, ...] = ()) -> None:
    """The detectors' once-a-second report, every sensor saying `level` bar
    those named in `but`."""
    for end in sensors():
        if end not in but:
            reads(bus, end, level)


def elapse(clock: Clock, seconds: float) -> None:
    """Time passing, driven rather than slept: the run clock takes an instant
    and a wait is a span, so the addition is said once here."""
    clock.advance(clock.now + seconds)


def settle(
    bus: InProcessBus,
    app: LayoutInterface,
    clock: Clock,
    after: float = max(CONFIRM_TIME_S, CLEAR_HOLD_S),
) -> None:
    """Time passing and the loop's owner acting on it: the longer of the
    confirm time and the clear hold as they start, so every level waiting has
    stood, or `after` where a suite says how long."""
    elapse(clock, after)
    app.settle()
    bus.drain()


def runs(bus: InProcessBus, app: LayoutInterface, clock: Clock, seconds: float) -> None:
    """Time passing in steps of `STEP_S`, `settle()` and `drain()` at each, as
    the loop does: what a speed changing under momentum takes
    (rails49/.github#90)."""
    for _step in range(round(seconds / STEP_S)):
        settle(bus, app, clock, after=STEP_S)


def covered(
    written: list[tuple[float, float]], until: float, scale: str = "N"
) -> float:
    """How far the traction writes `written` carry a train by `until`, in
    mm on the track at `scale`: each write is the run-clock reading and the
    speed in scale km/h, in the order written, and each speed holds from its
    write to the next, or to `until` (#1662)."""
    run = 0.0
    for (at, kmh), (then, _next) in zip(written, [*written[1:], (until, 0.0)]):
        run += mm_per_s(abs(kmh), scale) * (min(then, until) - min(at, until))
    return run


# A step more than the confirm time: `LayoutInterface.settle` compares
# `count.since + confirm_time <= clock.now` unrounded, and three unrounded
# steps from a report can sum short of the confirm time.
ARRIVAL_S = CONFIRM_TIME_S + STEP_S
"""How long after a far sensor's `occupied` report the arrival has been."""


def arrives(
    bus: InProcessBus, app: LayoutInterface, clock: Clock, seconds: float = ARRIVAL_S
) -> None:
    """Time passing until a far sensor's `occupied` report has stood, in
    steps as the loop makes it pass (`runs`), so the arrival's `0.0` is
    written: what a test that reads the stop after that report lets pass
    (#1687)."""
    runs(bus, app, clock, seconds)
