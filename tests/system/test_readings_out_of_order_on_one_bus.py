"""#1490, #1441 and a hand over the layout, replayed as readings with every app
on one bus (#1502, spec #1492).

`layout`, the scheduler and the dispatcher on the line of four
blocks of `test_far_sensor_stop.py`, with `tc49.lib.invariants` held
throughout. `freight` stands in `a`, nose to `a.B`. It is one locomotive, so
it is shorter than the run from one block's exit sensor to the next block's
entry sensor. The sensors are told what the steel would make them read, and
what the obstruction, the intruder or the hand adds. Each detector reports
once a second, as a camera does, so no sensor goes silent over a long wait.

Times are seconds from the moment the train's nose comes into `b`, the block
it runs through.
"""

from tc49.layout.interface import STEP_S
from tc49.lib.bus import Payload
from tc49.lib.inventory import INBOUND
from tc49.lib.settings import CLEAR_HOLD_S, CONFIRM_TIME_S
from tests.layout.railroad import reads, settle
from tests.system.test_far_sensor_stop import BLOCKS, TRAIN, Railroad

DISPUTED = "tc49/dispatch/state/disputed"
ASPECTS = "tc49/dispatch/state/aspects"
ALLOCATION = "tc49/dispatch/state/allocation"
WITHDRAW_WANTED = "tc49/layout/withdraw_wanted"
MOVE_WITHDRAWN = "tc49/layout/move_withdrawn"
MOVE_GRANTED = "tc49/dispatch/move_granted"
GRANT_REFUSED = "tc49/dispatch/grant_refused"
LOCK_RELEASED = "tc49/dispatch/lock_released"
REQUEST_COMPLETED = "tc49/dispatch/request_completed"
TRACTION = "tc49/layout/state/wanted/traction/"

Reading = tuple[float, str, str]
"""When, which sensor, and what it reads."""

INTO_B: list[Reading] = [
    (-1.0, "a.B", "clear"),
    (0.0, "b.A", "occupied"),
    (1.0, "b.A", "clear"),
]
"""The train leaves `a` and comes into `b` on the move it was granted, its
tail seen in."""


class Replay:
    """`Railroad` with time counted from `INTO_B`'s head in, 2 s after the
    request goes in. Every message the bus carried is kept with the time it
    came, and each detector says what it sees once a second while time
    passes."""

    def __init__(self) -> None:
        self.railroad = Railroad()
        self.bus = self.railroad.bus
        self.clock = self.railroad.clock
        self.levels = {f"{block}.{end}": "clear" for block in BLOCKS for end in "AB"}
        self.levels["a.B"] = "occupied"
        self.carried: list[tuple[float, str, Payload]] = []
        self.bus.subscribe("#", self._keep)
        self.start = self.clock.now + 2.0
        self.reported = self.now()

    def _keep(self, topic: str, payload: Payload) -> None:
        self.carried.append((self.now(), topic, payload))

    def now(self) -> float:
        return round(self.clock.now - self.start, 6)

    def requests(self, dest: str) -> None:
        self.railroad.requests(dest)

    def to(self, at: float) -> None:
        """Time passing to `at` as the loop makes it pass, every detector
        saying again what it sees once a second."""
        while self.now() < at:
            if self.now() - self.reported >= 1.0:
                self.reported = self.now()
                for end, level in self.levels.items():
                    reads(self.bus, end, level)
            step = round(min(STEP_S, at - self.now()), 6)
            settle(self.bus, self.railroad.app, self.clock, after=step)

    def replay(self, readings: list[Reading]) -> None:
        for at, end, level in sorted(readings):
            self.to(at)
            self.levels[end] = level
            reads(self.bus, end, level)

    def heard(
        self, topic: str, since: float = float("-inf"), until: float = float("inf")
    ) -> list[tuple[float, Payload]]:
        return [
            (t, p) for t, top, p in self.carried if top == topic and since <= t < until
        ]

    def into(self, topic: str) -> list[str]:
        """The block each move on `topic` enters, in order."""
        return [str(payload["into"]) for _t, payload in self.heard(topic)]

    def disputes(self) -> list[list[str]]:
        """Every value `state/disputed` took, in order, a value repeated
        once."""
        values: list[list[str]] = []
        for _t, payload in self.heard(DISPUTED):
            blocks = list(payload["blocks"])
            if not values or values[-1] != blocks:
                values.append(blocks)
        return values

    def written(
        self, since: float = float("-inf"), until: float = float("inf")
    ) -> list[tuple[float, float]]:
        """Every speed written to the train, with when."""
        return [
            (t, float(payload["speed"]))
            for t, topic, payload in self.carried
            if topic.startswith(TRACTION) and since <= t < until
        ]

    def stops(
        self, since: float = float("-inf"), until: float = float("inf")
    ) -> list[float]:
        """When the train was written `0.0`."""
        return [t for t, speed in self.written(since, until) if speed == 0.0]

    def row(self, topic: str) -> Payload:
        """A state row as it stands, without its stamp."""
        return {k: v for k, v in self.bus.last_values[topic].items() if k != "at"}


def arrived(at: float, reading: float) -> bool:
    """Whether a train with no further move written `0.0` at `at` was
    written it at the turn its far sensor's `occupied` at `reading` had
    stood (#1687): the confirm time later, give or take the rounding of the
    run clock, which can make it a step later."""
    stood = reading + CONFIRM_TIME_S
    return stood - 1e-6 <= at <= stood + STEP_S + 1e-6


# -- #1490 --------------------------------------------------------------------

OBSTRUCTED = [
    *INTO_B,
    (4.86, "c.A", "occupied"),
    (30.10, "b.B", "occupied"),
    (87.48, "c.A", "clear"),
    (89.0, "b.B", "clear"),
    (92.0, "c.A", "occupied"),
    (93.0, "c.A", "clear"),
    (100.0, "c.B", "occupied"),
]
"""The recording behind #1490 at its offsets from the head coming into `b`
(spec #1492, Further Notes): `c.A` reads 4.86 s in, `b.B` 30.10 s in, and
`c.A` reads `clear` 87.48 s in. Then the train's own readings into `c`."""


def test_1490_an_obstruction_on_the_entry_sensor_ahead_stops_the_train_short() -> None:
    """`c` is disputed and the move into it taken back. The train stops at
    `b.B`, and is granted the move again and runs on when `c.A` reads
    `clear`."""
    replay = Replay()
    replay.requests("c.A")
    replay.replay(OBSTRUCTED)
    replay.to(105.0)

    assert replay.disputes() == [[], ["c"], []]
    disputed = min(t for t, p in replay.heard(DISPUTED) if p["blocks"])
    assert 4.86 <= disputed < 30.10
    [(asked, wanted)] = replay.heard(WITHDRAW_WANTED)
    assert wanted == {"train": TRAIN, "transit": "bc.t", "into": "c"}
    assert 4.86 <= asked < 30.10
    assert [p["into"] for _t, p in replay.heard(MOVE_WITHDRAWN)] == ["c"]

    # Nothing is written at the take-back. The train stops at `b.B`, which
    # it reaches at creep speed, 30 s at 30 km/h being past the point in a
    # 1000 mm block where it slows to it, and then at `c.B`.
    at_b, at_c = replay.stops()
    assert arrived(at_b, 30.10)
    assert arrived(at_c, 100.0)

    # Granted again once `c.A` has read `clear` for the clear hold.
    assert replay.into(MOVE_GRANTED) == ["b", "c", "c"]
    [(again, _)] = replay.heard(MOVE_GRANTED, since=30.10)
    assert 87.48 + CLEAR_HOLD_S <= again < 89.0
    started = replay.written(since=again, until=100.0)
    assert started and all(speed > 0.0 for _t, speed in started)

    # Nothing of `b` or the transit goes before the train's own readings, and
    # the request completes with the train in `c`.
    for t, payload in replay.heard(LOCK_RELEASED):
        resources = set(payload["resources"])
        if resources & {"b", "bc.t"}:
            assert t >= 92.0, (t, resources)
    [(completed, _)] = replay.heard(REQUEST_COMPLETED)
    assert completed >= 92.0
    assert replay.row(ALLOCATION)["trains"] == {TRAIN: "c"}


def test_1490_a_short_disturbance_costs_the_train_no_stop() -> None:
    """The same, with `c.A` reading `clear` again before the train reaches
    `b.B`: the move is granted again, and the train runs into `c` without
    stopping."""
    replay = Replay()
    replay.requests("c.A")
    replay.replay(
        [
            *INTO_B,
            (4.86, "c.A", "occupied"),
            (7.86, "c.A", "clear"),
            (30.10, "b.B", "occupied"),
            (32.0, "b.B", "clear"),
            (35.0, "c.A", "occupied"),
            (36.0, "c.A", "clear"),
            (43.0, "c.B", "occupied"),
        ]
    )
    replay.to(48.0)

    assert replay.disputes() == [[], ["c"], []]
    [(asked, _)] = replay.heard(WITHDRAW_WANTED)
    assert [p["into"] for _t, p in replay.heard(MOVE_WITHDRAWN)] == ["c"]
    assert replay.into(MOVE_GRANTED) == ["b", "c", "c"]
    [(again, _)] = replay.heard(MOVE_GRANTED, since=asked)
    assert again < 30.10

    [at_c] = replay.stops()
    assert arrived(at_c, 43.0)
    [(completed, _)] = replay.heard(REQUEST_COMPLETED)
    assert completed >= 35.0
    assert replay.row(ALLOCATION)["trains"] == {TRAIN: "c"}


def test_two_readings_ahead_in_one_turn_ask_the_move_back_once() -> None:
    """Both sensors of `c` read `occupied` in the same instant. The move is
    asked back once, and the move granted again when they read `clear` is
    one `layout` takes: the train runs into `c` without stopping."""
    replay = Replay()
    replay.requests("c.A")
    replay.replay(
        [
            *INTO_B,
            (4.86, "c.A", "occupied"),
            (4.86, "c.B", "occupied"),
            (7.86, "c.A", "clear"),
            (7.86, "c.B", "clear"),
            (30.10, "b.B", "occupied"),
            (32.0, "b.B", "clear"),
            (35.0, "c.A", "occupied"),
            (36.0, "c.A", "clear"),
            (43.0, "c.B", "occupied"),
        ]
    )
    replay.to(48.0)

    assert [p["into"] for _t, p in replay.heard(WITHDRAW_WANTED)] == ["c"]
    assert [p["into"] for _t, p in replay.heard(MOVE_WITHDRAWN)] == ["c"]
    assert replay.into(MOVE_GRANTED) == ["b", "c", "c"]
    [at_c] = replay.stops()
    assert arrived(at_c, 43.0)
    assert replay.row(ALLOCATION)["trains"] == {TRAIN: "c"}


# -- #1441 --------------------------------------------------------------------


def test_1441_a_reading_at_the_end_away_from_a_standing_train_holds_it() -> None:
    """`freight` comes into `b` by a move and stops at `b.B`. Something comes
    in over `b.A`, the end away from it. `b` is disputed and the train is
    granted nothing while it is; when `b.A` reads `clear` it is granted its
    move."""
    replay = Replay()
    replay.requests("b.A")
    replay.replay([*INTO_B, (10.0, "b.B", "occupied")])
    replay.to(15.0)
    assert len(replay.heard(REQUEST_COMPLETED)) == 1
    assert replay.row(DISPUTED) == {"blocks": []}

    replay.replay([(20.0, "b.A", "occupied")])
    replay.to(25.0)
    assert replay.row(DISPUTED) == {"blocks": ["b"]}

    replay.requests("c.A")
    replay.to(40.0)
    assert replay.heard(MOVE_GRANTED, since=20.0) == []
    refusals = [p["obstacles"] for _t, p in replay.heard(GRANT_REFUSED, since=20.0)]
    assert refusals and all(
        obstacles == [{"resource": "b", "holder": ""}] for obstacles in refusals
    )
    assert replay.row(ASPECTS)["aspects"]["b.B"] == "stop"
    assert replay.heard(WITHDRAW_WANTED) == []
    assert replay.heard(MOVE_WITHDRAWN) == []
    assert replay.stops(since=20.0) == []
    assert replay.row(ALLOCATION)["trains"] == {TRAIN: "b"}

    replay.replay([(40.0, "b.A", "clear")])
    replay.to(45.0)
    assert replay.row(DISPUTED) == {"blocks": []}
    [(granted, payload)] = replay.heard(MOVE_GRANTED, since=20.0)
    assert payload["into"] == "c"
    assert 40.0 + CLEAR_HOLD_S <= granted < 45.0
    assert replay.written(since=granted)[-1][1] > 0.0


# -- a hand -------------------------------------------------------------------

TO_D: list[tuple[Reading, set[str]]] = [
    ((-1.0, "a.B", "clear"), {"a", "ab.t"}),
    ((0.0, "b.A", "occupied"), {"ab.t", "b"}),
    ((1.0, "b.A", "clear"), {"b"}),
    ((20.0, "b.B", "occupied"), {"b", "bc.t"}),
    ((22.0, "b.B", "clear"), {"b", "bc.t"}),
    ((24.0, "c.A", "occupied"), {"bc.t", "c"}),
    ((25.0, "c.A", "clear"), {"c"}),
    ((32.0, "c.B", "occupied"), {"c", "cd.t"}),
    ((34.0, "c.B", "clear"), {"c", "cd.t"}),
    ((36.0, "d.A", "occupied"), {"cd.t", "d"}),
    ((37.0, "d.A", "clear"), {"d"}),
    ((44.0, "d.B", "occupied"), {"d"}),
]
"""`freight` from `a` to `d`, each reading with what the train is on once it
has come: past an exit sensor it may still be on the last of its block."""

HAND: list[Reading] = [
    (at, end, level)
    for start, end in [
        (5.0, "a.A"),
        (5.0, "c.A"),
        (6.5, "c.B"),
        (8.0, "d.A"),
        (9.0, "d.B"),
    ]
    for at, level in [(start, "occupied"), (start + 3.0, "clear")]
]
"""A hand over the layout while the train's head is between `b.A` and
`b.B`: two sensors of different blocks in the same instant, three more
within 4 s, each `occupied` for 3 s. None is the exit sensor of a block the
train is leaving, nor the far sensor of the block its head is in (#1501)."""


def runs_to_d(hand: list[Reading]) -> Replay:
    """`freight` sent to `d.A` and run there, with `hand` read on the way.
    Each `lock_released` is checked against what the train is on."""
    replay = Replay()
    on = {"a"}

    def released(_topic: str, payload: Payload) -> None:
        under = on & set(payload["resources"])
        assert not under, f"{sorted(under)} released at {replay.now()} under the train"

    replay.bus.subscribe(LOCK_RELEASED, released)
    replay.requests("d.A")
    for reading in sorted([*((r, None) for r in hand), *TO_D], key=lambda r: r[0][0]):
        (at, end, level), now_on = reading
        replay.to(at)
        if now_on is not None:
            on = now_on
        replay.levels[end] = level
        reads(replay.bus, end, level)
    replay.to(50.0)
    return replay


def test_a_hand_over_the_layout_leaves_the_run_as_it_was() -> None:
    """Every dispute the hand made ends when it leaves. No gesture is sent,
    the train runs to `d` without stopping short, its request completes, and
    the lock table is what the run without the hand leaves."""
    alone = runs_to_d([])
    replay = runs_to_d(HAND)

    assert alone.disputes() == [[]]
    blocks = {block for value in replay.disputes() for block in value}
    assert blocks == {"a", "c", "d"}
    assert replay.disputes()[-1] == []
    assert [p["into"] for _t, p in replay.heard(WITHDRAW_WANTED)] == ["c"]
    assert [p["into"] for _t, p in replay.heard(MOVE_WITHDRAWN)] == ["c"]

    assert [t for t, topic, _p in replay.carried if t >= 5.0 and topic in INBOUND] == []

    assert alone.into(MOVE_GRANTED) == ["b", "c", "d"]
    assert replay.into(MOVE_GRANTED) == ["b", "c", "c", "d"]
    [at_d] = replay.stops()
    assert arrived(at_d, 44.0)
    assert len(replay.heard(REQUEST_COMPLETED)) == 1
    assert replay.row(ALLOCATION) == alone.row(ALLOCATION)
    assert replay.row(DISPUTED) == alone.row(DISPUTED)
    assert replay.row(ALLOCATION)["trains"] == {TRAIN: "d"}
