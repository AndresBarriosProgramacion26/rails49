"""What identifies a setup: the camera, the processor, the engine and the classifier. A spec sheet
names one, and a stored result is used only on the setup it was measured on."""

import platform
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from functools import cache
from importlib.metadata import version
from pathlib import Path
from typing import Any

from occupancy_service.capture import CaptureStatus, Mode
from occupancy_service.engine_choice import Choice
from occupancy_service.railroad import PLACEHOLDER

_CLASSIFIER = "rails49-classifier"
_CPU_KEYS = ("model name", "Model")  # x86 names the CPU; a Raspberry Pi names only its board.
_GPU = "GPU"
FOLDER = "setup"  # The folder of stored results, beside the archives.


@dataclass(frozen=True)
class Processor:
    """The model names of the CPU and the GPU, None where there is no GPU."""

    cpu: str
    gpu: str | None = None


@dataclass(frozen=True)
class Setup:
    """What a measurement ran on. The camera's fields are None for a stream, or with no camera.
    The engine, device and classifier version are None while no model has loaded."""

    camera_model: str | None
    usb_id: str | None
    mode_asked: Mode | None
    frame_size: tuple[int, int] | None
    processor: Processor
    engine: str | None
    device: str | None
    classifier_version: str | None


def setup_of(
    frame_size: tuple[int, int] | None,
    processor: Processor,
    classifier: Choice | None,
    camera: CaptureStatus | None = None,
) -> Setup:
    """The setup of frames at ``frame_size``, scored on ``processor`` where ``classifier`` runs.
    ``camera`` gives the camera's model, USB id and mode asked; without it there are none, as
    for recorded frames."""
    return Setup(
        camera_model=None if camera is None else camera.model,
        usb_id=None if camera is None else camera.usb_id,
        mode_asked=None if camera is None else camera.mode_asked,
        frame_size=frame_size,
        processor=processor,
        engine=None if classifier is None else classifier.engine,
        device=None if classifier is None else classifier.device,
        classifier_version=None if classifier is None else classifier_version(),
    )


def setup_json(setup: Setup) -> dict[str, Any]:
    """``setup`` as a stored result holds it: a size as ``{width, height}``, and no field where
    it has none."""
    stored = {
        "camera_model": setup.camera_model,
        "usb_id": setup.usb_id,
        "mode_asked": None if setup.mode_asked is None else asdict(setup.mode_asked),
        "frame_size": None if setup.frame_size is None else _size(setup.frame_size),
        "processor": {k: v for k, v in asdict(setup.processor).items() if v is not None},
        "engine": setup.engine,
        "device": setup.device,
        "classifier_version": setup.classifier_version,
    }
    return {k: v for k, v in stored.items() if v is not None}


def setup_in(stored: Mapping[str, Any]) -> Setup:
    """The setup that ``setup_json`` gave ``stored``. Raises what a key or a type that is not
    there raises."""
    mode, size = stored.get("mode_asked"), stored.get("frame_size")
    return Setup(
        camera_model=stored.get("camera_model"),
        usb_id=stored.get("usb_id"),
        mode_asked=None if mode is None else Mode(**mode),
        frame_size=None if size is None else (size["width"], size["height"]),
        processor=Processor(**stored["processor"]),
        engine=stored.get("engine"),
        device=stored.get("device"),
        classifier_version=stored.get("classifier_version"),
    )


def folder_beside(archive: str, name: str = FOLDER) -> Path:
    """The folder ``name``, the setup folder by default, beside the archive at ``archive``: in
    the last folder of its path that is not named from the railroad."""
    folder = Path(archive).parent
    while PLACEHOLDER in str(folder):
        folder = folder.parent
    return folder / name


@cache
def classifier_version() -> str:
    """The version of the installed classifier package."""
    return version(_CLASSIFIER)


def read_processor(
    cpuinfo: Path = Path("/proc/cpuinfo"), gpu: Callable[[], str | None] | None = None
) -> Processor:
    """The CPU as ``cpuinfo`` names it, or the machine type where it names none, and the GPU as
    ``gpu`` names it, ``openvino_gpu`` by default."""
    return Processor(_cpu(cpuinfo) or platform.machine(), (gpu or openvino_gpu)())


def openvino_gpu() -> str | None:
    """The name OpenVINO gives its GPU. None with no OpenVINO, or no GPU it can use."""
    try:
        import openvino
    except ImportError:
        return None
    try:
        core = openvino.Core()
        if _GPU not in core.available_devices:
            return None
        return str(core.get_property(_GPU, "FULL_DEVICE_NAME"))
    except Exception:  # What a GPU's driver raises is its own to choose.
        return None


def _size(size: tuple[int, int]) -> dict[str, int]:
    width, height = size
    return {"width": width, "height": height}


def _cpu(cpuinfo: Path) -> str | None:
    try:
        text = cpuinfo.read_text()
    except OSError:
        return None
    found: dict[str, str] = {}
    for line in text.splitlines():
        key, _, value = line.partition(":")
        found.setdefault(key.strip(), value.strip())
    return next((found[key] for key in _CPU_KEYS if found.get(key)), None)
