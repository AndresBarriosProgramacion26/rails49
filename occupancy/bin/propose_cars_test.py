"""The pure parts of `bin/propose-cars.py` (#419): windows, merging windows,
dropping off-centre and matching proposals, and the merge after a 412. The
model and the service are not called."""

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from r49 import Track, TrackNode


def load_script() -> ModuleType:
    """The script, loaded by path: `propose-cars.py` is not a module name."""
    path = Path(__file__).with_name("propose-cars.py")
    spec = importlib.util.spec_from_file_location("propose_cars", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pc = load_script()
BY = "claude-opus-5-5 effort=medium propose-cars 1"


def car(s0: float, s1: float, track: int = 0, cut=False, off_centre=False) -> Any:
    return pc.Car(track=track, s0=s0, s1=s1, cut=cut, off_centre=off_centre)


def label(p0: tuple[float, float], p1: tuple[float, float], **over: Any) -> dict:
    return {
        "id": "human1",
        "class": "stock.freight",
        "provenance": "human",
        "p0": {"x": p0[0], "y": p0[1]},
        "p1": {"x": p1[0], "y": p1[1]},
        **over,
    }


def manifest(*images: dict) -> dict:
    return {"version": 4, "id": "a", "images": list(images)}


def image(filename: str, labels: list[dict], complete: bool = False) -> dict:
    return {"filename": filename, "labeled_complete": complete, "labels": labels}


class TestWindows:
    def test_a_short_track_is_one_window(self):
        assert pc.windows(500) == [(0, 500)]
        assert pc.windows(1000) == [(0, 1000)]

    def test_windows_of_1000_overlap_by_400_and_end_at_the_track_end(self):
        assert pc.windows(2200) == [(0, 1000), (600, 1600), (1200, 2200)]
        assert pc.windows(1700) == [(0, 1000), (600, 1600), (1200, 1700)]


class TestMergeWindows:
    def test_a_car_seen_in_two_windows_is_averaged(self):
        assert pc.merge_windows([car(700, 900), car(710, 920)]) == [car(705, 910)]

    def test_a_cut_sighting_gives_way_to_a_whole_one(self):
        merged = pc.merge_windows([car(900, 1000, cut=True), car(880, 1050)])
        assert merged == [car(880, 1050)]

    def test_a_cut_car_seen_nowhere_else_is_kept(self):
        assert pc.merge_windows([car(0, 80, cut=True)]) == [car(0, 80, cut=True)]

    def test_cars_on_other_tracks_or_overlapping_little_stay_apart(self):
        cars = [car(100, 300), car(290, 500), car(100, 300, track=1)]
        assert sorted(pc.merge_windows(cars), key=lambda c: (c.track, c.s0)) == cars


class TestProposals:
    def test_an_off_centre_car_is_dropped(self):
        cars = [car(100, 300), car(400, 600, off_centre=True)]
        assert pc.proposals(cars) == [car(100, 300)]


class TestMatches:
    def test_both_ends_within_half_the_length_match_either_way_round(self):
        human = label((100, 100), (300, 100))
        assert pc.matches(human, ((210, 100), (410, 100))) is False
        assert pc.matches(human, ((140, 100), (340, 100))) is True
        assert pc.matches(human, ((340, 100), (140, 100))) is True


class TestMergeProposals:
    def test_adds_proposals_and_keeps_labels_as_they_are(self):
        human = label((100, 100), (300, 100))
        before = manifest(image("a.jpg", [human]))

        merged, added = pc.merge_proposals(
            before, {"a.jpg": [((110, 100), (290, 100)), ((310, 100), (500, 100))]}, BY
        )

        assert added == 1
        labels = merged["images"][0]["labels"]
        assert labels[0] == human
        assert labels[1] == {
            "id": labels[1]["id"],
            "class": "stock",
            "provenance": "proposed",
            "proposed_by": BY,
            "p0": {"x": 310, "y": 100},
            "p1": {"x": 500, "y": 100},
        }
        assert labels[1]["id"]
        assert before["images"][0]["labels"] == [human]

    def test_an_image_labeled_complete_or_gone_gets_none(self):
        before = manifest(image("a.jpg", [], complete=True))

        merged, added = pc.merge_proposals(
            before,
            {"a.jpg": [((0, 0), (100, 0))], "gone.jpg": [((0, 0), (100, 0))]},
            BY,
        )

        assert added == 0
        assert merged == before

    def test_an_image_with_no_labels_key_gets_them(self):
        merged, added = pc.merge_proposals(
            manifest({"filename": "a.jpg"}), {"a.jpg": [((0, 0), (100, 0))]}, BY
        )
        assert added == 1
        assert merged["images"][0]["labels"][0]["provenance"] == "proposed"


class TestSave:
    def test_on_a_412_merges_into_the_new_copy_and_saves_with_its_etag(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        first = manifest(image("a.jpg", []))
        # Meanwhile the person labeled the first car and added a second image.
        person = label((100, 100), (300, 100))
        second = manifest(image("a.jpg", [person]), image("b.jpg", []))
        puts: list[tuple[dict, str]] = []

        def put(base: str, body: dict, etag: str) -> bool:
            puts.append((body, etag))
            return etag == '"new"'

        monkeypatch.setattr(pc, "put_manifest", put)
        monkeypatch.setattr(pc, "fetch_manifest", lambda base: (second, '"new"'))

        found = {"a.jpg": [((105, 100), (295, 100)), ((310, 100), (500, 100))]}
        added = pc.save("http://box", first, '"old"', found)

        assert [etag for _, etag in puts] == ['"old"', '"new"']
        assert added == 1
        saved = puts[1][0]
        labels = saved["images"][0]["labels"]
        assert labels[0] == person
        assert [(lb["provenance"], lb["p0"]) for lb in labels[1:]] == [
            ("proposed", {"x": 310, "y": 100})
        ]
        assert saved["images"][1] == image("b.jpg", [])


class TestTrackPath:
    def test_a_straight_track_is_sampled_every_px(self):
        track = Track(
            nodes=[TrackNode(x=0, y=10, heading=0), TrackNode(x=100, y=10, heading=0)]
        )
        path = pc.track_path(track)
        assert len(path) == 100
        assert path[50] == pytest.approx((50, 10))

    def test_a_car_s_ends_land_on_the_track_and_stop_at_its_end(self):
        track = Track(
            nodes=[TrackNode(x=0, y=10, heading=0), TrackNode(x=100, y=10, heading=0)]
        )
        path = pc.track_path(track)
        assert pc.ends_of(car(20.4, 400), path) == ((20.0, 10.0), (99.0, 10.0))


class TestBaseUrl:
    def test_the_argument_wins_and_loses_a_trailing_slash(self):
        env = {"OCCUPANCY_SERVICE": "http://example.org/live"}
        assert pc.base_url("http://box/live/", env) == "http://box/live"

    def test_with_no_argument_it_is_the_environment_variable(self):
        env = {"OCCUPANCY_SERVICE": "http://box/live/"}
        assert pc.base_url(None, env) == "http://box/live"

    def test_with_neither_there_is_none(self):
        assert pc.base_url(None, {}) is None
