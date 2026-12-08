import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import onnxruntime as ort
import pytest
from graphs import write_model

from classifier import FORMAT, Classifier, Sensor

ENGINES_AGREE = 1e-4
"""How far onnxruntime and OpenVINO's CPU device may differ in P(occupied)."""

ONLY_THE_ENGINE = """
import sys
from pathlib import Path
import numpy as np
import classifier

model = classifier.Classifier(Path(sys.argv[2]), engine=sys.argv[1])
frame = np.full((200, 300, 3), 90, dtype=np.uint8)
result = model.score(frame, [classifier.Sensor("a", 100.0, 100.0, 0.0)], 16.0)
assert result["a"].p_occupied is not None
print(",".join(m for m in ["torch", "r49", "onnxruntime", "openvino"] if m in sys.modules))
"""


def a_frame() -> npt.NDArray[np.uint8]:
    """Dark and light regions with noise, so that scores are not all alike."""
    rng = np.random.default_rng(0)
    frame = rng.normal(100, 40, (200, 300, 3))
    frame[60:90, 60:200] += 80
    return np.clip(frame, 0, 255).astype(np.uint8)


@pytest.fixture
def model(tmp_path: Path) -> Path:
    return write_model(tmp_path)


def spy_on_the_model(monkeypatch: pytest.MonkeyPatch) -> list[npt.NDArray[np.float32]]:
    calls: list[npt.NDArray[np.float32]] = []
    run = ort.InferenceSession.run

    def spy(self: ort.InferenceSession, names: Any, feed: dict[str, Any], *args: Any) -> Any:
        calls.append(feed["patches"])
        return run(self, names, feed, *args)

    monkeypatch.setattr(ort.InferenceSession, "run", spy)
    return calls


def test_each_sensor_gets_its_p_occupied_and_its_patch(model: Path):
    sensors = [Sensor("a", 120.0, 75.0, 0.0), Sensor("b", 200.0, 150.0, 1.0)]

    result = Classifier(model).score(a_frame(), sensors, 16.0)

    assert list(result) == ["a", "b"]
    for r in result.values():
        assert r.p_occupied is not None and 0.0 <= r.p_occupied <= 1.0
        assert r.patch is not None and r.patch.shape == (48, 96, 3)
        assert r.patch.dtype == np.uint8


def test_a_sensors_score_does_not_depend_on_the_others_in_its_batch(model: Path):
    a, b = Sensor("a", 120.0, 75.0, 0.0), Sensor("b", 200.0, 150.0, 1.0)
    classifier, frame = Classifier(model), a_frame()

    together = classifier.score(frame, [a, b], 16.0)

    for sensor in (a, b):
        alone = classifier.score(frame, [sensor], 16.0)[sensor.id]
        assert together[sensor.id].p_occupied == pytest.approx(alone.p_occupied, abs=1e-5)


def test_a_sensor_whose_center_is_outside_the_frame_has_no_score_and_no_patch(model: Path):
    sensors = [Sensor("left", -0.5, 100.0, 0.0), Sensor("inside", 100.0, 100.0, 0.0)]

    result = Classifier(model).score(a_frame(), sensors, 16.0)

    assert result["left"].p_occupied is None and result["left"].patch is None
    assert result["inside"].p_occupied is not None


def test_a_frame_with_no_sensor_inside_makes_no_model_call(
    model: Path, monkeypatch: pytest.MonkeyPatch
):
    calls = spy_on_the_model(monkeypatch)

    result = Classifier(model).score(a_frame(), [Sensor("left", -1.0, 100.0, 0.0)], 16.0)

    assert result["left"].p_occupied is None
    assert calls == []


def test_a_sensor_partly_outside_is_scored_with_a_patch_padded_black(model: Path):
    result = Classifier(model).score(a_frame(), [Sensor("edge", 10.0, 100.0, 0.0)], 16.0)["edge"]

    assert result.p_occupied is not None
    assert result.patch is not None
    assert result.patch[:, :30].max() == 0  # The patch's first 30 pixels lie left of the frame.
    assert result.patch[:, 60:].mean() > 50


def test_a_frame_makes_one_model_call_with_one_batch_as_training_feeds_it(
    model: Path, monkeypatch: pytest.MonkeyPatch
):
    calls = spy_on_the_model(monkeypatch)
    sensors = [Sensor(str(i), 60.0 + 40 * i, 100.0, 0.0) for i in range(4)]

    Classifier(model).score(a_frame(), [*sensors, Sensor("out", 400.0, 100.0, 0.0)], 16.0)

    assert len(calls) == 1
    assert calls[0].shape == (4, 3, 48, 96)
    assert calls[0].dtype == np.float32
    assert 0.0 <= calls[0].min() and 0.5 < calls[0].max() <= 1.0


def test_the_threshold_comes_from_the_json_file_beside_the_model(tmp_path: Path):
    assert Classifier(write_model(tmp_path, threshold=0.25)).threshold == 0.25


def test_scoring_on_onnxruntime_and_openvino_cpu_agrees(model: Path):
    sensors = [Sensor(str(i), 30.0 + 40.0 * i, 75.0, 0.3 * i) for i in range(6)]
    frame = a_frame()

    onnxruntime = Classifier(model, engine="onnxruntime").score(frame, sensors, 16.0)
    openvino = Classifier(model, engine="openvino", device="CPU").score(frame, sensors, 16.0)

    expected = [r.p_occupied for r in onnxruntime.values()]
    assert [r.p_occupied for r in openvino.values()] == pytest.approx(expected, abs=ENGINES_AGREE)


def test_openvino_scores_a_batch_of_one(model: Path):
    result = Classifier(model, engine="openvino").score(
        a_frame(), [Sensor("a", 100.0, 100.0, 0.0)], 16.0
    )

    assert result["a"].p_occupied is not None


def test_onnxruntime_refuses_an_openvino_device_name(model: Path):
    with pytest.raises(ValueError, match="GPU"):
        Classifier(model, device="GPU")


def test_an_unknown_engine_is_refused(model: Path):
    with pytest.raises(ValueError, match="torch"):
        Classifier(model, engine="torch")  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize("engine", ["onnxruntime", "openvino"])
def test_only_the_chosen_engine_is_imported_and_never_torch_or_r49(model: Path, engine: str):
    # Run from a fresh interpreter: this test process has imported Torch.
    out = subprocess.run(
        [sys.executable, "-c", ONLY_THE_ENGINE, engine, str(model)],
        capture_output=True,
        text=True,
        check=True,
    )

    assert out.stdout.strip() == engine


def test_a_model_whose_json_states_the_runtimes_format_loads(tmp_path: Path):
    model = Classifier(write_model(tmp_path))

    assert model.score(a_frame(), [Sensor("a", 100.0, 100.0, 0.0)], 16.0)["a"].p_occupied


@pytest.mark.parametrize("found", [FORMAT + 1, "1", None])
def test_a_model_whose_json_states_another_format_or_none_is_refused(tmp_path: Path, found: object):
    with pytest.raises(ValueError, match=rf"format {found!r};.*format {FORMAT}$"):
        Classifier(write_model(tmp_path, format=found))
