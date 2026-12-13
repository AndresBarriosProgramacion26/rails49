"""`tc49/layout/state/settled/sensor/<block>.<end>`: the level each sensor has
read for long enough, `occupied` for the confirm time and `clear` for the clear
hold, kept so that a dispatcher restarted or a page opened while a locomotive
stands on a sensor knows it at once (#1168, rails49/.github#88).

The bench railroad's `up_w` has the sensors `up_w.A` and `up_w.B`.
"""

from typing import cast

from tc49.lib.bus import InProcessBus, Payload
from tc49.lib.inventory import device_topic
from tests.layout.railroad import (
    SENSOR,
    elapse,
    heard,
    reads,
    settle,
    wired,
)

SETTLED = "tc49/layout/state/settled/sensor"
END = "up_w.A"
ROW = device_topic(SETTLED, END)


def published(bus: InProcessBus) -> list[tuple[str, Payload]]:
    """Every row of every sensor from here on."""
    return heard(bus, f"{SETTLED}/#")


def readings(rows: list[tuple[str, Payload]]) -> list[tuple[str, object, object]]:
    """The rows heard, as the topic, the address and the level each carries."""
    return [(topic, row["addr"], row["occupancy"]) for topic, row in rows]


def test_a_level_that_stands_publishes_one_row() -> None:
    bus, app, clock = wired(reporting=False)
    rows = published(bus)

    reads(bus, END, "occupied")
    settle(bus, app, clock)

    assert readings(rows) == [(ROW, END, "occupied")]
    assert "at" in rows[0][1]


def test_an_occupied_is_published_at_the_confirm_time_and_not_before() -> None:
    bus, app, clock = wired(reporting=False, confirm_time_s=0.5)
    rows = published(bus)

    reads(bus, END, "occupied")
    settle(bus, app, clock, after=0.4375)
    assert rows == []

    settle(bus, app, clock, after=0.0625)
    assert readings(rows) == [(ROW, END, "occupied")]


def test_a_clear_inside_the_confirm_time_cancels_an_occupied() -> None:
    bus, app, clock = wired(reporting=False)
    reads(bus, END, "clear")
    settle(bus, app, clock)
    rows = published(bus)
    bus.drain()
    rows.clear()

    reads(bus, END, "occupied")
    elapse(clock, 0.25)
    reads(bus, END, "clear")
    settle(bus, app, clock)

    assert rows == []


def test_a_clear_is_published_at_the_clear_hold_and_not_at_the_confirm_time() -> None:
    bus, app, clock = wired(reporting=False)
    reads(bus, END, "occupied")
    settle(bus, app, clock)
    rows = published(bus)
    bus.drain()
    rows.clear()

    reads(bus, END, "clear")
    settle(bus, app, clock, after=0.5)
    settle(bus, app, clock, after=0.4375)
    assert rows == []

    settle(bus, app, clock, after=0.0625)
    assert readings(rows) == [(ROW, END, "clear")]


def test_an_occupied_inside_the_clear_hold_cancels_a_clear() -> None:
    bus, app, clock = wired(reporting=False)
    reads(bus, END, "occupied")
    settle(bus, app, clock)
    rows = published(bus)
    bus.drain()
    rows.clear()

    reads(bus, END, "clear")
    elapse(clock, 0.75)
    reads(bus, END, "occupied")
    settle(bus, app, clock)

    assert rows == []


def test_a_repeat_of_the_level_publishes_nothing() -> None:
    bus, app, clock = wired(reporting=False)
    reads(bus, END, "occupied")
    settle(bus, app, clock)
    rows = published(bus)
    bus.drain()
    rows.clear()

    reads(bus, END, "occupied")
    settle(bus, app, clock)

    assert rows == []


def test_unknown_publishes_nothing_and_leaves_the_row() -> None:
    """`unknown` stays on `state/unknown_sensors`: the row stands at the last
    level that settled, whether or not a sensor is listed."""
    bus, app, clock = wired(reporting=False)
    reads(bus, END, "occupied")
    settle(bus, app, clock)
    rows = published(bus)
    bus.drain()
    rows.clear()

    reads(bus, END, "unknown", "no model")
    settle(bus, app, clock)
    settle(bus, app, clock)

    assert rows == []
    assert bus.last_values[ROW]["occupancy"] == "occupied"


def test_a_level_that_takes_a_sensor_off_the_list_publishes_the_row() -> None:
    """Even a level equal to the one held: it is what took the sensor off, and
    a reader treats an equal level as a repeat."""
    bus, app, clock = wired(reporting=False)
    reads(bus, END, "occupied")
    settle(bus, app, clock)
    reads(bus, END, "unknown", "no model")
    settle(bus, app, clock)
    rows = published(bus)
    bus.drain()
    rows.clear()

    reads(bus, END, "occupied")
    settle(bus, app, clock)

    assert readings(rows) == [(ROW, END, "occupied")]


def test_a_sensor_that_has_settled_no_level_has_no_row() -> None:
    bus, app, clock = wired(reporting=False)
    settle(bus, app, clock)
    reads(bus, END, "unknown", "no model")
    settle(bus, app, clock)

    assert ROW not in bus.last_values


def test_a_sensor_not_on_the_drawing_gets_a_row_like_any_other() -> None:
    """Judging it is the reader's."""
    bus, app, clock = wired(reporting=False)
    rows = published(bus)

    reads(bus, "nowhere.A", "occupied")
    settle(bus, app, clock)

    assert readings(rows) == [
        (device_topic(SETTLED, "nowhere.A"), "nowhere.A", "occupied")
    ]


def test_two_sensors_due_together_publish_in_the_order_they_were_reported() -> None:
    bus, app, clock = wired(reporting=False)
    rows = published(bus)

    reads(bus, "up_w.B", "occupied")
    reads(bus, END, "occupied")
    settle(bus, app, clock)

    assert [row["addr"] for _topic, row in rows] == ["up_w.B", END]


def test_a_clear_and_an_occupied_publish_in_the_order_they_came_due() -> None:
    """The `clear` was reported first and waits the longer."""
    bus, app, clock = wired(reporting=False)
    reads(bus, "up_w.B", "occupied")
    settle(bus, app, clock)
    rows = published(bus)
    bus.drain()
    rows.clear()

    reads(bus, "up_w.B", "clear")
    reads(bus, END, "occupied")
    settle(bus, app, clock)

    assert [(row["addr"], row["occupancy"]) for _topic, row in rows] == [
        (END, "occupied"),
        ("up_w.B", "clear"),
    ]


def test_a_name_no_topic_can_carry_has_no_row() -> None:
    """A name reaches a topic here and nowhere else, and a broker's client
    refuses a wildcard in a topic with a raise that would take the app down on
    whoever typed it (BUS.md, rule 4). A level that stands for a sensor it can
    name goes out beside it."""
    bus, app, clock = wired(reporting=False)
    rows = published(bus)

    for name in ("up+w.A", "up#w.A", END):
        bus.publish(SENSOR, cast(Payload, {"addr": name, "occupancy": "occupied"}))
        bus.drain()
    settle(bus, app, clock)

    assert readings(rows) == [(ROW, END, "occupied")]
