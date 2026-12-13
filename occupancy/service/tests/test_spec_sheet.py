"""spec-sheet against a stub service, with the window replaced."""

import io
import json
import re
import sys
import threading
import types
import urllib.error
from datetime import date
from email.message import Message
from pathlib import Path
from typing import Any

import pytest
from fake_l1 import HEIGHT, WIDTH, FakeScorer, FakeSource, wait_for, write_archive
from stub import Stub, answer, serving

from occupancy_service import spec_sheet
from occupancy_service.capture import Mode
from occupancy_service.flip import Area
from occupancy_service.l1 import L1Loop, L1Settings
from occupancy_service.server import LiveServer, ServerSettings
from occupancy_service.setup import Processor
from occupancy_service.spec_sheet import finish_sheet, write_sheet

# 99 delays of 80 to 178 ms: mean 129, 5th percentile 84.9, 95th 173.1. One flip of the 100
# is not seen.
DELAYS: list[float | None] = [80.0 + i for i in range(99)]
DELAYS.insert(50, None)


class FakeScreen:
    """Records each colour shown, white or not. The person asks to stop at show ``stop_at``."""

    def __init__(self, stop_at: int | None = None) -> None:
        self.shown: list[bool] = []
        self.stop_at = stop_at
        self.closed = False

    def show(self, white: bool) -> bool:
        self.shown.append(white)
        return len(self.shown) != self.stop_at

    def close(self) -> None:
        self.closed = True


def running() -> dict[str, Any]:
    return answer() | {
        "classifier": {"engine": "openvino", "device": "GPU", "version": "0.1.0"},
        "detector": {
            "state": "ok",
            "engine": "openvino",
            "device": "CPU",
            "model": "detector-0.3.onnx",
        },
        "processor": {"cpu": "Intel(R) Core(TM) i7-8700B CPU @ 3.20GHz", "gpu": "UHD 630"},
        "timings": {
            "rate_fps": 24.5,
            "sensors": 42,
            "service_delay_ms": 46,
            "service_spread_ms": 9,
            "report_delay_ms": 131,
            "spread_ms": 38,
        },
        "camera": {
            "state": "ok",
            "rate_fps": 25,
            "model": "HD Pro Webcam C920",
            "usb_id": "046d:082d",
            "mode_asked": {"width": 1920, "height": 1080, "rate_fps": 25},
            "mode_got": {"width": 1920, "height": 1080},
        },
    }


def bench() -> dict[str, Any]:
    count = {"frames": 300, "p5_ms": 29.0, "p95_ms": 33.5, "longest_ms": 41.0}
    return {
        "counts": [
            count | {"sensors_asked": 0, "sensors_scored": 0, "mean_ms": 30.0, "from_line_ms": 0},
            count
            | {"sensors_asked": 1000, "sensors_scored": 998, "mean_ms": 79.9, "from_line_ms": 0},
        ],
        # 40 ms, the frame interval at 25 fps, is reached at 200 sensors.
        "fit": {"fixed_ms": 30.0, "per_sensor_ms": 0.05},
    }


def service_ms(frame: int) -> float:
    """40 to 49 ms from one frame to the next, and 500 ms for frame 30."""
    return 500.0 if frame == 30 else 40.0 + frame % 10


def readings() -> list[dict[str, Any]]:
    """60 answers a second apart, on a service that scores a frame a second: each holds the
    service times of its window's two frames, so all but the first and last frame come twice."""
    return [
        running() | {"times": {f"f-{frame}": service_ms(frame) for frame in (second, second + 1)}}
        for second in range(60)
    ]


def stub(first: float | None = 500.0, delays: list[float | None] | None = None) -> Stub:
    answers = [first, *(DELAYS if delays is None else delays)]
    return Stub(
        readings=readings(),
        flip_answers=answers,
        setup={"camera_delay": {"count": 99}, "bench": bench()},
    )


def sheet(
    stub: Stub, tmp_path: Path, firmware: str | None = None, screen: FakeScreen | None = None
) -> tuple[Path, str]:
    with serving(stub) as base:
        path = write_sheet(
            base,
            "Studio Display",
            firmware,
            tmp_path,
            screen or FakeScreen(),
            wait=lambda _: None,
            flips=len(DELAYS) + 1,
        )
    return path, path.read_text()


def section(text: str, heading: str) -> str:
    return text.split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0]


def test_the_sheet_holds_the_setup(tmp_path: Path) -> None:
    _, text = sheet(stub(), tmp_path)

    setup = section(text, "Setup")
    for shown in [
        "HD Pro Webcam C920",
        "046d:082d",
        "1920 × 1080 at 25 fps",
        "1920 × 1080 at 25.0 fps",
        "Intel(R) Core(TM) i7-8700B CPU @ 3.20GHz",
        "UHD 630",
        "openvino on GPU, version 0.1.0",
        "| Detector | detector-0.3.onnx, openvino on CPU |",
    ]:
        assert shown in setup


def test_a_detector_with_no_model_named_is_on_the_sheet_by_engine_and_device(
    tmp_path: Path,
) -> None:
    served = stub()
    served.readings = [
        running() | {"detector": {"state": "ok", "engine": "openvino", "device": "CPU"}}
    ]

    _, text = sheet(served, tmp_path)

    assert "| Detector | openvino on CPU |" in section(text, "Setup")


def test_the_sheet_holds_the_camera_delay_and_the_round_trip(tmp_path: Path) -> None:
    _, text = sheet(stub(), tmp_path)

    delay = section(text, "Camera delay")
    assert "| 99 | 129.0 ms | 88.2 ms | 178.0 ms |" in delay
    assert "Studio Display" in delay
    assert "includes the screen's own delay" in delay


def test_the_round_trip_is_the_time_of_a_setup_request_in_ms(tmp_path: Path) -> None:
    served = stub()
    served.hold_setup = 0.02

    _, text = sheet(served, tmp_path)

    found = re.search(
        r"round trip to the service: mean ([\d.]+) ms, longest ([\d.]+) ms, over 10 requests",
        section(text, "Camera delay"),
    )
    assert found is not None
    mean, longest = float(found[1]), float(found[2])
    assert 20 <= mean <= longest < 500
    # Ten timed, and one more for the bench result.
    assert served.requests.count("/base/setup") == 11


def test_flips_are_0_5_to_1_5_s_apart_and_readings_1_s(tmp_path: Path) -> None:
    waits: list[float] = []
    with serving(stub()) as base:
        write_sheet(base, "Studio Display", None, tmp_path, FakeScreen(), waits.append, flips=101)

    # One wait before the first flip, one after each of the 101 flips, one after each reading.
    flips, readings = waits[1:102], waits[102:]
    # A wait is the interval less the time the flip's request took, a few ms here.
    assert all(0.3 < wait <= 1.5 for wait in flips)
    assert min(flips) < 0.7 and max(flips) > 1.3
    assert readings == [1] * 60


def test_the_sheet_holds_the_bench_and_where_its_prediction_stops(tmp_path: Path) -> None:
    _, text = sheet(stub(), tmp_path)

    bench = section(text, "Bench")
    assert "| 0 | 0 | 300 | 30.0 ms | 4.5 ms | 41.0 ms | 0.0 ms |" in bench
    assert "| 1000 | 998 | 300 | 79.9 ms | 4.5 ms | 41.0 ms | 0.0 ms |" in bench
    assert "30.0 ms plus 0.050 ms per sensor" in bench
    assert "40.0 ms" in bench
    assert "200 sensors" in bench


def test_the_sheet_holds_the_running_service_over_its_readings(tmp_path: Path) -> None:
    _, text = sheet(stub(), tmp_path)

    service = section(text, "Running service")
    assert "| Frame rate | 24.5 fps | | 60 | |" in service
    assert "| Sensors | 42 | | 60 | |" in service
    # 61 frames: 60 of 40 to 49 ms, six at each, and one of 500 ms. They sum to 3170 ms. The
    # 5th percentile is 40 ms and the 95th 49 ms.
    assert "| Service delay | 52.0 ms | 9.0 ms | 61 | 500.0 ms |" in service
    # Each with each of the 99 camera delays of 80 to 178 ms, whose mean is 129 ms. Of the
    # 6039 sums, 270 are below 129 ms and 369 above 220 ms, so those are the 5th and 95th
    # percentile.
    assert "| Report delay | 181.0 ms | 91.0 ms | 6039 | 678.0 ms |" in service


def test_the_sheet_reads_a_skipped_frames_wait_from_the_running_service(tmp_path: Path) -> None:
    """The service itself, with the L1 loop's fake frame source and scorer: the second frame
    waited behind one the loop skipped while it scored the first."""
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source, release = FakeSource(), threading.Event()
    source.model, source.usb_id = "HD Pro Webcam C920", "046d:082d"
    source.mode_asked = Mode(WIDTH, HEIGHT, 25)
    scorer = FakeScorer({"s1": 0.9}, release)
    loop = L1Loop(L1Settings(archive), source, scorer)
    server = LiveServer(
        ServerSettings(port=0), loop, processor=Processor("Cortex-A72"), setup=tmp_path / "setup"
    )
    loop.start()
    server.start()
    try:
        source.show()
        assert scorer.started.acquire(timeout=5)
        source.show(age_ms=1000)  # Skipped: it arrives while the first frame is scored.
        newest = source.show()
        release.set()
        wait_for(lambda: loop.latest().frame == newest)
        base = f"http://127.0.0.1:{server.port}/live"
        path = finish_sheet(base, None, None, tmp_path, None, lambda _: None, window=1)
    finally:
        release.set()
        server.stop()
        loop.stop()

    service = section(path.read_text(), "Running service")
    found = re.search(r"\| Service delay \| .+ \| 2 \| ([0-9.]+) ms \|", service)
    assert found is not None
    assert 1000 <= float(found[1]) < 1500


def test_a_service_that_gives_no_times_has_no_delay_on_the_sheet(tmp_path: Path) -> None:
    served = stub()
    served.readings = [running()]

    _, text = sheet(served, tmp_path)

    service = section(text, "Running service")
    assert "| Frame rate | 24.5 fps | | 60 | |" in service
    assert "| Service delay | not reported | | 0 | |" in service
    assert "| Report delay | not reported | | 0 | |" in service


def test_the_sheet_is_dated(tmp_path: Path) -> None:
    _, text = sheet(stub(), tmp_path)

    assert date.today().isoformat() in text


def test_the_screen_flips_101_times_and_the_first_answer_is_not_sent(tmp_path: Path) -> None:
    served, screen = stub(first=500.0), FakeScreen()

    sheet(served, tmp_path, screen=screen)

    assert served.requests.count("/base/flip") == 101
    flips = screen.shown[1:]
    assert len(flips) == 101
    assert all(white != after for white, after in zip(flips, flips[1:], strict=False))
    [sent] = served.camera_delays
    assert 500.0 not in sent["samples_ms"]
    assert sent["samples_ms"] == [ms for ms in DELAYS if ms is not None]
    assert sent["screen"] == "Studio Display"


def test_a_flip_answered_null_is_left_out_and_the_count_says_how_many_were_kept(
    tmp_path: Path,
) -> None:
    delays: list[float | None] = [None] * 40 + [100.0] * 60
    served = stub(delays=delays)

    _, text = sheet(served, tmp_path)

    assert served.camera_delays[0]["samples_ms"] == [100.0] * 60
    assert "| 60 | 100.0 ms | 0.0 ms | 100.0 ms |" in section(text, "Camera delay")


def test_a_service_that_stores_no_delay_for_a_stream_still_gets_its_sheet(tmp_path: Path) -> None:
    served = stub()
    served.camera_delay_status = 409

    _, text = sheet(served, tmp_path)

    assert "| 99 | 129.0 ms | 88.2 ms | 178.0 ms |" in section(text, "Camera delay")
    assert "| Report delay | 181.0 ms | 91.0 ms | 6039 | 678.0 ms |" in text


def test_a_service_that_refuses_the_delays_for_another_reason_gets_no_sheet(
    tmp_path: Path,
) -> None:
    served = stub()
    served.camera_delay_status = 422

    with pytest.raises(urllib.error.HTTPError):
        sheet(served, tmp_path)

    assert list(tmp_path.glob("*.md")) == []


def test_with_no_stored_bench_result_the_sheet_says_not_run(tmp_path: Path) -> None:
    served = stub()
    served.setup = {"camera_delay": {"count": 99}}

    _, text = sheet(served, tmp_path)

    assert section(text, "Bench").strip() == "Not run."


def test_firmware_is_marked_as_given(tmp_path: Path) -> None:
    _, given = sheet(stub(), tmp_path / "given", firmware="1.0.4")
    _, not_given = sheet(stub(), tmp_path / "not-given")

    assert "| Firmware | 1.0.4 (as given) |" in given
    assert "| Firmware | not given |" in not_given


def test_the_base_url_and_its_host_are_nowhere_on_the_sheet(tmp_path: Path) -> None:
    with serving(stub()) as base:
        path = write_sheet(base, "Studio Display", None, tmp_path, FakeScreen(), lambda _: None)
    text = path.read_text()

    assert base not in text
    assert "127.0.0.1" not in text
    assert "http" not in text


def test_the_file_is_named_from_the_camera_the_mode_and_the_processor(tmp_path: Path) -> None:
    path, _ = sheet(stub(), tmp_path)

    assert (
        path
        == tmp_path / "hd-pro-webcam-c920-1920x1080-25fps-intel-r-core-tm-i7-8700b-cpu-3-20ghz.md"
    )


def samples_file(folder: Path) -> Path:
    [path] = folder.glob("flips-*.txt")
    return path


def test_the_screen_flips_11_times_by_default(tmp_path: Path) -> None:
    served = stub()

    with serving(served) as base:
        write_sheet(base, "Studio Display", None, tmp_path, FakeScreen(), lambda _: None)

    assert served.requests.count("/base/flip") == 11
    assert served.camera_delays[0]["samples_ms"] == DELAYS[:10]


def test_each_flip_is_written_to_the_samples_file_as_it_arrives(tmp_path: Path) -> None:
    written: list[list[str]] = []

    def wait(_: float) -> None:
        written.append(samples_file(tmp_path).read_text().splitlines())

    with serving(stub(delays=[100.0, None, 102.0])) as base:
        write_sheet(base, "Studio Display", None, tmp_path, FakeScreen(), wait, flips=4)

    # One wait before the first flip, then one after each.
    assert written[:5] == [
        [],
        ["500.0"],
        ["500.0", "100.0"],
        ["500.0", "100.0", "null"],
        ["500.0", "100.0", "null", "102.0"],
    ]


def test_a_stop_keeps_and_stores_the_delays_so_far_and_closes_the_window_first(
    tmp_path: Path,
) -> None:
    # The first show is the black before the first flip, so the fifth flip is asked to stop.
    served, screen = stub(), FakeScreen(stop_at=6)
    closed: list[bool] = []

    with serving(served) as base:
        path = write_sheet(
            base, "Studio Display", None, tmp_path, screen, lambda _: closed.append(screen.closed)
        )

    assert served.requests.count("/base/flip") == 4
    assert served.camera_delays[0]["samples_ms"] == [80.0, 81.0, 82.0]
    assert "3 of 3 flips were seen" in section(path.read_text(), "Camera delay")
    assert samples_file(tmp_path).read_text().splitlines() == ["500.0", "80.0", "81.0", "82.0"]
    # Five waits while flipping, then 60 readings with the window closed.
    assert closed == [False] * 5 + [True] * 60


def test_ctrl_c_while_flipping_keeps_and_stores_the_delays_so_far(tmp_path: Path) -> None:
    served = stub()
    waits = 0

    def wait(_: float) -> None:
        nonlocal waits
        waits += 1
        if waits == 3:
            raise KeyboardInterrupt

    with serving(served) as base:
        write_sheet(base, "Studio Display", None, tmp_path, FakeScreen(), wait)

    assert served.requests.count("/base/flip") == 2
    assert served.camera_delays[0]["samples_ms"] == [80.0]


def test_a_stop_before_any_delay_stores_none_and_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    served = stub()

    with serving(served) as base:
        path = write_sheet(
            base, "Studio Display", None, tmp_path, FakeScreen(stop_at=3), lambda _: None
        )

    assert served.requests.count("/base/flip") == 1
    assert served.camera_delays == []
    assert "no delay was measured" in capsys.readouterr().err
    text = path.read_text()
    assert "0 of 0 flips were seen" in section(text, "Camera delay")
    assert "| Report delay | not reported | | 0 | |" in text


def test_a_samples_file_finishes_the_sheet_with_no_flipping(tmp_path: Path) -> None:
    served = stub()

    with serving(served) as base:
        path = finish_sheet(
            base, "Studio Display", None, tmp_path, [500.0, 80.0, None, 82.0], lambda _: None
        )

    assert "/base/flip" not in served.requests
    assert served.camera_delays == [{"samples_ms": [80.0, 82.0], "screen": "Studio Display"}]
    assert "| 2 | 81.0 ms |" in section(path.read_text(), "Camera delay")


def test_the_command_line_takes_flips_samples_and_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[Any, ...]] = []
    monkeypatch.setattr(spec_sheet, "TkScreen", FakeScreen)
    monkeypatch.setattr(
        spec_sheet,
        "write_sheet",
        lambda *_, flips, window, area: calls.append(("flips", flips, window, area))
        or tmp_path / "sheet.md",
    )
    monkeypatch.setattr(
        spec_sheet,
        "finish_sheet",
        lambda *args, window: calls.append(("answers", args[4], window)) or tmp_path / "sheet.md",
    )
    samples = tmp_path / "flips.txt"
    samples.write_text("500.0\n80.0\nnull\n")

    spec_sheet.main(["http://box/live", "--screen", "Studio Display"])
    spec_sheet.main(["http://box/live", "--screen", "Studio Display", "--flips", "5"])
    spec_sheet.main(["http://box/live", "--screen", "Studio Display", "--samples", str(samples)])
    spec_sheet.main(["http://box/live", "--screen", "Studio Display", "--window", "5"])
    spec_sheet.main(["http://box/live", "--screen", "Studio Display", "--area", "8,16,64,48"])

    assert calls == [
        ("flips", 11, 60, None),
        ("flips", 5, 60, None),
        ("answers", [500.0, 80.0, None], 60),
        ("flips", 11, 5, None),
        ("flips", 11, 60, Area(x=8, y=16, width=64, height=48)),
    ]


@pytest.mark.parametrize("area", ["8,16,64", "8,16,64,48,1", "8,16,64,4.5", "a,b,c,d"])
def test_an_area_that_is_not_four_whole_numbers_is_a_usage_error(
    area: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        spec_sheet.main(["http://box/live", "--screen", "Studio Display", "--area", area])

    assert "argument --area: give x,y,width,height in whole frame pixels" in capsys.readouterr().err


def test_a_refusal_s_body_is_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    refusal = b'{"error": "area/frame", "reason": "the frame is 1920 \xc3\x97 1080"}'

    def refused(*_: Any, **__: Any) -> Path:
        raise urllib.error.HTTPError(
            "http://box/live/flip", 422, "Unprocessable Entity", Message(), io.BytesIO(refusal)
        )

    monkeypatch.setattr(spec_sheet, "TkScreen", FakeScreen)
    monkeypatch.setattr(spec_sheet, "write_sheet", refused)

    with pytest.raises(SystemExit) as exited:
        spec_sheet.main(["http://box/live", "--screen", "Studio Display", "--area", "0,0,2000,10"])

    assert exited.value.code == (
        "spec-sheet: HTTP Error 422: Unprocessable Entity:"
        ' {"error": "area/frame", "reason": "the frame is 1920 × 1080"}'
    )


def test_with_an_area_every_flip_sends_it(tmp_path: Path) -> None:
    served = stub()
    with serving(served) as base:
        write_sheet(
            base,
            "Studio Display",
            None,
            tmp_path,
            FakeScreen(),
            wait=lambda _: None,
            flips=4,
            window=1,
            area=Area(x=8, y=16, width=64, height=48),
        )

    sent = {"area": {"x": 8, "y": 16, "width": 64, "height": 48}}
    assert [json.loads(body) for body in served.flip_bodies] == [sent] * 4


def test_with_no_area_a_flip_sends_no_body(tmp_path: Path) -> None:
    served = stub()
    with serving(served) as base:
        write_sheet(
            base, "Studio Display", None, tmp_path, FakeScreen(), lambda _: None, flips=4, window=1
        )

    assert served.flip_bodies == [b""] * 4


def test_with_flips_and_the_default_window_the_sheet_is_laid_out_as_before(
    tmp_path: Path,
) -> None:
    _, text = sheet(stub(), tmp_path)

    assert re.findall(r"^## (.+)$", text, re.MULTILINE) == [
        "Setup",
        "Camera delay",
        "Bench",
        "Running service",
    ]
    assert section(text, "Camera delay").startswith(
        "\nFrom the screen flipping to the frame that shows it reaching the service. The screen"
        " was Studio Display, and the figure includes the screen's own delay. 99 of 100 flips"
        " were seen.\n\n| Flips | Mean | Spread | Longest |\n"
    )
    assert section(text, "Running service") == (
        "\n`latest` was read 60 times, one a second. The frame rate and the sensors are the means"
        " of those readings. The service delay is over every frame scored in that time. The"
        " report delay is over every such frame's service delay added to every camera delay"
        " above.\n"
        "\n"
        "| Figure | Mean | Spread | Samples | Longest |\n"
        "| :--- | ---: | ---: | ---: | ---: |\n"
        "| Frame rate | 24.5 fps | | 60 | |\n"
        "| Sensors | 42 | | 60 | |\n"
        "| Service delay | 52.0 ms | 9.0 ms | 61 | 500.0 ms |\n"
        "| Report delay | 181.0 ms | 91.0 ms | 6039 | 678.0 ms |\n"
    )


def test_a_window_of_5_s_reads_latest_5_times(tmp_path: Path) -> None:
    served = stub()
    waits: list[float] = []

    with serving(served) as base:
        path = write_sheet(
            base, "Studio Display", None, tmp_path, FakeScreen(), waits.append, window=5
        )

    assert served.requests.count("/base/latest?times=1") == 5
    # One wait before the first flip and one after each of the 11, then one after each reading.
    assert waits[12:] == [1] * 5
    assert "`latest` was read 5 times" in section(path.read_text(), "Running service")


def test_with_no_flips_the_sheet_has_no_camera_delay_and_no_report_delay(
    tmp_path: Path,
) -> None:
    served = stub()

    with serving(served) as base:
        path = finish_sheet(base, None, None, tmp_path, None, lambda _: None)
    text = path.read_text()

    assert "/base/flip" not in served.requests
    assert served.camera_delays == []
    delay = section(text, "Camera delay")
    assert "The camera delay was not measured." in delay
    assert "Flips" not in delay
    service = section(text, "Running service")
    assert "| Frame rate | 24.5 fps | | 60 | |" in service
    assert "| Service delay | 52.0 ms | 9.0 ms | 61 | 500.0 ms |" in service
    assert "report delay" not in service.lower()


def test_no_flips_opens_no_window_and_needs_no_screen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[Any, ...]] = []

    def no_window() -> None:
        raise AssertionError("a window was opened")

    monkeypatch.setattr(spec_sheet, "TkScreen", no_window)
    monkeypatch.setattr(
        spec_sheet,
        "finish_sheet",
        lambda *args, window: calls.append((args[1], args[4], window)) or tmp_path / "sheet.md",
    )

    spec_sheet.main(["http://box/live", "--no-flips", "--window", "900"])

    assert calls == [(None, None, 900)]


def test_without_no_flips_the_screen_is_required(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        spec_sheet.main(["http://box/live"])

    assert "--screen" in capsys.readouterr().err


class FakeRoot:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self.bindings: dict[str, Any] = {}

    def __getattr__(self, name: str) -> Any:
        def call(*args: Any, **kwargs: Any) -> Any:
            self.calls.append((name, *args, *kwargs.items()))
            return {"winfo_screenwidth": 2560, "winfo_screenheight": 1440}.get(name)

        return call

    def bind(self, key: str, handler: Any) -> None:
        self.bindings[key] = handler


def test_the_window_is_borderless_topmost_and_the_size_of_the_screen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = FakeRoot()
    monkeypatch.setitem(sys.modules, "tkinter", types.SimpleNamespace(Tk=lambda: root))

    screen = spec_sheet.TkScreen()

    assert ("overrideredirect", True) in root.calls
    assert ("geometry", "2560x1440+0+0") in root.calls
    assert ("attributes", "-topmost", True) in root.calls
    assert not any("-fullscreen" in call for call in root.calls)
    assert ("focus_force",) in root.calls
    assert screen.show(True)
    root.bindings["<Escape>"]()
    assert not screen.show(False)
