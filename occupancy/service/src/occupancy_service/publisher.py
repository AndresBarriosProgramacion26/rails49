"""Publish L1 over MQTT, as the active profiles say."""

import logging
import math
import secrets
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from paho.mqtt import client as paho
from paho.mqtt.enums import CallbackAPIVersion, MQTTErrorCode
from paho.mqtt.properties import Properties
from paho.mqtt.reasoncodes import ReasonCode

from occupancy_service.active_profile import ActiveProfile, LastMessage
from occupancy_service.l0 import L0, l0_json
from occupancy_service.l1 import L1Result
from occupancy_service.l1_changes import L1Change, L1Subscription
from occupancy_service.profile import Profile, ProfileError, encode, load_profile

_log = logging.getLogger(__name__)

_WAKE = 0.05  # Seconds at most between looks at the broker and at stop().
_JOIN_WAIT = 10.0  # Seconds stop() waits: connecting has its own timeout.


@dataclass(frozen=True)
class PublisherSettings:
    """The broker, with no authentication, and the active profiles: each a shipped profile's name
    or a path to a file. A lost broker is tried again every ``retry_every`` seconds.

    ``keepalive`` is the seconds promised to the broker, and ``timeout`` bounds connecting. How
    often a profile repeats is that profile's ``repeat``.
    """

    host: str = "localhost"
    port: int = 1883
    profiles: tuple[str, ...] = ("occupancy",)
    retry_every: float = 1
    keepalive: int = 5
    timeout: float = 2.0


class ResultSource(Protocol):
    """Where L1 comes from: an ``L1Loop``, or a test's fake."""

    def latest(self) -> L1Result: ...

    def subscribe(self) -> L1Subscription: ...


class Connection(Protocol):
    """One connection to the broker, which keeps itself up and reconnects. Its client id and log
    label are fixed when it is made."""

    def publish(self, topic: str, body: bytes, retain: bool = False) -> bool:
        """Sends at qos 0, unretained unless ``retain``. False when it is down or the message is
        refused."""
        ...

    def take_fresh(self) -> bool:
        """Whether it has just connected, so that it should be sent what it carries. Clears that."""
        ...

    def is_connected(self) -> bool: ...

    def disconnect(self) -> None:
        """Ends it cleanly. ``join`` waits for it."""
        ...

    def has_ended(self) -> bool:
        """Whether it has ended, so that ``join`` returns at once."""
        ...

    def join(self) -> None: ...


Connect = Callable[[str, str], Connection]
"""Makes a connection from its client id and log label."""


class _Connection:
    """One paho client, which paho's thread keeps up and reconnects. Each new connection is fresh,
    for the publisher's thread to take and send what this connection carries."""

    def __init__(self, settings: PublisherSettings, client_id: str, label: str) -> None:
        self.label = label
        self._fresh = threading.Event()
        self._settings = settings
        self._closing = False
        self._log_connect_failure = True  # Once for each time the broker is out of reach.
        self._client = client = paho.Client(
            CallbackAPIVersion.VERSION2, client_id=client_id, protocol=paho.MQTTv311
        )
        client.on_connect = self._on_connect
        client.on_connect_fail = self._on_connect_fail
        client.on_disconnect = self._on_disconnect
        client.connect_timeout = settings.timeout
        # paho types the delay as whole seconds, and waits a fraction of one as well.
        retry = settings.retry_every
        client.reconnect_delay_set(retry, retry)  # pyright: ignore[reportArgumentType]
        client.connect_async(settings.host, settings.port, settings.keepalive)
        client.loop_start()
        # paho 2.2 has no public handle on its thread: ``_thread`` is it, until it ends.
        self._thread: threading.Thread | None = client._thread

    def publish(self, topic: str, body: bytes, retain: bool = False) -> bool:
        if not self._client.is_connected():
            return False
        sent = self._client.publish(topic, body, qos=0, retain=retain)
        return sent.rc == MQTTErrorCode.MQTT_ERR_SUCCESS

    def take_fresh(self) -> bool:
        if not self._fresh.is_set():
            return False
        self._fresh.clear()
        return True

    def is_connected(self) -> bool:
        return self._client.is_connected()

    def disconnect(self) -> None:
        """Ends the connection cleanly. ``join`` waits for it."""
        self._closing = True
        self._client.disconnect()

    def join(self) -> None:
        self._client.loop_stop()

    def has_ended(self) -> bool:
        """Whether paho's thread has ended, so that ``join`` returns at once. After
        ``disconnect``, it ends soon after the DISCONNECT goes out, or with no connection up,
        after its connect attempt or its wait to retry."""
        return self._thread is None or not self._thread.is_alive()

    def _on_connect(
        self,
        client: paho.Client,
        userdata: Any,
        flags: paho.ConnectFlags,
        reason_code: ReasonCode,
        properties: Properties | None,
    ) -> None:
        if reason_code.is_failure:
            _log.warning("the broker refused the connection %s: %s", self.label, reason_code)
            return
        settings = self._settings
        _log.info("connected %s to the broker at %s:%s", self.label, settings.host, settings.port)
        self._log_connect_failure = True
        self._fresh.set()

    def _on_connect_fail(self, client: paho.Client, userdata: Any) -> None:
        if self._log_connect_failure:
            self._log_connect_failure = False
            settings = self._settings
            _log.warning(
                "cannot reach the broker at %s:%s for %s, and will keep trying",
                settings.host,
                settings.port,
                self.label,
            )

    def _on_disconnect(
        self,
        client: paho.Client,
        userdata: Any,
        flags: paho.DisconnectFlags,
        reason_code: ReasonCode,
        properties: Properties | None,
    ) -> None:
        if not self._closing:
            _log.warning("lost the broker on %s: %s", self.label, reason_code)


def paho_connect(settings: PublisherSettings) -> Connect:
    """Connections over paho to the broker that ``settings`` name."""

    def connect(client_id: str, label: str) -> Connection:
        return _Connection(settings, client_id, label)

    return connect


class Sender:
    """Each pass of the publisher, with no thread: what a new connection carries, a new L0, new
    block lengths, and each active profile's step, all on ``connection``. A profile's ``send``
    fails while that is down or None. One thread calls everything but ``last_messages``, which
    any thread may call."""

    def __init__(self, profiles: Sequence[Profile], connection: Connection | None) -> None:
        self._connection = connection
        self._active = {profile.name: ActiveProfile(profile, self._send) for profile in profiles}
        self._l0_profiles = [profile for profile in profiles if profile.l0_topic is not None]
        self._l0_seen: L0 | None = None  # The newest L0 this has sent, or passed over.
        self._lengths_topics = [
            profile.block_lengths_topic
            for profile in profiles
            if profile.block_lengths_topic is not None
        ]
        self._lengths_seen: Mapping[str, int] | None = None  # The newest this has sent, or not.

    def step(self, changes: Sequence[L1Change], newest: L1Result, now: float) -> None:
        """``changes`` and ``now`` are those of ``ActiveProfile.step``."""
        fresh = self._connection is not None and self._connection.take_fresh()
        if fresh:
            for active in self._active.values():
                active.fresh(newest)
        self._send_l0(newest)
        self._send_block_lengths(newest, fresh)
        for active in self._active.values():
            active.step(changes, newest, now)

    def stop(self, newest: L1Result) -> None:
        """``unknown`` with the reason ``service stopped`` for every sensor, on every profile."""
        for active in self._active.values():
            active.stop(newest)

    def next_due(self) -> float:
        """The ``time.monotonic()`` of the next repeat of any profile: infinity with none."""
        return min((active.next_due() for active in self._active.values()), default=math.inf)

    def last_messages(self) -> dict[str, dict[str, LastMessage]]:
        """Sensor id to profile name to what that profile last sent for it."""
        merged: dict[str, dict[str, LastMessage]] = {}
        for name, active in self._active.items():
            for sensor, last in active.last_messages().items():
                merged.setdefault(sensor, {})[name] = last
        return merged

    def _send_l0(self, result: L1Result) -> None:
        """A new L0, once, on each profile with an ``l0_topic``, not retained. One that comes
        while the connection is down is never sent."""
        l0 = result.l0
        if l0 is None or l0 is self._l0_seen:
            return
        self._l0_seen = l0
        connection = self._connection
        if connection is None or not connection.is_connected():
            return
        body = encode(l0_json(l0))
        for profile in self._l0_profiles:
            topic = profile.l0_topic_for(result.archive_id)
            if topic is not None:
                connection.publish(topic, body)

    def _send_block_lengths(self, result: L1Result, fresh: bool) -> None:
        """The block lengths, retained, on each profile with a ``block_lengths_topic``: on a new
        connection, and when they change. Lengths that change while the connection is down go
        out with the next connection."""
        lengths = result.block_lengths
        if not fresh and lengths == self._lengths_seen:
            return
        self._lengths_seen = lengths
        connection = self._connection
        if connection is None or not connection.is_connected():
            return
        body = encode({"at": time.time(), "lengths": dict(lengths)})
        for topic in self._lengths_topics:
            connection.publish(topic, body, retain=True)

    def _send(self, topic: str, body: bytes) -> bool:
        """The ``send`` of every ``ActiveProfile``: only while the connection is up. When it is
        not, the next connection sends what it carries."""
        connection = self._connection
        return connection is not None and connection.publish(topic, body)


class Publisher:
    """One connection to the broker, which every active profile sends on. paho's thread keeps it
    up and reconnects, and this class's own thread waits for changes and repeats and hands each
    pass to a ``Sender``.

    It keeps no result: each message comes from ``latest()``, a change only saying when to send,
    so a reload needs no restart and nothing it sends is older than ``latest()``.
    """

    def __init__(
        self, settings: PublisherSettings, source: ResultSource, connect: Connect | None = None
    ) -> None:
        """``connect`` stands in for paho, to the broker the settings name. Raises
        ``ProfileError`` for an active profile that is wrong."""
        self._connect = paho_connect(settings) if connect is None else connect
        self._source = source
        self._profiles = [load_profile(name) for name in settings.profiles]
        names = [profile.name for profile in self._profiles]
        for name in {name for name in names if names.count(name) > 1}:
            raise ProfileError(f"two active profiles are named {name}")
        self._sender: Sender | None = None  # Made with the connection, on this class's thread.
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._stopping.clear()
        self._thread = threading.Thread(target=self._run, name="mqtt", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Sends ``unknown`` for every sensor, if the connection is up, then disconnects."""
        self._stopping.set()
        if self._thread is not None:
            self._thread.join(_JOIN_WAIT)
            self._thread = None

    @property
    def profiles(self) -> tuple[Profile, ...]:
        return tuple(self._profiles)

    def last_messages(self) -> dict[str, dict[str, LastMessage]]:
        """Sensor id to profile name to what that profile last sent for it."""
        sender = self._sender
        return {} if sender is None else sender.last_messages()

    def _run(self) -> None:
        """Serves until ``stop()``. An error here ends publishing: it is logged, and the
        connection disconnects cleanly with nothing more sent. Nothing restarts it."""
        subscription: L1Subscription | None = None
        connection: Connection | None = None
        try:
            subscription = self._source.subscribe()
            if self._profiles:
                client_id = f"occupancy-service-{secrets.token_hex(4)}"
                connection = self._connect(client_id, "shared")
            self._sender = sender = Sender(self._profiles, connection)
            while not self._stopping.is_set():
                self._serve_once(subscription, sender)
            sender.stop(self._source.latest())
        except Exception:
            _log.exception("publishing has stopped, and the connection to the broker is closed")
        finally:
            if subscription is not None:
                subscription.close()
            if connection is not None:
                connection.disconnect()
                connection.join()

    def _serve_once(self, subscription: L1Subscription, sender: Sender) -> None:
        """Waits for the first change or the next repeat, then hands every change and the newest
        result to ``sender``."""
        first = subscription.get(max(min(_WAKE, sender.next_due() - time.monotonic()), 0))
        newest = self._source.latest()
        # latest() queues each change up to its result before it returns, so after this no
        # change up to that result is still unread.
        changes = [] if first is None else [first]
        while (change := subscription.get(0)) is not None:
            changes.append(change)
        sender.step(changes, newest, time.monotonic())
