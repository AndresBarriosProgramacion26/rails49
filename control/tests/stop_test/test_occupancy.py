"""`HttpRows` against a local server standing in for occupancy-service's
`POST <base>/row` (rails49/occupancy-service#130)."""

import json
import threading
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from tc49.stop_test.occupancy import HttpRows, Row, RowFailed, RowPoint

type Answer = Callable[[BaseHTTPRequestHandler], None]


class Service:
    """What was asked, and what is answered: `answer` writes the reply."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, str, dict[str, Any], str | None]] = []
        self.answer: Answer = lambda handler: None


@pytest.fixture
def service() -> Iterator[tuple[Service, str]]:
    held = Service()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers["Content-Length"])
            body = json.loads(self.rfile.read(length))
            held.asked.append(
                (self.command, self.path, body, self.headers.get("Origin"))
            )
            held.answer(self)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield held, f"http://127.0.0.1:{server.server_port}/live"
    finally:
        server.shutdown()
        server.server_close()


def replies(status: int, body: bytes) -> Answer:
    def answer(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(status)
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    return answer


ROW = {
    "points": [
        {"mm": 0, "score": 0.97, "occupied": True},
        {"mm": 2, "score": 0.4, "occupied": False},
    ],
    "frame": "20261202T201405.123456Z.jpg",
}


def test_a_row_is_asked_with_its_four_fields_and_read(
    service: tuple[Service, str],
) -> None:
    held, base = service
    held.answer = replies(200, json.dumps(ROW).encode())

    row = HttpRows(base).row("cam/east_far", "east.A")

    assert held.asked == [
        (
            "POST",
            "/live/row",
            {
                "sensor": "cam/east_far",
                "away_from": "east.A",
                "step_mm": 2,
                "length_mm": 150,
            },
            None,
        )
    ]
    assert row == Row(
        (RowPoint(0, 0.97, True), RowPoint(2, 0.4, False)),
        "20261202T201405.123456Z.jpg",
    )


def test_a_refusal_raises_with_the_status_and_the_services_words(
    service: tuple[Service, str],
) -> None:
    held, base = service
    held.answer = replies(
        409, json.dumps({"error": "row/unscored", "reason": "drift"}).encode()
    )

    with pytest.raises(RowFailed) as failed:
        HttpRows(base).row("east.B", "east.A")

    for said in ("409", "row/unscored", "drift"):
        assert said in str(failed.value)


def test_an_answer_that_is_not_json_raises(service: tuple[Service, str]) -> None:
    held, base = service
    held.answer = replies(200, b"<html>")

    with pytest.raises(RowFailed) as failed:
        HttpRows(base).row("east.B", "east.A")

    assert "200" in str(failed.value)


def test_a_service_that_does_not_answer_in_3_s_raises(
    service: tuple[Service, str],
) -> None:
    held, base = service
    let_go = threading.Event()

    def silent(handler: BaseHTTPRequestHandler) -> None:
        let_go.wait(10)

    held.answer = silent

    began = time.monotonic()
    with pytest.raises(RowFailed) as failed:
        HttpRows(base).row("east.B", "east.A")
    let_go.set()

    assert 2.9 < time.monotonic() - began < 6
    assert "no answer" in str(failed.value)


def test_an_answer_cut_short_raises(service: tuple[Service, str]) -> None:
    """The service says 20 bytes follow, sends 5 and closes."""
    held, base = service

    def short(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(200)
        handler.send_header("Content-Length", "20")
        handler.end_headers()
        handler.wfile.write(b'{"poi')
        handler.close_connection = True

    held.answer = short

    with pytest.raises(RowFailed) as failed:
        HttpRows(base).row("east.B", "east.A")

    assert "no answer" in str(failed.value)


def test_an_answer_with_no_status_line_raises(service: tuple[Service, str]) -> None:
    held, base = service

    def garbled(handler: BaseHTTPRequestHandler) -> None:
        handler.wfile.write(b"row\r\n\r\n")
        handler.close_connection = True

    held.answer = garbled

    with pytest.raises(RowFailed) as failed:
        HttpRows(base).row("east.B", "east.A")

    assert "no answer" in str(failed.value)
