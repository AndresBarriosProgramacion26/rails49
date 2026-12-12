"""Saving back to a folder archive, over real HTTP, on the real L1 loop with a fake source."""

import hashlib
import http.client
import json
import os
import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import r49
from fake_l1 import FakeScorer, FakeSource, picture, running, wait_for, write_archive

from occupancy_service.drift import Alignment, DriftReading
from occupancy_service.l1 import L1Loop, L1Settings
from occupancy_service.live_check import check
from occupancy_service.server import LiveServer, ServerSettings

ONE_SENSOR = {"s1": (160.0, 120.0)}
MANIFEST = "/live/archive/manifest.json"
PHOTO = "/live/archive/images/photo.jpg"
LABELS = "/live/archive/images/photo.jpg.json"
SENSORS = "/live/archive/sensors.json"
FIXTURE_FILES = {"manifest.json", "sensors.json", "first.png", "images/photo.jpg"}


@dataclass
class Service:
    server: LiveServer
    loop: L1Loop
    source: FakeSource
    folder: Path

    def send(
        self, method: str, path: str, body: bytes | None = None, **headers: str
    ) -> tuple[int, http.client.HTTPMessage, bytes]:
        """One request on its own connection. ``If_Match`` stands for the ``If-Match`` header."""
        connection = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=10)
        try:
            connection.request(
                method,
                path,
                body,
                {key.replace("_", "-"): value for key, value in headers.items()},
            )
            response = connection.getresponse()
            return response.status, response.headers, response.read()
        finally:
            connection.close()

    def etag(self) -> str:
        status, headers, _ = self.send("GET", MANIFEST)
        assert status == 200
        return headers["ETag"]

    def manifest(self) -> dict[str, Any]:
        return json.loads((self.folder / "manifest.json").read_bytes())

    def put_manifest(self, manifest: dict[str, Any]) -> tuple[int, http.client.HTTPMessage, bytes]:
        return self.send("PUT", MANIFEST, json.dumps(manifest).encode(), If_Match=self.etag())

    def refusal(self, manifest: dict[str, Any]) -> tuple[int, Any]:
        status, _, body = self.put_manifest(manifest)
        return status, json.loads(body)["error"] if body else None

    def served(self) -> Any:
        """Show a new frame, and wait for the result of it."""
        frame = self.source.show()
        wait_for(lambda: self.loop.latest().frame == frame)
        return self.loop.latest()


@contextmanager
def serving(
    archive: Path, scores: dict[str, float] | None = None, **settings: Any
) -> Iterator[Service]:
    source = FakeSource()
    scorer = FakeScorer(scores if scores is not None else {"s1": 0.9})
    with running(L1Loop(L1Settings(archive, **settings), source, scorer)) as loop:
        server = LiveServer(ServerSettings(port=0), loop)
        server.start()
        try:
            yield Service(server, loop, source, archive)
        finally:
            server.stop()


@pytest.fixture
def service(tmp_path: Path) -> Iterator[Service]:
    folder = write_archive(tmp_path / "archive", ONE_SENSOR)
    (folder / "first.png").write_bytes(b"reference bytes")
    (folder / "images").mkdir()
    (folder / "images" / "photo.jpg").write_bytes(b"photo bytes")
    with serving(folder) as running_service:
        yield running_service


def files_in(folder: Path) -> set[str]:
    """Every file there is, dot names too, as a reader of the archive would not show them."""
    return {path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()}


def test_the_manifest_has_a_strong_etag_of_its_bytes(service: Service) -> None:
    digest = hashlib.sha256((service.folder / "manifest.json").read_bytes()).hexdigest()
    assert service.etag() == f'"{digest}"'


def test_only_the_manifest_has_an_etag(service: Service) -> None:
    assert service.send("GET", PHOTO)[1]["ETag"] is None


def test_a_pages_sequence_leaves_a_folder_with_no_image_mismatches(service: Service) -> None:
    new_image = "/live/archive/images/new%20folder/photo%202.jpg"
    assert service.send("PUT", new_image, b"new", If_Match=service.etag())[0] == 204
    assert (service.folder / "images/new folder/photo 2.jpg").read_bytes() == b"new"
    labels = json.dumps({"labeled_complete": True}).encode()
    status = service.send("PUT", f"{new_image}.json", labels, If_Match=service.etag())[0]
    assert status == 204

    manifest = service.manifest()
    manifest["layout"]["name"] = "renamed"
    status, headers, _ = service.put_manifest(manifest)
    assert status == 204
    assert headers["ETag"] == service.etag()

    assert service.send("DELETE", PHOTO, If_Match=service.etag())[0] == 204
    assert not (service.folder / "images/photo.jpg").exists()

    archive = r49.load(service.folder)
    assert archive.image_mismatches() == []
    assert files_in(service.folder) == {
        "manifest.json",
        "sensors.json",
        "first.png",
        "images/new folder/photo 2.jpg",
        "images/new folder/photo 2.jpg.json",
    }
    assert [image.labeled_complete for image in archive.images] == [False, True]


def listed(service: Service) -> dict[str, tuple[int, str]]:
    """The list route's answer, by path. A request from ``send`` carries no ``Origin``."""
    status, _, body = service.send("GET", "/live/archive/")
    assert status == 200
    return {f["path"]: (f["size"], f["sha256"]) for f in json.loads(body)["files"]}


def test_after_a_save_the_list_holds_the_image_and_its_label_file_and_after_a_delete_neither(
    service: Service,
) -> None:
    new = "/live/archive/images/new.jpg"
    labels = json.dumps({"labeled_complete": True}).encode()
    assert service.send("PUT", new, b"new", If_Match=service.etag())[0] == 204
    assert service.send("PUT", f"{new}.json", labels, If_Match=service.etag())[0] == 204
    files = listed(service)
    assert files["images/new.jpg"] == (3, hashlib.sha256(b"new").hexdigest())
    assert files["images/new.jpg.json"] == (len(labels), hashlib.sha256(labels).hexdigest())

    assert service.send("DELETE", f"{new}.json", If_Match=service.etag())[0] == 204
    assert service.send("DELETE", new, If_Match=service.etag())[0] == 204
    assert set(listed(service)) == FIXTURE_FILES


def test_with_no_origin_a_client_lists_reads_and_deletes_an_image(service: Service) -> None:
    files = listed(service)
    assert files["images/photo.jpg"] == (11, hashlib.sha256(b"photo bytes").hexdigest())
    status, _, body = service.send("GET", "/live/archive/images/photo.jpg")
    assert (status, body) == (200, b"photo bytes")
    assert service.send("DELETE", PHOTO, If_Match=service.etag())[0] == 204
    assert "images/photo.jpg" not in listed(service)


def test_an_image_already_there_is_replaced(service: Service) -> None:
    assert service.send("PUT", PHOTO, b"again", If_Match=service.etag())[0] == 204
    assert (service.folder / "images/photo.jpg").read_bytes() == b"again"


def test_an_image_saved_under_images_lands_there_and_is_served(service: Service) -> None:
    path = "/live/archive/images/nested/new.jpg"
    assert service.send("PUT", path, b"new", If_Match=service.etag())[0] == 204
    assert (service.folder / "images/nested/new.jpg").read_bytes() == b"new"
    status, _, body = service.send("GET", path)
    assert (status, body) == (200, b"new")


@pytest.mark.parametrize("name", ["photo.jpg", "first.jpg", "other.json", "photo.jpg.json"])
def test_a_file_at_the_root_that_is_not_the_reference_images_is_409(
    service: Service, name: str
) -> None:
    before = files_in(service.folder)
    status = service.send("PUT", f"/live/archive/{name}", b"{}", If_Match=service.etag())[0]
    assert status == 409
    assert files_in(service.folder) == before


def test_the_reference_image_and_its_label_file_are_saved_at_the_root(service: Service) -> None:
    labels = json.dumps({"labels": []}).encode()
    same = b"reference bytes"
    assert service.send("PUT", "/live/archive/first.png", same, If_Match=service.etag())[0] == 204
    status = service.send("PUT", "/live/archive/first.png.json", labels, If_Match=service.etag())[0]
    assert status == 204
    assert (service.folder / "first.png").read_bytes() == same
    assert (service.folder / "first.png.json").read_bytes() == labels


def test_a_save_of_the_reference_image_with_other_bytes_is_422(service: Service) -> None:
    reference = "/live/archive/first.png"
    status, _, body = service.send("PUT", reference, b"new", If_Match=service.etag())
    assert (status, json.loads(body)) == (422, {"error": "layout/same-id"})
    assert (service.folder / "first.png").read_bytes() == b"reference bytes"


LAYOUT_CHANGES = {
    "calibration": lambda m: m["layout"]["calibration"]["points"][1]["px"].update(x=120),
    "tracks": lambda m: m["layout"]["tracks"][0]["nodes"][0].update(y=130),
    "scale": lambda m: m["layout"].update(scale="N"),
    "resolution": lambda m: m["camera"]["resolution"].update(width=640),
    "reference image": lambda m: m.update(reference="second.png"),
}


def changed(service: Service, what: str) -> dict[str, Any]:
    """The manifest on disk, with ``what`` changed. A second image at the root stands by for a new
    reference image."""
    (service.folder / "second.png").write_bytes(b"second reference")
    manifest = service.manifest()
    LAYOUT_CHANGES[what](manifest)
    return manifest


@pytest.mark.parametrize("what", LAYOUT_CHANGES)
def test_a_layout_change_under_the_same_id_is_422_and_leaves_the_manifest(
    service: Service, what: str
) -> None:
    manifest = changed(service, what)
    before = (service.folder / "manifest.json").read_bytes()
    assert service.refusal(manifest) == (422, "layout/same-id")
    assert (service.folder / "manifest.json").read_bytes() == before


@pytest.mark.parametrize("what", LAYOUT_CHANGES)
def test_a_layout_change_under_a_new_id_is_accepted_and_keeps_the_folder(
    service: Service, what: str
) -> None:
    manifest = changed(service, what) | {"id": "archive-2"}
    before = {name: (service.folder / name).read_bytes() for name in files_in(service.folder)}
    assert service.put_manifest(manifest)[0] == 204
    assert service.manifest() == manifest
    after = {name: (service.folder / name).read_bytes() for name in files_in(service.folder)}
    assert after == before | {"manifest.json": after["manifest.json"]}
    assert service.loop.archive == service.folder
    assert service.served().archive_id == "archive-2"


@pytest.mark.parametrize("key", ["name", "description", "contact"])
def test_a_changed_name_description_or_contact_under_the_same_id_is_accepted(
    service: Service, key: str
) -> None:
    manifest = service.manifest()
    manifest["layout"][key] = "changed"
    assert service.put_manifest(manifest)[0] == 204
    assert service.manifest() == manifest


def test_a_sensors_file_with_a_moved_sensor_is_accepted_under_the_same_id(
    service: Service,
) -> None:
    sensors = json.dumps({"sensors": [{"id": "s1", "x": 200.0, "y": 120.0}]}).encode()
    assert service.send("PUT", SENSORS, sensors, If_Match=service.etag())[0] == 204
    assert (service.folder / "sensors.json").read_bytes() == sensors
    assert service.manifest()["id"] == "archive-1"


def test_a_label_file_is_saved_and_deleted(service: Service) -> None:
    labels = json.dumps({"labeled_complete": True}).encode()
    assert service.send("PUT", LABELS, labels, If_Match=service.etag())[0] == 204
    assert r49.load(service.folder).images[1].labeled_complete
    assert service.send("DELETE", LABELS, If_Match=service.etag())[0] == 204
    assert not (service.folder / "images/photo.jpg.json").exists()


@pytest.mark.parametrize("method", ["PUT", "DELETE"])
def test_a_label_file_write_from_an_older_copy_or_another_origin_is_refused(
    service: Service, method: str
) -> None:
    (service.folder / "images/photo.jpg.json").write_text("{}")
    body = b'{"labeled_complete": true}' if method == "PUT" else None
    assert service.send(method, LABELS, body, If_Match='"stale"')[0] == 412
    foreign = {"Origin": "http://elsewhere.example", "If_Match": service.etag()}
    assert service.send(method, LABELS, body, **foreign)[0] == 403
    assert (service.folder / "images/photo.jpg.json").read_text() == "{}"


@pytest.mark.parametrize(
    ("path", "body", "rule"),
    [
        (LABELS, b"not json", "manifest/not-json"),
        (LABELS, b'{"surprise": 1}', "manifest/unknown-key"),
        (SENSORS, b'{"sensors": "many"}', "manifest/schema"),
        (
            SENSORS,
            b'{"sensors": [{"id": "a", "x": 1, "y": 2}, {"id": "a", "x": 3, "y": 4}]}',
            "manifest/duplicate-id",
        ),
    ],
)
def test_a_label_file_or_sensors_file_the_reader_refuses_is_422_with_its_rule(
    service: Service, path: str, body: bytes, rule: str
) -> None:
    before = files_in(service.folder)
    sensors = (service.folder / "sensors.json").read_bytes()
    status, _, answer = service.send("PUT", path, body, If_Match=service.etag())
    assert (status, json.loads(answer)) == (422, {"error": rule})
    assert files_in(service.folder) == before
    assert (service.folder / "sensors.json").read_bytes() == sensors


def test_a_refused_write_answers_on_a_connection_that_stays_usable(service: Service) -> None:
    connection = http.client.HTTPConnection("127.0.0.1", service.server.port, timeout=10)
    connection.request("PUT", PHOTO, b"x" * 200_000, {"If-Match": '"stale"'})
    response = connection.getresponse()
    assert response.status == 412
    response.read()
    connection.request("GET", PHOTO)
    assert connection.getresponse().read() == b"photo bytes"
    connection.close()


@pytest.mark.parametrize(
    ("method", "path"),
    [("PUT", PHOTO), ("PUT", MANIFEST), ("DELETE", PHOTO), ("DELETE", MANIFEST)],
)
def test_a_write_with_no_if_match_is_428_and_any_other_value_412(
    service: Service, method: str, path: str
) -> None:
    before = files_in(service.folder)
    body = b"x" if method == "PUT" else None
    assert service.send(method, path, body)[0] == 428
    for stale in ('"stale"', "*", f"W/{service.etag()}", service.etag().strip('"')):
        assert service.send(method, path, body, If_Match=stale)[0] == 412
    assert files_in(service.folder) == before
    assert (service.folder / "images/photo.jpg").read_bytes() == b"photo bytes"


def test_a_save_based_on_an_older_copy_is_refused(service: Service) -> None:
    old = service.etag()
    manifest = service.manifest()
    manifest["layout"]["name"] = "renamed"
    assert service.put_manifest(manifest)[0] == 204
    assert service.send("PUT", PHOTO, b"x", If_Match=old)[0] == 412
    assert service.send("DELETE", PHOTO, If_Match=old)[0] == 412


def test_a_hand_edit_refuses_a_page_holding_the_earlier_copy_and_waits_for_a_restart(
    service: Service,
) -> None:
    old = service.etag()
    write_archive(service.folder, {"hand": (160.0, 120.0)}, id="hand-edit")
    assert service.send("PUT", PHOTO, b"x", If_Match=old)[0] == 412
    assert set(service.served().l1) == {"s1"}


@pytest.mark.parametrize(
    "path",
    [
        "/live/archive/../outside.jpg",
        "/live/archive/%2e%2e/outside.jpg",
        "/live/archive/nested/%2E%2E%2F%2E%2E%2Foutside.jpg",
        "/live/archive//abs.jpg",
        "/live/archive/nested//x.jpg",
        "/live/archive/",
        "/live/archive/nested/",
        "/live/archive/.hidden",
        "/live/archive/%2ehidden",
        "/live/archive/.git/config",
        "/live/archive/nested/.hidden/x.jpg",
        "/live/archive/images/photo.jpg%00",
    ],
)
@pytest.mark.parametrize("method", ["PUT", "DELETE"])
def test_a_name_refused_or_with_a_dot_segment_is_404(
    service: Service, method: str, path: str
) -> None:
    before = files_in(service.folder.parent)
    body = b"x" if method == "PUT" else None
    assert service.send(method, path, body, If_Match=service.etag())[0] == 404
    assert files_in(service.folder.parent) == before


def test_outside_the_archive_a_write_is_404(service: Service) -> None:
    for path in ("/live/latest", "/live/nothing", "/archive/photo.jpg"):
        assert service.send("PUT", path, b"x", If_Match=service.etag())[0] == 404


@pytest.mark.parametrize(("method", "path"), [("PUT", PHOTO), ("PUT", MANIFEST), ("DELETE", PHOTO)])
def test_a_body_with_no_content_length_is_411(service: Service, method: str, path: str) -> None:
    head = f"{method} {path} HTTP/1.1\r\nHost: test\r\nIf-Match: {service.etag()}\r\n"
    head += "Transfer-Encoding: chunked\r\n\r\n"
    # Only the head: the answer closes the connection, as the end of such a body cannot be told.
    with socket.create_connection(("127.0.0.1", service.server.port), timeout=10) as connection:
        connection.sendall(head.encode())
        answer = b""
        while chunk := connection.recv(65536):
            answer += chunk
    assert answer.startswith(b"HTTP/1.1 411 ")
    assert b"\r\nConnection: close\r\n" in answer
    assert (service.folder / "images/photo.jpg").read_bytes() == b"photo bytes"


@pytest.mark.parametrize("length", ["-1", "many", "1_0"])
def test_a_content_length_that_is_no_length_is_411(service: Service, length: str) -> None:
    status, _, _ = service.send("PUT", PHOTO, None, If_Match=service.etag(), Content_Length=length)
    assert status == 411


def test_a_delete_with_no_body_and_no_content_length_is_carried_out(service: Service) -> None:
    status, _, _ = service.send("DELETE", PHOTO, If_Match=service.etag())
    assert status == 204
    assert not (service.folder / "images/photo.jpg").exists()


def test_a_folder_in_the_way_of_an_image_is_409(service: Service) -> None:
    (service.folder / "images" / "nested").mkdir()
    (service.folder / "images" / "nested" / "photo.jpg").write_bytes(b"nested")
    before = files_in(service.folder)
    nested = "/live/archive/images/nested"
    assert service.send("PUT", nested, b"x", If_Match=service.etag())[0] == 409
    assert service.send("PUT", f"{PHOTO}/x", b"x", If_Match=service.etag())[0] == 409
    assert files_in(service.folder) == before


@pytest.mark.parametrize(
    ("change", "rule"),
    [
        ({"version": 3}, "manifest/version"),
        ({"surprise": 1}, "manifest/unknown-key"),
        ({"layout": "no"}, "manifest/schema"),
        ({"reference": "../up.jpg"}, "manifest/filename"),
        ({"reference": "not-there.jpg"}, "images/missing"),
        ({"reference": ".hidden.jpg"}, "images/missing"),
    ],
)
def test_a_manifest_that_is_refused_is_422_with_its_rule(
    service: Service, change: dict[str, Any], rule: str
) -> None:
    (service.folder / ".hidden.jpg").write_bytes(b"a reader ignores this")
    before = (service.folder / "manifest.json").read_bytes()
    status, error = service.refusal(service.manifest() | change)
    assert (status, error) == (422, rule)
    assert (service.folder / "manifest.json").read_bytes() == before


def test_a_manifest_that_is_not_json_is_422(service: Service) -> None:
    status, headers, body = service.send("PUT", MANIFEST, b"not json", If_Match=service.etag())
    assert (status, json.loads(body)) == (422, {"error": "manifest/not-json"})
    assert headers["Content-Type"] == "application/json"


def test_a_manifest_that_drops_its_id_is_422(service: Service) -> None:
    manifest = service.manifest()
    del manifest["id"]
    assert service.refusal(manifest) == (422, "manifest/schema")


def test_the_reference_image_or_the_manifest_cannot_be_deleted_and_an_absent_file_is_404(
    service: Service,
) -> None:
    reference = "/live/archive/first.png"
    assert service.send("DELETE", reference, If_Match=service.etag())[0] == 409
    assert service.send("DELETE", MANIFEST, If_Match=service.etag())[0] == 409
    assert (service.folder / "first.png").exists()
    assert (service.folder / "manifest.json").exists()

    absent = "/live/archive/not-there.jpg"
    assert service.send("DELETE", absent, If_Match=service.etag())[0] == 404


def test_a_folder_is_not_a_file_to_delete(service: Service) -> None:
    (service.folder / "images" / "nested").mkdir()
    nested = "/live/archive/images/nested"
    assert service.send("DELETE", nested, If_Match=service.etag())[0] == 404
    assert (service.folder / "images" / "nested").is_dir()


def save_at_once(service: Service, etag: str, bodies: list[bytes]) -> list[int]:
    """The statuses of saving each of ``bodies`` from ``etag``, all at one moment."""
    barrier = threading.Barrier(len(bodies))
    statuses: list[int] = []

    def save(body: bytes) -> None:
        barrier.wait()
        statuses.append(service.send("PUT", MANIFEST, body, If_Match=etag)[0])

    threads = [threading.Thread(target=save, args=(body,)) for body in bodies]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return statuses


def test_of_two_saves_from_one_copy_one_succeeds(service: Service) -> None:
    for round in range(5):
        bodies = [
            json.dumps(
                service.manifest()
                | {"layout": service.manifest()["layout"] | {"name": f"{who} {round}"}}
            ).encode()
            for who in ("one", "two")
        ]
        assert sorted(save_at_once(service, service.etag(), bodies)) == [204, 412]


@pytest.mark.parametrize("target", ["fsync", "replace"])
def test_a_failed_manifest_write_leaves_the_old_manifest_and_no_orphan(
    service: Service, monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    before = (service.folder / "manifest.json").read_bytes()
    manifest = service.manifest()
    manifest["layout"]["name"] = "renamed"
    etag = service.etag()

    def fail(*_: Any) -> None:
        raise OSError("no space left")

    with monkeypatch.context() as patch:
        patch.setattr(os, target, fail)
        status, _, _ = service.send("PUT", MANIFEST, json.dumps(manifest).encode(), If_Match=etag)

    assert status == 500
    assert (service.folder / "manifest.json").read_bytes() == before
    assert files_in(service.folder) == FIXTURE_FILES
    assert service.etag() == etag


@pytest.mark.parametrize("target", ["fsync", "replace"])
def test_a_failed_image_write_leaves_the_old_image(
    service: Service, monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    def fail(*_: Any) -> None:
        raise OSError("no space left")

    etag = service.etag()
    with monkeypatch.context() as patch:
        patch.setattr(os, target, fail)
        status, _, _ = service.send("PUT", PHOTO, b"new", If_Match=etag)

    assert status == 500
    assert (service.folder / "images/photo.jpg").read_bytes() == b"photo bytes"
    assert files_in(service.folder) == FIXTURE_FILES


def test_a_body_cut_short_stores_nothing(service: Service) -> None:
    connection = http.client.HTTPConnection("127.0.0.1", service.server.port, timeout=10)
    connection.putrequest("PUT", PHOTO)
    connection.putheader("If-Match", service.etag())
    connection.putheader("Content-Length", "100")
    connection.endheaders(b"short")
    connection.close()
    wait_for(lambda: files_in(service.folder) == FIXTURE_FILES)
    assert (service.folder / "images/photo.jpg").read_bytes() == b"photo bytes"


NAMED = "layout.example:8000"


@pytest.mark.parametrize(
    ("origin", "status"),
    [
        (f"http://{NAMED}", 204),
        (f"https://{NAMED}", 204),
        ("http://elsewhere.example:8000", 403),
        ("http://layout.example:9000", 403),
        ("http://layout.example.elsewhere.example:8000", 403),
        ("null", 403),
        ("http://[", 403),
        ("http://localhost:5173", 204),
        ("http://127.0.0.1:5173", 204),
        ("http://[::1]:5173", 204),
        (None, 204),
    ],
)
@pytest.mark.parametrize(("method", "path"), [("PUT", PHOTO), ("PUT", MANIFEST), ("DELETE", PHOTO)])
def test_the_origin_rule_on_a_named_host(
    service: Service, method: str, path: str, origin: str | None, status: int
) -> None:
    body = {
        ("PUT", PHOTO): b"new",
        ("PUT", MANIFEST): (service.folder / "manifest.json").read_bytes(),
    }.get((method, path))
    headers = {"Host": NAMED, "If_Match": service.etag()}
    if origin is not None:
        headers["Origin"] = origin
    before = (service.folder / "images/photo.jpg").read_bytes()
    assert service.send(method, path, body, **headers)[0] == status
    if status == 403:
        assert (service.folder / "images/photo.jpg").read_bytes() == before


@pytest.fixture
def read_only_folder(tmp_path: Path) -> Iterator[Path]:
    if os.geteuid() == 0:
        pytest.skip("root writes to a read-only folder")
    folder = write_archive(tmp_path / "archive", ONE_SENSOR)
    folder.chmod(0o555)
    yield folder
    folder.chmod(0o755)  # So that pytest can clean it up.


def test_with_no_way_to_write_there_is_no_etag_and_a_write_is_405(read_only_folder: Path) -> None:
    with serving(read_only_folder) as service:
        assert service.send("GET", MANIFEST)[1]["ETag"] is None
        for method, path in (("PUT", PHOTO), ("PUT", MANIFEST), ("DELETE", PHOTO)):
            status, headers, _ = service.send(method, path, b"x" if method == "PUT" else None)
            assert status == 405
            assert headers["Allow"] == "GET"


def test_the_loop_scores_the_sensors_of_the_sensors_file(tmp_path: Path) -> None:
    folder = write_archive(tmp_path / "archive", {"a": (160.0, 120.0), "b": (170.0, 120.0)})
    with serving(folder, {"a": 0.9, "b": 0.1}) as service:
        l1 = service.served().l1
    assert {id: entry.state for id, entry in l1.items()} == {"a": "occupied", "b": "clear"}


def test_with_no_sensors_file_no_sensor_is_scored(tmp_path: Path) -> None:
    folder = write_archive(tmp_path / "archive", None)
    with serving(folder) as service:
        assert service.served().l1 == {}


def test_after_a_save_of_the_sensors_file_the_next_result_has_the_new_sensors(
    tmp_path: Path,
) -> None:
    folder = write_archive(tmp_path / "archive", {"kept": (160.0, 120.0), "old": (170.0, 120.0)})
    with serving(folder, {"kept": 0.9, "old": 0.9, "new": 0.9}) as service:
        assert service.served().l1["kept"].state == "occupied"
        changes = service.loop.subscribe()

        sensors = {
            "sensors": [
                {"id": "kept", "x": 160.0, "y": 120.0},
                {"id": "new", "x": 180.0, "y": 120.0},
            ]
        }
        body = json.dumps(sensors).encode()
        status, headers, _ = service.send("PUT", SENSORS, body, If_Match=service.etag())
        assert (status, headers["ETag"]) == (204, None)

        result = service.served()
        assert set(result.l1) == {"kept", "new"}
        assert result.l1["kept"].state == "occupied"
        change = changes.get(5)
        assert change is not None and change.sensor == "new"
        assert changes.get(0.05) is None  # So no unknown for the sensor that stayed.


def test_after_a_save_of_one_sensor_more_the_next_result_scores_it(service: Service) -> None:
    assert set(service.served().l1) == {"s1"}
    sensors = {
        "sensors": [{"id": "s1", "x": 160.0, "y": 120.0}, {"id": "s2", "x": 170.0, "y": 120.0}]
    }
    body = json.dumps(sensors).encode()
    assert service.send("PUT", SENSORS, body, If_Match=service.etag())[0] == 204
    assert set(service.served().l1) == {"s1", "s2"}


def test_after_the_sensors_file_is_deleted_no_sensor_is_scored(service: Service) -> None:
    assert set(service.served().l1) == {"s1"}
    assert service.send("DELETE", SENSORS, If_Match=service.etag())[0] == 204
    assert not (service.folder / "sensors.json").exists()
    assert service.served().l1 == {}


def test_the_checker_with_save_passes_on_a_folder_and_leaves_it_as_it_was(
    service: Service,
) -> None:
    service.served()
    before = (service.folder / "manifest.json").read_bytes()
    base = f"http://127.0.0.1:{service.server.port}/live"
    assert check(base, timeout=5, save=True) == []
    assert (service.folder / "manifest.json").read_bytes() == before


def test_the_checker_with_save_passes_with_no_way_to_write(read_only_folder: Path) -> None:
    with serving(read_only_folder) as service:
        service.served()
        base = f"http://127.0.0.1:{service.server.port}/live"
        assert check(base, timeout=5, save=True) == []


def test_with_no_archive_a_write_is_405(tmp_path: Path) -> None:
    with serving(tmp_path / "nothing-here") as service:
        for method, path in (("PUT", PHOTO), ("PUT", MANIFEST), ("DELETE", PHOTO)):
            status, headers, _ = service.send(method, path, b"x" if method == "PUT" else None)
            assert status == 405
            assert headers["Allow"] == "GET"


REFERENCE = "/live/reference"


def multipart(manifest: bytes, image: bytes) -> tuple[bytes, str]:
    """A body as a browser's ``FormData`` sends it, with a ``manifest`` part and an ``image`` part,
    and its ``Content-Type``."""
    boundary = "----r49-test-boundary"
    parts = [
        ('name="manifest"', "application/json", manifest),
        ('name="image"; filename="blob"', "image/png", image),
    ]
    body = b"".join(
        f"--{boundary}\r\nContent-Disposition: form-data; {disposition}\r\n"
        f"Content-Type: {content_type}\r\n\r\n".encode() + content + b"\r\n"
        for disposition, content_type, content in parts
    )
    return body + f"--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


def new_reference(
    service: Service, manifest: dict[str, Any], image: bytes, **headers: str
) -> tuple[int, http.client.HTTPMessage, bytes]:
    body, content_type = multipart(json.dumps(manifest).encode(), image)
    headers = {"If_Match": service.etag(), "Content_Type": content_type, **headers}
    return service.send("POST", REFERENCE, body, **headers)


def with_new_reference(service: Service, name: str = "new.png") -> dict[str, Any]:
    return service.manifest() | {"id": "archive-2", "reference": name}


def test_a_new_reference_image_replaces_the_old_and_empties_images(service: Service) -> None:
    (service.folder / "first.png.json").write_text(json.dumps({"labels": []}))
    (service.folder / "images" / "photo.jpg.json").write_text(json.dumps({"labels": []}))
    sensors = (service.folder / "sensors.json").read_bytes()
    manifest = with_new_reference(service)

    status, headers, _ = new_reference(service, manifest, b"new reference")

    assert status == 204
    assert headers["ETag"] == service.etag()
    assert files_in(service.folder) == {"manifest.json", "sensors.json", "new.png"}
    assert (service.folder / "new.png").read_bytes() == b"new reference"
    assert service.manifest() == manifest
    assert (service.folder / "sensors.json").read_bytes() == sensors
    assert set(listed(service)) == {"manifest.json", "sensors.json", "new.png"}
    assert service.served().archive_id == "archive-2"


def test_the_next_drift_check_measures_against_the_new_reference_image(tmp_path: Path) -> None:
    folder = write_archive(tmp_path / "archive", ONE_SENSOR)
    (folder / "first.png").write_bytes(picture())
    # The test picture holds 8 blocks, fewer than the check needs by default.
    with serving(folder, drift_every=0.01, drift_min_blocks=4) as service:
        service.source.show(picture())
        new = with_new_reference(service)
        assert new_reference(service, new, picture(dx=20))[0] == 204

        def moved() -> Alignment | None:
            drift = service.loop.latest().drift
            if isinstance(drift, DriftReading) and isinstance(drift.fit, Alignment):
                return drift.fit if drift.fit.px > 10 else None
            return None

        assert wait_for(moved).homography[2] == pytest.approx(20, abs=0.5)


def contents(folder: Path) -> dict[str, bytes]:
    return {name: (folder / name).read_bytes() for name in files_in(folder)}


@pytest.mark.parametrize(
    ("change", "rule"),
    [
        ({"id": "archive-1"}, "layout/same-id"),
        ({"version": 4}, "manifest/version"),
        ({"reference": "images/new.png"}, "manifest/filename"),
        ({"reference": ".hidden.png"}, "images/missing"),
    ],
)
def test_a_new_reference_image_whose_manifest_is_refused_leaves_every_file(
    service: Service, change: dict[str, Any], rule: str
) -> None:
    before = contents(service.folder)
    status, _, body = new_reference(service, with_new_reference(service) | change, b"new")
    assert (status, json.loads(body)) == (422, {"error": rule})
    assert contents(service.folder) == before


def test_a_new_reference_image_with_a_stale_if_match_is_412_and_leaves_every_file(
    service: Service,
) -> None:
    before = contents(service.folder)
    status = new_reference(service, with_new_reference(service), b"new", If_Match='"stale"')[0]
    assert status == 412
    assert contents(service.folder) == before


@pytest.mark.parametrize(
    "headers",
    [
        {"If_Match": None},
        {"Origin": "http://elsewhere.example:8000"},
        {"Content_Type": "image/png"},
    ],
    ids=["no If-Match", "foreign Origin", "not multipart"],
)
def test_a_new_reference_image_that_is_refused_before_its_manifest_leaves_every_file(
    service: Service, headers: dict[str, str | None]
) -> None:
    before = contents(service.folder)
    body, content_type = multipart(json.dumps(with_new_reference(service)).encode(), b"new")
    sent = {"If_Match": service.etag(), "Content_Type": content_type, **headers}
    status = service.send(
        "POST", REFERENCE, body, **{key: value for key, value in sent.items() if value is not None}
    )[0]
    assert status in (403, 422, 428)
    assert contents(service.folder) == before


def test_a_new_reference_image_under_the_old_name_replaces_it_and_its_label_file(
    service: Service,
) -> None:
    (service.folder / "first.png.json").write_text(json.dumps({"labels": []}))
    assert new_reference(service, with_new_reference(service, "first.png"), b"new")[0] == 204
    assert files_in(service.folder) == {"manifest.json", "sensors.json", "first.png"}
    assert (service.folder / "first.png").read_bytes() == b"new"


@pytest.mark.parametrize(
    "fails", [1, 3, 4, 5], ids=["first move aside", "last move aside", "image", "manifest"]
)
def test_a_failed_new_reference_image_puts_every_file_back(
    service: Service, monkeypatch: pytest.MonkeyPatch, fails: int
) -> None:
    """The ``fails``-th rename fails. The first three move the old reference image, its label file
    and ``images/`` aside, the fourth puts the new image in place and the fifth the manifest."""
    (service.folder / "first.png.json").write_text(json.dumps({"labels": []}))
    before = contents(service.folder)
    calls = {"count": 0}
    rename, replace = os.rename, os.replace

    def counted(real: Any) -> Any:
        def call(*args: Any) -> None:
            calls["count"] += 1
            if calls["count"] == fails:
                raise OSError("no space left")
            real(*args)

        return call

    manifest, etag = with_new_reference(service), service.etag()
    with monkeypatch.context() as patch:
        patch.setattr(os, "rename", counted(rename))
        patch.setattr(os, "replace", counted(replace))
        status = new_reference(service, manifest, b"new", If_Match=etag)[0]

    assert status == 500
    assert contents(service.folder) == before
    assert service.etag() == etag
