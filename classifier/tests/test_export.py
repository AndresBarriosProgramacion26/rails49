import csv
import hashlib
import io
import json
import shutil
from pathlib import Path

import pytest
from PIL import Image

from classifier.data import load_images, read_index
from classifier.export import export

# N scale, 2 px per mm: one gauge (1435 mm / 160) is 17.9375 px.
DPT = 17.9375


def write_archive(
    path: Path,
    px_per_mm: float = 2,
    p1_y: float = 100,
    id: str = "a",
    second_track_y: float | None = None,
    reference_labeled: bool = False,
    track_end_x: float = 400,
    exclusion_zones: list[list[tuple[float, float]]] | None = None,
) -> None:
    """A version 5 archive: the reference image ``ref.jpg``, labeled complete when
    ``reference_labeled`` and with no label file otherwise, and under ``images/``
    ``done.jpg`` labeled complete, ``open.jpg`` labeled and not complete and
    ``bare.jpg`` with no label file. Every image holds one car. Each track runs
    along x from 0 to ``track_end_x``. ``exclusion_zones`` gives each zone's points."""
    jpeg = io.BytesIO()
    Image.new("RGB", (400, 200), "gray").save(jpeg, "JPEG")
    car = {
        "id": "c",
        "class": "stock",
        "p0": {"x": 100, "y": 100},
        "p1": {"x": 300, "y": p1_y},
        "provenance": "human",
    }
    track_ys = [100] if second_track_y is None else [100, second_track_y]
    manifest = {
        "version": 5,
        "id": id,
        "layout": {
            "scale": "N",
            "calibration": {
                "points": [
                    {"px": {"x": 0, "y": 0}, "world": {"x": 0, "y": 0, "z": 0}},
                    {"px": {"x": 100 * px_per_mm, "y": 0}, "world": {"x": 100, "y": 0, "z": 0}},
                ]
            },
            "tracks": [
                {
                    "nodes": [
                        {"x": 0, "y": y, "heading": 0},
                        {"x": track_end_x, "y": y, "heading": 0},
                    ]
                }
                for y in track_ys
            ],
        },
        "camera": {"resolution": {"width": 400, "height": 200}},
        "reference": "ref.jpg",
    }
    if exclusion_zones is not None:
        manifest["layout"]["exclusion_zones"] = [
            {"points": [{"x": x, "y": y} for x, y in zone]} for zone in exclusion_zones
        ]
    done = {"labeled_complete": True, "labels": [car]}
    files = {
        "manifest.json": json.dumps(manifest).encode(),
        "ref.jpg": jpeg.getvalue(),
        "images/done.jpg": jpeg.getvalue(),
        "images/done.jpg.json": json.dumps(done).encode(),
        "images/open.jpg": jpeg.getvalue(),
        "images/open.jpg.json": json.dumps({"labels": [car]}).encode(),
        "images/bare.jpg": jpeg.getvalue(),
    }
    if reference_labeled:
        files["ref.jpg.json"] = json.dumps(done).encode()
    shutil.rmtree(path, ignore_errors=True)
    for name, data in files.items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_bytes(data)


def test_export_writes_the_index_the_counts_and_the_image_cache(tmp_path: Path):
    archive = tmp_path / "layout.r49"
    write_archive(archive)
    out = tmp_path / "out"

    export([archive], out, [DPT / 2])

    with (out / "index.csv").open() as f:
        rows = list(csv.DictReader(f))
    # Positions every gauge from x 0 to 400: 0, 1, ..., 22 G.
    # The car spans 5.6 to 16.7 G; 19 G is in the band 2-2.5 G from it.
    assert len(rows) == 23 - 1
    assert {(r["archive"], r["image"], r["placement"], r["fold"]) for r in rows} == {
        ("a", "images/done.jpg", "0", "0")
    }
    by_x = {round(float(r["x"]) / DPT): r for r in rows}
    assert [(r["track"], r["along_g"]) for r in rows] == [
        ("0", str(k)) for k in range(23) if k != 19
    ]
    assert by_x[11]["label"] == "occupied"
    assert by_x[11]["region"] == "inside"
    assert by_x[0]["label"] == "clear"
    assert float(by_x[0]["y"]) == pytest.approx(100)
    assert float(by_x[0]["heading"]) == pytest.approx(0)
    assert float(by_x[0]["dpt"]) == pytest.approx(DPT)
    assert float(by_x[0]["center_g"]) == pytest.approx(200 / DPT, abs=0.01)
    assert float(by_x[0]["ahead_g"]) == pytest.approx(100 / DPT, abs=0.01)
    assert by_x[0]["behind_g"] == ""
    assert (by_x[11]["ahead_g"], by_x[11]["behind_g"]) == ("0.00", "0.00")
    assert float(by_x[0]["end_g"]) == pytest.approx(100 / DPT, abs=0.01)
    assert float(by_x[11]["end_g"]) == pytest.approx(11 - 100 / DPT, abs=0.01)
    assert {r["car_class"] for r in rows} == {"stock"}

    counts = json.loads((out / "counts.json").read_text())
    assert counts == {
        "a": {
            "images": 2,
            "not_labeled_complete": 1,
            "positions": 22,
            "occupied": 15,
            "clear": 7,
            "band": 1,
            "outside": 0,
            "near_track": 0,
            "beside": 0,
            "exclusion_zone": 0,
        }
    }

    with Image.open(out / "dpt8.96875" / "a" / "images" / "done.jpg.png") as cached:
        assert cached.size == (200, 100)
    assert not (out / "dpt8.96875" / "a" / "images" / "open.jpg.png").exists()


def test_the_counts_give_the_clear_positions_left_out_beside_a_car_on_another_track(
    tmp_path: Path,
):
    archive = tmp_path / "layout.r49"
    write_archive(archive, second_track_y=150)  # 50 px is 2.79 G from the car's track
    out = tmp_path / "out"

    export([archive], out, [DPT / 2])

    # The car spans 5.6 to 16.7 G: on the second track, 5 to 17 G are within 3 G of it.
    with (out / "index.csv").open() as f:
        on_second = [int(r["along_g"]) for r in csv.DictReader(f) if r["track"] == "1"]
    assert on_second == [0, 1, 2, 3, 4, 18, 19, 20, 21, 22]
    # The car's track keeps its 22 positions, 7 of them clear; the second keeps 10 of 23.
    counts = json.loads((out / "counts.json").read_text())["a"]
    assert (counts["beside"], counts["clear"], counts["positions"]) == (13, 7 + 10, 22 + 10)


def test_a_position_outside_the_image_is_left_out_and_counted(tmp_path: Path):
    archive = tmp_path / "layout.r49"
    write_archive(archive, track_end_x=470)  # the image is 400 px wide
    out = tmp_path / "out"

    export([archive], out, [DPT / 2])

    # 23 to 26 G lie at x 412.6 to 466.4, outside the image.
    with (out / "index.csv").open() as f:
        along = [int(r["along_g"]) for r in csv.DictReader(f)]
    assert along == [k for k in range(23) if k != 19]
    counts = json.loads((out / "counts.json").read_text())["a"]
    assert (counts["outside"], counts["positions"]) == (4, 22)


def test_a_position_in_an_exclusion_zone_is_left_out_and_counted_apart_from_outside(
    tmp_path: Path,
):
    archive = tmp_path / "layout.r49"
    # One zone over 3 to 5 G, the other from x 350 past the image's right edge.
    write_archive(
        archive,
        track_end_x=470,
        exclusion_zones=[
            [(50, 80), (95, 80), (95, 120), (50, 120)],
            [(350, 80), (480, 80), (480, 120), (350, 120)],
        ],
    )
    out = tmp_path / "out"

    export([archive], out, [DPT / 2])

    # The zones are in the reference image and carried to images/done.jpg as is.
    with (out / "index.csv").open() as f:
        along = [int(r["along_g"]) for r in csv.DictReader(f)]
    assert along == [0, 1, 2] + list(range(6, 19))
    # 23 to 26 G are outside the image, and counted there alone.
    counts = json.loads((out / "counts.json").read_text())["a"]
    assert (counts["exclusion_zone"], counts["outside"], counts["band"]) == (6, 4, 1)
    assert (counts["positions"], counts["occupied"], counts["clear"]) == (16, 13, 3)


def test_a_cached_image_is_resampled_again_when_its_archive_dpt_changes(tmp_path: Path):
    archive = tmp_path / "layout.r49"
    out = tmp_path / "out"
    write_archive(archive)
    export([archive], out, [DPT / 2])

    write_archive(archive, px_per_mm=4)  # DPT doubles
    export([archive], out, [DPT / 2])

    with Image.open(out / "dpt8.96875" / "a" / "images" / "done.jpg.png") as cached:
        assert cached.size == (100, 50)


def test_the_export_stops_on_a_car_end_more_than_0_3_g_from_every_track(tmp_path: Path):
    archive = tmp_path / "layout.r49"
    write_archive(archive, p1_y=110)  # 10 px is 0.56 G off the track at y 100

    with pytest.raises(SystemExit, match=r"a image 1 images/done.jpg: car c p1 0.56 G"):
        export([archive], tmp_path / "out", [DPT / 2])


def test_the_export_records_the_r49_commit_and_a_local_export_clears_it(tmp_path: Path):
    archive = tmp_path / "layout.r49"
    write_archive(archive)
    out = tmp_path / "out"
    commit = "3425d0e" + "0" * 33

    export([archive], out, [DPT / 2], commit)
    assert (out / "r49-commit").read_text() == f"{commit}\n"

    export([archive], out, [DPT / 2])
    assert not (out / "r49-commit").exists()


def test_the_export_marks_the_positions_of_images_on_the_held_out_list(tmp_path: Path):
    write_archive(tmp_path / "one.r49", id="a")
    write_archive(tmp_path / "two.r49", id="b")
    out = tmp_path / "out"

    export(
        [tmp_path / "one.r49", tmp_path / "two.r49"], out, [DPT / 2], held_out=["b/images/done.jpg"]
    )

    with (out / "index.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert {(r["archive"], r["fold"]) for r in rows} == {("a", "0"), ("b", "held-out")}


def test_an_image_with_no_label_file_gives_no_position_and_is_not_counted(tmp_path: Path):
    archive = tmp_path / "layout.r49"
    write_archive(archive)
    out = tmp_path / "out"

    export([archive], out, [DPT / 2])

    with (out / "index.csv").open() as f:
        images = {r["image"] for r in csv.DictReader(f)}
    assert images == {"images/done.jpg"}
    counts = json.loads((out / "counts.json").read_text())["a"]
    assert (counts["images"], counts["not_labeled_complete"]) == (2, 1)
    assert not (out / "dpt8.96875" / "a" / "images" / "bare.jpg.png").exists()


def test_two_images_with_one_stem_at_different_paths_are_cached_apart(tmp_path: Path):
    archive = tmp_path / "layout.r49"
    write_archive(archive, reference_labeled=True)
    white = io.BytesIO()
    Image.new("RGB", (400, 200), "white").save(white, "JPEG")
    (archive / "images" / "ref.jpg").write_bytes(white.getvalue())
    shutil.copy(archive / "ref.jpg.json", archive / "images" / "ref.jpg.json")
    out = tmp_path / "out"

    export([archive], out, [DPT / 2])

    images = load_images(out, read_index(out / "index.csv", DPT / 2))
    assert images[("a", "ref.jpg")].mean() == pytest.approx(128, abs=4)
    assert images[("a", "images/ref.jpg")].mean() == pytest.approx(255, abs=4)


def test_a_reference_image_two_archives_share_gives_its_positions_once(tmp_path: Path):
    write_archive(tmp_path / "one.r49", id="a", reference_labeled=True)
    write_archive(tmp_path / "two.r49", id="b")
    out = tmp_path / "out"

    export([tmp_path / "one.r49", tmp_path / "two.r49"], out, [DPT / 2])

    with (out / "index.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert {r["archive"] for r in rows if r["image"] == "ref.jpg"} == {"a"}
    assert sum(r["image"] == "ref.jpg" for r in rows) == 22
    counts = json.loads((out / "counts.json").read_text())
    assert (counts["a"]["images"], counts["b"]["images"]) == (3, 2)
    reference = hashlib.sha256((tmp_path / "one.r49" / "ref.jpg").read_bytes()).hexdigest()
    assert json.loads((out / "references.json").read_text()) == {"a": reference, "b": reference}
