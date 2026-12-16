"""`python -m tc49.recorder.jumps` — each jump of a train's speed, and what
came before it.

    uv run python -m tc49.recorder.jumps <bus.jsonl> [--before 2]

Reads a file the recorder wrote and follows each train's speed on
`tc49/layout/state/speeds` (`JUMP` says what counts as a jump). It lists a
run of consecutive jumps of one train as one jump. For each it prints the
time of the first, the train, the speed before the run and the speed after
it, how many steps the run took, then the messages of the `--before`
seconds up to the first that bear on the train, each time in seconds
relative to it:

- a sensor's report where its level changed, in a block the train holds or
  occupies;
- a change of the aspect of an end of such a block, the ends that changed;
- the train's `move`, `throttle_wanted`, `momentum_wanted` and
  `pass_timed`;
- every curve row, whatever its address.

A block bears on the train where the train holds it, occupies it or stands in
it in any `tc49/dispatch/state/allocation` of those seconds or the last one
before them. A message the broker handed the recorder as it connected
(`retained: true`) is read for where things stood and never listed. A file
with no jump prints `no jump`.

The file is on the box, in the recorder's volume. Copy it to this machine
first:

    ssh box docker cp tc49-recorder-1:/var/lib/tc49/bus.jsonl bus.jsonl
    scp box:bus.jsonl .
"""

import argparse
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from tc49.lib.layout import COASTING_RATE_KMH_S, CREEP_SPEED_KMH
from tc49.lib.roster import STEP_S
from tc49.recorder.trip import (
    ALLOCATION,
    MOVE,
    SENSOR,
    Message,
    compact,
    fields,
    listed,
    read,
)

SPEEDS = "tc49/layout/state/speeds"
ASPECTS = "tc49/dispatch/state/aspects"
CURVE = "tc49/curves/state/curve/"
OF_THE_TRAIN = (
    MOVE,
    "tc49/layout/throttle_wanted",
    "tc49/layout/momentum_wanted",
    "tc49/layout/pass_timed",
)

ROUNDING_KMH = 0.1
"""How far rounding a speed to 0.1 km/h can widen the change between two."""

JUMP = (
    "A jump is a change of a train's speed on tc49/layout/state/speeds, from"
    " one row to the next, by more than one step: 0.1 s at the acceleration"
    " the new row gives where the speed grows, at the higher of its deceleration"
    " and the coasting rate where it shrinks or changes sign, and 0.1 km/h for"
    " the rounding. A stop to 0"
    " from creep speed, 10 km/h, or less is no jump. A row the broker handed"
    " the recorder as it connected is compared with nothing. Consecutive"
    " jumps of one train are listed as one: a row where the train's speed"
    " stays the same does not part them, and a change within its rates does."
)


@dataclass
class Jump:
    """A run of consecutive jumps of one train: `message` is the row of the
    first, `before` the speed before it, `after` the speed after the last,
    `steps` how many rows the run takes and `step` the most one step may
    change the speed by at the first."""

    message: Message
    train: str
    before: float
    after: float
    step: float
    steps: int = 1


@dataclass
class Seen:
    """A message that may bear on a train: one naming `train`, one about the
    block ends `ends`, or one bearing on every train where both are empty.
    `shown` is what is printed for its payload: for an aspects row, the
    aspects that changed, by end."""

    message: Message
    shown: object
    train: str | None = None
    ends: list[str] = field(default_factory=list[str])


@dataclass
class Window:
    """What the seconds before a message hold: the messages that may bear on
    a train, and each allocation since the last one before them."""

    seen: list[Seen] = field(default_factory=list[Seen])
    allocations: list[tuple[datetime, dict[str, Any]]] = field(
        default_factory=list[tuple[datetime, dict[str, Any]]]
    )

    def start(self, at: datetime) -> None:
        self.seen = [s for s in self.seen if s.message.at >= at]
        while len(self.allocations) > 1 and self.allocations[1][0] <= at:
            self.allocations.pop(0)

    def blocks(self, train: str) -> set[str]:
        held: set[str] = set()
        for _at, row in self.allocations:
            held.update(
                str(r) for r, t in fields(row.get("locks")).items() if t == train
            )
            held.update(str(r) for r in listed(fields(row.get("occupied")).get(train)))
            standing = fields(row.get("trains")).get(train)
            if standing is not None:
                held.add(str(standing))
        return held

    def bearing(self, train: str) -> list[tuple[Message, object]]:
        """Each message of the window that bears on `train`, and what is
        printed for it."""
        blocks = self.blocks(train)
        found: list[tuple[Message, object]] = []
        for seen in self.seen:
            ends = [end for end in seen.ends if block_of(end) in blocks]
            if seen.message.topic == ASPECTS and ends:
                found.append((seen.message, {e: fields(seen.shown)[e] for e in ends}))
            elif ends or seen.train == train or (not seen.ends and seen.train is None):
                found.append((seen.message, seen.shown))
        return found


def block_of(end: str) -> str:
    return end.rpartition(".")[0]


def jumped(before: float, after: float, row: dict[str, Any]) -> float | None:
    """The most one step may change the speed by, where the change from
    `before` to `after` is a jump (`JUMP`) at the rates `row` gives, else
    None. A row does not say whether the train coasts, so a fall is judged by
    the higher of its deceleration and the coasting rate."""
    if after == 0.0 and abs(before) <= CREEP_SPEED_KMH:
        return None
    grows = abs(after) > abs(before) and before * after >= 0.0
    rate = row.get("acceleration" if grows else "deceleration")
    if not isinstance(rate, int | float):
        return None
    if not grows:
        rate = max(rate, COASTING_RATE_KMH_S)
    step = rate * STEP_S
    if round(abs(after - before) - step, 6) <= ROUNDING_KMH:
        return None
    return step


def report(messages: Sequence[Message], before: float) -> str:
    window = Window()
    speeds: dict[str, float] = {}
    sensors: dict[str, object] = {}
    aspects: dict[str, object] = {}
    found: list[tuple[Jump, list[tuple[Message, object]]]] = []
    running: dict[str, Jump] = {}
    for message in messages:
        topic, row = message.topic, fields(message.payload)
        window.start(message.at - timedelta(seconds=before))
        if topic == SPEEDS:
            entries = {str(t): fields(e) for t, e in fields(row.get("speeds")).items()}
            now = {
                train: float(entry["speed"])
                for train, entry in entries.items()
                if isinstance(entry.get("speed"), int | float)
            }
            for train, speed in now.items():
                if train not in speeds or message.retained:
                    running.pop(train, None)
                    continue
                if speed == speeds[train]:
                    continue
                step = jumped(speeds[train], speed, entries[train])
                if step is None:
                    running.pop(train, None)
                elif train in running:
                    running[train].after = speed
                    running[train].steps += 1
                else:
                    running[train] = Jump(message, train, speeds[train], speed, step)
                    found.append((running[train], window.bearing(train)))
            for train in set(running) - set(now):
                del running[train]
            speeds = now
        elif topic == ALLOCATION:
            window.allocations.append((message.at, row))
        elif topic == SENSOR:
            addr = str(row.get("addr"))
            if sensors.get(addr) != row.get("occupancy") and not message.retained:
                window.seen.append(Seen(message, row, ends=[addr]))
            sensors[addr] = row.get("occupancy")
        elif topic == ASPECTS:
            now_aspects = fields(row.get("aspects"))
            changed = {e: a for e, a in now_aspects.items() if aspects.get(e) != a}
            if changed and not message.retained:
                window.seen.append(Seen(message, changed, ends=list(changed)))
            aspects = dict(now_aspects)
        elif topic in OF_THE_TRAIN:
            window.seen.append(
                Seen(message, message.payload, train=str(row.get("train")))
            )
        elif topic.startswith(CURVE) and not message.retained:
            window.seen.append(Seen(message, message.payload))
    if not found:
        return "no jump\n"
    out = [f"{len(found)} jump{'' if len(found) == 1 else 's'}"]
    for jump, seen in found:
        at = jump.message.at
        steps = f"{jump.steps} step{'' if jump.steps == 1 else 's'}"
        said = (
            f"{jump.before} to {jump.after} km/h in {steps},"
            f" a step at most {jump.step:.1f}"
        )
        out += ["", f"{at.isoformat(timespec='milliseconds')}  {jump.train}  {said}"]
        out += [
            f"  {(m.at - at).total_seconds():9.3f}  {m.topic} {compact(shown)}"
            for m, shown in seen
        ]
    return "\n".join(out) + "\n"


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m tc49.recorder.jumps",
        description="List each jump of a train's speed in a file the recorder"
        " wrote, with the messages before it that bear on the train.",
        epilog=JUMP,
    )
    parser.add_argument("recording", type=Path, help="a file the recorder wrote")
    parser.add_argument(
        "--before",
        type=float,
        default=2.0,
        help="seconds before each jump to list messages from (2)",
    )
    args = parser.parse_args(argv)
    print(report(read(args.recording), args.before), end="")


if __name__ == "__main__":
    main()
