"""The stop test's command line: `uv run stop-test …` (rails49/.github#90).

A client of the broker, as `tc49 readings` is, and the owner of the loop
`StopTest` runs in: it advances the clock to the time since the start, calls
`settle()`, drains the bus, and waits for the next message, for `due()` or for
`PERIOD_S`, whichever is soonest. Its own parser, and no `__main__`: it is
not an app on the broker.
"""

import argparse
import math
import secrets
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol, cast

from tc49.lib.clock import Clock
from tc49.lib.documents import Documents
from tc49.lib.loading import RAILROAD
from tc49.lib.mqtt import MqttBus, address
from tc49.lib.settings import SPEED_MAX_KMH, scale
from tc49.lib.startup import connected, retained
from tc49.stop_test.occupancy import HttpRows
from tc49.stop_test.plan import Plan
from tc49.stop_test.program import READ_AT_START, SETTINGS, StopTest, refusal
from tc49.stop_test.report import csv_text, summary

PERIOD_S = 0.05
"""The longest the loop waits between two turns."""


def sensor_name(drawing: dict[str, Any], end: str) -> str:
    """The name the sensor at `end`, `<block>.<A|B>`, goes by: the block
    symbol's `sensors` value for that end letter, or `end` itself where the
    drawing gives none (DRAWING.md). The id occupancy-service's archive
    knows the sensor by."""
    block, _, letter = end.partition(".")
    symbols = cast(dict[str, Any], drawing.get("symbols") or {})
    symbol = cast(dict[str, Any], symbols.get(block) or {})
    sensors = cast(dict[str, Any], symbol.get("sensors") or {})
    named = sensors.get(letter)
    return named if isinstance(named, str) and named else end


def _speed(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{text}' is not a number") from None
    if not math.isfinite(value) or not 0 < value <= SPEED_MAX_KMH:
        raise argparse.ArgumentTypeError(
            f"{text} km/h: a speed is above 0 and at most {SPEED_MAX_KMH:g}"
        )
    return value


def _runs(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{text}' is not a whole number") from None
    if value < 1:
        raise argparse.ArgumentTypeError(f"{text} runs: at least 1")
    return value


def command_line() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="stop-test",
        description="Drive a train back and forth between two joined blocks, the"
        " railroad in manual, and measure how far past the far sensor it stops"
        " each time.",
    )
    parser.add_argument("--broker", required=True, metavar="HOST:PORT")
    parser.add_argument(
        "--store", required=True, metavar="URL", help="where the store is served"
    )
    parser.add_argument(
        "--occupancy", required=True, metavar="URL", help="occupancy-service's base"
    )
    parser.add_argument("--train", required=True, metavar="NAME")
    parser.add_argument(
        "--between", required=True, nargs=2, metavar="BLOCK", help="two joined blocks"
    )
    parser.add_argument(
        "--speed", required=True, type=_speed, metavar="KMH", help="scale km/h"
    )
    parser.add_argument("--runs", required=True, type=_runs, metavar="N")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("."),
        metavar="DIR",
        help="where the CSV and the summary go (default the current directory)",
    )
    return parser


def say(line: str) -> None:
    print(f"stop-test: {line}", file=sys.stderr, flush=True)


def main(argv: list[str] | None = None) -> int:
    args = command_line().parse_args(argv)
    try:
        host, port = address(args.broker)
    except ValueError as refused:
        print(refused)
        return 2
    throttle = f"stop-test-{secrets.token_hex(4)}"
    bus = MqttBus(host, port, client_id=throttle)
    try:
        return _run(args, bus, throttle)
    finally:
        bus.close()


def _run(args: argparse.Namespace, bus: MqttBus, throttle: str) -> int:
    stop = threading.Event()
    if not connected(bus, stop, say):
        return 1
    for topic in (RAILROAD, *READ_AT_START):
        retained(bus, topic, stop)
    railroad = bus.last_values.get(RAILROAD, {}).get("name")
    if not isinstance(railroad, str) or not railroad:
        print("No railroad is loaded.")
        return 2
    stated = scale(bus.last_values.get(SETTINGS, {}).get("scale"))
    if stated is None:
        print("tc49/layout/state/settings states no scale.")
        return 2
    documents = Documents(args.store)
    drawing = documents.drawing(railroad)
    blocks = cast(tuple[str, str], tuple(args.between))
    plan = Plan(
        railroad=railroad,
        train=args.train,
        roster=documents.roster(railroad),
        blocks=blocks,
        speed_kmh=args.speed,
        runs=args.runs,
        layout=documents.layout(railroad),
        sensors={
            f"{block}.{end}": sensor_name(drawing, f"{block}.{end}")
            for block in blocks
            for end in "AB"
        },
        scale=stated,
    )
    refused = refusal(bus, plan)
    if refused is not None:
        print(f"The stop test cannot start: {refused}.")
        return 2
    print("Watch the layout. Ctrl-C stops the train and ends the test.")
    try:
        input("Press Enter to start. ")
    except (KeyboardInterrupt, EOFError):
        print()
        return 1

    started = datetime.now(UTC)
    clock = Clock()
    program = StopTest(bus, clock, plan, HttpRows(args.occupancy), throttle)
    for path in measured(program, bus, clock, plan, args.out, started):
        print(path)
    if program.failed is not None or len(program.runs) < plan.runs:
        print(f"Not every run was made: {program.failed}.")
        return 1
    return 0


class Turns(Protocol):
    """What the loop needs of its bus: `MqttBus`."""

    def drain(self) -> None: ...

    def wait(self, timeout_s: float) -> bool: ...


def measured(
    program: StopTest,
    bus: Turns,
    clock: Clock,
    plan: Plan,
    out: Path,
    started: datetime,
) -> tuple[Path, Path]:
    """The loop, until `program` is done, and then the CSV and the summary
    of its runs, written in `out` under a name made of `started`. Ctrl-C
    ends the loop. However the loop ends, an error included, the train is
    released and the two files hold the runs made; an error goes on up after
    that."""
    start = time.monotonic()
    name = f"stop-test-{started:%Y%m%dT%H%M%SZ}"
    written = (out / f"{name}.csv", out / f"{name}.md")
    try:
        while not program.done:
            clock.advance(time.monotonic() - start)
            program.settle()
            bus.drain()
            due = program.due()
            left = due - (time.monotonic() - start) if due is not None else PERIOD_S
            bus.wait(min(PERIOD_S, max(0.0, left)))
    except KeyboardInterrupt:
        pass
    finally:
        program.stop()
        out.mkdir(parents=True, exist_ok=True)
        written[0].write_text(csv_text(program.runs))
        written[1].write_text(summary(program.runs, plan))
    return written
