"""Where the service image holds the models. ``deploy/service.Dockerfile`` downloads each pinned
file there, and the service loads its models from these paths only. Each model's JSON file is
beside it. An image built with no detector pin has nothing at ``DETECTOR``."""

from pathlib import Path

FOLDER = Path("/opt/models")
CLASSIFIER = FOLDER / "classifier.onnx"
DETECTOR = FOLDER / "detector.onnx"
