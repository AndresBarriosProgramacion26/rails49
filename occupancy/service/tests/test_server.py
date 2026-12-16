"""The server over real HTTP, on the real L1 loop with a fake capture source and scorer."""

import email.parser
import hashlib
import http.client
import io
import json
import socket
import struct
import sys
import threading
import time
import types
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fake_l1 import (
    HEIGHT,
    WIDTH,
    FakeChecks,
    FakeDetector,
    FakeScorer,
    FakeSource,
    aligned,
    detection,
    jpeg,
    picture,
    png,
    running,
    wait_for,
    write_archive,
)
from PIL import Image

from occupancy_service import l1 as l1_module
from occupancy_service.active_profile import LastMessage
from occupancy_service.capture import Frame, Mode
from occupancy_service.l1 import L1Loop, L1Settings
from occupancy_service.live_check import check
from occupancy_service.server import LiveServer, ServerSettings
from occupancy_service.setup import Processor

ONE_SENSOR = {"s1": (160.0, 120.0)}


@dataclass
class Live:
    """A running server, and what a test drives it through."""

    server: LiveServer
    loop: L1Loop
    source: FakeSource
    scorer: FakeScorer

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.server.port}/live"

    def get(self, path: str) -> http.client.HTTPResponse:
        """GET ``path`` as written, with nothing normalizing it on the way."""
        connection = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=10)
        connection.request("GET", path)
        return connection.getresponse()

    def put_camera_delay(self, body: Any, **headers: str) -> tuple[int, Any]:
        return self.put("/live/camera-delay", body, **headers)

    def put(self, path: str, body: Any, **headers: str) -> tuple[int, Any]:
        """PUT ``body`` as JSON, or as it is when it is bytes. The status and the JSON answer."""
        sent = body if isinstance(body, bytes) else json.dumps(body).encode()
        connection = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=10)
        try:
            connection.request("PUT", path, sent, headers)
            response = connection.getresponse()
            answer = response.read()
            return response.status, json.loads(answer) if answer else None
        finally:
            connection.close()

    def post(self, path: str, **headers: str) -> int:
        """POST ``path`` with no body. The status."""
        connection = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=10)
        try:
            connection.request("POST", path, b"", headers)
            response = connection.getresponse()
            response.read()
            return response.status
        finally:
            connection.close()

    def setup(self) -> Any:
        response = self.get("/live/setup")
        assert response.status == 200
        assert response.headers["Cache-Control"] == "no-store"
        return json.loads(response.read())


@dataclass
class Part:
    name: str
    filename: str | None
    content_type: str
    body: bytes


@dataclass
class Latest:
    """One answer from ``latest``, split as a browser's ``response.formData()`` does."""

    headers: http.client.HTTPMessage
    fields: dict[str, Any]
    parts: dict[str, Part]


@contextmanager
def live(
    archive: Path,
    scores: dict[str, float] | None = None,
    last_messages: Callable[[], Mapping[str, Mapping[str, LastMessage]]] | None = None,
    l1_settings: Mapping[str, Any] | None = None,
    detector: FakeDetector | None = None,
    railroad: Callable[[], str | None] | None = None,
    pattern: str | None = None,
    checks: FakeChecks | None = None,
    processor: Processor | None = None,
    setup: Path | None = None,
    pinned_model: bool = False,
    **settings: Any,
) -> Iterator[Live]:
    """With ``pinned_model`` the classifier loads the pinned model on onnxruntime, and the fake
    scorer is not used. ``latest?after`` waits 0.1 s unless ``after_wait`` says otherwise."""
    source = FakeSource()
    scorer = FakeScorer(scores if scores is not None else {"s1": 0.9})
    settings.setdefault("after_wait", 0.1)
    server_settings = ServerSettings(address="127.0.0.1", port=0, **settings)
    engine: dict[str, Any] = {"engine": "onnxruntime"} if pinned_model else {}
    l1 = L1Settings(archive, **(l1_settings or {}), **engine)
    loop = L1Loop(
        l1, source, None if pinned_model else scorer, make_drift_check=checks, detector=detector
    )
    with running(loop):
        server = LiveServer(
            server_settings, loop, last_messages, railroad, pattern, None, processor, setup
        )
        server.start()
        try:
            yield Live(server, loop, source, scorer)
        finally:
            server.stop()


def read_latest(service: Live, query: str = "") -> Latest:
    response = service.get(f"/live/latest{query}")
    assert response.status == 200
    content_type = response.headers.get_content_type()
    assert content_type == "multipart/form-data"
    boundary = response.headers.get_boundary()
    assert boundary is not None
    parts: dict[str, Part] = {}
    body = response.read()
    assert body.endswith(f"--{boundary}--\r\n".encode())
    for segment in (b"\r\n" + body).split(f"\r\n--{boundary}".encode())[1:-1]:
        head, _, payload = segment.lstrip(b"\r\n").partition(b"\r\n\r\n")
        message = email.parser.BytesHeaderParser().parsebytes(head)
        name = message.get_param("name", header="content-disposition")
        filename = message.get_param("filename", header="content-disposition")
        assert isinstance(name, str)
        assert filename is None or isinstance(filename, str)
        parts[name] = Part(name, filename, message.get_content_type(), payload)
    return Latest(response.headers, json.loads(parts["json"].body), parts)


def wait_until_served(service: Live, frame: Frame) -> None:
    wait_for(lambda: service.loop.latest().frame == frame)


class EventStream:
    """A reader of ``events`` that never blocks a test for long."""

    def __init__(self, service: Live) -> None:
        self.socket = socket.create_connection(("127.0.0.1", service.server.port), timeout=5)
        self.socket.sendall(b"GET /live/events HTTP/1.1\r\nHost: test\r\n\r\n")
        self.buffer = b""
        while b"\r\n\r\n" not in self.buffer:
            self._read()
        head, _, self.buffer = self.buffer.partition(b"\r\n\r\n")
        self.head = head.decode()

    def _read(self) -> None:
        data = self.socket.recv(65536)
        assert data, "the stream ended"
        self.buffer += data

    def next_block(self) -> bytes:
        """The next run of lines up to a blank line."""
        while b"\n\n" not in self.buffer:
            self._read()
        block, _, self.buffer = self.buffer.partition(b"\n\n")
        return block

    def next_event(self) -> dict[str, Any]:
        """The next event, passing over comment lines."""
        while True:
            block = self.next_block()
            if block.startswith(b"data: "):
                return json.loads(block.removeprefix(b"data: "))

    def is_silent_for(self, seconds: float) -> bool:
        """Whether no event, or anything else, comes in that time."""
        self.socket.settimeout(seconds)
        try:
            self._read()
        except TimeoutError:
            return True
        finally:
            self.socket.settimeout(5)
        return False

    def close(self) -> None:
        self.socket.close()


@contextmanager
def event_stream(service: Live) -> Iterator[EventStream]:
    stream = EventStream(service)
    try:
        yield stream
    finally:
        stream.close()


def folder_archive(path: Path, sensors: dict[str, tuple[float, float]] = ONE_SENSOR) -> Path:
    """An archive in a folder, with a photograph, a nested file and files a folder ignores."""
    folder = write_archive(path / "folder", sensors)
    (folder / "photo.jpg").write_bytes(b"photo bytes")
    (folder / "nested").mkdir()
    (folder / "nested" / "photo 2.jpg").write_bytes(b"nested bytes")
    (folder / ".git").mkdir()
    (folder / ".git" / "config").write_text("secret")
    (path / "outside.txt").write_text("outside the archive")
    return folder


@pytest.fixture
def served_archive(tmp_path: Path) -> Path:
    return folder_archive(tmp_path)


def test_serves_each_file_of_the_archive(served_archive: Path) -> None:
    with live(served_archive) as service:
        photo = service.get("/live/archive/photo.jpg")
        assert (photo.status, photo.read()) == (200, b"photo bytes")
        assert photo.headers["Content-Type"] == "image/jpeg"
        nested = service.get("/live/archive/nested/photo%202.jpg")
        assert (nested.status, nested.read()) == (200, b"nested bytes")


def test_the_manifest_is_json_and_not_stored(served_archive: Path) -> None:
    with live(served_archive) as service:
        manifest = service.get("/live/archive/manifest.json")
        assert manifest.status == 200
        assert b'"archive-1"' in manifest.read()
        assert manifest.headers["Content-Type"] == "application/json"
        assert manifest.headers["Cache-Control"] == "no-store"


def test_the_list_holds_each_file_with_its_size_and_sha256_in_order_of_path(
    served_archive: Path,
) -> None:
    (served_archive / "nested" / ".a1b2.tmp").write_bytes(b"still being written")
    with live(served_archive) as service:
        response = service.get("/live/archive/")
        assert response.status == 200
        assert response.headers.get_content_type() == "application/json"
        assert response.headers["Cache-Control"] == "no-store"
        files = json.loads(response.read())["files"]

    def listed(name: str) -> dict[str, Any]:
        body = (served_archive / name).read_bytes()
        return {"path": name, "size": len(body), "sha256": hashlib.sha256(body).hexdigest()}

    names = ["manifest.json", "nested/photo 2.jpg", "photo.jpg", "sensors.json"]
    assert files == [listed(name) for name in names]
    assert files[2] == {
        "path": "photo.jpg",
        "size": 11,
        "sha256": "2a6927613ddc903379f3e02145f22074ccf048c7753cfa1ed8ee26c746682997",
    }


@pytest.mark.parametrize(
    "path",
    [
        "/live/archive/not-there.jpg",
        "/live/archive/nested",
        "/live/archive/../x",
        "/live/archive/../outside.txt",
        "/live/archive/%2e%2e/outside.txt",
        "/live/archive/%2E%2E%2Foutside.txt",
        "/live/archive/nested/../photo.jpg",
        "/live/archive//etc/passwd",
        "/live/archive/.git/config",
        "/live/archive/%2egit/config",
        "/live/archive/nested/.hidden",
        "/live/archive/photo.jpg%00",
        "/live/nothing",
        "/archive/photo.jpg",
        "/latest",
    ],
)
def test_anything_else_is_a_404(served_archive: Path, path: str) -> None:
    with live(served_archive) as service:
        response = service.get(path)
        assert response.status == 404, response.read()


def test_a_client_that_resets_an_idle_connection_prints_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def requests() -> set[threading.Thread]:
        return {t for t in threading.enumerate() if "process_request_thread" in t.name}

    before = requests()
    with live(folder_archive(tmp_path)) as service:
        client = socket.create_connection(("127.0.0.1", service.server.port), timeout=10)
        client.sendall(b"GET /live/archive/manifest.json HTTP/1.1\r\nHost: x\r\n\r\n")
        assert client.recv(12) == b"HTTP/1.1 200"
        client.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        client.close()  # A reset, not a close.
        wait_for(lambda: True if not requests() - before else None)
    assert capsys.readouterr().err == ""


def test_no_access_control_headers_and_an_origin_changes_nothing(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path)) as service:
        connection = http.client.HTTPConnection("127.0.0.1", service.server.port, timeout=10)
        connection.request(
            "GET", "/live/archive/photo.jpg", headers={"Origin": "http://elsewhere.example"}
        )
        response = connection.getresponse()
        assert response.status == 200
        assert not [key for key in response.headers if key.lower().startswith("access-control-")]


def test_latest_is_the_newest_scored_frame_with_its_l1(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path), {"s1": 0.9}) as service:
        frame = service.source.show()
        wait_until_served(service, frame)
        answer = read_latest(service)

    fields = answer.fields
    assert fields["version"] == 1
    assert isinstance(fields["frame_id"], str) and fields["frame_id"]
    assert fields["captured_at"] == frame.arrived_at.isoformat()
    assert fields["l1"] == {"s1": {"state": "occupied", "confidence": 0.9}}
    assert answer.parts["frame"].body == frame.jpeg
    assert answer.parts["frame"].filename == "frame.jpg"
    assert answer.parts["frame"].content_type == "image/jpeg"
    assert answer.parts["json"].filename is None
    assert answer.headers["Cache-Control"] == "no-store"
    assert not [key for key in answer.headers if key.lower().startswith("access-control-")]


def test_latest_serves_the_scored_frame_and_not_a_newer_captured_one(tmp_path: Path) -> None:
    gate = threading.Event()
    with live(folder_archive(tmp_path), {"s1": 0.9}) as service:
        scored = service.source.show()
        wait_until_served(service, scored)
        service.scorer.gate = gate
        service.source.show()
        service.scorer.started.acquire()
        service.scorer.started.acquire()  # The second frame is now being scored.
        answer = read_latest(service)
        gate.set()

    assert answer.parts["frame"].body == scored.jpeg
    assert answer.fields["frame_id"].endswith(f"-{scored.id}")


def test_latest_carries_the_optional_fields(tmp_path: Path) -> None:
    sensors = {"s1": (160.0, 120.0), "s2": (170.0, 120.0)}
    with live(folder_archive(tmp_path, sensors), {"s1": 0.9, "s2": 0.1}) as service:
        frame = service.source.show()
        wait_until_served(service, frame)
        fields = read_latest(service).fields

    assert fields["l1"] == {
        "s1": {"state": "occupied", "confidence": 0.9},
        "s2": {"state": "clear"},
    }
    assert fields["scores"] == {"s1": 0.9, "s2": 0.1}
    assert fields["threshold"] == 0.5
    assert fields["changes"] == {"s1": 1, "s2": 1}
    assert fields["timings"]["cut_ms"] == 1.0
    assert fields["timings"]["classify_ms"] == 2.0
    assert fields["timings"]["capture_ms"] >= 0
    assert fields["timings"]["decode_ms"] >= 0
    assert fields["timings"]["rate_fps"] >= 0
    assert fields["camera"] == {
        "state": "ok",
        "rate_fps": 0.0,
        "frame_age_ms": 0.0,
        "mode_got": {"width": WIDTH, "height": HEIGHT},
    }
    assert "patches" not in fields


def test_latest_gives_the_sensors_scored_and_the_service_delay_and_spread(
    tmp_path: Path,
) -> None:
    # s3 lies outside the 320 × 240 frame.
    sensors = {"s1": (160.0, 120.0), "s2": (170.0, 120.0), "s3": (400.0, 120.0)}
    with live(folder_archive(tmp_path, sensors), {"s1": 0.9, "s2": 0.1}) as service:
        wait_until_served(service, service.source.show(age_ms=1000))
        wait_until_served(service, service.source.show())
        timings = read_latest(service).fields["timings"]
        assert check(service.base) == []

    assert timings["sensors"] == 2
    # One frame took 1000 ms more than the other: a mean of 500 ms and over it, and a spread of
    # 900 ms, the 95th percentile of two times less their 5th.
    assert 500 <= timings["service_delay_ms"] < 550
    assert 850 < timings["service_spread_ms"] < 950


def test_latest_gives_the_stage_times_as_means_over_the_window(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path)) as service:
        wait_until_served(service, service.source.show(age_ms=1000))
        service.scorer.cut_ms, service.scorer.classify_ms = 3.0, 6.0
        wait_until_served(service, service.source.show())
        timings = read_latest(service).fields["timings"]

    assert timings["cut_ms"] == 2.0
    assert timings["classify_ms"] == 4.0
    assert 500 <= timings["capture_ms"] < 550
    assert timings["decode_ms"] > 0


def test_one_frame_has_no_spread_and_none_has_no_service_figures(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path)) as service:
        before = read_latest(service).fields["timings"]
        wait_until_served(service, service.source.show())
        one = read_latest(service).fields["timings"]

    assert not {"sensors", "service_delay_ms", "service_spread_ms"} & before.keys()
    assert one["sensors"] == 1
    assert one["service_delay_ms"] >= 0
    assert one["service_spread_ms"] == 0


def test_a_result_with_nothing_scored_is_in_no_service_figure(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path)) as service:
        wrong_size = service.source.show(jpeg(WIDTH // 2, HEIGHT), age_ms=1000)
        wait_until_served(service, wrong_size)
        only_unscored = read_latest(service).fields["timings"]
        wait_until_served(service, service.source.show())
        timings = read_latest(service).fields["timings"]
        assert check(service.base) == []

    assert not {"sensors", "service_delay_ms", "service_spread_ms"} & only_unscored.keys()
    assert only_unscored["capture_ms"] >= 1000
    assert timings["sensors"] == 1
    assert timings["service_delay_ms"] < 500
    assert timings["service_spread_ms"] == 0
    # The stage times count every result: one frame was taken 1000 ms after it arrived.
    assert 500 <= timings["capture_ms"] < 550


def test_times_holds_the_service_time_of_each_frame_scored_in_the_window(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path)) as service:
        slow = service.source.show(age_ms=1000)
        wait_until_served(service, slow)
        wrong_size = service.source.show(jpeg(WIDTH // 2, HEIGHT))
        wait_until_served(service, wrong_size)
        fast = service.source.show()
        wait_until_served(service, fast)
        unasked = read_latest(service).fields
        asked = read_latest(service, "?times=1").fields
        assert check(service.base) == []

    assert "times" not in unasked
    run = service.server.run_id
    assert asked["frame_id"] == f"{run}-{fast.id}"
    assert list(asked["times"]) == [f"{run}-{slow.id}", f"{run}-{fast.id}"]
    assert 1000 <= asked["times"][f"{run}-{slow.id}"] < 1100
    assert asked["times"][f"{run}-{fast.id}"] < 100


def test_a_frame_scored_longer_ago_than_the_window_no_longer_counts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert l1_module._RATE_WINDOW == 2.0  # LIVE.md's window.
    monkeypatch.setattr(l1_module, "_RATE_WINDOW", 0.3)
    with live(folder_archive(tmp_path)) as service:
        wait_until_served(service, service.source.show(age_ms=1000))
        time.sleep(0.4)
        aged_out = read_latest(service).fields["timings"]
        service.scorer.cut_ms = 3.0
        wait_until_served(service, service.source.show())
        timings = read_latest(service).fields["timings"]

    assert not {"capture_ms", "sensors", "service_delay_ms"} & aged_out.keys()
    assert timings["cut_ms"] == 3.0
    assert timings["capture_ms"] < 500
    assert timings["service_delay_ms"] < 500
    assert timings["service_spread_ms"] == 0


def test_latest_names_l0s_own_frame_when_the_detector_is_slower(tmp_path: Path) -> None:
    detector = FakeDetector([detection(160, 120, length=48, angle=0.25, confidence=0.7)])
    settings = {"detect_every": 60, "combine_l0": True}
    with live(folder_archive(tmp_path), {"s1": 0.1}, None, settings, detector) as service:
        first = service.source.show()
        wait_for(lambda: "l0" in read_latest(service).fields)
        later = service.source.show()
        wait_until_served(service, later)
        fields = read_latest(service).fields
        assert check(service.base) == []

    assert fields["frame_id"].endswith(f"-{later.id}")
    assert fields["l0"] == {
        "frame_id": fields["frame_id"].removesuffix(f"-{later.id}") + f"-{first.id}",
        "captured_at": first.arrived_at.isoformat(),
        "detections": [
            {
                "centre": {"x": 160, "y": 120},
                "length": 48,
                "width": 30,
                "angle": 0.25,
                "class": "passenger",
                "confidence": 0.7,
            }
        ],
    }
    assert fields["l1"] == {"s1": {"state": "occupied", "confidence": 0.7}}
    assert fields["detector"]["state"] == "ok"
    assert fields["timings"]["detect_ms"] >= 0
    assert fields["timings"]["l0_rate_fps"] == 0
    assert fields["timings"]["l0_age_ms"] >= 0


def test_latest_has_an_empty_l0_when_the_detector_finds_nothing(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path), {"s1": 0.1}, detector=FakeDetector()) as service:
        service.source.show()
        # L0 and the classifier's result come from threads of their own, so wait for both.
        fields = wait_for(
            lambda: (f := read_latest(service).fields).get("l0")
            and f["l1"] == {"s1": {"state": "clear"}}
            and f
        )

    assert fields["l0"]["detections"] == []


def test_latest_drops_a_car_detected_in_an_exclusion_zone(tmp_path: Path) -> None:
    corners = [(200, 80), (300, 80), (300, 160), (200, 160)]
    zone = {"points": [{"x": x, "y": y} for x, y in corners]}
    archive = write_archive(
        tmp_path / "a", {"s1": (60, 120), "s2": (240, 120)}, exclusion_zones=[zone]
    )
    detector = FakeDetector([detection(60, 120, confidence=0.7), detection(240, 120)])
    settings = {"combine_l0": True}
    with live(archive, {"s1": 0.1, "s2": 0.1}, None, settings, detector) as service:
        service.source.show()
        fields = wait_for(
            lambda: (f := read_latest(service).fields).get("l0") and f.get("scores") and f
        )
        assert check(service.base) == []

    assert [d["centre"] for d in fields["l0"]["detections"]] == [{"x": 60, "y": 120}]
    assert fields["l1"] == {
        "s1": {"state": "occupied", "confidence": 0.7},
        "s2": {"state": "clear"},
    }
    assert fields["scores"] == {"s1": 0.1, "s2": 0.1}


def test_latest_keeps_an_l0_past_the_limit_and_does_not_combine_it(tmp_path: Path) -> None:
    detector = FakeDetector([detection(160, 120)])
    settings = {"detect_every": 60, "combine_l0": True, "l0_limit": 0.3}
    with live(folder_archive(tmp_path), {"s1": 0.1}, None, settings, detector) as service:
        service.source.show()
        wait_for(lambda: "l0" in read_latest(service).fields)

        def stale() -> dict[str, Any] | None:
            wait_until_served(service, service.source.show())
            fields = read_latest(service).fields
            return fields if fields["l1"] == {"s1": {"state": "clear"}} else None

        fields = wait_for(stale)
        assert check(service.base) == []

    assert len(fields["l0"]["detections"]) == 1
    assert fields["timings"]["l0_age_ms"] > 300


def test_latest_has_l0_and_the_classifiers_l1_with_combine_l0_off(tmp_path: Path) -> None:
    detector = FakeDetector([detection(160, 120)])
    with live(folder_archive(tmp_path), {"s1": 0.1}, detector=detector) as service:
        service.source.show()
        # L0 and the classifier's result come from threads of their own, so wait for both.
        fields = wait_for(
            lambda: (f := read_latest(service).fields).get("l0")
            and f["l1"] != {"s1": {"state": "unknown", "reason": "no frames"}}
            and f
        )
        assert check(service.base) == []

    assert len(fields["l0"]["detections"]) == 1
    assert fields["l1"] == {"s1": {"state": "clear"}}


def test_latest_has_no_detector_and_no_l0_with_no_model_path(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path)) as service:
        wait_until_served(service, service.source.show())
        fields = read_latest(service).fields

    assert "detector" not in fields
    assert "l0" not in fields
    assert not {"detect_ms", "l0_rate_fps", "l0_age_ms"} & fields["timings"].keys()


def test_latest_names_the_cpu_for_a_detector_on_onnxruntime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "openvino", None)  # import openvino raises ImportError.
    with live(folder_archive(tmp_path), {"s1": 0.1}, detector=FakeDetector()) as service:
        wait_until_served(service, service.source.show())
        fields = read_latest(service).fields
        assert check(service.base) == []

    assert fields["detector"] == {
        "state": "ok",
        "engine": "onnxruntime",
        "device": "CPU",
        "dpt": 16.0,
        "every_s": 10,
        "paused": False,
    }


def test_latest_names_the_detectors_model_by_its_file_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = types.ModuleType("detector")
    monkeypatch.setattr(package, "Detector", lambda *_: FakeDetector(), raising=False)
    monkeypatch.setitem(sys.modules, "detector", package)
    settings = {
        "detector_model": tmp_path / "models" / "detector-0.3.onnx",
        "detector_engine": "openvino",
    }
    with live(folder_archive(tmp_path), {"s1": 0.1}, None, settings) as service:
        wait_until_served(service, service.source.show())
        fields = read_latest(service).fields
        assert check(service.base) == []

    assert fields["detector"] == {
        "state": "ok",
        "engine": "openvino",
        "device": "CPU",
        "model": "detector-0.3.onnx",
        "dpt": 16.0,
        "every_s": 10,
        "paused": False,
    }


def test_latest_says_the_detector_failed_with_the_package_not_installed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "detector", None)
    settings = {"detector_model": tmp_path / "model.onnx"}
    with live(folder_archive(tmp_path), {"s1": 0.9}, None, settings) as service:
        wait_until_served(service, service.source.show())
        fields = read_latest(service).fields
        assert check(service.base) == []

    assert fields["detector"] == {"state": "failed", "reason": "rails49-detector is not installed"}
    assert "l0" not in fields
    assert fields["l1"] == {"s1": {"state": "occupied", "confidence": 0.9}}


def test_a_put_detect_every_answers_204_and_the_next_run_waits_the_new_interval(
    tmp_path: Path,
) -> None:
    started_at: list[float] = []

    class Timed(FakeDetector):
        def detect(self, frame: np.ndarray, dpt: float) -> list[Any]:
            started_at.append(time.monotonic())
            return list(super().detect(frame, dpt))

    detector = Timed()
    named = {"Host": "layout.example:8000"}
    with live(folder_archive(tmp_path), None, None, {"detect_every": 60}, detector) as service:
        wait_until_served(service, service.source.show())
        assert detector.started.acquire(timeout=5)
        before = read_latest(service).fields
        # The next run takes it when the wait ends. It is scored before the PUT starts a period.
        wait_until_served(service, service.source.show())
        answer = service.put(
            "/live/detect-every", {"seconds": 0.1}, **named, Origin="http://layout.example:8000"
        )
        after = read_latest(service).fields
        assert detector.started.acquire(timeout=5)  # The wait in progress is now 0.1 s.
        service.source.show()
        assert detector.started.acquire(timeout=5)
        assert check(service.base) == []

    assert before["detector"]["every_s"] == 60
    assert "delays" in before
    assert answer == (204, None)
    assert after["detector"]["every_s"] == 0.1
    assert "delays" not in after
    assert started_at[2] - started_at[1] >= 0.1


def sent_unsized(service: Live, path: str, **headers: str) -> bytes:
    """The answer to the head of a PUT whose body has no known length."""
    head = f"PUT {path} HTTP/1.1\r\nHost: layout.example:8000\r\nTransfer-Encoding: chunked\r\n"
    head += "".join(f"{name}: {value}\r\n" for name, value in headers.items()) + "\r\n"
    # Only the head: the answer closes the connection, as the end of such a body cannot be told.
    with socket.create_connection(("127.0.0.1", service.server.port), timeout=10) as connection:
        connection.sendall(head.encode())
        answer = b""
        while chunk := connection.recv(65536):
            answer += chunk
    return answer


def test_a_put_detect_every_refuses_a_foreign_origin_then_a_body_of_no_known_length(
    tmp_path: Path,
) -> None:
    named = {"Host": "layout.example:8000"}
    with live(folder_archive(tmp_path)) as service:
        foreign = sent_unsized(service, "/live/detect-every", Origin="http://elsewhere.example")
        foreign_json = service.put(
            "/live/detect-every", b"not json", **named, Origin="http://elsewhere.example"
        )
        unsized = sent_unsized(service, "/live/detect-every")

    assert foreign.startswith(b"HTTP/1.1 403 ")
    assert foreign_json[0] == 403
    assert unsized.startswith(b"HTTP/1.1 411 ")


@pytest.mark.parametrize(
    ("body", "answer"),
    [
        (b"not json", (422, {"error": "body/json"})),
        (b"\xff", (422, {"error": "body/json"})),
        ([5], (422, {"error": "body/json"})),
        ({}, (422, {"error": "seconds/number"})),
        ({"seconds": 0}, (422, {"error": "seconds/number"})),
        ({"seconds": -1}, (422, {"error": "seconds/number"})),
        ({"seconds": "5"}, (422, {"error": "seconds/number"})),
        ({"seconds": True}, (422, {"error": "seconds/number"})),
        ({"seconds": None}, (422, {"error": "seconds/number"})),
        (b'{"seconds": NaN}', (422, {"error": "seconds/number"})),
        (b'{"seconds": 1e999}', (422, {"error": "seconds/number"})),
        ({"seconds": 5}, (409, {"error": "detector/none"})),
    ],
)
def test_a_put_detect_every_with_no_detector_refuses_a_bad_body_before_the_missing_detector(
    tmp_path: Path, body: Any, answer: tuple[int, Any]
) -> None:
    with live(folder_archive(tmp_path)) as service:
        assert service.put("/live/detect-every", body) == answer


def test_a_put_detect_every_with_a_detector_that_failed_to_load_is_a_409(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "detector", None)
    settings = {"detector_model": tmp_path / "model.onnx"}
    with live(folder_archive(tmp_path), None, None, settings) as service:
        wait_until_served(service, service.source.show())
        answer = service.put("/live/detect-every", {"seconds": 5})
        fields = read_latest(service).fields

    assert answer == (409, {"error": "detector/none"})
    assert "every_s" not in fields["detector"]
    assert "delays" in fields


def test_a_put_detect_paused_pauses_and_resumes_the_detector(tmp_path: Path) -> None:
    detector = FakeDetector([detection(160, 120)])
    named = {"Host": "layout.example:8000", "Origin": "http://layout.example:8000"}
    settings = {"detect_every": 60, "combine_l0": True}
    with live(folder_archive(tmp_path), {"s1": 0.1}, None, settings, detector) as service:
        service.source.show()

        def combined() -> dict[str, Any] | None:
            fields = read_latest(service).fields
            occupied = fields["l1"]["s1"]["state"] == "occupied"
            return fields if occupied and "delays" in fields else None

        before = wait_for(combined)
        paused = service.put("/live/detect-paused", {"paused": True}, **named)
        while_paused = read_latest(service).fields
        assert check(service.base) == []
        resumed = service.put("/live/detect-paused", {"paused": False}, **named)
        right_after = read_latest(service).fields
        service.source.show()
        wait_for(lambda: "detect_ms" in read_latest(service).fields["timings"])
        after = read_latest(service).fields

    timings = {"detect_ms", "l0_rate_fps", "l0_age_ms"}
    assert before["detector"]["paused"] is False
    assert before["l1"]["s1"]["state"] == "occupied"
    assert paused == (204, None) and resumed == (204, None)
    assert while_paused["detector"]["paused"] is True
    assert "l0" not in while_paused
    assert while_paused["l1"]["s1"] == {"state": "clear"}
    assert not timings & while_paused["timings"].keys()
    assert "delays" not in while_paused
    assert right_after["detector"]["paused"] is False
    assert "delays" not in right_after
    assert timings <= after["timings"].keys()
    assert "l0" in after


def test_a_put_detect_paused_refuses_a_foreign_origin_then_a_body_of_no_known_length(
    tmp_path: Path,
) -> None:
    named = {"Host": "layout.example:8000"}
    with live(folder_archive(tmp_path)) as service:
        foreign = sent_unsized(service, "/live/detect-paused", Origin="http://elsewhere.example")
        foreign_json = service.put(
            "/live/detect-paused", b"not json", **named, Origin="http://elsewhere.example"
        )
        unsized = sent_unsized(service, "/live/detect-paused")

    assert foreign.startswith(b"HTTP/1.1 403 ")
    assert foreign_json[0] == 403
    assert unsized.startswith(b"HTTP/1.1 411 ")


@pytest.mark.parametrize(
    ("body", "answer"),
    [
        (b"not json", (422, {"error": "body/json"})),
        ([True], (422, {"error": "body/json"})),
        ({}, (422, {"error": "paused/boolean"})),
        ({"paused": 1}, (422, {"error": "paused/boolean"})),
        ({"paused": "true"}, (422, {"error": "paused/boolean"})),
        ({"paused": None}, (422, {"error": "paused/boolean"})),
        ({"paused": True}, (409, {"error": "detector/none"})),
    ],
)
def test_a_put_detect_paused_with_no_detector_refuses_a_bad_body_before_the_missing_detector(
    tmp_path: Path, body: Any, answer: tuple[int, Any]
) -> None:
    with live(folder_archive(tmp_path)) as service:
        assert service.put("/live/detect-paused", body) == answer


def test_a_put_detect_paused_with_a_detector_that_failed_to_load_is_a_409(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "detector", None)
    settings = {"detector_model": tmp_path / "model.onnx"}
    with live(folder_archive(tmp_path), None, None, settings) as service:
        wait_until_served(service, service.source.show())
        answer = service.put("/live/detect-paused", {"paused": True})
        fields = read_latest(service).fields

    assert answer == (409, {"error": "detector/none"})
    assert "paused" not in fields["detector"]


def test_latest_says_why_drift_is_unmeasured_with_a_frame_and_with_none(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path)) as service:
        assert read_latest(service).fields["drift"] == {"unmeasured": "no reference image"}
        wait_until_served(service, service.source.show())
        fields = read_latest(service).fields
        assert check(service.base) == []

    assert fields["drift"] == {"unmeasured": "no reference image"}
    assert fields["l1"] == {"s1": {"state": "occupied", "confidence": 0.9}}


def test_latest_carries_the_alignment_and_every_sensor_refuses_a_failed_fit(
    tmp_path: Path,
) -> None:
    archive = folder_archive(tmp_path)
    (archive / "first.png").write_bytes(picture())
    write_archive(archive, ONE_SENSOR)
    # The test picture holds 8 blocks, fewer than the check needs by default.
    settings = {"drift_every": 0.01, "drift_min_blocks": 4}
    tolerance: Any = pytest.approx(4.1235, abs=1e-3)  # 0.25 G at DPT 16.494.
    with live(archive, l1_settings=settings) as service:

        def fields_where(holds: Callable[[dict[str, Any]], bool]) -> dict[str, Any] | None:
            fields = read_latest(service).fields
            return fields if holds(fields) else None

        # The drift check and L1 run on threads of their own, so wait for both.
        service.source.show(picture(dx=20, format="JPEG"))
        moved = wait_for(
            lambda: fields_where(
                lambda f: f["drift"].get("px", 0) > 10
                and f["l1"] == {"s1": {"state": "occupied", "confidence": 0.9}}
            )
        )
        drift = moved["drift"]
        assert set(drift) == {"px", "alignment", "error_px", "tolerance_px", "past"}
        assert drift["px"] == pytest.approx(20, abs=0.5)
        assert len(drift["alignment"]) == 9
        assert drift["alignment"][2] == pytest.approx(-20, abs=0.5)
        assert drift["alignment"][8] == 1
        assert drift["error_px"] < drift["tolerance_px"] == tolerance
        assert drift["past"] is False
        assert check(service.base) == []

        service.source.show(jpeg())
        failed = wait_for(
            lambda: fields_where(lambda f: "failed" in f["drift"] and f["scores"] == {"s1": 0.9})
        )
        assert failed["drift"] == {
            "failed": "too few usable blocks",
            "tolerance_px": tolerance,
            "past": True,
        }
        assert failed["l1"] == {"s1": {"state": "unknown", "reason": "drift"}}
        assert check(service.base) == []


def test_latest_has_no_drift_with_the_check_turned_off(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path), l1_settings={"drift_tolerance_g": None}) as service:
        wait_until_served(service, service.source.show())
        assert "drift" not in read_latest(service).fields
        assert check(service.base) == []


def test_with_the_camera_lost_only_the_json_part_and_with_frames_again_a_full_answer(
    tmp_path: Path,
) -> None:
    with live(folder_archive(tmp_path)) as service:
        wait_until_served(service, service.source.show())
        service.source.state = "lost"
        lost = read_latest(service, "?patches=1")
        service.source.state = "ok"
        frame = service.source.show()
        wait_until_served(service, frame)
        back = read_latest(service)

    assert lost.parts.keys() == {"json"}
    assert lost.fields["frame_id"] is None
    assert lost.fields["captured_at"] is None
    assert lost.fields["l1"] == {"s1": {"state": "unknown", "reason": "no frames"}}
    assert lost.fields["camera"]["state"] == "lost"
    assert lost.fields["scores"] == {}
    assert lost.fields["patches"] == {}
    # The window's figures outlast the frame.
    assert lost.fields["timings"].keys() == {
        "rate_fps",
        "capture_ms",
        "decode_ms",
        "cut_ms",
        "classify_ms",
        "sensors",
        "service_delay_ms",
        "service_spread_ms",
    }
    assert back.parts["frame"].body == frame.jpeg
    assert back.fields["camera"]["state"] == "ok"
    assert back.fields["l1"]["s1"]["state"] == "occupied"


def test_a_camera_that_never_gave_a_frame_has_no_frame_age(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path)) as service:
        service.source.state = "lost"
        fields = read_latest(service).fields

    assert fields["camera"] == {"state": "lost", "rate_fps": 0.0}


def test_latest_names_a_usb_camera_the_mode_asked_and_got_and_the_processor(
    tmp_path: Path,
) -> None:
    processor = Processor("Intel(R) Core(TM) i7-8700B CPU @ 3.20GHz", "Intel(R) UHD Graphics 630")
    with live(folder_archive(tmp_path), processor=processor) as service:
        service.source.model = "HD Pro Webcam C920"
        service.source.usb_id = "046d:082d"
        service.source.mode_asked = Mode(WIDTH, HEIGHT, 30)
        wait_until_served(service, service.source.show())
        fields = read_latest(service).fields
        assert check(service.base) == []

    assert fields["camera"] == {
        "state": "ok",
        "rate_fps": 0.0,
        "frame_age_ms": 0.0,
        "model": "HD Pro Webcam C920",
        "usb_id": "046d:082d",
        "mode_asked": {"width": WIDTH, "height": HEIGHT, "rate_fps": 30},
        "mode_got": {"width": WIDTH, "height": HEIGHT},
    }
    assert fields["processor"] == {
        "cpu": "Intel(R) Core(TM) i7-8700B CPU @ 3.20GHz",
        "gpu": "Intel(R) UHD Graphics 630",
    }


def test_a_stream_has_no_model_usb_id_or_mode_asked_and_has_mode_got_once_a_frame_arrives(
    tmp_path: Path,
) -> None:
    with live(folder_archive(tmp_path)) as service:
        before = read_latest(service).fields
        wait_until_served(service, service.source.show(jpeg(WIDTH // 2, HEIGHT)))
        after = read_latest(service).fields

    assert before["camera"].keys() == {"state", "rate_fps"}
    assert after["camera"].keys() == {"state", "rate_fps", "frame_age_ms", "mode_got"}
    assert after["camera"]["mode_got"] == {"width": WIDTH // 2, "height": HEIGHT}


def test_a_machine_with_no_gpu_has_a_processor_with_no_gpu(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path), processor=Processor("Cortex-A72")) as service:
        fields = read_latest(service).fields

    assert fields["processor"] == {"cpu": "Cortex-A72"}


def test_without_a_processor_latest_names_none(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path)) as service:
        assert "processor" not in read_latest(service).fields


PROCESSOR = Processor("Cortex-A72")
SAMPLES = {"samples_ms": [40, 60, 80, 100, 120], "screen": "Studio Display"}
MODE = Mode(WIDTH, HEIGHT, 30)


def plug_in(
    service: Live,
    model: str = "HD Pro Webcam C920",
    usb_id: str = "046d:082d",
    mode_asked: Mode = MODE,
) -> None:
    """Make the service's camera a USB camera."""
    service.source.model, service.source.usb_id = model, usb_id
    service.source.mode_asked = mode_asked


def test_a_put_camera_delay_is_stored_and_setup_gives_its_figures(tmp_path: Path) -> None:
    folder = tmp_path / "setup"
    with live(folder_archive(tmp_path), processor=PROCESSOR, setup=folder) as service:
        plug_in(service)
        before = service.setup()
        answer = service.put_camera_delay(SAMPLES)
        after = service.setup()

    assert before == {}
    assert answer == (204, None)
    # The 5th percentile of five samples 20 ms apart lies a fifth of the way from the first to
    # the second, and the 95th as far short of the last.
    assert after == {
        "camera_delay": {
            "count": 5,
            "mean_ms": 80,
            "p5_ms": pytest.approx(44),
            "p95_ms": pytest.approx(116),
            "longest_ms": 120,
            "screen": "Studio Display",
        }
    }
    assert sorted(file.name for file in folder.iterdir()) == ["camera-delay.json"]


REPORT = {"report_delay_ms", "spread_ms"}


def test_latest_gives_the_report_delay_and_spread_once_a_camera_delay_is_stored(
    tmp_path: Path,
) -> None:
    archive = folder_archive(tmp_path)
    with live(archive, processor=PROCESSOR, setup=tmp_path / "setup") as service:
        plug_in(service)
        wait_until_served(service, service.source.show(age_ms=1000))
        wait_until_served(service, service.source.show())
        before = read_latest(service).fields
        service.put_camera_delay(SAMPLES)
        after = read_latest(service).fields
        assert check(service.base) == []

    assert not REPORT & before["timings"].keys()
    assert after["version"] == 1
    timings = after["timings"]
    # The samples' mean is 80 ms.
    assert timings["report_delay_ms"] == pytest.approx(80 + timings["service_delay_ms"])
    # One frame took 1000 ms more than the other, so the ten sums are the five samples and the
    # five samples plus 1000 ms: their 5th percentile is 49 ms and their 95th 1111 ms.
    assert timings["spread_ms"] == pytest.approx(1062, abs=50)


def test_a_skipped_frames_wait_is_in_times_the_service_delay_and_the_report_delay(
    tmp_path: Path,
) -> None:
    archive = folder_archive(tmp_path)
    release = threading.Event()
    with live(archive, processor=PROCESSOR, setup=tmp_path / "setup") as service:
        plug_in(service)
        service.put_camera_delay(SAMPLES)
        service.scorer.gate = release
        try:
            first = service.source.show()
            assert service.scorer.started.acquire(timeout=5)
            service.source.show(age_ms=1000)  # Skipped: it arrives while the first is scored.
            newest = service.source.show()
            release.set()
            wait_until_served(service, newest)
        finally:
            release.set()
        fields = read_latest(service, "?times=1").fields
        assert check(service.base) == []

    run = service.server.run_id
    assert fields["times"][f"{run}-{first.id}"] < 500
    assert 1000 <= fields["times"][f"{run}-{newest.id}"] < 1500
    timings = fields["timings"]
    assert 500 <= timings["service_delay_ms"] < 750
    assert timings["service_spread_ms"] > 850
    assert 500 <= timings["capture_ms"] < 750
    assert timings["report_delay_ms"] == pytest.approx(80 + timings["service_delay_ms"])
    assert timings["spread_ms"] > 850


def test_latest_gives_the_service_delays_of_the_period(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path)) as service:
        before = read_latest(service).fields
        start = datetime.now(UTC)
        wait_until_served(service, service.source.show(age_ms=1000))
        wait_until_served(service, service.source.show())
        end = datetime.now(UTC)
        delays = read_latest(service).fields["delays"]
        assert check(service.base) == []

    assert "delays" not in before
    assert datetime.fromisoformat(delays["since"]) <= start
    assert delays["count"] == 2
    assert 1000 <= delays["max_ms"] < 1100
    assert 500 <= delays["median_ms"] < 600
    assert 500 <= delays["mean_ms"] < 600
    slow, fast = delays["slowest"]
    assert slow.keys() == {
        "at",
        "service_delay_ms",
        "capture_ms",
        "decode_ms",
        "cut_ms",
        "classify_ms",
        "sensors",
        "detector",
        "drift",
    }
    assert start <= datetime.fromisoformat(slow["at"]) <= end
    assert slow["service_delay_ms"] == delays["max_ms"]
    assert 1000 <= slow["capture_ms"] < 1100
    assert slow["decode_ms"] > 0
    assert (slow["cut_ms"], slow["classify_ms"], slow["sensors"]) == (1.0, 2.0, 1)
    assert (slow["detector"], slow["drift"]) == (False, False)
    assert fast["service_delay_ms"] < 100
    assert delays["by_load"] == {
        "neither": {
            "count": 2,
            "max_ms": delays["max_ms"],
            "median_ms": delays["median_ms"],
        }
    }


def test_latest_says_which_slow_results_a_detector_run_overlapped(tmp_path: Path) -> None:
    release = threading.Event()
    detector = FakeDetector(gate=release)
    settings = {"detect_every": 60}
    with live(folder_archive(tmp_path), None, None, settings, detector) as service:
        try:
            first = service.source.show()
            assert detector.started.acquire(timeout=5)
            wait_until_served(service, first)
            service.loop.reset_delays()
            wait_until_served(service, service.source.show(age_ms=300))
            delays = read_latest(service).fields["delays"]
            assert check(service.base) == []
        finally:
            release.set()  # Before the loop stops, which waits for the detector.

    (slow,) = delays["slowest"]
    assert (slow["detector"], slow["drift"]) == (True, False)
    assert list(delays["by_load"]) == ["detector"]
    row = delays["by_load"]["detector"]
    assert (row["count"], row["max_ms"]) == (1, slow["service_delay_ms"])
    assert 300 <= row["median_ms"] < 400


def test_a_reset_answers_204_and_starts_a_new_period(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path)) as service:
        wait_until_served(service, service.source.show(age_ms=1000))
        first = read_latest(service).fields["delays"]
        status = service.post("/live/delays/reset", Host="layout.example:8000")
        right_after = read_latest(service).fields
        wait_until_served(service, service.source.show())
        second = read_latest(service).fields["delays"]

    assert status == 204
    assert "delays" not in right_after
    assert datetime.fromisoformat(second["since"]) > datetime.fromisoformat(first["since"])
    assert second["count"] == 1
    assert second["max_ms"] < 100


def test_a_reset_from_a_foreign_origin_is_refused_and_keeps_the_period(tmp_path: Path) -> None:
    named = {"Host": "layout.example:8000"}
    with live(folder_archive(tmp_path)) as service:
        wait_until_served(service, service.source.show())
        foreign = service.post("/live/delays/reset", **named, Origin="http://elsewhere.example")
        kept = read_latest(service).fields
        own = service.post("/live/delays/reset", **named, Origin="http://layout.example:8000")

    assert foreign == 403
    assert kept["delays"]["count"] == 1
    assert own == 204


def test_a_stored_camera_delay_is_read_again_after_a_restart(tmp_path: Path) -> None:
    archive, folder = folder_archive(tmp_path), tmp_path / "setup"
    with live(archive, processor=PROCESSOR, setup=folder) as service:
        plug_in(service)
        service.put_camera_delay(SAMPLES)
        stored = service.setup()
    with live(archive, processor=PROCESSOR, setup=folder) as service:
        plug_in(service)
        wait_until_served(service, service.source.show())
        again = service.setup()
        timings = read_latest(service).fields["timings"]

    assert again == stored
    assert again["camera_delay"]["count"] == 5
    assert timings["report_delay_ms"] == pytest.approx(80 + timings["service_delay_ms"])


@pytest.mark.parametrize(
    "other",
    [
        {"model": "HD Webcam C615"},
        {"usb_id": "046d:082c"},
        {"mode_asked": Mode(WIDTH, HEIGHT, 15)},
        {"mode_asked": Mode(WIDTH * 2, HEIGHT * 2, 30)},
    ],
    ids=["model", "usb id", "rate asked", "size asked"],
)
def test_a_camera_delay_stored_for_another_camera_or_mode_is_not_used_and_is_left(
    tmp_path: Path, other: dict[str, Any]
) -> None:
    archive, folder = folder_archive(tmp_path), tmp_path / "setup"
    with live(archive, processor=PROCESSOR, setup=folder) as service:
        plug_in(service)
        service.put_camera_delay(SAMPLES)
    stored = (folder / "camera-delay.json").read_bytes()
    with live(archive, processor=PROCESSOR, setup=folder) as service:
        plug_in(service, **other)
        wait_until_served(service, service.source.show())
        with_other = service.setup(), read_latest(service).fields["timings"]
        plug_in(service)
        with_first = service.setup(), read_latest(service).fields["timings"]

    assert with_other[0] == {}
    assert not REPORT & with_other[1].keys()
    assert (folder / "camera-delay.json").read_bytes() == stored
    assert with_first[0]["camera_delay"]["count"] == 5
    assert REPORT <= with_first[1].keys()


def test_a_put_camera_delay_for_a_stream_is_refused_and_what_was_stored_is_left(
    tmp_path: Path,
) -> None:
    archive, folder = folder_archive(tmp_path), tmp_path / "setup"
    with live(archive, processor=PROCESSOR, setup=folder) as service:
        plug_in(service)
        service.put_camera_delay(SAMPLES)
    stored = (folder / "camera-delay.json").read_bytes()
    with live(archive, processor=PROCESSOR, setup=folder) as service:
        wait_until_served(service, service.source.show())
        answer = service.put_camera_delay({"samples_ms": [10], "screen": "Another"})
        setup = service.setup()
        timings = read_latest(service).fields["timings"]
        plug_in(service)
        with_the_camera_back = service.setup()

    assert answer == (409, {"error": "camera/stream"})
    assert (folder / "camera-delay.json").read_bytes() == stored
    assert setup == {}
    assert with_the_camera_back["camera_delay"]["screen"] == "Studio Display"
    assert "service_delay_ms" in timings
    assert not REPORT & timings.keys()


SCREEN = {"screen": "Studio Display"}


@pytest.mark.parametrize(
    ("body", "rule"),
    [
        (SCREEN, "samples/none"),
        ({"samples_ms": [], **SCREEN}, "samples/none"),
        ({"samples_ms": 80, **SCREEN}, "samples/none"),
        ({"samples_ms": [80, -1], **SCREEN}, "samples/number"),
        ({"samples_ms": [80, "90"], **SCREEN}, "samples/number"),
        ({"samples_ms": [80, True], **SCREEN}, "samples/number"),
        ({"samples_ms": [80, None], **SCREEN}, "samples/number"),
        (b'{"samples_ms": [80, NaN], "screen": "Studio Display"}', "samples/number"),
        (b'{"samples_ms": [80, 1e999], "screen": "Studio Display"}', "samples/number"),
        ({"samples_ms": [80]}, "screen/none"),
        ({"samples_ms": [80], "screen": ""}, "screen/none"),
        ({"samples_ms": [80], "screen": 27}, "screen/none"),
        (b"not json", "body/json"),
        (b"\xff", "body/json"),
        ([80], "body/json"),
    ],
)
def test_a_put_that_holds_no_camera_delay_is_refused_naming_what_is_wrong(
    tmp_path: Path, body: Any, rule: str
) -> None:
    folder = tmp_path / "setup"
    with live(folder_archive(tmp_path), processor=PROCESSOR, setup=folder) as service:
        plug_in(service)
        answer = service.put_camera_delay(body)
        setup = service.setup()

    assert answer == (422, {"error": rule})
    assert setup == {}
    assert not folder.exists()


def test_a_put_camera_delay_makes_the_checks_of_a_write(tmp_path: Path) -> None:
    head = "PUT /live/camera-delay HTTP/1.1\r\nHost: test\r\nTransfer-Encoding: chunked\r\n\r\n"
    # Only the head: the answer closes the connection, as the end of such a body cannot be told.
    with live(folder_archive(tmp_path), processor=PROCESSOR, setup=tmp_path / "setup") as service:
        plug_in(service)
        named = {"Host": "layout.example:8000"}
        foreign = service.put_camera_delay(SAMPLES, **named, Origin="http://elsewhere.example")
        with socket.create_connection(("127.0.0.1", service.server.port), timeout=10) as connection:
            connection.sendall(head.encode())
            unsized = b""
            while chunk := connection.recv(65536):
                unsized += chunk
        setup = service.setup()
        own = service.put_camera_delay(SAMPLES, **named, Origin="http://layout.example:8000")

    assert foreign[0] == 403
    assert unsized.startswith(b"HTTP/1.1 411 ")
    assert setup == {}
    assert own[0] == 204


def test_a_camera_delay_that_cannot_be_stored_is_a_500_and_the_service_goes_on(
    tmp_path: Path,
) -> None:
    archive = folder_archive(tmp_path)
    in_a_file = tmp_path / "outside.txt" / "setup"
    with live(archive, processor=PROCESSOR, setup=in_a_file) as service:
        plug_in(service)
        answer = service.put_camera_delay(SAMPLES)
        setup = service.setup()

    assert answer[0] == 500
    assert setup == {}


@pytest.mark.parametrize(
    "held",
    [
        "not json",
        '{"samples_ms": [80], "screen": "Studio Display"}',
        '{"setup": {"camera_model": "HD Pro Webcam C920", "usb_id": "046d:082d", "mode_asked":'
        ' {"width": 320, "height": 240, "rate_fps": 30}, "processor": {"cpu": "Cortex-A72"}},'
        ' "samples_ms": ["80"], "screen": "S"}',
    ],
    ids=["not json", "no setup", "a sample that is no number"],
)
def test_a_camera_delay_file_that_cannot_be_read_is_not_used_and_a_put_replaces_it(
    tmp_path: Path, held: str
) -> None:
    folder = tmp_path / "setup"
    folder.mkdir()
    (folder / "camera-delay.json").write_text(held)
    with live(folder_archive(tmp_path), processor=PROCESSOR, setup=folder) as service:
        plug_in(service)
        wait_until_served(service, service.source.show())
        before = service.setup(), read_latest(service).fields["timings"]
        left = (folder / "camera-delay.json").read_text()
        service.put_camera_delay(SAMPLES)
        after = service.setup()

    assert before[0] == {}
    assert not REPORT & before[1].keys()
    assert left == held
    assert after["camera_delay"]["count"] == 5


def test_a_service_given_no_setup_folder_has_no_camera_delay_and_no_setup(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path), processor=PROCESSOR) as service:
        assert service.put_camera_delay(SAMPLES)[0] == 404
        assert service.get("/live/setup").status == 404


BENCH_SETUP = {
    "frame_size": {"width": WIDTH, "height": HEIGHT},
    "processor": {"cpu": "Cortex-A72"},
    "engine": "onnxruntime",
    "device": "CPU",
    "classifier_version": version("rails49-classifier"),
}
BENCH = {
    "counts": [
        {
            "sensors_asked": asked,
            "sensors_scored": asked,
            "frames": 300,
            "mean_ms": 20 + asked / 2,
            "p5_ms": 18 + asked / 2,
            "p95_ms": 23 + asked / 2,
            "longest_ms": 30 + asked / 2,
            "from_line_ms": 0,
        }
        for asked in (0, 10)
    ],
    "fit": {"fixed_ms": 20, "per_sensor_ms": 0.5},
}


def store_bench(folder: Path, **setup: Any) -> bytes:
    """A bench result in ``folder``, measured on ``BENCH_SETUP`` with the keys ``setup`` gives
    replaced. The file's bytes."""
    folder.mkdir(exist_ok=True)
    stored = json.dumps({"setup": BENCH_SETUP | setup, **BENCH}).encode()
    (folder / "bench.json").write_bytes(stored)
    return stored


def test_latest_predicts_the_report_delay_from_the_stored_camera_delay_and_bench_result(
    tmp_path: Path,
) -> None:
    archive, folder = folder_archive(tmp_path), tmp_path / "setup"
    store_bench(folder)
    with live(archive, processor=PROCESSOR, setup=folder, pinned_model=True) as service:
        plug_in(service)
        wait_until_served(service, service.source.show())
        service.put_camera_delay(SAMPLES)
        fields = read_latest(service).fields
        setup = service.setup()
        assert check(service.base) == []

    assert fields["version"] == 1
    assert fields["timings"]["sensors"] == 1
    # The samples' mean, 80 ms, plus the fixed part, 20 ms, plus 0.5 ms for the one sensor.
    assert fields["timings"]["predicted_delay_ms"] == pytest.approx(100.5)
    assert setup["bench"] == BENCH
    assert setup["camera_delay"]["count"] == 5


def test_the_prediction_leaves_out_the_wait_for_skipped_frames(tmp_path: Path) -> None:
    archive, folder = folder_archive(tmp_path), tmp_path / "setup"
    store_bench(folder)
    with live(archive, processor=PROCESSOR, setup=folder, pinned_model=True) as service:
        plug_in(service)
        service.put_camera_delay(SAMPLES)
        wait_until_served(service, service.source.show())
        # Skipped, or taken with its own wait: either way a result waits about 1000 ms.
        service.source.show(age_ms=1000)
        wait_until_served(service, service.source.show())
        fields = read_latest(service, "?times=1").fields

    assert max(fields["times"].values()) >= 1000
    assert fields["timings"]["predicted_delay_ms"] == pytest.approx(100.5)


def test_with_no_stored_camera_delay_there_is_no_prediction(tmp_path: Path) -> None:
    archive, folder = folder_archive(tmp_path), tmp_path / "setup"
    store_bench(folder)
    with live(archive, processor=PROCESSOR, setup=folder, pinned_model=True) as service:
        plug_in(service)
        wait_until_served(service, service.source.show())
        timings = read_latest(service).fields["timings"]
        setup = service.setup()

    assert "sensors" in timings
    assert "predicted_delay_ms" not in timings
    assert setup == {"bench": BENCH}


def test_with_no_stored_bench_result_there_is_no_prediction(tmp_path: Path) -> None:
    archive = folder_archive(tmp_path)
    with live(archive, processor=PROCESSOR, setup=tmp_path / "setup", pinned_model=True) as service:
        plug_in(service)
        wait_until_served(service, service.source.show())
        service.put_camera_delay(SAMPLES)
        timings = read_latest(service).fields["timings"]
        setup = service.setup()

    assert "report_delay_ms" in timings
    assert "predicted_delay_ms" not in timings
    assert "bench" not in setup


@pytest.mark.parametrize(
    "other",
    [
        {"frame_size": {"width": WIDTH * 2, "height": HEIGHT * 2}},
        {"processor": {"cpu": "Cortex-A76"}},
        {"processor": {"cpu": "Cortex-A72", "gpu": "VideoCore VI"}},
        {"engine": "openvino"},
        {"device": "GPU"},
        {"classifier_version": "0.0.1"},
    ],
    ids=["frame size", "cpu", "gpu", "engine", "device", "classifier version"],
)
def test_a_bench_result_stored_for_another_setup_is_not_used_and_is_left(
    tmp_path: Path, other: dict[str, Any]
) -> None:
    archive, folder = folder_archive(tmp_path), tmp_path / "setup"
    stored = store_bench(folder, **other)
    with live(archive, processor=PROCESSOR, setup=folder, pinned_model=True) as service:
        plug_in(service)
        wait_until_served(service, service.source.show())
        service.put_camera_delay(SAMPLES)
        timings = read_latest(service).fields["timings"]
        setup = service.setup()

    assert "report_delay_ms" in timings
    assert "predicted_delay_ms" not in timings
    assert "bench" not in setup
    assert (folder / "bench.json").read_bytes() == stored


def test_a_bench_result_is_not_used_while_no_model_has_loaded(tmp_path: Path) -> None:
    archive, folder = folder_archive(tmp_path), tmp_path / "setup"
    store_bench(folder)
    with live(archive, processor=PROCESSOR, setup=folder) as service:  # A scorer given.
        plug_in(service)
        wait_until_served(service, service.source.show())
        service.put_camera_delay(SAMPLES)
        timings = read_latest(service).fields["timings"]

    assert "predicted_delay_ms" not in timings


@pytest.mark.parametrize(
    "held",
    ["not json", json.dumps(BENCH), json.dumps({"setup": BENCH_SETUP, "counts": []})],
    ids=["not json", "no setup", "no fit"],
)
def test_a_bench_file_that_cannot_be_read_is_not_used_and_is_left(
    tmp_path: Path, held: str
) -> None:
    folder = tmp_path / "setup"
    folder.mkdir()
    (folder / "bench.json").write_text(held)
    with live(
        folder_archive(tmp_path), processor=PROCESSOR, setup=folder, pinned_model=True
    ) as service:
        plug_in(service)
        wait_until_served(service, service.source.show())
        service.put_camera_delay(SAMPLES)
        timings = read_latest(service).fields["timings"]
        setup = service.setup()

    assert "predicted_delay_ms" not in timings
    assert "bench" not in setup
    assert (folder / "bench.json").read_text() == held


def test_a_frame_with_every_sensor_unknown_keeps_its_frame_when_scoring_stalls(
    tmp_path: Path,
) -> None:
    with live(folder_archive(tmp_path), l1_settings={"stalled_after": 0.2}) as service:
        frame = service.source.show()
        wait_until_served(service, frame)
        wait_for(lambda: service.loop.latest().l1["s1"].reason == "scoring stalled")
        answer = read_latest(service)

    assert answer.parts["frame"].body == frame.jpeg
    assert answer.fields["l1"] == {"s1": {"state": "unknown", "reason": "scoring stalled"}}


def test_a_frame_not_at_the_cameras_resolution_is_withheld(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path)) as service:
        wait_until_served(service, service.source.show(jpeg(WIDTH // 2, HEIGHT)))
        answer = read_latest(service)

    assert answer.parts.keys() == {"json"}
    assert answer.fields["frame_id"] is None
    assert answer.fields["captured_at"] is None
    assert answer.fields["l1"] == {"s1": {"state": "unknown", "reason": "wrong frame size"}}


def png_saves(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    """Log each PNG that Pillow encodes from now on."""
    saves: list[object] = []
    save = Image.Image.save

    def logged(image: Image.Image, fp: Any, format: Any = None, **params: Any) -> None:
        if format == "PNG":
            saves.append(image)
        save(image, fp, format, **params)

    monkeypatch.setattr(Image.Image, "save", logged)
    return saves


def test_patches_are_one_png_part_per_sensor_with_a_patch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sensors = {'say "hi"': (160.0, 120.0), "s2": (170.0, 120.0), "no patch": (180.0, 120.0)}
    saves = png_saves(monkeypatch)
    archive = folder_archive(tmp_path, sensors)
    with live(archive, {'say "hi"': 0.9, "s2": 0.1}) as service:
        wait_until_served(service, service.source.show())
        answer = read_latest(service, "?patches=1")

    names = answer.fields["patches"]
    assert names.keys() == {'say "hi"', "s2"}
    assert len(set(names.values())) == 2
    assert len(saves) == 2
    assert answer.parts.keys() == {"json", "frame", *names.values()}
    for name in names.values():
        part = answer.parts[name]
        assert part.content_type == "image/png"
        assert part.filename == f"{name}.png"
        with Image.open(io.BytesIO(part.body)) as image:
            assert image.format == "PNG"
            assert image.size == (2, 2)


def test_a_patch_is_cut_where_the_alignment_puts_its_sensor(tmp_path: Path) -> None:
    archive = folder_archive(tmp_path)
    (archive / "first.png").write_bytes(picture())
    write_archive(archive, ONE_SENSOR)
    view = np.zeros((HEIGHT, WIDTH, 3), np.uint8)
    view[110:130, 250:270] = 255  # White around (260, 120), where the alignment puts s1.
    checks = FakeChecks(aligned(dx=100))
    with live(archive, l1_settings={"drift_every": 0.01}, checks=checks) as service:
        service.source.show(png(view))
        # The next frame is scored through the alignment.
        wait_for(lambda: getattr(service.loop.latest().drift, "fit", None) == checks.fit)
        wait_until_served(service, service.source.show(png(view)))
        answer = read_latest(service, "?patches=1")

    assert answer.fields["drift"]["px"] == 100
    with Image.open(io.BytesIO(answer.parts[answer.fields["patches"]["s1"]].body)) as patch:
        assert np.all(np.asarray(patch) == 255)


def test_without_the_option_no_patch_is_encoded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    saves = png_saves(monkeypatch)
    with live(folder_archive(tmp_path)) as service:
        wait_until_served(service, service.source.show())
        answer = read_latest(service)

    assert saves == []
    assert "patches" not in answer.fields
    assert answer.parts.keys() == {"json", "frame"}


def test_after_returns_as_soon_as_a_newer_frame_exists(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path), after_wait=1) as service:
        wait_until_served(service, service.source.show())
        seen = read_latest(service).fields["frame_id"]
        newer: list[Frame] = []
        timer = threading.Timer(0.2, lambda: newer.append(service.source.show()))
        timer.start()
        start = time.monotonic()
        answer = read_latest(service, f"?after={seen}")
        took = time.monotonic() - start
        timer.join()

    assert answer.parts["frame"].body == newer[0].jpeg
    assert answer.fields["frame_id"] != seen
    assert 0.15 <= took < 0.8


def test_after_answers_with_what_it_has_after_the_wait(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path), after_wait=0.2) as service:
        frame = service.source.show()
        wait_until_served(service, frame)
        seen = read_latest(service).fields["frame_id"]
        start = time.monotonic()
        answer = read_latest(service, f"?after={seen}&patches=1")
        took = time.monotonic() - start

    assert ServerSettings().after_wait == 1
    assert 0.2 <= took < 1
    assert answer.fields["frame_id"] == seen
    assert answer.parts["frame"].body == frame.jpeg
    assert answer.fields["patches"].keys() == {"s1"}


def test_after_an_older_frame_answers_at_once(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path), after_wait=1) as service:
        wait_until_served(service, service.source.show())
        seen = read_latest(service).fields["frame_id"]
        newest = service.source.show()
        wait_until_served(service, newest)
        start = time.monotonic()
        answer = read_latest(service, f"?after={seen}")
        took = time.monotonic() - start

    assert answer.parts["frame"].body == newest.jpeg
    assert took < 0.5


@pytest.mark.parametrize("seen", ["from-another-run-1", "garbage", "1" * 5000])
def test_after_an_id_this_run_did_not_give_answers_at_once(tmp_path: Path, seen: str) -> None:
    with live(folder_archive(tmp_path), after_wait=1) as service:
        frame = service.source.show()
        wait_until_served(service, frame)
        start = time.monotonic()
        answer = read_latest(service, f"?after={seen}")
        took = time.monotonic() - start

    assert answer.parts["frame"].body == frame.jpeg
    assert took < 0.5


def test_after_with_the_camera_lost_is_only_the_json_part_after_the_wait(
    tmp_path: Path,
) -> None:
    with live(folder_archive(tmp_path), after_wait=0.2) as service:
        wait_until_served(service, service.source.show())
        seen = read_latest(service).fields["frame_id"]
        service.source.state = "lost"
        start = time.monotonic()
        answer = read_latest(service, f"?after={seen}")
        took = time.monotonic() - start

    assert 0.2 <= took < 1
    assert answer.parts.keys() == {"json"}
    assert answer.fields["frame_id"] is None


def test_after_a_number_too_long_to_read_answers_at_once(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path), after_wait=1) as service:
        wait_until_served(service, service.source.show())
        run = read_latest(service).fields["frame_id"].rpartition("-")[0]
        start = time.monotonic()
        answer = read_latest(service, f"?after={run}-{'1' * 5000}")
        took = time.monotonic() - start

    assert "frame" in answer.parts
    assert took < 0.5


def test_events_sends_every_sensor_on_connect_as_messages(tmp_path: Path) -> None:
    sensors = {'say "hi"': (160.0, 120.0), "s2": (170.0, 120.0), "s3": (180.0, 120.0)}
    archive = folder_archive(tmp_path, sensors)
    with live(archive, {'say "hi"': 0.9, "s2": 0.1}) as service:
        wait_until_served(service, service.source.show())
        with event_stream(service) as stream:
            assert "200 OK" in stream.head
            assert "Content-Type: text/event-stream" in stream.head
            assert "Cache-Control: no-store" in stream.head
            assert "access-control-" not in stream.head.lower()
            events = {event["sensor"]: event for event in (stream.next_event() for _ in range(3))}

    assert events == {
        'say "hi"': {"sensor": 'say "hi"', "state": "occupied", "confidence": 0.9},
        "s2": {"sensor": "s2", "state": "clear"},
        "s3": {"sensor": "s3", "state": "unknown", "reason": "outside the frame"},
    }


def test_events_then_sends_only_changes_and_none_for_a_new_confidence(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path), {"s1": 0.9}) as service:
        wait_until_served(service, service.source.show())
        with event_stream(service) as stream:
            assert stream.next_event()["state"] == "occupied"

            service.scorer.scores = {"s1": 0.8}  # A new confidence, and the same state.
            frame = service.source.show()
            wait_until_served(service, frame)
            assert read_latest(service).fields["l1"]["s1"]["confidence"] == 0.8
            assert stream.is_silent_for(0.2)

            service.scorer.scores = {"s1": 0.1}  # A new state.
            service.source.show()
            assert stream.next_event() == {"sensor": "s1", "state": "clear"}

            service.source.state = "lost"  # A new reason.
            assert stream.next_event() == {
                "sensor": "s1",
                "state": "unknown",
                "reason": "no frames",
            }


def test_events_sends_a_comment_line_every_so_often(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path), comment_every=0.05) as service:
        wait_until_served(service, service.source.show())
        with event_stream(service) as stream:
            stream.next_event()
            assert stream.next_block().startswith(b":")
            assert stream.next_block().startswith(b":")


def test_comments_come_every_15_seconds_by_default() -> None:
    assert ServerSettings().comment_every == 15


def test_a_stalled_client_is_dropped_without_holding_up_others_or_the_loop(tmp_path: Path) -> None:
    # Long ids make each event big, so a client that does not read soon fills its socket.
    ids = [f"{n}-{'x' * 16000}" for n in range(20)]
    sensors = {id: (160.0, 120.0) for id in ids}
    occupied = dict.fromkeys(ids, 0.9)
    clear = dict.fromkeys(ids, 0.1)
    archive = folder_archive(tmp_path, sensors)
    with live(archive, occupied, write_timeout=0.2) as service:
        wait_until_served(service, service.source.show())
        stalled = socket.socket()
        stalled.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        stalled.connect(("127.0.0.1", service.server.port))
        stalled.sendall(b"GET /live/events HTTP/1.1\r\nHost: test\r\n\r\n")
        with event_stream(service) as reader:
            for _ in ids:
                reader.next_event()
            # Each flip is 20 events of 16 kB, so 50 flips are far more than any socket holds.
            for flip in range(50):
                service.scorer.scores = clear if flip % 2 == 0 else occupied
                start = time.monotonic()
                wait_until_served(service, service.source.show())
                assert time.monotonic() - start < 1, "the scoring loop was held up"
                expected = "clear" if flip % 2 == 0 else "occupied"
                states = [reader.next_event()["state"] for _ in ids]
                assert states == [expected] * len(ids), "the other client was held up"

        # What the server had sent is still there to read, and then the stream ends.
        stalled.settimeout(5)
        received = 0
        while chunk := read_or_reset(stalled):
            received += len(chunk)
        stalled.close()

    assert received < 50 * 20 * 16000


def read_or_reset(connection: socket.socket) -> bytes:
    """What ``recv`` gives, with a connection reset read as the stream's end."""
    try:
        return connection.recv(65536)
    except ConnectionResetError:
        return b""


def test_a_client_with_too_many_changes_waiting_is_dropped(tmp_path: Path) -> None:
    ids = [f"s{n}" for n in range(20)]
    sensors = {id: (160.0, 120.0) for id in ids}
    occupied = dict.fromkeys(ids, 0.9)
    archive = folder_archive(tmp_path, sensors)
    with live(archive, occupied, max_backlog=0) as service:
        wait_until_served(service, service.source.show())
        with event_stream(service) as stream:
            service.scorer.scores = dict.fromkeys(ids, 0.1)
            wait_until_served(service, service.source.show())  # 20 changes at one moment.
            with pytest.raises(AssertionError, match="the stream ended"):
                while True:
                    stream.next_block()


def test_the_checker_passes_with_the_camera_on_and_off(tmp_path: Path) -> None:
    sensors = {'say "hi"': (160.0, 120.0), "s2": (170.0, 120.0), "no patch": (180.0, 120.0)}
    archive = folder_archive(tmp_path, sensors)
    with live(archive, {'say "hi"': 0.9, "s2": 0.1}) as service:
        assert check(service.base, timeout=5) == []  # Before any frame.

        wait_until_served(service, service.source.show())
        assert check(service.base, timeout=5) == []

        service.source.state = "lost"
        assert check(service.base, timeout=5) == []

        service.source.state = "ok"
        wait_until_served(service, service.source.show(jpeg(WIDTH // 2, HEIGHT)))
        assert check(service.base, timeout=5) == []  # A frame it cannot serve.


def test_the_checker_passes_with_the_pinned_model(tmp_path: Path) -> None:
    archive = folder_archive(tmp_path)
    source = FakeSource()
    with running(L1Loop(L1Settings(archive), source)) as loop:
        server = LiveServer(ServerSettings(port=0, after_wait=0.1), loop)
        server.start()
        try:
            frame = source.show()
            wait_for(lambda: loop.latest().frame == frame)
            assert check(f"http://127.0.0.1:{server.port}/live", timeout=5) == []
        finally:
            server.stop()


def test_the_classifier_names_its_version_and_dpt_once_the_model_has_loaded(
    tmp_path: Path, classifier_model: Path
) -> None:
    archive = folder_archive(tmp_path)
    source = FakeSource()
    with running(L1Loop(L1Settings(archive, engine="onnxruntime"), source)) as loop:
        server = LiveServer(ServerSettings(port=0), loop)
        server.start()
        try:
            frame = source.show()
            wait_for(lambda: loop.latest().frame == frame)
            service = Live(server, loop, source, FakeScorer({}))
            fields = read_latest(service).fields
        finally:
            server.stop()

    assert fields["classifier"] == {
        "engine": "onnxruntime",
        "device": "CPU",
        "version": version("rails49-classifier"),
        "dpt": json.loads(classifier_model.with_suffix(".json").read_text())["dpt"],
        "paused": False,
    }


def test_a_put_classify_paused_pauses_and_resumes_the_classifier(
    tmp_path: Path, classifier_model: Path
) -> None:
    archive = folder_archive(tmp_path)
    source = FakeSource()
    named = {"Host": "layout.example:8000", "Origin": "http://layout.example:8000"}
    with running(L1Loop(L1Settings(archive, engine="onnxruntime"), source)) as loop:
        server = LiveServer(ServerSettings(port=0), loop)
        server.start()
        try:
            frame = source.show()
            wait_for(lambda: loop.latest().frame == frame)
            service = Live(server, loop, source, FakeScorer({}))
            paused = service.put("/live/classify-paused", {"paused": True}, **named)
            while_paused = read_latest(service).fields
            assert check(service.base) == []
            again = service.put("/live/classify-paused", {"paused": True}, **named)
            resumed = service.put("/live/classify-paused", {"paused": False}, **named)
            right_after = read_latest(service).fields
        finally:
            server.stop()

    assert paused == again == resumed == (204, None)
    assert while_paused["classifier"]["paused"] is True
    assert while_paused["l1"]["s1"] == {"state": "unknown", "reason": "classifier paused"}
    assert right_after["classifier"]["paused"] is False
    assert right_after["l1"]["s1"] == {"state": "unknown", "reason": "classifier paused"}


def test_a_put_classify_paused_refuses_a_foreign_origin_then_a_body_of_no_known_length(
    tmp_path: Path,
) -> None:
    named = {"Host": "layout.example:8000"}
    with live(folder_archive(tmp_path)) as service:
        foreign = sent_unsized(service, "/live/classify-paused", Origin="http://elsewhere.example")
        foreign_json = service.put(
            "/live/classify-paused", b"not json", **named, Origin="http://elsewhere.example"
        )
        unsized = sent_unsized(service, "/live/classify-paused")

    assert foreign.startswith(b"HTTP/1.1 403 ")
    assert foreign_json[0] == 403
    assert unsized.startswith(b"HTTP/1.1 411 ")


@pytest.mark.parametrize(
    ("body", "answer"),
    [
        (b"not json", (422, {"error": "body/json"})),
        ([True], (422, {"error": "body/json"})),
        ({}, (422, {"error": "paused/boolean"})),
        ({"paused": 1}, (422, {"error": "paused/boolean"})),
        ({"paused": None}, (422, {"error": "paused/boolean"})),
        ({"paused": True}, (204, None)),
    ],
)
def test_a_put_classify_paused_takes_a_boolean(
    tmp_path: Path, body: Any, answer: tuple[int, Any]
) -> None:
    with live(folder_archive(tmp_path)) as service:
        assert service.put("/live/classify-paused", body) == answer


def _stop_scoring(service: Live, stop: str) -> None:
    """Track power off, a classifier pause, or both. ``pause`` is what the power gate calls."""
    if stop in ("power", "both"):
        service.loop.pause(True)
    if stop in ("classifier", "both"):
        assert service.put("/live/classify-paused", {"paused": True}) == (204, None)


@pytest.mark.parametrize(
    ("stop", "reason", "detects"),
    [
        ("power", "track power off", False),
        ("classifier", "classifier paused", True),
        ("both", "track power off", False),
    ],
)
def test_while_nothing_is_scored_latest_carries_each_new_frame_unscored(
    tmp_path: Path, stop: str, reason: str, detects: bool
) -> None:
    archive = folder_archive(tmp_path)
    (archive / "first.png").write_bytes(picture())
    detector, checks = FakeDetector(), FakeChecks()
    settings = {"drift_every": 0.01, "detect_every": 0.01}
    with live(archive, l1_settings=settings, detector=detector, checks=checks) as service:
        wait_until_served(service, service.source.show())
        wait_for(lambda: detector.runs and checks.reads)
        _stop_scoring(service, stop)
        seen = read_latest(service).fields["frame_id"]
        delays = read_latest(service).fields.get("delays")
        runs, reads = detector.runs, checks.reads
        answers = []
        for _ in range(3):
            frame = service.source.show()
            answer = read_latest(service, f"?after={seen}&patches=1&times=1")
            answers.append((frame, answer))
            seen = answer.fields["frame_id"]
        if detects:
            wait_for(lambda: detector.runs > runs)
            wait_for(lambda: checks.reads > reads)
        else:
            # A run or a read that took its frame before power went off may start after it.
            time.sleep(0.05)
            assert detector.runs <= runs + 1
            assert checks.reads <= reads + 1
        assert check(service.base, timeout=0.5) == []

    for frame, answer in answers:
        assert answer.parts.keys() == {"json", "frame"}
        assert answer.parts["frame"].body == frame.jpeg
        assert answer.fields["l1"] == {"s1": {"state": "unknown", "reason": reason}}
        assert not answer.fields["scores"]
        assert not answer.fields["patches"]
        assert "timings" not in answer.fields
        assert answer.fields["frame_id"] not in answer.fields["times"]
        assert answer.fields.get("delays") == delays
    assert len({answer.fields["frame_id"] for _, answer in answers}) == 3


@pytest.mark.parametrize("stop", ["power", "classifier"])
def test_after_scoring_resumes_the_frame_id_does_not_go_back(tmp_path: Path, stop: str) -> None:
    with live(folder_archive(tmp_path)) as service:
        wait_until_served(service, service.source.show())
        _stop_scoring(service, stop)
        service.source.show()
        served = [read_latest(service).fields["frame_id"]]
        service.scorer.gate = threading.Event()
        calls = service.scorer.calls
        if stop == "power":
            service.loop.pause(False)
        else:
            assert service.put("/live/classify-paused", {"paused": False}) == (204, None)
        wait_for(lambda: service.scorer.calls > calls)  # A frame is in hand, and it stalls.
        service.source.show()
        served.append(read_latest(service, f"?after={served[-1]}").fields["frame_id"])
        # The frame in hand is scored, and the next one waits, so its result is the one served.
        in_hand, service.scorer.gate = service.scorer.gate, threading.Event()
        in_hand.set()
        try:
            scored = wait_for(lambda: (answer := read_latest(service)).fields["scores"] and answer)
        finally:
            service.scorer.gate.set()

    numbers = [int(id.rpartition("-")[2]) for id in [*served, scored.fields["frame_id"]]]
    assert numbers == sorted(numbers)


@pytest.mark.parametrize("stop", ["power", "classifier", "both"])
def test_while_nothing_is_scored_no_camera_frame_or_one_of_the_wrong_size_has_no_frame_part(
    tmp_path: Path, stop: str
) -> None:
    with live(folder_archive(tmp_path)) as service:
        _stop_scoring(service, stop)
        before_any = read_latest(service)
        service.source.show(jpeg(WIDTH * 2, HEIGHT * 2))
        wrong_size = read_latest(service)
        service.source.show()
        service.source.state = "lost"
        lost = read_latest(service)

    for answer in (before_any, wrong_size, lost):
        assert answer.parts.keys() == {"json"}
        assert answer.fields["frame_id"] is None
    assert lost.fields["l1"] == {"s1": {"state": "unknown", "reason": "no frames"}}


def test_with_no_model_loaded_there_is_no_classifier_version(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path)) as service:  # A scorer given: no model loads.
        wait_until_served(service, service.source.show())
        assert "classifier" not in read_latest(service).fields


def test_several_answers_share_one_connection(tmp_path: Path) -> None:
    with live(folder_archive(tmp_path)) as service:
        wait_until_served(service, service.source.show())
        connection = http.client.HTTPConnection("127.0.0.1", service.server.port, timeout=10)
        for path in ("/live/latest", "/live/archive/manifest.json", "/live/latest?patches=1"):
            connection.request("GET", path)
            response = connection.getresponse()
            assert response.status == 200
            response.read()
        connection.close()


SENT_AT = datetime(2026, 11, 5, 10, 15, 30, 125000, tzinfo=UTC)


def test_latest_has_no_last_messages_when_nothing_publishes(tmp_path: Path) -> None:
    with live(write_archive(tmp_path / "archive", ONE_SENSOR)) as service:
        assert "last_messages" not in read_latest(service).fields


def test_latest_reports_the_last_message_per_sensor_and_profile(tmp_path: Path) -> None:
    sent = {
        "s1": {"occupancy": LastMessage({"state": "clear"}, SENT_AT)},
    }
    archive = write_archive(tmp_path / "archive", ONE_SENSOR)
    with live(archive, last_messages=lambda: sent) as service:
        fields = read_latest(service).fields
        assert fields["last_messages"] == {
            "s1": {
                "occupancy": {
                    "message": {"state": "clear"},
                    "time": "2026-11-05T10:15:30.125000+00:00",
                },
            }
        }
        assert check(service.base, timeout=5) == []


def test_last_messages_name_only_sensors_in_the_answer(tmp_path: Path) -> None:
    """The publisher forgets a removed sensor on its next repeat, and the answer holds to one
    manifest until then."""
    off = LastMessage({"s": "OFF"}, SENT_AT)
    sent = {"gone": {"p": off}, "s1": {"p": off}}
    archive = write_archive(tmp_path / "archive", ONE_SENSOR)
    with live(archive, last_messages=lambda: sent) as service:
        assert set(read_latest(service).fields["last_messages"]) == {"s1"}


def test_events_clients_are_closed_at_the_first_result_under_a_new_manifest(
    tmp_path: Path,
) -> None:
    folder = folder_archive(tmp_path, {"kept": (160.0, 120.0), "old": (170.0, 120.0)})
    with live(folder, {"kept": 0.9, "old": 0.9, "new": 0.9}) as service:
        wait_until_served(service, service.source.show())
        with event_stream(service) as stream:
            for _ in range(2):
                stream.next_event()

            write_archive(folder, {"kept": (160.0, 120.0), "new": (180.0, 120.0)})
            service.loop.reload()
            assert stream.is_silent_for(0.2)  # The frame in progress is under the old manifest.

            wait_until_served(service, service.source.show())
            with pytest.raises(AssertionError, match="the stream ended"):
                while True:
                    stream.next_block()

        with event_stream(service) as stream:
            events = {stream.next_event()["sensor"] for _ in range(2)}
            assert events == {"kept", "new"}


def test_with_no_archive_the_manifest_is_404_with_the_railroad_and_frames_are_served(
    tmp_path: Path,
) -> None:
    pattern = str(tmp_path / "{railroad}.r49")
    with live(
        tmp_path / "Riverton.r49", {}, railroad=lambda: "Riverton", pattern=pattern
    ) as service:
        response = service.get("/live/archive/manifest.json")
        assert response.status == 404
        assert response.headers.get_content_type() == "application/json"
        assert json.loads(response.read()) == {"error": "archive/none", "railroad": "Riverton"}
        assert service.get("/live/archive/first.png").status == 404
        listing = service.get("/live/archive/")
        assert listing.status == 404
        assert listing.headers.get_content_type() == "application/json"
        assert json.loads(listing.read()) == {"error": "archive/none", "railroad": "Riverton"}

        frame = service.source.show(jpeg(WIDTH * 2, HEIGHT * 2))
        wait_until_served(service, frame)
        latest = read_latest(service)
        assert latest.fields["l1"] == {}
        assert latest.parts["frame"].body == frame.jpeg


@pytest.mark.parametrize("railroad", [None, lambda: None], ids=["no follower", "none loaded"])
def test_with_no_archive_and_no_railroad_known_the_railroad_is_null(
    tmp_path: Path, railroad: Callable[[], str | None] | None
) -> None:
    pattern = str(tmp_path / "{railroad}.r49")
    with live(tmp_path / "nothing-here", {}, railroad=railroad, pattern=pattern) as service:
        response = service.get("/live/archive/manifest.json")
        assert response.status == 404
        assert json.loads(response.read()) == {"error": "archive/none", "railroad": None}


@pytest.mark.parametrize("pattern", [None, "layout.r49"], ids=["no path", "no placeholder"])
def test_with_no_archive_and_a_path_without_the_railroad_the_answer_names_none(
    tmp_path: Path, pattern: str | None
) -> None:
    path = None if pattern is None else str(tmp_path / pattern)
    with live(tmp_path / "nothing-here", {}, railroad=lambda: "Riverton", pattern=path) as service:
        response = service.get("/live/archive/manifest.json")
        assert response.status == 404
        assert json.loads(response.read()) == {"error": "archive/none"}
        listing = service.get("/live/archive/")
        assert (listing.status, json.loads(listing.read())) == (404, {"error": "archive/none"})


def test_the_archive_served_is_the_one_the_loop_opened(tmp_path: Path) -> None:
    archive = folder_archive(tmp_path)
    with live(tmp_path / "nothing-here") as service:
        service.loop.open(archive)
        response = service.get("/live/archive/manifest.json")
        assert response.status == 200
        assert json.loads(response.read())["id"] == "archive-1"


def test_the_checker_passes_with_no_archive_with_the_camera_on_and_off(tmp_path: Path) -> None:
    with live(
        tmp_path / "nothing-here", {}, railroad=lambda: "Riverton", after_wait=0.1
    ) as service:
        assert check(service.base, timeout=0.5) == []  # Before any frame.

        wait_until_served(service, service.source.show(jpeg(WIDTH * 2, HEIGHT * 2)))
        assert check(service.base, timeout=0.5, save=True) == []

        service.source.state = "lost"
        assert check(service.base, timeout=0.5) == []
