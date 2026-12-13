"""Flip detection, from the brightness of frames' area and a flip time to a delay, and ``POST
/live/flip`` over real HTTP, on a fake source."""

import dataclasses
import http.client
import io
import json
import time
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import pytest
from fake_l1 import HEIGHT, WIDTH, FakeScorer, FakeSource, jpeg, wait_for
from PIL import Image

from occupancy_service.flip import Area, brightness, flip_delay_ms
from occupancy_service.l1 import L1Loop, L1Settings
from occupancy_service.server import LiveServer, ServerSettings

DARK, BRIGHT = 20.0, 220.0  # Their midpoint is 120.


def test_dark_frames_then_bright_ones_give_the_time_of_the_first_bright_one() -> None:
    frames = [(10.02, 20.0), (10.05, 24.0), (10.08, 215.0), (10.11, 220.0)]
    delay = flip_delay_ms(frames, flipped_at=10.0, level=DARK, last_level=BRIGHT)
    assert delay is not None
    assert round(delay, 6) == 80


def test_a_frame_at_the_midpoint_or_short_of_it_does_not_count() -> None:
    frames = [(10.02, 119.0), (10.05, 120.0), (10.08, 120.5)]
    delay = flip_delay_ms(frames, flipped_at=10.0, level=DARK, last_level=BRIGHT)
    assert delay is not None
    assert round(delay, 6) == 80


def test_frames_that_never_cross_the_midpoint_give_no_delay() -> None:
    frames = [(10.02, 20.0), (10.05, 120.0)]
    assert flip_delay_ms(frames, flipped_at=10.0, level=DARK, last_level=BRIGHT) is None


def test_bright_to_dark_works_as_dark_to_bright() -> None:
    frames = [(10.02, 220.0), (10.05, 120.0), (10.08, 119.5), (10.11, 20.0)]
    delay = flip_delay_ms(frames, flipped_at=10.0, level=BRIGHT, last_level=DARK)
    assert delay is not None
    assert round(delay, 6) == 80


def test_the_first_flip_gives_no_delay() -> None:
    frames = [(10.02, 20.0), (10.05, 220.0)]
    assert flip_delay_ms(frames, flipped_at=10.0, level=DARK, last_level=None) is None


BLACK, WHITE = jpeg(color="black"), jpeg(color="white")


@dataclass
class Service:
    server: LiveServer
    source: FakeSource

    def flip(self, body: bytes | None = None, **headers: str) -> tuple[int, Any]:
        """One POST on its own connection."""
        connection = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=10)
        try:
            connection.request("POST", "/live/flip", body, headers=headers)
            response = connection.getresponse()
            body = response.read()
            return response.status, json.loads(body) if body else None
        finally:
            connection.close()


@contextmanager
def serving() -> Iterator[Service]:
    source = FakeSource()
    loop = L1Loop(L1Settings(None), source, FakeScorer({}))
    server = LiveServer(ServerSettings(port=0), loop, camera=source)
    server.start()
    try:
        yield Service(server, source)
    finally:
        server.stop()


@contextmanager
def awaited_flip(service: Service, body: bytes | None = None) -> Iterator[Future[tuple[int, Any]]]:
    """Send a flip, and run the block once the service awaits a frame that shows it."""
    with ThreadPoolExecutor(1) as pool:
        answer = pool.submit(service.flip, body)
        wait_for(lambda: service.source.queues)
        yield answer


def ms_between(earlier: datetime, later: datetime) -> float:
    return (later - earlier).total_seconds() * 1000


def test_the_first_flip_answers_null() -> None:
    with serving() as service:
        service.source.show(WHITE)
        assert service.flip() == (200, {"delay_ms": None})


def test_a_flip_followed_by_a_changed_frame_answers_its_delay_in_ms() -> None:
    with serving() as service:
        service.source.show(WHITE)
        service.flip()
        service.source.show(BLACK)
        sent = datetime.now(UTC)
        with awaited_flip(service) as answer:
            awaited = datetime.now(UTC)
            service.source.show(BLACK)
            changed = service.source.show(WHITE)
        status, body = answer.result()
    assert status == 200
    assert ms_between(awaited, changed.arrived_at) <= body["delay_ms"]
    assert body["delay_ms"] <= ms_between(sent, changed.arrived_at)


def test_a_flip_with_no_change_answers_null_after_1_s() -> None:
    with serving() as service:
        service.source.show(WHITE)
        service.flip()
        service.source.show(BLACK)
        start = time.monotonic()
        with awaited_flip(service) as answer:
            service.source.show(BLACK)
        assert answer.result() == (200, {"delay_ms": None})
        assert 0.9 < time.monotonic() - start < 2


def test_a_flip_that_arrives_while_another_is_awaited_answers_null_at_once() -> None:
    with serving() as service:
        service.source.show(WHITE)
        service.flip()
        service.source.show(BLACK)
        with awaited_flip(service) as answer:
            start = time.monotonic()
            second = service.flip()
            took = time.monotonic() - start
            service.source.show(WHITE)
        _, first = answer.result()
    assert second == (200, {"delay_ms": None})
    assert took < 0.5
    assert first["delay_ms"] > 0  # The first is timed as if the second had not come.


def test_two_frames_arriving_close_together_are_both_checked() -> None:
    with serving() as service:
        service.source.show(WHITE)
        service.flip()
        service.source.show(BLACK)
        sent = datetime.now(UTC)
        with awaited_flip(service) as answer:
            changed = service.source.show(WHITE)
            service.source.show(BLACK)
        _, body = answer.result()
    assert 0 < body["delay_ms"] <= ms_between(sent, changed.arrived_at)


def test_a_flip_with_no_frame_before_it_answers_null() -> None:
    with serving() as service:
        assert service.flip() == (200, {"delay_ms": None})
        service.source.show(BLACK)
        assert service.flip() == (200, {"delay_ms": None})


def test_a_request_from_a_foreign_origin_is_refused() -> None:
    with serving() as service:
        service.source.show(WHITE)
        host = "layout.example:8000"
        assert service.flip(Host=host, Origin="http://elsewhere.example")[0] == 403
        assert service.flip(Host=host, Origin="http://layout.example:8000")[0] == 200


def test_a_body_is_read_and_one_of_no_known_length_is_refused() -> None:
    head = "POST /live/flip HTTP/1.1\r\nHost: test\r\nTransfer-Encoding: chunked\r\n\r\n"
    with serving() as service:
        service.source.show(WHITE)
        connection = http.client.HTTPConnection("127.0.0.1", service.server.port, timeout=10)
        try:
            connection.request("POST", "/live/flip", b"{}")
            response = connection.getresponse()
            assert (response.status, json.loads(response.read())) == (200, {"delay_ms": None})
            # Only the head: the answer closes the connection, as the end of such a body cannot
            # be told.
            connection.sock.sendall(head.encode())
            unsized = b""
            while chunk := connection.sock.recv(65536):
                unsized += chunk
        finally:
            connection.close()

    assert unsized.startswith(b"HTTP/1.1 411 ")


def test_a_service_given_no_camera_has_no_flip() -> None:
    server = LiveServer(ServerSettings(port=0), L1Loop(L1Settings(None), FakeSource()))
    server.start()
    try:
        assert Service(server, FakeSource()).flip()[0] == 404
    finally:
        server.stop()


def centre_of(inside: str, outside: str) -> bytes:
    """A frame of ``outside`` whose middle quarter each way, and a little past it, is ``inside``."""
    image = Image.new("RGB", (WIDTH, HEIGHT), outside)
    image.paste(inside, (WIDTH * 5 // 16, HEIGHT * 5 // 16, WIDTH * 11 // 16, HEIGHT * 11 // 16))
    out = io.BytesIO()
    image.save(out, "JPEG")
    return out.getvalue()


def test_with_no_area_brightness_is_that_of_the_frames_centre() -> None:
    bright = brightness(centre_of("white", "black"))
    dark = brightness(centre_of("black", "white"))
    assert bright is not None and bright > 250
    assert dark is not None and dark < 5


def area_of(inside: str, outside: str, area: Area) -> bytes:
    """A frame of ``outside`` whose ``area`` is ``inside``."""
    image = Image.new("RGB", (WIDTH, HEIGHT), outside)
    image.paste(inside, (area.x, area.y, area.x + area.width, area.y + area.height))
    out = io.BytesIO()
    image.save(out, "JPEG")
    return out.getvalue()


CORNER = Area(x=8, y=16, width=64, height=48)  # Wholly outside the middle quarter.


def test_brightness_is_that_of_the_area_given() -> None:
    bright = brightness(area_of("white", "black", CORNER), CORNER)
    dark = brightness(area_of("black", "white", CORNER), CORNER)
    assert bright is not None and bright > 250
    assert dark is not None and dark < 5


def test_a_frame_that_does_not_decode_has_no_brightness() -> None:
    assert brightness(b"not a jpeg") is None


CORNER_WHITE = area_of("white", "black", CORNER)


def asking(area: Area) -> bytes:
    return json.dumps({"area": dataclasses.asdict(area)}).encode()


def test_a_flip_with_an_area_reads_only_that_area() -> None:
    with serving() as service:
        service.source.show(CORNER_WHITE)
        service.flip(asking(CORNER))
        service.source.show(BLACK)
        with awaited_flip(service, asking(CORNER)) as answer:
            service.source.show(CORNER_WHITE)
        status, body = answer.result()
    assert status == 200
    assert body["delay_ms"] > 0


def test_a_flip_with_no_area_reads_the_middle_quarter() -> None:
    with serving() as service:
        service.source.show(CORNER_WHITE)
        service.flip()
        service.source.show(BLACK)
        with awaited_flip(service) as answer:
            service.source.show(CORNER_WHITE)
        assert answer.result() == (200, {"delay_ms": None})


@pytest.mark.parametrize(
    "area",
    [
        Area(x=WIDTH - 10, y=0, width=20, height=10),
        Area(x=0, y=HEIGHT - 10, width=10, height=20),
        Area(x=-1, y=0, width=10, height=10),
        Area(x=0, y=-1, width=10, height=10),
        Area(x=0, y=0, width=0, height=10),
        Area(x=0, y=0, width=10, height=0),
        Area(x=0, y=0, width=-10, height=10),
    ],
)
def test_an_area_not_wholly_inside_the_frame_or_with_no_size_is_refused_and_not_measured(
    area: Area,
) -> None:
    with serving() as service:
        service.source.show(CORNER_WHITE)
        service.flip(asking(CORNER))
        service.source.show(BLACK)
        refused = service.flip(asking(area))
        with awaited_flip(service, asking(CORNER)) as answer:
            service.source.show(CORNER_WHITE)
        _, body = answer.result()
    assert refused == (422, {"error": "area/frame", "reason": f"the frame is {WIDTH} × {HEIGHT}"})
    assert body["delay_ms"] > 0  # Timed against the levels before the refused flip.


def test_an_area_that_fills_the_frame_is_taken() -> None:
    with serving() as service:
        service.source.show(WHITE)
        assert service.flip(asking(Area(0, 0, WIDTH, HEIGHT))) == (200, {"delay_ms": None})


@pytest.mark.parametrize("body", [b"flipped", b"[]", b'"area"'])
def test_a_body_that_is_not_a_json_object_is_refused(body: bytes) -> None:
    with serving() as service:
        service.source.show(WHITE)
        assert service.flip(body) == (422, {"error": "body/json"})


@pytest.mark.parametrize(
    "area",
    [
        None,
        [0, 0, 10, 10],
        {"x": 0, "y": 0, "width": 10},
        {"x": 0, "y": 0, "width": 10, "height": 10, "depth": 1},
        {"x": 0.5, "y": 0, "width": 10, "height": 10},
        {"x": "0", "y": 0, "width": 10, "height": 10},
        {"x": True, "y": 0, "width": 10, "height": 10},
    ],
)
def test_an_area_that_is_not_four_whole_numbers_is_refused(area: Any) -> None:
    with serving() as service:
        service.source.show(WHITE)
        assert service.flip(json.dumps({"area": area}).encode()) == (422, {"error": "area/number"})


def test_a_frame_after_the_flip_that_the_area_does_not_fit_is_left_out() -> None:
    small = jpeg(width=CORNER.x + CORNER.width - 1, height=HEIGHT, color="white")
    with serving() as service:
        service.source.show(CORNER_WHITE)
        service.flip(asking(CORNER))
        service.source.show(BLACK)
        with awaited_flip(service, asking(CORNER)) as answer:
            service.source.show(small)
        assert answer.result() == (200, {"delay_ms": None})
