"""`python -m tc49.recorder.trip` over a hand-written recording."""

import json
from pathlib import Path

import pytest

from tc49.recorder.trip import main

DAY = "2026-11-30T12:00:"


def frame(second: str, topic: str, payload: object, retained: bool = False) -> str:
    return json.dumps(
        {
            "at": f"{DAY}{second}+00:00",
            "topic": topic,
            "retained": retained,
            "payload": payload,
        }
    )


RECORDING = [
    # Handed to the recorder as it connected, long before the trip.
    frame(
        "00.000",
        "tc49/dispatch/state/allocation",
        {
            "trains": {"t1": "a"},
            "crossing": {},
            "locks": {"a": "t1"},
            "occupied": {"t1": ["a"]},
            "requests": [],
        },
        retained=True,
    ),
    frame(
        "00.000",
        "tc49/layout/state/wanted/point/5",
        {"addr": "5", "position": "closed"},
        retained=True,
    ),
    frame(
        "40.000",
        "tc49/dispatch/move_granted",
        {"id": "r1", "train": "t1", "transit": "c.x", "into": "b", "aspect": "clear"},
    ),
    frame(
        "40.100",
        "tc49/dispatch/state/allocation",
        {
            "trains": {},
            "crossing": {"t1": "c.x"},
            "locks": {"a": "t1", "c.x": "t1", "b": "t1"},
            "occupied": {"t1": ["a"]},
            "requests": [],
        },
    ),
    frame(
        "40.200",
        "tc49/layout/align",
        {
            "connection": "c",
            "transit": "x",
            "points": [{"addr": "5", "position": "thrown", "reported": False}],
        },
    ),
    frame(
        "40.300",
        "tc49/layout/state/wanted/point/5",
        {"addr": "5", "position": "thrown"},
    ),
    frame(
        "40.400",
        "tc49/layout/move",
        {"train": "t1", "connection": "c", "transit": "x", "into": "b", "last": True},
    ),
    frame(
        "41.000",
        "tc49/layout/sensor",
        {"addr": "b.w", "occupancy": "occupied"},
    ),
    frame(
        "42.000",
        "tc49/layout/state/device/track",
        {"power": "on", "reason": "district B tripped"},
    ),
]


def test_a_trip_is_told_from_the_grant_to_the_cut(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    recording = tmp_path / "bus.jsonl"
    recording.write_text("\n".join(RECORDING) + "\n")

    main([str(recording)])

    said = capsys.readouterr().out
    points = said[said.index("\npoints\n") : said.index("\ntrains\n")]
    trains = said[said.index("\ntrains\n") :]
    assert points.split("\n")[2:] == [
        "  5: wanted closed at the start",
        "     -1.800  align c.x thrown",
        "     -1.700  wanted/point thrown",
        "",
    ]
    assert trains.split("\n")[2:] == [
        "  t1: in a, locks a",
        "     -2.000  granted c.x into b, clear",
        "     -1.600  move c.x into b",
        "     -1.000  sensor b.w occupied, block b",
        "",
    ]


def test_every_message_in_the_window_is_listed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    recording = tmp_path / "bus.jsonl"
    recording.write_text("\n".join(RECORDING) + "\n")

    main([str(recording), "--before", "1.5"])

    said = capsys.readouterr().out
    messages = said[said.index("\nmessages\n") : said.index("\npoints\n")]
    assert messages.split("\n")[2:] == [
        '     -1.000  tc49/layout/sensor {"addr":"b.w","occupancy":"occupied"}',
        (
            "      0.000  tc49/layout/state/device/track"
            ' {"power":"on","reason":"district B tripped"}'
        ),
        "",
    ]


def test_the_trip_is_where_the_cut_began_not_where_it_was_said_again(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cut = {"power": "on", "reason": "district B tripped"}
    recording = tmp_path / "bus.jsonl"
    again = [
        frame("43.000", "tc49/layout/state/device/track", cut),
        # The recorder reconnecting, handed the row again.
        frame("50.000", "tc49/layout/state/device/track", cut, retained=True),
    ]
    recording.write_text("\n".join([*RECORDING, *again]) + "\n")

    main([str(recording)])

    said = capsys.readouterr().out
    assert said.startswith("trip at 2026-11-30T12:00:42.000+00:00,")
