"""`python -m tc49.recorder.jumps` over `jumps.jsonl`, a recording written
with the recorder's own `line`.

In it `express` jumps four times: to 30 km/h as it starts, to 44 km/h after
a curve row, from 40 to 26.5 km/h in three steps of 4.5 km/h after its far
signal goes to `stop`, and to 0 from 24.5 km/h at its far sensor's report.
`freight` runs clean: up to 9 km/h a step at a time, with one step 2.1 km/h
by the rounding, and a stop from creep speed at its far sensor. Both
trains' rates are 20 km/h per second, 2.0 km/h a step.

Each test runs the command as the owner does, and checks that it exits 0.
"""

import subprocess
import sys
from pathlib import Path

from tc49.recorder.journal import line

RECORDING = Path(__file__).with_name("jumps.jsonl")


def jumps(*args: str) -> str:
    """What `python -m tc49.recorder.jumps` prints with `args`, once it has
    exited 0."""
    ran = subprocess.run(
        [sys.executable, "-m", "tc49.recorder.jumps", *args],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ran.returncode == 0, ran.stderr
    return ran.stdout


def test_each_jump_is_listed_with_what_came_before_it_for_its_train() -> None:
    assert jumps(str(RECORDING)).split("\n") == [
        "4 jumps",
        "",
        (
            "2026-12-16T10:00:01.400+00:00  express  0.0 to 30.0 km/h in 1 step,"
            " a step at most 2.0"
        ),
        '     -0.900  tc49/layout/sensor {"addr":"a.B","occupancy":"occupied"}',
        '     -0.200  tc49/dispatch/state/aspects {"a.B":"clear","b.B":"clear"}',
        (
            '     -0.100  tc49/layout/move {"train":"express","connection":"ab",'
            '"transit":"1","into":"b","last":true}'
        ),
        "",
        (
            "2026-12-16T10:00:03.500+00:00  express  36.0 to 44.0 km/h in 1 step,"
            " a step at most 2.0"
        ),
        '     -0.900  tc49/layout/sensor {"addr":"b.A","occupancy":"occupied"}',
        (
            '     -0.500  tc49/layout/pass_timed {"train":"express","block":"b",'
            '"entry":"b.A","seconds":1.5,"length":600,"cars":2,"addr":"3",'
            '"fraction":0.3}'
        ),
        (
            '     -0.300  tc49/curves/state/curve/3 {"at":3.2,"addr":"3",'
            '"points":[[0.5,120.0],[1.0,240.0]],"measured":120.0,"measurements":4,'
            '"top":240.0}'
        ),
        "",
        (
            "2026-12-16T10:00:05.400+00:00  express  40.0 to 26.5 km/h in 3 steps,"
            " a step at most 2.0"
        ),
        '     -0.100  tc49/dispatch/state/aspects {"b.B":"stop"}',
        "",
        (
            "2026-12-16T10:00:05.900+00:00  express  24.5 to 0.0 km/h in 1 step,"
            " a step at most 2.0"
        ),
        '     -0.600  tc49/dispatch/state/aspects {"b.B":"stop"}',
        '     -0.100  tc49/layout/sensor {"addr":"b.B","occupancy":"occupied"}',
        "",
    ]


def test_a_recording_with_no_jump_says_it_found_none(tmp_path: Path) -> None:
    recording = tmp_path / "bus.jsonl"
    rates = b'"acceleration":20,"deceleration":20'
    recording.write_text(
        "".join(
            line(
                f"2026-12-16T10:00:0{second}.000+00:00",
                "tc49/layout/state/speeds",
                False,
                b'{"speeds":{"freight":{"speed":%s,%s}}}' % (speed, rates),
            )
            for second, speed in enumerate((b"0.0", b"2.0", b"0.0"))
        )
    )

    assert jumps(str(recording)) == "no jump\n"


def test_a_coast_of_a_train_with_a_low_deceleration_is_no_jump(
    tmp_path: Path,
) -> None:
    """The train loses 0.5 km/h a step, 5 km/h per second, with a deceleration
    of 3 (#1909)."""
    recording = tmp_path / "bus.jsonl"
    rates = b'"acceleration":20,"deceleration":3'
    recording.write_text(
        "".join(
            line(
                f"2026-12-16T10:00:00.{tenth}00+00:00",
                "tc49/layout/state/speeds",
                False,
                b'{"speeds":{"freight":{"speed":%s,%s}}}' % (speed, rates),
            )
            for tenth, speed in enumerate((b"40.0", b"39.5", b"39.0"))
        )
    )

    assert jumps(str(recording)) == "no jump\n"


def test_the_help_says_what_a_jump_is() -> None:
    said = " ".join(jumps("--help").split())

    assert "A jump is a change of a train's speed" in said
    assert "the higher of its deceleration and the coasting rate" in said
    assert "creep speed, 10 km/h, or less is no jump" in said
    assert "Consecutive jumps of one train are listed as one" in said
