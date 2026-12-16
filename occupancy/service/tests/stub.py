"""A small implementation of LIVE.md to run the checker against. A test changes
what it serves through the fields of ``Stub``, to make it conform or break."""

import copy
import hashlib
import io
import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import r49
from PIL import Image

WIDTH, HEIGHT = 64, 48
BOUNDARY = "stub-boundary"
LIVE = Path(__file__).parent.parent / "conformance" / "live"
LATEST: dict[str, Any] = json.loads((LIVE / "latest.json").read_text())
EVENTS: dict[str, Any] = json.loads((LIVE / "events.json").read_text())


def conforming(name: str) -> dict[str, Any]:
    """The JSON part of the conforming answer ``name`` in ``latest.json``, a copy of its own."""
    answers = {case["name"]: case["answer"] for case in LATEST["conforming"]}
    return copy.deepcopy(answers[name])


def answer() -> dict[str, Any]:
    """The JSON part of a conforming answer with a frame, and no optional field."""
    return conforming("no optional field")


def no_frame_answer() -> dict[str, Any]:
    """The JSON-only answer: no frame in about 1 s."""
    return conforming("no frame")


def events() -> list[Any]:
    return copy.deepcopy(EVENTS["conforming"][0]["events"])


SENSORS = list(answer()["l1"])


def jpeg(width: int = WIDTH, height: int = HEIGHT) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), "gray").save(out, "JPEG")
    return out.getvalue()


def manifest(width: int = WIDTH, height: int = HEIGHT) -> dict[str, Any]:
    return {
        "version": r49.MANIFEST_VERSION,
        "id": "stub",
        "layout": {"scale": "N"},
        "camera": {"resolution": {"width": width, "height": height}},
        "reference": "reference.jpg",
    }


def sensors_file(sensors: list[str] = SENSORS) -> bytes:
    return json.dumps({"sensors": [{"id": sensor, "x": 1, "y": 2} for sensor in sensors]}).encode()


@dataclass
class Part:
    name: str
    body: bytes
    filename: str | None = None
    content_type: str = "image/jpeg"


@dataclass
class Stub:
    latest: Any = field(default_factory=answer)
    # With any here, each answer of ``latest`` is the next of them, and the last one stays.
    readings: list[Any] = field(default_factory=list)
    raw_latest: bytes | None = None
    raw_json: bytes | None = None
    json_name: str = "json"
    json_filename: str | None = None
    latest_type: str = f"multipart/form-data; boundary={BOUNDARY}"
    truncate_latest: bool = False
    frame: bytes | None = field(default_factory=jpeg)
    frame_filename: str | None = "frame.jpg"
    patch_parts: list[Part] = field(default_factory=list)
    patches_with_after: bool = True
    manifest: bytes = field(default_factory=lambda: json.dumps(manifest()).encode())
    manifest_type: str = "application/json"
    manifest_status: int = 200
    sensors: bytes = field(default_factory=sensors_file)
    events: list[Any] = field(default_factory=events)
    events_type: str = "text/event-stream"
    raw_events: bytes | None = None
    hold_events: float = 0
    repeat_events: bool = False
    not_found: set[str] = field(default_factory=set)
    requests: list[str] = field(default_factory=list)
    offers_saving: bool = False
    checks_if_match: bool = True
    checks_origin: bool = True
    checks_manifest: bool = True
    wrong_etag: str | None = None
    no_error_field: bool = False
    rewrite_fails: bool = False
    not_offered_status: int = 405
    not_offered_allow: str | None = "GET"
    writes: list[bytes] = field(default_factory=list)
    offers_create: bool = False
    create_allow: str | None = "GET"
    checks_if_none_match: bool = True
    checks_exists: bool = True
    checks_created_manifest: bool = True
    no_railroad_409: bool = False
    creates: list[bytes] = field(default_factory=list)
    flip_answers: list[float | None] = field(default_factory=list)
    flip_bodies: list[bytes] = field(default_factory=list)
    camera_delays: list[Any] = field(default_factory=list)
    camera_delay_status: int = 204
    setup: dict[str, Any] = field(default_factory=dict)
    hold_setup: float = 0  # Seconds before ``setup`` answers.

    @property
    def etag(self) -> str:
        return self.wrong_etag or f'"{hashlib.sha256(self.manifest).hexdigest()}"'

    def multipart(self, patches: bool, times: bool = False) -> bytes:
        if self.raw_latest is not None:
            return self.raw_latest
        fields = self.latest
        if self.readings:
            fields = self.readings.pop(0) if len(self.readings) > 1 else self.readings[0]
        if isinstance(fields, dict) and not patches:
            fields = {key: value for key, value in fields.items() if key != "patches"}
        if isinstance(fields, dict) and not times:
            fields = {key: value for key, value in fields.items() if key != "times"}
        body = self.raw_json or json.dumps(fields).encode()
        parts = [Part(self.json_name, body, self.json_filename, "application/json")]
        if self.frame is not None:
            parts.append(Part("frame", self.frame, self.frame_filename))
        if patches:
            parts.extend(self.patch_parts)
        out = b""
        for part in parts:
            disposition = f'form-data; name="{part.name}"'
            if part.filename is not None:
                disposition += f'; filename="{part.filename}"'
            head = f"--{BOUNDARY}\r\nContent-Disposition: {disposition}\r\n"
            head += f"Content-Type: {part.content_type}\r\n\r\n"
            out += head.encode() + part.body + b"\r\n"
        return out if self.truncate_latest else out + f"--{BOUNDARY}--\r\n".encode()


@contextmanager
def serving(stub: Stub) -> Iterator[str]:
    """Serve ``stub`` on a free local port, and yield its base URL."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            stub.requests.append(self.path)
            path, _, query = self.path.partition("?")
            if path in stub.not_found:
                self.send_error(404)
            elif path == "/base/latest":
                patches = "patches=1" in query
                body = stub.multipart(
                    patches and (stub.patches_with_after or "after=" not in query),
                    "times=1" in query,
                )
                self.reply(body, stub.latest_type)
            elif path == "/base/events":
                self.reply_events()
            elif path == "/base/archive/manifest.json":
                self.reply_manifest()
            elif path == "/base/archive/sensors.json":
                self.reply(stub.sensors, "application/json")
            elif path == "/base/setup":
                time.sleep(stub.hold_setup)
                self.reply(json.dumps(stub.setup).encode(), "application/json")
            else:
                self.send_error(404)

        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            stub.requests.append(self.path)
            if self.path == "/base/flip":
                stub.flip_bodies.append(body)
            if self.path == "/base/flip" and stub.flip_answers:
                delay = stub.flip_answers.pop(0)
                self.reply(json.dumps({"delay_ms": delay}).encode(), "application/json")
            else:
                self.send_error(404)

        def do_PUT(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if self.path == "/base/archive/manifest.json" and (
                stub.manifest_status != 200 or self.headers.get("If-None-Match") == "*"
            ):
                self.create(body)
                return
            if self.path == "/base/camera-delay":
                stub.camera_delays.append(json.loads(body))
                self.status(stub.camera_delay_status)
                return
            if not stub.offers_saving:
                self.not_offered()
                return
            if_match = self.headers.get("If-Match")
            if stub.checks_origin and self.headers.get("Origin") == "http://live-check.invalid":
                self.status(403)
            elif stub.checks_if_match and if_match is None:
                self.status(428)
            elif stub.checks_if_match and if_match != stub.etag:
                self.status(412)
            elif stub.checks_manifest and self.refuse_manifest(body):
                pass
            elif stub.rewrite_fails:
                self.status(500)
            else:
                stub.manifest = body
                stub.writes.append(body)
                self.send_response(204)
                self.send_header("ETag", stub.etag)
                self.end_headers()

        def create(self, body: bytes) -> None:
            """A manifest saved with no archive, or with ``If-None-Match: *`` over one."""
            if stub.manifest_status == 200:
                if not stub.offers_saving:
                    self.not_offered()
                elif stub.checks_exists:
                    self.status(412)
                else:
                    stub.creates.append(body)
                    self.status(204)
            elif not stub.offers_create:
                self.send_response(405)
                if stub.create_allow is not None:
                    self.send_header("Allow", stub.create_allow)
                self.send_header("Content-Length", "0")
                self.end_headers()
            elif stub.checks_origin and self.headers.get("Origin") == "http://live-check.invalid":
                self.status(403)
            elif stub.checks_if_none_match and self.headers.get("If-None-Match") != "*":
                self.status(428)
            elif stub.no_railroad_409:
                self.status(409)
            elif stub.checks_created_manifest and self.refuse_manifest(body):
                pass
            else:
                stub.creates.append(body)
                self.status(204)

        def do_DELETE(self) -> None:
            self.not_offered()

        def not_offered(self) -> None:
            self.send_response(stub.not_offered_status)
            if stub.not_offered_allow is not None:
                self.send_header("Allow", stub.not_offered_allow)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def refuse_manifest(self, body: bytes) -> bool:
            try:
                r49.parse_manifest(body)
            except r49.R49Error as error:
                answer = (
                    b"{}" if stub.no_error_field else json.dumps({"error": error.rule}).encode()
                )
                self.send_response(422)
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)
                return True
            return False

        def status(self, code: int) -> None:
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def reply_manifest(self) -> None:
            self.send_response(stub.manifest_status)
            self.send_header("Content-Type", stub.manifest_type)
            self.send_header("Content-Length", str(len(stub.manifest)))
            if stub.offers_saving:
                self.send_header("ETag", stub.etag)
            self.end_headers()
            self.wfile.write(stub.manifest)

        def reply_events(self) -> None:
            lines = [f"data: {json.dumps(event)}\n\n" for event in stub.events]
            body = stub.raw_events or "".join(lines).encode()
            if not stub.hold_events and not stub.repeat_events:
                self.reply(body, stub.events_type)
                return
            self.send_response(200)
            self.send_header("Content-Type", stub.events_type)
            self.end_headers()
            self.wfile.write(body)
            time.sleep(stub.hold_events)
            try:
                while stub.repeat_events and not stopping.is_set():
                    self.wfile.write(body)
                    time.sleep(0.02)
            except OSError:
                pass  # The checker has hung up.

        def reply(self, body: bytes, content_type: str) -> None:
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    stopping = threading.Event()
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/base"
    finally:
        stopping.set()
        server.shutdown()
        server.server_close()
        thread.join()
