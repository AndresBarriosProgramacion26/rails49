# rails49-detector

The [rails49 occupancy](https://github.com/rails49/occupancy) detector's runtime
in Python, with no Torch. Given a frame and its DPT, it returns L0: every car the
model found, in that frame's pixels.

Warning: the detector sometimes misses rolling stock and sometimes reports
trains where there are none. It is not a safety interlock. Responsibility for
safe operation rests with the user.

```python
from detector import Detector

detector = Detector("detector.onnx")
for car in detector.detect(frame, dpt):  # frame: height × width × RGB, uint8
    print(car["centre"], car["length"], car["angle"], car["class"], car["confidence"])

detector.car_width_px(dpt)
```

The wheel holds no model. A model is an ONNX file with a JSON file of the same stem
beside it, published under a model tag of
[rails49/detector](https://github.com/rails49/detector)
([`docs/MODELS.md`](https://github.com/rails49/.github/blob/main/docs/MODELS.md)). The JSON
file states its `format`. `Detector` reads `detector-1` and refuses another, or
none.

The engine is onnxruntime by default. For OpenVINO, install
`rails49-detector[openvino]` and pass the engine and a device name:

```python
Detector("detector.onnx", engine="openvino", device="GPU")
```

`threads` is the most threads a `detect` call uses, for the model and for the
libvips resample. libvips has one thread pool per process, so the count holds
for every `Detector` in the process and for any other use of libvips there.
With no count, each library keeps its own default.

```python
Detector("detector.onnx", engine="openvino", threads=2)
```

`SPEC.md` in the repository has the requirements.

## License

AGPL-3.0-only, because the detector is fine-tuned from
[Ultralytics YOLO](https://github.com/ultralytics/ultralytics) weights. See the
repository's
[ADR 0015](https://github.com/rails49/detector/blob/main/docs/adr/0015-only-the-yolo-detector-is-agpl.md).
