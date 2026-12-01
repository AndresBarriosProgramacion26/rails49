"""What one active profile sends."""

import logging
import math
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from occupancy_service.l1 import L1Entry, L1Result
from occupancy_service.l1_changes import L1Change
from occupancy_service.profile import Message, Profile, encode

_log = logging.getLogger(__name__)

_STOPPED = L1Entry("unknown", reason="service stopped")

type Send = Callable[[str, bytes], bool]
"""``send(topic, body)``: whether the message went to paho, unretained at qos 0. False when the
connection is down, or paho refused the message."""


@dataclass(frozen=True)
class LastMessage:
    """What a profile last sent for a sensor, and when."""

    message: Message
    time: datetime


class ActiveProfile:
    """What one active profile sends, and what it has sent: the sensors its topic cannot
    carry, and when it next repeats.

    It sends through ``send``, and counts a message as sent only when ``send`` says so. One thread
    calls everything but ``last_messages``, which any thread may call.
    """

    def __init__(self, profile: Profile, send: Send) -> None:
        self.profile = profile
        self._send_to = send
        self._refused: set[str] = set()
        self._due: float | None = None  # Set on the first step.
        self._lock = threading.Lock()
        self._last: dict[str, LastMessage] = {}

    def step(self, changes: Sequence[L1Change], newest: L1Result, now: float) -> None:
        """One pass: ``changes`` are those up to ``newest`` at least, in order, and ``now`` is
        ``time.monotonic()``. Each changed sensor sends its entry in ``newest`` once, then the
        repeat goes out if it is due."""
        self._forget_all_but(newest.l1)
        changed: dict[str, None] = {}
        for change in changes:
            if change.sensor in newest.l1:  # Not when a reload has just removed it.
                changed[change.sensor] = None
        for sensor in changed:
            self._send(sensor, newest.l1[sensor], newest.archive_id)
        repeat = self.profile.repeat
        if self._due is None:
            self._due = now + repeat
        elif self._due <= now:
            for sensor, entry in newest.l1.items():
                self._send(sensor, entry, newest.archive_id)
            # On the same beat, unless it has fallen a whole interval behind.
            next_at = self._due + repeat
            self._due = next_at if next_at > now else now + repeat

    def fresh(self, newest: L1Result) -> None:
        """What a new connection carries: every sensor in ``newest``."""
        self._forget_all_but(newest.l1)
        for sensor, entry in newest.l1.items():
            self._send(sensor, entry, newest.archive_id)

    def stop(self, newest: L1Result) -> None:
        """``unknown`` with the reason ``service stopped`` for every sensor in ``newest``."""
        self._forget_all_but(newest.l1)
        for sensor in newest.l1:
            self._send(sensor, _STOPPED, newest.archive_id)

    def next_due(self) -> float:
        """The ``time.monotonic()`` of the next repeat: infinity with none yet set."""
        return math.inf if self._due is None else self._due

    def last_messages(self) -> dict[str, LastMessage]:
        """Sensor id to what this profile last sent for it."""
        with self._lock:
            return dict(self._last)

    def _send(self, sensor: str, entry: L1Entry, archive_id: str) -> bool:
        """Whether ``entry`` went out."""
        profile = self.profile
        topic = profile.topic_for(sensor, archive_id)
        if topic is None:
            self._refuse(sensor)
            return False
        message = profile.message_for(sensor, entry)
        if not self._send_to(topic, encode(message)):
            return False
        with self._lock:
            self._last[sensor] = LastMessage(message, datetime.now(UTC))
        return True

    def _refuse(self, sensor: str) -> None:
        if sensor not in self._refused:
            self._refused.add(sensor)
            _log.warning(
                "profile %s cannot put sensor %r in a topic, and will not report it",
                self.profile.name,
                sensor,
            )

    def _forget_all_but(self, sensors: Mapping[str, L1Entry]) -> None:
        """Forgets each sensor not in ``sensors``, so one a reload adds back starts afresh."""
        self._refused = {id for id in self._refused if id in sensors}
        with self._lock:
            self._last = {id: last for id, last in self._last.items() if id in sensors}
