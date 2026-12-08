"""``POST /live/align`` over real HTTP, on the real L1 loop with a fake source and scorer."""

import http.client
import io
import json
import socket
import zipfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import pytest
from fake_l1 import (
    HEIGHT,
    WIDTH,
    FakeChecks,
    FakeScorer,
    FakeSource,
    aligned,
    jpeg,
    picture,
    running,
    write_archive,
)
from PIL import Image

from occupancy_service.drift import Alignment, Check, Gray, Point
from occupancy_service.l1 import L1Loop, L1Settings
from occupancy_service.server import LiveServer, ServerSettings

ONE_SENSOR = {"s1": (160.0, 120.0)}
# The test picture holds 8 blocks, fewer than the check needs by default.
SETTINGS: dict[str, Any] = {"drift_min_blocks": 4}


@dataclass
class Service:
    server: LiveServer

    def align(
        self, body: bytes, path: str = "/live/align"
    ) -> tuple[int, http.client.HTTPMessage, bytes]:
        """One POST on its own connection."""
        connection = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=10)
        try:
            connection.request("POST", path, body, {"Content-Type": "image/jpeg"})
            response = connection.getresponse()
            return response.status, response.headers, response.read()
        finally:
            connection.close()

    def refusal(self, body: bytes) -> tuple[int, Any]:
        status, _, answer = self.align(body)
        return status, json.loads(answer)


@contextmanager
def serving(
    archive: Path | None,
    make_drift_check: Callable[[Gray, Sequence[Point]], Check] | None = None,
    **settings: Any,
) -> Iterator[Service]:
    loop = L1Loop(
        L1Settings(archive, **(SETTINGS | settings)),
        FakeSource(),
        FakeScorer({}),
        make_drift_check,
    )
    with running(loop):
        server = LiveServer(ServerSettings(port=0), loop)
        server.start()
        try:
            yield Service(server)
        finally:
            server.stop()


def with_first_image(folder: Path) -> Path:
    """A folder archive whose first image is the test picture."""
    write_archive(folder, ONE_SENSOR, images=[{"filename": "first.png"}])
    (folder / "first.png").write_bytes(picture())
    return folder


def pixels(image: bytes) -> npt.NDArray[np.int16]:
    with Image.open(io.BytesIO(image)) as opened:
        return np.asarray(opened.convert("RGB"), np.int16)


def test_a_frame_that_fits_comes_back_in_the_reference_images_pose(tmp_path: Path) -> None:
    frame = picture(dx=20, format="JPEG")
    with serving(with_first_image(tmp_path / "archive")) as service:
        status, headers, body = service.align(frame)

    assert status == 200
    assert headers["Content-Type"] == "image/jpeg"
    warped, seen = pixels(body), pixels(frame)
    assert warped.shape == seen.shape
    # The frame looks 20 pixels to the right of the reference image: its column 0 is the
    # reference's column 20, and the reference's first 20 columns are not in it.
    assert np.abs(warped[:, :19]).max() < 16
    assert np.abs(warped[:, 21:] - seen[:, 1:-20]).mean() < 8


def test_a_frame_comes_back_at_its_own_size_when_the_reference_image_is_another(
    tmp_path: Path,
) -> None:
    # The reference image is the test picture at twice its size, so the frame, the picture
    # itself, is already in the reference image's pose.
    folder = tmp_path / "archive"
    write_archive(folder, ONE_SENSOR, images=[{"filename": "first.png"}])
    with Image.open(io.BytesIO(picture())) as opened:
        opened.resize((2 * WIDTH, 2 * HEIGHT), Image.Resampling.BILINEAR).save(folder / "first.png")
    frame = picture(format="JPEG")
    with serving(folder) as service:
        status, _, body = service.align(frame)

    assert status == 200
    warped, seen = pixels(body), pixels(frame)
    assert warped.shape == seen.shape
    assert np.abs(warped[2:-2, 2:-2] - seen[2:-2, 2:-2]).mean() < 8


def test_the_warp_puts_pixel_centres_at_whole_numbers(tmp_path: Path) -> None:
    # A frame at twice the reference's scale: the reference's pixel x is the frame's pixel 2x.
    # A round blob, centred at 108 in the frame and so at 54 in the reference. Put pixel edges at
    # whole numbers and it lands at 53.75.
    rows, columns = np.indices((HEIGHT, WIDTH))
    blob = 255 * np.exp(-((columns - 108) ** 2 + (rows - 108) ** 2) / (2 * 6**2))
    out = io.BytesIO()
    Image.fromarray(np.repeat(blob[..., None], 3, axis=2).astype(np.uint8)).save(
        out, "JPEG", quality=95
    )
    twice = Alignment((2.0, 0.0, 0.0, 0.0, 2.0, 0.0, 0.0, 0.0, 1.0), 0.0, 0.0, (WIDTH, HEIGHT))
    with serving(with_first_image(tmp_path / "archive"), FakeChecks(twice)) as service:
        status, _, body = service.align(out.getvalue())

    assert status == 200
    weight = pixels(body)[..., 1].astype(np.float64)
    assert (weight * columns).sum() / weight.sum() == pytest.approx(54, abs=0.1)
    assert (weight * rows).sum() / weight.sum() == pytest.approx(54, abs=0.1)


def no_archive(tmp_path: Path) -> tuple[Path | None, dict[str, Any]]:
    return None, {}


def no_first_image(tmp_path: Path) -> tuple[Path | None, dict[str, Any]]:
    return write_archive(tmp_path / "archive", ONE_SENSOR), {}


def dpt_unresolved(tmp_path: Path) -> tuple[Path | None, dict[str, Any]]:
    folder = with_first_image(tmp_path / "archive")
    write_archive(folder, ONE_SENSOR, images=[{"filename": "first.png"}], calibration={})
    return folder, {}


def check_turned_off(tmp_path: Path) -> tuple[Path | None, dict[str, Any]]:
    return with_first_image(tmp_path / "archive"), {"drift_tolerance_g": None}


@pytest.mark.parametrize("nothing", [no_archive, no_first_image, dpt_unresolved, check_turned_off])
def test_with_nothing_to_measure_against_the_bytes_come_back_unchanged(
    tmp_path: Path, nothing: Callable[[Path], tuple[Path | None, dict[str, Any]]]
) -> None:
    archive, settings = nothing(tmp_path)
    frame = picture(dx=20, format="JPEG")
    with serving(archive, **settings) as service:
        status, headers, body = service.align(frame)

    assert (status, headers["Content-Type"], body) == (200, "image/jpeg", frame)


def test_a_failed_fit_is_refused_with_its_reason(tmp_path: Path) -> None:
    with serving(with_first_image(tmp_path / "archive")) as service:
        refusal = service.refusal(jpeg())

    assert refusal == (422, {"error": "drift", "reason": "too few usable blocks"})


def test_an_alignment_error_past_the_tolerance_is_refused(tmp_path: Path) -> None:
    # 0.25 G at DPT 16.494 is 4.12 pixels.
    archive = with_first_image(tmp_path / "archive")
    with serving(archive, FakeChecks(aligned(dx=3, error_px=4.2))) as service:
        refusal = service.refusal(picture(dx=3, format="JPEG"))

    assert refusal == (
        422,
        {"error": "drift", "reason": "alignment error past the drift tolerance"},
    )


def test_an_alignment_error_at_the_tolerance_is_not_past_it(tmp_path: Path) -> None:
    archive = with_first_image(tmp_path / "archive")
    tolerance = 0.25 * 100 / (1435 / 87)  # 0.25 G at the test calibration's DPT.
    with serving(archive, FakeChecks(aligned(dx=3, error_px=tolerance))) as service:
        assert service.align(picture(dx=3, format="JPEG"))[0] == 200


@pytest.mark.parametrize(
    ("body", "rule"),
    [
        (b"no image", "frame/jpeg"),
        (jpeg()[:200], "frame/jpeg"),
        (picture(), "frame/jpeg"),
        (jpeg(WIDTH + 2, HEIGHT), "frame/size"),
    ],
    ids=["not an image", "cut short", "a PNG", "another size"],
)
def test_a_body_that_is_no_frame_at_the_cameras_resolution_is_refused(
    tmp_path: Path, body: bytes, rule: str
) -> None:
    with serving(with_first_image(tmp_path / "archive")) as service:
        assert service.refusal(body) == (422, {"error": rule})


def test_a_body_of_no_known_length_is_refused(tmp_path: Path) -> None:
    head = "POST /live/align HTTP/1.1\r\nHost: test\r\nTransfer-Encoding: chunked\r\n\r\n"
    # Only the head: the answer closes the connection, as the end of such a body cannot be told.
    with serving(with_first_image(tmp_path / "archive")) as service:
        with socket.create_connection(("127.0.0.1", service.server.port), timeout=10) as connection:
            connection.sendall(head.encode())
            answer = b""
            while chunk := connection.recv(65536):
                answer += chunk

    assert answer.startswith(b"HTTP/1.1 411 ")


def test_a_read_only_service_answers_it(tmp_path: Path) -> None:
    folder = with_first_image(tmp_path / "archive")
    zipped = tmp_path / "archive.r49"
    with zipfile.ZipFile(zipped, "w") as out:
        out.write(folder / "manifest.json", "manifest.json")
        out.write(folder / "first.png", "first.png")
    with serving(zipped) as service:
        status, _, body = service.align(picture(dx=20, format="JPEG"))

    assert status == 200
    assert np.abs(pixels(body)[:, :19]).max() < 16


def test_a_post_anywhere_else_is_a_404(tmp_path: Path) -> None:
    with serving(with_first_image(tmp_path / "archive")) as service:
        assert service.align(b"body", "/live/latest")[0] == 404
