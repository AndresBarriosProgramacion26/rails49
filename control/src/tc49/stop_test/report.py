"""What the stop test writes: a CSV of its runs, and a Markdown summary for
the research note."""

import statistics
from dataclasses import dataclass
from datetime import UTC, datetime

from tc49.stop_test.plan import Plan

HEADER = "run,block,end,direction,speed_kmh,stop_mm,measured_kmh,frame"
NONE = "—"


@dataclass(frozen=True)
class Run:
    """One run: into `block`, stopping at its far end `end`, `<block>.<end>`,
    `forward` where the locomotive's decoder was told a positive speed and
    `reverse` where it was told a negative one, at `speed_kmh` asked.
    `stop_mm` is how far past the far sensor the train stands, None where no
    point of the row read occupied; `measured_kmh` is the speed of the pass
    into the block, None where none was timed; `frame` is the name of the
    frame occupancy-service scored the row on."""

    run: int
    block: str
    end: str
    direction: str
    speed_kmh: float
    stop_mm: float | None
    measured_kmh: float | None
    frame: str


def csv_text(runs: list[Run]) -> str:
    """The header and a line per run: `none` for no stop read, and an empty
    measured speed for no pass timed."""
    lines = [HEADER]
    for one in runs:
        stop = "none" if one.stop_mm is None else f"{one.stop_mm:g}"
        measured = "" if one.measured_kmh is None else f"{one.measured_kmh:.1f}"
        lines.append(
            f"{one.run},{one.block},{one.end},{one.direction},{one.speed_kmh:g},"
            f"{stop},{measured},{one.frame}"
        )
    return "\n".join(lines) + "\n"


def summary(runs: list[Run], plan: Plan) -> str:
    """The railroad, the train, its address, the two blocks and the UTC date,
    then a table with a row per far end and speed asked, in the order the
    runs came."""
    groups: dict[tuple[str, float], list[Run]] = {}
    for one in runs:
        groups.setdefault((one.end, one.speed_kmh), []).append(one)
    lines = [
        "# Stop test",
        "",
        f"- Railroad: {plan.railroad}",
        f"- Train: {plan.train}, locomotive {plan.addr}",
        f"- Blocks: {plan.blocks[0]}, {plan.blocks[1]}",
        f"- Date: {datetime.now(UTC):%Y-%m-%d} (UTC)",
        "",
        (
            "| End | km/h asked | Runs | None | Mean (mm)"
            " | 5th (mm) | 95th (mm) | Longest (mm) | Measured km/h |"
        ),
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for (end, speed), group in groups.items():
        lines.append("| " + " | ".join(_row(end, speed, group)) + " |")
    return "\n".join(lines) + "\n"


def _row(end: str, speed: float, group: list[Run]) -> list[str]:
    stops = [one.stop_mm for one in group if one.stop_mm is not None]
    measured = [one.measured_kmh for one in group if one.measured_kmh is not None]
    if not stops:
        figures = [NONE] * 4
    else:
        # Linear between the closest ranks; one stop is its own 5th and 95th.
        cuts = (
            statistics.quantiles(stops, n=20, method="inclusive")
            if len(stops) > 1
            else [stops[0]]
        )
        figures = [
            f"{mm:.1f}"
            for mm in (statistics.mean(stops), cuts[0], cuts[-1], max(stops))
        ]
    return [
        end,
        f"{speed:g}",
        f"{len(group)}",
        f"{len(group) - len(stops)}",
        *figures,
        f"{statistics.mean(measured):.1f}" if measured else NONE,
    ]
