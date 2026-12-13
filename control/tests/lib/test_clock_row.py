"""The fast clock's row as a layout binding holds it: said at each beat and
at once when a person sets it, standing while the binding states power `off`
(#1350), and what is kept with the railroad (ADR-0090)."""

import time
from collections.abc import Callable
from typing import cast

from tc49.lib.bus import InProcessBus, Payload
from tc49.lib.clock import Clock
from tc49.lib.clock_row import (
    CLOCK,
    CLOCK_WANTED,
    FastClockRow,
    kept_by,
    kept_by_installation,
    loaded,
)
from tc49.lib.documents import Documents
from tc49.lib.fast_clock import FastClock, KeptClock
from tc49.lib.settings import KeptInstallation, kept_installation

POWER = "tc49/layout/state/power"
"""Where a layout binding states its power, which the clock stands by."""

SIX = 6 * 3600
"""06:00, the start time the railroad under test keeps."""


class Monotonic:
    """A real clock a test moves by hand."""

    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def clocked(
    kept: list[KeptClock] | None = None,
) -> tuple[InProcessBus, Monotonic, Callable[[], None], list[Payload]]:
    """The fast clock's row on a bus whose binding states power `on`, started
    at 07:00:30 at a speed-up of 1 on a railroad that keeps 07:00, the beat
    that says it, and what it says. What it keeps goes in `kept`."""
    bus = InProcessBus(Clock())
    bus.publish(POWER, {"power": "on"})
    monotonic = Monotonic()
    said: list[Payload] = []
    bus.subscribe(CLOCK, lambda _topic, payload: said.append(payload))
    row = FastClockRow(
        bus,
        FastClock(7 * 3600 + 30, 1.0, monotonic.now),
        KeptClock(7 * 3600, 1.0),
        monotonic,
        (kept if kept is not None else []).append,
    )

    def beat() -> None:
        row.say()
        bus.drain()

    bus.drain()
    beat()
    return bus, monotonic, beat, said


def test_a_new_time_is_said_at_once_and_counted_on_from() -> None:
    bus, monotonic, beat, said = clocked()
    monotonic.now += 10
    bus.publish(CLOCK_WANTED, {"time": 9 * 3600})
    bus.drain()
    monotonic.now += 5
    beat()
    assert [row["time"] for row in said] == [7 * 3600 + 30, 9 * 3600, 9 * 3600 + 5]
    assert said[-1]["speed_up"] == 1


def test_a_new_speed_up_runs_from_where_the_clock_stood() -> None:
    bus, monotonic, beat, said = clocked()
    monotonic.now += 60
    bus.publish(CLOCK_WANTED, {"speed_up": 8})
    bus.drain()
    monotonic.now += 1
    beat()
    assert [row["time"] for row in said[1:]] == [7 * 3600 + 90, 7 * 3600 + 98]
    assert said[-1]["speed_up"] == 8


def test_a_new_time_is_kept_as_the_start_rounded_down_to_the_minute() -> None:
    """Setting the time saves it as the start time (ADR-0090, decision 3),
    with the speed-up the clock runs at."""
    kept: list[KeptClock] = []
    bus, _, _, _ = clocked(kept)
    bus.publish(CLOCK_WANTED, {"time": 9 * 3600 + 59})
    bus.drain()
    assert kept == [KeptClock(9 * 3600, 1.0)]


def test_a_time_on_a_later_day_is_said_whole_and_kept_as_its_time_of_day() -> None:
    """A set on day 1 at 06:30:40 reads on day 1 and saves `start: "06:30"`."""
    kept: list[KeptClock] = []
    bus, _, _, said = clocked(kept)
    day_1 = 86400 + 6 * 3600 + 30 * 60 + 40
    bus.publish(CLOCK_WANTED, {"time": day_1})
    bus.drain()
    assert said[-1]["time"] == day_1
    assert [one.document()["start"] for one in kept] == ["06:30"]


def test_a_new_speed_up_is_kept_with_the_start_it_had() -> None:
    """Where the clock stands is not kept, only what a person set: the
    railroad still starts at 07:00, now at 8."""
    kept: list[KeptClock] = []
    bus, monotonic, _, _ = clocked(kept)
    monotonic.now += 600
    bus.publish(CLOCK_WANTED, {"speed_up": 8})
    bus.publish(CLOCK_WANTED, {"time": 18 * 3600, "speed_up": 4})
    bus.drain()
    assert kept == [KeptClock(7 * 3600, 8.0), KeptClock(18 * 3600, 4.0)]


def test_a_clock_that_runs_keeps_nothing() -> None:
    """The store is written only when a person sets the clock, so the backup
    has nothing new to save while it runs (ADR-0090)."""
    kept: list[KeptClock] = []
    _, monotonic, beat, _ = clocked(kept)
    for _ in range(3):
        monotonic.now += 1
        beat()
    assert kept == []


def test_a_clock_gesture_that_cannot_be_read_says_nothing() -> None:
    """Dropped as any malformed gesture is (ADR-0034): no row, and the clock
    runs on as it was."""
    kept: list[KeptClock] = []
    bus, _, _, said = clocked(kept)
    for payload in ({}, {"time": -1}, {"speed_up": 0}, {"time": 1, "speed_up": -1}):
        bus.publish(CLOCK_WANTED, payload)
    bus.drain()
    assert len(said) == 1
    assert kept == []


def loaded_on(
    kept: KeptClock | None, keeping: list[KeptClock]
) -> tuple[InProcessBus, list[Payload]]:
    """The row a build starts on a railroad keeping `kept`, at 14:25:07 by
    the box's wall clock, and what it says at once."""
    bus = InProcessBus(Clock())
    said: list[Payload] = []
    bus.subscribe(CLOCK, lambda _topic, payload: said.append(payload))
    moment = time.strptime("2026-10-24 14:25:07", "%Y-%m-%d %H:%M:%S")
    row = loaded(bus, kept, Monotonic(), moment, keeping.append)
    row.say()
    bus.drain()
    return bus, said


def powered(
    power: str,
) -> tuple[InProcessBus, Monotonic, Callable[[], None], list[int], list[KeptClock]]:
    """The row a build starts on a railroad keeping 06:00 at a speed-up of 4,
    on a bus whose binding states `power`: the bus, the real clock, the beat
    that says the row, each time it says, and what it keeps."""
    bus = InProcessBus(Clock())
    bus.publish(POWER, {"power": power})
    monotonic = Monotonic()
    said: list[int] = []
    bus.subscribe(CLOCK, lambda _topic, payload: said.append(payload["time"]))
    moment = time.strptime("2026-10-24 14:25:07", "%Y-%m-%d %H:%M:%S")
    kept: list[KeptClock] = []
    row = loaded(bus, KeptClock(SIX, 4.0), monotonic, moment, kept.append)

    def beat() -> None:
        row.say()
        bus.drain()

    return bus, monotonic, beat, said, kept


def test_a_clock_loaded_with_power_off_repeats_its_start_time_on_each_beat() -> None:
    """A railroad comes up `off`, so its clock stands at its start time."""
    _, monotonic, beat, said, _ = powered("off")
    for _ in range(3):
        beat()
        monotonic.now += 1
    assert said == [SIX, SIX, SIX]


def test_the_clock_runs_from_the_start_time_when_power_first_reads_on() -> None:
    """Ten real seconds off count for nothing; five on are twenty at 4."""
    bus, monotonic, beat, said, _ = powered("off")
    monotonic.now += 10
    bus.publish(POWER, {"power": "on"})
    beat()
    monotonic.now += 5
    beat()
    assert said == [SIX, SIX + 20]


def test_the_clock_runs_through_draining() -> None:
    """A drain leaves the rails live and trains moving: five real seconds on
    and five draining are forty at 4."""
    bus, monotonic, beat, said, _ = powered("on")
    beat()
    monotonic.now += 5
    bus.publish(POWER, {"power": "draining"})
    beat()
    monotonic.now += 5
    beat()
    assert said == [SIX, SIX + 20, SIX + 40]


def test_the_clock_stands_from_off_and_runs_on_from_there_at_the_next_on() -> None:
    """A break: three real seconds on are twelve at 4, the hundred off count
    for nothing, and two more on are eight."""
    bus, monotonic, beat, said, _ = powered("on")
    beat()
    monotonic.now += 3
    bus.publish(POWER, {"power": "off"})
    beat()
    monotonic.now += 50
    beat()
    monotonic.now += 50
    bus.publish(POWER, {"power": "on"})
    beat()
    monotonic.now += 2
    beat()
    assert said == [SIX, SIX + 12, SIX + 12, SIX + 12, SIX + 20]


def test_a_time_set_while_the_clock_stands_is_the_time_it_stands_at() -> None:
    """Said at once, repeated on each beat, where the clock runs from at the
    next `on`, and kept as the railroad's start as any time set is."""
    bus, monotonic, beat, said, kept = powered("off")
    beat()
    monotonic.now += 7
    bus.publish(CLOCK_WANTED, {"time": 9 * 3600})
    bus.drain()
    monotonic.now += 1
    beat()
    monotonic.now += 1
    bus.publish(POWER, {"power": "on"})
    beat()
    monotonic.now += 2
    beat()
    assert said == [SIX, 9 * 3600, 9 * 3600, 9 * 3600, 9 * 3600 + 8]
    assert kept == [KeptClock(9 * 3600, 4.0)]


def test_a_speed_up_set_while_the_clock_stands_is_the_rate_from_the_next_on() -> None:
    """The row says the new speed-up at once and the time it stood at; three
    real seconds on are thirty at 10."""
    bus, monotonic, beat, _, kept = powered("off")
    rows: list[Payload] = []
    bus.subscribe(CLOCK, lambda _topic, payload: rows.append(payload))
    monotonic.now += 7
    bus.publish(CLOCK_WANTED, {"speed_up": 10})
    bus.drain()
    monotonic.now += 7
    bus.publish(POWER, {"power": "on"})
    beat()
    monotonic.now += 3
    beat()
    assert [(row["time"], row["speed_up"]) for row in rows] == [
        (SIX, 10.0),
        (SIX, 10.0),
        (SIX + 30, 10.0),
    ]
    assert kept == [KeptClock(SIX, 10.0)]


def test_a_clock_told_nothing_about_power_stands() -> None:
    """No row is no evidence that the rails have power."""
    bus = InProcessBus(Clock())
    monotonic = Monotonic()
    said: list[int] = []
    bus.subscribe(CLOCK, lambda _topic, payload: said.append(payload["time"]))
    kept: list[KeptClock] = []
    row = FastClockRow(
        bus,
        FastClock(SIX, 4.0, monotonic.now),
        KeptClock(SIX, 4.0),
        monotonic,
        kept.append,
    )
    for _ in range(2):
        monotonic.now += 1
        row.say()
        bus.drain()
    assert said == [SIX, SIX]


def test_a_power_row_that_cannot_be_read_is_read_as_off() -> None:
    """As every reader of the row takes it (`lib.payload.power`)."""
    bus, monotonic, beat, said, _ = powered("on")
    beat()
    monotonic.now += 1
    bus.publish(POWER, {"power": "stopped"})
    beat()
    monotonic.now += 1
    beat()
    assert said == [SIX, SIX + 4, SIX + 4]


def test_a_railroad_is_loaded_at_the_start_time_it_keeps() -> None:
    _, said = loaded_on(KeptClock(6 * 3600, 4.0), [])
    assert [(row["time"], row["speed_up"]) for row in said] == [(6 * 3600, 4.0)]


def test_a_railroad_that_keeps_no_clock_starts_at_the_box_time_of_day() -> None:
    """At a speed-up of 1, and nothing kept until a person sets the clock;
    then its start is the box's time to the minute (ADR-0090, decision 4)."""
    keeping: list[KeptClock] = []
    bus, said = loaded_on(None, keeping)
    assert [(row["time"], row["speed_up"]) for row in said] == [
        ((14 * 60 + 25) * 60 + 7, 1.0)
    ]
    assert keeping == []
    bus.publish(CLOCK_WANTED, {"speed_up": 8})
    bus.drain()
    assert keeping == [KeptClock((14 * 60 + 25) * 60, 8.0)]


DAY_3_10 = 3 * 86400 + 10 * 3600
"""3d10:00: ten in the morning of day 3, in seconds since midnight of day 0."""


def test_a_rebuild_starts_at_the_clock_the_last_build_handed_over() -> None:
    """Day included and at its speed-up, not on day 0 at the start the
    railroad keeps, and standing until power first reads `on` (#1372). A
    speed-up set after is kept with the start the railroad keeps."""
    bus = InProcessBus(Clock())
    monotonic = Monotonic()
    said: list[Payload] = []
    bus.subscribe(CLOCK, lambda _topic, payload: said.append(payload))
    moment = time.strptime("2026-10-24 14:25:07", "%Y-%m-%d %H:%M:%S")
    keeping: list[KeptClock] = []
    handed = FastClock(DAY_3_10, 8.0, 7.0, True)
    row = loaded(bus, KeptClock(SIX, 4.0), monotonic, moment, keeping.append, handed)
    row.say()
    monotonic.now += 5
    row.say()
    bus.drain()
    assert [(row["time"], row["speed_up"]) for row in said] == [(DAY_3_10, 8.0)] * 2
    bus.publish(CLOCK_WANTED, {"speed_up": 2})
    bus.drain()
    assert keeping == [KeptClock(SIX, 2.0)]


def test_what_a_build_hands_the_next_is_the_time_it_reads_standing() -> None:
    """Five real seconds on at 4 are twenty: the clock handed over stands
    at 06:00:20, at a speed-up of 4, whatever the next build's real clock
    reads (#1372)."""
    bus, monotonic, _, _, _ = powered("on")
    row = loaded(
        bus, KeptClock(SIX, 4.0), monotonic, time.localtime(), lambda _kept: None
    )
    bus.drain()
    monotonic.now += 5
    handed = row.stood()
    assert (handed.time(monotonic.now + 100), handed.speed_up) == (SIX + 20, 4.0)


def test_a_clock_document_the_store_cannot_read_is_said_and_read_as_none() -> None:
    """A clock is no reason not to build a railroad (ADR-0044)."""

    class Refusing:
        def clock(self, railroad: str) -> KeptClock | None:
            raise ValueError("clock 'start' is 750")

    logged: list[str] = []
    assert kept_by(cast(Documents, Refusing()), "yard", logged.append) is None
    assert logged == [
        "'yard': clock 'start' is 750 — the clock starts at the box's time"
    ]


class _Installation:
    """A store answering for the installation's settings and nothing else."""

    def __init__(self, doc: object) -> None:
        self._doc = doc

    def installation(self) -> KeptInstallation | None:
        return None if self._doc is None else kept_installation(self._doc)


def _installation_of(doc: object) -> tuple[KeptInstallation, list[str]]:
    """What the installation is read as from `doc`, and what was said of it."""
    said: list[str] = []
    documents = cast(Documents, _Installation(doc))
    return kept_by_installation(documents, said.append), said


def test_an_installation_that_keeps_nothing_is_at_the_defaults() -> None:
    assert _installation_of(None) == (KeptInstallation(), [])


def test_an_installation_is_read_with_both_silences() -> None:
    doc = {"throttle_silence": 12, "sensor_silence": 10}
    assert _installation_of(doc) == (KeptInstallation(12.0, 10.0), [])


def test_an_installation_is_read_with_the_confirm_time_and_the_clear_hold() -> None:
    """rails49/.github#88."""
    doc = {"throttle_silence": 12, "confirm_time": 2, "clear_hold": 0}
    assert _installation_of(doc) == (
        KeptInstallation(12.0, confirm_time=2.0, clear_hold=0.0),
        [],
    )


def test_an_installation_is_read_with_the_scale() -> None:
    """rails49/.github#90."""
    doc = {"throttle_silence": 12, "scale": "H0"}
    assert _installation_of(doc) == (KeptInstallation(12.0, scale="H0"), [])


def test_an_installation_kept_with_the_throttle_silence_alone_reads() -> None:
    """The sensor silence left out is its default (#1149)."""
    assert _installation_of({"throttle_silence": 12}) == (
        KeptInstallation(12.0),
        [],
    )


def test_an_installation_the_store_cannot_read_is_said_and_is_the_defaults() -> None:
    """A setting is no reason not to come up (#1132, #1149)."""
    kept, said = _installation_of({"throttle_silence": 12, "sensor_silence": 1})
    assert kept == KeptInstallation()
    assert len(said) == 1
    assert "sensor_silence" in said[0]
    assert "installation's settings are the defaults" in said[0]
