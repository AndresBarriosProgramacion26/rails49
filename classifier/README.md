# classifier
Per-sensor track occupancy classifier for rails49: patch export, training, the rails49-classifier Python package, and the @rails49/classifier browser package

The classifier sometimes reports a car that is not there, and sometimes misses one. It is not a safety interlock.

## Python package

`rails49-classifier` cuts patches from a frame and scores them with an ONNX model. It runs without Torch. The wheel holds no model.

```python
from pathlib import Path

from classifier import Classifier, Sensor

model = Classifier(Path("model.onnx"))  # On onnxruntime.
results = model.score(frame, [Sensor("s1", x=812.0, y=440.5, heading=0.3)], dpt=16.0)
occupied = results["s1"].p_occupied >= model.threshold
```

`src/classifier/runtime.py` describes the arguments and results.

- A model is an ONNX file and the JSON file beside it, as `uv run train` writes them. The JSON file's `format` must be the one the runtime reads, `classifier.FORMAT`, or the model is refused at load.
- A model is published as a model tag, `classifier.onnx` and `classifier.json`, as rails49/.github's [`docs/MODELS.md`](https://github.com/rails49/.github/blob/main/docs/MODELS.md) describes.
- `Classifier(path, engine="openvino", device="GPU")` runs on OpenVINO. Install the `openvino` extra.

The training code needs the `train` extra.

## Development

- `bin/test.sh` runs the checks and tests a change must pass.
- `bin/check-wheel.sh <out>` builds the wheel into `<out>`, checks it holds no model, and scores a frame with it and a generated model, installed alone with no extras.
- `docs/releasing.md` describes a release.
