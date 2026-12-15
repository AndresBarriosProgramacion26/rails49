"""``python -m occupancy_service`` as a real child process, with a fake ``ffmpeg`` on the ``PATH``
and a real ``mosquitto`` where a broker is named."""

import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from typing import Any

import pytest
from fake_corpus import SHED, YARD, bare_r49
from fake_ffmpeg import HANG, FakeFfmpeg, exits, formats, install, stream
from fake_l1 import HEIGHT, WIDTH, jpeg, wait_for, write_archive
from rails49_testing.broker import Broker, mosquitto, no_broker
from rails49_testing.ports import free_port
from rails49_testing.subscriber import Received, Subscriber

from occupancy_service import models
from occupancy_service.__main__ import _l1_settings, _parser
from occupancy_service.live_check import check

SENSORS = {"s1": (160.0, 120.0), "s2": (200.0, 120.0)}
CHECK_ARCHIVE = Path(__file__).resolve().parents[2] / "deploy" / "check.r49"
OWN = "occupancy/archive-1/sensor/"
CONTROL = "tc49/layout/sensor"
START_WAIT = 60  # Seconds for a child to answer: it imports the engine and loads the model.
STOP_WAIT = 30  # Seconds for a child to exit once signalled.


@dataclass
class Service:
    """The child process, and what a test reads from it."""

    process: subprocess.Popen[bytes]
    port: int
    stderr: Path

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}/live"

    def latest(self) -> dict[str, Any]:
        """The JSON part of ``latest``, which is the first part."""
        with urllib.request.urlopen(f"{self.base}/latest", timeout=5) as response:
            body = response.read()
            boundary = response.headers.get_boundary()
        first = body.split(f"--{boundary}".encode())[1]
        return json.loads(first.partition(b"\r\n\r\n")[2])

    def answers(self) -> bool:
        """Whether ``latest`` answers. A child that has exited fails the test."""
        code = self.process.poll()
        if code is not None:
            raise AssertionError(f"exited {code}:\n{self.stderr.read_text()}")
        try:
            self.latest()
        except OSError:
            return False
        return True


# ``python -m occupancy_service``, with the paths of ``occupancy_service.models`` that this
# process has: the test's models. It tries the broker again every 0.1 s, and starts the next
# ``ffmpeg`` 0.1 s after one ends.
CHILD = """
from functools import partial
from pathlib import Path
from occupancy_service import __main__ as service, models
models.CLASSIFIER = Path({classifier!r})
models.DETECTOR = Path({detector!r})
service.PublisherSettings = partial(service.PublisherSettings, retry_every=0.1)
service.CaptureSettings = partial(service.CaptureSettings, retry_wait=0.1)
service.main()
"""


def command(archive: Path | str, broker_port: int, port: int, *extra: str) -> list[str]:
    return [
        sys.executable,
        "-c",
        CHILD.format(classifier=str(models.CLASSIFIER), detector=str(models.DETECTOR)),
        "--archive",
        str(archive),
        "--camera",
        "/dev/video7",
        "--broker",
        f"127.0.0.1:{broker_port}",
        "--port",
        str(port),
        *extra,
    ]


def child_env(fake: FakeFfmpeg) -> dict[str, str]:
    return os.environ | {"PATH": f"{fake.directory}{os.pathsep}{os.environ['PATH']}"}


def serving_port(process: subprocess.Popen[bytes], stderr: Path) -> int | None:
    """The port the child says it serves on, once it says. A child that has exited fails the
    test."""
    found = re.search(r"serving .* on port (\d+)\n", stderr.read_text())
    if found:
        return int(found[1])
    code = process.poll()
    if code is not None:
        raise AssertionError(f"exited {code}:\n{stderr.read_text()}")
    return None


@contextmanager
def started(
    tmp_path: Path,
    fake: FakeFfmpeg,
    archive: Path | str,
    broker_port: int | None = None,
    *extra: str,
) -> Iterator[Service]:
    """The child, once ``latest`` answers. With no ``broker_port``, no broker is listening. The
    child takes a free port itself, and says which."""
    stderr = tmp_path / "stderr.txt"
    with stderr.open("wb") as log:
        process = subprocess.Popen(
            command(archive, broker_port or free_port(), 0, *extra),
            env=child_env(fake),
            stderr=log,
        )
    try:
        port = wait_for(lambda: serving_port(process, stderr), START_WAIT)
        service = Service(process, port, stderr)
        wait_for(service.answers, START_WAIT)
        yield service
    finally:
        # A clean stop: a kill would leave behind an ffmpeg that is not writing to its pipe.
        process.terminate()
        try:
            process.wait(STOP_WAIT)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(STOP_WAIT)


@pytest.fixture
def archive(tmp_path: Path) -> Path:
    return write_archive(tmp_path / "archive", SENSORS)


@pytest.fixture
def camera(tmp_path: Path) -> FakeFfmpeg:
    """A camera that sends frames at the archive's size."""
    folder = tmp_path / "bin"
    folder.mkdir()
    return install(folder, [stream(jpeg(WIDTH, HEIGHT))])


def test_conforms_to_the_live_contract(tmp_path: Path, camera: FakeFfmpeg, archive: Path) -> None:
    with started(tmp_path, camera, archive) as service:
        wait_for(lambda: service.latest().get("frame_id"), 30)
        assert check(service.base, timeout=5) == []


def test_a_flip_is_answered(tmp_path: Path, camera: FakeFfmpeg, archive: Path) -> None:
    with started(tmp_path, camera, archive) as service:
        flip = urllib.request.Request(f"{service.base}/flip", method="POST")
        with urllib.request.urlopen(flip, timeout=5) as response:
            assert json.loads(response.read()) == {"delay_ms": None}


def test_a_camera_delay_is_stored_in_the_setup_folder_beside_the_archive(
    tmp_path: Path, camera: FakeFfmpeg, archive: Path
) -> None:
    body = json.dumps({"samples_ms": [70, 90], "screen": "Studio Display"}).encode()
    with started(tmp_path, camera, archive) as service:
        wait_for(lambda: service.latest().get("frame_id"), 30)
        put = urllib.request.Request(f"{service.base}/camera-delay", body, method="PUT")
        with urllib.request.urlopen(put, timeout=5) as response:
            assert response.status == 204
        with urllib.request.urlopen(f"{service.base}/setup", timeout=5) as response:
            setup = json.loads(response.read())
        assert "report_delay_ms" in service.latest()["timings"]

    assert setup["camera_delay"]["mean_ms"] == 80
    stored = json.loads((archive.parent / "setup" / "camera-delay.json").read_text())
    assert stored["samples_ms"] == [70, 90]
    assert stored["setup"]["mode_asked"] == {"width": WIDTH, "height": HEIGHT, "rate_fps": 20}
    assert stored["setup"]["processor"]["cpu"]


def test_a_rows_frame_is_saved_in_the_frames_folder_beside_the_archive(
    tmp_path: Path, camera: FakeFfmpeg, archive: Path
) -> None:
    body = json.dumps({"sensor": "s2", "away_from": "s1", "step_mm": 2, "length_mm": 10})
    with started(tmp_path, camera, archive) as service:
        wait_for(lambda: service.latest().get("frame_id"), 30)
        row = urllib.request.Request(f"{service.base}/row", body.encode(), method="POST")
        with urllib.request.urlopen(row, timeout=5) as response:
            answer = json.loads(response.read())

    assert [point["mm"] for point in answer["points"]] == [0, 2, 4, 6, 8, 10]
    saved = archive.parent / "frames" / answer["frame"]
    assert saved.read_bytes() == jpeg(WIDTH, HEIGHT)


def test_latest_names_the_engine_and_device_of_the_flags(
    tmp_path: Path, camera: FakeFfmpeg, archive: Path, classifier_model: Path
) -> None:
    flags = ("--engine", "openvino", "--device", "CPU")
    with started(tmp_path, camera, archive, None, *flags) as service:
        answer = wait_for(lambda: (latest := service.latest()).get("frame_id") and latest, 30)
    assert answer["classifier"] == {
        "engine": "openvino",
        "device": "CPU",
        "version": version("rails49-classifier"),
        "dpt": json.loads(classifier_model.with_suffix(".json").read_text())["dpt"],
        "paused": False,
    }
    assert "the classifier runs on openvino CPU" in service.stderr.read_text()


def test_latest_names_the_processor_with_no_host_name(
    tmp_path: Path, camera: FakeFfmpeg, archive: Path
) -> None:
    with started(tmp_path, camera, archive) as service:
        answer = wait_for(lambda: (latest := service.latest()).get("frame_id") and latest, 30)
    assert answer["processor"]["cpu"]
    assert socket.gethostname() not in json.dumps(answer["processor"])


def test_ffmpeg_is_given_the_size_in_the_manifest_and_the_flags(
    tmp_path: Path, camera: FakeFfmpeg
) -> None:
    resolution = {"width": 800, "height": 600}
    archive = write_archive(tmp_path / "archive", SENSORS, camera={"resolution": resolution})
    with started(tmp_path, camera, archive, None, "--frame-rate", "12.5"):
        argv = wait_for(camera.starts)[0].argv
    assert argv[argv.index("-video_size") + 1] == "800x600"
    assert argv[argv.index("-i") + 1] == "/dev/video7"
    assert argv[argv.index("-framerate") + 1] == "12.5"


def stop(service: Service, number: signal.Signals = signal.SIGTERM) -> int:
    service.process.send_signal(number)
    return service.process.wait(STOP_WAIT)


def is_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_no_frames_from_a_camera_that_never_gives_one(tmp_path: Path, archive: Path) -> None:
    (tmp_path / "bin").mkdir()
    fake = install(tmp_path / "bin", [HANG])
    with started(tmp_path, fake, archive) as service:
        wait_for(fake.starts)
        answer = service.latest()
    assert answer["frame_id"] is None
    assert answer["l1"] == {id: {"state": "unknown", "reason": "no frames"} for id in SENSORS}


def test_an_absent_camera_does_not_refuse_the_process(tmp_path: Path, archive: Path) -> None:
    (tmp_path / "bin").mkdir()
    fake = install(tmp_path / "bin", [exits(1)])
    with started(tmp_path, fake, archive) as service:
        wait_for(lambda: len(fake.starts()) >= 2)  # It goes on trying.
        assert service.latest()["l1"]["s1"] == {"state": "unknown", "reason": "no frames"}


def test_the_check_archive_runs_with_no_camera(tmp_path: Path) -> None:
    (tmp_path / "bin").mkdir()
    fake = install(tmp_path / "bin", [exits(1)])
    with started(tmp_path, fake, CHECK_ARCHIVE) as service:
        wait_for(lambda: len(fake.starts()) >= 2)
        answer = service.latest()
    assert answer["camera"]["state"] == "lost"
    assert answer["l1"]
    assert all(e == {"state": "unknown", "reason": "no frames"} for e in answer["l1"].values())


def test_a_model_that_does_not_load_does_not_refuse_the_process(
    tmp_path: Path, camera: FakeFfmpeg, archive: Path
) -> None:
    with started(tmp_path, camera, archive, None, "--device", "NPU") as service:
        assert service.latest()["l1"]["s1"] == {"state": "unknown", "reason": "no model"}


FAKE_PACKAGE = """
class Detector:
    def __init__(self, model, engine="onnxruntime", device=None, threads=None):
        if model.read_bytes() != b"fake":
            raise ValueError(f"{model.name} is not a fake model")
        self.engine = engine
        self.dpt = 14.5

    def detect(self, frame, dpt):
        height, width = frame.shape[:2]
        centre = {"x": width / 2, "y": height / 2}
        found = {"length": 50, "width": 30, "angle": 0, "class": self.engine, "confidence": 0.75}
        return [{"centre": centre, **found}]
"""


def with_fake_package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Put a ``detector`` module on the child's path, as rails49-detector would be."""
    folder = tmp_path / "site"
    folder.mkdir()
    (folder / "detector.py").write_text(FAKE_PACKAGE)
    monkeypatch.setenv("PYTHONPATH", str(folder))


def with_detector_model(content: bytes = b"fake") -> None:
    """A file at ``models.DETECTOR`` that the fake package loads, or with other ``content``
    refuses."""
    models.DETECTOR.parent.mkdir()
    models.DETECTOR.write_bytes(content)


def test_a_detector_model_in_the_image_gives_l0_on_the_detector_flags(
    tmp_path: Path,
    camera: FakeFfmpeg,
    archive: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with_fake_package(tmp_path, monkeypatch)
    with_detector_model()
    flags = ("--detector-engine", "fake", "--detector-device", "X")
    with started(tmp_path, camera, archive, None, *flags) as service:
        answer = wait_for(lambda: (latest := service.latest()).get("l0") and latest, 30)
        assert check(service.base, timeout=5) == []
    assert answer["detector"] == {
        "state": "ok",
        "engine": "fake",
        "device": "X",
        "model": "detector.onnx",
        "dpt": 14.5,
        "every_s": 10,
        "paused": False,
    }
    assert answer["l0"]["detections"][0]["class"] == "fake"


@pytest.mark.parametrize(
    ("flags", "expected"),
    [
        ((), {"state": "unknown", "reason": "no track"}),
        (("--combine-l0",), {"state": "occupied", "confidence": 0.75}),
    ],
    ids=["off", "on"],
)
def test_combine_l0_combines_the_detectors_l0_into_l1(
    tmp_path: Path,
    camera: FakeFfmpeg,
    monkeypatch: pytest.MonkeyPatch,
    flags: tuple[str, ...],
    expected: dict[str, Any],
) -> None:
    # "off" is 10 pixels from the track, past the limit, and inside the box of the car that the
    # fake package finds at the frame's centre.
    archive = write_archive(tmp_path / "archive", {"off": (160.0, 130.0)})
    with_fake_package(tmp_path, monkeypatch)
    with_detector_model()
    with started(tmp_path, camera, archive, None, *flags) as service:
        answer = wait_for(
            lambda: (latest := service.latest()).get("l0") and latest["frame_id"] and latest, 30
        )
    assert answer["l1"]["off"] == expected


def test_with_no_detector_model_in_the_image_the_installed_package_is_not_used(
    tmp_path: Path, camera: FakeFfmpeg, archive: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with_fake_package(tmp_path, monkeypatch)
    with started(tmp_path, camera, archive) as service:
        answer = wait_for(lambda: (latest := service.latest()).get("frame_id") and latest, 30)
    assert "detector" not in answer
    assert "l0" not in answer


def test_no_flag_names_a_detector_model() -> None:
    with pytest.raises(SystemExit):
        _parser().parse_args(
            ["--archive", "a", "--camera", "c", "--broker", "b:1", "--detector-model=m"]
        )


@pytest.mark.parametrize(("flags", "seconds"), [((), 10.0), (("--detect-every", "1"), 1.0)])
def test_detect_every_sets_the_detectors_interval(flags: tuple[str, ...], seconds: float) -> None:
    args = _parser().parse_args(["--archive", "a", "--camera", "c", "--broker", "b:1", *flags])
    assert _l1_settings(args).detect_every == seconds


@pytest.mark.parametrize(("flags", "threads"), [((), 2), (("--detector-threads", "3"), 3)])
def test_detector_threads_sets_the_detectors_thread_count(
    flags: tuple[str, ...], threads: int
) -> None:
    args = _parser().parse_args(["--archive", "a", "--camera", "c", "--broker", "b:1", *flags])
    assert _l1_settings(args).detector_threads == threads


@pytest.mark.parametrize("threads", ["0", "-1", "1.5", "x"])
def test_detector_threads_refuses_what_is_not_a_whole_number_above_0(threads: str) -> None:
    with pytest.raises(SystemExit):
        _parser().parse_args(
            ["--archive", "a", "--camera", "c", "--broker", "b:1", "--detector-threads", threads]
        )


@pytest.mark.parametrize("seconds", ["0", "-1", "inf", "nan", "x"])
def test_detect_every_refuses_what_is_not_a_finite_number_above_0(seconds: str) -> None:
    with pytest.raises(SystemExit):
        _parser().parse_args(
            ["--archive", "a", "--camera", "c", "--broker", "b:1", "--detect-every", seconds]
        )


def test_a_detector_model_that_does_not_load_does_not_refuse_the_process(
    tmp_path: Path,
    camera: FakeFfmpeg,
    archive: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with_fake_package(tmp_path, monkeypatch)
    with_detector_model(b"broken")
    with started(tmp_path, camera, archive) as service:
        answer = wait_for(lambda: (latest := service.latest()).get("frame_id") and latest, 30)
        assert check(service.base, timeout=5) == []
    assert answer["detector"]["state"] == "failed"
    assert "detector.onnx is not a fake model" in answer["detector"]["reason"]
    assert "l0" not in answer


def test_a_detector_model_with_no_package_does_not_refuse_the_process(
    tmp_path: Path, camera: FakeFfmpeg, archive: Path
) -> None:
    with_detector_model()
    with started(tmp_path, camera, archive) as service:
        answer = wait_for(lambda: (latest := service.latest()).get("frame_id") and latest, 30)
    assert answer["detector"] == {"state": "failed", "reason": "rails49-detector is not installed"}


def assert_refused(tmp_path: Path, archive: Path | str, *extra: str, port: int = 0) -> str:
    """Runs the child to its end, and checks all a refusal promises. Its one line of stderr."""
    (tmp_path / "bin").mkdir()
    fake = install(tmp_path / "bin", [stream(jpeg(WIDTH, HEIGHT))])
    port = port or free_port()
    done = subprocess.run(
        command(archive, free_port(), port, *extra),
        env=child_env(fake),
        capture_output=True,
        text=True,
        timeout=START_WAIT,
    )
    assert done.returncode == 1
    lines = done.stderr.splitlines()
    assert len(lines) == 1, done.stderr
    assert "Traceback" not in done.stderr
    assert fake.starts() == []
    return lines[0]


def manifest_answer(service: Service) -> tuple[int, dict[str, Any]]:
    try:
        with urllib.request.urlopen(f"{service.base}/archive/manifest.json", timeout=5) as answer:
            return answer.status, json.loads(answer.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def test_with_nothing_at_the_path_it_runs_with_no_archive_at_the_cameras_largest_size(
    tmp_path: Path,
) -> None:
    (tmp_path / "bin").mkdir()
    listed = formats("1920x1080", "3840x2160", "1280x720")
    camera = install(tmp_path / "bin", [stream(jpeg(WIDTH * 2, HEIGHT * 2))], listed=listed)
    with started(tmp_path, camera, tmp_path / "nothing-here") as service:
        latest = wait_for(lambda: (answer := service.latest()).get("frame_id") and answer, 30)
        assert latest["l1"] == {}
        assert manifest_answer(service) == (404, {"error": "archive/none"})
        assert check(service.base, timeout=0.5) == []
    argv = camera.starts()[0].argv
    assert argv[argv.index("-video_size") + 1] == "3840x2160"


@pytest.mark.parametrize(
    "manifest",
    [
        "{ not json",
        json.dumps({"version": 5, "layout": {"sensors": "many"}}),
        json.dumps(
            {
                "version": 4,
                "id": "old",
                "layout": {"scale": "HO", "sensors": [{"id": "s1", "x": 160, "y": 120}]},
                "camera": {"resolution": {"width": 320, "height": 240}},
                "images": [],
            }
        ),
    ],
    ids=["not JSON", "against the schema", "version 4"],
)
def test_a_broken_manifest_refuses_the_process(tmp_path: Path, manifest: str) -> None:
    archive = tmp_path / "archive"
    archive.mkdir()
    (archive / "manifest.json").write_text(manifest)
    assert str(archive) in assert_refused(tmp_path, archive)


def test_a_manifest_with_no_id_refuses_the_process(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "archive", SENSORS, id=None)
    assert str(archive) in assert_refused(tmp_path, archive)


def test_an_unknown_profile_refuses_the_process_with_no_port_left_bound(
    tmp_path: Path, archive: Path
) -> None:
    port = free_port()
    assert "nonsense" in assert_refused(tmp_path, archive, "--profile", "nonsense", port=port)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", port))


@pytest.mark.parametrize("name", ["jmri", "rocrail"])
def test_a_profile_that_is_not_shipped_refuses_the_process(
    tmp_path: Path, archive: Path, name: str
) -> None:
    assert name in assert_refused(tmp_path, archive, "--profile", name)


def test_a_profile_file_refuses_the_process(tmp_path: Path, archive: Path) -> None:
    """Even a copy of a shipped profile."""
    shipped = Path(__file__).parent.parent / "src" / "occupancy_service" / "profiles"
    path = str(shutil.copy(shipped / "occupancy.toml", tmp_path / "mine.toml"))
    assert path in assert_refused(tmp_path, archive, "--profile", path)


def test_a_refusal_comes_before_anything_the_model_writes(tmp_path: Path, archive: Path) -> None:
    line = assert_refused(tmp_path, archive, "--device", "NPU", "--profile", "nonsense")
    assert "nonsense" in line


def test_an_address_in_use_refuses_the_process(tmp_path: Path, archive: Path) -> None:
    with socket.socket() as holder:
        holder.bind(("127.0.0.1", 0))
        holder.listen()
        port = holder.getsockname()[1]
        assert str(port) in assert_refused(tmp_path, archive, port=port)


def test_an_address_that_is_not_a_host_refuses_the_process(tmp_path: Path, archive: Path) -> None:
    assert_refused(tmp_path, archive, "--address", "x" * 70)


@pytest.mark.parametrize("broker", ["nocolon", ":1883", "host:0", "host:70000", "host:port"])
def test_a_malformed_broker_is_a_usage_error(tmp_path: Path, archive: Path, broker: str) -> None:
    done = subprocess.run(
        [*command(archive, 1, free_port()), "--broker", broker],
        capture_output=True,
        text=True,
        timeout=START_WAIT,
    )
    assert done.returncode == 2
    assert "--broker" in done.stderr
    assert "Traceback" not in done.stderr


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT])
def test_a_signal_exits_0_with_no_ffmpeg_left(
    tmp_path: Path, camera: FakeFfmpeg, archive: Path, number: signal.Signals
) -> None:
    with started(tmp_path, camera, archive) as service:
        pids = [start.pid for start in wait_for(camera.starts)]
        assert stop(service, number) == 0
    assert not any(is_alive(pid) for pid in pids)
    assert "Traceback" not in service.stderr.read_text()


def test_a_second_signal_does_not_cut_the_stop_short(
    tmp_path: Path, camera: FakeFfmpeg, archive: Path
) -> None:
    with started(tmp_path, camera, archive) as service:
        pids = [start.pid for start in wait_for(camera.starts)]
        service.process.send_signal(signal.SIGTERM)
        time.sleep(0.05)  # Into the stop, which takes a look at each part's thread.
        service.process.send_signal(signal.SIGTERM)
        assert service.process.wait(STOP_WAIT) == 0
    assert not any(is_alive(pid) for pid in pids)


@pytest.fixture
def broker(tmp_path: Path) -> Iterator[Broker]:
    """A real broker, not yet started."""
    if mosquitto() is None:
        no_broker("no mosquitto installed")
    broker = Broker(tmp_path)
    yield broker
    broker.stop()


def entry(message: Received) -> dict[str, Any]:
    return json.loads(message.payload)


def test_a_subscriber_sees_the_messages_that_latest_reports(
    tmp_path: Path, camera: FakeFfmpeg, archive: Path, broker: Broker
) -> None:
    broker.start()
    subscriber = Subscriber(broker.port)
    try:
        with started(tmp_path, camera, archive, broker.port) as service:
            for id in SENSORS:
                subscriber.wait_for(lambda m, id=id: m.topic == f"{OWN}{id}", 10)
            last = wait_for(lambda: service.latest().get("last_messages"), 10)
            sent = wait_for(lambda: last.get("s1", {}).get("occupancy"), 10)
            assert sent["message"] in [entry(m) for m in subscriber.on(f"{OWN}s1")]
    finally:
        subscriber.close()


def test_two_profiles_both_publish(
    tmp_path: Path, camera: FakeFfmpeg, archive: Path, broker: Broker
) -> None:
    broker.start()
    subscriber = Subscriber(broker.port)
    extra = ("--profile", "occupancy", "--profile", "control")
    try:
        with started(tmp_path, camera, archive, broker.port, *extra):
            subscriber.wait_for(lambda m: m.topic == f"{OWN}s1", 10)
            found = subscriber.wait_for(lambda m: m.topic == CONTROL, 10)
    finally:
        subscriber.close()
    assert entry(found)["addr"] in SENSORS


def test_messages_arrive_once_a_broker_comes_up(
    tmp_path: Path, camera: FakeFfmpeg, archive: Path, broker: Broker
) -> None:
    with started(tmp_path, camera, archive, broker.port) as service:
        assert service.latest()["l1"].keys() == SENSORS.keys()
        broker.start()
        subscriber = Subscriber(broker.port)
        try:
            subscriber.wait_for(lambda m: m.topic == f"{OWN}s1", 10)
        finally:
            subscriber.close()


def test_sigterm_says_service_stopped_for_every_sensor(
    tmp_path: Path, camera: FakeFfmpeg, archive: Path, broker: Broker
) -> None:
    broker.start()
    subscriber = Subscriber(broker.port)
    stopped = {"state": "unknown", "reason": "service stopped"}
    try:
        with started(tmp_path, camera, archive, broker.port) as service:
            subscriber.wait_for(lambda m: m.topic == f"{OWN}s1", 10)
            pids = [start.pid for start in wait_for(camera.starts)]
            assert stop(service) == 0
        for id in SENSORS:
            subscriber.wait_for(lambda m, id=id: m.topic == f"{OWN}{id}" and entry(m) == stopped)
    finally:
        subscriber.close()
    assert not any(is_alive(pid) for pid in pids)


def killed(service: Service, camera: FakeFfmpeg) -> float:
    """Kills the child with SIGKILL, and the ``ffmpeg`` it can no longer stop. It is frozen first
    until what it sent has arrived, so that anything that arrives after the returned time is the
    broker's."""
    pids = [start.pid for start in wait_for(camera.starts)]
    service.process.send_signal(signal.SIGSTOP)
    time.sleep(0.5)
    died_at = time.monotonic()
    assert stop(service, signal.SIGKILL) == -signal.SIGKILL
    for pid in pids:
        if is_alive(pid):
            os.kill(pid, signal.SIGKILL)
    return died_at


def test_sigkill_sends_nothing_more_on_any_profile(
    tmp_path: Path, camera: FakeFfmpeg, archive: Path, broker: Broker
) -> None:
    """The service has no last will: a controller sees the messages stop, and nothing else."""
    broker.start()
    subscriber = Subscriber(broker.port)
    profiles = ("--profile", "occupancy", "--profile", "control")
    try:
        with started(tmp_path, camera, archive, broker.port, *profiles) as service:
            wait_for(lambda: subscriber.on("tc49/layout/sensor") and subscriber.on(f"{OWN}s1"))
            died_at = killed(service, camera)
        dropped = r"Client occupancy-service-\S+ (closed its connection|has exceeded timeout)"
        wait_for(lambda: re.search(dropped, broker.log.read_text(errors="replace")), 15)
        time.sleep(0.5)
        assert [m for m in subscriber.messages if m.at > died_at] == []
    finally:
        subscriber.close()


def test_scoring_pauses_while_the_power_topic_reads_off(
    tmp_path: Path, camera: FakeFfmpeg, archive: Path, broker: Broker
) -> None:
    broker.start()
    topic = "tc49/layout/state/power"
    publisher = Subscriber(broker.port)

    def reasons(service: Service) -> set[str | None]:
        return {entry.get("reason") for entry in service.latest()["l1"].values()}

    try:
        publisher.client.publish(topic, b'{"power": "off"}', qos=1, retain=True).wait_for_publish(5)
        extra = ("--power-topic", topic)
        with started(tmp_path, camera, archive, broker.port, *extra) as service:
            wait_for(lambda: reasons(service) == {"track power off"}, 10)
            publisher.client.publish(topic, b'{"power": "on"}', qos=1, retain=True)
            wait_for(lambda: "track power off" not in reasons(service), 10)
    finally:
        publisher.close()


def test_the_loaded_railroads_archive_is_opened_and_one_with_none_leaves_none(
    tmp_path: Path, camera: FakeFfmpeg, broker: Broker
) -> None:
    archives = tmp_path / "archives"
    archives.mkdir()
    write_archive(archives / "Riverton.r49", SENSORS)
    topic = "tc49/layout/state/railroad"
    broker.start()
    publisher = Subscriber(broker.port)

    def load(name: str, at: str) -> None:
        row = json.dumps({"name": name, "at": at, "built": True}).encode()
        publisher.client.publish(topic, row, qos=1, retain=True).wait_for_publish(5)

    def sensors(service: Service) -> set[str]:
        return set(service.latest()["l1"])

    try:
        load("Riverton", "t1")
        pattern = str(archives / "{railroad}.r49")
        with started(tmp_path, camera, pattern, broker.port, "--profile", "control") as service:
            wait_for(lambda: sensors(service) == set(SENSORS), 30)
            assert manifest_answer(service)[0] == 200

            load("Empty", "t2")
            wait_for(lambda: sensors(service) == set(), 10)
            assert manifest_answer(service) == (404, {"error": "archive/none", "railroad": "Empty"})

            load("Riverton", "t3")
            wait_for(lambda: sensors(service) == set(SENSORS), 10)
    finally:
        publisher.close()


def test_a_create_at_the_archives_path_is_opened(tmp_path: Path, camera: FakeFfmpeg) -> None:
    source = write_archive(tmp_path / "source", SENSORS)
    (tmp_path / "archives").mkdir()
    with started(tmp_path, camera, tmp_path / "archives" / "layout.r49") as service:

        def put(name: str, body: bytes, headers: dict[str, str]) -> str | None:
            url = f"{service.base}/archive/{name}"
            request = urllib.request.Request(url, body, headers, method="PUT")
            with urllib.request.urlopen(request, timeout=5) as answer:
                assert answer.status == 204
                return answer.headers["ETag"]

        put("first.png", b"reference", {"If-None-Match": "*"})
        etag = put("manifest.json", (source / "manifest.json").read_bytes(), {"If-None-Match": "*"})
        assert etag is not None
        put("sensors.json", (source / "sensors.json").read_bytes(), {"If-Match": etag})
        assert manifest_answer(service)[0] == 200
        wait_for(lambda: set(service.latest()["l1"]) == set(SENSORS), 30)


def corpus_answer(service: Service) -> tuple[int, dict[str, Any]]:
    try:
        with urllib.request.urlopen(f"{service.base}/corpus/", timeout=5) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def test_with_an_empty_corpus_folder_the_copy_is_cloned_and_served_and_a_second_start_keeps_it(
    tmp_path: Path, camera: FakeFfmpeg, archive: Path
) -> None:
    remote, commit = bare_r49(tmp_path)
    folder = tmp_path / "corpus"
    folder.mkdir()
    flags = ("--corpus", str(folder), "--corpus-remote", str(remote))
    with started(tmp_path, camera, archive, None, *flags) as service:
        wait_for(lambda: corpus_answer(service)[0] == 200, 30)
        assert corpus_answer(service)[1] == {
            "commit": commit,
            "archives": [
                {"path": YARD, "id": "yard-1", "name": "Alice's Yard"},
                {"path": SHED, "id": "shed-1", "name": "Bob's Shed"},
            ],
        }
    assert (folder / ".git").is_dir()
    changed = folder / "archives" / YARD / "images" / "photo.jpg.json"
    changed.write_text('{"labeled_complete": false}')
    with started(tmp_path, camera, archive, None, *flags) as service:
        wait_for(lambda: corpus_answer(service)[0] == 200, 30)
        url = f"{service.base}/corpus/{YARD}/images/photo.jpg.json"
        with urllib.request.urlopen(url, timeout=5) as response:
            assert response.read() == b'{"labeled_complete": false}'


@pytest.mark.parametrize("flags", [(), ("--corpus=",)])  # An empty one is compose's unset setting.
def test_with_no_corpus_folder_there_is_no_copy(
    tmp_path: Path, camera: FakeFfmpeg, archive: Path, flags: tuple[str, ...]
) -> None:
    with started(tmp_path, camera, archive, None, *flags) as service:
        assert corpus_answer(service) == (404, {"error": "corpus/none"})
        wait_for(lambda: service.latest().get("frame_id"), 30)
        assert manifest_answer(service)[0] == 200
