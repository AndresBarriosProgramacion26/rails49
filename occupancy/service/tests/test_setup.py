"""What identifies a setup: the processor as the machine names it, and the setup function."""

import json
import platform
import socket
import sys
from importlib.metadata import version
from pathlib import Path

import pytest

from occupancy_service.capture import CaptureStatus, Mode
from occupancy_service.engine_choice import Choice
from occupancy_service.row import FRAMES
from occupancy_service.setup import (
    Processor,
    Setup,
    folder_beside,
    openvino_gpu,
    read_processor,
    setup_in,
    setup_json,
    setup_of,
)

X86_CPUINFO = """processor\t: 0
vendor_id\t: GenuineIntel
model\t\t: 158
model name\t: Intel(R) Core(TM) i7-8700B CPU @ 3.20GHz
flags\t\t: fpu vme de pse

processor\t: 1
model name\t: Intel(R) Core(TM) i7-8700B CPU @ 3.20GHz
"""

PI_CPUINFO = """processor\t: 0
BogoMIPS\t: 108.00
CPU part\t: 0xd08

Hardware\t: BCM2835
Model\t\t: Raspberry Pi 4 Model B Rev 1.4
"""


def test_the_cpu_is_the_model_name_linux_gives(tmp_path: Path) -> None:
    cpuinfo = tmp_path / "cpuinfo"
    cpuinfo.write_text(X86_CPUINFO)

    found = read_processor(cpuinfo, lambda: "Intel(R) UHD Graphics 630 (iGPU)")

    assert found == Processor(
        "Intel(R) Core(TM) i7-8700B CPU @ 3.20GHz", "Intel(R) UHD Graphics 630 (iGPU)"
    )
    assert found.cpu != socket.gethostname()


def test_with_no_model_name_the_cpu_is_the_boards_model(tmp_path: Path) -> None:
    cpuinfo = tmp_path / "cpuinfo"
    cpuinfo.write_text(PI_CPUINFO)

    assert read_processor(cpuinfo, lambda: None) == Processor("Raspberry Pi 4 Model B Rev 1.4")


def test_with_no_cpuinfo_the_cpu_is_the_machine_type(tmp_path: Path) -> None:
    found = read_processor(tmp_path / "missing", lambda: None)

    assert found == Processor(platform.machine())
    assert found.cpu != socket.gethostname()


def test_with_no_openvino_there_is_no_gpu(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "openvino", None)  # import openvino raises ImportError.

    assert openvino_gpu() is None


def test_a_running_camera_gives_the_setup_its_name_usb_id_and_mode_asked() -> None:
    camera = CaptureStatus(
        "ok", 5.0, 30.0, "HD Pro Webcam C920", "046d:082d", Mode(1920, 1080, 30), (1920, 1080)
    )
    processor = Processor("Intel(R) Core(TM) i7-8700B CPU @ 3.20GHz", "Intel(R) UHD Graphics 630")

    found = setup_of((1920, 1080), processor, Choice("openvino", "GPU"), camera)

    assert found == Setup(
        camera_model="HD Pro Webcam C920",
        usb_id="046d:082d",
        mode_asked=Mode(1920, 1080, 30),
        frame_size=(1920, 1080),
        processor=processor,
        engine="openvino",
        device="GPU",
        classifier_version=version("rails49-classifier"),
    )


def test_recorded_frames_give_a_setup_with_no_camera() -> None:
    processor = Processor("Cortex-A72")

    found = setup_of((640, 480), processor, Choice("onnxruntime", "CPU"))

    assert found == Setup(
        camera_model=None,
        usb_id=None,
        mode_asked=None,
        frame_size=(640, 480),
        processor=processor,
        engine="onnxruntime",
        device="CPU",
        classifier_version=version("rails49-classifier"),
    )


def test_with_no_classifier_loaded_the_setup_names_no_engine_device_or_version() -> None:
    found = setup_of(None, Processor("Cortex-A72"), None)

    assert (found.engine, found.device, found.classifier_version) == (None, None, None)


CAMERA_SETUP = Setup(
    camera_model="HD Pro Webcam C920",
    usb_id="046d:082d",
    mode_asked=Mode(1920, 1080, 30),
    frame_size=(1920, 1080),
    processor=Processor("Intel(R) Core(TM) i7-8700B CPU @ 3.20GHz", "Intel(R) UHD Graphics 630"),
    engine="openvino",
    device="GPU",
    classifier_version="0.1.0",
)


def test_a_stored_setup_names_each_field_and_sizes_by_width_and_height() -> None:
    assert setup_json(CAMERA_SETUP) == {
        "camera_model": "HD Pro Webcam C920",
        "usb_id": "046d:082d",
        "mode_asked": {"width": 1920, "height": 1080, "rate_fps": 30},
        "frame_size": {"width": 1920, "height": 1080},
        "processor": {
            "cpu": "Intel(R) Core(TM) i7-8700B CPU @ 3.20GHz",
            "gpu": "Intel(R) UHD Graphics 630",
        },
        "engine": "openvino",
        "device": "GPU",
        "classifier_version": "0.1.0",
    }


def test_a_stored_setup_of_recorded_frames_leaves_out_the_camera_and_the_gpu() -> None:
    recorded = setup_of((640, 480), Processor("Cortex-A72"), Choice("onnxruntime", "CPU"))

    assert setup_json(recorded) == {
        "frame_size": {"width": 640, "height": 480},
        "processor": {"cpu": "Cortex-A72"},
        "engine": "onnxruntime",
        "device": "CPU",
        "classifier_version": version("rails49-classifier"),
    }


@pytest.mark.parametrize(
    "setup",
    [CAMERA_SETUP, setup_of((640, 480), Processor("Cortex-A72"), Choice("onnxruntime", "CPU"))],
    ids=["camera", "recorded frames"],
)
def test_a_stored_setup_reads_back_as_it_was(setup: Setup) -> None:
    assert setup_in(json.loads(json.dumps(setup_json(setup)))) == setup


def test_the_setup_folder_is_beside_the_archive() -> None:
    assert folder_beside("/archives/{railroad}.r49") == Path("/archives/setup")


def test_the_setup_folder_is_in_no_folder_named_from_the_railroad() -> None:
    assert folder_beside("/archives/{railroad}/layout.r49") == Path("/archives/setup")
    assert folder_beside("/archives/{railroad}/2026/layout.r49") == Path("/archives/setup")


def test_the_frames_folder_is_beside_the_archive_in_no_folder_named_from_the_railroad() -> None:
    assert folder_beside("/archives/{railroad}.r49", FRAMES) == Path("/archives/frames")
    assert folder_beside("/archives/{railroad}/layout.r49", FRAMES) == Path("/archives/frames")
