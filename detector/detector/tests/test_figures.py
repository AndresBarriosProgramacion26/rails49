import torch

from figures import figures, model_tag_figures, newest_model_tag

# A 10×4 box centred on the origin.
BOX = torch.tensor([[[-5.0, -2.0], [5.0, -2.0], [5.0, 2.0], [-5.0, 2.0]]])


def car(x: float, y: float) -> dict:
    """A car whose span's midpoint is `(x, y)`."""
    return {"p0": {"x": x - 4, "y": y}, "p1": {"x": x + 4, "y": y}}


def boxes(*centres: tuple[float, float]) -> torch.Tensor:
    return torch.cat([BOX + torch.tensor(c) for c in centres] or [BOX[:0]])


def test_figures_per_archive_and_in_total_at_the_threshold():
    frames = [
        {"archive": "a", "filename": "1.jpg", "cars": [car(0, 0), car(50, 0)]},
        {"archive": "a", "filename": "2.jpg", "cars": [car(0, 0)]},
        {"archive": "b", "filename": "1.jpg", "cars": [car(0, 0)]},
    ]
    detections = [
        # finds the first car; the second car's box is below the threshold
        (boxes((0, 0), (50, 0)), torch.tensor([0.9, 0.1])),
        # finds the car, and a phantom at 100
        (boxes((0, 0), (100, 0)), torch.tensor([0.8, 0.6])),
        # nothing: the car is missed
        (boxes(), torch.empty(0)),
    ]
    map50 = {
        ("1.jpg", "2.jpg"): 0.75,
        ("1.jpg",): 0.25,
        ("1.jpg", "2.jpg", "1.jpg"): 0.5,
    }

    result = figures(
        frames, detections, 0.5, lambda fs: map50[tuple(f["filename"] for f in fs)]
    )

    assert result == {
        "archives": {
            "a": {"images": 2, "cars": 3, "misses": 1, "phantoms": 1, "map50": 0.75},
            "b": {"images": 1, "cars": 1, "misses": 1, "phantoms": 0, "map50": 0.25},
        },
        "total": {"images": 3, "cars": 4, "misses": 2, "phantoms": 1, "map50": 0.5},
    }


def test_newest_model_tag_is_the_latest_date_and_letter_among_model_tags():
    tags = ["v0.0.3", "model-2026-12-08", "model-2026-12-09", "model-2026-12-08b"]
    assert newest_model_tag(tags) == "model-2026-12-09"
    assert newest_model_tag(["model-2026-12-09b", "model-2026-12-09"]) == (
        "model-2026-12-09b"
    )


def test_newest_model_tag_of_releases_with_no_model_tag_is_none():
    assert newest_model_tag(["v0.0.1", "v0.0.2"]) is None


SCORES = {"archives": {}, "total": {"images": 0}}


def test_model_tag_figures_score_the_newest_model_tag():
    scored = []

    def score(tag: str) -> dict:
        scored.append(tag)
        return SCORES

    tags = lambda: ["v0.0.3", "model-2026-12-09", "model-2026-12-08"]
    assert model_tag_figures(tags, score) == {"tag": "model-2026-12-09", **SCORES}
    assert scored == ["model-2026-12-09"]


def test_model_tag_figures_with_no_model_tag_say_so():
    assert model_tag_figures(lambda: ["v0.0.3"], lambda tag: SCORES) == {
        "tag": None,
        "reason": "rails49/detector has no model tag",
    }


def test_model_tag_figures_offline_give_the_reason():
    def offline() -> list[str]:
        raise OSError("no network")

    assert model_tag_figures(offline, lambda tag: SCORES) == {
        "tag": None,
        "reason": "could not score the newest model tag: no network",
    }
