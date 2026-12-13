"""What one active profile sends, on a ``send`` that records it: no broker, threads or sleeps."""

import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import pytest

from occupancy_service.active_profile import ActiveProfile
from occupancy_service.capture import Frame
from occupancy_service.l1 import L1Entry, L1Result
from occupancy_service.l1_changes import L1Change
from occupancy_service.profile import Profile

CLEAR = L1Entry("clear")
OCCUPIED = L1Entry("occupied", confidence=0.93)
NO_FRAMES = L1Entry("unknown", reason="no frames")
STALLED = L1Entry("unknown", reason="scoring stalled")
START = datetime(2026, 11, 5, 12, tzinfo=UTC)


@dataclass
class Sent:
    """A ``send`` that records what it is given, and fails while ``up`` is false."""

    up: bool = True
    messages: list[tuple[str, bytes]] = field(default_factory=list)
    refused: list[tuple[str, bytes]] = field(default_factory=list)

    def __call__(self, topic: str, body: bytes) -> bool:
        (self.messages if self.up else self.refused).append((topic, body))
        return self.up

    def bodies(self, sensor: str = "a") -> list[str]:
        """The ``s`` of what went out on ``sensor``'s topic, whose last level is the sensor's id."""
        return [
            json.loads(body)["s"] for topic, body in self.messages if topic.endswith(f"/{sensor}")
        ]

    def clear(self) -> None:
        self.messages.clear()
        self.refused.clear()


def a_profile(
    repeat: float = 60,
    topic: str = "t/{sensor}",
    unknown: str = "? {reason}",
) -> Profile:
    """A profile whose payload is one short field ``s``, so each reads at a glance."""
    return Profile(
        name="p",
        topic=topic,
        payload={"occupied": {"s": "ON"}, "clear": {"s": "OFF"}, "unknown": {"s": unknown}},
        repeat=repeat,
    )


def result(
    l1: Mapping[str, L1Entry], seconds: float = 0, archive_id: str = "archive-1"
) -> L1Result:
    """A result whose frame was captured ``seconds`` after ``START``."""
    frame = Frame(b"", 1, START + timedelta(seconds=seconds))
    return L1Result(frame, dict(l1), {}, None, {}, archive_id)


def changes(**entries: L1Entry) -> list[L1Change]:
    return [L1Change(sensor, entry) for sensor, entry in entries.items()]


def active(profile: Profile) -> tuple[ActiveProfile, Sent]:
    sent = Sent()
    return ActiveProfile(profile, sent), sent


# What goes out, and how.


def test_fresh_sends_every_sensor_on_its_topic() -> None:
    profile, sent = active(a_profile())
    profile.fresh(result({"a": OCCUPIED, "b": NO_FRAMES}))
    assert sent.messages == [("t/a", b'{"s": "ON"}'), ("t/b", b'{"s": "? no frames"}')]


def test_a_change_sends_the_sensors_entry_in_the_newest_result_and_only_that_sensor() -> None:
    profile, sent = active(a_profile(repeat=60))
    profile.step([], result({"a": CLEAR, "b": CLEAR}), now=0)
    profile.step(changes(a=OCCUPIED), result({"a": STALLED, "b": CLEAR}), now=1)
    assert sent.messages == [("t/a", b'{"s": "? scoring stalled"}')]


def test_a_sensor_that_changes_more_than_once_between_passes_sends_its_newest_entry_once() -> None:
    profile, sent = active(a_profile(repeat=60))
    profile.step([], result({"a": CLEAR}), now=0)
    profile.step(
        [L1Change("a", OCCUPIED), L1Change("a", CLEAR), L1Change("a", OCCUPIED)],
        result({"a": OCCUPIED}),
        now=1,
    )
    assert sent.bodies() == ["ON"]


def test_a_change_for_a_sensor_the_newest_result_no_longer_has_sends_nothing() -> None:
    profile, sent = active(a_profile(repeat=60))
    profile.step(changes(a=OCCUPIED), result({"b": CLEAR}), now=0)
    assert sent.messages == []


def test_stop_sends_unknown_for_every_sensor() -> None:
    profile, sent = active(a_profile())
    profile.stop(result({"a": OCCUPIED, "b": CLEAR}))
    assert (sent.bodies("a"), sent.bodies("b")) == (["? service stopped"], ["? service stopped"])


# The repeat.


def test_the_repeat_sends_every_sensor_on_the_same_beat() -> None:
    profile, sent = active(a_profile(repeat=1))
    profile.step([], result({"a": CLEAR, "b": OCCUPIED}), now=10)
    assert sent.messages == []
    assert profile.next_due() == 11
    profile.step([], result({"a": CLEAR, "b": OCCUPIED}), now=10.99)
    assert sent.messages == []
    profile.step([], result({"a": CLEAR, "b": OCCUPIED}), now=11.2)
    assert (sent.bodies("a"), sent.bodies("b")) == (["OFF"], ["ON"])
    assert profile.next_due() == 12


def test_a_repeat_a_whole_interval_behind_starts_a_new_beat() -> None:
    profile, sent = active(a_profile(repeat=1))
    profile.step([], result({"a": CLEAR}), now=10)
    profile.step([], result({"a": CLEAR}), now=13.5)
    assert sent.bodies() == ["OFF"]
    assert profile.next_due() == 14.5


def test_a_profile_that_repeats_sends_a_change_whose_payload_is_unchanged() -> None:
    profile, sent = active(a_profile(repeat=60, unknown="ON"))
    profile.fresh(result({"a": OCCUPIED}))
    profile.step(changes(a=NO_FRAMES), result({"a": NO_FRAMES}), now=0)
    assert sent.bodies() == ["ON", "ON"]


# A sensor or archive id the topic cannot carry.


def refusals(caplog: pytest.LogCaptureFixture, sensor: str) -> list[logging.LogRecord]:
    return [record for record in caplog.records if repr(sensor) in record.getMessage()]


def test_a_sensor_the_topic_cannot_carry_is_logged_once_and_never_sent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    profile, sent = active(a_profile(repeat=1))
    newest = result({"bad/id": CLEAR, "good": CLEAR})
    with caplog.at_level(logging.WARNING, "occupancy_service.active_profile"):
        profile.fresh(newest)
        profile.step(changes(**{"bad/id": OCCUPIED}), newest, now=0)
        profile.step([], newest, now=5)
        profile.stop(newest)
    assert {topic for topic, *_ in sent.messages} == {"t/good"}
    (refusal,) = refusals(caplog, "bad/id")
    assert "profile p" in refusal.getMessage()


def test_a_sensor_a_reload_removes_and_adds_back_is_logged_again(
    caplog: pytest.LogCaptureFixture,
) -> None:
    profile, _ = active(a_profile())
    with caplog.at_level(logging.WARNING, "occupancy_service.active_profile"):
        profile.fresh(result({"bad/id": CLEAR}))
        profile.step([], result({"good": CLEAR}), now=0)
        profile.step([], result({"bad/id": CLEAR}), now=1)
        profile.fresh(result({"bad/id": CLEAR}))
    assert len(refusals(caplog, "bad/id")) == 2


# What it last sent.


def test_last_messages_hold_the_newest_sent_per_sensor() -> None:
    profile, _ = active(a_profile(repeat=60))
    before = datetime.now(UTC)
    profile.fresh(result({"a": CLEAR, "b": OCCUPIED}))
    profile.step(changes(a=OCCUPIED), result({"a": OCCUPIED, "b": OCCUPIED}), now=0)
    last = profile.last_messages()
    assert {sensor: sent.message for sensor, sent in last.items()} == {
        "a": {"s": "ON"},
        "b": {"s": "ON"},
    }
    assert last["a"].time >= before
    assert last["a"].time.utcoffset() is not None


def test_last_messages_skip_what_failed_and_what_was_refused() -> None:
    profile, sent = active(a_profile())
    profile.fresh(result({"bad/id": CLEAR}))
    sent.up = False
    profile.fresh(result({"a": CLEAR}))
    assert profile.last_messages() == {}


def test_last_messages_forget_a_sensor_no_longer_in_the_newest_result() -> None:
    profile, _ = active(a_profile(repeat=60))
    profile.fresh(result({"a": CLEAR, "b": CLEAR}))
    profile.step([], result({"b": CLEAR}), now=0)
    assert set(profile.last_messages()) == {"b"}


# What goes out when.


def test_a_clear_goes_out_on_the_first_clear_result() -> None:
    profile, sent = active(a_profile(repeat=60))
    profile.fresh(result({"a": OCCUPIED}))
    profile.step(changes(a=CLEAR), result({"a": CLEAR}, 0), now=0)
    assert sent.bodies() == ["ON", "OFF"]


def test_a_sensor_whose_first_report_is_clear_says_clear() -> None:
    profile, sent = active(a_profile())
    profile.fresh(result({"a": CLEAR}, 0))
    assert sent.bodies() == ["OFF"]


def test_occupied_and_unknown_go_out_at_once() -> None:
    profile, sent = active(a_profile(repeat=60))
    profile.fresh(result({"a": CLEAR}))
    profile.step(changes(a=OCCUPIED), result({"a": OCCUPIED}), now=0)
    profile.step(changes(a=NO_FRAMES), result({"a": NO_FRAMES}), now=1)
    profile.step(changes(a=STALLED), result({"a": STALLED}), now=2)
    assert sent.bodies() == ["OFF", "ON", "? no frames", "? scoring stalled"]


def test_the_repeat_and_a_reconnect_report_the_newest_reading() -> None:
    profile, sent = active(a_profile(repeat=1))
    profile.fresh(result({"a": OCCUPIED}))
    profile.step(changes(a=CLEAR), result({"a": CLEAR}, 0), now=0)
    profile.step([], result({"a": CLEAR}, 1), now=5)
    profile.fresh(result({"a": CLEAR}, 2))
    assert sent.bodies() == ["ON", "OFF", "OFF", "OFF"]


def test_stop_sends_unknown() -> None:
    profile, sent = active(a_profile())
    profile.step(changes(a=CLEAR), result({"a": CLEAR}), now=0)
    profile.stop(result({"a": CLEAR}))
    assert sent.bodies() == ["OFF", "? service stopped"]
