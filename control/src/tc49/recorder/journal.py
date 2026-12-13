"""The recorder's file: one JSON line per message, and the trim that bounds it.

A line is `{"at", "topic", "retained", "payload"}`. `at` is the wall clock in
UTC to the millisecond, stamped as the message arrives, ISO 8601 with a
`+00:00` offset. `retained` is the broker's flag: `true` on a row handed over
as the recorder subscribed, `false` on everything published while it is
connected, a state row included. `payload` is the JSON value the message
carried, `null` for an empty one (a retained row cleared); a payload that
cannot be read as JSON is kept as a string under `text` in its place. Nothing a message carries makes the recorder fail
(BUS.md, "A recorder that watches a broker may not").

Each line is flushed as it is written. Past `limit` bytes the oldest lines
go, down to the newest `keep` bytes: the trimmed file is written beside the
old one and renamed over it, so the file is whole JSON lines at every moment.
"""

import json
import os
from datetime import UTC, datetime
from pathlib import Path

LIMIT = 50 * 2**20
KEEP = 40 * 2**20


def stamp() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def line(at: str, topic: str, retained: bool, raw: bytes) -> str:
    entry: dict[str, object] = {"at": at, "topic": topic, "retained": retained}
    if not raw:
        entry["payload"] = None
    else:
        try:
            entry["payload"] = json.loads(raw)
        except (ValueError, RecursionError):
            entry["text"] = raw.decode(errors="replace")
    return json.dumps(entry, separators=(",", ":")) + "\n"


class Journal:
    def __init__(self, path: Path, limit: int = LIMIT, keep: int = KEEP) -> None:
        self._path = path
        self._limit = limit
        self._keep = keep
        path.parent.mkdir(parents=True, exist_ok=True)
        self._file = path.open("a", encoding="utf-8")

    def record(self, topic: str, retained: bool, raw: bytes) -> None:
        self._file.write(line(stamp(), topic, retained, raw))
        self._file.flush()
        if self._file.tell() > self._limit:
            self._trim()

    def close(self) -> None:
        self._file.close()

    def _trim(self) -> None:
        self._file.close()
        data = self._path.read_bytes()
        # The newest `keep` bytes, from the first line that starts in them.
        start = data.index(b"\n", len(data) - self._keep - 1) + 1
        trimmed = self._path.with_name(self._path.name + ".trim")
        trimmed.write_bytes(data[start:])
        os.replace(trimmed, self._path)
        self._file = self._path.open("a", encoding="utf-8")
