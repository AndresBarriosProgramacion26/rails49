"""`python -m tc49.recorder.jumps` over `jumps.jsonl`, a recording written
with the recorder's own `line`.

In it `express` jumps three times: to 30 km/h as it starts, to 44 km/h after
a curve row, and to 0 from 40 km/h at its far sensor's report. `freight`
runs clean: up to 9 km/h a step at a time, with one step 2.1 km/h by the
rounding, and a stop from creep speed at its far sensor. Both trains'
rates are 20 km/h per second, 2.0 km/h a step.
"""

from pathlib import Path

import pytest

from tc49.recorder.journal import line
from tc49.recorder.jumps import main

RECORDING = Path(__file__).with_name("jumps.jsonl")


def test_each_jump_is_listed_with_what_came_before_it_for_its_train(
    capsys: pytest.CaptureFixture[str],
) -> None:
    main([str(RECORDING)])

    assert capsys.readouterr().out.split("\n") == [
        "3 jumps",
        "",
        (
            "2026-12-16T10:00:01.400+00:00  express  0.0 to 30.0 km/h,"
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
            "2026-12-16T10:00:03.500+00:00  express  36.0 to 44.0 km/h,"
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
            "2026-12-16T10:00:05.900+00:00  express  40.0 to 0.0 km/h,"
            " a step at most 2.0"
        ),
        '     -0.600  tc49/dispatch/state/aspects {"b.B":"stop"}',
        '     -0.100  tc49/layout/sensor {"addr":"b.B","occupancy":"occupied"}',
        "",
    ]


def test_a_recording_with_no_jump_says_it_found_none(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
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

    main([str(recording)])

    assert capsys.readouterr().out == "no jump\n"


def test_the_help_says_what_a_jump_is(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as ended:
        main(["--help"])

    assert ended.value.code == 0
    said = " ".join(capsys.readouterr().out.split())
    assert "A jump is a change of a train's speed" in said
    assert "creep speed, 10 km/h, or less is no jump" in said
