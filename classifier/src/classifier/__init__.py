"""The rails49 occupancy classifier: cut patches from a frame and score them. The
training code needs the ``train`` extra."""

from .runtime import FORMAT, Classifier, Result, Sensor

__all__ = ["FORMAT", "Classifier", "Result", "Sensor"]
