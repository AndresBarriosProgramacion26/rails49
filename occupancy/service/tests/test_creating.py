"""Creating an archive where there is none, by saving its files, over real HTTP, on the real L1
loop."""

import http.client
import json
import os
import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from fake_l1 import FakeScorer, FakeSource, running, wait_for, write_archive

from occupancy_service.l1 import L1Loop, L1Settings
from occupancy_service.live_check import Failure, check
from occupancy_service.server import LiveServer, ServerSettings

CREATED = {
    "layout.r49",
    "layout.r49/manifest.json",
    "layout.r49/first.png",
}
MANIFEST = "/live/archive/manifest.json"
REFERENCE = "/live/archive/first.png"
SENSORS = "/live/archive/sensors.json"
ONE_SENSOR = {"s1": (160.0, 120.0)}


@dataclass
class Service:
    server: LiveServer
    loop: L1Loop
    source: FakeSource
    folder: Path
    railroad: list[str | None] = field(default_factory=lambda: [None])

    def send(
        self, method: str, path: str, body: bytes | None = None, **headers: str
    ) -> tuple[int, http.client.HTTPMessage, bytes]:
        """One request on its own connection. ``_`` in a header's name stands for ``-``."""
        connection = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=10)
        try:
            connection.request(
                method, path, body, {key.replace("_", "-"): value for key, value in headers.items()}
            )
            response = connection.getresponse()
            return response.status, response.headers, response.read()
        finally:
            connection.close()

    def put_new(
        self, path: str, body: bytes, **headers: str
    ) -> tuple[int, http.client.HTTPMessage, bytes]:
        """A ``PUT`` with ``If-None-Match: *``."""
        return self.send("PUT", path, body, **{"If_None_Match": "*", **headers})

    def create(self, manifest: bytes, **headers: str) -> tuple[int, http.client.HTTPMessage, bytes]:
        """Save the reference image, then ``manifest``. The manifest's answer."""
        status = self.put_new(REFERENCE, b"reference", **headers)[0]
        assert status == 204, status
        return self.put_new(MANIFEST, manifest, **headers)


@contextmanager
def serving(
    folder: Path, name: str, opened: str | None = None, **server_settings: Any
) -> Iterator[Service]:
    """A service whose archive is ``folder / name``, ``name`` perhaps with ``{railroad}`` in it,
    started on the archive at ``folder / opened``, with ``server_settings`` for its server."""
    source = FakeSource()
    railroad: list[str | None] = [None]
    settings = L1Settings(None if opened is None else folder / opened)
    with running(L1Loop(settings, source, FakeScorer({"s1": 0.9}))) as loop:
        server = LiveServer(
            ServerSettings(port=0, **server_settings),
            loop,
            railroad=lambda: railroad[0],
            archive=str(folder / name),
        )
        server.start()
        try:
            yield Service(server, loop, source, folder, railroad)
        finally:
            server.stop()


def manifest(tmp_path: Path, **replaced: object) -> bytes:
    """The manifest of a one-sensor archive whose reference image is ``first.png``."""
    return (write_archive(tmp_path / "source", None, **replaced) / "manifest.json").read_bytes()


def sensors(tmp_path: Path) -> bytes:
    return (write_archive(tmp_path / "source", ONE_SENSOR) / "sensors.json").read_bytes()


def files_in(folder: Path) -> set[str]:
    """Every file and folder there is, dot names too."""
    return {path.relative_to(folder).as_posix() for path in folder.rglob("*")}


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    archives = tmp_path / "archives"
    archives.mkdir()
    return archives


def test_a_reference_image_and_a_manifest_make_an_archive_the_loop_uses(
    tmp_path: Path, folder: Path
) -> None:
    with serving(folder, "layout.r49") as service:
        status, headers, _ = service.create(manifest(tmp_path))
        assert status == 204
        assert files_in(folder) == CREATED
        assert (folder / "layout.r49" / "first.png").read_bytes() == b"reference"
        assert headers["ETag"] == service.send("GET", MANIFEST)[1]["ETag"]
        assert service.loop.archive == folder / "layout.r49"
        put = service.send("PUT", SENSORS, sensors(tmp_path), If_Match=headers["ETag"])
        assert put[0] == 204
        service.source.show()
        wait_for(lambda: set(service.loop.latest().l1) == {"s1"})


def test_with_only_the_reference_image_saved_there_is_no_archive_and_a_second_create_works(
    tmp_path: Path, folder: Path
) -> None:
    with serving(folder, "layout.r49") as service:
        assert service.put_new("/live/archive/old.png", b"old")[0] == 204
        status, _, body = service.send("GET", MANIFEST)
        assert (status, json.loads(body)) == (404, {"error": "archive/none"})
        assert service.loop.archive is None
        assert service.create(manifest(tmp_path))[0] == 204
        assert files_in(folder) == CREATED


def test_with_an_archive_a_manifest_saved_as_new_is_412_and_changes_nothing(
    tmp_path: Path, folder: Path
) -> None:
    with serving(folder, "layout.r49") as service:
        assert service.create(manifest(tmp_path))[0] == 204
        before = (folder / "layout.r49" / "manifest.json").read_bytes()
        assert service.put_new(MANIFEST, manifest(tmp_path, id="other"))[0] == 412
        assert service.put_new(REFERENCE, b"other")[0] == 412
        assert (folder / "layout.r49" / "manifest.json").read_bytes() == before
        assert files_in(folder) == CREATED


def test_a_create_where_an_archive_was_opened_is_412(tmp_path: Path, folder: Path) -> None:
    write_archive(folder / "layout.r49", ONE_SENSOR)
    with serving(folder, "layout.r49", opened="layout.r49") as service:
        assert service.put_new(MANIFEST, manifest(tmp_path))[0] == 412


@pytest.mark.parametrize("reference", ["photo.jpg", ".hidden.png"])
def test_a_manifest_that_names_an_image_not_saved_is_422_and_makes_no_archive(
    tmp_path: Path, folder: Path, reference: str
) -> None:
    with serving(folder, "layout.r49") as service:
        assert service.put_new(REFERENCE, b"reference")[0] == 204
        status, headers, answer = service.put_new(MANIFEST, manifest(tmp_path, reference=reference))
        assert (status, json.loads(answer)) == (422, {"error": "images/missing"})
        assert headers["Content-Type"] == "application/json"
        assert service.loop.archive is None
        assert not (folder / "layout.r49").exists()


def test_a_manifest_with_no_image_saved_is_422(tmp_path: Path, folder: Path) -> None:
    with serving(folder, "layout.r49") as service:
        status, _, answer = service.put_new(MANIFEST, manifest(tmp_path))
        assert (status, json.loads(answer)) == (422, {"error": "images/missing"})
        assert files_in(folder) == set()


def test_a_create_into_a_railroad_with_no_archive_uses_its_name(
    tmp_path: Path, folder: Path
) -> None:
    with serving(folder, "{railroad}.r49") as service:
        service.railroad[0] = "Riverton"
        assert service.create(manifest(tmp_path))[0] == 204
        assert service.loop.archive == folder / "Riverton.r49"
        assert (folder / "Riverton.r49" / "manifest.json").is_file()


def test_with_no_railroad_loaded_a_create_is_409(tmp_path: Path, folder: Path) -> None:
    with serving(folder, "{railroad}.r49") as service:
        assert service.put_new(REFERENCE, b"reference")[0] == 409
        assert service.put_new(MANIFEST, manifest(tmp_path))[0] == 409
        assert files_in(folder) == set()


@pytest.mark.parametrize("name", ["images/photo.jpg", "first.png.json", "sensors.json"])
def test_a_create_takes_no_file_but_the_reference_image_and_the_manifest(
    folder: Path, name: str
) -> None:
    with serving(folder, "layout.r49") as service:
        assert service.put_new(f"/live/archive/{name}", b"{}")[0] == 409
        assert files_in(folder) == set()


def test_of_two_creates_at_once_one_succeeds(tmp_path: Path, folder: Path) -> None:
    body = manifest(tmp_path)
    with serving(folder, "layout.r49") as service:
        assert service.put_new(REFERENCE, b"reference")[0] == 204
        barrier = threading.Barrier(2)
        statuses: list[int] = []

        def create() -> None:
            barrier.wait()
            statuses.append(service.put_new(MANIFEST, body)[0])

        threads = [threading.Thread(target=create) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert sorted(statuses) == [204, 412]
        assert files_in(folder) == CREATED


def test_with_no_archive_a_save_with_no_if_none_match_star_is_428(
    tmp_path: Path, folder: Path
) -> None:
    with serving(folder, "layout.r49") as service:
        assert service.send("PUT", MANIFEST, manifest(tmp_path))[0] == 428
        for other in ('"x"', "W/*", "*, *"):
            assert service.send("PUT", MANIFEST, b"{}", If_None_Match=other)[0] == 428
        assert service.send("PUT", MANIFEST, b"{}", If_Match='"x"')[0] == 412
        assert files_in(folder) == set()


@pytest.mark.parametrize(
    ("origin", "status"),
    [("http://elsewhere.example:8000", 403), ("null", 403), ("http://localhost:5173", 204)],
)
def test_the_origin_rule_holds_for_a_create(folder: Path, origin: str, status: int) -> None:
    with serving(folder, "layout.r49") as service:
        headers = {"Host": "layout.example:8000", "Origin": origin}
        assert service.put_new(REFERENCE, b"reference", **headers)[0] == status


@pytest.mark.parametrize(("exists", "status"), [(False, b"411"), (True, b"412")])
def test_a_create_with_no_content_length_is_411_after_the_412(
    folder: Path, exists: bool, status: bytes
) -> None:
    if exists:
        write_archive(folder / "layout.r49", ONE_SENSOR)
    before = files_in(folder)
    head = f"PUT {MANIFEST} HTTP/1.1\r\nHost: test\r\nIf-None-Match: *\r\n"
    head += "Transfer-Encoding: chunked\r\n\r\n"
    with serving(folder, "layout.r49") as service:
        with socket.create_connection(("127.0.0.1", service.server.port), timeout=10) as sock:
            sock.sendall(head.encode())
            answer = b""
            while chunk := sock.recv(65536):
                answer += chunk
    assert answer.startswith(b"HTTP/1.1 " + status + b" ")
    assert files_in(folder) == before


@pytest.fixture
def read_only(folder: Path) -> Iterator[Path]:
    if os.geteuid() == 0:
        pytest.skip("root writes to a read-only folder")
    folder.chmod(0o555)
    yield folder
    folder.chmod(0o755)  # So that pytest can clean it up.


def test_with_a_folder_that_cannot_be_written_a_create_is_405(read_only: Path) -> None:
    with serving(read_only, "layout.r49") as service:
        status, headers, _ = service.put_new(
            REFERENCE, b"reference", Origin="http://elsewhere.example"
        )
        assert (status, headers["Allow"]) == (405, "GET")


def test_with_no_folder_a_create_is_405(tmp_path: Path) -> None:
    with serving(tmp_path / "absent", "layout.r49") as service:
        assert service.put_new(REFERENCE, b"reference")[0] == 405


def test_a_service_given_no_archive_path_offers_no_create(tmp_path: Path) -> None:
    with running(L1Loop(L1Settings(None), FakeSource(), FakeScorer({}))) as loop:
        server = LiveServer(ServerSettings(port=0), loop)
        server.start()
        try:
            service = Service(server, loop, FakeSource(), tmp_path)
            assert service.put_new(REFERENCE, b"reference")[0] == 405
        finally:
            server.stop()


@pytest.mark.parametrize(
    ("replaced", "rule"),
    [({"version": 4}, "manifest/version"), ({"surprise": 1}, "manifest/unknown-key")],
)
def test_a_refused_manifest_is_422_with_its_rule_and_makes_no_archive(
    tmp_path: Path, folder: Path, replaced: dict[str, object], rule: str
) -> None:
    with serving(folder, "layout.r49") as service:
        assert service.put_new(REFERENCE, b"reference")[0] == 204
        status, _, answer = service.put_new(MANIFEST, manifest(tmp_path, **replaced))
        assert (status, json.loads(answer)) == (422, {"error": rule})
        assert not (folder / "layout.r49").exists()
        assert service.loop.archive is None


def test_the_checks_come_in_their_order(folder: Path) -> None:
    with serving(folder, "{railroad}.r49") as service:
        foreign = "http://elsewhere.example"
        assert service.put_new(MANIFEST, b"x", Origin=foreign)[0] == 403
        assert service.send("PUT", MANIFEST, b"x")[0] == 428
        assert service.put_new(MANIFEST, b"x")[0] == 409
        service.railroad[0] = "Riverton"
        assert service.put_new("/live/archive/.hidden.png", b"x")[0] == 404
        write_archive(folder / "Riverton.r49", ONE_SENSOR)
        assert service.put_new(MANIFEST, b"x")[0] == 412


@pytest.mark.parametrize("target", ["fsync", "rename"])
def test_a_failed_create_is_500_and_makes_no_archive(
    tmp_path: Path, folder: Path, monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    def fail(*_: object) -> None:
        raise OSError("no space left")

    with serving(folder, "layout.r49") as service:
        assert service.put_new(REFERENCE, b"reference")[0] == 204
        with monkeypatch.context() as patch:
            patch.setattr(os, target, fail)
            assert service.put_new(MANIFEST, manifest(tmp_path))[0] == 500
        assert not (folder / "layout.r49").exists()
        assert service.loop.archive is None


def test_a_body_cut_short_creates_nothing(tmp_path: Path, folder: Path) -> None:
    with serving(folder, "layout.r49") as service:
        assert service.put_new(REFERENCE, b"reference")[0] == 204
        connection = http.client.HTTPConnection("127.0.0.1", service.server.port, timeout=10)
        connection.putrequest("PUT", MANIFEST)
        connection.putheader("If-None-Match", "*")
        connection.putheader("Content-Length", "100000")
        connection.endheaders(manifest(tmp_path)[:50])
        connection.close()
        wait_for(lambda: service.put_new(MANIFEST, manifest(tmp_path))[0] == 204)
    assert files_in(folder) == CREATED


@pytest.mark.parametrize("name", ["layout.r49", "{railroad}.r49"])
def test_the_checker_with_save_passes_with_no_archive_and_creates_nothing(
    folder: Path, name: str
) -> None:
    with serving(folder, name, after_wait=0.1, comment_every=0.05) as service:
        frame = service.source.show()
        wait_for(lambda: service.loop.latest().frame == frame)
        assert checked(service) == []
    assert files_in(folder) == set()


def test_the_checker_with_save_passes_on_a_created_archive(tmp_path: Path, folder: Path) -> None:
    with serving(folder, "{railroad}.r49", after_wait=0.1, comment_every=0.05) as service:
        service.railroad[0] = "Riverton"
        assert service.create(manifest(tmp_path))[0] == 204
        frame = service.source.show()
        wait_for(lambda: service.loop.latest().frame == frame)
        assert checked(service) == []


def checked(service: Service) -> list[Failure]:
    """The checker's failures, with saving. It waits 5 s for an answer, as ``wait_for`` does, and
    reads ``events``, which has no sensor here, for 0.5 s."""
    base = f"http://127.0.0.1:{service.server.port}/live"
    return check(base, timeout=5, save=True, events_for=0.5)
