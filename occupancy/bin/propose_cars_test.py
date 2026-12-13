"""`bin/propose-cars.py` (#419): windows, merging windows, dropping off-centre
and matching proposals, and reading and saving through a stand-in of the
service's version 5 archive routes. The model is not called."""

import hashlib
import importlib.util
import json
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import ModuleType
from typing import Any
from urllib.parse import unquote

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
        before = {"labels": [human]}

        merged, added = pc.merge_proposals(
            before, [((110, 100), (290, 100)), ((310, 100), (500, 100))], BY
        )

        assert added == 1
        labels = merged["labels"]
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
        assert before == {"labels": [human]}

    def test_a_label_file_labeled_complete_gets_none(self):
        before = {"labeled_complete": True}
        merged, added = pc.merge_proposals(before, [((0, 0), (100, 0))], BY)
        assert added == 0
        assert merged == before

    def test_an_image_with_no_label_file_gets_one(self):
        merged, added = pc.merge_proposals({}, [((0, 0), (100, 0))], BY)
        assert added == 1
        assert merged["labels"][0]["provenance"] == "proposed"


MANIFEST = {
    "version": 5,
    "id": "yard",
    "layout": {
        "scale": "N",
        "tracks": [
            {
                "nodes": [
                    {"x": 0, "y": 10, "heading": 0},
                    {"x": 100, "y": 10, "heading": 0},
                ]
            }
        ],
    },
    "camera": {"resolution": {"width": 120, "height": 20}},
    "reference": "reference.jpg",
}


def as_json(value: Any) -> bytes:
    return json.dumps(value).encode()


def etag_of(files: dict[str, bytes]) -> str:
    return f'"{hashlib.sha256(files["manifest.json"]).hexdigest()}"'


class Service:
    """A stand-in for the archive routes of occupancy-service `LIVE.md`, version
    5: the list `GET <base>/archive/`, each file, and `PUT` with `If-Match`.

    `files` is the archive, by path. Each `PUT` is recorded in `puts` as
    `(path, If-Match)`. With `stale`, the first `PUT` finds the manifest changed,
    as by somebody else's save, and answers 412."""

    def __init__(self, files: dict[str, bytes], stale: bool = False) -> None:
        self.files = files
        self.stale = stale
        self.puts: list[tuple[str, str | None]] = []
        service = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                pass

            def name(self) -> str:
                prefix = "/live/archive/"
                assert self.path.startswith(prefix)
                return unquote(self.path[len(prefix) :])

            def answer(self, status: int, body: bytes = b"", etag: str = "") -> None:
                self.send_response(status)
                if etag:
                    self.send_header("ETag", etag)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                name, files = self.name(), service.files
                if name == "":
                    listed = [
                        {
                            "path": p,
                            "size": len(b),
                            "sha256": hashlib.sha256(b).hexdigest(),
                        }
                        for p, b in sorted(files.items())
                    ]
                    self.answer(200, as_json({"files": listed}))
                elif name in files:
                    etag = etag_of(files) if name == "manifest.json" else ""
                    self.answer(200, files[name], etag)
                else:
                    self.answer(404)

            def do_PUT(self) -> None:
                name, match = self.name(), self.headers.get("If-Match")
                service.puts.append((name, match))
                body = self.rfile.read(int(self.headers["Content-Length"]))
                if service.stale:
                    service.stale = False
                    renamed = {
                        **MANIFEST,
                        "layout": {**MANIFEST["layout"], "name": "x"},
                    }
                    service.files["manifest.json"] = as_json(renamed)
                if match != etag_of(service.files):
                    self.answer(412)
                    return
                service.files[name] = body
                self.answer(204)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}/live"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def label_file(self, image: str) -> dict:
        return json.loads(self.files[f"{image}.json"])


@pytest.fixture
def serve() -> Iterator[Callable[..., Service]]:
    services: list[Service] = []

    def start(files: dict[str, bytes], stale: bool = False) -> Service:
        services.append(Service(files, stale))
        return services[-1]

    yield start
    for service in services:
        service.server.shutdown()


def archive(**files: bytes) -> dict[str, bytes]:
    """An archive of MANIFEST with its reference image, and `files` by path
    with `__` for `/` and `_` for `.`."""
    named = {k.replace("__", "/").replace("_", "."): v for k, v in files.items()}
    return {"manifest.json": as_json(MANIFEST), "reference.jpg": b"ref", **named}


class TestReadArchive:
    def test_lists_every_image_not_labeled_complete_from_its_label_file(self, serve):
        service = serve(
            archive(
                images__a_jpg=b"a",
                images__b_jpg=b"b",
                images__b_jpg_json=as_json({"labeled_complete": True}),
                images__c_jpg=b"c",
                images__c_jpg_json=as_json({"labels": [label((0, 0), (9, 0))]}),
                sensors_json=as_json({"sensors": []}),
            )
        )

        manifest, etag, todo = pc.read_archive(service.base)

        assert manifest.layout.tracks[0].nodes[1].x == 100
        assert etag == etag_of(service.files)
        assert todo == ["images/a.jpg", "images/c.jpg", "reference.jpg"]

    def test_reads_an_image_by_its_path(self, serve):
        service = serve({**archive(), "images/a b.jpg": b"jpeg"})
        assert pc.read_image(service.base, "images/a b.jpg") == b"jpeg"
        assert pc.read_image(service.base, "images/gone.jpg") is None


class TestSave:
    def test_saves_each_label_file_with_if_match_and_keeps_its_labels(self, serve):
        # The person labeled a car after the run read the archive.
        person = label((100, 100), (300, 100))
        service = serve(
            archive(
                images__a_jpg=b"a",
                images__a_jpg_json=as_json({"labels": [person]}),
                images__b_jpg=b"b",
            )
        )
        etag = etag_of(service.files)
        found = {
            "images/a.jpg": [((105, 100), (295, 100)), ((310, 100), (500, 100))],
            "images/b.jpg": [((0, 0), (100, 0))],
            "images/gone.jpg": [((0, 0), (100, 0))],
        }

        added = pc.save(service.base, etag, found)

        assert added == 2
        assert service.puts == [
            ("images/a.jpg.json", etag),
            ("images/b.jpg.json", etag),
        ]
        labels = service.label_file("images/a.jpg")["labels"]
        assert labels[0] == person
        assert [(lb["provenance"], lb["p0"]) for lb in labels[1:]] == [
            ("proposed", {"x": 310, "y": 100})
        ]
        assert service.label_file("images/b.jpg")["labels"][0]["proposed_by"] == BY
        assert "images/gone.jpg.json" not in service.files

    def test_on_a_412_reads_the_archive_again_and_saves_with_its_etag(self, serve):
        service = serve(archive(images__a_jpg=b"a"), stale=True)
        old = etag_of(service.files)

        added = pc.save(service.base, old, {"images/a.jpg": [((0, 0), (100, 0))]})

        new = etag_of(service.files)
        assert new != old
        assert service.puts == [("images/a.jpg.json", old), ("images/a.jpg.json", new)]
        assert added == 1
        assert len(service.label_file("images/a.jpg")["labels"]) == 1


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
