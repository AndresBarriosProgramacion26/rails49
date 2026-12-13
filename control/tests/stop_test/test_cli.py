"""The stop test's command line (rails49/.github#90)."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tc49.lib.bus import InProcessBus
from tc49.lib.clock import Clock
from tc49.stop_test import cli
from tc49.stop_test.cli import main, measured, sensor_name
from tc49.stop_test.occupancy import Row, RowFailed
from tc49.stop_test.program import StopTest
from tests.layout.railroad import TAKE_WANTED, heard
from tests.stop_test.test_report import plan

DRAWING: dict[str, Any] = {
    "drawing": "line",
    "units": "mm",
    "symbols": {
        "west": {"kind": "block", "length": 1000, "at": [0, 0]},
        "east": {
            "kind": "block",
            "length": 1000,
            "at": [10, 0],
            "sensors": {"B": "cam/east_far"},
        },
    },
}


def test_an_end_the_drawing_names_goes_by_that_name() -> None:
    assert sensor_name(DRAWING, "east.B") == "cam/east_far"


def test_an_end_the_drawing_says_nothing_for_goes_by_its_own() -> None:
    assert sensor_name(DRAWING, "east.A") == "east.A"
    assert sensor_name(DRAWING, "west.B") == "west.B"


def asked(speed: str = "30", runs: str = "30") -> list[str]:
    return [
        "--broker",
        "box:1883",
        "--store",
        "http://box:8081",
        "--occupancy",
        "http://box:8084/live",
        "--train",
        "freight",
        "--between",
        "west",
        "east",
        "--speed",
        speed,
        "--runs",
        runs,
    ]


@pytest.mark.parametrize(
    "argv",
    [asked(speed="0"), asked(speed="501"), asked(runs="0")],
    ids=["speed 0", "speed 501", "runs 0"],
)
def test_a_speed_or_a_count_out_of_range_exits_2_before_connecting(
    argv: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def connects(*args: object, **kwargs: object) -> None:
        raise AssertionError("connected")

    monkeypatch.setattr(cli, "MqttBus", connects)

    with pytest.raises(SystemExit) as exited:
        main(argv)

    assert exited.value.code == 2


class NoRows:
    def row(self, sensor: str, away_from: str) -> Row:
        raise RowFailed("not asked in these tests")


class Breaks:
    """A bus whose first turn of the loop raises `error`."""

    def __init__(self, error: BaseException) -> None:
        self.error = error

    def drain(self) -> None:
        raise self.error

    def wait(self, timeout_s: float) -> bool:
        return False


STARTED = datetime(2026, 12, 2, 20, 14, 5, tzinfo=UTC)
FILES = ["stop-test-20261202T201405Z.csv", "stop-test-20261202T201405Z.md"]


def test_an_error_in_the_loop_releases_the_train_and_writes_the_files(
    tmp_path: Path,
) -> None:
    bus, clock = InProcessBus(Clock()), Clock()
    takes = heard(bus, TAKE_WANTED)
    program = StopTest(bus, clock, plan(), NoRows(), "stop-test-1")

    with pytest.raises(RuntimeError):
        measured(
            program, Breaks(RuntimeError("broke")), clock, plan(), tmp_path, STARTED
        )
    bus.drain()

    assert program.done
    assert takes[-1][1] == {"train": "freight", "throttle": None}
    assert sorted(path.name for path in tmp_path.iterdir()) == FILES


def test_ctrl_c_in_the_loop_releases_the_train_and_writes_the_files(
    tmp_path: Path,
) -> None:
    bus, clock = InProcessBus(Clock()), Clock()
    program = StopTest(bus, clock, plan(), NoRows(), "stop-test-1")

    written = measured(
        program, Breaks(KeyboardInterrupt()), clock, plan(), tmp_path, STARTED
    )

    assert program.done
    assert program.failed == "stopped after 0 of 2 runs"
    assert [path.name for path in written] == FILES
    assert all(path.exists() for path in written)
