"""The recorder against a real broker: one line per message, as it came."""

import json
import re
from pathlib import Path

from rails49_testing.broker import Broker, until

from tc49.lib.mqtt import MqttBus
from tc49.recorder.__main__ import recording
from tc49.recorder.journal import Journal

ROW = "tc49/layout/state/power"
EVENT = "tc49/layout/sensor"
STAMP = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}\+00:00$")


def lines(path: Path) -> list[dict[str, object]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_each_message_is_one_line_with_its_retained_flag(
    broker: Broker, tmp_path: Path
) -> None:
    out = tmp_path / "bus.jsonl"
    sender = MqttBus(port=broker.port)
    assert sender.wait_connected()
    sender.publish(ROW, {"power": "on"})
    # Published retained before the recorder is there: it is handed the row
    # as it subscribes.
    assert until(lambda: ROW in sender.last_values)

    client = recording("127.0.0.1", broker.port, Journal(out))
    client.loop_start()
    try:
        assert until(lambda: len(lines(out)) == 1), "the retained row never came"
        sender.publish(EVENT, {"addr": "a.w", "occupancy": "occupied"})
        sender.publish_text(EVENT, "not json")
        sender.clear(ROW)
        assert until(lambda: len(lines(out)) == 4), lines(out)
    finally:
        client.disconnect()
        client.loop_stop()
        sender.close()

    row, event, text, cleared = lines(out)
    assert all(STAMP.match(str(line["at"])) for line in (row, event, text, cleared))
    assert row["topic"] == ROW and row["retained"] is True
    assert isinstance(row["payload"], dict)
    assert row["payload"]["power"] == "on"
    assert event == {
        "at": event["at"],
        "topic": EVENT,
        "retained": False,
        "payload": {"addr": "a.w", "occupancy": "occupied"},
    }
    assert text == {
        "at": text["at"],
        "topic": EVENT,
        "retained": False,
        "text": "not json",
    }
    assert cleared == {
        "at": cleared["at"],
        "topic": ROW,
        "retained": False,
        "payload": None,
    }


def test_a_payload_nested_too_deep_to_read_is_kept_as_text(tmp_path: Path) -> None:
    out = tmp_path / "bus.jsonl"
    journal = Journal(out)
    journal.record(EVENT, False, b"[" * 200_000)
    journal.close()

    (kept,) = lines(out)
    assert kept["text"] == "[" * 200_000


def test_past_the_limit_the_oldest_lines_go(tmp_path: Path) -> None:
    out = tmp_path / "bus.jsonl"
    journal = Journal(out, limit=1024, keep=800)
    for n in range(100):
        journal.record(EVENT, False, json.dumps({"n": n}).encode())
    journal.close()

    kept = lines(out)
    assert out.stat().st_size <= 1024
    assert 5 < len(kept) < 100
    assert [line["payload"] for line in kept] == [
        {"n": n} for n in range(100 - len(kept), 100)
    ]
    assert list(tmp_path.iterdir()) == [out], "the trimmed copy was left behind"
