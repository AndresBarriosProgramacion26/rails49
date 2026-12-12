import json
import sys

import onnx
import pytest
import yaml
from onnx import TensorProto, helper

import export_onnx
from export_onnx import (
    R49_DATA,
    REPO,
    check_input_shape,
    input_shape,
    write_runtime_config,
)

CANVAS = yaml.safe_load((REPO / "config.yaml").read_text())["detector"]["canvas"]


def test_the_export_input_is_one_tile_at_the_canvas_square():
    assert input_shape() == (1, 3, CANVAS, CANVAS)


def graph_with_input(path, shape):
    x = helper.make_tensor_value_info("images", TensorProto.FLOAT, shape)
    y = helper.make_tensor_value_info("y", TensorProto.FLOAT, shape)
    graph = helper.make_graph(
        [helper.make_node("Identity", ["images"], ["y"])], "g", [x], [y]
    )
    model = helper.make_model(
        graph, opset_imports=[helper.make_opsetid("", 17)], ir_version=8
    )
    onnx.save(model, str(path))
    return path


def test_check_input_shape_accepts_the_canvas_square(tmp_path):
    check_input_shape(graph_with_input(tmp_path / "m.onnx", [1, 3, CANVAS, CANVAS]))


@pytest.mark.parametrize(
    "shape", [[1, 3, 544, 960], [1, 3, "height", "width"], [1, 3, CANVAS, 1024]]
)
def test_check_input_shape_refuses_any_other(tmp_path, shape):
    with pytest.raises(SystemExit, match="detector.canvas"):
        check_input_shape(graph_with_input(tmp_path / "m.onnx", shape))


def test_the_file_beside_a_model_holds_config_yaml_and_the_gauge(tmp_path):
    written = write_runtime_config(tmp_path / "detector.onnx")
    assert written == tmp_path / "detector.json"

    config = yaml.safe_load((REPO / "config.yaml").read_text())
    detector = config["detector"]
    fields = json.loads(written.read_text())
    del fields["format"]  # Checked against conformance/model.json below.
    assert fields == {
        "canvas": detector["canvas"],
        "dpt": detector["dpt"],
        "tile_overlap_mm": detector["tile_overlap_mm"],
        "confidence_threshold": detector["confidence_threshold"],
        "nms_iou": detector["nms_iou"],
        "classes": detector["classes"],
        "standard_width": config["layout"]["standard_width"],
        "standard_gauge": json.loads(R49_DATA.read_text())["standard_gauge"],
    }


def test_the_file_beside_a_model_has_the_fields_the_run_time_loads(tmp_path):
    # rails49-detector loads conformance/model.json with the reader that refuses
    # a missing or an extra field.
    written = write_runtime_config(tmp_path / "detector.onnx")
    shared = json.loads((REPO / "conformance" / "model.json").read_text())
    assert set(json.loads(written.read_text())) == set(shared)


def test_the_file_beside_a_model_states_the_format_both_runtimes_read(tmp_path):
    written = write_runtime_config(tmp_path / "detector.onnx")
    shared = json.loads((REPO / "conformance" / "model.json").read_text())
    assert json.loads(written.read_text())["format"] == shared["format"]


def fake_training(tmp_path, monkeypatch):
    """Weights whose export writes a graph at the canvas, and return their path."""
    weights = tmp_path / "best.pt"
    weights.touch()

    class FakeYolo:
        def __init__(self, _weights):
            pass

        def export(self, **_options):
            return graph_with_input(tmp_path / "best.onnx", [1, 3, CANVAS, CANVAS])

    monkeypatch.setattr(export_onnx, "YOLO", FakeYolo)
    return weights


def test_the_export_writes_the_fp32_model_and_its_file_and_nothing_else(
    tmp_path, monkeypatch
):
    weights = fake_training(tmp_path, monkeypatch)
    out = tmp_path / "models"
    monkeypatch.setattr(
        sys, "argv", ["export_onnx.py", "--weights", str(weights), "--out", str(out)]
    )
    export_onnx.main()

    assert sorted(p.name for p in out.iterdir()) == ["detector.json", "detector.onnx"]
