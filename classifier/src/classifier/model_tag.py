"""The newest model tag of rails49/classifier, scored on the held-out positions
as the run scores the model it trains.

A model tag is ``classifier.onnx``, ``classifier.json`` and the run's
``scored-positions.json`` in a GitHub Release
of rails49/classifier named ``model-YYYY-MM-DD``, a second one that day
``model-YYYY-MM-DDb`` (rails49/.github's ``docs/MODELS.md``). The newest is
the last of the repository's ``model-*`` tags in order of name."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import urllib.request
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
from onnxruntime.capi.onnxruntime_pybind11_state import (
    Fail,
    InvalidArgument,
    InvalidGraph,
    InvalidProtobuf,
)

from .data import Index, load_images
from .runtime import Classifier, Sensor
from .scoring import per_archive_and_pose

REPOSITORY = "https://github.com/rails49/classifier"
TAG = re.compile(r"model-\d{4}-\d{2}-\d{2}[b-z]?")
UNREADABLE = (ValueError, KeyError, InvalidProtobuf, InvalidGraph, InvalidArgument, Fail)
"""What loading and scoring a model tag raise when its files are not what the
runtime reads: another ``format``, a missing key, an ONNX file onnxruntime
refuses or a graph that takes other input."""


def newest() -> str | None:
    """The newest model tag, from ``git ls-remote``; ``None`` when there is none."""
    refs = subprocess.run(
        ["git", "ls-remote", "--tags", "--refs", f"{REPOSITORY}.git", "model-*"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()
    tags = [ref.removeprefix("refs/tags/") for ref in refs if ref.startswith("refs/tags/")]
    return max((tag for tag in tags if TAG.fullmatch(tag)), default=None)


def download(tag: str, directory: Path) -> Path:
    """Download model tag ``tag``'s ``classifier.onnx`` and ``classifier.json``
    into ``directory``, and return the ONNX file's path."""
    for name in ("classifier.onnx", "classifier.json"):
        urllib.request.urlretrieve(f"{REPOSITORY}/releases/download/{tag}/{name}", directory / name)
    return directory / "classifier.onnx"


def figures(cache: Path, index: Index, rng: np.random.Generator) -> dict[str, Any]:
    """The newest model tag's ``tag`` and its ``measure`` on ``index``'s
    positions, cut from the image cache in ``cache``, with the poses of the
    cache's ``references.json``. With no model tag, or
    when rails49/classifier cannot be reached, ``tag`` is ``None`` and
    ``reason`` says why. A model tag the run cannot load or score, one of
    ``UNREADABLE``, is ``tag`` with the ``reason``."""
    try:
        tag = newest()
        if tag is None:
            return _not_scored(None, "rails49/classifier has no model tag")
        with tempfile.TemporaryDirectory() as directory:
            model = download(tag, Path(directory))
            print(f" newest model tag {tag}", flush=True)
            images = load_images(cache, index)
            references = json.loads((cache / "references.json").read_text())
            try:
                return {"tag": tag, **measure(model, images, index, rng, references)}
            except UNREADABLE as e:
                return _not_scored(tag, f"could not read {tag}: {type(e).__name__}: {e}")
    except (subprocess.CalledProcessError, OSError) as e:
        return _not_scored(None, f"could not reach rails49/classifier: {e}")


def _not_scored(tag: str | None, reason: str) -> dict[str, Any]:
    print(f" newest model tag not scored: {reason}", flush=True)
    return {"tag": tag, "reason": reason}


def measure(
    model: Path,
    images: Mapping[tuple[str, str], npt.NDArray[np.uint8]],
    index: Index,
    rng: np.random.Generator,
    references: Mapping[str, str],
) -> dict[str, Any]:
    """``model``'s ``threshold`` from its JSON file, and its rates at that
    threshold on ``index``'s positions as ``scoring.per_archive_and_pose`` gives
    them with ``references``.
    ``images`` are at ``index.dpt``, keyed by archive and image filename; the
    model cuts its patches with the size its JSON file gives. A position outside
    its image has no score and is left out."""
    classifier = Classifier(model)
    score = np.full(len(index), np.nan)
    for key, frame in images.items():
        rows = np.flatnonzero((index.archive == key[0]) & (index.image == key[1]))
        sensors = [Sensor(str(row), index.x[row], index.y[row], index.heading[row]) for row in rows]
        results = classifier.score(frame, sensors, index.dpt)
        for row in rows:
            p = results[str(row)].p_occupied
            if p is not None:
                score[row] = p
    scored = ~np.isnan(score)
    return {
        "threshold": classifier.threshold,
        **per_archive_and_pose(
            score[scored], index.take(scored), classifier.threshold, rng, references
        ),
    }
