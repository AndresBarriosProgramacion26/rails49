"""A small ONNX graph that stands in for a classifier, since CI holds none.

Run as a script, it writes `model.onnx` and `model.json` into a directory, for
`bin/check-wheel.sh`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import onnx
from onnx import TensorProto, helper

from classifier import FORMAT

SETTINGS = {"format": FORMAT, "across_g": 3.0, "along_g": 6.0, "dpt": 16.0, "threshold": 0.5}


def write_model(directory: Path, **settings: object) -> Path:
    """Write a graph that scores each patch by its mean brightness, with its JSON
    file. ``settings`` replace those of ``SETTINGS``; one set to ``None`` is left out."""
    merged = {k: v for k, v in {**SETTINGS, **settings}.items() if v is not None}
    height = int(SETTINGS["across_g"] * SETTINGS["dpt"])
    width = int(SETTINGS["along_g"] * SETTINGS["dpt"])
    nodes = [
        helper.make_node("ReduceMean", ["patches"], ["mean"], axes=[1, 2, 3], keepdims=0),
        helper.make_node("Mul", ["mean", "gain"], ["scaled"]),
        helper.make_node("Sub", ["scaled", "offset"], ["logit"]),
        helper.make_node("Sigmoid", ["logit"], ["occupied"]),
    ]
    graph = helper.make_graph(
        nodes,
        "brightness",
        [helper.make_tensor_value_info("patches", TensorProto.FLOAT, ["batch", 3, height, width])],
        [helper.make_tensor_value_info("occupied", TensorProto.FLOAT, ["batch"])],
        [
            helper.make_tensor("gain", TensorProto.FLOAT, [], [8.0]),
            helper.make_tensor("offset", TensorProto.FLOAT, [], [4.0]),
        ],
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)], ir_version=8)
    path = directory / "model.onnx"
    onnx.save(model, str(path))
    path.with_suffix(".json").write_text(json.dumps(merged))
    return path


if __name__ == "__main__":
    print(write_model(Path(sys.argv[1])))
