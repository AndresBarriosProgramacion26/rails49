"""Tests at the trace-tap seam: JSONL bytes per SYSTEM.md "The trace"."""

import io
from typing import cast

import pytest

from tc49.lib.bus import InProcessBus, Payload
from tc49.lib.clock import Clock
from tc49.lib.inventory import TOPICS, leaf
from tc49.lib.trace import TraceTap

WANTED = "tc49/schedule/request_wanted"
REVERSAL = "tc49/schedule/reversal_wanted"


def test_line_is_flat_with_canonical_key_order() -> None:
    bus = InProcessBus(Clock())
    out = io.StringIO()
    TraceTap(bus, out, Clock())

    # Payload built in non-canonical key order; the tap must reorder.
    bus.publish(
        "tc49/dispatch/request_submitted",
        {"dest": ["yard_e.A"], "id": "re460-1", "depart": "main_w.A", "train": "re460"},
    )
    bus.drain()

    assert out.getvalue() == (
        '{"time":0.0,"event":"request_submitted",'
        '"id":"re460-1","train":"re460","depart":"main_w.A","dest":["yard_e.A"]}\n'
    )


def test_a_cv_request_and_its_answer_are_traced_in_their_rows_order() -> None:
    """A field left out of a row is left out of the line (#1612)."""
    bus = InProcessBus(Clock())
    out = io.StringIO()
    TraceTap(bus, out, Clock())

    bus.publish(
        "tc49/layout/cv_asked", {"cv": 8, "track": "programming", "id": "k3x9-1"}
    )
    bus.publish("tc49/layout/cv_answered", {"failed": "no", "cv": 5, "id": "k3x9-2"})
    bus.drain()

    assert out.getvalue() == (
        '{"time":0.0,"event":"cv_asked","id":"k3x9-1","track":"programming","cv":8}\n'
        '{"time":0.0,"event":"cv_answered","id":"k3x9-2","cv":5,"failed":"no"}\n'
    )


def test_a_state_line_shows_the_payloads_stamp_ahead_of_its_fields() -> None:
    """`time` is the tap's observation and `at` is the payload's own (#240):
    the two agree here because the value was published on the same clock the
    tap reads, and the stamp leads the fields because the inventory puts it
    first."""
    clock = Clock()
    bus = InProcessBus(clock)
    out = io.StringIO()
    TraceTap(bus, out, clock)

    clock.advance(30.0)
    bus.publish("tc49/dispatch/state/moving", {"moving": False})
    bus.drain()

    assert out.getvalue() == (
        '{"time":30.0,"event":"moving","at":30.0,"moving":false}\n'
    )


def test_a_device_line_is_named_by_its_row_and_not_by_its_address() -> None:
    """The address is trailing levels a railroad's wiring decides, so the
    leaf of a device topic is an accessory number and names nothing
    (ADR-0043). The line carries the key past `tc49/layout/state/` instead,
    which says both the device and which half of the vocabulary it is —
    `wanted/point` here, `device/point` for what the hardware reports back.
    The address is in the payload beside it, which is what lets the line read
    on its own."""
    clock = Clock()
    bus = InProcessBus(clock)
    out = io.StringIO()
    TraceTap(bus, out, clock)

    bus.publish(
        "tc49/layout/state/wanted/point/5",
        {"addr": "5", "position": "thrown"},
    )
    bus.drain()

    assert out.getvalue() == (
        '{"time":0.0,"event":"wanted/point","at":0.0,'
        '"addr":"5","position":"thrown"}\n'
    )


def test_a_curve_line_is_named_by_its_row_and_not_by_its_address() -> None:
    """A speed curve's topic ends in a decoder address, so its leaf is the
    address and names nothing. The line carries the leaf of the topic above
    it, `curve`, and the fields in inventory order (rails49/.github#90)."""
    clock = Clock()
    bus = InProcessBus(clock)
    out = io.StringIO()
    TraceTap(bus, out, clock)

    bus.publish(
        "tc49/curves/state/curve/11",
        {
            "top": 304.2,
            "measurements": 7,
            "measured": 152.1,
            "points": [[0.3, 70.8], [0.6, 152.1], [1.0, 304.2]],
            "addr": "11",
        },
    )
    bus.drain()

    assert out.getvalue() == (
        '{"time":0.0,"event":"curve","at":0.0,"addr":"11",'
        '"points":[[0.3,70.8],[0.6,152.1],[1.0,304.2]],"measured":152.1,'
        '"measurements":7,"top":304.2}\n'
    )


def test_a_field_outside_the_curve_row_fails_loudly() -> None:
    bus = InProcessBus(Clock())
    TraceTap(bus, io.StringIO(), Clock())
    bus.publish("tc49/curves/state/curve/11", {"adrr": "11"})

    with pytest.raises(ValueError):
        bus.drain()


def test_a_curves_estimate_is_recorded_after_its_top() -> None:
    clock = Clock()
    bus = InProcessBus(clock)
    out = io.StringIO()
    TraceTap(bus, out, clock)

    bus.publish(
        "tc49/curves/state/curve/11",
        {
            "estimated": 180.0,
            "top": 304.2,
            "measurements": 7,
            "points": [[1.0, 304.2]],
            "addr": "11",
        },
    )
    bus.drain()

    assert out.getvalue() == (
        '{"time":0.0,"event":"curve","at":0.0,"addr":"11",'
        '"points":[[1.0,304.2]],"measurements":7,"top":304.2,"estimated":180.0}\n'
    )


def test_a_setup_line_is_named_by_its_row_and_not_by_its_address() -> None:
    """How the last action on a decoder stands (rails49/.github#116)."""
    clock = Clock()
    bus = InProcessBus(clock)
    out = io.StringIO()
    TraceTap(bus, out, clock)

    bus.publish(
        "tc49/curves/state/setup/11",
        {
            "detail": "CV 5 from 255 to 84",
            "state": "done",
            "action": "adjust",
            "addr": "11",
        },
    )
    bus.drain()

    assert out.getvalue() == (
        '{"time":0.0,"event":"setup","at":0.0,"addr":"11","action":"adjust",'
        '"state":"done","detail":"CV 5 from 255 to 84"}\n'
    )


def test_a_field_outside_the_setup_row_fails_loudly() -> None:
    bus = InProcessBus(Clock())
    TraceTap(bus, io.StringIO(), Clock())
    bus.publish("tc49/curves/state/setup/11", {"adrr": "11"})

    with pytest.raises(ValueError):
        bus.drain()


def test_the_makes_line_is_named_makes() -> None:
    clock = Clock()
    bus = InProcessBus(clock)
    out = io.StringIO()
    TraceTap(bus, out, clock)

    bus.publish("tc49/curves/state/makes", {"makes": []})
    bus.drain()

    assert out.getvalue() == '{"time":0.0,"event":"makes","at":0.0,"makes":[]}\n'


def test_a_decoder_request_is_recorded_as_given() -> None:
    bus = InProcessBus(Clock())
    out = io.StringIO()
    TraceTap(bus, out, Clock())
    bus.publish(
        "tc49/curves/decoder_wanted",
        {"junk": 1, "make": "nmra", "action": "setup", "addr": "11"},
    )
    bus.drain()

    assert out.getvalue() == (
        '{"time":0.0,"event":"decoder_wanted","addr":"11","action":"setup",'
        '"make":"nmra","junk":1}\n'
    )


def test_a_settled_sensor_is_named_past_the_prefix_and_not_by_its_address() -> None:
    """Not `sensor`, which is the name of the event `tc49/layout/sensor`
    (#1168)."""
    clock = Clock()
    bus = InProcessBus(clock)
    out = io.StringIO()
    TraceTap(bus, out, clock)

    bus.publish(
        "tc49/layout/state/settled/sensor/up_w.A",
        {"addr": "up_w.A", "occupancy": "occupied"},
    )
    bus.drain()

    assert out.getvalue() == (
        '{"time":0.0,"event":"settled/sensor","at":0.0,'
        '"addr":"up_w.A","occupancy":"occupied"}\n'
    )


def test_the_unaddressed_device_rows_are_named_the_same_way() -> None:
    """`track` carries no address — one railroad-wide power desired and one
    observed — so the whole topic is the row, and the line names it in the
    same two levels as every other device row rather than by its leaf, which
    the two halves would share."""
    clock = Clock()
    bus = InProcessBus(clock)
    out = io.StringIO()
    TraceTap(bus, out, clock)

    bus.publish("tc49/layout/state/wanted/track", {"power": "off"})
    bus.publish("tc49/layout/state/device/track", {"power": "on"})
    bus.drain()

    assert out.getvalue().splitlines() == [
        '{"time":0.0,"event":"wanted/track","at":0.0,"power":"off"}',
        '{"time":0.0,"event":"device/track","at":0.0,"power":"on"}',
    ]


def test_a_refusal_is_named_by_its_row_and_keyed_by_the_publisher() -> None:
    """The publisher's report on its own last exchange, keyed by whatever it
    calls itself as `device/link` is (ADR-0063). The line names the key past
    `tc49/layout/state/` like every other device row — the leaf is the
    publisher's id and says nothing about which row it came on — and the
    payload repeats that id beside the address the refused command named."""
    clock = Clock()
    bus = InProcessBus(clock)
    out = io.StringIO()
    TraceTap(bus, out, clock)

    bus.publish(
        "tc49/layout/state/device/refused/the shed",
        {"id": "the shed", "addr": "5", "detail": "no such accessory"},
    )
    bus.drain()

    assert out.getvalue() == (
        '{"time":0.0,"event":"device/refused","at":0.0,'
        '"id":"the shed","addr":"5","detail":"no such accessory"}\n'
    )


def test_a_refusal_with_no_address_is_recorded_without_one() -> None:
    """`addr` is optional: a command the hardware could not parse at all has
    no address to attribute the refusal to, and the row says so by leaving the
    field out rather than by inventing one."""
    clock = Clock()
    bus = InProcessBus(clock)
    out = io.StringIO()
    TraceTap(bus, out, clock)

    bus.publish(
        "tc49/layout/state/device/refused/the shed",
        {"id": "the shed", "detail": "unparseable"},
    )
    bus.drain()

    assert out.getvalue() == (
        '{"time":0.0,"event":"device/refused","at":0.0,'
        '"id":"the shed","detail":"unparseable"}\n'
    )


def test_a_refusal_field_outside_the_row_fails_loudly() -> None:
    """An optional field is one the inventory names and a frame may omit, and
    it is not a licence to carry a field the row does not name: the new row is
    checked like every other one."""
    bus = InProcessBus(Clock())
    TraceTap(bus, io.StringIO(), Clock())
    bus.publish(
        "tc49/layout/state/device/refused/the shed",
        {"id": "the shed", "reason": "no such accessory"},
    )

    with pytest.raises(ValueError):
        bus.drain()


def test_the_time_stamp_reads_the_run_clock_as_it_records() -> None:
    clock = Clock()
    bus = InProcessBus(clock)
    out = io.StringIO()
    TraceTap(bus, out, clock)

    # The startup cascade lands at 0.0; later events at the clock's reading.
    bus.publish("tc49/dispatch/lock_granted", {"train": "re460", "resources": ["a"]})
    bus.drain()
    clock.advance(30.0)
    bus.publish("tc49/layout/sensor", {"addr": "b.A", "occupancy": "clear"})
    bus.drain()
    clock.advance(60.0)
    bus.publish("tc49/dispatch/request_completed", {"id": "re460-1"})
    bus.drain()

    assert out.getvalue().splitlines() == [
        '{"time":0.0,"event":"lock_granted","train":"re460","resources":["a"]}',
        '{"time":30.0,"event":"sensor","addr":"b.A","occupancy":"clear"}',
        '{"time":60.0,"event":"request_completed","id":"re460-1"}',
    ]


def test_scripted_sequence_traced_twice_is_byte_identical() -> None:
    def run() -> bytes:
        bus = InProcessBus(Clock())
        out = io.StringIO()
        TraceTap(bus, out, Clock())

        def complete(topic: str, payload: dict[str, object]) -> None:
            bus.publish("tc49/dispatch/request_completed", {"id": payload["id"]})

        bus.subscribe("tc49/dispatch/request_submitted", complete)
        bus.publish(
            "tc49/dispatch/lock_granted", {"train": "re460", "resources": ["a"]}
        )
        bus.publish(
            "tc49/dispatch/request_submitted",
            {"id": "re460-1", "train": "re460", "depart": "a.A", "dest": ["b.A"]},
        )
        bus.publish("tc49/schedule/state/exhausted", {"exhausted": True})
        bus.drain()
        return out.getvalue().encode()

    first, second = run(), run()
    assert first == second


def test_payload_field_outside_the_inventory_fails_loudly() -> None:
    bus = InProcessBus(Clock())
    TraceTap(bus, io.StringIO(), Clock())
    bus.publish("tc49/layout/sensor", {"adrr": "a.A"})

    with pytest.raises(ValueError):
        bus.drain()


def test_leaf_names_are_globally_unique_across_the_inventory() -> None:
    leaves = [leaf(topic) for topic in TOPICS]
    assert len(leaves) == len(set(leaves))


def test_a_client_frame_outside_the_inventory_is_recorded_rather_than_raised() -> None:
    """A browser may publish anything on the inbound topic (ADR-0034), and
    the frame's only record is its trace line — so the tap writes what it was
    given: the fields it knows in canonical order, then the rest."""
    bus = InProcessBus(Clock())
    out = io.StringIO()
    TraceTap(bus, out, Clock())
    bus.publish(WANTED, {"junk": 1, "train": "t1"})
    bus.drain()

    assert out.getvalue() == (
        '{"time":0.0,"event":"request_wanted","train":"t1","junk":1}\n'
    )


def test_every_inbound_topic_is_recorded_as_given() -> None:
    """A client's frame is recorded as-given whichever leaf it came on: both
    inbound topics carry whatever a browser published (#124, ADR-0034)."""
    bus = InProcessBus(Clock())
    out = io.StringIO()
    TraceTap(bus, out, Clock())
    bus.publish(REVERSAL, {"junk": 1, "train": "t1"})
    bus.drain()

    assert out.getvalue() == (
        '{"time":0.0,"event":"reversal_wanted","train":"t1","junk":1}\n'
    )


def test_a_client_frame_that_is_not_an_object_is_recorded_whole() -> None:
    """Nothing in it can be a field, so all of it is the record — which is
    what makes a dropped gesture verifiable in the trace (#107, ADR-0036)."""
    bus = InProcessBus(Clock())
    out = io.StringIO()
    TraceTap(bus, out, Clock())
    bus.publish(WANTED, cast(Payload, ["yard_e.A"]))
    bus.drain()

    assert out.getvalue() == (
        '{"time":0.0,"event":"request_wanted","payload":["yard_e.A"]}\n'
    )
