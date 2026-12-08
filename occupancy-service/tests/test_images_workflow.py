"""`.github/workflows/images.yml`, read rather than run."""

from pathlib import Path

WORKFLOW = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "images.yml"


def test_each_build_caches_its_layers_in_ghcr() -> None:
    """One cache per image and architecture, with every stage's layers, so a release rebuilds and
    a box pulls only the layers that changed (rails49/.github#80)."""
    lines = [line.strip() for line in WORKFLOW.read_text().splitlines()]
    ref = (
        "type=registry,ref=ghcr.io/rails49/occupancy-${{ matrix.role }}"
        ":buildcache-${{ runner.arch }}"
    )
    assert lines.count(f"cache-from: {ref}") == 1
    assert lines.count(f"cache-to: {ref},mode=max") == 1


def test_the_build_sets_no_model_pin_so_it_runs_with_the_dockerfiles() -> None:
    text = WORKFLOW.read_text()
    for pin in ("CLASSIFIER_ONNX", "CLASSIFIER_JSON", "DETECTOR_ONNX", "DETECTOR_JSON"):
        assert pin not in text
