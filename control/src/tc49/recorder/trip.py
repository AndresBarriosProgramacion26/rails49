"""`python -m tc49.recorder.trip` — what led up to a district trip.

    uv run python -m tc49.recorder.trip <bus.jsonl> [--at <UTC time>] [--before 30]

Reads a file the recorder wrote and prints the `--before` seconds up to
`--at`, each time in seconds relative to `--at`:

1. **messages**: every message, one line each — time, topic, compact payload.
2. **points**: per point address whose `wanted/point` or `device/point`
   changed in the window, each `align` that named it with its transit and the
   position asked, each `wanted/point` and `device/point`, and each
   `point_wanted`.
3. **trains**: per train with a grant, a move or a sensor reading in the
   window, those events in order, each sensor reading with the block it
   names. A reading is put with the train holding the block's lock at the
   time, or under `no train` where none holds it. Only a change of a
   sensor's level is listed, its reports repeating every second.
   `wanted/traction` is keyed by decoder address, and nothing on the bus
   names the train an address belongs to, so each address that changed is
   listed as `decoder <addr>`.

The state each section starts from is rebuilt from the messages before the
window: the lock table and crossings from the last
`tc49/dispatch/state/allocation`, each point's last `wanted/point` and
`device/point`, each sensor's last level and each decoder's last speed.

`--at` is a UTC time, such as `2026-11-30T12:00:42.000`. It defaults to the
last `tc49/layout/state/device/track` in the file that reads `power: off` or
carries a `reason`: the first of the last run of such frames, leaving out the
row a reconnect hands the recorder again (`retained: true`).

The file is on the box, in the recorder's volume. Fetch it first:

    ssh rails49 docker cp tc49-recorder-1:/var/lib/tc49/bus.jsonl .
"""

import argparse
import copy
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

TRACK = "tc49/layout/state/device/track"
ALLOCATION = "tc49/dispatch/state/allocation"
ALIGN = "tc49/layout/align"
MOVE = "tc49/layout/move"
SENSOR = "tc49/layout/sensor"
GRANTED = "tc49/dispatch/move_granted"
POINT_WANTED = "tc49/dispatch/point_wanted"
WANTED_POINT = "tc49/layout/state/wanted/point/"
DEVICE_POINT = "tc49/layout/state/device/point/"
TRACTION = "tc49/layout/state/wanted/traction/"


@dataclass
class Message:
    at: datetime
    topic: str
    retained: bool
    payload: object


def read(path: Path) -> list[Message]:
    """Every line of the recording that can be read, in file order."""
    found: list[Message] = []
    for text in path.read_text(errors="replace").splitlines():
        try:
            line = json.loads(text)
            at = moment(line["at"])
            topic = str(line["topic"])
        except (ValueError, KeyError, TypeError):
            continue
        retained = line.get("retained") is True
        payload = line.get("payload", line.get("text"))
        found.append(Message(at, topic, retained, payload))
    return found


def moment(text: str) -> datetime:
    at = datetime.fromisoformat(text)
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def tripped(messages: Sequence[Message]) -> datetime | None:
    """Where the last run of `device/track` frames reading `power: off` or
    carrying a reason began. A retained frame is the row handed over again on
    a reconnect and is passed over."""
    began: datetime | None = None
    last: datetime | None = None
    for message in messages:
        if message.topic != TRACK or message.retained:
            continue
        row = fields(message.payload)
        if row.get("power") == "off" or row.get("reason"):
            began = began or message.at
            last = began
        else:
            began = None
    return last


@dataclass
class State:
    """What the window starts from, and goes on from as it is read."""

    allocation: dict[str, Any] = field(default_factory=dict[str, Any])
    wanted: dict[str, str] = field(default_factory=dict[str, str])
    device: dict[str, str] = field(default_factory=dict[str, str])
    sensors: dict[str, str] = field(default_factory=dict[str, str])
    speeds: dict[str, object] = field(default_factory=dict[str, object])

    def take(self, message: Message) -> None:
        topic, row = message.topic, fields(message.payload)
        if topic == ALLOCATION:
            self.allocation = row
        elif topic.startswith(WANTED_POINT):
            self.wanted[topic[len(WANTED_POINT) :]] = str(row.get("position"))
        elif topic.startswith(DEVICE_POINT):
            self.device[topic[len(DEVICE_POINT) :]] = str(row.get("position"))
        elif topic == SENSOR:
            self.sensors[str(row.get("addr"))] = str(row.get("occupancy"))
        elif topic.startswith(TRACTION):
            self.speeds[topic[len(TRACTION) :]] = row.get("speed")

    def table(self, name: str) -> dict[str, Any]:
        return fields(self.allocation.get(name))

    def holder(self, block: str) -> str | None:
        holder = self.table("locks").get(block)
        if holder is not None:
            return str(holder)
        for train, resources in self.table("occupied").items():
            if block in listed(resources):
                return str(train)
        return None

    def train(self, name: str) -> str:
        said: list[str] = []
        if name in self.table("trains"):
            said.append(f"in {self.table('trains')[name]}")
        if name in self.table("crossing"):
            said.append(f"crossing {self.table('crossing')[name]}")
        held = [str(r) for r, t in self.table("locks").items() if t == name]
        said.append(f"locks {' '.join(held)}" if held else "no locks")
        return ", ".join(said)

    def point(self, addr: str) -> str:
        said = [
            f"wanted {self.wanted[addr]}" if addr in self.wanted else "nothing wanted"
        ]
        if addr in self.device:
            said.append(f"reported {self.device[addr]}")
        return ", ".join(said) + " at the start"


def fields(payload: object) -> dict[str, Any]:
    """A payload's fields, none where it is not a JSON object."""
    return cast(dict[str, Any], payload) if isinstance(payload, dict) else {}


def listed(value: object) -> list[object]:
    """A list's items, none where it is not a list."""
    return cast(list[object], value) if isinstance(value, list) else []


def compact(payload: object) -> str:
    return json.dumps(payload, separators=(",", ":"))


def report(messages: Sequence[Message], at: datetime, before: float) -> str:
    start = at - timedelta(seconds=before)
    state = State()
    window: list[Message] = []
    for message in messages:
        if message.at < start:
            state.take(message)
        elif message.at <= at:
            window.append(message)
    begun = copy.deepcopy(state)

    def when(message: Message) -> str:
        return f"  {(message.at - at).total_seconds():9.3f}  "

    every = [f"{when(m)}{m.topic} {compact(m.payload)}" for m in window]

    points: dict[str, list[str]] = {}
    changed: set[str] = set()
    points_start: dict[str, str] = {}
    trains: dict[str, list[str]] = {}
    trains_start: dict[str, str] = {}

    def on_point(addr: str, line: str) -> None:
        points_start.setdefault(addr, begun.point(addr))
        points.setdefault(addr, []).append(line)

    def on_train(name: str, line: str, start: str | None = None) -> None:
        trains_start.setdefault(name, start or begun.train(name))
        trains.setdefault(name, []).append(line)

    for message in window:
        topic, row, stamp = message.topic, fields(message.payload), when(message)
        if topic == ALIGN:
            transit = (
                f"{row.get('connection')}.{row.get('transit')}"
                if row.get("transit") is not None
                else "no transit"
            )
            for point in map(fields, listed(row.get("points"))):
                on_point(
                    str(point.get("addr")),
                    f"{stamp}align {transit} {point.get('position')}",
                )
        elif topic == POINT_WANTED:
            on_point(str(row.get("addr")), f"{stamp}point_wanted {row.get('position')}")
        elif topic.startswith((WANTED_POINT, DEVICE_POINT)):
            prefix = WANTED_POINT if topic.startswith(WANTED_POINT) else DEVICE_POINT
            addr = topic[len(prefix) :]
            known = state.wanted if prefix == WANTED_POINT else state.device
            if known.get(addr) != str(row.get("position")):
                changed.add(addr)
            row_name = prefix.removeprefix("tc49/layout/state/").rstrip("/")
            on_point(addr, f"{stamp}{row_name} {row.get('position')}")
        elif topic == GRANTED:
            on_train(
                str(row.get("train")),
                f"{stamp}granted {row.get('transit')} into {row.get('into')},"
                f" {row.get('aspect')}",
            )
        elif topic == MOVE:
            on_train(
                str(row.get("train")),
                f"{stamp}move {row.get('connection')}.{row.get('transit')}"
                f" into {row.get('into')}",
            )
        elif topic == SENSOR:
            addr = str(row.get("addr"))
            if state.sensors.get(addr) != str(row.get("occupancy")):
                block = addr.rpartition(".")[0]
                holder = state.holder(block)
                on_train(
                    holder if holder is not None else "no train",
                    f"{stamp}sensor {addr} {row.get('occupancy')}, block {block}",
                    None if holder is not None else "blocks no train holds",
                )
        elif topic.startswith(TRACTION):
            addr = topic[len(TRACTION) :]
            if state.speeds.get(addr) != row.get("speed"):
                on_train(
                    f"decoder {addr}",
                    f"{stamp}wanted/traction {row.get('speed')}",
                    f"speed {begun.speeds.get(addr)} at the start",
                )
        state.take(message)

    out = [f"trip at {at.isoformat(timespec='milliseconds')}, {before:g} s before", ""]
    out += ["messages", *every, "", "points"]
    for addr in sorted(changed):
        out += [f"  {addr}: {points_start[addr]}", *points[addr]]
    out += ["", "trains"]
    for name, lines in trains.items():
        out += [f"  {name}: {trains_start[name]}", *lines]
    return "\n".join(out) + "\n"


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m tc49.recorder.trip",
        description="Print what the recorder heard in the seconds before a trip.",
    )
    parser.add_argument("recording", type=Path, help="a file the recorder wrote")
    parser.add_argument(
        "--at",
        type=moment,
        help="the trip, a UTC time; the last device/track off or with a reason",
    )
    parser.add_argument(
        "--before", type=float, default=30.0, help="seconds before --at (30)"
    )
    args = parser.parse_args(argv)
    messages = read(args.recording)
    at = args.at or tripped(messages)
    if at is None:
        parser.error("no device/track in the file reads off or names a reason")
    print(report(messages, at, args.before), end="")


if __name__ == "__main__":
    main()
