"""Capture against a fake ``ffmpeg``: frames, and a camera that goes away and comes back. The
real ``ffmpeg``, where there is one, against a file and a local HTTP stream."""

import io
import os
import shutil
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
import r49
from fake_ffmpeg import (
    HANG,
    HEIGHT,
    WIDTH,
    FakeFfmpeg,
    exits,
    formats,
    install,
    install_file_input,
    noise_jpeg,
    send,
    stream,
)
from mjpeg_server import MjpegServer, serving
from PIL import Image

from occupancy_service import capture as capture_module
from occupancy_service.capture import Capture, CaptureSettings, Frame, Mode

DHT, SOS = 0xC4, 0xDA


@contextmanager
def capturing(fake: FakeFfmpeg, **settings: Any) -> Iterator[Capture]:
    """Capture from ``fake``, starting it again 0.1 s after it ends unless ``settings`` say."""
    capture = Capture(
        CaptureSettings(
            resolution=r49.Resolution(width=WIDTH, height=HEIGHT),
            ffmpeg=fake.path,
            **{"retry_wait": 0.1, **settings},
        )
    )
    capture.start()
    try:
        yield capture
    finally:
        capture.stop()


def wait_for[T](value: Callable[[], T | None], timeout: float = 5) -> T:
    """The first truthy ``value()``. A timeout fails the test."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        found = value()
        if found:
            return found
        time.sleep(0.005)
    raise AssertionError(f"not within {timeout} s")


def frame_of(capture: Capture, jpeg: bytes) -> Frame:
    """Wait until ``jpeg`` is the latest frame."""

    def found() -> Frame | None:
        frame = capture.latest()
        return frame if frame is not None and frame.jpeg == jpeg else None

    return wait_for(found)


def is_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_a_frame_from_the_pipe_is_the_latest_frame(tmp_path: Path) -> None:
    first = noise_jpeg()
    fake = install(tmp_path, [send(first), HANG])
    with capturing(fake) as capture:
        frame = wait_for(capture.latest)
    assert frame.jpeg == first
    assert frame.arrived_at.tzinfo is not None


def test_a_frame_cut_in_its_scan_is_dropped_and_does_not_count(tmp_path: Path) -> None:
    whole, cut, after = noise_jpeg(), noise_jpeg(), noise_jpeg()
    fake = install(tmp_path, [send(whole, cut[:-100], after), HANG])
    with capturing(fake) as capture:
        frame = frame_of(capture, after)
    assert frame.id == 2


def test_a_frame_cut_in_its_headers_is_dropped(tmp_path: Path) -> None:
    cut, after = noise_jpeg(), noise_jpeg()
    fake = install(tmp_path, [send(cut[:50], after), HANG])
    with capturing(fake) as capture:
        frame = wait_for(capture.latest)
    assert frame.jpeg == after


def test_a_frame_cut_off_when_the_pipe_ends_is_dropped(tmp_path: Path) -> None:
    whole, cut = noise_jpeg(), noise_jpeg()
    fake = install(tmp_path, [send(whole, cut[:-100]), exits()], [HANG])
    with capturing(fake) as capture:
        wait_for(lambda: len(fake.starts()) == 2)
        frame = capture.latest()
    assert frame is not None and frame.jpeg == whole


def test_garbage_before_a_frame_is_skipped(tmp_path: Path) -> None:
    jpeg = noise_jpeg()
    fake = install(tmp_path, [send(b"not a jpeg\xff", jpeg), HANG])
    with capturing(fake) as capture:
        frame = wait_for(capture.latest)
    assert frame.jpeg == jpeg


def test_a_slow_reader_gets_the_newest_frame_and_no_older_one_is_queued(tmp_path: Path) -> None:
    jpegs = [noise_jpeg() for _ in range(50)]
    fake = install(tmp_path, [send(*jpegs), HANG])
    with capturing(fake) as capture:
        # The reader is away until the last of them has arrived. It watches arrivals, not frames.
        wait_for(lambda: capture.arrival_after(49))
        frame = capture.latest()
        again = capture.latest()
    assert frame is not None
    assert frame.jpeg == jpegs[-1]
    assert frame.id == 50
    assert again == frame


def test_every_frame_gives_both_of_two_frames_that_arrive_together(tmp_path: Path) -> None:
    before, first, second = noise_jpeg(), noise_jpeg(), noise_jpeg()
    fake = install(tmp_path, [send(before), exits()], [send(first, second), HANG])
    with capturing(fake) as capture:
        frame_of(capture, before)
        with capture.every_frame() as (newest, frames):
            arrived = [frames.get(timeout=5), frames.get(timeout=5)]
            latest = capture.latest()
    assert newest is not None and newest.jpeg == before
    assert [frame.jpeg for frame in arrived] == [first, second]
    assert latest == arrived[1]


def test_capture_keeps_when_the_frame_after_one_arrived(tmp_path: Path) -> None:
    before, first, second = noise_jpeg(), noise_jpeg(), noise_jpeg()
    fake = install(tmp_path, [send(before), exits()], [send(first, second), HANG])
    with capturing(fake) as capture:
        taken = frame_of(capture, before)
        with capture.every_frame() as (_, frames):
            arrived = [frames.get(timeout=5), frames.get(timeout=5)]
        after_before = capture.arrival_after(taken.id)
        after_first = capture.arrival_after(arrived[0].id)
        after_newest = capture.arrival_after(arrived[1].id)
    assert after_before == arrived[0].arrived_at
    assert after_first == arrived[1].arrived_at
    assert after_newest is None


def test_status_is_lost_before_the_first_frame(tmp_path: Path) -> None:
    fake = install(tmp_path, [HANG])
    with capturing(fake) as capture:
        status = capture.status()
    assert (status.state, status.frame_age_ms, status.rate_fps) == ("lost", None, 0)
    assert status.frame_size is None


def usb_camera(sysfs: Path, video: str, name: str, vendor: str, product: str) -> None:
    """Write what Linux has in sysfs for a UVC camera at ``/dev/<video>``: its V4L2 name, and its
    interface below the USB device that holds the ids."""
    usb = sysfs / "devices/pci0000:00/0000:00:14.0/usb1/1-2"
    interface = usb / "1-2:1.0"
    (interface / "video4linux" / video).mkdir(parents=True)
    (usb / "idVendor").write_text(f"{vendor}\n")
    (usb / "idProduct").write_text(f"{product}\n")
    (interface / "video4linux" / video / "name").write_text(f"{name}\n")
    os.symlink(interface, interface / "video4linux" / video / "device")
    (sysfs / "class/video4linux").mkdir(parents=True)
    os.symlink(interface / "video4linux" / video, sysfs / "class/video4linux" / video)


def test_status_names_a_usb_camera_its_mode_asked_and_the_size_of_its_frames(
    tmp_path: Path,
) -> None:
    sysfs = tmp_path / "sys"
    usb_camera(sysfs, "video7", "HD Pro Webcam C920", "046d", "082d")
    fake = install(tmp_path, [send(noise_jpeg()), HANG])
    with capturing(fake, device="/dev/video7", frame_rate=15, sysfs=sysfs) as capture:
        wait_for(capture.latest)
        status = capture.status()
    assert status.model == "HD Pro Webcam C920"
    assert status.usb_id == "046d:082d"
    assert status.mode_asked == Mode(WIDTH, HEIGHT, 15)
    assert status.frame_size == (WIDTH, HEIGHT)


def test_a_device_linux_says_nothing_of_has_no_model_and_no_usb_id(tmp_path: Path) -> None:
    fake = install(tmp_path, [send(noise_jpeg()), HANG])
    with capturing(fake, device="/dev/video7", sysfs=tmp_path / "sys") as capture:
        wait_for(capture.latest)
        status = capture.status()
    assert (status.model, status.usb_id) == (None, None)
    assert status.mode_asked == Mode(WIDTH, HEIGHT, 20)


def test_a_stream_has_no_model_usb_id_or_mode_asked_and_has_the_size_of_its_frames(
    tmp_path: Path,
) -> None:
    sysfs = tmp_path / "sys"
    usb_camera(sysfs, "video0", "HD Pro Webcam C920", "046d", "082d")
    fake = install(tmp_path, [send(noise_jpeg()), HANG])
    with capturing(fake, device="http://camera.local:8080/stream", sysfs=sysfs) as capture:
        wait_for(capture.latest)
        status = capture.status()
    assert (status.model, status.usb_id, status.mode_asked) == (None, None, None)
    assert status.frame_size == (WIDTH, HEIGHT)


def test_status_reports_state_rate_and_frame_age_while_frames_arrive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Every arrival counts toward the rate, however slow the machine.
    monkeypatch.setattr(capture_module, "_RATE_WINDOW", 3600.0)
    fake = install(tmp_path, [stream(noise_jpeg(), fps=20)])
    started = time.monotonic()
    with capturing(fake) as capture:
        wait_for(capture.latest)
        first_seen = time.monotonic()
        newest = wait_for(lambda: (frame := capture.latest()) and frame.id >= 11 and frame.id)
        before = time.monotonic()
        status = capture.status()
        after = time.monotonic()
        latest = capture.latest()
    # The bounds come from the frames counted and the clock read either side of status(). The
    # fake writes a frame at most every 50 ms, so frame n arrives (n - 1) / 20 s after the start
    # or later.
    assert latest is not None
    assert status.state == "ok"
    newest_arrived = started + (newest - 1) / 20
    assert status.frame_age_ms is not None
    assert 0 <= status.frame_age_ms <= (after - newest_arrived) * 1000
    assert (newest - 1) / (after - started) <= status.rate_fps
    assert status.rate_fps <= (latest.id - 1) / (before - first_seen)


def test_status_is_lost_once_frames_stop_while_the_fake_is_hung(tmp_path: Path) -> None:
    fake = install(tmp_path, [send(noise_jpeg()), HANG])
    with capturing(fake, hang_limit=60, lost_after=0.5) as capture:
        wait_for(capture.latest)
        assert capture.status().state == "ok"
        wait_for(lambda: capture.status().state == "lost")
        status = capture.status()
    assert len(fake.starts()) == 1
    assert status.frame_age_ms is not None and status.frame_age_ms > 500
    assert status.rate_fps == 0


def test_the_time_until_lost_is_a_setting_of_1_s_by_default(tmp_path: Path) -> None:
    assert CaptureSettings(resolution=None).lost_after == 1.0
    fake = install(tmp_path, [send(noise_jpeg()), HANG])
    with capturing(fake, hang_limit=60, lost_after=0.5) as capture:
        wait_for(capture.latest)
        readings = [capture.status()]

        def lost() -> bool:
            readings.append(capture.status())
            return readings[-1].state == "lost"

        wait_for(lost)
    # The last reading that is ok and the first that is lost fall either side of the setting.
    ok, gone = readings[-2], readings[-1]
    assert ok.state == "ok" and ok.frame_age_ms is not None and ok.frame_age_ms <= 500
    assert gone.frame_age_ms is not None and gone.frame_age_ms > 500


def test_a_hung_fake_is_killed_at_the_hang_limit_and_frames_resume(tmp_path: Path) -> None:
    before, after = noise_jpeg(), noise_jpeg()
    fake = install(tmp_path, [send(before), HANG], [stream(after)])
    with capturing(fake, hang_limit=0.5, lost_after=0.1) as capture:
        first = wait_for(capture.latest)
        wait_for(lambda: capture.status().state == "lost")
        frame = frame_of(capture, after)
        status = capture.status()
    hung, restarted = fake.starts()[:2]
    assert not is_alive(hung.pid)
    # The hung fake is killed no sooner than the hang limit after its frame, and the next one
    # starts before the frame that resumes.
    assert first.arrived_at.timestamp() + 0.5 <= restarted.time <= frame.arrived_at.timestamp()
    assert frame.id > first.id
    assert status.state == "ok"


def test_a_fake_that_hangs_with_no_frame_at_all_is_killed_at_the_hang_limit(tmp_path: Path) -> None:
    fake = install(tmp_path, [HANG])
    with capturing(fake, hang_limit=0.5):
        wait_for(lambda: len(fake.starts()) == 2)


def test_a_fake_that_exits_at_once_is_retried_until_the_camera_returns(tmp_path: Path) -> None:
    jpeg = noise_jpeg()
    fake = install(tmp_path, [exits()], [exits()], [stream(jpeg)])
    with capturing(fake) as capture:
        wait_for(lambda: len(fake.starts()) == 2)
        assert capture.status().state == "lost"
        frame = wait_for(capture.latest)
        status = capture.status()
    assert frame.jpeg == jpeg
    assert status.state == "ok"


def test_a_missing_ffmpeg_is_retried_until_it_is_there(tmp_path: Path) -> None:
    jpeg = noise_jpeg()
    with capturing(FakeFfmpeg(tmp_path)) as capture:  # Nothing is at its path yet.
        time.sleep(0.1)
        assert capture.status().state == "lost"
        install(tmp_path, [stream(jpeg)])
        frame = wait_for(capture.latest)
    assert frame.jpeg == jpeg


def test_stop_ends_the_child(tmp_path: Path) -> None:
    fake = install(tmp_path, [stream(noise_jpeg())])
    with capturing(fake) as capture:
        wait_for(capture.latest)
    assert not is_alive(fake.starts()[0].pid)


def test_the_command_copies_mjpeg_from_the_configured_camera(tmp_path: Path) -> None:
    fake = install(tmp_path, [HANG])
    with capturing(fake, device="/dev/video7", frame_rate=15):
        start = wait_for(fake.starts)[0]
    assert " ".join(start.argv) == (
        "-hide_banner -loglevel error -nostdin"
        " -f v4l2 -input_format mjpeg -framerate 15 -video_size 64x48 -i /dev/video7"
        " -c:v copy -bsf:v mjpeg2jpeg -flush_packets 1 -f mjpeg pipe:1"
    )


def test_an_http_url_is_the_input_with_no_v4l2_option(tmp_path: Path) -> None:
    fake = install(tmp_path, [HANG])
    with capturing(fake, device="http://camera.local:8080/stream"):
        argv = wait_for(fake.starts)[0].argv
    input_at = argv.index("-i")
    assert argv[input_at + 1] == "http://camera.local:8080/stream"
    for option in ("v4l2", "-input_format", "-framerate", "-video_size", "-rtsp_transport"):
        assert option not in argv
    assert " ".join(argv[input_at + 2 :]) == (
        "-c:v copy -bsf:v mjpeg2jpeg -flush_packets 1 -f mjpeg pipe:1"
    )


def test_an_rtsp_url_is_read_over_tcp(tmp_path: Path) -> None:
    fake = install(tmp_path, [HANG])
    with capturing(fake, device="rtsp://host.docker.internal:8554/cam"):
        argv = wait_for(fake.starts)[0].argv
    assert "-rtsp_transport tcp -i rtsp://host.docker.internal:8554/cam" in " ".join(argv)
    assert "v4l2" not in argv


def test_with_no_resolution_a_url_is_read_with_no_size_listed(tmp_path: Path) -> None:
    fake = install(tmp_path, [stream(noise_jpeg())], listed=formats())
    capture = Capture(
        CaptureSettings(resolution=None, device="http://cam/s", ffmpeg=fake.path, retry_wait=0.1)
    )
    capture.start()
    try:
        wait_for(capture.latest)
    finally:
        capture.stop()
    assert "-video_size" not in fake.starts()[0].argv


def segments(jpeg: bytes) -> list[tuple[int, int]]:
    """The marker and offset of each segment up to the scan."""
    found = []
    position = 2
    while True:
        marker = jpeg[position + 1]
        found.append((marker, position))
        if marker == SOS:
            return found
        position += 2 + int.from_bytes(jpeg[position + 2 : position + 4])


def without_huffman_tables(jpeg: bytes) -> bytes:
    kept = jpeg
    for marker, position in reversed(segments(jpeg)):
        if marker == DHT:
            length = 2 + int.from_bytes(jpeg[position + 2 : position + 4])
            kept = kept[:position] + kept[position + length :]
    return kept


def pixels(jpeg: bytes) -> bytes:
    with Image.open(io.BytesIO(jpeg)) as image:
        assert image.format == "JPEG"
        assert image.size == (WIDTH, HEIGHT)
        return image.tobytes()


def test_the_real_ffmpeg_turns_a_jpeg_with_no_huffman_tables_into_one_that_decodes(
    tmp_path: Path,
) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("no ffmpeg on PATH. CI installs it")
    original = noise_jpeg()
    source = tmp_path / "camera.mjpeg"
    source.write_bytes(without_huffman_tables(original))
    assert DHT not in [marker for marker, _ in segments(source.read_bytes())]

    fake = install_file_input(tmp_path, ffmpeg, source)
    with capturing(fake) as capture:
        frame = wait_for(capture.latest)

    # Pillow's decoder fills in missing tables itself, so decoding alone would not show this.
    assert DHT in [marker for marker, _ in segments(frame.jpeg)]
    assert pixels(frame.jpeg) == pixels(original)


def test_with_no_resolution_the_camera_opens_at_its_largest_mjpeg_size(tmp_path: Path) -> None:
    listed = formats("1920x1080", "3840x2160", "1280x720")
    fake = install(tmp_path, [stream(noise_jpeg())], listed=listed)
    capture = Capture(CaptureSettings(resolution=None, ffmpeg=fake.path, retry_wait=0.1))
    capture.start()
    try:
        wait_for(capture.latest)
    finally:
        capture.stop()

    argv = fake.starts()[0].argv
    assert argv[argv.index("-video_size") + 1] == "3840x2160"


def test_with_no_resolution_and_no_size_listed_capture_waits_for_the_camera(
    tmp_path: Path,
) -> None:
    fake = install(tmp_path, [stream(noise_jpeg())], listed=formats())
    capture = Capture(CaptureSettings(resolution=None, ffmpeg=fake.path, retry_wait=0.1))
    capture.start()
    try:
        time.sleep(0.3)  # Capture asks for the sizes again every 0.1 s.
        assert fake.starts() == []
        assert capture.status().state == "lost"

        (tmp_path / "formats.txt").write_text(formats(f"{WIDTH}x{HEIGHT}"))
        wait_for(capture.latest)
    finally:
        capture.stop()


def test_a_new_size_starts_ffmpeg_again_at_it_and_the_same_size_does_not(tmp_path: Path) -> None:
    listed = formats("1920x1080", "3840x2160")
    fake = install(tmp_path, [stream(noise_jpeg())], listed=listed)
    capture = Capture(CaptureSettings(resolution=None, ffmpeg=fake.path, retry_wait=0.1))
    capture.use(r49.Resolution(width=1920, height=1080))  # Before the start, as L1Loop does.
    capture.start()
    try:
        wait_for(capture.latest)
        capture.use(r49.Resolution(width=1920, height=1080))
        capture.use(None)
        wait_for(lambda: len(fake.starts()) == 2)
        time.sleep(0.2)
    finally:
        capture.stop()

    sizes = [start.argv[start.argv.index("-video_size") + 1] for start in fake.starts()]
    assert sizes == ["1920x1080", "3840x2160"]


def real_ffmpeg() -> str:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("no ffmpeg on PATH. CI installs it")
    return ffmpeg


@contextmanager
def reading(url: str) -> Iterator[Capture]:
    """Capture from ``url`` with the real ``ffmpeg``, starting it again 0.1 s after it ends. The
    camera is lost 0.2 s after its last frame."""
    capture = Capture(
        CaptureSettings(
            resolution=None, device=url, ffmpeg=real_ffmpeg(), retry_wait=0.1, lost_after=0.2
        )
    )
    capture.start()
    try:
        yield capture
    finally:
        capture.stop()


def png() -> bytes:
    out = io.BytesIO()
    Image.effect_noise((WIDTH, HEIGHT), 50).convert("RGB").save(out, "PNG")
    return out.getvalue()


def test_the_real_ffmpeg_reads_mjpeg_over_http_at_the_served_size() -> None:
    real_ffmpeg()
    with serving(MjpegServer(noise_jpeg())) as server, reading(server.url) as capture:
        frame = wait_for(capture.latest)
    with Image.open(io.BytesIO(frame.jpeg)) as image:
        assert (image.format, image.size) == ("JPEG", (WIDTH, HEIGHT))


def test_the_real_ffmpeg_gives_no_frames_from_a_stream_that_is_not_mjpeg() -> None:
    real_ffmpeg()
    with serving(MjpegServer(png(), content_type="image/png")) as server:
        with reading(server.url) as capture:
            wait_for(lambda: server.requests >= 3)
            assert capture.latest() is None
            assert capture.status().state == "lost"


def test_the_real_ffmpeg_gives_frames_again_when_a_stream_comes_back() -> None:
    real_ffmpeg()
    with serving(MjpegServer(noise_jpeg())) as server, reading(server.url) as capture:
        first = wait_for(capture.latest)
        server.serving.clear()
        wait_for(lambda: capture.status().state == "lost")
        server.serving.set()
        wait_for(lambda: capture.status().state == "ok")
        frame = capture.latest()
    assert frame is not None and frame.id > first.id
