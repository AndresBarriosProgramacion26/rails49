"""The two stock documents: what a catalogue's model says, and what a
railroad's roster makes of it.

Mostly at the validator rather than through the store, because what is under
test is the schema — the merge, the derivations and the refusals — and a
document written inline says what it is testing where the assertion is. The
store's own reads (the committed catalogue, a roster loaded beside a drawing)
are at the bottom.
"""

from pathlib import Path
from typing import Any

import pytest
import yaml

from tc49.bench.cli import GENERATORS
from tc49.lib.roster import COLOUR_PATH, Colour, Function, Model, render_colours
from tc49.lib.stock import validate_model, validate_roster
from tc49.store import AssetStore
from tests.harness import ASSETS, ROOT


def models(*docs: dict[str, Any]) -> dict[str, Model]:
    """A catalogue of this test's own, validated as a file's would be."""
    return {doc["model"]: validate_model(doc, doc["model"]) for doc in docs}


RE460 = {
    "model": "sbb-re460",
    "kind": "locomotive",
    "length": 220,
    "functions": {
        "0": {"name": "headlights"},
        "5": {"name": "vacuum"},
    },
}
IC2000 = {"model": "sbb-ic2000", "kind": "passenger", "length": 270}
HBIS = {"model": "hbis", "kind": "freight", "length": 180}
CATALOGUE = models(RE460, IC2000, HBIS)


def roster(cars: dict[str, Any], trains: dict[str, Any] | None = None) -> Any:
    return validate_roster(
        {"roster": "reversing-loops", "cars": cars, "trains": trains or {}}, CATALOGUE
    )


def _catalogued(root: Path) -> None:
    """The three models this file's rosters name, written as files."""
    (root / "catalogue").mkdir()
    for doc in (RE460, IC2000, HBIS):
        (root / "catalogue" / f"{doc['model']}.yaml").write_text(yaml.safe_dump(doc))


def _catalogued_store(root: Path) -> AssetStore:
    _catalogued(root)
    return AssetStore(root)


def test_a_model_is_a_length_a_kind_and_what_each_function_does() -> None:
    model = CATALOGUE["sbb-re460"]
    assert (model.kind, model.length) == ("locomotive", 220)
    assert model.functions["0"] == Function("headlights")
    assert model.functions["5"] == Function("vacuum")


def test_a_model_may_say_who_made_it_what_scale_and_what_it_is() -> None:
    """The three a real product needs beyond a synthetic one (#317). Plain
    data: read back and carried, and nothing branches on them."""
    model = models({**RE460, "manufacturer": "Roco", "scale": "N", "description": "a"})
    assert model["sbb-re460"].manufacturer == "Roco"
    assert model["sbb-re460"].scale == "N"
    assert model["sbb-re460"].description == "a"


def test_a_model_saying_none_of_the_three_is_still_a_model() -> None:
    """Every `bench-<length>` stand-in is written this way, so all three are
    optional and absent reads as absent rather than as a blank."""
    assert CATALOGUE["hbis"].manufacturer is None
    assert CATALOGUE["hbis"].scale is None
    assert CATALOGUE["hbis"].description is None


def test_the_two_words_are_words_and_not_coerced() -> None:
    """`manufacturer: 160` would read as a number where every other catalogue
    writes a word, and the two would not compare as the same thing — `_addr`'s
    reason one field along."""
    with pytest.raises(ValueError, match="manufacturer: must be a non-empty string"):
        models({**IC2000, "manufacturer": 160})


AE66 = {
    "model": "sbb-ae66",
    "name": "Ae 6/6",
    "scale": "H0",
    "kind": "locomotive",
    "length": 230,
    "decoder": True,
    "notes": "Märklin 39364, SBB green.\n",
    "functions": {
        "0": {"name": "Headlights"},
        "2": {"name": "Horn", "mode": "momentary"},
    },
}


def test_a_model_carries_a_name_a_scale_notes_a_decoder_and_each_mode() -> None:
    """The fields the stock view edits (#975). The name may hold any
    character, `/` included: the key is the file's name and the name is not."""
    model = models(AE66)["sbb-ae66"]
    assert (model.model, model.name) == ("sbb-ae66", "Ae 6/6")
    assert model.scale == "H0"
    assert model.decoder is True
    assert model.notes == "Märklin 39364, SBB green.\n"
    assert model.functions["2"] == Function("Horn", "momentary")


def test_a_model_without_a_name_is_named_by_its_key() -> None:
    """So every catalogue file committed before the name existed still reads."""
    assert CATALOGUE["hbis"].name == "hbis"


def test_a_name_is_a_non_empty_string_after_trimming() -> None:
    with pytest.raises(ValueError, match="name must be a non-empty string"):
        models({**AE66, "name": "  "})
    with pytest.raises(ValueError, match="name must be a non-empty string"):
        models({**AE66, "name": 66})


def test_a_scale_is_one_of_the_eight() -> None:
    for scale in ("Z", "N", "TT", "H0", "S", "0", "1", "G"):
        assert models({**IC2000, "scale": scale})["sbb-ic2000"].scale == scale
    with pytest.raises(ValueError, match="scale must be one of"):
        models({**IC2000, "scale": "HO"})


def test_a_scale_written_as_a_number_is_refused_naming_the_quotes() -> None:
    """YAML reads `scale: 0` as an integer, and it is refused as a function
    number written as an integer is rather than coerced."""
    with pytest.raises(TypeError, match='scale must be a string — write scale: "0"'):
        models({**IC2000, "scale": 0})


def test_a_decoder_is_a_boolean() -> None:
    with pytest.raises(TypeError, match="decoder must be true or false"):
        models({**AE66, "decoder": "yes"})


def test_a_model_without_a_decoder_lists_no_functions() -> None:
    with pytest.raises(
        ValueError, match="model 'Hbis-tt' has no decoder and lists functions"
    ):
        models(
            {
                "model": "Hbis-tt",
                "kind": "freight",
                "length": 180,
                "decoder": False,
                "functions": {"0": {"name": "lights"}},
            }
        )
    assert models({**HBIS, "decoder": False})["hbis"].decoder is False


def test_an_unstated_decoder_reads_as_one_where_functions_are_listed() -> None:
    """And as none where nothing is: a `bench-<length>` stand-in has nothing
    to switch."""
    unstated = {key: value for key, value in AE66.items() if key != "decoder"}
    assert models(unstated)["sbb-ae66"].decoder is True
    assert CATALOGUE["hbis"].decoder is False


def test_a_function_without_a_mode_is_latching() -> None:
    assert models(AE66)["sbb-ae66"].functions["0"] == Function("Headlights")
    assert Function("Headlights").mode == "latching"


def test_a_mode_is_latching_momentary_or_off() -> None:
    shunting = {"4": {"name": "Shunting", "mode": "off"}}
    assert models({**AE66, "functions": shunting})["sbb-ae66"].functions[
        "4"
    ] == Function("Shunting", "off")
    with pytest.raises(
        ValueError,
        match="mode must be 'latching', 'momentary' or 'off', got 'hold'",
    ):
        models({**AE66, "functions": {"0": {"name": "Horn", "mode": "hold"}}})


def test_notes_are_a_string() -> None:
    with pytest.raises(TypeError, match="notes must be a string"):
        models({**AE66, "notes": ["a"]})


def test_a_car_keeps_notes_of_its_own_beside_its_models() -> None:
    """The car's notes are the item's — a chipped buffer — and not an override
    of the product's: both are kept, and neither replaces the other."""
    catalogue = models(AE66)
    owned = validate_roster(
        {
            "roster": "reversing-loops",
            "cars": {
                "ae66_1": {"model": "sbb-ae66", "notes": "chipped buffer"},
                "ae66_2": {"model": "sbb-ae66"},
            },
            "trains": {},
        },
        catalogue,
    )
    assert owned.cars["ae66_1"].notes == "chipped buffer"
    assert owned.cars["ae66_2"].notes is None
    assert catalogue["sbb-ae66"].notes == "Märklin 39364, SBB green.\n"
    with pytest.raises(TypeError, match="notes must be a string"):
        validate_roster(
            {
                "roster": "reversing-loops",
                "cars": {"ae66_1": {"model": "sbb-ae66", "notes": 3}},
                "trains": {},
            },
            catalogue,
        )


def test_a_car_inherits_the_three_and_may_not_override_them() -> None:
    """Who made a product and what scale it is are facts about the product, so
    a car saying otherwise would be describing a different one. The car's own
    document is not read for them, and what it says is ignored as any unknown
    key is."""
    catalogue = models({**RE460, "manufacturer": "Roco", "scale": "N"})
    owned = validate_roster(
        {
            "roster": "reversing-loops",
            "cars": {"re460_1": {"model": "sbb-re460", "manufacturer": "Arnold"}},
            "trains": {},
        },
        catalogue,
    )
    assert owned.cars["re460_1"].manufacturer == "Roco"
    assert owned.cars["re460_1"].scale == "N"


def test_the_two_real_locomotives_are_addressed_and_drive_alone() -> None:
    """#317: the first stock on a committed roster that somebody owns. Each is
    one car with the bare address its decoder answers to, and one train of that
    car — so each derives `light engine` and each drives on its own.

    The addresses are what the whole entry is for: without one,
    `LayoutInterface._addressed` yields nothing and a `move` writes no traction
    row at all.
    """
    roster = AssetStore(ASSETS).roster("reversing-loops")
    addressed = {
        name: train.cars[0].car.addr
        for name, train in roster.trains.items()
        if train.cars and train.cars[0].car.addr is not None
    }
    assert addressed == {"e10": "10", "ce68": "11"}
    for name, length in (("e10", 103), ("ce68", 122)):
        train = roster.trains[name]
        assert train.length == length
        assert train.kind == "light engine"
        assert train.cars[0].car.scale == "N"
        assert [function.name for function in train.functions] == ["lights"]


def test_a_model_file_names_itself() -> None:
    """Filed under one name and referred to by another is a car pointing at
    nothing, so the disagreement is refused where it is written."""
    with pytest.raises(ValueError, match="names itself"):
        validate_model(IC2000, "sbb-ic2001")


def test_a_models_kind_is_one_of_the_four() -> None:
    with pytest.raises(ValueError, match="kind must be"):
        validate_model({**IC2000, "kind": "coach"}, "sbb-ic2000")


def test_a_function_number_is_written_as_a_string() -> None:
    """YAML integer keys and JSON object keys do not agree, so the number is
    quoted and an unquoted one is refused rather than silently renamed."""
    with pytest.raises(TypeError, match="written as a string"):
        validate_model({**IC2000, "functions": {0: {"name": "lights"}}}, "sbb-ic2000")


def test_a_model_may_give_its_momentum_and_maximum_speed() -> None:
    """Acceleration and deceleration in scale km/h per second, maximum speed
    in scale km/h (#1562)."""
    model = models(
        {**RE460, "acceleration": 20, "deceleration": 35.5, "max_speed": 140}
    )["sbb-re460"]
    assert (model.acceleration, model.deceleration, model.max_speed) == (
        20.0,
        35.5,
        140.0,
    )


@pytest.mark.parametrize("key", ["acceleration", "deceleration", "max_speed"])
@pytest.mark.parametrize(
    "value", [True, "30", 0, -5, 500.1, float("inf"), float("nan")]
)
def test_momentum_and_maximum_speed_are_above_0_and_at_most_500(
    key: str, value: Any
) -> None:
    """0 would stop a train from moving and a slip past 500 would make it run
    away, so each is refused naming the field and the model."""
    with pytest.raises(ValueError, match=f"model 'sbb-re460': {key} must be"):
        validate_model({**RE460, key: value}, "sbb-re460")


@pytest.mark.parametrize("key", ["acceleration", "deceleration", "max_speed"])
def test_500_is_the_most_momentum_or_maximum_speed_may_be(key: str) -> None:
    assert getattr(validate_model({**RE460, key: 500}, "sbb-re460"), key) == 500.0


def test_a_car_whose_model_gives_no_momentum_runs_at_the_defaults() -> None:
    """Existing stock needs no editing: 30 up, 45 down and 60 km/h."""
    car = roster({"re460_1": {"model": "sbb-re460", "addr": "460"}}).cars["re460_1"]
    assert (car.acceleration, car.deceleration, car.max_speed) == (30.0, 45.0, 60.0)


def test_a_cars_own_momentum_and_maximum_speed_win_over_its_models() -> None:
    """As a car overrides length: a heavier or re-motored item gets its own."""
    catalogue = models(
        {**RE460, "acceleration": 20, "deceleration": 35, "max_speed": 140}
    )
    stock = validate_roster(
        {
            "roster": "reversing-loops",
            "cars": {
                "re460_1": {"model": "sbb-re460", "addr": "460", "max_speed": 120},
                "re460_2": {
                    "model": "sbb-re460",
                    "addr": "461",
                    "acceleration": 12,
                    "deceleration": 18,
                },
            },
            "trains": {},
        },
        catalogue,
    )
    first, second = stock.cars["re460_1"], stock.cars["re460_2"]
    assert (first.acceleration, first.deceleration, first.max_speed) == (
        20.0,
        35.0,
        120.0,
    )
    assert (second.acceleration, second.deceleration, second.max_speed) == (
        12.0,
        18.0,
        140.0,
    )


def test_a_cars_out_of_range_momentum_is_refused_naming_the_car() -> None:
    with pytest.raises(ValueError, match="car 're460_1': acceleration must be"):
        roster({"re460_1": {"model": "sbb-re460", "acceleration": 0}})


def test_an_entry_naming_a_model_carries_its_models_momentum() -> None:
    catalogue = models(
        {**RE460, "acceleration": 20, "deceleration": 35, "max_speed": 140}, IC2000
    )
    stock = validate_roster(
        {
            "roster": "reversing-loops",
            "trains": {
                "ic": {
                    "cars": [{"model": "sbb-re460"}, {"model": "sbb-ic2000"}],
                    "colour": "orange",
                }
            },
        },
        catalogue,
    )
    loco, coach = (coupled.car for coupled in stock.trains["ic"].cars)
    assert (loco.acceleration, loco.deceleration, loco.max_speed) == (
        20.0,
        35.0,
        140.0,
    )
    assert (coach.acceleration, coach.deceleration, coach.max_speed) == (
        30.0,
        45.0,
        60.0,
    )


def test_a_model_may_give_its_full_power_speed() -> None:
    """A percentage of its maximum speed (#1574)."""
    model = models({**RE460, "full_power": 25})["sbb-re460"]
    assert model.full_power == 25.0


@pytest.mark.parametrize(
    "value", [True, "33", 0, -5, 100.1, float("inf"), float("nan")]
)
def test_full_power_is_above_0_and_at_most_100(value: Any) -> None:
    """0 would keep a train from gaining speed, so each is refused naming the
    field and the model."""
    with pytest.raises(ValueError, match="model 'sbb-re460': full_power must be"):
        validate_model({**RE460, "full_power": value}, "sbb-re460")


def test_100_is_the_most_full_power_may_be() -> None:
    """100 is a constant rate up to the maximum speed."""
    assert validate_model({**RE460, "full_power": 100}, "sbb-re460").full_power == 100


def test_a_car_whose_model_gives_no_full_power_speed_runs_at_33() -> None:
    """Existing stock needs no editing."""
    car = roster({"re460_1": {"model": "sbb-re460", "addr": "460"}}).cars["re460_1"]
    assert car.full_power == 33.0


def test_a_cars_own_full_power_speed_wins_over_its_models() -> None:
    catalogue = models({**RE460, "full_power": 25})
    stock = validate_roster(
        {
            "roster": "reversing-loops",
            "cars": {
                "re460_1": {"model": "sbb-re460", "addr": "460"},
                "re460_2": {"model": "sbb-re460", "addr": "461", "full_power": 50},
            },
            "trains": {},
        },
        catalogue,
    )
    assert stock.cars["re460_1"].full_power == 25.0
    assert stock.cars["re460_2"].full_power == 50.0


def test_a_cars_out_of_range_full_power_is_refused_naming_the_car() -> None:
    with pytest.raises(ValueError, match="car 're460_1': full_power must be"):
        roster({"re460_1": {"model": "sbb-re460", "full_power": 101}})


def test_an_entry_naming_a_model_carries_its_models_full_power_speed() -> None:
    catalogue = models({**RE460, "full_power": 25}, IC2000)
    stock = validate_roster(
        {
            "roster": "reversing-loops",
            "trains": {
                "ic": {
                    "cars": [{"model": "sbb-re460"}, {"model": "sbb-ic2000"}],
                    "colour": "orange",
                }
            },
        },
        catalogue,
    )
    loco, coach = (coupled.car for coupled in stock.trains["ic"].cars)
    assert (loco.full_power, coach.full_power) == (25.0, 33.0)


def test_a_car_with_no_overrides_is_its_model() -> None:
    """Zero overrides is the ordinary case, and the merged result is what is
    validated: the car is complete however little it was written with."""
    car = roster({"re460_1": {"model": "sbb-re460", "addr": "460"}}).cars["re460_1"]
    assert car.model == "sbb-re460"
    assert (car.kind, car.length) == ("locomotive", 220)
    assert car.functions == CATALOGUE["sbb-re460"].functions
    assert car.addr == "460"


def test_a_car_overriding_a_field_keeps_the_others() -> None:
    """One coach shortened is one field; what the product is otherwise still
    comes from the model, which is what having a model is for."""
    car = roster({"ic_2": {"model": "sbb-ic2000", "length": 285}}).cars["ic_2"]
    assert car.length == 285
    assert car.kind == CATALOGUE["sbb-ic2000"].kind
    assert car.functions == CATALOGUE["sbb-ic2000"].functions
    assert car.addr is None  # no decoder, so no address


VACUUM_OFF = {
    "model": "sbb-re460",
    "functions": {
        "0": {"name": "headlights"},
        "5": {"name": "vacuum", "mode": "off"},
    },
}


def test_a_car_marks_a_function_off_by_listing_its_own() -> None:
    """A car's own functions replace its model's list, and the model keeps its
    own."""
    car = roster({"re460_a": VACUUM_OFF}).cars["re460_a"]
    assert car.functions["5"] == Function("vacuum", "off")
    assert CATALOGUE["sbb-re460"].functions["5"] == Function("vacuum")


def test_a_car_names_a_model_and_that_model_exists() -> None:
    with pytest.raises(ValueError, match="missing key"):
        roster({"ic_1": {"length": 270}})
    with pytest.raises(ValueError, match="unknown model"):
        roster({"ic_1": {"model": "sbb-ic3000"}})


def test_two_cars_may_not_share_one_address() -> None:
    """Both answer the same packet, and no run can tell them apart."""
    with pytest.raises(ValueError, match="share address"):
        roster(
            {
                "re460_1": {"model": "sbb-re460", "addr": "460"},
                "re460_2": {"model": "sbb-re460", "addr": "460"},
            }
        )


def test_one_car_may_not_stand_in_two_trains() -> None:
    """A locomotive is in one train on the track; two trains naming it would
    have a write for either reach the other (#1057). The first two trains
    naming it are named, in document order."""
    with pytest.raises(
        ValueError,
        match="roster 'reversing-loops': car 're460_1' is in trains 'a' and 'b'",
    ):
        roster(
            {"re460_1": {"model": "sbb-re460", "addr": "460"}},
            {
                "a": {"cars": [{"car": "re460_1"}], "colour": "orange"},
                "b": {"cars": [{"car": "re460_1"}], "colour": "orange"},
                "c": {"cars": [{"car": "re460_1"}], "colour": "orange"},
            },
        )


def test_one_model_may_stand_in_two_trains() -> None:
    """An entry naming a model builds its own car (ADR-0061), so two such
    entries are two cars."""
    stock = roster(
        {},
        {
            "a": {"cars": [{"model": "hbis"}], "colour": "orange"},
            "b": {"cars": [{"model": "hbis"}], "colour": "orange"},
        },
    )
    assert set(stock.trains) == {"a", "b"}


def test_an_address_is_written_as_a_string() -> None:
    """`460` and `"460"` would be one address written two ways, and two cars
    wearing them would not read as the collision they are."""
    with pytest.raises(ValueError, match="address must be"):
        roster({"re460_1": {"model": "sbb-re460", "addr": 460}})


@pytest.mark.parametrize(
    "camera",
    [
        "http://192.0.2.58/media/?action=stream",
        "http://cam:8080/?action=stream",
        "http://cam/",
    ],
)
def test_a_car_may_name_its_cameras_stream(camera: str) -> None:
    """The URL of the camera's MJPEG stream, carried as written: the `camera`
    app reads the picture there (ADR-0082)."""
    stock = roster(
        {
            "cam_1": {"model": "sbb-ic2000", "camera": camera},
            "ic_1": {"model": "sbb-ic2000"},
        }
    )
    assert stock.cars["cam_1"].camera == camera
    assert stock.cars["ic_1"].camera is None


@pytest.mark.parametrize(
    "camera",
    [
        "",
        5,
        "cam",
        "https://cam/",
        "rtsp://cam/",
        "http://admin@cam/",
        "http://a:b@cam/",
        "http:///x",
        "http://cam:0/",
        "http://cam:99999/",
        "http://cam/#x",
        "http://ca m/",
        "http://cam\x1f/",
        "http://[x]/",
        "http://ca[m]/",
        "http://[]/",
        "http://[::1/",
    ],
)
def test_a_camera_is_a_plain_http_url(camera: Any) -> None:
    """Scheme `http`, a host, and no login or fragment; a string not coerced,
    as `addr` is. The login is the `camera` app's environment."""
    with pytest.raises(ValueError, match="car 'cam_1'"):
        roster({"cam_1": {"model": "sbb-ic2000", "camera": camera}})


def test_two_cars_may_not_name_one_camera() -> None:
    """One camera rides in one car, as one decoder answers one address."""
    with pytest.raises(ValueError, match="cars 'cam_1' and 'cam_2'"):
        roster(
            {
                "cam_1": {"model": "sbb-ic2000", "camera": "http://cam/"},
                "cam_2": {"model": "sbb-ic2000", "camera": "http://cam/"},
            }
        )


def test_a_trains_camera_is_its_first_camera_car_head_first() -> None:
    """A camera on a train's entry is an unknown key, so an entry naming a
    model is a car with no camera."""
    stock = roster(
        {
            "re460_1": {"model": "sbb-re460"},
            "cam_1": {"model": "sbb-ic2000", "camera": "http://cam-1/"},
            "cam_2": {"model": "sbb-ic2000", "camera": "http://cam-2/"},
        },
        {
            "ic_721": {
                "cars": [{"car": "re460_1"}, {"car": "cam_2"}, {"car": "cam_1"}],
                "colour": "orange",
            },
            "light_1": {"cars": [{"model": "sbb-re460"}], "colour": "orange"},
            "ic_722": {
                "cars": [{"model": "sbb-ic2000", "camera": "http://cam-3/"}],
                "colour": "orange",
            },
        },
    )
    assert stock.trains["ic_721"].camera == "http://cam-2/"
    assert stock.trains["light_1"].camera is None
    assert stock.trains["ic_722"].camera is None


def test_a_camera_on_a_model_is_an_unknown_key() -> None:
    """Which car carries a camera is a fact about the item, not the product."""
    catalogue = models({**IC2000, "camera": "http://cam-1/"})
    stock = validate_roster(
        {
            "roster": "reversing-loops",
            "cars": {"ic_1": {"model": "sbb-ic2000"}},
            "trains": {
                "ic_721": {"cars": [{"model": "sbb-ic2000"}], "colour": "orange"}
            },
        },
        catalogue,
    )
    assert stock.cars["ic_1"].camera is None
    assert stock.trains["ic_721"].camera is None


def test_an_unknown_key_loads_and_is_not_carried() -> None:
    """The shelf a locomotive lives on, or what it cost, is worth writing down
    and no version of this software will ever read it — so it loads, at every
    level of both documents, and nothing carries it.

    `manufacturer` used to be the example here and is now a field of its own
    (#317). That is the intended path for one of these: lenient today, read
    the day something needs it, and no file rewritten either way.
    """
    catalogue = models({**IC2000, "shelf": "3b", "kind": "passenger"})
    plain = validate_roster(
        {
            "roster": "reversing-loops",
            "cars": {"ic_1": {"model": "sbb-ic2000"}},
            "trains": {"ic_721": {"cars": [{"car": "ic_1"}], "colour": "orange"}},
        },
        catalogue,
    )
    embellished = validate_roster(
        {
            "roster": "reversing-loops",
            "shed": "erstfeld",
            "cars": {"ic_1": {"model": "sbb-ic2000", "bought": 2019}},
            "trains": {
                "ic_721": {
                    "cars": [{"car": "ic_1"}],
                    "colour": "orange",
                    "notes": "evenings",
                }
            },
        },
        catalogue,
    )
    assert embellished == plain


def test_a_trains_length_is_the_sum_of_its_cars() -> None:
    stock = roster(
        {
            "re460_1": {"model": "sbb-re460"},
            "ic_1": {"model": "sbb-ic2000"},
            "ic_2": {"model": "sbb-ic2000", "length": 285},
        },
        {
            "ic_721": {
                "cars": [
                    {"car": "re460_1"},
                    {"car": "ic_1", "orientation": "reverse"},
                    {"car": "ic_2"},
                ],
                "colour": "orange",
            }
        },
    )
    train = stock.trains["ic_721"]
    assert train.length == 220 + 270 + 285
    assert stock.lengths() == {"ic_721": 775}
    # Ordered, head first, and each car remembers which way round it is.
    assert [coupled.orientation for coupled in train.cars] == [
        "forward",
        "reverse",
        "forward",
    ]


def test_a_trains_kind_ignores_the_locomotives() -> None:
    """Every hauled train has one, so counting them would make every train
    mixed and the classification would say nothing (GLOSSARY.md, **Kind**)."""
    stock = roster(
        {
            "re460_1": {"model": "sbb-re460"},
            "ic_1": {"model": "sbb-ic2000"},
            "hbis_1": {"model": "hbis"},
        },
        {
            "ic_721": {
                "cars": [{"car": "re460_1"}, {"car": "ic_1"}],
                "colour": "orange",
            },
            "mixed_9": {
                "cars": [
                    {"model": "sbb-re460"},
                    {"model": "sbb-ic2000"},
                    {"car": "hbis_1"},
                ],
                "colour": "orange",
            },
            "light_1": {"cars": [{"model": "sbb-re460"}], "colour": "orange"},
        },
    )
    assert stock.trains["ic_721"].kind == "passenger"
    assert stock.trains["mixed_9"].kind == "mixed"
    assert stock.trains["light_1"].kind == "light engine"


def test_a_trains_locomotive_is_its_first_locomotives_model_head_first() -> None:
    """What the throttle draws a train as (#852). A car's kind is its own
    where it states one, so a car saying `locomotive` on a model of another
    kind leads the train it is in."""
    stock = roster(
        {
            "re460_1": {"model": "sbb-re460"},
            "ic_1": {"model": "sbb-ic2000"},
            "ic_2": {"model": "sbb-ic2000"},
            "hbis_1": {"model": "hbis"},
            "railcar_1": {"model": "hbis", "kind": "locomotive"},
            "railcar_2": {"model": "hbis", "kind": "locomotive"},
        },
        {
            "ic_721": {
                "cars": [{"car": "ic_1"}, {"car": "re460_1"}, {"car": "railcar_1"}],
                "colour": "orange",
            },
            "push_1": {
                "cars": [{"car": "ic_2"}, {"car": "railcar_2"}, {"model": "sbb-re460"}],
                "colour": "orange",
            },
            "wagons_1": {
                "cars": [{"model": "sbb-ic2000"}, {"car": "hbis_1"}],
                "colour": "orange",
            },
        },
    )
    assert stock.trains["ic_721"].locomotive == "sbb-re460"
    assert stock.trains["push_1"].locomotive == "hbis"
    assert stock.trains["wagons_1"].locomotive is None


def test_a_trains_locomotives_are_its_addressed_locomotives_head_first() -> None:
    """The cars a speed curve is kept for (rails49/.github#90): a locomotive
    with no address and an addressed car of another kind are left out, and a
    car saying `locomotive` on a model of another kind is in."""
    stock = roster(
        {
            "re460_1": {"model": "sbb-re460", "addr": "11"},
            "re460_2": {"model": "sbb-re460"},
            "railcar_1": {"model": "hbis", "kind": "locomotive", "addr": "7"},
            "van_1": {"model": "hbis", "addr": "12"},
        },
        {
            "set_1": {
                "cars": [
                    {"car": "railcar_1"},
                    {"car": "van_1"},
                    {"car": "re460_2"},
                    {"car": "re460_1"},
                ],
                "colour": "orange",
            },
            "wagons_1": {"cars": [{"model": "hbis"}], "colour": "orange"},
        },
    )
    assert stock.trains["set_1"].locomotives == ("7", "11")
    assert stock.trains["wagons_1"].locomotives == ()


def test_a_trains_functions_are_its_cars_by_name_and_each_name_once() -> None:
    """What a person driving the train can switch, in the train's frame: a set
    with a locomotive at each end has one headlight to press, and which car it
    reaches is `layout`'s (ui/THROTTLE.md)."""
    stock = roster(
        {
            "re460_1": {"model": "sbb-re460"},
            "re460_2": {"model": "sbb-re460"},
            "ic_1": {"model": "sbb-ic2000"},
        },
        {
            "top_and_tail": {
                "cars": [
                    {"car": "re460_1"},
                    {"car": "ic_1"},
                    {"car": "re460_2", "orientation": "reverse"},
                ],
                "colour": "orange",
            },
            "ic_721": {"cars": [{"model": "sbb-ic2000"}], "colour": "orange"},
        },
    )
    functions = stock.trains["top_and_tail"].functions
    assert [function.name for function in functions] == ["headlights", "vacuum"]
    # A train whose cars declare none has none.
    assert stock.trains["ic_721"].functions == ()


def test_a_trains_functions_leave_out_an_off_one() -> None:
    """An off function is skipped before its name is taken, so a later car
    declaring the name latching is the one that stands."""
    cars = {"a": VACUUM_OFF, "b": {"model": "sbb-re460"}}
    alone = roster(cars, {"t": {"cars": [{"car": "a"}], "colour": "orange"}})
    assert alone.trains["t"].functions == (Function("headlights"),)
    pair = roster(
        cars, {"t": {"cars": [{"car": "a"}, {"car": "b"}], "colour": "orange"}}
    )
    assert pair.trains["t"].functions == (
        Function("headlights"),
        Function("vacuum"),
    )


def test_a_train_with_no_priority_sorts_after_every_train_that_has_one() -> None:
    """Absent means lowest, and no default number is written into a
    document: lowest number highest among the numbers that are present."""
    stock = roster(
        {},
        {
            "whenever": {"cars": [{"model": "sbb-ic2000"}], "colour": "orange"},
            "ic_721": {
                "cars": [{"model": "sbb-ic2000"}],
                "colour": "orange",
                "priority": 2,
            },
            "ice_1": {
                "cars": [{"model": "sbb-ic2000"}],
                "colour": "orange",
                "priority": 1,
            },
        },
    )
    assert stock.trains["whenever"].priority is None
    assert sorted(stock.trains, key=lambda name: stock.trains[name].priority_key) == [
        "ice_1",
        "ic_721",
        "whenever",
    ]


@pytest.mark.parametrize(
    "colour",
    [
        "orange",
        "purple",
        "brown",
        "pink",
        "olive",
        "teal",
        "navy",
        "magenta",
        "gold",
        "maroon",
    ],
)
def test_a_train_names_one_of_the_ten_colours(colour: str) -> None:
    stock = roster({}, {"ore": {"cars": [{"model": "hbis"}], "colour": colour}})
    assert stock.trains["ore"].colour == colour


def test_a_train_without_a_colour_is_refused() -> None:
    with pytest.raises(ValueError, match="train 'ore': names no colour"):
        roster({}, {"ore": {"cars": [{"model": "hbis"}]}})


def test_a_colour_off_the_list_is_refused_naming_the_list() -> None:
    with pytest.raises(
        ValueError,
        match=(
            "train 'ore': colour must be one of orange, purple, brown, pink,"
            " olive, teal, navy, magenta, gold, maroon, got 'red'"
        ),
    ):
        roster({}, {"ore": {"cars": [{"model": "hbis"}], "colour": "red"}})


def test_the_committed_colour_file_is_current() -> None:
    assert GENERATORS[COLOUR_PATH] is render_colours
    assert (ROOT / COLOUR_PATH).read_text() == render_colours(), "run `tc49 generate`"


def test_every_colour_is_rendered_as_a_member_of_the_union() -> None:
    union = render_colours().split("export type TrainColour =")[1].split(";")[0]
    for colour in Colour:
        assert f'\n  | "{colour}"' in union


def test_orientation_is_forward_or_reverse() -> None:
    """The word rather than a boolean, and only the two words."""
    with pytest.raises(ValueError, match="orientation must be"):
        roster(
            {"ic_1": {"model": "sbb-ic2000"}},
            {
                "ic_721": {
                    "cars": [{"car": "ic_1", "orientation": "backwards"}],
                    "colour": "orange",
                }
            },
        )


def test_a_train_is_made_of_cars_the_railroad_owns() -> None:
    with pytest.raises(ValueError, match="which the railroad has not"):
        roster({}, {"ic_721": {"cars": [{"car": "ic_1"}], "colour": "orange"}})


def test_an_entry_with_nothing_of_its_own_names_its_model() -> None:
    """Ten identical hoppers: nobody can tell the third from the seventh, so
    naming each would record a distinction that does not exist (ADR-0061).
    The entry is loaded into a car all the same, so the train derives exactly
    as one made of named cars does."""
    stock = roster(
        {"re460_1": {"model": "sbb-re460", "addr": "460"}},
        {
            "ic_721": {
                "cars": [
                    {"car": "re460_1"},
                    {"model": "sbb-ic2000"},
                    {"model": "sbb-ic2000"},
                ],
                "colour": "orange",
            }
        },
    )
    train = stock.trains["ic_721"]
    assert train.length == 220 + 270 + 270
    assert train.kind == "passenger"
    assert [coupled.car.model for coupled in train.cars] == [
        "sbb-re460",
        "sbb-ic2000",
        "sbb-ic2000",
    ]
    # Nothing of its own is nothing to be driven by: an address is what puts
    # an item on `cars`, and the railroad owns two of these and names none.
    assert [coupled.car.addr for coupled in train.cars] == ["460", None, None]
    assert stock.cars == {"re460_1": stock.cars["re460_1"]}


def test_an_entry_naming_a_model_is_oriented_like_any_other() -> None:
    """A hopper turned round is still a hopper: which way an item is coupled
    is a fact of this rake and not of the item, so it works on either shape
    of entry."""
    stock = roster(
        {},
        {
            "ore": {
                "cars": [{"model": "hbis", "orientation": "reverse"}],
                "colour": "orange",
            }
        },
    )
    assert stock.trains["ore"].cars[0].orientation == "reverse"


def test_an_entry_naming_a_model_the_installation_has_not_is_refused() -> None:
    """Where the mistake was made: a model nothing has is stock nothing can
    say the length of, exactly as it is on a car."""
    with pytest.raises(ValueError, match="names unknown model 'hopper'"):
        roster({}, {"ore": {"cars": [{"model": "hopper"}], "colour": "orange"}})


def test_an_entry_names_one_of_the_two_and_not_both() -> None:
    """Naming both would be two ways to say which item stands there, and
    naming neither says nothing at all."""
    with pytest.raises(ValueError, match="names both"):
        roster(
            {"ic_1": {"model": "sbb-ic2000"}},
            {
                "ic_721": {
                    "cars": [{"car": "ic_1", "model": "sbb-ic2000"}],
                    "colour": "orange",
                }
            },
        )
    with pytest.raises(ValueError, match="names neither"):
        roster(
            {}, {"ic_721": {"cars": [{"orientation": "reverse"}], "colour": "orange"}}
        )


def test_a_train_that_states_a_length_is_refused() -> None:
    """A train's length is the sum of its cars: stating one as well would be
    two ways to know one length, and that is the field that rots."""
    with pytest.raises(ValueError, match="never authored"):
        roster({}, {"freight_1": {"length": 1100}})
    with pytest.raises(ValueError, match="never authored"):
        roster(
            {"ic_1": {"model": "sbb-ic2000"}},
            {"ic_721": {"cars": [{"car": "ic_1"}], "length": 270}},
        )


def test_a_train_with_nothing_in_it_is_refused(tmp_path: Path) -> None:
    """`cars: []` names no cars, in the same words as a train with no `cars`
    key. The screen invites the order of work that writes one — make a train
    up, then fill it — and a train left empty is one of no length, so a
    roster the store took would put a train of nothing on every run view
    (#412)."""
    with pytest.raises(ValueError, match="train 'ore': names no cars"):
        roster({}, {"ore": {"cars": []}})
    store = _catalogued_store(tmp_path)
    with pytest.raises(ValueError, match="train 'ore': names no cars"):
        store.put_roster(
            {"roster": "oval", "cars": {}, "trains": {"ore": {"cars": []}}}, "oval"
        )
    assert not (tmp_path / "layouts" / "oval.roster.yaml").exists()


def test_the_committed_catalogue_is_what_the_library_railroads_need() -> None:
    """Every length the five rosters use, which is what lets each synthetic
    train be one car and no product be invented (#223)."""
    catalogue = AssetStore(ASSETS).catalogue()
    lengths = {model.length for model in catalogue.values()}
    owned = {
        train.length
        for name in sorted(AssetStore(ASSETS).list())
        for train in AssetStore(ASSETS).roster(name).trains.values()
    }
    assert owned <= lengths
    # The synthetic stock is hauled, so a train of it derives `freight` rather
    # than `light engine`. The real locomotives beside it are the exception
    # and are `locomotive` (#317).
    bench = [model for model in catalogue.values() if model.model.startswith("bench-")]
    assert all(model.kind == "freight" for model in bench)


def test_every_library_train_is_one_bench_car_of_its_length() -> None:
    """Each of the five committed rosters is a handful of models by length
    with one car per train pointing at one (#223).

    Nothing under `layouts/` authors a length — a train's is the sum of its
    cars.

    The two real locomotives (#317) are one car each as well, but of a product
    rather than a stand-in, so what holds of every train is the car count and
    that the length is derived; only the synthetic ones name a `bench-` model.
    """
    store = AssetStore(ASSETS)
    for railroad in sorted(store.list()):
        for name, train in store.roster(railroad).trains.items():
            where = f"roster '{railroad}': train '{name}'"
            assert len(train.cars) == 1, where
            model = train.cars[0].car.model
            if model.startswith("bench-"):
                assert model == f"bench-{train.length}", where


def test_an_installation_with_no_catalogue_knows_no_models(tmp_path: Path) -> None:
    """Which is not a fault: a railroad whose cars name no model needs
    none."""
    assert AssetStore(tmp_path).catalogue() == {}


def test_a_roster_is_read_against_the_catalogue_beside_it(tmp_path: Path) -> None:
    """The store's own path: a roster file naming a model the installation
    has, loaded as a committed one is."""
    (tmp_path / "catalogue").mkdir()
    (tmp_path / "catalogue" / "sbb-ic2000.yaml").write_text(yaml.safe_dump(IC2000))
    (tmp_path / "layouts").mkdir()
    (tmp_path / "layouts" / "reversing-loops.roster.yaml").write_text(
        yaml.safe_dump(
            {
                "roster": "reversing-loops",
                "cars": {"ic_1": {"model": "sbb-ic2000"}},
                "trains": {"ic_721": {"cars": [{"car": "ic_1"}], "colour": "orange"}},
            }
        )
    )
    stock = AssetStore(tmp_path).roster("reversing-loops")
    assert stock.cars["ic_1"].length == 270
    assert stock.trains["ic_721"].length == 270


def test_a_model_comes_back_as_the_document_it_is(tmp_path: Path) -> None:
    """What the catalogue screen edits is the file, not the merged model a
    car reads: every field as written, including the ones nothing branches
    on."""
    written = {**RE460, "manufacturer": "Roco", "shelf": "3b"}
    (tmp_path / "catalogue").mkdir()
    (tmp_path / "catalogue" / "sbb-re460.yaml").write_text(yaml.safe_dump(written))
    store = AssetStore(tmp_path)
    assert store.model("sbb-re460") == written
    assert store.models() == {"sbb-re460": written}


def test_a_model_file_that_does_not_validate_is_refused_at_the_read(
    tmp_path: Path,
) -> None:
    """A catalogue is hand-authored and never passed through `put_model`, so
    the check runs again here: a `get` never answers with a document a car
    could not be read against."""
    (tmp_path / "catalogue").mkdir()
    (tmp_path / "catalogue" / "sbb-re460.yaml").write_text(
        yaml.safe_dump({**RE460, "model": "sbb-re465"})
    )
    with pytest.raises(ValueError, match="names itself"):
        AssetStore(tmp_path).model("sbb-re460")


def test_an_installation_with_no_catalogue_has_no_documents_either(
    tmp_path: Path,
) -> None:
    """The empty catalogue reads empty rather than missing, which is what a
    box nobody has written a model on yet is."""
    assert AssetStore(tmp_path).models() == {}
    with pytest.raises(FileNotFoundError):
        AssetStore(tmp_path).model("sbb-re460")


def test_a_model_is_written_and_read_back(tmp_path: Path) -> None:
    """`put_model` makes the directory a fresh box has not got, and a roster
    naming the model is readable the moment it is there — which is the whole
    of why a model can be written at all (#392)."""
    store = AssetStore(tmp_path)
    store.put_model(dict(IC2000), "sbb-ic2000")
    assert store.model("sbb-ic2000") == IC2000
    assert store.catalogue()["sbb-ic2000"].length == 270


def test_a_model_that_does_not_validate_leaves_no_file_behind(
    tmp_path: Path,
) -> None:
    """Validated before anything is written: a half-written catalogue entry
    is a roster that stops loading, and the refusal names the field."""
    store = AssetStore(tmp_path)
    with pytest.raises(ValueError, match="kind"):
        store.put_model({**IC2000, "kind": "wagon"}, "sbb-ic2000")
    with pytest.raises(ValueError, match="names itself"):
        store.put_model(dict(IC2000), "sbb-ic2001")
    assert store.models() == {}


def test_saving_a_model_keeps_what_the_file_says_about_it(tmp_path: Path) -> None:
    """Where the length was measured, and which item is in the box: a
    catalogue entry explains itself in comments the way a drawing does, and a
    save that dropped them would lose the only copy of that (ADR-0018)."""
    (tmp_path / "catalogue").mkdir()
    (tmp_path / "catalogue" / "sbb-ic2000.yaml").write_text(
        "# Measured over buffers, on the item.\n" + yaml.safe_dump(IC2000)
    )
    store = AssetStore(tmp_path)
    store.put_model({**IC2000, "length": 271}, "sbb-ic2000")
    text = (tmp_path / "catalogue" / "sbb-ic2000.yaml").read_text()
    assert "# Measured over buffers, on the item." in text
    assert store.model("sbb-ic2000")["length"] == 271


def test_a_roster_comes_back_as_the_document_it_is(tmp_path: Path) -> None:
    """What the stock screen edits is the file: an entry naming a car stays
    one and an entry naming a model stays one, rather than both arriving as
    the merged cars a train is derived from (ADR-0061)."""
    written = {
        "roster": "reversing-loops",
        "cars": {"re460_1": {"model": "sbb-re460", "addr": "460", "shelf": "3b"}},
        "trains": {
            "ore": {"cars": [{"car": "re460_1"}, {"model": "hbis"}], "colour": "orange"}
        },
    }
    _catalogued(tmp_path)
    (tmp_path / "layouts").mkdir()
    (tmp_path / "layouts" / "reversing-loops.roster.yaml").write_text(
        yaml.safe_dump(written)
    )
    assert AssetStore(tmp_path).roster_document("reversing-loops") == written


def test_a_railroad_with_no_roster_file_answers_the_empty_document(
    tmp_path: Path,
) -> None:
    """Owning nothing is an ordinary state — a drawing made this morning —
    and the screen that writes the first car reads this to draw itself."""
    assert AssetStore(tmp_path).roster_document("facing-pair") == {
        "roster": "facing-pair",
        "cars": {},
        "trains": {},
    }


def test_a_roster_file_that_does_not_validate_is_refused_at_the_read(
    tmp_path: Path,
) -> None:
    """A roster is hand-authored and never passed through `put_roster`, so
    the check runs again here: a read never answers with a document a run
    could not be built from."""
    _catalogued(tmp_path)
    (tmp_path / "layouts").mkdir()
    (tmp_path / "layouts" / "reversing-loops.roster.yaml").write_text(
        yaml.safe_dump({"roster": "loops", "cars": {}, "trains": {}})
    )
    with pytest.raises(ValueError, match="names itself"):
        AssetStore(tmp_path).roster_document("reversing-loops")


def test_a_roster_is_written_and_read_back(tmp_path: Path) -> None:
    """The round trip the stock screen is: `put_roster` makes the directory a
    fresh box has not got, and the document comes back as it went in."""
    doc = {
        "roster": "oval",
        "cars": {"re460_1": {"model": "sbb-re460", "addr": "460"}},
        "trains": {
            "ore": {"cars": [{"car": "re460_1"}, {"model": "hbis"}], "colour": "orange"}
        },
    }
    store = _catalogued_store(tmp_path)
    store.put_roster(dict(doc), "oval")
    assert store.roster_document("oval") == doc
    assert store.roster("oval").trains["ore"].length == 220 + 180


def test_a_roster_that_does_not_validate_leaves_no_file_behind(
    tmp_path: Path,
) -> None:
    """Validated before anything is written: a roster naming a model the
    installation has not got is one no run could be built from, and the
    refusal names it."""
    store = _catalogued_store(tmp_path)
    with pytest.raises(ValueError, match="names unknown model 'hopper'"):
        store.put_roster(
            {
                "roster": "oval",
                "cars": {},
                "trains": {"ore": {"cars": [{"model": "hopper"}], "colour": "orange"}},
            },
            "oval",
        )
    with pytest.raises(ValueError, match="names itself"):
        store.put_roster({"roster": "loop", "cars": {}, "trains": {}}, "oval")
    assert not (tmp_path / "layouts" / "oval.roster.yaml").exists()


def test_a_roster_written_without_a_car_is_that_car_removed(tmp_path: Path) -> None:
    """A roster is a whole document, so removing a car or a train needs no
    verb of its own — and what the file says about itself survives the save
    the way a drawing's does (ADR-0018)."""
    store = _catalogued_store(tmp_path)
    (tmp_path / "layouts").mkdir()
    (tmp_path / "layouts" / "oval.roster.yaml").write_text(
        "# The two Krokodils, as delivered.\n"
        + yaml.safe_dump(
            {
                "roster": "oval",
                "cars": {
                    "re460_1": {"model": "sbb-re460", "addr": "460"},
                    "re460_2": {"model": "sbb-re460", "addr": "461"},
                },
                "trains": {"ore": {"cars": [{"car": "re460_1"}], "colour": "orange"}},
            }
        )
    )
    store.put_roster(
        {
            "roster": "oval",
            "cars": {"re460_1": {"model": "sbb-re460", "addr": "460"}},
            "trains": {},
        },
        "oval",
    )
    text = (tmp_path / "layouts" / "oval.roster.yaml").read_text()
    assert "# The two Krokodils, as delivered." in text
    assert store.roster_document("oval")["cars"] == {
        "re460_1": {"model": "sbb-re460", "addr": "460"}
    }
    assert store.roster("oval").trains == {}
