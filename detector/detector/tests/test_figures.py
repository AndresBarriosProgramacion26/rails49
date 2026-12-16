import io
import json
import urllib.response
from email.message import Message
from pathlib import Path

import pytest
import torch

import figures as figures_py
from figures import RELEASES, figures, model_tag_figures, newest_model_tag, release_tags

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


def test_figures_count_no_car_and_no_miss_for_a_frame_with_no_cars():
    frames = [{"archive": "a", "filename": "1.jpg", "cars": []}]
    detections = [(boxes(), torch.empty(0))]

    result = figures(frames, detections, 0.5, lambda fs: 0.0)

    assert result["total"] == {
        "images": 1,
        "cars": 0,
        "misses": 0,
        "phantoms": 0,
        "map50": 0.0,
    }


def test_newest_model_tag_is_the_latest_date_and_letter_among_detector_model_tags():
    tags = [
        "2026.12.3",
        "detector-model-2026-12-08",
        "detector-model-2026-12-09",
        "detector-model-2026-12-08b",
        "classifier-model-2026-12-10",
    ]
    assert newest_model_tag(tags) == "detector-model-2026-12-09"
    assert newest_model_tag(
        ["detector-model-2026-12-09b", "detector-model-2026-12-09"]
    ) == ("detector-model-2026-12-09b")


def test_newest_model_tag_of_releases_with_no_detector_model_tag_is_none():
    tags = ["2026.12.1", "classifier-model-2026-12-10", "model-2026-12-09"]
    assert newest_model_tag(tags) is None


PAGE_2 = "https://api.github.com/repositories/1/releases?per_page=100&page=2"


def serve_pages(
    monkeypatch: pytest.MonkeyPatch, first: list[str], second: list[str]
) -> list[str]:
    """GitHub's list of releases in two pages of `first` and `second` tags; the
    first names the second in its `Link` header. Returns the URLs asked for."""
    pages = {RELEASES: (first, f'<{PAGE_2}>; rel="next"'), PAGE_2: (second, None)}
    asked: list[str] = []

    def urlopen(url: str, timeout: float) -> urllib.response.addinfourl:
        asked.append(url)
        tags, link = pages[url]
        headers = Message()
        if link:
            headers["Link"] = link
        body = json.dumps([{"tag_name": tag} for tag in tags]).encode()
        return urllib.response.addinfourl(io.BytesIO(body), headers, url, 200)

    monkeypatch.setattr(figures_py.urllib.request, "urlopen", urlopen)
    return asked


def test_release_tags_follow_the_list_to_a_page_with_a_model_tag(monkeypatch):
    others = [f"2026.12.{n}" for n in range(100)]
    asked = serve_pages(monkeypatch, others, ["detector-model-2026-12-09"])
    assert newest_model_tag(release_tags()) == "detector-model-2026-12-09"
    assert asked == [RELEASES, PAGE_2]


def test_release_tags_ask_for_no_second_page_when_the_first_has_a_model_tag(
    monkeypatch,
):
    asked = serve_pages(
        monkeypatch,
        ["2026.12.3", "detector-model-2026-12-09"],
        ["detector-model-2026-12-10"],
    )
    assert newest_model_tag(release_tags()) == "detector-model-2026-12-09"
    assert asked == [RELEASES]


def test_release_tags_of_a_list_with_no_model_tag_hold_none(monkeypatch):
    asked = serve_pages(monkeypatch, ["2026.12.3"], ["classifier-model-2026-12-10"])
    assert newest_model_tag(release_tags()) is None
    assert asked == [RELEASES, PAGE_2]


SCORES = {"archives": {}, "total": {"images": 0}}


def test_model_tag_figures_score_the_newest_model_tag():
    scored = []

    def score(tag: str) -> dict:
        scored.append(tag)
        return SCORES

    tags = lambda: [
        "2026.12.3",
        "detector-model-2026-12-09",
        "detector-model-2026-12-08",
    ]
    assert model_tag_figures(tags, score) == {
        "tag": "detector-model-2026-12-09",
        **SCORES,
    }
    assert scored == ["detector-model-2026-12-09"]


def test_model_tag_figures_with_no_model_tag_say_so():
    assert model_tag_figures(lambda: ["2026.12.3"], lambda tag: SCORES) == {
        "tag": None,
        "reason": "rails49/rails49 has no detector model tag",
    }


def test_model_tag_figures_offline_give_the_reason():
    def offline() -> list[str]:
        raise OSError("no network")

    assert model_tag_figures(offline, lambda tag: SCORES) == {
        "tag": None,
        "reason": "could not score the newest model tag: no network",
    }


TAG = "detector-model-2026-12-09"


def scored_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tag_input: dict
) -> tuple[Path, Path, list[Path]]:
    """A run that holds out one image of a dataset at canvas 64 and DPT 16, and
    a newest model tag whose `detector.json` gives `tag_input`. The models'
    scoring is replaced: it records the weights it is given."""
    data = tmp_path / "yolo"
    data.mkdir()
    frame = {
        "archive": "a",
        "filename": "IMG_1.jpg",
        "stem": "a__1",
        "dpt": 16,
        "width": 64,
        "height": 64,
        "cars": [],
        "tiles": [{"stem": "a__1__0_0", "x": 0, "y": 0}],
    }
    (data / "tiles.json").write_text(json.dumps({"canvas": 64, "frames": [frame]}))
    run = tmp_path / "runs" / "n16"
    run.mkdir(parents=True)
    (run / "split.json").write_text(json.dumps({"held_out": ["a/IMG_1.jpg"]}))

    def retrieve(url: str, path: Path) -> None:
        name = url.rsplit("/", 1)[1]
        Path(path).write_text(
            json.dumps({"format": "detector-1", **tag_input})
            if name == "detector.json"
            else ""
        )

    scored: list[Path] = []

    def score_model(weights: Path, *args: object) -> dict:
        scored.append(weights)
        return SCORES

    monkeypatch.setattr(figures_py, "release_tags", lambda: [TAG])
    monkeypatch.setattr(figures_py.urllib.request, "urlretrieve", retrieve)
    monkeypatch.setattr(figures_py, "score_model", score_model)
    return data, run, scored


def test_the_newest_model_tag_is_scored_on_tiles_of_its_canvas_and_dpt(
    tmp_path, monkeypatch
):
    data, run, scored = scored_run(tmp_path, monkeypatch, {"canvas": 64, "dpt": 16})

    saved = figures_py.save_figures(run, data, "cpu")

    assert saved["model_tag"] == {"tag": TAG, **SCORES}
    assert scored == [run / "weights" / "best.pt", run / TAG / "detector.onnx"]


@pytest.mark.parametrize(
    "tag_input, reason",
    [
        (
            {"canvas": 2048, "dpt": 16},
            f"{TAG} takes canvas 2048 at DPT 16; the run's tiles are canvas 64 at DPT 16",
        ),
        (
            {"canvas": 64, "dpt": 20},
            f"{TAG} takes canvas 64 at DPT 20; the run's tiles are canvas 64 at DPT 16",
        ),
    ],
)
def test_a_model_tag_of_another_canvas_or_dpt_is_not_scored(
    tmp_path, monkeypatch, tag_input, reason
):
    data, run, scored = scored_run(tmp_path, monkeypatch, tag_input)

    saved = figures_py.save_figures(run, data, "cpu")

    assert saved["model_tag"] == {"tag": TAG, "reason": reason}
    assert scored == [run / "weights" / "best.pt"]
    assert json.loads((run / "figures.json").read_text())["model_tag"] == {
        "tag": TAG,
        "reason": reason,
    }
