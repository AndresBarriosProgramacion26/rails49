"""What the stop test writes: a CSV of its runs and a Markdown summary
(rails49/.github#90)."""

from tc49.lib.layout import Layout
from tc49.lib.roster import Car, Colour, Coupled, Roster, Train
from tc49.stop_test.plan import Plan
from tc49.stop_test.report import Run, csv_text, summary


def run(
    number: int,
    stop_mm: float | None,
    measured_kmh: float | None = None,
    end: str = "east.B",
    speed_kmh: float = 30,
) -> Run:
    return Run(
        run=number,
        block=end.partition(".")[0],
        end=end,
        direction="forward",
        speed_kmh=speed_kmh,
        stop_mm=stop_mm,
        measured_kmh=measured_kmh,
        frame=f"frame-{number}.jpg",
    )


def plan() -> Plan:
    layout = Layout.from_document(
        {
            "layout": "line",
            "blocks": {"west": {"length": 1000}, "east": {"length": 1000}},
            "connections": {"we": {"transits": {"t": ["west.B", "east.A"]}}},
        }
    )
    loco = Car("bench-600", "locomotive", 600, addr="3")
    roster = Roster("line", {"freight": Train((Coupled(loco),), colour=Colour.ORANGE)})
    return Plan(
        railroad="line",
        train="freight",
        roster=roster,
        blocks=("west", "east"),
        speed_kmh=30,
        runs=2,
        layout=layout,
        sensors={},
        scale="N",
    )


def test_the_csv_has_a_header_and_a_line_per_run() -> None:
    runs = [run(1, 42, 29.04), run(2, None, None, end="west.A")]
    assert csv_text(runs).splitlines() == [
        "run,block,end,direction,speed_kmh,stop_mm,measured_kmh,frame",
        "1,east,east.B,forward,30,42,29.0,frame-1.jpg",
        "2,west,west.A,forward,30,none,,frame-2.jpg",
    ]


def table(text: str) -> list[list[str]]:
    """The summary's table, a list of cells per line, the header first and
    the divider left out."""
    rows = [
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in text.splitlines()
        if line.startswith("|")
    ]
    return [rows[0], *rows[2:]]


def test_the_summary_names_the_railroad_the_train_and_the_blocks() -> None:
    text = summary([run(1, 10)], plan())
    assert text.startswith("# Stop test\n")
    for said in ("line", "freight", "3", "west", "east"):
        assert said in text


def test_the_summary_gives_each_end_and_speed_its_figures() -> None:
    east = [run(n, mm, 30.0) for n, mm in enumerate((10, 20, 30, 40, 50), 1)]
    east.append(run(6, None, 28.0))
    west = [run(7, 7, None, end="west.A")]
    faster = [run(8, 60, None, speed_kmh=60), run(9, 80, None, speed_kmh=60)]

    rows = table(summary([*east, *west, *faster], plan()))

    assert rows == [
        [
            "End",
            "km/h asked",
            "Runs",
            "None",
            "Mean (mm)",
            "5th (mm)",
            "95th (mm)",
            "Longest (mm)",
            "Measured km/h",
        ],
        ["east.B", "30", "6", "1", "30.0", "12.0", "48.0", "50.0", "29.7"],
        ["west.A", "30", "1", "0", "7.0", "7.0", "7.0", "7.0", "—"],
        ["east.B", "60", "2", "0", "70.0", "61.0", "79.0", "80.0", "—"],
    ]


def test_an_end_with_no_stop_read_has_no_figures() -> None:
    rows = table(summary([run(1, None)], plan()))
    assert rows[1] == ["east.B", "30", "1", "1", "—", "—", "—", "—", "—"]
