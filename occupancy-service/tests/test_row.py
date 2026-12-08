"""A row of points along a track past a sensor: where the points go, and ``POST /live/row`` over
real HTTP, on the real L1 loop with a fake source and a scorer that reads the frame."""

import http.client
import json
import math
import re
import socket
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import Any

import classifier
import numpy as np
import pytest
import r49
from fake_l1 import (
    HEIGHT,
    TRACK,
    WIDTH,
    FakeChecks,
    FakeScorer,
    FakeSource,
    PaintedScorer,
    aligned,
    jpeg,
    picture,
    png,
    running,
    wait_for,
    write_archive,
)

from occupancy_service.capture import Frame
from occupancy_service.l1 import L1Loop, L1Settings, patch_inside
from occupancy_service.row import RowRefused, place
from occupancy_service.server import LiveServer, ServerSettings

DPT = 1435 / 87  # The test archive's: one mm is one pixel.


def manifest(
    tmp_path: Path, sensors: dict[str, tuple[float, float]], **replaced: Any
) -> r49.Manifest:
    return r49.load(write_archive(tmp_path / "a", sensors, **replaced)).manifest


def inside(sensor: classifier.Sensor) -> bool:
    return patch_inside(sensor, FakeScorer.shape, DPT, (WIDTH, HEIGHT))


def everywhere(sensor: classifier.Sensor) -> bool:
    return True


def xs(points: list[tuple[float, classifier.Sensor]]) -> list[float]:
    return [round(sensor.x, 6) for _, sensor in points]


def test_the_row_runs_away_from_the_other_sensor(tmp_path: Path) -> None:
    sensors: dict[str, tuple[float, float]] = {
        "B": (160, 120),
        "west": (100, 120),
        "east": (220, 120),
    }
    on = manifest(tmp_path, sensors)

    east = place(on, "B", "west", 2, 10, 0.3, DPT, everywhere)
    west = place(on, "B", "east", 2, 10, 0.3, DPT, everywhere)

    assert [mm for mm, _ in east] == [0, 2, 4, 6, 8, 10]
    assert xs(east) == [160, 162, 164, 166, 168, 170]
    assert xs(west) == [160, 158, 156, 154, 152, 150]
    assert [sensor.id for _, sensor in east] == [f"row-{n}" for n in range(6)]
    assert all(round(sensor.y, 6) == 120 for _, sensor in east)
    # Each point's heading is the track's, whichever way the row runs.
    assert all(sensor.heading == pytest.approx(0) for _, sensor in east + west)


def test_point_0_is_the_point_on_the_track_nearest_the_sensor(tmp_path: Path) -> None:
    on = manifest(tmp_path, {"B": (160, 122), "A": (100, 118)})

    points = place(on, "B", "A", 1, 2, 0.3, DPT, everywhere)

    assert [(round(s.x, 6), round(s.y, 6)) for _, s in points] == [
        (160, 120),
        (161, 120),
        (162, 120),
    ]


def test_on_a_bend_the_points_follow_the_track_and_mm_is_along_it(tmp_path: Path) -> None:
    # A quarter circle of radius 100 from (100, 20) to (200, 120), then straight on to the right.
    bend = {
        "nodes": [
            {"x": 0, "y": 20, "heading": 0},
            {"x": 100, "y": 20, "heading": 0},
            {"x": 200, "y": 120, "heading": math.pi / 2},
        ]
    }
    on = manifest(tmp_path, {"B": (90, 20), "A": (50, 20)}, tracks=[bend])

    points = place(on, "B", "A", 5, 400, 0.3, DPT, everywhere)

    mm, last = points[-1]
    # Along the track: 10 straight, then a curve close to a quarter circle, 157 long.
    assert 160 < mm < 172
    assert (last.x, last.y) == pytest.approx((200, 120), abs=3)
    assert last.heading == pytest.approx(math.pi / 2, abs=0.05)
    steps = [math.dist((a.x, a.y), (b.x, b.y)) for (_, a), (_, b) in pairwise(points)]
    assert all(4.9 < step <= 5.0001 for step in steps)  # Chords of 5 mm along the track.
    middle = next(s for m, s in points if m == 90)  # 80 mm into the curve, about 46°.
    assert math.dist((middle.x, middle.y), (100, 120)) == pytest.approx(100, abs=2)
    assert middle.heading == pytest.approx(math.radians(46), abs=0.05)


def test_the_row_ends_at_the_end_of_the_track(tmp_path: Path) -> None:
    on = manifest(tmp_path, {"B": (160, 120), "A": (100, 120)})

    points = place(on, "B", "A", 2, 1000, 0.3, DPT, everywhere)

    assert points[-1][0] == 160
    assert xs(points)[-1] == WIDTH


def test_the_row_ends_at_the_first_point_whose_patch_crosses_a_frame_edge(
    tmp_path: Path,
) -> None:
    # A patch reaches 3 G, 49.5 pixels, each way along the track. The frame is 320 wide.
    on = manifest(tmp_path, {"B": (160, 120), "A": (100, 120)})

    points = place(on, "B", "A", 2, 150, 0.3, DPT, inside)

    assert points[-1][0] == 110
    assert xs(points)[-1] == 270


def test_the_row_stops_at_its_length(tmp_path: Path) -> None:
    on = manifest(tmp_path, {"B": (160, 120), "A": (100, 120)})

    assert [mm for mm, _ in place(on, "B", "A", 0.5, 1.2, 0.3, DPT, everywhere)] == [0, 0.5, 1]
    assert [mm for mm, _ in place(on, "B", "A", 2, 0, 0.3, DPT, everywhere)] == [0]
    # 3 × 1.1 is 3.3000000000000003 as a float, and still a point of the row, at 3.3.
    assert [mm for mm, _ in place(on, "B", "A", 1.1, 3.3, 0.3, DPT, everywhere)] == [
        0,
        1.1,
        2.2,
        3.3,
    ]


@pytest.mark.parametrize(
    ("sensors", "away_from"),
    [
        ({"B": (160, 120), "A": (100, 40)}, "A"),  # On the other track.
        ({"B": (160, 40), "A": (100, 120)}, "A"),
        ({"B": (160, 120), "A": (100, 126)}, "A"),  # 6 px off it: the limit is 0.3 G, 4.9 px.
        ({"B": (160, 126), "A": (100, 120)}, "A"),
        ({"B": (160, 120), "A": (100, 120)}, "B"),  # The same sensor.
    ],
)
def test_a_sensor_on_another_track_or_off_the_track_is_refused(
    tmp_path: Path, sensors: dict[str, tuple[float, float]], away_from: str
) -> None:
    other = {"nodes": [{"x": 0, "y": 40, "heading": 0}, {"x": WIDTH, "y": 40, "heading": 0}]}
    on = manifest(tmp_path, sensors, tracks=[TRACK, other])

    with pytest.raises(RowRefused) as refused:
        place(on, "B", away_from, 2, 10, 0.3, DPT, everywhere)

    assert (refused.value.status, refused.value.rule) == (422, "sensor/track")


SENSORS = {"east.B": (160.0, 120.0), "east.A": (100.0, 120.0)}
ASK = {"sensor": "east.B", "away_from": "east.A", "step_mm": 2, "length_mm": 150}
FRAME_NAME = re.compile(r"\d{8}T\d{6}\.\d{6}Z\.jpg")


def band(x0: int = 160, x1: int = 200) -> bytes:
    """A black frame, white on the track from ``x0`` to ``x1``, where a train stands."""
    view = np.zeros((HEIGHT, WIDTH, 3), np.uint8)
    view[110:131, x0 : x1 + 1] = 255
    return png(view)


BAND = band()


@dataclass
class Service:
    server: LiveServer
    loop: L1Loop
    source: FakeSource
    scorer: PaintedScorer
    frames: Path

    def show(self, data: bytes) -> Frame:
        """Show a frame, and wait until it is scored."""
        frame = self.source.show(data)
        wait_for(lambda: self.loop.latest().frame == frame)
        return frame

    def row(self, body: Any = ASK, **headers: str) -> tuple[int, Any, http.client.HTTPMessage]:
        """POST ``body`` as JSON, or as it is when it is bytes: the status, the JSON answer and
        the headers."""
        sent = body if isinstance(body, bytes) else json.dumps(body).encode()
        connection = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=10)
        try:
            connection.request("POST", "/live/row", sent, headers)
            response = connection.getresponse()
            answer = response.read()
            return response.status, json.loads(answer) if answer else None, response.headers
        finally:
            connection.close()

    def latest(self) -> dict[str, Any]:
        """The JSON part of ``latest``, which is the first part."""
        url = f"http://127.0.0.1:{self.server.port}/live/latest"
        with urllib.request.urlopen(url, timeout=5) as response:
            body = response.read()
            boundary = response.headers.get_boundary()
        first = body.split(f"--{boundary}".encode())[1]
        return json.loads(first.partition(b"\r\n\r\n")[2])


@contextmanager
def serving(
    tmp_path: Path,
    archive: Path | None = None,
    frames: Path | None = None,
    checks: FakeChecks | None = None,
    model: bool = True,
    **l1_settings: Any,
) -> Iterator[Service]:
    """The service on an archive of ``SENSORS``, saving frames in ``frames`` beside it. Without
    ``model`` no model loads."""
    archive = archive or write_archive(tmp_path / "a", SENSORS)
    frames = frames or tmp_path / "frames"
    source = FakeSource()
    scorer = PaintedScorer()
    if not model:
        l1_settings["model"] = tmp_path / "missing.onnx"
    settings = L1Settings(archive, **l1_settings)
    loop = L1Loop(settings, source, scorer if model else None, make_drift_check=checks)
    with running(loop):
        server = LiveServer(ServerSettings(port=0), loop, frames=frames)
        server.start()
        try:
            yield Service(server, loop, source, scorer, frames)
        finally:
            server.stop()


def assert_the_band(answer: Any) -> None:
    """The band's row: points every 2 mm to the frame's edge, occupied up to 40 mm."""
    points = answer["points"]
    assert [point["mm"] for point in points] == list(range(0, 112, 2))
    assert [point["occupied"] for point in points] == [mm <= 40 for mm in range(0, 112, 2)]
    assert [point["score"] for point in points] == [
        0.9 if point["occupied"] else 0.1 for point in points
    ]


def test_a_row_is_scored_on_the_newest_frame_and_that_frame_is_saved(tmp_path: Path) -> None:
    with serving(tmp_path) as service:
        frame = service.show(BAND)
        status, answer, headers = service.row()
        again = service.row()[1]

    assert status == 200
    assert headers["Content-Type"] == "application/json"
    assert headers["Cache-Control"] == "no-store"
    assert_the_band(answer)
    name = answer["frame"]
    assert FRAME_NAME.fullmatch(name)
    assert datetime.strptime(name, "%Y%m%dT%H%M%S.%fZ.jpg").replace(tzinfo=UTC) == frame.arrived_at
    assert again["frame"] == name
    assert [path.name for path in service.frames.iterdir()] == [name]
    assert (service.frames / name).read_bytes() == BAND


def test_a_row_is_scored_where_the_alignment_puts_its_points(tmp_path: Path) -> None:
    # The view is 100 pixels right of the archive's: the archive's (60, 120) is at (160, 120).
    archive = write_archive(
        tmp_path / "a",
        {"east.B": (60.0, 120.0), "east.A": (20.0, 120.0)},
        images=[{"filename": "first.png"}],
    )
    (archive / "first.png").write_bytes(picture())
    checks = FakeChecks(aligned(dx=100))
    with serving(tmp_path, archive, checks=checks, drift_every=0.01) as service:
        service.source.show(BAND)
        wait_for(lambda: getattr(service.loop.latest().drift, "fit", None) == checks.fit)
        service.show(BAND)
        status, answer, _ = service.row()
        asked = service.scorer.sensors[-1]

    assert status == 200
    assert_the_band(answer)
    assert [round(sensor.x, 6) for sensor in asked[:3]] == [160, 162, 164]


def test_a_row_changes_nothing_the_loop_serves(tmp_path: Path) -> None:
    with serving(tmp_path) as service:
        service.show(BAND)
        before = service.latest()
        with socket.create_connection(("127.0.0.1", service.server.port), timeout=5) as events:
            events.sendall(b"GET /live/events HTTP/1.1\r\nHost: test\r\n\r\n")
            connected = received(events, 0.3)
            status = service.row()[0]
            after_the_row = received(events, 0.3)
        after = service.latest()

    assert status == 200
    assert connected.count(b"data: ") == 2
    assert after_the_row == b""
    assert before["l1"]["east.B"]["state"] == "occupied"
    assert after["l1"] == before["l1"]
    assert after["changes"] == before["changes"]


def received(connection: socket.socket, seconds: float) -> bytes:
    """What comes in on ``connection`` in about ``seconds``."""
    connection.settimeout(seconds)
    data = b""
    try:
        while chunk := connection.recv(65536):
            data += chunk
    except TimeoutError:
        pass
    return data


@pytest.mark.parametrize(
    ("body", "rule", "reason"),
    [
        (b"not json", "body/json", None),
        (b"", "body/json", None),
        ([1], "body/json", None),
        ({**ASK, "step_mm": None}, "step/number", None),
        ({key: value for key, value in ASK.items() if key != "step_mm"}, "step/number", None),
        ({**ASK, "step_mm": "2"}, "step/number", None),
        ({**ASK, "step_mm": True}, "step/number", None),
        ({**ASK, "step_mm": 0.4}, "step/number", None),
        ({**ASK, "step_mm": 101}, "step/number", None),
        (b'{"step_mm": NaN, "length_mm": 150}', "step/number", None),
        ({**ASK, "length_mm": None}, "length/number", None),
        ({**ASK, "length_mm": -1}, "length/number", None),
        ({**ASK, "length_mm": 1001}, "length/number", None),
        ({**ASK, "length_mm": False}, "length/number", None),
        ({**ASK, "step_mm": 0.4, "length_mm": -1}, "step/number", None),
        ({**ASK, "length_mm": -1, "sensor": "east.C"}, "length/number", None),
        ({key: value for key, value in ASK.items() if key != "sensor"}, "sensor/unknown", None),
        ({**ASK, "sensor": 5}, "sensor/unknown", None),
        ({**ASK, "sensor": "east.C"}, "sensor/unknown", "east.C"),
        ({**ASK, "away_from": "east.C"}, "sensor/unknown", "east.C"),
        ({**ASK, "away_from": None}, "sensor/unknown", None),
        ({**ASK, "away_from": "east.B"}, "sensor/track", None),
    ],
)
def test_a_row_asked_for_wrongly_is_refused_naming_what_is_wrong(
    tmp_path: Path, body: Any, rule: str, reason: str | None
) -> None:
    with serving(tmp_path) as service:
        service.show(BAND)
        status, answer, _ = service.row(body)

    assert status == 422
    assert answer == {"error": rule} | ({} if reason is None else {"reason": reason})
    assert not service.frames.exists()


def test_with_no_archive_every_sensor_is_unknown(tmp_path: Path) -> None:
    with serving(tmp_path, tmp_path / "none.r49") as service:
        service.show(BAND)
        assert service.row()[:2] == (422, {"error": "sensor/unknown", "reason": "east.B"})


def test_a_row_off_the_track_is_refused(tmp_path: Path) -> None:
    sensors = {**SENSORS, "off": (100.0, 126.0)}  # The limit is 0.3 G, 4.9 pixels.
    archive = write_archive(tmp_path / "a", sensors)
    with serving(tmp_path, archive) as service:
        service.show(BAND)
        answer = service.row({**ASK, "away_from": "off"})[:2]

    assert answer == (422, {"error": "sensor/track"})


def unscored(service: Service) -> tuple[int, Any]:
    status, answer, _ = service.row()
    assert not service.frames.exists()
    return status, answer


def test_a_row_with_no_model_is_refused(tmp_path: Path) -> None:
    with serving(tmp_path, model=False) as service:
        service.show(BAND)
        assert unscored(service) == (409, {"error": "row/unscored", "reason": "no model"})


def test_a_row_with_no_frame_is_refused(tmp_path: Path) -> None:
    with serving(tmp_path) as service:
        assert unscored(service) == (409, {"error": "row/unscored", "reason": "no frames"})


def test_a_row_while_scoring_is_paused_is_refused(tmp_path: Path) -> None:
    with serving(tmp_path) as service:
        service.show(BAND)
        service.loop.pause(True)
        assert unscored(service) == (409, {"error": "row/unscored", "reason": "track power off"})


def test_a_row_on_a_frame_of_the_wrong_size_is_refused(tmp_path: Path) -> None:
    with serving(tmp_path) as service:
        service.show(jpeg(WIDTH // 2, HEIGHT // 2))
        assert unscored(service) == (409, {"error": "row/unscored", "reason": "wrong frame size"})


def test_a_row_past_the_drift_tolerance_is_refused(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", SENSORS, images=[{"filename": "first.png"}])
    (archive / "first.png").write_bytes(picture())
    checks = FakeChecks(aligned(error_px=10))  # The tolerance is 0.25 G, 4.1 pixels.
    with serving(tmp_path, archive, checks=checks, drift_every=0.01) as service:
        service.source.show(BAND)
        wait_for(lambda: service.loop.latest().l1["east.B"].reason == "drift")
        assert unscored(service) == (409, {"error": "row/unscored", "reason": "drift"})


def test_a_row_from_a_foreign_origin_or_of_no_known_length_is_refused(tmp_path: Path) -> None:
    head = "POST /live/row HTTP/1.1\r\nHost: test\r\nTransfer-Encoding: chunked\r\n\r\n"
    # Only the head: the answer closes the connection, as the end of such a body cannot be told.
    with serving(tmp_path) as service:
        service.show(BAND)
        named = {"Host": "layout.example:8000"}
        foreign = service.row(**named, Origin="http://elsewhere.example")[0]
        with socket.create_connection(("127.0.0.1", service.server.port), timeout=10) as connection:
            connection.sendall(head.encode())
            unsized = b""
            while chunk := connection.recv(65536):
                unsized += chunk
        refused = service.frames.exists()
        own = service.row(**named, Origin="http://layout.example:8000")[0]

    assert (foreign, refused, own) == (403, False, 200)
    assert unsized.startswith(b"HTTP/1.1 411 ")


def test_a_frame_that_cannot_be_saved_is_a_500_and_the_service_goes_on(tmp_path: Path) -> None:
    (tmp_path / "outside.txt").write_text("a file")
    with serving(tmp_path, frames=tmp_path / "outside.txt" / "frames") as service:
        service.show(BAND)
        status = service.row()[0]
        service.show(BAND)

    assert status == 500


def test_a_body_that_ends_early_is_not_logged_as_a_frame_that_could_not_be_saved(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with serving(tmp_path) as service:
        service.show(BAND)
        with socket.create_connection(("127.0.0.1", service.server.port), timeout=5) as client:
            client.sendall(b"POST /live/row HTTP/1.1\r\nHost: test\r\nContent-Length: 99\r\n\r\n{")
            client.shutdown(socket.SHUT_WR)
            answer = received(client, 5)

    assert answer == b""
    assert not [r for r in caplog.records if r.name == "occupancy_service.server"]


def test_a_row_whose_scoring_raises_is_a_500_and_no_frame_is_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object) -> None:
        raise RuntimeError("the classifier broke")

    with serving(tmp_path) as service:
        service.show(BAND)
        monkeypatch.setattr(service.scorer, "score", broken)
        status, answer, _ = service.row()

    assert (status, answer) == (500, None)
    assert not service.frames.exists()


def test_a_service_given_no_frames_folder_has_no_row(tmp_path: Path) -> None:
    source = FakeSource()
    archive = write_archive(tmp_path / "a", SENSORS)
    loop = L1Loop(L1Settings(archive), source, PaintedScorer())
    with running(loop):
        server = LiveServer(ServerSettings(port=0), loop)
        server.start()
        try:
            status = Service(server, loop, source, PaintedScorer(), tmp_path).row()[0]
        finally:
            server.stop()

    assert status == 404
