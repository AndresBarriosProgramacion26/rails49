"""Tests at the store's HTTP face: the routes the editor talks to.

Routing is a function of (method, path, body), so these exercise the contract
without a socket. What is served is the store's own behaviour, tested in
`test_store.py` and `test_drawing.py`; what is tested here is the mapping onto
requests and the status codes an editor has to distinguish.
"""

import json
import shutil
import subprocess
from pathlib import Path
from threading import Thread
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
import yaml

from tc49.lib.layout import Layout
from tc49.store import AssetStore, Backup
from tc49.store.backup import Said
from tc49.store.server import (
    YAML,
    handle,
    make_server,
    media_type,
    on_the_wire,
    takes_bytes,
)
from tests.harness import ASSETS, catalogued


@pytest.fixture
def store(tmp_path: Path) -> AssetStore:
    catalogued(tmp_path)
    (tmp_path / "layouts").mkdir()
    for path in (ASSETS / "layouts").glob("*.yaml"):
        shutil.copy(path, tmp_path / "layouts" / path.name)
    return AssetStore(tmp_path)


@pytest.fixture
def backup(tmp_path: Path) -> Backup:
    """The backup over the same root. Every route below is a drawing's, a
    roster's or a script's, and what a save does is arm a timer nothing here lets
    fire: the store is no git repository and automation is off, which is the
    state a fresh installation is in."""
    return Backup(tmp_path, log=lambda _: None)


def test_the_drawings_are_listed(store: AssetStore, backup: Backup) -> None:
    status, body = handle(store, backup, "GET", "/drawings", None)
    assert status == 200
    assert "reversing-loops-v0" in body["drawings"]


def test_a_drawing_is_served_as_the_document_it_is(
    store: AssetStore, backup: Backup
) -> None:
    status, body = handle(store, backup, "GET", "/drawings/facing-pair", None)
    assert status == 200
    assert body["drawing"] == "facing-pair"
    assert {"pins": ["west.B", "east.A"], "connection": "gap"} in body["wires"]


def test_an_unknown_drawing_is_not_found(store: AssetStore, backup: Backup) -> None:
    status, body = handle(store, backup, "GET", "/drawings/atlantis", None)
    assert status == 404
    assert "atlantis" in body["error"]


def test_a_put_saves_the_drawing_and_keeps_its_prose(
    store: AssetStore, tmp_path: Path, backup: Backup
) -> None:
    doc = store.drawing("reversing-loops-v0")
    doc["symbols"]["sw16"]["at"] = [4, 7]
    status, _ = handle(store, backup, "PUT", "/drawings/reversing-loops-v0", doc)

    assert status == 200
    text = (tmp_path / "layouts" / "reversing-loops-v0.drawing.yaml").read_text()
    assert "# The WX310, west of the station" in text
    assert store.drawing("reversing-loops-v0")["symbols"]["sw16"]["at"] == [4, 7]


def test_a_put_naming_a_different_drawing_is_refused(
    store: AssetStore, backup: Backup
) -> None:
    doc = store.drawing("facing-pair")
    status, body = handle(store, backup, "PUT", "/drawings/reversing-loops-v0", doc)
    assert status == 400
    assert "facing-pair" in body["error"]


def test_a_block_carrying_a_stopping_distance_is_refused(
    store: AssetStore, backup: Backup
) -> None:
    doc = store.drawing("facing-pair")
    doc["symbols"]["west"]["stopping"] = {"B": 40}
    status, body = handle(store, backup, "PUT", "/drawings/facing-pair", doc)
    assert status == 400
    assert "symbol 'west': unknown key(s) ['stopping']" in body["error"]


def test_block_speeds_and_stop_position_put_on_a_block_are_served_in_its_layout(
    store: AssetStore, backup: Backup
) -> None:
    doc = store.drawing("facing-pair")
    doc["symbols"]["west"].update(
        passing_speed=60, stopping_speed=20, stop_position="centered"
    )
    status, _ = handle(store, backup, "PUT", "/drawings/facing-pair", doc)
    assert status == 200

    status, body = handle(store, backup, "GET", "/layouts/facing-pair", None)
    assert status == 200
    assert body["blocks"]["west"] == {
        "length": 1000,
        "passing_speed": 60,
        "stopping_speed": 20,
        "stop_position": "centered",
    }


@pytest.mark.parametrize(
    ("key", "value"),
    [("passing_speed", 0), ("stopping_speed", 501), ("stop_position", "middle")],
)
def test_a_bad_block_speed_or_stop_position_is_answered_as_a_bad_length(
    store: AssetStore, backup: Backup, key: str, value: Any
) -> None:
    bad_length = store.drawing("facing-pair")
    bad_length["symbols"]["west"]["length"] = 0
    length_status, _ = handle(store, backup, "PUT", "/drawings/facing-pair", bad_length)

    doc = store.drawing("facing-pair")
    doc["symbols"]["west"][key] = value
    status, body = handle(store, backup, "PUT", "/drawings/facing-pair", doc)
    assert status == length_status == 400
    assert f"symbol 'west': {key} must be" in body["error"]


def test_a_roster_is_served_as_the_document_it_is(
    store: AssetStore, backup: Backup
) -> None:
    """The route is the document, so what comes back is the file: the cars
    the railroad owns and the entries each train is made of, which is what an
    editing surface needs and what the derived answer withholds (#388)."""
    status, body = handle(store, backup, "GET", "/rosters/reversing-loops-v0", None)
    assert status == 200
    assert body["roster"] == "reversing-loops-v0"
    assert body["cars"]["south_car"] == {"model": "bench-900"}
    assert body["trains"]["south"] == {
        "cars": [{"car": "south_car"}],
        "colour": "olive",
    }


def test_a_roster_is_written_and_read_back(tmp_path: Path, backup: Backup) -> None:
    """The round trip the stock screen is, on a box with nothing on it: a
    drawing saved this morning has no roster beside it, and this is what puts
    the first train on the railroad (#388, #392)."""
    catalogued(tmp_path)
    store = AssetStore(tmp_path)
    doc = {
        "roster": "oval",
        "cars": {"krokodil_a": {"model": "arnold-ce68", "addr": "3"}},
        "trains": {
            "ore": {
                "cars": [{"car": "krokodil_a"}, {"model": "bench-600"}],
                "colour": "orange",
            }
        },
    }
    assert handle(store, backup, "PUT", "/rosters/oval", doc) == (
        200,
        {"saved": "oval"},
    )
    assert handle(store, backup, "GET", "/rosters/oval", None) == (200, doc)
    # And the same document read as the run views read it: one car of 122 and
    # one of 600, summed by the train that names them (ADR-0061).
    assert handle(store, backup, "GET", "/rosters/oval/trains", None)[1] == {
        "roster": "oval",
        "trains": {
            "ore": {
                "length": 722,
                "functions": [{"name": "lights", "mode": "latching"}],
                "camera": False,
                "locomotive": "arnold-ce68",
                "addresses": ["3"],
                "colour": "orange",
            }
        },
    }


def test_a_roster_naming_a_model_the_installation_has_not_is_refused(
    tmp_path: Path, backup: Backup
) -> None:
    """400 carrying what the validator said, and nothing written: a roster is
    strict — there is no picture to look at, so there is no half-made shape
    to save."""
    catalogued(tmp_path)
    store = AssetStore(tmp_path)
    status, body = handle(
        store,
        backup,
        "PUT",
        "/rosters/oval",
        {
            "roster": "oval",
            "cars": {},
            "trains": {"ore": {"cars": [{"model": "hopper"}], "colour": "orange"}},
        },
    )
    assert status == 400
    assert "hopper" in body["error"]
    assert not (tmp_path / "layouts" / "oval.roster.yaml").exists()


def test_a_roster_with_a_train_that_has_nothing_in_it_is_refused(
    tmp_path: Path, backup: Backup
) -> None:
    """400 and nothing written, so a roster the store takes is always one
    `GET /rosters/<name>/trains` can answer: an empty `cars` list names no
    cars, and the train it names is the one to go and fill (#412)."""
    catalogued(tmp_path)
    status, body = handle(
        AssetStore(tmp_path),
        backup,
        "PUT",
        "/rosters/oval",
        {"roster": "oval", "cars": {}, "trains": {"ore": {"cars": []}}},
    )
    assert status == 400
    assert "train 'ore': names no cars" in body["error"]
    assert not (tmp_path / "layouts" / "oval.roster.yaml").exists()


def test_two_cars_sharing_a_decoder_address_are_refused(
    tmp_path: Path, backup: Backup
) -> None:
    """Both answer the same packet and no run can tell them apart, so the
    roster that says so is refused rather than written."""
    catalogued(tmp_path)
    store = AssetStore(tmp_path)
    status, body = handle(
        store,
        backup,
        "PUT",
        "/rosters/oval",
        {
            "roster": "oval",
            "cars": {
                "krokodil_a": {"model": "arnold-ce68", "addr": "3"},
                "krokodil_b": {"model": "arnold-ce68", "addr": "3"},
            },
            "trains": {},
        },
    )
    assert status == 400
    assert "share address '3'" in body["error"]
    assert not (tmp_path / "layouts" / "oval.roster.yaml").exists()


def test_a_roster_naming_one_car_in_two_trains_is_refused_and_not_written(
    tmp_path: Path, backup: Backup
) -> None:
    """A locomotive is in one train on the track (#1057). A model entry
    builds its own car (ADR-0061), so the same model in two trains is fine."""
    catalogued(tmp_path)
    store = AssetStore(tmp_path)
    status, body = handle(
        store,
        backup,
        "PUT",
        "/rosters/oval",
        {
            "roster": "oval",
            "cars": {"krokodil_a": {"model": "arnold-ce68", "addr": "3"}},
            "trains": {
                "ore": {
                    "cars": [{"car": "krokodil_a"}, {"model": "bench-600"}],
                    "colour": "orange",
                },
                "light_1": {"cars": [{"car": "krokodil_a"}], "colour": "orange"},
                "light_2": {"cars": [{"model": "bench-600"}], "colour": "orange"},
            },
        },
    )
    assert status == 400
    assert body["error"] == (
        "roster 'oval': car 'krokodil_a' is in trains 'ore' and 'light_1'"
    )
    assert not (tmp_path / "layouts" / "oval.roster.yaml").exists()


def test_a_roster_with_a_camera_car_is_written_and_read_back(
    tmp_path: Path, backup: Backup
) -> None:
    """The document keeps the camera's stream URL; the run views' answer
    says only that the train carries one, and not its URL
    (ADR-0082)."""
    catalogued(tmp_path)
    store = AssetStore(tmp_path)
    doc = {
        "roster": "oval",
        "cars": {
            "krokodil_a": {"model": "arnold-ce68", "addr": "3"},
            "cam_1": {
                "model": "bench-600",
                "camera": "http://192.0.2.58/media/?action=stream",
            },
        },
        "trains": {
            "ore": {
                "cars": [{"car": "krokodil_a"}, {"car": "cam_1"}],
                "colour": "orange",
            },
            "light_1": {"cars": [{"model": "arnold-ce68"}], "colour": "orange"},
        },
    }
    assert handle(store, backup, "PUT", "/rosters/oval", doc) == (
        200,
        {"saved": "oval"},
    )
    assert handle(store, backup, "GET", "/rosters/oval", None) == (200, doc)
    trains = handle(store, backup, "GET", "/rosters/oval/trains", None)[1]["trains"]
    assert trains["ore"] == {
        "length": 722,
        "functions": [{"name": "lights", "mode": "latching"}],
        "camera": True,
        "locomotive": "arnold-ce68",
        "addresses": ["3"],
        "colour": "orange",
    }
    assert trains["light_1"]["camera"] is False


@pytest.mark.parametrize(
    ("cars", "named"),
    [
        ({"cam_1": {"model": "bench-600", "camera": "cam"}}, "car 'cam_1'"),
        (
            {
                "cam_1": {"model": "bench-600", "camera": "http://cam/"},
                "cam_2": {"model": "bench-600", "camera": "http://cam/"},
            },
            "cars 'cam_1' and 'cam_2'",
        ),
    ],
)
def test_a_roster_with_a_bad_or_shared_camera_is_refused(
    tmp_path: Path, backup: Backup, cars: dict[str, Any], named: str
) -> None:
    """400 naming the car, and the roster on disk as it was."""
    catalogued(tmp_path)
    store = AssetStore(tmp_path)
    before: dict[str, Any] = {"roster": "oval", "cars": {}, "trains": {}}
    assert handle(store, backup, "PUT", "/rosters/oval", before)[0] == 200
    on_disk = (tmp_path / "layouts" / "oval.roster.yaml").read_text()
    status, body = handle(
        store,
        backup,
        "PUT",
        "/rosters/oval",
        {"roster": "oval", "cars": cars, "trains": {}},
    )
    assert status == 400
    assert named in body["error"]
    assert (tmp_path / "layouts" / "oval.roster.yaml").read_text() == on_disk


def test_a_roster_cannot_be_saved_under_another_railroads_name(
    tmp_path: Path, backup: Backup
) -> None:
    """The name in the path is the railroad the roster belongs to, so a
    document naming another one is refused rather than filed under this."""
    catalogued(tmp_path)
    status, body = handle(
        AssetStore(tmp_path),
        backup,
        "PUT",
        "/rosters/oval",
        {"roster": "loop", "cars": {}, "trains": {}},
    )
    assert status == 400
    assert "loop" in body["error"]


def test_the_run_views_answer_is_the_trains_below_the_document(
    store: AssetStore, backup: Backup
) -> None:
    """Every train the railroad owns, whether anything places it or not: the
    roster is the run view's source for what there is to place, and the one
    place a length is written down (ADR-0039, ui/PANEL.md)."""
    status, body = handle(
        store, backup, "GET", "/rosters/reversing-loops-v0/trains", None
    )
    assert status == 200
    assert body["roster"] == "reversing-loops-v0"
    assert body["trains"]["south"] == {
        "length": 900,
        "functions": [],
        "camera": False,
        "locomotive": None,
        "addresses": [],
        "colour": "olive",
    }
    assert body["trains"] == dict(sorted(body["trains"].items()))


def test_a_car_whose_only_function_is_off_serves_none(
    tmp_path: Path, backup: Backup
) -> None:
    catalogued(tmp_path)
    store = AssetStore(tmp_path)
    doc = {
        "roster": "oval",
        "cars": {
            "krokodil_a": {
                "model": "arnold-ce68",
                "addr": "3",
                "functions": {"0": {"name": "lights", "mode": "off"}},
            }
        },
        "trains": {"ore": {"cars": [{"car": "krokodil_a"}], "colour": "orange"}},
    }
    assert handle(store, backup, "PUT", "/rosters/oval", doc) == (
        200,
        {"saved": "oval"},
    )
    assert handle(store, backup, "GET", "/rosters/oval", None) == (200, doc)
    trains = handle(store, backup, "GET", "/rosters/oval/trains", None)[1]
    assert trains["trains"]["ore"]["functions"] == []


def test_a_trains_functions_are_served_with_it(tmp_path: Path, backup: Backup) -> None:
    """What a person driving the train can switch, by the names the catalogue
    gives them and by no number: the throttle view's whole source for its
    buttons (ui/THROTTLE.md). Each carries its mode, latching where the model
    does not say, so the throttle keeps a momentary one on only while held
    (#977). The library railroads' bench cars declare none, so this railroad
    owns a model that does."""
    catalogued(tmp_path)
    (tmp_path / "catalogue" / "re460.yaml").write_text(
        "model: re460\nkind: locomotive\nlength: 220\n"
        "functions:\n"
        "  '0': {name: headlights}\n"
        "  '2': {name: horn, mode: momentary}\n"
        "  '5': {name: vacuum, mode: latching, values: ['off', low, high]}\n"
    )
    (tmp_path / "layouts").mkdir()
    (tmp_path / "layouts" / "shed.roster.yaml").write_text(
        "roster: shed\n"
        "cars:\n  re460_1: {model: re460}\n"
        "trains:\n  light_1: {cars: [{car: re460_1}], colour: orange}\n"
    )
    status, body = handle(
        AssetStore(tmp_path), backup, "GET", "/rosters/shed/trains", None
    )
    assert status == 200
    assert body["trains"]["light_1"] == {
        "length": 220,
        "functions": [
            {"name": "headlights", "mode": "latching"},
            {"name": "horn", "mode": "momentary"},
            {"name": "vacuum", "mode": "latching"},
        ],
        "camera": False,
        "locomotive": "re460",
        "addresses": [],
        "colour": "orange",
    }


def test_an_off_function_is_not_served(tmp_path: Path, backup: Backup) -> None:
    """Kept off by control, so on no throttle (GLOSSARY.md, **Function**)."""
    catalogued(tmp_path)
    (tmp_path / "catalogue" / "re460.yaml").write_text(
        "model: re460\nkind: locomotive\nlength: 220\n"
        "functions:\n"
        "  '0': {name: headlights}\n"
        "  '2': {name: horn, mode: momentary}\n"
        "  '4': {name: shunting, mode: off}\n"
    )
    (tmp_path / "layouts").mkdir()
    (tmp_path / "layouts" / "shed.roster.yaml").write_text(
        "roster: shed\n"
        "cars:\n  re460_1: {model: re460}\n"
        "trains:\n  light_1: {cars: [{car: re460_1}], colour: orange}\n"
    )
    status, body = handle(
        AssetStore(tmp_path), backup, "GET", "/rosters/shed/trains", None
    )
    assert status == 200
    assert body["trains"]["light_1"]["functions"] == [
        {"name": "headlights", "mode": "latching"},
        {"name": "horn", "mode": "momentary"},
    ]


def test_a_name_off_on_the_first_car_is_served_with_the_next_cars_mode(
    tmp_path: Path, backup: Backup
) -> None:
    catalogued(tmp_path)
    (tmp_path / "catalogue" / "re460.yaml").write_text(
        "model: re460\nkind: locomotive\nlength: 220\nfunctions:\n  '2': {name: horn}\n"
    )
    (tmp_path / "layouts").mkdir()
    (tmp_path / "layouts" / "shed.roster.yaml").write_text(
        "roster: shed\n"
        "cars:\n"
        "  re460_1:\n"
        "    model: re460\n"
        "    functions: {'2': {name: horn, mode: off}}\n"
        "  re460_2: {model: re460}\n"
        "trains:\n  pair: {cars: [{car: re460_1}, {car: re460_2}], colour: orange}\n"
    )
    status, body = handle(
        AssetStore(tmp_path), backup, "GET", "/rosters/shed/trains", None
    )
    assert status == 200
    assert body["trains"]["pair"]["functions"] == [{"name": "horn", "mode": "latching"}]


def test_a_car_with_functions_of_its_own_serves_their_modes(
    tmp_path: Path, backup: Backup
) -> None:
    """A car listing its own functions gives its own modes, and the first car
    declaring a name is the one that stands, mode and all (ADR-0045, #977)."""
    catalogued(tmp_path)
    (tmp_path / "catalogue" / "re460.yaml").write_text(
        "model: re460\nkind: locomotive\nlength: 220\nfunctions:\n  '2': {name: horn}\n"
    )
    (tmp_path / "layouts").mkdir()
    (tmp_path / "layouts" / "shed.roster.yaml").write_text(
        "roster: shed\n"
        "cars:\n"
        "  re460_1:\n"
        "    model: re460\n"
        "    functions: {'2': {name: horn, mode: momentary}}\n"
        "  re460_2: {model: re460}\n"
        "trains:\n  pair: {cars: [{car: re460_1}, {car: re460_2}], colour: orange}\n"
    )
    status, body = handle(
        AssetStore(tmp_path), backup, "GET", "/rosters/shed/trains", None
    )
    assert status == 200
    assert body["trains"]["pair"]["functions"] == [
        {"name": "horn", "mode": "momentary"}
    ]


def test_a_trains_first_locomotive_is_served_by_its_model(
    tmp_path: Path, backup: Backup
) -> None:
    """What the throttle draws a train as: the model of its first locomotive,
    head first, and `null` for a train with none (ui/THROTTLE.md)."""
    catalogued(tmp_path)
    store = AssetStore(tmp_path)
    doc = {
        "roster": "oval",
        "cars": {"krokodil_a": {"model": "arnold-ce68", "addr": "3"}},
        "trains": {
            "ore": {
                "cars": [{"model": "bench-600"}, {"car": "krokodil_a"}],
                "colour": "orange",
            },
            "wagons": {"cars": [{"model": "bench-600"}], "colour": "orange"},
        },
    }
    assert handle(store, backup, "PUT", "/rosters/oval", doc)[0] == 200
    trains = handle(store, backup, "GET", "/rosters/oval/trains", None)[1]["trains"]
    assert trains["ore"]["locomotive"] == "arnold-ce68"
    assert trains["wagons"]["locomotive"] is None
    assert set(trains["ore"]) == {
        "length",
        "functions",
        "camera",
        "locomotive",
        "addresses",
        "colour",
    }


def test_a_trains_addresses_are_served_head_first(
    tmp_path: Path, backup: Backup
) -> None:
    """Every car's address, head first, for a person to drive the train from
    another throttle, and none for a car without one (#1032)."""
    catalogued(tmp_path)
    store = AssetStore(tmp_path)
    doc = {
        "roster": "oval",
        "cars": {
            "krokodil_a": {"model": "arnold-ce68", "addr": "3"},
            "krokodil_b": {"model": "arnold-ce68", "addr": "47"},
        },
        "trains": {
            "ore": {
                "cars": [
                    {"car": "krokodil_b"},
                    {"model": "bench-600"},
                    {"car": "krokodil_a"},
                ],
                "colour": "orange",
            },
        },
    }
    assert handle(store, backup, "PUT", "/rosters/oval", doc)[0] == 200
    trains = handle(store, backup, "GET", "/rosters/oval/trains", None)[1]["trains"]
    assert trains["ore"]["addresses"] == ["47", "3"]


def test_a_railroad_with_no_roster_owns_nothing_yet(
    store: AssetStore, backup: Backup
) -> None:
    """A drawing made this morning has no roster file beside it, which is not
    a missing railroad: it is a railroad with no trains on it yet. Both routes
    say so — the document is the empty one the stock screen draws itself
    from, and the derived answer has no trains in it."""
    status, body = handle(store, backup, "GET", "/rosters/facing-pair-2", None)
    assert status == 200
    assert body == {"roster": "facing-pair-2", "cars": {}, "trains": {}}
    status, body = handle(store, backup, "GET", "/rosters/facing-pair-2/trains", None)
    assert status == 200
    assert body == {"roster": "facing-pair-2", "trains": {}}


def test_the_catalogue_is_served_as_the_documents_it_holds(
    store: AssetStore, backup: Backup
) -> None:
    """Every model the installation knows, keyed by name and each as written:
    what the screen that edits them reads, rather than the merged models a
    roster is read against (#392)."""
    status, body = handle(store, backup, "GET", "/catalogue", None)
    assert status == 200
    assert body["models"]["arnold-ce68"] == {
        "model": "arnold-ce68",
        "kind": "locomotive",
        "length": 122,
        "manufacturer": "Arnold",
        "scale": "N",
        "description": 'SBB Ce 6/8 II "Krokodil"',
        "functions": {"0": {"name": "lights"}},
    }
    assert "bench-900" in body["models"]


def test_a_model_is_served_as_the_document_it_is(
    store: AssetStore, backup: Backup
) -> None:
    status, body = handle(store, backup, "GET", "/catalogue/conrad-e10", None)
    assert status == 200
    assert body["model"] == "conrad-e10"


def test_an_unknown_model_is_not_found(store: AssetStore, backup: Backup) -> None:
    status, body = handle(store, backup, "GET", "/catalogue/atlantis", None)
    assert status == 404
    assert "atlantis" in body["error"]


def test_an_installation_with_no_catalogue_answers_an_empty_map(
    tmp_path: Path, backup: Backup
) -> None:
    """Which is every fresh box: no `catalogue/` directory is no models yet,
    and the screen that would write the first one has to be able to read the
    empty map to draw itself."""
    status, body = handle(
        AssetStore(tmp_path / "fresh"), backup, "GET", "/catalogue", None
    )
    assert status == 200
    assert body == {"models": {}}


def test_a_model_is_written_and_read_back(tmp_path: Path, backup: Backup) -> None:
    """The round trip a fresh box needs: with no catalogue every car names a
    model the installation has not got, so no roster can be written at all
    until one can be (#392)."""
    doc = {"model": "re460", "kind": "locomotive", "length": 220}
    store = AssetStore(tmp_path)
    assert handle(store, backup, "PUT", "/catalogue/re460", doc) == (
        200,
        {"saved": "re460"},
    )
    assert handle(store, backup, "GET", "/catalogue/re460", None) == (200, doc)


def test_a_model_that_does_not_validate_leaves_no_file_behind(
    tmp_path: Path, backup: Backup
) -> None:
    """400 carrying what the validator said, and nothing written: a
    half-written entry is a roster that stops loading."""
    store = AssetStore(tmp_path)
    status, body = handle(
        store,
        backup,
        "PUT",
        "/catalogue/re460",
        {"model": "re460", "kind": "wagon", "length": 220},
    )
    assert status == 400
    assert "kind" in body["error"]
    assert handle(store, backup, "GET", "/catalogue", None)[1] == {"models": {}}


def test_a_model_with_an_off_function_is_written_and_read_back(
    tmp_path: Path, backup: Backup
) -> None:
    doc = {
        "model": "re460",
        "kind": "locomotive",
        "length": 220,
        "functions": {
            "0": {"name": "headlights"},
            "4": {"name": "shunting", "mode": "off"},
        },
    }
    store = AssetStore(tmp_path)
    assert handle(store, backup, "PUT", "/catalogue/re460", doc) == (
        200,
        {"saved": "re460"},
    )
    assert handle(store, backup, "GET", "/catalogue/re460", None) == (200, doc)


def test_a_model_with_a_mode_of_no_known_word_is_refused(
    tmp_path: Path, backup: Backup
) -> None:
    store = AssetStore(tmp_path)
    status, body = handle(
        store,
        backup,
        "PUT",
        "/catalogue/re460",
        {
            "model": "re460",
            "kind": "locomotive",
            "length": 220,
            "functions": {"4": {"name": "shunting", "mode": "hold"}},
        },
    )
    assert status == 400
    assert "mode must be 'latching', 'momentary' or 'off', got 'hold'" in body["error"]
    assert handle(store, backup, "GET", "/catalogue", None)[1] == {"models": {}}


def test_a_model_with_a_maximum_speed_of_0_is_refused_naming_the_field(
    tmp_path: Path, backup: Backup
) -> None:
    """A train that may run at 0 never moves, so the save is refused and
    nothing is written (#1562)."""
    store = AssetStore(tmp_path)
    status, body = handle(
        store,
        backup,
        "PUT",
        "/catalogue/re460",
        {"model": "re460", "kind": "locomotive", "length": 220, "max_speed": 0},
    )
    assert status == 400
    assert "max_speed" in body["error"]
    assert handle(store, backup, "GET", "/catalogue", None)[1] == {"models": {}}


def test_a_roster_whose_car_has_an_out_of_range_acceleration_is_refused(
    tmp_path: Path, backup: Backup
) -> None:
    """A car's override is validated as its model's would be (#1562)."""
    catalogued(tmp_path)
    store = AssetStore(tmp_path)
    status, body = handle(
        store,
        backup,
        "PUT",
        "/rosters/oval",
        {
            "roster": "oval",
            "cars": {
                "krokodil_a": {"model": "arnold-ce68", "addr": "3", "acceleration": 600}
            },
            "trains": {},
        },
    )
    assert status == 400
    assert "krokodil_a" in body["error"]
    assert "acceleration" in body["error"]
    assert not (tmp_path / "layouts" / "oval.roster.yaml").exists()


def test_a_model_with_a_full_power_speed_of_0_is_refused_naming_the_field(
    tmp_path: Path, backup: Backup
) -> None:
    """A train whose full-power speed is 0 never gains speed (#1574)."""
    store = AssetStore(tmp_path)
    status, body = handle(
        store,
        backup,
        "PUT",
        "/catalogue/re460",
        {"model": "re460", "kind": "locomotive", "length": 220, "full_power": 0},
    )
    assert status == 400
    assert "full_power" in body["error"]
    assert handle(store, backup, "GET", "/catalogue", None)[1] == {"models": {}}


def test_a_roster_whose_car_has_a_full_power_speed_over_100_is_refused(
    tmp_path: Path, backup: Backup
) -> None:
    catalogued(tmp_path)
    store = AssetStore(tmp_path)
    status, body = handle(
        store,
        backup,
        "PUT",
        "/rosters/oval",
        {
            "roster": "oval",
            "cars": {
                "krokodil_a": {"model": "arnold-ce68", "addr": "3", "full_power": 101}
            },
            "trains": {},
        },
    )
    assert status == 400
    assert "krokodil_a" in body["error"]
    assert "full_power" in body["error"]
    assert not (tmp_path / "layouts" / "oval.roster.yaml").exists()


def test_a_model_cannot_be_saved_under_another_name(
    tmp_path: Path, backup: Backup
) -> None:
    """The name in the path is the key every car refers to the model by, so a
    document naming another one is refused rather than filed under this."""
    store = AssetStore(tmp_path)
    status, body = handle(
        store,
        backup,
        "PUT",
        "/catalogue/re465",
        {"model": "re460", "kind": "locomotive", "length": 220},
    )
    assert status == 400
    assert "re460" in body["error"]
    assert handle(store, backup, "GET", "/catalogue", None)[1] == {"models": {}}


def test_a_model_named_as_another_is_refused(store: AssetStore, backup: Backup) -> None:
    """The key tells the files apart and the name tells the models apart, so
    a second `Ae 6/6` is refused and nothing is written (#975). A model with
    no name is named by its key, and that counts too."""
    doc = {"model": "sbb-ae66", "name": "Ae 6/6", "kind": "locomotive", "length": 230}
    assert handle(store, backup, "PUT", "/catalogue/sbb-ae66", doc)[0] == 200
    status, body = handle(
        store, backup, "PUT", "/catalogue/sbb-ae66b", {**doc, "model": "sbb-ae66b"}
    )
    assert (status, body) == (400, {"error": "there is already a model 'Ae 6/6'"})
    status, body = handle(
        store,
        backup,
        "PUT",
        "/catalogue/sbb-ae66b",
        {**doc, "model": "sbb-ae66b", "name": "conrad-e10"},
    )
    assert (status, body) == (400, {"error": "there is already a model 'conrad-e10'"})
    assert (
        "sbb-ae66b" not in handle(store, backup, "GET", "/catalogue", None)[1]["models"]
    )
    # Saving a model again under its own name is not a collision with itself.
    assert handle(store, backup, "PUT", "/catalogue/sbb-ae66", doc)[0] == 200


def test_every_committed_model_loads_and_saves_unchanged(
    store: AssetStore, backup: Backup
) -> None:
    """A model leaving out its name, decoder or mode reads at the defaults
    and is accepted back as it is."""
    models = handle(store, backup, "GET", "/catalogue", None)[1]["models"]
    assert set(models) == {path.stem for path in (ASSETS / "catalogue").glob("*.yaml")}
    for key, doc in models.items():
        assert handle(store, backup, "PUT", f"/catalogue/{key}", doc) == (
            200,
            {"saved": key},
        )
        assert store.catalogue()[key].name == key
        assert handle(store, backup, "GET", f"/catalogue/{key}", None) == (200, doc)


def _deletable(tmp_path: Path) -> AssetStore:
    """A store with one model `ae66`, named `Ae 6/6`, and nothing else."""
    store = AssetStore(tmp_path)
    store.put_model(
        {"model": "ae66", "name": "Ae 6/6", "kind": "locomotive", "length": 230},
        "ae66",
    )
    return store


def test_an_unused_model_is_deleted_with_its_photo(
    tmp_path: Path, backup: Backup
) -> None:
    """Both files go, and the backup hears the store moved, as a save does
    (#976)."""
    store = _deletable(tmp_path)
    store.put_photo(JPEG, "ae66")
    saved: list[bool] = []

    class Saving(Backup):
        def saved(self) -> None:
            saved.append(True)

    assert handle(
        store, Saving(tmp_path, log=lambda _: None), "DELETE", "/catalogue/ae66", None
    ) == (200, {"deleted": "ae66"})
    assert not (tmp_path / "catalogue" / "ae66.yaml").exists()
    assert not (tmp_path / "catalogue" / "ae66.jpg").exists()
    assert saved == [True]
    assert handle(store, backup, "GET", "/catalogue/ae66", None)[0] == 404


def test_an_unphotographed_model_is_deleted(tmp_path: Path, backup: Backup) -> None:
    store = _deletable(tmp_path)
    assert handle(store, backup, "DELETE", "/catalogue/ae66", None) == (
        200,
        {"deleted": "ae66"},
    )
    assert not (tmp_path / "catalogue" / "ae66.yaml").exists()


def test_a_model_a_car_uses_is_refused(tmp_path: Path, backup: Backup) -> None:
    """Nothing deleted, and the words name the railroad and the car, the
    model by its name rather than its key (#976)."""
    store = _deletable(tmp_path)
    store.put_photo(JPEG, "ae66")
    store.put_roster(
        {"roster": "demo", "cars": {"Ae 6/6 11401": {"model": "ae66"}}, "trains": {}},
        "demo",
    )
    store.put_loaded("demo")
    assert handle(store, backup, "DELETE", "/catalogue/ae66", None) == (
        400,
        {"error": "model 'Ae 6/6' is used by railroad 'demo': car 'Ae 6/6 11401'"},
    )
    assert (tmp_path / "catalogue" / "ae66.yaml").exists()
    assert (tmp_path / "catalogue" / "ae66.jpg").exists()


def test_a_model_a_train_on_a_railroad_not_loaded_uses_is_refused(
    tmp_path: Path, backup: Backup
) -> None:
    """Every roster in the store is read, whichever railroad is loaded, and a
    train's model entry counts as a car's `model:` does (#976)."""
    store = _deletable(tmp_path)
    store.put_roster({"roster": "demo", "cars": {}, "trains": {}}, "demo")
    store.put_roster(
        {
            "roster": "station-2",
            "cars": {},
            "trains": {
                "IC 721": {
                    "cars": [{"model": "ae66"}, {"model": "ae66"}],
                    "colour": "orange",
                }
            },
        },
        "station-2",
    )
    store.put_loaded("demo")
    assert handle(store, backup, "DELETE", "/catalogue/ae66", None) == (
        400,
        {"error": "model 'Ae 6/6' is used by railroad 'station-2': train 'IC 721'"},
    )
    assert (tmp_path / "catalogue" / "ae66.yaml").exists()


def test_every_place_a_model_is_used_is_named(tmp_path: Path, backup: Backup) -> None:
    """A model with no `name` is named by its key, and every railroad and
    place using it is listed, so a person knows all there is to change."""
    store = AssetStore(tmp_path)
    store.put_model({"model": "re460", "kind": "locomotive", "length": 220}, "re460")
    store.put_roster(
        {
            "roster": "demo",
            "cars": {"Re 460 001": {"model": "re460"}},
            "trains": {
                "IR 2": {
                    "cars": [{"car": "Re 460 001"}, {"model": "re460"}],
                    "colour": "orange",
                }
            },
        },
        "demo",
    )
    store.put_roster(
        {
            "roster": "station-2",
            "cars": {},
            "trains": {"IC 721": {"cars": [{"model": "re460"}], "colour": "orange"}},
        },
        "station-2",
    )
    assert handle(store, backup, "DELETE", "/catalogue/re460", None) == (
        400,
        {
            "error": "model 're460' is used by railroad 'demo': car 'Re 460 001',"
            " train 'IR 2'; railroad 'station-2': train 'IC 721'"
        },
    )


def test_a_roster_is_read_as_written_for_what_it_uses(
    tmp_path: Path, backup: Backup
) -> None:
    """A roster that would not validate — hand-edited, half-made — still
    holds a model by name, and is not where a deletion slips through."""
    store = _deletable(tmp_path)
    (tmp_path / "layouts").mkdir()
    (tmp_path / "layouts" / "demo.roster.yaml").write_text(
        "roster: demo\ncars:\n  x: {model: ae66, kind: spaceship}\n"
        "trains:\n  odd: {cars: []}\n  odder: 7\n"
    )
    assert handle(store, backup, "DELETE", "/catalogue/ae66", None) == (
        400,
        {"error": "model 'Ae 6/6' is used by railroad 'demo': car 'x'"},
    )


def test_deleting_a_model_that_is_not_there_is_not_found(
    store: AssetStore, backup: Backup
) -> None:
    assert handle(store, backup, "DELETE", "/catalogue/atlantis", None) == (
        404,
        {"error": "no model 'atlantis'"},
    )


JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF" + bytes(range(64))
"""Bytes that open as a JPEG does. Not a picture: the store keeps what it is
handed and reads none of it (#626)."""


def test_a_photo_is_written_and_read_back(tmp_path: Path, backup: Backup) -> None:
    """The route is the picture, so `GET` and `PUT` are inverses here as they
    are on a document — and the body is the JPEG itself rather than a document
    carrying it, these being the first routes on this face that are not JSON
    either way (#626)."""
    catalogued(tmp_path)
    store = AssetStore(tmp_path)
    assert handle(store, backup, "PUT", "/catalogue/arnold-ce68/photo", JPEG) == (
        200,
        {"saved": "arnold-ce68"},
    )
    assert handle(store, backup, "GET", "/catalogue/arnold-ce68/photo", None) == (
        200,
        {"jpeg": JPEG},
    )
    assert (tmp_path / "catalogue" / "arnold-ce68.jpg").read_bytes() == JPEG


def test_a_model_with_no_photo_is_not_found(store: AssetStore, backup: Backup) -> None:
    """Nothing on the document says whether there is a picture — the photo
    exists when the file does — so the 404 is how a screen learns there is
    none to draw."""
    status, body = handle(store, backup, "GET", "/catalogue/arnold-ce68/photo", None)
    assert status == 404
    assert "arnold-ce68" in body["error"]


def test_a_second_photo_replaces_the_one_before_it(
    tmp_path: Path, backup: Backup
) -> None:
    """One model has one photo, as one name has one document: a better picture
    is the same route written again."""
    catalogued(tmp_path)
    store = AssetStore(tmp_path)
    handle(store, backup, "PUT", "/catalogue/arnold-ce68/photo", JPEG)
    better = JPEG + b"\xff\xd9"
    assert handle(store, backup, "PUT", "/catalogue/arnold-ce68/photo", better) == (
        200,
        {"saved": "arnold-ce68"},
    )
    assert handle(store, backup, "GET", "/catalogue/arnold-ce68/photo", None) == (
        200,
        {"jpeg": better},
    )


def test_a_body_that_is_not_a_jpeg_is_refused(tmp_path: Path, backup: Backup) -> None:
    """The file is named `.jpg` and what reads it reads the name, so the magic
    number is checked and nothing is written where it is wrong — a document
    arriving on this route included, the body here being bytes."""
    catalogued(tmp_path)
    store = AssetStore(tmp_path)
    for body in (b"\x89PNG\r\n\x1a\n", {"photo": "arnold-ce68"}):
        status, said = handle(
            store, backup, "PUT", "/catalogue/arnold-ce68/photo", body
        )
        assert status == 400
        assert "arnold-ce68" in said["error"]
    assert not (tmp_path / "catalogue" / "arnold-ce68.jpg").exists()


def test_a_photo_of_a_model_the_installation_has_not_is_refused(
    tmp_path: Path, backup: Backup
) -> None:
    """400 rather than 404: the request names a route that is there and hands
    it a picture of a product nothing in the catalogue knows, which is the
    client's mistake and not a missing page."""
    catalogued(tmp_path)
    store = AssetStore(tmp_path)
    status, body = handle(store, backup, "PUT", "/catalogue/atlantis/photo", JPEG)
    assert status == 400
    assert "atlantis" in body["error"]
    assert not (tmp_path / "catalogue" / "atlantis.jpg").exists()


def test_a_photo_is_served_over_http_as_the_bytes_it_is(tmp_path: Path) -> None:
    """End to end, because this is the one reply on this face that is not JSON
    and the headers are the whole of what says so: the PUT carries the JPEG as
    its body, the GET answers those bytes under `image/jpeg`, and a
    cache-buster on the way back is no new route (#626)."""
    catalogued(tmp_path)
    server = make_server(tmp_path, port=0)
    url = f"http://127.0.0.1:{server.server_port}"
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        saved = Request(f"{url}/catalogue/arnold-ce68/photo", data=JPEG, method="PUT")
        with urlopen(saved) as stored:
            assert json.load(stored) == {"saved": "arnold-ce68"}

        with urlopen(f"{url}/catalogue/arnold-ce68/photo?v=2") as served_photo:
            assert served_photo.headers.get("Content-Type") == "image/jpeg"
            assert served_photo.read() == JPEG

        with pytest.raises(HTTPError) as missing:
            urlopen(f"{url}/catalogue/conrad-e10/photo")
        assert missing.value.code == 404

        # And the page on another origin that would write over it.
        foreign = Request(
            f"{url}/catalogue/arnold-ce68/photo",
            data=JPEG,
            headers={"Origin": "http://evil.example"},
            method="PUT",
        )
        with pytest.raises(HTTPError) as refused:
            urlopen(foreign)
        assert refused.value.code == 403
        assert refused.value.headers.get("Access-Control-Allow-Origin") is None
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_a_photo_of_a_model_whose_name_carries_a_percent_is_served(
    tmp_path: Path,
) -> None:
    """Over the socket, because the decode is the point: `a%2Fb` is a legal
    model name (`check_name` bars only '.' and '/'), so the route naming its
    photo is `/catalogue/a%252Fb/photo` and the escape has to survive being
    read once.

    The request handler asked whether the body was bytes of the raw path and
    `_route` asked `photo_of` of a route already read, so the path was decoded
    twice on one side and once on the other: the body went on as raw bytes and
    the reply was `404 no route` (#640).
    """
    catalogued(tmp_path)
    server = make_server(tmp_path, port=0)
    url = f"http://127.0.0.1:{server.server_port}"
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        document = {"model": "a%2Fb", "kind": "locomotive", "length": 220}
        filed = Request(
            f"{url}/catalogue/a%252Fb", data=json.dumps(document).encode(), method="PUT"
        )
        with urlopen(filed) as stored:
            assert json.load(stored) == {"saved": "a%2Fb"}

        saved = Request(f"{url}/catalogue/a%252Fb/photo", data=JPEG, method="PUT")
        with urlopen(saved) as stored:
            assert json.load(stored) == {"saved": "a%2Fb"}

        with urlopen(f"{url}/catalogue/a%252Fb/photo") as served_photo:
            assert served_photo.status == 200
            assert served_photo.headers.get("Content-Type") == "image/jpeg"
            assert served_photo.read() == JPEG
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_only_the_catalogue_photo_route_takes_bytes() -> None:
    """Which routes take a body that is not JSON is a question about the
    route, and `photo` is a document name like any other.

    A path merely ending in `/photo` was read as raw bytes, so a drawing, a
    model, a roster or a script by that name had its document handed on as
    bytes and was refused (#635).
    """
    assert takes_bytes("/catalogue/arnold-ce68/photo")
    assert takes_bytes("/catalogue/arnold-ce68/photo?v=2")
    for route in (
        "/drawings/photo",
        "/catalogue/photo",
        "/rosters/photo",
        "/scripts/photo",
        "/catalogue/arnold-ce68/left/photo",
    ):
        assert not takes_bytes(route), route


def test_a_document_named_photo_is_a_document(tmp_path: Path) -> None:
    """Over the socket, because reading the body is the HTTP face's: a
    document named `photo` goes out and comes back as JSON on a document
    route, and the catalogue's photo route is the only one it does not
    (#635)."""
    catalogued(tmp_path)
    documents: dict[str, dict[str, Any]] = {
        "/drawings/photo": {"drawing": "photo", "symbols": {}},
        "/catalogue/photo": {"model": "photo", "kind": "locomotive", "length": 220},
    }
    server = make_server(tmp_path, port=0)
    url = f"http://127.0.0.1:{server.server_port}"
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        for route, doc in documents.items():
            saved = Request(
                f"{url}{route}", data=json.dumps(doc).encode(), method="PUT"
            )
            with urlopen(saved) as stored:
                assert json.load(stored) == {"saved": "photo"}

            with urlopen(f"{url}{route}") as served:
                assert served.headers.get("Content-Type") == "application/json"
                assert json.load(served) == doc
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_a_document_holding_a_jpeg_field_is_answered_as_a_document(
    tmp_path: Path, backup: Backup
) -> None:
    """The media type of a reply is the route's to say.

    A `jpeg` key was a thing any document could hold, so a payload read for
    one answered `GET /catalogue/<model>` with a JPEG of whatever that field
    held (#635). The field holds text here because the store refuses a
    document holding bytes outright (#641), and the rule under test is the
    same one: what the reply is, is the route's.
    """
    catalogued(tmp_path)
    document = tmp_path / "catalogue" / "arnold-ce68.yaml"
    document.write_text(f"{document.read_text().rstrip()}\njpeg: on the shelf\n")
    store = AssetStore(tmp_path)

    status, body = handle(store, backup, "GET", "/catalogue/arnold-ce68", None)
    assert status == 200
    assert body["jpeg"] == "on the shelf"
    assert media_type(body) == "application/json"

    handle(store, backup, "PUT", "/catalogue/arnold-ce68/photo", JPEG)
    photo = handle(store, backup, "GET", "/catalogue/arnold-ce68/photo", None)
    assert media_type(photo[1]) == "image/jpeg"


def test_a_model_holding_a_date_is_served_as_the_text_it_was_typed_as(
    tmp_path: Path,
) -> None:
    """Over the socket, because what went wrong was the reply rather than the
    routing: an unquoted `bought: 2026-10-05` read back as a `datetime.date`,
    `json.dumps` raised in `_respond` outside `handle`'s hands, and the model
    and the whole catalogue answered nothing at all — one hand-edited file
    blanking the catalogue screen (#641).
    """
    catalogued(tmp_path)
    document = tmp_path / "catalogue" / "arnold-ce68.yaml"
    document.write_text(f"{document.read_text().rstrip()}\nbought: 2026-10-05\n")
    server = make_server(tmp_path, port=0)
    url = f"http://127.0.0.1:{server.server_port}"
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urlopen(f"{url}/catalogue/arnold-ce68") as served:
            assert served.status == 200
            assert served.headers.get("Content-Type") == "application/json"
            assert json.load(served)["bought"] == "2026-10-05"

        with urlopen(f"{url}/catalogue") as listed:
            assert listed.status == 200
            models = json.load(listed)["models"]
            assert models["arnold-ce68"]["bought"] == "2026-10-05"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.mark.parametrize(
    "held",
    ["jpeg: !!binary |\n  /9j/4AAQ", "bought: .inf"],
    ids=["bytes", "infinity"],
)
def test_a_model_holding_what_no_document_can_hold_is_a_bad_request(
    tmp_path: Path, backup: Backup, held: str
) -> None:
    """Over the socket as well as in process, because the two have to agree:
    a document holding what JSON cannot carry is the status a model file that
    does not validate already gets, and the error names the document so the
    person can find the file and quote what they meant.

    `GET /catalogue` is answered too: the list reads every model, and one
    unreadable file is a 400 for the list rather than a connection dropped
    mid-reply (#641).

    Bytes JSON has no word for at all; `.inf` it writes as `Infinity`, which
    is a word no reader of this contract has — the reply left the socket with
    200 on it and a browser's `JSON.parse` threw, blanking the catalogue
    screen exactly as an unquoted date had (#649).
    """
    catalogued(tmp_path)
    document = tmp_path / "catalogue" / "arnold-ce68.yaml"
    document.write_text(f"{document.read_text().rstrip()}\n{held}\n")
    in_process = handle(
        AssetStore(tmp_path), backup, "GET", "/catalogue/arnold-ce68", None
    )
    assert in_process[0] == 400
    assert "arnold-ce68" in in_process[1]["error"]

    server = make_server(tmp_path, port=0)
    url = f"http://127.0.0.1:{server.server_port}"
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        for route in (f"{url}/catalogue/arnold-ce68", f"{url}/catalogue"):
            with pytest.raises(HTTPError) as refused:
                urlopen(route)
            assert refused.value.code == 400, route
            assert refused.value.headers.get("Content-Type") == "application/json"
            assert "arnold-ce68" in json.load(refused.value)["error"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_a_model_holding_a_number_with_a_fraction_is_served_as_the_number(
    tmp_path: Path,
) -> None:
    """The other side of the refusal above: a float JSON can write is a number
    a document holds, out over the socket and back in through a save unchanged
    (#649). In a field nothing here branches on, which is where a fraction
    turns up — a length is counted in millimetres and is a whole number of
    them (`check_length`).
    """
    catalogued(tmp_path)
    document = tmp_path / "catalogue" / "arnold-ce68.yaml"
    document.write_text(f"{document.read_text().rstrip()}\nweight: 1.5\n")
    server = make_server(tmp_path, port=0)
    url = f"http://127.0.0.1:{server.server_port}"
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urlopen(f"{url}/catalogue/arnold-ce68") as served:
            assert served.status == 200
            model = json.load(served)
            assert model["weight"] == 1.5

        saved = Request(
            f"{url}/catalogue/arnold-ce68",
            data=json.dumps(model).encode(),
            method="PUT",
        )
        with urlopen(saved) as stored:
            assert json.load(stored) == {"saved": "arnold-ce68"}

        with urlopen(f"{url}/catalogue/arnold-ce68") as again:
            assert json.load(again)["weight"] == 1.5
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.mark.parametrize(
    "held",
    ["NaN", "Infinity", "-Infinity", "1e400", "-1e400"],
    ids=["nan", "infinity", "minus-infinity", "overflow", "minus-overflow"],
)
def test_a_put_body_holding_a_number_that_is_not_finite_is_refused(
    tmp_path: Path, held: str
) -> None:
    """`json.loads` reads the bare tokens `NaN`, `Infinity` and `-Infinity`
    that no other reader of this contract has a word for, so a body holding
    one is a body that is not JSON: the route answers what a missing body
    gets and the model's file is never written (#649).

    `1e400` is the same fault spelled as a numeric literal: the tokens come
    past `parse_constant` and this one comes past `parse_float`, both of them
    arriving as a float that is not finite, and the store would have answered
    200, written `.inf` and then refused every later read of the model and of
    the whole catalogue (#654).

    Over the socket, because reading the body is the HTTP face's.
    """
    catalogued(tmp_path)
    filed = tmp_path / "catalogue" / "re460.yaml"
    server = make_server(tmp_path, port=0)
    url = f"http://127.0.0.1:{server.server_port}"
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        body = (
            '{"model": "re460", "kind": "locomotive", "length": 220,'
            f' "weight": {held}}}'
        ).encode()
        with pytest.raises(HTTPError) as refused:
            urlopen(Request(f"{url}/catalogue/re460", data=body, method="PUT"))
        assert refused.value.code == 400
        assert not filed.exists()

        with urlopen(f"{url}/catalogue") as listed:
            assert "re460" not in json.load(listed)["models"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.mark.parametrize("held", ["1e300", "1e-5"], ids=["large", "small"])
def test_a_put_body_holding_a_large_finite_number_is_saved(
    tmp_path: Path, held: str
) -> None:
    """The other side of that refusal: what the overflow is refused for is
    being infinite and not for being large, so a number a double holds is a
    number a document holds — saved, and read back as the number it was
    (#654).

    The whole round trip over the socket, because being accepted is only half
    of it: the store wrote these two with an exponent and no dot, which its
    own reader then read as text, so a `PUT` the face answered 200 to left a
    string in the field (`yamlfile._Writer`).
    """
    catalogued(tmp_path)
    filed = tmp_path / "catalogue" / "re460.yaml"
    server = make_server(tmp_path, port=0)
    url = f"http://127.0.0.1:{server.server_port}"
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        body = (
            '{"model": "re460", "kind": "locomotive", "length": 220,'
            f' "weight": {held}}}'
        ).encode()
        with urlopen(Request(f"{url}/catalogue/re460", data=body, method="PUT")) as put:
            assert json.load(put) == {"saved": "re460"}
        assert filed.exists()

        with urlopen(f"{url}/catalogue/re460") as served:
            assert json.load(served)["weight"] == float(held)

        with urlopen(f"{url}/catalogue") as listed:
            assert json.load(listed)["models"]["re460"]["weight"] == float(held)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


SCRIPT = 'def point(addr: str) -> str:\n\treturn f"<T {addr} 1>"  # kürzer\\n'
"""A script with everything a JSON round trip can lose: quotes, a backslash
that is not an escape, a tab, non-ASCII and no trailing newline."""


def test_a_script_is_written_and_read_back(tmp_path: Path, backup: Backup) -> None:
    """The route is the document, so `GET` and `PUT` are inverses here as they
    are on a roster — and the text comes back as it went in, because it is
    source the translator loads and nothing in the store reads it.

    Under a railroad with no drawing, as a roster's `PUT` is: a box is
    commissioned before anybody has drawn it."""
    store = AssetStore(tmp_path)
    doc = {"script": "shed", "text": SCRIPT}
    assert handle(store, backup, "PUT", "/scripts/shed", doc) == (
        200,
        {"saved": "shed"},
    )
    assert handle(store, backup, "GET", "/scripts/shed", None) == (
        200,
        {"script": "shed", "text": SCRIPT},
    )


def test_a_railroad_with_no_script_is_not_found(
    store: AssetStore, backup: Backup
) -> None:
    """A translator handed nothing has nothing to run, and an empty document
    would read as a railroad whose script says nothing."""
    status, body = handle(store, backup, "GET", "/scripts/crossover-yard", None)
    assert status == 404
    assert "crossover-yard" in body["error"]


def test_a_script_must_name_the_railroad_it_is_saved_under(
    tmp_path: Path, backup: Backup
) -> None:
    """The name in the path is the railroad the translator asks for, so a
    document naming another one is refused rather than filed under this."""
    store = AssetStore(tmp_path)
    status, body = handle(
        store, backup, "PUT", "/scripts/shed", {"script": "yard", "text": SCRIPT}
    )
    assert status == 400
    assert "yard" in body["error"]
    assert not (tmp_path / "layouts").exists()


def test_a_script_document_carries_text_and_nothing_else_will_do(
    tmp_path: Path, backup: Backup
) -> None:
    """Every way the document can be wrong, and none of them writes a file:
    the store keeps text it never reads, so the shape is the whole of what it
    can check."""
    store = AssetStore(tmp_path)
    for body in (None, [SCRIPT], {"script": "shed"}, {"script": "shed", "text": 3}):
        assert handle(store, backup, "PUT", "/scripts/shed", body)[0] == 400
    assert not (tmp_path / "layouts").exists()


def test_a_name_with_a_slash_in_it_is_no_script_route(
    store: AssetStore, backup: Backup
) -> None:
    """As for a drawing and a model: one script per railroad, and nothing
    hangs below it."""
    assert handle(store, backup, "GET", "/scripts/crossover-yard/meet", None)[0] == 404


CLOCK = {"start": "12:30", "speed_up": 8}
"""A railroad's kept clock, at a time YAML 1.1 reads as a number unquoted."""


def test_a_clock_is_written_and_read_back(tmp_path: Path, backup: Backup) -> None:
    """The route is the document, as a roster's is, and the file it lands in
    reads back as the time it was (ADR-0090, decision 3)."""
    store = AssetStore(tmp_path)
    assert handle(store, backup, "PUT", "/clocks/shed", CLOCK) == (
        200,
        {"saved": "shed"},
    )
    assert handle(store, backup, "GET", "/clocks/shed", None) == (200, CLOCK)
    assert (tmp_path / "layouts" / "shed.clock.yaml").exists()


def test_a_railroad_with_no_clock_is_not_found(
    store: AssetStore, backup: Backup
) -> None:
    """A railroad that keeps no clock starts at the box's wall time, which is
    no document the store could answer with (ADR-0090, decision 4)."""
    status, body = handle(store, backup, "GET", "/clocks/crossover-yard", None)
    assert status == 404
    assert "crossover-yard" in body["error"]


def test_a_clock_that_is_not_one_is_refused_and_writes_nothing(
    tmp_path: Path, backup: Backup
) -> None:
    store = AssetStore(tmp_path)
    for body in (
        None,
        {"start": "12:30"},
        {"start": 750, "speed_up": 8},
        {"start": "12:30", "speed_up": 0},
    ):
        assert handle(store, backup, "PUT", "/clocks/shed", body)[0] == 400
    assert not (tmp_path / "layouts").exists()


def test_a_hand_written_clock_that_is_not_one_is_a_bad_request(
    tmp_path: Path, backup: Backup
) -> None:
    """Unquoted, `12:30` is the number 750 to the store's reader."""
    (tmp_path / "layouts").mkdir()
    (tmp_path / "layouts" / "shed.clock.yaml").write_text("start: 12:30\nspeed_up: 8\n")
    status, body = handle(AssetStore(tmp_path), backup, "GET", "/clocks/shed", None)
    assert status == 400
    assert "HH:MM" in body["error"]


SETTINGS = {"point_gap": 1.5}
"""A railroad's kept settings (#1126)."""


def test_settings_are_written_and_read_back(tmp_path: Path, backup: Backup) -> None:
    """The route is the document, as a clock's is (#1126)."""
    store = AssetStore(tmp_path)
    assert handle(store, backup, "PUT", "/settings/shed", SETTINGS) == (
        200,
        {"saved": "shed"},
    )
    assert handle(store, backup, "GET", "/settings/shed", None) == (200, SETTINGS)
    assert (tmp_path / "layouts" / "shed.settings.yaml").exists()


def test_a_railroad_with_no_settings_is_not_found(
    store: AssetStore, backup: Backup
) -> None:
    """A railroad that keeps none is loaded at the defaults, which `layout`
    holds and the store does not."""
    status, body = handle(store, backup, "GET", "/settings/crossover-yard", None)
    assert status == 404
    assert "crossover-yard" in body["error"]


def test_settings_that_are_not_settings_are_refused_and_write_nothing(
    tmp_path: Path, backup: Backup
) -> None:
    store = AssetStore(tmp_path)
    for body in (
        None,
        {},
        {"point_gap": 6},
        {"point_gap": -1},
        {"point_gap": "1"},
        {"point_gap": 1, "other": 2},
    ):
        assert handle(store, backup, "PUT", "/settings/shed", body)[0] == 400
    assert not (tmp_path / "layouts").exists()


def test_hand_written_settings_that_are_not_settings_are_a_bad_request(
    tmp_path: Path, backup: Backup
) -> None:
    (tmp_path / "layouts").mkdir()
    (tmp_path / "layouts" / "shed.settings.yaml").write_text("point_gap: 9\n")
    status, body = handle(AssetStore(tmp_path), backup, "GET", "/settings/shed", None)
    assert status == 400
    assert "point_gap" in body["error"]


def test_settings_with_speeds_are_refused_and_write_nothing(
    tmp_path: Path, backup: Backup
) -> None:
    """`speeds` is no field of the railroad's settings, refused as any other
    unknown field is (#1666)."""
    store = AssetStore(tmp_path)
    kept = {"point_gap": 1.5}
    assert handle(store, backup, "PUT", "/settings/shed", kept)[0] == 200
    body = {"point_gap": 1, "speeds": {"clear": 80, "caution": 25}}
    status, said = handle(store, backup, "PUT", "/settings/shed", body)
    assert status == 400
    assert "speeds" in said["error"]
    assert handle(store, backup, "GET", "/settings/shed", None) == (200, kept)


def test_settings_keep_short_blocks_beside_the_gap(
    tmp_path: Path, backup: Backup
) -> None:
    """`short_blocks` is optional, `true` or `false` and nothing like them
    (#1286)."""
    store = AssetStore(tmp_path)
    kept = {"point_gap": 1.5, "short_blocks": True}
    assert handle(store, backup, "PUT", "/settings/shed", kept)[0] == 200
    assert handle(store, backup, "GET", "/settings/shed", None) == (200, kept)
    for stated in ("yes", 1, 0, None):
        body = {"point_gap": 1, "short_blocks": stated}
        status, said = handle(store, backup, "PUT", "/settings/shed", body)
        assert status == 400, body
        assert "short_blocks" in said["error"]
    assert handle(store, backup, "GET", "/settings/shed", None) == (200, kept)


def test_short_blocks_that_is_no_bool_writes_nothing(
    tmp_path: Path, backup: Backup
) -> None:
    store = AssetStore(tmp_path)
    body = {"point_gap": 1, "short_blocks": "yes"}
    assert handle(store, backup, "PUT", "/settings/shed", body)[0] == 400
    assert not (tmp_path / "layouts").exists()


def test_settings_keep_without_sensors_beside_the_gap(
    tmp_path: Path, backup: Backup
) -> None:
    """`without_sensors` is optional, `true` or `false` and nothing like
    them (#1316)."""
    store = AssetStore(tmp_path)
    kept = {"point_gap": 1.5, "without_sensors": True}
    assert handle(store, backup, "PUT", "/settings/shed", kept)[0] == 200
    assert handle(store, backup, "GET", "/settings/shed", None) == (200, kept)
    for stated in ("yes", 1, 0, None):
        body = {"point_gap": 1, "without_sensors": stated}
        status, said = handle(store, backup, "PUT", "/settings/shed", body)
        assert status == 400, body
        assert "without_sensors" in said["error"]
    assert handle(store, backup, "GET", "/settings/shed", None) == (200, kept)


def test_without_sensors_that_is_no_bool_writes_nothing(
    tmp_path: Path, backup: Backup
) -> None:
    store = AssetStore(tmp_path)
    body = {"point_gap": 1, "without_sensors": "yes"}
    assert handle(store, backup, "PUT", "/settings/shed", body)[0] == 400
    assert not (tmp_path / "layouts").exists()


INSTALLATION = {"throttle_silence": 10.0}
"""The installation's kept settings (#1132)."""


def test_the_installations_settings_are_written_and_read_back(
    tmp_path: Path, backup: Backup
) -> None:
    """Built as `/loaded` is, at the store root (#1132)."""
    store = AssetStore(tmp_path)
    assert handle(store, backup, "PUT", "/installation", INSTALLATION) == (
        200,
        {"saved": "installation"},
    )
    assert handle(store, backup, "GET", "/installation", None) == (200, INSTALLATION)
    assert (tmp_path / "installation.yaml").exists()


def test_the_installations_sensor_silence_is_written_and_read_back(
    tmp_path: Path, backup: Backup
) -> None:
    """Beside the throttle silence or alone (#1149)."""
    store = AssetStore(tmp_path)
    for doc in (
        {"throttle_silence": 10.0, "sensor_silence": 20.0},
        {"sensor_silence": 20.0},
    ):
        assert handle(store, backup, "PUT", "/installation", doc)[0] == 200
        assert handle(store, backup, "GET", "/installation", None) == (200, doc)


def test_the_installations_arrival_allowance_is_written_and_read_back(
    tmp_path: Path, backup: Backup
) -> None:
    """Beside the two silences or alone (#1188)."""
    store = AssetStore(tmp_path)
    for doc in (
        {"throttle_silence": 10.0, "sensor_silence": 20.0, "arrival_allowance": 120.0},
        {"arrival_allowance": 120.0},
    ):
        assert handle(store, backup, "PUT", "/installation", doc)[0] == 200
        assert handle(store, backup, "GET", "/installation", None) == (200, doc)


def test_the_installations_confirm_time_and_clear_hold_are_written_and_read_back(
    tmp_path: Path, backup: Backup
) -> None:
    """Beside the silences or alone, `0` included (rails49/.github#88)."""
    store = AssetStore(tmp_path)
    for doc in (
        {
            "throttle_silence": 10.0,
            "sensor_silence": 20.0,
            "arrival_allowance": 120.0,
            "confirm_time": 2.0,
            "clear_hold": 0.0,
        },
        {"confirm_time": 5.0},
        {"clear_hold": 0.0},
    ):
        assert handle(store, backup, "PUT", "/installation", doc)[0] == 200
        assert handle(store, backup, "GET", "/installation", None) == (200, doc)


def test_the_installations_scale_is_written_and_read_back_a_string(
    tmp_path: Path, backup: Backup
) -> None:
    """Beside every other field or alone, `0` and `1` still strings
    (rails49/.github#90)."""
    store = AssetStore(tmp_path)
    for doc in (
        {"scale": "0"},
        {"scale": "1"},
        {
            "throttle_silence": 10.0,
            "sensor_silence": 20.0,
            "arrival_allowance": 120.0,
            "confirm_time": 2.0,
            "clear_hold": 0.0,
            "scale": "H0",
        },
    ):
        assert handle(store, backup, "PUT", "/installation", doc)[0] == 200
        assert handle(store, backup, "GET", "/installation", None) == (200, doc)


def test_an_installation_with_no_settings_is_not_found(
    tmp_path: Path, backup: Backup
) -> None:
    """`layout` runs at the defaults, which it holds and the store does not."""
    status, body = handle(AssetStore(tmp_path), backup, "GET", "/installation", None)
    assert status == 404
    assert "installation" in body["error"]


def test_installation_settings_that_are_not_settings_are_refused(
    tmp_path: Path, backup: Backup
) -> None:
    store = AssetStore(tmp_path)
    for body in (
        None,
        {},
        {"throttle_silence": 1},
        {"throttle_silence": 61},
        {"throttle_silence": "10"},
        {"throttle_silence": True},
        {"throttle_silence": 10, "other": 2},
        {"sensor_silence": 1},
        {"sensor_silence": 61},
        {"sensor_silence": "3"},
        {"sensor_silence": True},
        {"throttle_silence": 10, "sensor_silence": 61},
        {"arrival_allowance": 4},
        {"arrival_allowance": 601},
        {"arrival_allowance": "60"},
        {"throttle_silence": 10, "arrival_allowance": 601},
        {"confirm_time": -0.1},
        {"confirm_time": 5.1},
        {"confirm_time": "0.3"},
        {"clear_hold": -0.1},
        {"clear_hold": 5.1},
        {"clear_hold": True},
        {"throttle_silence": 10, "clear_hold": 5.1},
        {"scale": 0},
        {"scale": "HO"},
    ):
        assert handle(store, backup, "PUT", "/installation", body)[0] == 400, body
    assert not (tmp_path / "installation.yaml").exists()


def test_hand_written_installation_settings_that_are_not_are_a_bad_request(
    tmp_path: Path, backup: Backup
) -> None:
    (tmp_path / "installation.yaml").write_text("throttle_silence: 100\n")
    status, body = handle(AssetStore(tmp_path), backup, "GET", "/installation", None)
    assert status == 400
    assert "throttle_silence" in body["error"]


def test_installation_settings_arm_the_backup_as_a_save_does(tmp_path: Path) -> None:
    saved: list[bool] = []

    class Saving(Backup):
        def saved(self) -> None:
            saved.append(True)

    backup = Saving(tmp_path, log=lambda _: None)
    handle(AssetStore(tmp_path), backup, "PUT", "/installation", INSTALLATION)
    assert saved == [True]


PASS = {
    "at": "2026-12-02T20:14:05Z",
    "fraction": 0.3,
    "direction": "forward",
    "speed": 707.7,
    "block": "up_w",
    "entry": "up_w.A",
    "seconds": 2.402,
    "length": 1700,
    "cars": 4,
}
"""The example measurement of `decoders/<addr>.yaml` (#1476)."""


def decoder_files(root: Path) -> list[str]:
    """What is under `decoders/`, temporary files included."""
    folder = root / "decoders"
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def test_an_installation_with_no_decoders_answers_an_empty_map(
    tmp_path: Path, backup: Backup
) -> None:
    status, body = handle(AssetStore(tmp_path), backup, "GET", "/decoders", None)
    assert (status, body) == (200, {"decoders": {}})


RECORD: dict[str, Any] = {
    "addr": "11",
    "make": "lenz-silver-plus-mini",
    "cvs": {"2": 2, "3": 0, "4": 0, "5": 84, "6": 43, "29": 6, "51": 0},
    "set_at": "2026-12-01T19:02:11Z",
    "measurements": [PASS],
}
"""A decoder control has set, as `decoders/<addr>.yaml` has it
(rails49/.github#116)."""

UNSHIPPED = (
    'addr: "12"\nmake: other\ncvs: {"5": 84}\n'
    'set_at: "2026-12-01T19:02:11Z"\nmeasurements: []\n'
)
"""A record naming a make this build does not ship."""


def test_a_put_writes_the_record_and_answers_it(
    store: AssetStore, backup: Backup, tmp_path: Path
) -> None:
    assert handle(store, backup, "PUT", "/decoders/11", RECORD) == (200, RECORD)
    assert yaml.safe_load((tmp_path / "decoders" / "11.yaml").read_text()) == RECORD
    assert handle(store, backup, "GET", "/decoders/11", None) == (200, RECORD)
    assert handle(store, backup, "GET", "/decoders", None) == (
        200,
        {"decoders": {"11": RECORD}},
    )


def test_a_put_records_file_has_cvs_on_one_line(
    store: AssetStore, backup: Backup, tmp_path: Path
) -> None:
    handle(store, backup, "PUT", "/decoders/11", RECORD)
    assert (tmp_path / "decoders" / "11.yaml").read_text() == (
        "addr: '11'\n"
        "make: lenz-silver-plus-mini\n"
        "cvs: {'2': 2, '3': 0, '4': 0, '5': 84, '6': 43, '29': 6, '51': 0}\n"
        "set_at: '2026-12-01T19:02:11Z'\n"
        "measurements:\n"
        "- {at: '2026-12-02T20:14:05Z', fraction: 0.3, direction: forward,"
        " speed: 707.7, block: up_w, entry: up_w.A, seconds: 2.402, length: 1700,"
        " cars: 4}\n"
    )


def test_a_put_in_any_order_is_written_in_the_contracts_order(
    store: AssetStore, backup: Backup, tmp_path: Path
) -> None:
    shuffled = dict(reversed(RECORD.items()))
    shuffled["cvs"] = {"51": 0, "6": 43, "2": 2, "29": 6, "5": 84, "4": 0, "3": 0}
    status, answer = handle(store, backup, "PUT", "/decoders/11", shuffled)
    assert (status, answer) == (200, RECORD)
    assert list(answer) == list(RECORD)
    assert list(answer["cvs"]) == list(RECORD["cvs"])
    written = yaml.safe_load((tmp_path / "decoders" / "11.yaml").read_text())
    assert list(written) == list(RECORD)
    assert list(written["cvs"]) == list(RECORD["cvs"])


def test_a_second_put_replaces_the_record(
    store: AssetStore, backup: Backup, tmp_path: Path
) -> None:
    handle(store, backup, "PUT", "/decoders/11", RECORD)
    cleared: dict[str, Any] = {"addr": "11", "measurements": []}
    assert handle(store, backup, "PUT", "/decoders/11", cleared) == (200, cleared)
    assert yaml.safe_load((tmp_path / "decoders" / "11.yaml").read_text()) == cleared


@pytest.mark.parametrize(
    "body",
    [
        {**RECORD, "addr": "12"},
        {k: v for k, v in RECORD.items() if k != "set_at"},
        {**RECORD, "make": "other"},
        {**RECORD, "cvs": {5: 84}},
        {**RECORD, "cvs": {"05": 84}},
        {**RECORD, "cvs": {"5": 256}},
        {**RECORD, "set_at": "yesterday"},
        {**RECORD, "top_speed": 120},
        {**RECORD, "measurements": [{**PASS, "fraction": 0}]},
        "fast",
    ],
    ids=[
        "another addr",
        "no set_at",
        "a make not shipped",
        "an int CV number",
        "a leading zero",
        "a value over 255",
        "set_at not a time",
        "a top speed",
        "fraction 0",
        "not a document",
    ],
)
@pytest.mark.parametrize("before", [None, RECORD], ids=["no file", "a record"])
def test_a_put_the_contract_refuses_writes_nothing(
    store: AssetStore,
    backup: Backup,
    tmp_path: Path,
    body: Any,
    before: dict[str, Any] | None,
) -> None:
    if before is not None:
        handle(store, backup, "PUT", "/decoders/11", before)
    path = tmp_path / "decoders" / "11.yaml"
    text = path.read_text() if before is not None else None

    status, said = handle(store, backup, "PUT", "/decoders/11", body)

    assert status == 400
    assert said["error"]
    if before is None:
        assert decoder_files(tmp_path) == []
    else:
        assert path.read_text() == text
        assert decoder_files(tmp_path) == ["11.yaml"]


def test_a_put_with_another_addr_names_it(store: AssetStore, backup: Backup) -> None:
    assert handle(store, backup, "PUT", "/decoders/11", {**RECORD, "addr": "12"}) == (
        400,
        {"error": "decoder '11': 'addr' is '12', not its file's name"},
    )


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"make": "other"}, "make"),
        ({"cvs": {5: 84}}, "cvs"),
        ({"cvs": {"05": 84}}, "cvs"),
        ({"cvs": {"5": 256}}, "cvs"),
        ({"set_at": "yesterday"}, "set_at"),
        ({"top_speed": 120}, "top_speed"),
        ({"measurements": [{**PASS, "fraction": 0}]}, "fraction"),
    ],
)
def test_a_put_the_contract_refuses_names_the_field(
    store: AssetStore, backup: Backup, change: dict[str, Any], field: str
) -> None:
    status, said = handle(store, backup, "PUT", "/decoders/11", {**RECORD, **change})
    assert status == 400
    assert field in said["error"]


@pytest.mark.parametrize(
    ("path", "status"),
    [("/decoders/.x", 400), ("/decoders/", 400), ("/decoders/a%2Fb", 404)],
)
def test_a_put_at_an_address_that_cannot_be_a_file_name_writes_nothing(
    store: AssetStore,
    backup: Backup,
    tmp_path: Path,
    path: str,
    status: int,
) -> None:
    assert handle(store, backup, "PUT", path, RECORD)[0] == status
    assert decoder_files(tmp_path) == []
    assert not (tmp_path / "a").exists()


def test_a_measurement_keeps_make_cvs_and_set_at(
    store: AssetStore, backup: Backup, tmp_path: Path
) -> None:
    handle(store, backup, "PUT", "/decoders/11", RECORD)
    second = {**PASS, "at": "2026-12-02T20:15:00Z", "direction": "reverse"}
    expected = {**RECORD, "measurements": [PASS, second]}
    assert handle(store, backup, "POST", "/decoders/11/measurements", second) == (
        200,
        expected,
    )
    assert yaml.safe_load((tmp_path / "decoders" / "11.yaml").read_text()) == expected


def test_a_measurement_makes_the_file_and_is_answered_the_document(
    store: AssetStore, backup: Backup, tmp_path: Path
) -> None:
    first = handle(store, backup, "POST", "/decoders/11/measurements", PASS)
    expected: dict[str, Any] = {"addr": "11", "measurements": [PASS]}
    assert first == (200, expected)
    assert yaml.safe_load((tmp_path / "decoders" / "11.yaml").read_text()) == expected
    assert handle(store, backup, "GET", "/decoders", None) == (
        200,
        {"decoders": {"11": expected}},
    )

    second = {**PASS, "at": "2026-12-02T20:15:00Z", "direction": "reverse"}
    status, body = handle(store, backup, "POST", "/decoders/11/measurements", second)
    assert (status, body) == (200, {"addr": "11", "measurements": [PASS, second]})
    assert handle(store, backup, "GET", "/decoders/11", None) == (200, body)


def at(second: int) -> str:
    return f"2026-12-02T20:{second // 60:02d}:{second % 60:02d}Z"


def test_a_bin_keeps_its_newest_50_measurements_whatever_their_direction(
    store: AssetStore, backup: Backup, tmp_path: Path
) -> None:
    """The first 50 written by hand, since posting each reads and writes
    the whole file. The bin of 0.30 to 0.35 is full, with both directions;
    the bin of 0.90 to 0.95 holds three."""
    full = [
        {**PASS, "at": at(second), "direction": ("forward", "reverse")[second % 2]}
        for second in range(50)
    ]
    other = [{**PASS, "at": at(100 + second), "fraction": 0.9} for second in range(3)]
    (tmp_path / "decoders").mkdir()
    (tmp_path / "decoders" / "11.yaml").write_text(
        yaml.safe_dump({"addr": "11", "measurements": other + full})
    )
    one = {**PASS, "at": at(200), "fraction": 0.34, "direction": "reverse"}
    assert handle(store, backup, "POST", "/decoders/11/measurements", one)[0] == 200

    kept = handle(store, backup, "GET", "/decoders/11", None)[1]["measurements"]
    assert kept == other + full[1:] + [one]


def test_a_record_with_51_measurements_in_one_bin_does_not_read(
    tmp_path: Path, backup: Backup
) -> None:
    (tmp_path / "decoders").mkdir()
    (tmp_path / "decoders" / "11.yaml").write_text(
        yaml.safe_dump(
            {
                "addr": "11",
                "measurements": [{**PASS, "at": at(second)} for second in range(51)],
            }
        )
    )
    status, body = handle(AssetStore(tmp_path), backup, "GET", "/decoders/11", None)
    assert status == 400
    assert "51" in body["error"]


@pytest.mark.parametrize(
    "body",
    [
        *({k: v for k, v in PASS.items() if k != missing} for missing in PASS),
        {**PASS, "x": 1},
        {**PASS, "fraction": 0},
        {**PASS, "fraction": 1.5},
        {**PASS, "direction": "up"},
        {**PASS, "speed": 0},
        {**PASS, "cars": 0},
        {**PASS, "cars": 2.0},
        {**PASS, "entry": "up_e.A"},
        {**PASS, "seconds": 0},
        {**PASS, "seconds": True},
        {**PASS, "length": 0},
        {**PASS, "length": 1700.0},
        {**PASS, "length": True},
        {**PASS, "at": "yesterday"},
        "fast",
    ],
)
def test_a_measurement_the_contract_refuses_writes_nothing(
    store: AssetStore, backup: Backup, tmp_path: Path, body: Any
) -> None:
    status, said = handle(store, backup, "POST", "/decoders/11/measurements", body)
    assert status == 400
    assert said["error"]
    assert decoder_files(tmp_path) == []


@pytest.mark.parametrize(
    ("path", "status"),
    [
        ("/decoders/.x/measurements", 400),
        ("/decoders//measurements", 400),
        ("/decoders/a%2Fb/measurements", 404),
    ],
)
def test_an_address_that_cannot_be_a_file_name_writes_nothing(
    store: AssetStore,
    backup: Backup,
    tmp_path: Path,
    path: str,
    status: int,
) -> None:
    assert handle(store, backup, "POST", path, PASS)[0] == status
    assert decoder_files(tmp_path) == []
    assert not (tmp_path / "a").exists()


def test_a_decoder_with_no_file_is_not_found(store: AssetStore, backup: Backup) -> None:
    assert handle(store, backup, "GET", "/decoders/12", None) == (
        404,
        {"error": "no decoder '12'"},
    )


@pytest.mark.parametrize(
    "text",
    [
        'addr: "13"\nmeasurements: []\n',
        'addr: "12"\ntop_speed: 120\nmeasurements: []\n',
    ],
)
def test_a_hand_written_decoder_that_does_not_read_is_a_bad_request(
    tmp_path: Path, backup: Backup, text: str
) -> None:
    (tmp_path / "decoders").mkdir()
    (tmp_path / "decoders" / "12.yaml").write_text(text)
    status, body = handle(AssetStore(tmp_path), backup, "GET", "/decoders/12", None)
    assert status == 400
    assert "12" in body["error"]


@pytest.mark.parametrize(
    "text",
    [
        "addr: 12\nmeasurements: []\n",
        'addr: "12"\ntop_speed: 120\nmeasurements: []\n',
        "addr: [12\n",
        UNSHIPPED,
        (
            'addr: "12"\nmake: lenz-silver-plus-mini\ncvs: {5: 84}\n'
            'set_at: "2026-12-01T19:02:11Z"\nmeasurements: []\n'
        ),
    ],
    ids=[
        "an unquoted address",
        "a top speed",
        "not YAML",
        "a make not shipped",
        "an unquoted CV number",
    ],
)
def test_a_decoder_that_does_not_read_is_left_out_of_the_list_and_logged(
    store: AssetStore,
    backup: Backup,
    tmp_path: Path,
    text: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The other decoders are answered, so `curves` still has their
    curves."""
    handle(store, backup, "POST", "/decoders/11/measurements", PASS)
    (tmp_path / "decoders" / "12.yaml").write_text(text)

    with caplog.at_level("WARNING"):
        status, body = handle(store, backup, "GET", "/decoders", None)

    assert (status, body) == (
        200,
        {"decoders": {"11": {"addr": "11", "measurements": [PASS]}}},
    )
    assert ["decoders/12.yaml" in line for line in caplog.messages] == [True]


def test_a_record_naming_a_make_not_shipped_does_not_read_until_a_put(
    store: AssetStore, backup: Backup, tmp_path: Path
) -> None:
    (tmp_path / "decoders").mkdir()
    path = tmp_path / "decoders" / "12.yaml"
    path.write_text(UNSHIPPED)

    status, body = handle(store, backup, "GET", "/decoders/12", None)
    assert status == 400
    assert "'make'" in body["error"]
    status, body = handle(store, backup, "POST", "/decoders/12/measurements", PASS)
    assert status == 400
    assert path.read_text() == UNSHIPPED

    record = {**RECORD, "addr": "12"}
    assert handle(store, backup, "PUT", "/decoders/12", record) == (200, record)


def test_a_decoders_file_has_one_line_per_measurement(
    store: AssetStore, backup: Backup, tmp_path: Path
) -> None:
    handle(store, backup, "POST", "/decoders/11/measurements", PASS)
    second = {**PASS, "at": "2026-12-02T20:15:00Z", "direction": "reverse"}
    handle(store, backup, "POST", "/decoders/11/measurements", second)
    assert (tmp_path / "decoders" / "11.yaml").read_text() == (
        "addr: '11'\n"
        "measurements:\n"
        "- {at: '2026-12-02T20:14:05Z', fraction: 0.3, direction: forward,"
        " speed: 707.7, block: up_w, entry: up_w.A, seconds: 2.402, length: 1700,"
        " cars: 4}\n"
        "- {at: '2026-12-02T20:15:00Z', fraction: 0.3, direction: reverse,"
        " speed: 707.7, block: up_w, entry: up_w.A, seconds: 2.402, length: 1700,"
        " cars: 4}\n"
    )


def test_nothing_on_decoders_arms_the_backup(tmp_path: Path) -> None:
    """A running railroad adds a measurement at every timed pass, and the
    push timer commits those."""
    saved: list[str] = []

    class Saving(Backup):
        def saved(self) -> None:
            saved.append("saved")

    backup = Saving(tmp_path, log=lambda _: None)
    store = AssetStore(tmp_path)
    handle(store, backup, "POST", "/decoders/11/measurements", PASS)
    assert handle(store, backup, "PUT", "/decoders/11", RECORD)[0] == 200
    handle(store, backup, "GET", "/decoders/11", None)
    handle(store, backup, "GET", "/decoders", None)
    assert saved == []


TIMETABLE = {
    "timetable": "evening",
    "layout": "shed",
    "start": "06:00",
    "repeat": "1d00:00",
    "trains": {"freight_1": {"at": "yard_w", "facing": "A-to-B"}},
    "entries": [
        {
            "at": "06:02",
            "train": "freight_1",
            "to": ["dn_e", "up_e"],
            "dwell": 2,
            "description": "meets the express",
        },
        {"at": "12:30", "train": "freight_1", "turn": True},
        {"at": "1d05:59", "train": "freight_1", "to": ["yard_w.B"]},
    ],
}
"""A railroad's timetable (#1345), with a time YAML 1.1 reads as a number
unquoted and an entry on day 1 (#1365)."""


def test_a_timetable_is_written_and_read_back(tmp_path: Path, backup: Backup) -> None:
    """The route is the document, and the railroad needs no drawing, as a
    clock's does not."""
    store = AssetStore(tmp_path)
    assert handle(store, backup, "PUT", "/timetables/shed/evening", TIMETABLE) == (
        200,
        {"saved": "shed/evening"},
    )
    assert handle(store, backup, "GET", "/timetables/shed/evening", None) == (
        200,
        TIMETABLE,
    )
    assert (tmp_path / "timetables" / "shed" / "evening.timetable.yaml").exists()


def test_a_timetable_is_answered_as_its_files_text_to_a_client_asking_for_yaml(
    tmp_path: Path, backup: Backup
) -> None:
    """The bytes on disk under `application/yaml` (#1381), and JSON to any
    other `Accept`."""
    store = AssetStore(tmp_path)
    handle(store, backup, "PUT", "/timetables/shed/evening", TIMETABLE)
    filed = tmp_path / "timetables" / "shed" / "evening.timetable.yaml"
    for accept in ("application/yaml", "text/html, application/yaml;q=0.9"):
        status, body = handle(
            store, backup, "GET", "/timetables/shed/evening", None, accept
        )
        assert status == 200, accept
        assert on_the_wire(body) == ("application/yaml", filed.read_bytes())
    for accept in ("", "application/json", "*/*"):
        status, body = handle(
            store, backup, "GET", "/timetables/shed/evening", None, accept
        )
        assert (status, body) == (200, TIMETABLE), accept
        assert media_type(body) == "application/json"


def test_a_timetable_refused_to_a_client_asking_for_yaml_is_refused_as_json(
    tmp_path: Path, backup: Backup
) -> None:
    """A missing file is a 404 and a hand-broken one a 400, as to any client,
    so one reading of a refusal serves both (#1381)."""
    store = AssetStore(tmp_path)
    status, body = handle(store, backup, "GET", "/timetables/shed/evening", None, YAML)
    assert status == 404
    assert "shed/evening" in body["error"]
    assert media_type(body) == "application/json"

    filed = tmp_path / "timetables" / "shed"
    filed.mkdir(parents=True)
    (filed / "evening.timetable.yaml").write_text(
        "timetable: evening\nlayout: shed\nstart: 12:30\nrepeat: 1d00:00\n"
        "trains: {}\nentries: []\n"
    )
    status, body = handle(store, backup, "GET", "/timetables/shed/evening", None, YAML)
    assert status == 400
    assert "HH:MM" in body["error"]
    assert media_type(body) == "application/json"


def test_a_timetables_text_is_served_over_http_to_the_accept_header(
    tmp_path: Path,
) -> None:
    """End to end, because the request's header is what picks the answer."""
    server = make_server(tmp_path, port=0)
    url = f"http://127.0.0.1:{server.server_port}/timetables/shed/evening"
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        saved = Request(
            url,
            data=json.dumps(TIMETABLE).encode(),
            headers={"Content-Type": "application/json"},
            method="PUT",
        )
        with urlopen(saved):
            pass
        filed = tmp_path / "timetables" / "shed" / "evening.timetable.yaml"
        with urlopen(Request(url, headers={"Accept": YAML})) as served:
            assert served.headers.get("Content-Type") == YAML
            assert served.read() == filed.read_bytes()
        with urlopen(url) as served:
            assert served.headers.get("Content-Type") == "application/json"
            assert json.load(served) == TIMETABLE
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_a_timetables_file_quotes_every_time_and_writes_text_as_itself(
    tmp_path: Path, backup: Backup
) -> None:
    """A person edits the file by hand (#1345): a time copied from any line
    reads as a time, before 10:00 or after, and a name or a description
    outside ASCII reads as it was typed."""
    store = AssetStore(tmp_path)
    doc = {
        **TIMETABLE,
        "timetable": "Abend Zürich",
        "repeat": "18:00",
        "entries": [
            {
                "at": "06:02",
                "train": "freight_1",
                "to": ["dn_e"],
                "description": "trifft den Schnellzug in Göschenen",
            },
            {"at": "12:30", "train": "freight_1", "turn": True},
        ],
    }
    path = "/timetables/shed/Abend%20Z%C3%BCrich"
    assert handle(store, backup, "PUT", path, doc)[0] == 200
    filed = tmp_path / "timetables" / "shed" / "Abend Zürich.timetable.yaml"
    lines = filed.read_text(encoding="utf-8").splitlines()
    assert "timetable: Abend Zürich" in lines
    assert 'start: "06:00"' in lines
    assert 'repeat: "18:00"' in lines
    assert '- at: "06:02"' in lines
    assert '- at: "12:30"' in lines
    assert "  description: trifft den Schnellzug in Göschenen" in lines
    assert handle(store, backup, "GET", path, None) == (200, doc)


def test_a_timetable_that_is_not_one_is_refused_and_writes_nothing(
    tmp_path: Path, backup: Backup
) -> None:
    store = AssetStore(tmp_path)
    for body in (
        None,
        ["evening"],
        {"timetable": "evening", "layout": "shed"},
        {**TIMETABLE, "start": 360},
        {**TIMETABLE, "entries": [{"at": "06:02", "train": "freight_1"}]},
    ):
        status, said = handle(store, backup, "PUT", "/timetables/shed/evening", body)
        assert status == 400, body
        assert said["error"]
    assert not (tmp_path / "timetables").exists()


def test_a_timetable_with_an_entry_outside_its_repeat_is_refused_with_the_reason(
    tmp_path: Path, backup: Backup
) -> None:
    """The reader's reason, which Load shows as it shows any (#1365)."""
    store = AssetStore(tmp_path)
    doc = {
        **TIMETABLE,
        "entries": [{"at": "05:59", "train": "freight_1", "turn": True}],
    }
    status, said = handle(store, backup, "PUT", "/timetables/shed/evening", doc)
    assert status == 400
    assert said["error"] == (
        "timetable 'evening': entry 1: 'at' is 05:59, before the start 06:00"
    )
    assert not (tmp_path / "timetables").exists()


def test_a_timetable_naming_another_railroad_or_name_is_refused(
    tmp_path: Path, backup: Backup
) -> None:
    """The path is where it is filed, so the document has to agree with it,
    and nothing is written where it does not."""
    store = AssetStore(tmp_path)
    for path in ("/timetables/yard/evening", "/timetables/shed/morning"):
        status, said = handle(store, backup, "PUT", path, TIMETABLE)
        assert status == 400, path
        assert "shed/evening" in said["error"]
    assert not (tmp_path / "timetables").exists()


def test_a_railroad_without_that_timetable_is_not_found(
    tmp_path: Path, backup: Backup
) -> None:
    store = AssetStore(tmp_path)
    handle(store, backup, "PUT", "/timetables/shed/evening", TIMETABLE)
    for path in ("/timetables/shed/morning", "/timetables/yard/evening"):
        status, said = handle(store, backup, "GET", path, None)
        assert status == 404, path
        assert path.removeprefix("/timetables/") in said["error"]


def test_a_hand_written_timetable_that_is_not_one_is_a_bad_request(
    tmp_path: Path, backup: Backup
) -> None:
    """Unquoted, `12:30` is the number 750 to the store's reader."""
    filed = tmp_path / "timetables" / "shed"
    filed.mkdir(parents=True)
    (filed / "evening.timetable.yaml").write_text(
        "timetable: evening\nlayout: shed\nstart: 12:30\nrepeat: 1d00:00\n"
        "trains: {}\nentries: []\n"
    )
    status, body = handle(
        AssetStore(tmp_path), backup, "GET", "/timetables/shed/evening", None
    )
    assert status == 400
    assert "HH:MM" in body["error"]


def test_a_timetable_filed_under_another_name_is_a_bad_request(
    tmp_path: Path, backup: Backup
) -> None:
    """A file copied by hand and not renamed inside: a write of what it reads
    as would land on the timetable it was copied from."""
    store = AssetStore(tmp_path)
    handle(store, backup, "PUT", "/timetables/shed/evening", TIMETABLE)
    filed = tmp_path / "timetables" / "shed"
    shutil.copy(filed / "evening.timetable.yaml", filed / "morning.timetable.yaml")
    status, body = handle(store, backup, "GET", "/timetables/shed/morning", None)
    assert status == 400
    assert "shed/evening" in body["error"]


def test_a_railroads_timetables_are_listed_by_name(
    tmp_path: Path, backup: Backup
) -> None:
    """Sorted, and only that railroad's. A railroad with none has an empty
    list, whether or not it has a drawing."""
    store = AssetStore(tmp_path)
    assert handle(store, backup, "GET", "/timetables/shed", None) == (
        200,
        {"timetables": []},
    )
    for railroad, name in (("shed", "morning"), ("shed", "evening"), ("yard", "night")):
        doc = {**TIMETABLE, "layout": railroad, "timetable": name}
        assert (
            handle(store, backup, "PUT", f"/timetables/{railroad}/{name}", doc)[0]
            == 200
        )
    assert handle(store, backup, "GET", "/timetables/shed", None) == (
        200,
        {"timetables": ["evening", "morning"]},
    )


def test_a_timetable_is_deleted(tmp_path: Path, backup: Backup) -> None:
    """That one, and no other of the railroad's."""
    store = AssetStore(tmp_path)
    for name in ("evening", "morning"):
        handle(
            store,
            backup,
            "PUT",
            f"/timetables/shed/{name}",
            {**TIMETABLE, "timetable": name},
        )
    assert handle(store, backup, "DELETE", "/timetables/shed/evening", None) == (
        200,
        {"deleted": "shed/evening"},
    )
    assert handle(store, backup, "GET", "/timetables/shed/evening", None)[0] == 404
    assert handle(store, backup, "GET", "/timetables/shed", None) == (
        200,
        {"timetables": ["morning"]},
    )


def test_deleting_a_timetable_that_is_not_there_is_not_found(
    tmp_path: Path, backup: Backup
) -> None:
    status, body = handle(
        AssetStore(tmp_path), backup, "DELETE", "/timetables/shed/evening", None
    )
    assert status == 404
    assert "shed/evening" in body["error"]


def test_a_timetable_path_reaches_no_file_outside_its_railroad(
    tmp_path: Path, backup: Backup
) -> None:
    """`..` as the railroad would name the directory above, so a railroad or
    a name that is no path segment is refused before a file is looked for."""
    store = AssetStore(tmp_path)
    outside = tmp_path / "evening.timetable.yaml"
    outside.write_text("timetable: evening\n")
    assert handle(store, backup, "DELETE", "/timetables/../evening", None)[0] == 400
    assert handle(store, backup, "GET", "/timetables/../evening", None)[0] == 400
    assert handle(store, backup, "GET", "/timetables/..", None)[0] == 400
    assert handle(store, backup, "GET", "/timetables/shed/", None)[0] == 400
    assert outside.exists()


def test_a_path_below_a_timetable_is_no_route(tmp_path: Path, backup: Backup) -> None:
    store = AssetStore(tmp_path)
    handle(store, backup, "PUT", "/timetables/shed/evening", TIMETABLE)
    for method in ("GET", "PUT", "DELETE"):
        status, _ = handle(
            store, backup, method, "/timetables/shed/evening/entries", TIMETABLE
        )
        assert status == 404, method
    assert handle(store, backup, "PUT", "/timetables/shed", TIMETABLE)[0] == 404
    assert handle(store, backup, "DELETE", "/timetables/shed", None)[0] == 404


def test_a_timetable_written_or_deleted_arms_the_backup_as_a_save_does(
    tmp_path: Path,
) -> None:
    saved: list[bool] = []

    class Saving(Backup):
        def saved(self) -> None:
            saved.append(True)

    store = AssetStore(tmp_path)
    backup = Saving(tmp_path, log=lambda _: None)
    handle(store, backup, "PUT", "/timetables/shed/evening", TIMETABLE)
    assert saved == [True]
    handle(store, backup, "DELETE", "/timetables/shed/evening", None)
    assert saved == [True, True]
    handle(store, backup, "DELETE", "/timetables/shed/evening", None)
    handle(store, backup, "PUT", "/timetables/shed/morning", TIMETABLE)
    assert saved == [True, True]


def test_a_railroad_is_copied_with_its_roster_and_script(
    store: AssetStore, tmp_path: Path, backup: Backup
) -> None:
    """Every document the railroad has, each naming itself by the new name,
    and the drawing keeping the prose it was written with (ADR-0072)."""
    store.put_script(SCRIPT, "reversing-loops-v0")
    store.put_clock(CLOCK, "reversing-loops-v0")
    store.put_settings(SETTINGS, "reversing-loops-v0")
    assert handle(
        store, backup, "POST", "/railroads/reversing-loops-v0/copy", {"to": "b"}
    ) == (200, {"copied": "b"})

    assert "b" in handle(store, backup, "GET", "/drawings", None)[1]["drawings"]
    source = store.drawing("reversing-loops-v0")
    drawing = handle(store, backup, "GET", "/drawings/b", None)[1]
    assert drawing["drawing"] == "b"
    assert drawing["symbols"] == source["symbols"]
    assert drawing["wires"] == source["wires"]
    text = (tmp_path / "layouts" / "b.drawing.yaml").read_text()
    assert "# The WX310, west of the station" in text

    held = store.roster_document("reversing-loops-v0")
    roster = handle(store, backup, "GET", "/rosters/b", None)[1]
    assert roster["roster"] == "b"
    assert roster["cars"] == held["cars"]
    assert roster["trains"] == held["trains"]
    assert handle(store, backup, "GET", "/scripts/b", None) == (
        200,
        {"script": "b", "text": SCRIPT},
    )
    assert handle(store, backup, "GET", "/clocks/b", None) == (200, CLOCK)
    assert handle(store, backup, "GET", "/settings/b", None) == (200, SETTINGS)


def test_a_railroad_with_only_a_drawing_copies_only_the_drawing(
    tmp_path: Path, backup: Backup
) -> None:
    store = AssetStore(tmp_path)
    (tmp_path / "layouts").mkdir()
    shutil.copy(
        ASSETS / "layouts" / "facing-pair.drawing.yaml",
        tmp_path / "layouts" / "facing-pair.drawing.yaml",
    )
    status, _ = handle(
        store, backup, "POST", "/railroads/facing-pair/copy", {"to": "b"}
    )
    assert status == 200
    assert store.drawing("b")["drawing"] == "b"
    assert not (tmp_path / "layouts" / "b.roster.yaml").exists()
    assert not (tmp_path / "layouts" / "b.script.py").exists()
    assert not (tmp_path / "layouts" / "b.clock.yaml").exists()
    assert not (tmp_path / "layouts" / "b.settings.yaml").exists()


@pytest.mark.parametrize(
    "taken",
    [
        "facing-pair.drawing.yaml",
        "facing-pair.roster.yaml",
        "facing-pair.script.py",
        "facing-pair.clock.yaml",
        "facing-pair.settings.yaml",
    ],
)
def test_a_copy_onto_a_name_taken_by_any_document_is_a_conflict(
    store: AssetStore, tmp_path: Path, backup: Backup, taken: str
) -> None:
    """A roster or a script alone is a railroad already, and a copy laid over
    it would mix two: refused, and nothing under the name changes."""
    layouts = tmp_path / "layouts"
    for name in ("facing-pair.drawing.yaml", "facing-pair.roster.yaml"):
        if name != taken:
            (layouts / name).unlink()
    if taken.endswith(".py"):
        store.put_script(SCRIPT, "facing-pair")
    if taken.endswith(".clock.yaml"):
        store.put_clock(CLOCK, "facing-pair")
    if taken.endswith(".settings.yaml"):
        store.put_settings(SETTINGS, "facing-pair")
    before = {path.name: path.read_bytes() for path in layouts.glob("facing-pair.*")}

    status, body = handle(
        store,
        backup,
        "POST",
        "/railroads/reversing-loops-v0/copy",
        {"to": "facing-pair"},
    )
    assert (status, body) == (409, {"error": "'facing-pair' is already a railroad"})
    assert {path.name: path.read_bytes() for path in layouts.glob("facing-pair.*")} == (
        before
    )


def test_a_copy_of_a_railroad_with_no_drawing_is_not_found(
    store: AssetStore, backup: Backup
) -> None:
    assert handle(store, backup, "POST", "/railroads/atlantis/copy", {"to": "b"}) == (
        404,
        {"error": "no drawing 'atlantis'"},
    )


def test_a_copy_names_its_railroad_and_nothing_else_will_do(
    store: AssetStore, tmp_path: Path, backup: Backup
) -> None:
    """Every way the name can be wrong, and none of them writes a file."""
    before = sorted(path.name for path in (tmp_path / "layouts").iterdir())
    for body in (None, ["b"], {}, {"to": ""}, {"to": "a/b"}, {"to": 3}):
        status, said = handle(
            store, backup, "POST", "/railroads/facing-pair/copy", body
        )
        assert status == 400, body
        assert "to" in said["error"]
    assert sorted(path.name for path in (tmp_path / "layouts").iterdir()) == before


def test_a_copy_whose_source_does_not_validate_writes_nothing(
    store: AssetStore, tmp_path: Path, backup: Backup
) -> None:
    """Every source document is read before any is written, so a roster that
    will not load leaves no drawing behind under the new name."""
    (tmp_path / "layouts" / "facing-pair.roster.yaml").write_text("roster: [\n")
    status, _ = handle(
        store, backup, "POST", "/railroads/facing-pair/copy", {"to": "b"}
    )
    assert status == 400
    assert not list((tmp_path / "layouts").glob("b.*"))


def test_a_copy_arms_the_backup_as_a_save_does(
    store: AssetStore, tmp_path: Path
) -> None:
    saved: list[bool] = []

    class Saving(Backup):
        def saved(self) -> None:
            saved.append(True)

    backup = Saving(tmp_path, log=lambda _: None)
    handle(store, backup, "POST", "/railroads/facing-pair/copy", {"to": "b"})
    assert saved == [True]


def test_a_name_with_a_slash_in_it_is_no_copy_route(
    store: AssetStore, backup: Backup
) -> None:
    assert (
        handle(store, backup, "POST", "/railroads/facing/pair/copy", {"to": "b"})[0]
        == 404
    )


def _railroad_files(root: Path, name: str) -> list[Path]:
    """Everything a railroad named `name` keeps: its five documents and its
    scenarios' directory."""
    layouts = root / "layouts"
    return [
        layouts / f"{name}.drawing.yaml",
        layouts / f"{name}.roster.yaml",
        layouts / f"{name}.script.py",
        layouts / f"{name}.clock.yaml",
        layouts / f"{name}.settings.yaml",
        root / "scenarios" / name,
    ]


def test_a_railroad_is_deleted_with_every_document_and_scenario(
    store: AssetStore, tmp_path: Path, backup: Backup
) -> None:
    """Its drawing, roster, script, clock, settings and scenarios, and
    nothing of any other railroad's (#1073, #1126)."""
    store.put_script(SCRIPT, "reversing-loops-v0")
    store.put_clock(CLOCK, "reversing-loops-v0")
    store.put_settings(SETTINGS, "reversing-loops-v0")
    scenarios = tmp_path / "scenarios" / "reversing-loops-v0"
    scenarios.mkdir(parents=True)
    (scenarios / "rush.scenario.yaml").write_text("scenario: rush\n")
    others = {
        path: path.read_bytes()
        for path in (tmp_path / "layouts").iterdir()
        if not path.name.startswith("reversing-loops-v0.")
    }
    assert others

    assert handle(store, backup, "DELETE", "/railroads/reversing-loops-v0", None) == (
        200,
        {"deleted": "reversing-loops-v0"},
    )
    for path in _railroad_files(tmp_path, "reversing-loops-v0"):
        assert not path.exists(), path
    assert {path: path.read_bytes() for path in others} == others
    assert "reversing-loops-v0" not in store.list()


def test_a_railroad_with_only_a_drawing_is_deleted(
    tmp_path: Path, backup: Backup
) -> None:
    store = AssetStore(tmp_path)
    (tmp_path / "layouts").mkdir()
    shutil.copy(
        ASSETS / "layouts" / "facing-pair.drawing.yaml",
        tmp_path / "layouts" / "facing-pair.drawing.yaml",
    )
    assert handle(store, backup, "DELETE", "/railroads/facing-pair", None) == (
        200,
        {"deleted": "facing-pair"},
    )
    assert not list((tmp_path / "layouts").iterdir())


def test_the_loaded_railroad_is_not_deleted(
    store: AssetStore, tmp_path: Path, backup: Backup
) -> None:
    store.put_loaded("reversing-loops-v0")
    store.put_script(SCRIPT, "reversing-loops-v0")
    before = {
        path.name: path.read_bytes()
        for path in (tmp_path / "layouts").glob("reversing-loops-v0.*")
    }
    assert handle(store, backup, "DELETE", "/railroads/reversing-loops-v0", None) == (
        409,
        {"error": "'reversing-loops-v0' is loaded; load another railroad first"},
    )
    assert {
        path.name: path.read_bytes()
        for path in (tmp_path / "layouts").glob("reversing-loops-v0.*")
    } == before


def test_deleting_a_railroad_with_no_drawing_is_not_found(
    store: AssetStore, tmp_path: Path, backup: Backup
) -> None:
    """A roster alone is no railroad to delete, and it stays."""
    roster = tmp_path / "layouts" / "atlantis.roster.yaml"
    roster.write_text("roster: atlantis\n")
    assert handle(store, backup, "DELETE", "/railroads/atlantis", None) == (
        404,
        {"error": "no railroad 'atlantis'"},
    )
    assert roster.exists()


def test_a_name_with_a_slash_in_it_is_no_delete_route(
    store: AssetStore, backup: Backup
) -> None:
    assert handle(store, backup, "DELETE", "/railroads/facing/pair", None)[0] == 404
    assert handle(store, backup, "DELETE", "/railroads/facing-pair/copy", None)[0] == (
        404
    )


def _timetabled(store: AssetStore, railroad: str, *names: str) -> None:
    """Give `railroad` one timetable under each of `names`."""
    for name in names:
        store.put_timetable(
            {**TIMETABLE, "layout": railroad, "timetable": name}, railroad, name
        )


def test_a_file_whose_name_no_route_takes_is_no_timetable(
    store: AssetStore, tmp_path: Path, backup: Backup
) -> None:
    """A file manager leaves `._evening.timetable.yaml` beside the timetable
    on some shares. No route reads or deletes a name with a leading `.`, so
    it is not listed and a copy of the railroad passes it over."""
    _timetabled(store, "facing-pair", "evening")
    filed = tmp_path / "timetables" / "facing-pair"
    (filed / "._evening.timetable.yaml").write_bytes(b"\x00\x05\x16\x07")
    (filed / ".timetable.yaml").write_text("")

    assert handle(store, backup, "GET", "/timetables/facing-pair", None) == (
        200,
        {"timetables": ["evening"]},
    )
    assert handle(
        store, backup, "POST", "/railroads/facing-pair/copy", {"to": "b"}
    ) == (200, {"copied": "b"})
    assert handle(store, backup, "GET", "/timetables/b", None) == (
        200,
        {"timetables": ["evening"]},
    )
    assert [path.name for path in (tmp_path / "timetables" / "b").iterdir()] == [
        "evening.timetable.yaml"
    ]


def test_a_copied_railroad_has_its_sources_timetables(
    store: AssetStore, tmp_path: Path, backup: Backup
) -> None:
    """Each under its own name with `layout` naming the copy, and the
    source's as they were (#1345)."""
    _timetabled(store, "facing-pair", "evening", "morning")
    filed = tmp_path / "timetables" / "facing-pair"
    before = {path.name: path.read_bytes() for path in filed.iterdir()}

    assert handle(
        store, backup, "POST", "/railroads/facing-pair/copy", {"to": "b"}
    ) == (200, {"copied": "b"})

    assert handle(store, backup, "GET", "/timetables/b", None) == (
        200,
        {"timetables": ["evening", "morning"]},
    )
    for name in ("evening", "morning"):
        assert handle(store, backup, "GET", f"/timetables/b/{name}", None) == (
            200,
            {**TIMETABLE, "layout": "b", "timetable": name},
        )
    assert {path.name: path.read_bytes() for path in filed.iterdir()} == before


def test_a_copy_onto_a_name_that_has_a_timetable_is_a_conflict(
    store: AssetStore, tmp_path: Path, backup: Backup
) -> None:
    """A timetable alone is a railroad's already, as a clock alone is."""
    _timetabled(store, "b", "night")
    _timetabled(store, "facing-pair", "evening")
    status, body = handle(
        store, backup, "POST", "/railroads/facing-pair/copy", {"to": "b"}
    )
    assert (status, body) == (409, {"error": "'b' is already a railroad"})
    assert not list((tmp_path / "layouts").glob("b.*"))
    assert store.timetables("b") == ["night"]


def test_a_copy_whose_sources_timetable_does_not_read_writes_nothing(
    store: AssetStore, tmp_path: Path, backup: Backup
) -> None:
    _timetabled(store, "facing-pair", "evening")
    filed = tmp_path / "timetables" / "facing-pair"
    (filed / "morning.timetable.yaml").write_text("timetable: morning\n")
    status, _ = handle(
        store, backup, "POST", "/railroads/facing-pair/copy", {"to": "b"}
    )
    assert status == 400
    assert not list((tmp_path / "layouts").glob("b.*"))
    assert not (tmp_path / "timetables" / "b").exists()


def test_a_deleted_railroad_takes_its_timetables_and_no_others(
    store: AssetStore, tmp_path: Path, backup: Backup
) -> None:
    _timetabled(store, "facing-pair", "evening", "morning")
    _timetabled(store, "reversing-loops-v0", "evening")
    assert handle(store, backup, "DELETE", "/railroads/facing-pair", None)[0] == 200
    assert not (tmp_path / "timetables" / "facing-pair").exists()
    assert handle(store, backup, "GET", "/timetables/facing-pair", None) == (
        200,
        {"timetables": []},
    )
    assert handle(
        store, backup, "GET", "/timetables/reversing-loops-v0/evening", None
    ) == (
        200,
        {**TIMETABLE, "layout": "reversing-loops-v0", "timetable": "evening"},
    )


def test_a_deleted_railroad_leaves_the_catalogue_as_it_was(
    store: AssetStore, backup: Backup
) -> None:
    """The models its roster named are the installation's, not the
    railroad's, whether or not another roster uses them."""
    used = {
        car["model"]
        for car in store.roster_document("reversing-loops-v0")["cars"].values()
    }
    assert used
    handle(store, backup, "DELETE", "/railroads/reversing-loops-v0", None)
    models = handle(store, backup, "GET", "/catalogue", None)[1]["models"]
    assert used <= set(models)


def test_a_delete_arms_the_backup_as_a_save_does(
    store: AssetStore, tmp_path: Path
) -> None:
    saved: list[bool] = []

    class Saving(Backup):
        def saved(self) -> None:
            saved.append(True)

    backup = Saving(tmp_path, log=lambda _: None)
    handle(store, backup, "DELETE", "/railroads/facing-pair", None)
    assert saved == [True]


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.mark.skipif(shutil.which("git") is None, reason="the backup drives git")
def test_a_railroad_is_backed_up_before_it_is_deleted(
    store: AssetStore, tmp_path: Path
) -> None:
    """An edit nobody backed up yet is in a commit before the files go, so
    the railroad's last state can be restored (#1073)."""
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "suite@example.invalid")
    _git(tmp_path, "config", "user.name", "The Suite")
    _git(tmp_path, "config", "commit.gpgsign", "false")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "before")
    store.put_script(SCRIPT, "reversing-loops-v0")
    backup = Backup(tmp_path, log=lambda _: None)

    assert handle(store, backup, "DELETE", "/railroads/reversing-loops-v0", None) == (
        200,
        {"deleted": "reversing-loops-v0"},
    )
    assert not (tmp_path / "layouts" / "reversing-loops-v0.script.py").exists()
    assert _git(tmp_path, "show", "HEAD:layouts/reversing-loops-v0.script.py") == (
        SCRIPT
    )
    assert _git(tmp_path, "log", "--format=%s").splitlines()[1] == "before"
    # The removal itself is the next backup's, not this one's.
    assert " D layouts/reversing-loops-v0.drawing.yaml" in _git(
        tmp_path, "status", "--porcelain"
    )


def test_a_backup_that_fails_deletes_nothing(store: AssetStore, tmp_path: Path) -> None:
    """Where git cannot commit, the railroad's last state would be lost with
    it: refused with git's own words."""

    class Failing(Backup):
        def repository(self) -> bool:
            return True

        def back_up(self) -> Said:
            return Said(False, "fatal: index.lock exists")

    backup = Failing(tmp_path, log=lambda _: None)
    assert handle(store, backup, "DELETE", "/railroads/reversing-loops-v0", None) == (
        409,
        {"error": "fatal: index.lock exists"},
    )
    assert (tmp_path / "layouts" / "reversing-loops-v0.drawing.yaml").exists()
    assert (tmp_path / "layouts" / "reversing-loops-v0.roster.yaml").exists()


def test_nothing_to_back_up_is_no_reason_not_to_delete(
    store: AssetStore, tmp_path: Path
) -> None:
    backed_up: list[bool] = []

    class Clean(Backup):
        def repository(self) -> bool:
            return True

        def back_up(self) -> Said:
            backed_up.append(True)
            return Said(True, "nothing has moved since the last backup")

    backup = Clean(tmp_path, log=lambda _: None)
    assert handle(store, backup, "DELETE", "/railroads/facing-pair", None)[0] == 200
    assert backed_up == [True]
    assert not (tmp_path / "layouts" / "facing-pair.drawing.yaml").exists()


def test_a_store_with_no_record_has_no_railroad_loaded(
    tmp_path: Path, backup: Backup
) -> None:
    """A fresh box, or one that has never loaded a railroad: an answer and
    not a 404, because there is nothing wrong with a store that records
    nothing loaded (ADR-0072 decision 5)."""
    assert handle(AssetStore(tmp_path), backup, "GET", "/loaded", None) == (
        200,
        {"railroad": ""},
    )


def test_the_loaded_railroad_is_written_and_read_back(
    tmp_path: Path, backup: Backup
) -> None:
    """Not checked against the drawings, as a script is not: the store keeps
    the record, and the binding that writes it knows what it loaded."""
    store = AssetStore(tmp_path)
    assert handle(store, backup, "PUT", "/loaded", {"railroad": "shed"}) == (
        200,
        {"loaded": "shed"},
    )
    assert handle(store, backup, "GET", "/loaded", None) == (
        200,
        {"railroad": "shed"},
    )
    assert (tmp_path / "loaded.yaml").read_text() == "railroad: shed\n"


def test_a_loaded_record_names_a_railroad_and_nothing_else_will_do(
    tmp_path: Path, backup: Backup
) -> None:
    """Every way the body can be wrong, and none of them writes the record."""
    store = AssetStore(tmp_path)
    for body in (None, ["shed"], {}, {"railroad": ""}, {"railroad": 3}):
        status, said = handle(store, backup, "PUT", "/loaded", body)
        assert status == 400, body
        assert "railroad" in said["error"]
    assert not (tmp_path / "loaded.yaml").exists()


def test_a_loaded_railroad_arms_the_backup_as_a_save_does(tmp_path: Path) -> None:
    """A load moves the store as a save does, so it is backed up with the
    rest of it."""
    saved: list[bool] = []

    class Saving(Backup):
        def saved(self) -> None:
            saved.append(True)

    backup = Saving(tmp_path, log=lambda _: None)
    handle(AssetStore(tmp_path), backup, "PUT", "/loaded", {"railroad": "shed"})
    assert saved == [True]


def test_the_layout_a_drawing_derives_to_is_served(
    store: AssetStore, backup: Backup
) -> None:
    """What an app in its own process is handed instead of the store it
    cannot import: the layout, as `Layout.from_document` reads it, and equal
    to the one `tc49 layout show` prints (ADR-0059 decision 5)."""
    status, body = handle(store, backup, "GET", "/layouts/crossover-yard", None)
    assert status == 200
    assert Layout.from_document(body) == store.get("crossover-yard")


def test_a_layout_of_a_railroad_with_no_drawing_is_not_found(
    store: AssetStore, backup: Backup
) -> None:
    status, body = handle(store, backup, "GET", "/layouts/atlantis", None)
    assert status == 404
    assert "atlantis" in body["error"]


def test_a_drawing_that_does_not_derive_is_unprocessable(
    store: AssetStore, backup: Backup
) -> None:
    """A drawing saved mid-edit is an ordinary state of the store and not a
    bad request: it is there, it is a drawing, and it describes no layout
    yet. An app reads the reason and waits for somebody to finish it, where
    the editor reads the same fault out of `review` and draws it."""
    doc = store.drawing("crossover-yard")
    doc["wires"] = doc["wires"][:-1]
    store.put(doc)
    status, body = handle(store, backup, "GET", "/layouts/crossover-yard", None)
    assert status == 422
    assert body["error"]


def test_a_layout_is_read_only(store: AssetStore, backup: Backup) -> None:
    """Derived and never stored (ADR-0015), so there is nothing to write: the
    drawing is what an editor puts."""
    doc = store.drawing("crossover-yard")
    assert handle(store, backup, "PUT", "/layouts/crossover-yard", doc)[0] == 404


def test_a_review_returns_the_layout_and_why_it_is_that(
    store: AssetStore, backup: Backup
) -> None:
    status, body = handle(
        store, backup, "POST", "/review", store.drawing("crossover-yard")
    )
    assert status == 200
    assert body["red_pins"] == [] and body["refused"] is None
    excluded = body["explain"]["connections"]["crossover"]["exclusive"]
    assert {"transits": ["dn_to_up", "up_to_dn"], "shared": ["diamond"]} in excluded
    assert sorted(body["layout"]["connections"]) == [
        "crossover",
        "east_ladder",
        "west_ladder",
    ]


def test_a_review_names_the_wires_the_editor_has_to_name(
    store: AssetStore, backup: Backup
) -> None:
    """A bare wire between two blocks is a connection and needs a name the
    editor mints. Which wires those are is a walk of the drawing, so it comes
    from here rather than a second walk in TypeScript."""
    status, body = handle(
        store, backup, "POST", "/review", store.drawing("facing-pair")
    )
    assert status == 200
    assert body["joints"] == [
        {
            "ends": ["east.A", "west.B"],
            "wires": [["east.A", "west.B"]],
            "name": "gap",
            "names": ["gap"],
        }
    ]


def test_a_review_of_work_in_progress_reports_rather_than_fails(
    store: AssetStore, backup: Backup
) -> None:
    """A drawing with a dangling pin is the normal state mid-edit, so it is
    reviewed with a 200 and a refusal inside, not an error."""
    doc = store.drawing("crossover-yard")
    doc["wires"] = doc["wires"][:-1]
    status, body = handle(store, backup, "POST", "/review", doc)
    assert status == 200
    assert body["red_pins"] and body["refused"] is not None
    assert body["layout"] is None


def test_a_document_that_will_not_load_is_a_bad_request(
    store: AssetStore, backup: Backup
) -> None:
    """A schema error is the client's, and it is reported as one."""
    status, body = handle(
        store, backup, "POST", "/review", {"drawing": "d", "symbols": 3}
    )
    assert status == 400
    assert "symbols" in body["error"]


def test_a_drawing_that_will_not_load_is_reported_rather_than_thrown(
    store: AssetStore, tmp_path: Path, backup: Backup
) -> None:
    """A file can be broken by hand between two editor sessions. Serving it
    must answer, not drop the connection and leave the editor guessing."""
    (tmp_path / "layouts" / "broken.drawing.yaml").write_text(
        "drawing: broken\nsymbols: 3\n"
    )
    status, body = handle(store, backup, "GET", "/drawings/broken", None)
    assert status == 400
    assert "symbols" in body["error"]


def test_a_query_string_does_not_make_a_new_route(
    store: AssetStore, backup: Backup
) -> None:
    """A cache-buster from `fetch` is not a different resource."""
    assert handle(store, backup, "GET", "/drawings?t=1", None)[0] == 200
    assert handle(store, backup, "GET", "/drawings/facing-pair?t=1", None)[0] == 200


def test_an_unknown_route_is_not_found(store: AssetStore, backup: Backup) -> None:
    for method, path in (
        ("GET", "/nowhere"),
        ("DELETE", "/drawings/reversing-loops-v0"),
        # No DELETE on this face for any document, and nothing below a roster
        # but the run views' derived answer, which is read and never written.
        ("DELETE", "/rosters/reversing-loops-v0"),
        ("PUT", "/rosters/reversing-loops-v0/trains"),
        ("GET", "/rosters/reversing-loops-v0/cars"),
    ):
        status, _ = handle(store, backup, method, path, None)
        assert status == 404


def test_review_is_the_only_route_that_takes_a_document(
    store: AssetStore, backup: Backup
) -> None:
    """Everything else is addressed by name, so a body on them is a mistake
    worth catching rather than ignoring."""
    doc: dict[str, Any] = store.drawing("facing-pair")
    assert handle(store, backup, "PUT", "/drawings/facing-pair", None)[0] == 400
    assert handle(store, backup, "PUT", "/catalogue/conrad-e10", None)[0] == 400
    assert handle(store, backup, "PUT", "/rosters/facing-pair", None)[0] == 400
    assert handle(store, backup, "POST", "/review", None)[0] == 400
    assert handle(store, backup, "POST", "/review", doc)[0] == 200


def test_the_routes_are_reachable_over_http(tmp_path: Path) -> None:
    """Once, end to end, so the JSON and the status codes are known to survive
    a socket — the rest of this file tests the contract, not the plumbing."""
    (tmp_path / "layouts").mkdir()
    shutil.copy(
        ASSETS / "layouts" / "facing-pair.drawing.yaml",
        tmp_path / "layouts" / "facing-pair.drawing.yaml",
    )
    server = make_server(tmp_path, port=0)
    url = f"http://127.0.0.1:{server.server_port}"
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urlopen(f"{url}/drawings") as listed:
            assert json.load(listed) == {"drawings": ["facing-pair"]}

        with urlopen(f"{url}/drawings/facing-pair") as served:
            doc = json.load(served)
        assert doc["drawing"] == "facing-pair"

        reviewed = Request(
            f"{url}/review",
            data=json.dumps(doc).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(reviewed) as answer:
            assert json.load(answer)["refused"] is None

        with pytest.raises(HTTPError) as missing:
            urlopen(f"{url}/drawings/atlantis")
        assert missing.value.code == 404

        # DELETE is a verb this face reads, and answers as the route says.
        with pytest.raises(HTTPError) as unmodelled:
            urlopen(Request(f"{url}/catalogue/atlantis", method="DELETE"))
        assert unmodelled.value.code == 404
        assert json.load(unmodelled.value) == {"error": "no model 'atlantis'"}

        # A body the handler cannot measure is answered, not dropped.
        unmeasured = Request(
            f"{url}/review",
            data=b"{}",
            headers={"Content-Length": "banana"},
            method="POST",
        )
        with pytest.raises(HTTPError) as refused:
            urlopen(unmeasured)
        assert refused.value.code == 400
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def served(tmp_path: Path) -> tuple[Any, str, Thread]:
    """A server on a port, listening, with the caller owning the shutdown."""
    (tmp_path / "layouts").mkdir()
    shutil.copy(
        ASSETS / "layouts" / "facing-pair.drawing.yaml",
        tmp_path / "layouts" / "facing-pair.drawing.yaml",
    )
    server = make_server(tmp_path, port=0)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_port}", thread


def test_a_page_on_another_origin_is_refused_every_route(tmp_path: Path) -> None:
    """A page somebody's browser visits while the store is running must not be
    able to drive the railroad it is on the network with (#329, ADR-0055).

    `Origin` is written by the browser and a page cannot forge it, so a
    request carrying one that is not this server's own `Host` is answered 403
    and nothing runs — the read that would list the backups and the write that
    would roll the store back alike. No `Access-Control-*` header is sent
    either way, which is the other half: even the reply to the refusal is one
    the page cannot read."""
    server, url, thread = served(tmp_path)
    try:
        for method, route, body in (
            ("GET", "/drawings", None),
            ("GET", "/backup", None),
            ("POST", "/backup/restore", b'{"commit": "abc123"}'),
        ):
            foreign = Request(
                f"{url}{route}",
                data=body,
                headers={"Origin": "http://evil.example"},
                method=method,
            )
            with pytest.raises(HTTPError) as refused:
                urlopen(foreign)
            assert refused.value.code == 403
            assert refused.value.headers.get("Access-Control-Allow-Origin") is None

        # And the preflight that would ask permission for the JSON body.
        with pytest.raises(HTTPError) as preflight:
            urlopen(Request(f"{url}/review", method="OPTIONS"))
        assert preflight.value.code == 403
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_the_app_reaches_every_route_on_its_own_origin(tmp_path: Path) -> None:
    """Which is how the app reaches them on a layout server: the proxy that
    serves the page routes them and passes the host header through, so the
    browser's `Origin` and the `Host` that arrives here are one host. Named
    rather than loopback, so this is the host comparison and not the loopback
    clause below."""
    server, url, thread = served(tmp_path)
    try:
        same = Request(
            f"{url}/drawings",
            headers={
                "Origin": "https://control.example.org",
                "Host": "control.example.org",
            },
            method="GET",
        )
        with urlopen(same) as listed:
            assert json.load(listed) == {"drawings": ["facing-pair"]}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_a_client_with_no_origin_at_all_goes_through(tmp_path: Path) -> None:
    """A native client, a `curl`, a same-origin `GET`: no page wrote the
    header because no page is involved. The LAN stays the trust boundary and
    this narrows nothing about it (ADR-0042)."""
    server, url, thread = served(tmp_path)
    try:
        with urlopen(f"{url}/drawings") as listed:
            assert json.load(listed) == {"drawings": ["facing-pair"]}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_a_store_that_is_not_there_yet_comes_up_and_answers(tmp_path: Path) -> None:
    """A fresh installation has drawn no railroad and nothing seeds one, so
    the server is rooted at a directory that does not exist yet and serves an
    empty list rather than refusing to come up (#320). The first `PUT` is what
    makes the directory."""
    root = tmp_path / "never-made"
    server = make_server(root, port=0)
    url = f"http://127.0.0.1:{server.server_port}"
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urlopen(f"{url}/drawings") as listed:
            assert json.load(listed) == {"drawings": []}

        with pytest.raises(HTTPError) as missing:
            urlopen(f"{url}/drawings/reversing-loops")
        assert missing.value.code == 404

        doc = AssetStore(ASSETS).drawing("facing-pair")
        saved = Request(
            f"{url}/drawings/facing-pair",
            data=json.dumps(doc).encode(),
            headers={"Content-Type": "application/json"},
            method="PUT",
        )
        with urlopen(saved) as stored:
            assert stored.status == 200
        with urlopen(f"{url}/drawings") as listed:
            assert json.load(listed) == {"drawings": ["facing-pair"]}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


# --- backup ------------------------------------------------------------------
#
# The routes, not the driving: what git makes of a commit is `test_backup.py`'s,
# and what is here is the mapping onto requests — which is why these run against
# a fake driver rather than a repository.


class FakeGit:
    """A git that says the store is a repository with one document waiting,
    and remembers what it was asked to do about it."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []
        self.porcelain = " M layouts/reversing-loops.drawing.yaml\n"
        self.pushes = Said(True, "")

    def __call__(self, root: Path, *given: str, timeout: float | None = None) -> Said:
        rest = list(given)
        while len(rest) >= 2 and rest[0] == "-c":
            del rest[:2]  # the store's settings, `test_backup.py`'s to check
        args = tuple(rest)
        self.calls.append(args)
        if args[0] == "rev-parse":
            return Said(True, str(root))
        if args[0] == "ls-remote":
            return Said(True, "a1b2c3d\trefs/heads/main")
        if args[0] == "status":
            # Stripped as `git` strips it, so a first line whose status is
            # ` M` reaches the parser as it really does (#389).
            return Said(True, self.porcelain.strip())
        if args[0] == "remote":
            return Said(True, "origin")
        if args[0] == "commit":
            self.porcelain = ""
            return Said(True, "[main 0000000] " + args[2])
        if args[0] == "push":
            return self.pushes
        if args[0] == "log":
            return Said(True, "a1b2c3d\tbackup: reversing-loops\t2026-09-02 19:04")
        return Said(True, "")


@pytest.fixture
def driving() -> FakeGit:
    return FakeGit()


@pytest.fixture
def clock() -> list[float]:
    """The seconds the backup reads, moved by the test: the idle window is
    waited out by assignment rather than by sleeping."""
    return [0.0]


@pytest.fixture
def driven(tmp_path: Path, driving: FakeGit, clock: list[float]) -> Backup:
    return Backup(
        tmp_path, run=driving, log=lambda _: None, now=lambda: clock[0], idle_s=20.0
    )


def test_the_backup_route_says_what_the_store_can_do(
    store: AssetStore, driven: Backup
) -> None:
    """Everything the UI draws from: where the store is, whether it can be
    backed up at all, whether it is being, what is waiting and what there is
    to come back to."""
    status, body = handle(store, driven, "GET", "/backup", None)
    assert status == 200
    assert body["repository"] is True
    assert body["automatic"] is False
    assert body["needs"] == []
    assert body["outstanding"] == ["reversing-loops"]
    assert body["backups"][0]["said"] == "backup: reversing-loops"


def test_the_switch_is_turned_over_the_route(store: AssetStore, driven: Backup) -> None:
    """Automated backup is off until somebody turns it on, and the answer is
    the standing it left behind rather than an acknowledgement."""
    status, body = handle(store, driven, "PUT", "/backup", {"automatic": True})
    assert status == 200
    assert body["automatic"] is True
    assert (
        handle(store, driven, "PUT", "/backup", {"automatic": False})[1]["automatic"]
        is False
    )


def test_the_switch_takes_a_word_it_understands(
    store: AssetStore, driven: Backup
) -> None:
    """The one bad request among these: a body that says nothing about the
    switch is the caller's mistake, where everything git refuses is not."""
    assert handle(store, driven, "PUT", "/backup", {"automatic": "yes"})[0] == 400
    assert handle(store, driven, "PUT", "/backup", None)[0] == 400


def test_backing_up_answers_what_git_said(store: AssetStore, driven: Backup) -> None:
    """The button. It commits what is outstanding under a message naming it,
    and the reply carries git's own words."""
    status, body = handle(store, driven, "POST", "/backup/commit", None)
    assert status == 200
    assert body["ok"] is True
    assert "backup: reversing-loops" in body["said"]
    assert body["outstanding"] == []


def test_a_restore_over_a_dirty_tree_is_refused_inside_a_200(
    store: AssetStore, driven: Backup
) -> None:
    """A refusal the UI has to read and say. A status code would leave it
    guessing which of the states of somebody's machine this was."""
    status, body = handle(store, driven, "POST", "/backup/restore", None)
    assert status == 200
    assert body["ok"] is False
    assert "reversing-loops" in body["said"]


def test_adopting_a_repository_takes_its_address(
    store: AssetStore, driven: Backup, driving: FakeGit
) -> None:
    """The route hands the address to the backup and answers what it said,
    inside a 200 like every other refusal — here, that the repository named
    holds backups already and the fake's store backs up elsewhere (#698)."""
    assert handle(store, driven, "POST", "/backup/repository", None)[0] == 400
    assert handle(store, driven, "POST", "/backup/repository", {"url": 3})[0] == 400
    status, body = handle(
        store, driven, "POST", "/backup/repository", {"url": "git@example:a/b.git"}
    )
    assert status == 200
    assert body["ok"] is False
    assert "git@example:a/b.git already holds backups" in body["said"]
    assert body["repository"] is True


def test_a_restore_names_the_backup_to_come_back_to(
    store: AssetStore, driven: Backup, driving: FakeGit
) -> None:
    """A person restoring usually names an earlier backup: the session they
    want undone was backed up itself."""
    handle(store, driven, "POST", "/backup/commit", None)
    status, body = handle(
        store, driven, "POST", "/backup/restore", {"commit": "a1b2c3d"}
    )

    assert status == 200
    assert body["ok"] is True
    assert (
        "restore",
        "--source",
        "a1b2c3d",
        "--worktree",
        "--staged",
        "--",
        ".",
        ":(exclude)backup.yaml",
        ":(exclude)loaded.yaml",
    ) in driving.calls


def test_a_new_key_is_a_route(store: AssetStore, driven: Backup) -> None:
    """*New key*, answered inside a 200 like every other refusal — here,
    that the fake's store was given nowhere to keep one."""
    status, body = handle(store, driven, "POST", "/backup/key", None)
    assert status == 200
    assert body["ok"] is False
    assert "no key of its own" in body["said"]


def test_an_unknown_backup_route_is_not_found(
    store: AssetStore, driven: Backup
) -> None:
    assert handle(store, driven, "POST", "/backup", None)[0] == 404
    assert handle(store, driven, "GET", "/backup/commit", None)[0] == 404


def test_a_save_arms_the_idle_timer(
    store: AssetStore, driven: Backup, driving: FakeGit, clock: list[float]
) -> None:
    """The one place the two meet: a drawing written over the route is what
    the idle timer then waits out. The save itself commits nothing — it is the
    tick after the store has gone quiet that does."""
    driven.switch(True)
    handle(store, driven, "PUT", "/drawings/facing-pair", store.drawing("facing-pair"))
    committed = [call for call in driving.calls if call[0] == "commit"]
    assert committed == []

    clock[0] += 20.0
    driven.due()
    assert [call[2] for call in driving.calls if call[0] == "commit"] == [
        "backup: reversing-loops"
    ]


def test_saving_a_model_arms_the_idle_timer(
    store: AssetStore, driven: Backup, driving: FakeGit, clock: list[float]
) -> None:
    """A model written over the route is a document of the store that moved,
    so it arms the timer the way a drawing does — the catalogue is backed up
    with everything else and not by itself (#392)."""
    driven.switch(True)
    doc = {"model": "re460", "kind": "locomotive", "length": 220}
    assert handle(store, driven, "PUT", "/catalogue/re460", doc)[0] == 200
    assert [call for call in driving.calls if call[0] == "commit"] == []

    clock[0] += 20.0
    driven.due()
    assert [call[0] for call in driving.calls if call[0] == "commit"] == ["commit"]


def test_saving_a_roster_arms_the_idle_timer(
    store: AssetStore, driven: Backup, driving: FakeGit, clock: list[float]
) -> None:
    """A roster written over the route is a document of the store that moved,
    so it arms the timer the way a drawing and a model do — the one place
    saving and backup meet (#388)."""
    driven.switch(True)
    doc = {
        "roster": "facing-pair-2",
        "cars": {"t1_car": {"model": "bench-1000"}},
        "trains": {"t1": {"cars": [{"car": "t1_car"}], "colour": "orange"}},
    }
    assert handle(store, driven, "PUT", "/rosters/facing-pair-2", doc)[0] == 200
    assert [call for call in driving.calls if call[0] == "commit"] == []

    clock[0] += 20.0
    driven.due()
    assert [call[0] for call in driving.calls if call[0] == "commit"] == ["commit"]


def test_saving_a_script_arms_the_idle_timer(
    store: AssetStore, driven: Backup, driving: FakeGit, clock: list[float]
) -> None:
    """A script written over the route is a document of the store that moved,
    so it arms the timer the way a drawing, a model and a roster do: the
    translator's script is backed up and restored with everything else and
    not by itself (#586)."""
    driven.switch(True)
    doc = {"script": "facing-pair-2", "text": SCRIPT}
    assert handle(store, driven, "PUT", "/scripts/facing-pair-2", doc)[0] == 200
    assert [call for call in driving.calls if call[0] == "commit"] == []

    clock[0] += 20.0
    driven.due()
    assert [call[0] for call in driving.calls if call[0] == "commit"] == ["commit"]


def test_saving_a_clock_arms_the_idle_timer(
    store: AssetStore, driven: Backup, driving: FakeGit, clock: list[float]
) -> None:
    """A clock set is a document of the store that moved, and the only write
    the fast clock makes: the backup saves nothing while it runs (ADR-0090)."""
    driven.switch(True)
    assert handle(store, driven, "PUT", "/clocks/facing-pair-2", CLOCK)[0] == 200
    assert [call for call in driving.calls if call[0] == "commit"] == []

    clock[0] += 20.0
    driven.due()
    assert [call[0] for call in driving.calls if call[0] == "commit"] == ["commit"]


def test_saving_settings_arms_the_idle_timer(
    store: AssetStore, driven: Backup, driving: FakeGit, clock: list[float]
) -> None:
    """Settings set are a document of the store that moved (#1126)."""
    driven.switch(True)
    assert handle(store, driven, "PUT", "/settings/facing-pair-2", SETTINGS)[0] == 200
    assert [call for call in driving.calls if call[0] == "commit"] == []

    clock[0] += 20.0
    driven.due()
    assert [call[0] for call in driving.calls if call[0] == "commit"] == ["commit"]


def test_saving_a_photo_arms_the_idle_timer(
    store: AssetStore, driven: Backup, driving: FakeGit, clock: list[float]
) -> None:
    """A photo written over the route is a file of the store that moved, so it
    arms the timer the way every document does: the picture is kept beside the
    model's document and backed up with it (#626)."""
    driven.switch(True)
    assert handle(store, driven, "PUT", "/catalogue/arnold-ce68/photo", JPEG)[0] == 200
    assert [call for call in driving.calls if call[0] == "commit"] == []

    clock[0] += 20.0
    driven.due()
    assert [call[0] for call in driving.calls if call[0] == "commit"] == ["commit"]


def test_a_save_lands_over_a_remote_that_cannot_be_reached(
    store: AssetStore, driving: FakeGit, clock: list[float], tmp_path: Path
) -> None:
    """A lost network never reaches the person drawing: the drawing is written,
    the commit is made, and what could not be pushed is on the log and nowhere
    else (ADR-0053). No dialog, because there is nothing they can answer about
    the wifi."""
    said: list[str] = []
    # Its own, rather than the fixture's: the push timer is up from the start,
    # so the tick that commits is the one that finds the remote gone.
    driven = Backup(
        tmp_path,
        run=driving,
        log=said.append,
        now=lambda: clock[0],
        idle_s=20.0,
        push_s=0.0,
    )
    driven.switch(True)
    driving.pushes = Said(False, "fatal: could not read from remote repository")

    status, _ = handle(
        store, driven, "PUT", "/drawings/facing-pair", store.drawing("facing-pair")
    )
    assert status == 200
    assert (tmp_path / "layouts" / "facing-pair.drawing.yaml").exists()

    clock[0] += 20.0
    driven.due()
    assert [call[2] for call in driving.calls if call[0] == "commit"] == [
        "backup: reversing-loops"
    ]
    assert any("could not read from remote" in line for line in said)


def test_a_store_that_is_no_repository_serves_and_saves_as_it_always_did(
    store: AssetStore, tmp_path: Path
) -> None:
    """The ordinary state of a fresh installation, its directory not made
    yet. Backup needs nothing said, the tab drawing the steps that configure
    it, and nothing else changes — nothing here runs `git init`; the way in is
    a repository the person made (#355, #1237)."""
    backup = Backup(tmp_path / "not-a-repo", log=lambda _: None)
    assert handle(store, backup, "GET", "/drawings", None)[0] == 200
    assert (
        handle(
            store, backup, "PUT", "/drawings/facing-pair", store.drawing("facing-pair")
        )[0]
        == 200
    )

    status, body = handle(store, backup, "GET", "/backup", None)
    assert status == 200
    assert body["repository"] is False
    assert body["needs"] == []


def test_a_page_on_this_machine_reaches_a_store_whose_host_was_rewritten(
    tmp_path: Path,
) -> None:
    """The app in development: vite rewrites `Host` to the proxy's target, so
    the page's own origin and the host arriving here disagree by an accident
    of the proxy and every write was refused (#351).

    A loopback origin is admitted whatever the `Host` (ADR-0057). It gives an
    attacker nothing — a page it controls is served from somewhere else and
    its origin is that somewhere — and anyone who can serve a page from this
    machine can reach the store with no browser at all.
    """
    server, url, thread = served(tmp_path)
    try:
        proxied = Request(
            f"{url}/drawings",
            headers={"Origin": "http://localhost:5173"},  # Host: 127.0.0.1:port
            method="GET",
        )
        with urlopen(proxied) as listed:
            assert json.load(listed) == {"drawings": ["facing-pair"]}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
