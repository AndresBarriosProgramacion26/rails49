"""Tests at the AssetStore seam: CRUD contract and scenario validation."""

import os
import shutil
import threading
from pathlib import Path
from typing import Any

import pytest
import yaml
from ruamel.yaml.representer import RepresenterError

from tc49.lib.layout import Layout
from tc49.lib.scenario import Scenario
from tc49.store import AssetStore, yamlfile
from tc49.store.drawing import Drawing
from tests.harness import ASSETS, catalogued
from tests.store.railroads import RAILROADS


@pytest.fixture
def store() -> AssetStore:
    return AssetStore(ASSETS)


@pytest.fixture
def scratch_store(tmp_path: Path) -> AssetStore:
    catalogued(tmp_path)
    (tmp_path / "layouts").mkdir()
    # The drawing and the roster together: a railroad is both, and a scenario
    # places trains the roster names (ADR-0039).
    for suffix in (".drawing.yaml", ".roster.yaml"):
        shutil.copy(
            ASSETS / "layouts" / f"crossover-yard{suffix}",
            tmp_path / "layouts" / f"crossover-yard{suffix}",
        )
    return AssetStore(tmp_path)


@pytest.fixture
def drawings(tmp_path: Path) -> AssetStore:
    """Every committed railroad, somewhere writable."""
    catalogued(tmp_path)
    (tmp_path / "layouts").mkdir()
    for path in (ASSETS / "layouts").glob("*.yaml"):
        shutil.copy(path, tmp_path / "layouts" / path.name)
    return AssetStore(tmp_path)


def written(root: Path, name: str) -> str:
    return (root / "layouts" / f"{name}.drawing.yaml").read_text()


def prose(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip().startswith("#")]


# The railroads that explain themselves in comments, which is what there is to
# keep. Not every drawing has them — one made in the editor starts with none —
# so the ones with prose are read off rather than assumed to be all of them.
COMMENTED = [name for name in RAILROADS if prose(written(ASSETS, name))]


def meet_document() -> dict[str, Any]:
    return {
        "scenario": "meet",
        "layout": "crossover-yard",
        "trains": {"freight_1": {"at": "yard_w", "facing": "A-to-B"}},
        "requests": [
            {"train": "freight_1", "from": "yard_w.B", "to": ["yard_e"]},
        ],
    }


def test_list_layouts_and_scenarios(store: AssetStore) -> None:
    assert {"crossover-yard", "reversing-loops-v0", "facing-pair"} <= set(store.list())
    assert "crossover-yard/meet" in store.list("crossover-yard")
    assert all(s.startswith("crossover-yard/") for s in store.list("crossover-yard"))


def test_a_layout_is_derived_from_its_drawing_at_get(store: AssetStore) -> None:
    layout = store.get("facing-pair")
    assert isinstance(layout, Layout)
    assert layout.connections["gap"].transits["east_A__west_B"] == ("east.A", "west.B")


def test_a_drawing_is_read_back_as_the_document_it_is(store: AssetStore) -> None:
    """`get` derives and throws the document away; the editor edits the
    document, so the store hands it back unchanged."""
    doc = store.drawing("facing-pair")
    assert doc["drawing"] == "facing-pair"
    assert set(doc["symbols"]) == {"west", "east", "west_stop", "east_stop"}
    assert {"pins": ["west.B", "east.A"], "connection": "gap"} in doc["wires"]


@pytest.mark.parametrize("name", RAILROADS)
def test_saving_an_unchanged_drawing_changes_no_byte(
    drawings: AssetStore, tmp_path: Path, name: str
) -> None:
    """Read and write with nothing in between, and the file is the file."""
    before = written(tmp_path, name)
    drawings.put(drawings.drawing(name))
    assert written(tmp_path, name) == before


def test_a_railroad_explains_itself_in_comments() -> None:
    """Else the test below is parametrised over nothing and says nothing, which
    is what its own `assert before` refuses to do one railroad at a time."""
    assert COMMENTED


@pytest.mark.parametrize("name", COMMENTED)
def test_placing_every_symbol_keeps_the_prose(
    drawings: AssetStore, tmp_path: Path, name: str
) -> None:
    """The first editor save writes `at:` onto every symbol line, which is
    where a hand-written drawing does its explaining: 90 of
    `reversing-loops`'s 235 lines are comments. A fresh dump would delete every
    one."""
    before = prose(written(tmp_path, name))
    assert before  # else this would pass by saying nothing

    doc = drawings.drawing(name)
    for i, symbol in enumerate(doc["symbols"].values()):
        symbol["at"] = [i * 2, 0]
    drawings.put(doc)

    assert prose(written(tmp_path, name)) == before
    placed = drawings.drawing(name)
    assert all("at" in symbol for symbol in placed["symbols"].values())


@pytest.mark.parametrize("name", RAILROADS)
def test_a_saved_drawing_derives_what_it_did(drawings: AssetStore, name: str) -> None:
    drawings.put(drawings.drawing(name))
    assert drawings.get(name) == AssetStore(ASSETS).get(name)


def test_a_sensor_name_round_trips_through_save_and_load(
    drawings: AssetStore,
) -> None:
    """The name a system knows a block end's sensor by is edited in the UI and
    saved with the drawing, so it has to come back off disk as it was typed
    (ADR-0063). The other end says nothing and is watched by the default."""
    doc = drawings.drawing("crossover-yard")
    doc["symbols"]["yard_w"]["sensors"] = {"B": "jmri/LS3"}
    drawings.put(doc)

    read_back = drawings.drawing("crossover-yard")
    assert read_back["symbols"]["yard_w"]["sensors"] == {"B": "jmri/LS3"}
    watched = Drawing.from_document(read_back).symbols["yard_w"].sensors
    assert watched == {"A": "yard_w.A", "B": "jmri/LS3"}


def test_a_placement_lands_above_the_next_symbol_s_comment(
    drawings: AssetStore, tmp_path: Path
) -> None:
    """Where a paragraph introduces the *next* symbol, the new key has to go
    above it. ruamel holds that paragraph against the last key of the symbol
    before, so an unguarded append writes the placement underneath it: sw39's
    `at:` below the eight lines introducing station-C west, which parses and reads
    as nonsense."""
    doc = drawings.drawing("reversing-loops-v0")
    doc["symbols"]["sw39"]["at"] = [4, 7]
    drawings.put(doc)

    lines = written(tmp_path, "reversing-loops-v0").splitlines()
    assert lines.index("    at: [4, 7]") < lines.index(
        "  # station-C west, drawn from real symbols (#46): the yellow line fans out to all"
    )
    assert drawings.drawing("reversing-loops-v0")["symbols"]["sw39"]["at"] == [4, 7]


def test_deleting_a_symbol_takes_the_comment_above_it(
    drawings: AssetStore, tmp_path: Path
) -> None:
    """A comment describes the thing under it, so it goes when that goes."""
    doc = drawings.drawing("reversing-loops-v0")
    del doc["symbols"]["return_loop"]
    doc["wires"] = [w for w in doc["wires"] if "return_loop" not in str(w)]
    drawings.put(doc)

    text = written(tmp_path, "reversing-loops-v0")
    assert "return_loop" not in text
    assert "# The return loop off the east end" not in text
    assert "# The east ladder." in text  # the next symbol's keeps its own


def test_a_new_drawing_is_written_in_the_style_a_committed_one_is(
    drawings: AssetStore, tmp_path: Path
) -> None:
    """There is nothing to merge into, and a plain dump would write `at:` over
    three lines and every wire as `- - pin`. Style is per node once written, so
    a file created sprawling stays sprawling."""
    doc = drawings.drawing("facing-pair")
    doc["drawing"] = "facing-pair-copy"
    doc["symbols"]["west"]["at"] = [2, 4]
    drawings.put(doc)

    text = written(tmp_path, "facing-pair-copy")
    assert "at: [2, 4]" in text
    assert "- [west.A, west_stop.P]" in text
    copied, original = drawings.get("facing-pair-copy"), drawings.get("facing-pair")
    assert isinstance(copied, Layout) and isinstance(original, Layout)
    assert copied.connections == original.connections


def test_a_placement_lands_above_a_paragraph_held_by_a_block_list(
    tmp_path: Path,
) -> None:
    """A symbol whose last value is a block list holds the next symbol's
    paragraph one level down, against the list's last item rather than against
    any key. Missing it puts the placement below the paragraph."""
    path = tmp_path / "d.yaml"
    path.write_text(
        "symbols:\n"
        "  points:\n"
        "    kind: turnout\n"
        "    at:\n"
        "      - 1\n"
        "      - 2\n"
        "\n"
        "  # the paragraph introducing east\n"
        "  east: {kind: terminal}\n"
    )
    doc: dict[str, Any] = {
        "symbols": {
            "points": {"kind": "turnout", "at": [1, 2], "rot": 90},
            "east": {"kind": "terminal"},
        }
    }
    yamlfile.save(path, doc)

    lines = path.read_text().splitlines()
    assert lines.index("    rot: 90") < lines.index(
        "  # the paragraph introducing east"
    )


def test_a_document_that_will_not_serialise_leaves_the_file_alone(
    tmp_path: Path,
) -> None:
    """The file is the only copy of its own reasoning, so it is not truncated
    until there is something to put in it."""
    path = tmp_path / "d.yaml"
    path.write_text("# reasoning\nsymbols:\n  west: {kind: terminal}\n")
    before = path.read_text()

    with pytest.raises(RepresenterError):
        yamlfile.save(path, {"symbols": {"west": {"kind": object()}}})
    assert path.read_text() == before


def test_a_save_after_one_that_failed_writes_the_file_it_was_given(
    tmp_path: Path,
) -> None:
    """The failed save must leave nothing of itself behind either. One shared
    ruamel instance kept the context manager the failed dump set up, so the
    next save wrote into that dump's stream and truncated its own file to
    nothing while reporting success."""
    path = tmp_path / "d.yaml"
    path.write_text("# reasoning\nsymbols:\n  west: {kind: terminal}\n")

    with pytest.raises(RepresenterError):
        yamlfile.save(path, {"symbols": {"west": {"kind": object()}}})
    yamlfile.save(path, {"symbols": {"west": {"kind": "block", "length": 1000}}})

    assert "length: 1000" in path.read_text()
    assert "# reasoning" in path.read_text()


def test_a_roster_is_the_railroads_own_stock(store: AssetStore) -> None:
    """Every train the railroad owns and how long each is, whether a scenario
    places it or not (ADR-0039)."""
    roster = store.roster("crossover-yard")
    assert roster.railroad == "crossover-yard"
    assert roster.trains["freight_1"].length == 1100
    assert roster.lengths()["express_2"] == 600


def test_a_railroad_with_no_roster_file_owns_nothing_yet(store: AssetStore) -> None:
    """A drawing with no roster beside it is a railroad with no trains on it,
    not a missing railroad: the answer is an empty roster and not a refusal."""
    assert store.roster("crossover-yard-2").trains == {}


def test_a_roster_train_must_have_a_positive_length(
    scratch_store: AssetStore,
) -> None:
    with pytest.raises(ValueError, match="length"):
        scratch_store.validate_roster(
            {"roster": "crossover-yard", "trains": {"freight_1": {"length": 0}}}
        )


def test_a_roster_file_must_name_the_railroad_it_is_filed_under(
    scratch_store: AssetStore, tmp_path: Path
) -> None:
    (tmp_path / "layouts" / "crossover-yard.roster.yaml").write_text(
        "roster: elsewhere\ntrains: {}\n"
    )
    with pytest.raises(ValueError, match="names itself"):
        scratch_store.roster("crossover-yard")


def test_a_script_is_filed_beside_the_railroads_drawing(
    scratch_store: AssetStore, tmp_path: Path
) -> None:
    """The translator's script is the railroad's, so it is filed under the
    railroad's name where its drawing and its roster are, and it comes back as
    it went in: the store keeps text it never reads."""
    text = 'def turnout(addr: str) -> str:\n\treturn f"<T {addr}>"  # kürzer\\n'
    scratch_store.put_script(text, "crossover-yard")

    assert (tmp_path / "layouts" / "crossover-yard.script.py").exists()
    assert scratch_store.script("crossover-yard") == text


def test_a_railroad_with_no_script_has_none(scratch_store: AssetStore) -> None:
    """Unlike a roster, which answers empty: a railroad owning no stock yet is
    an ordinary state a screen draws, and a translator handed no script has
    nothing to run and has to hear so."""
    with pytest.raises(FileNotFoundError):
        scratch_store.script("crossover-yard")


def test_a_date_in_a_document_is_read_as_text(
    scratch_store: AssetStore, tmp_path: Path
) -> None:
    """An unquoted `2026-10-05` in a field nothing here reads is the text
    somebody typed.

    YAML resolves one to a `datetime.date`, which is a value no document can
    hold: every face of this store hands documents on as JSON, and a date in
    one left `GET /catalogue/<model>` with nothing it could send (#641). This
    is the store's one reader, so the Python binding and the HTTP face see the
    same string in the same field.
    """
    document = tmp_path / "catalogue" / "arnold-ce68.yaml"
    document.write_text(f"{document.read_text().rstrip()}\nbought: 2026-10-05\n")

    assert scratch_store.model("arnold-ce68")["bought"] == "2026-10-05"


def test_a_date_written_back_is_quoted_and_reads_the_same(
    scratch_store: AssetStore, tmp_path: Path
) -> None:
    """The round trip the catalogue screen makes of a field it does not edit:
    text out, text in, and the file saying so once it has been through a save
    — `'2026-10-05'` quoted, which is the same string however it is read."""
    document = tmp_path / "catalogue" / "arnold-ce68.yaml"
    document.write_text(f"{document.read_text().rstrip()}\nbought: 2026-10-05\n")

    scratch_store.put_model(scratch_store.model("arnold-ce68"), "arnold-ce68")

    assert "'2026-10-05'" in document.read_text()
    assert scratch_store.model("arnold-ce68")["bought"] == "2026-10-05"


@pytest.mark.parametrize("value", [1e300, 1e-5, 1e16], ids=["large", "small", "whole"])
def test_a_number_written_with_an_exponent_reads_back_as_a_number(
    scratch_store: AssetStore, value: float
) -> None:
    """The round trip a number makes through a save, for the ones Python
    writes with an exponent.

    `repr(1e300)` is `1e+300`, a mantissa with no dot, and the dot is what
    YAML 1.1's float resolver looks for — so the file said `1e+300` and this
    reader read the text `'1e+300'` back out of it: a save turned a number
    into something that is not one, and the face that saved it was answered
    200 (#654). Written with the dot in, both readers of these files agree it
    is a number (`yamlfile._Writer`).
    """
    doc = scratch_store.model("arnold-ce68")
    scratch_store.put_model({**doc, "weight": value}, "arnold-ce68")

    assert scratch_store.model("arnold-ce68")["weight"] == value


def test_a_saved_toggle_reads_back_with_its_on_and_off(
    scratch_store: AssetStore,
) -> None:
    """A toggle whose keys and values are the words `on` and `off`, through a
    save and back.

    The writer follows YAML 1.2 and wrote them unquoted; YAML 1.1 reads
    unquoted `on` and `off` as booleans, so the drawing came back with keys
    `True` and `False` and was refused (#945). This reader resolves a boolean
    from `true` and `false` alone, as the writer does.
    """
    doc = scratch_store.drawing("crossover-yard")
    toggle = {"kind": "toggle", "at": [0, 0], "on": "on", "off": "off"}
    scratch_store.put({**doc, "widgets": {"toggle1": toggle}})

    assert scratch_store.drawing("crossover-yard")["widgets"]["toggle1"] == toggle


def test_a_saved_query_string_reads_back_in_a_one_line_mapping(
    scratch_store: AssetStore,
) -> None:
    """A camera's stream URL, `?` and all, through a save and back.

    The writer puts a car on one line and wrote the URL unquoted, which YAML
    1.2 allows; YAML 1.1 ends a plain scalar at `?` on such a line, so the
    roster could no longer be read (#1360)."""
    doc = scratch_store.roster_document("crossover-yard")
    url = "http://192.0.2.58/media/?action=stream"
    car = {"model": "arnold-ce68", "camera": url}
    cars = {**doc["cars"], "cam_1": car}
    scratch_store.put_roster({**doc, "cars": cars}, "crossover-yard")

    assert scratch_store.roster_document("crossover-yard")["cars"]["cam_1"] == car


def test_true_and_false_read_as_booleans(
    scratch_store: AssetStore, tmp_path: Path
) -> None:
    """The YAML 1.2 booleans, in any case, and none of YAML 1.1's other
    words for one (#945)."""
    document = tmp_path / "catalogue" / "arnold-ce68.yaml"
    words = "a: true\nb: False\nc: TRUE\nd: yes\ne: off\nf: On\n"
    document.write_text(f"{document.read_text().rstrip()}\n{words}")

    model = scratch_store.model("arnold-ce68")
    read = {key: model[key] for key in "abcdef"}
    assert read == {"a": True, "b": False, "c": True, "d": "yes", "e": "off", "f": "On"}


@pytest.mark.parametrize(
    "held",
    [
        "jpeg: !!binary |\n  /9j/4AAQ",
        "shelves: !!set\n  ? top\n  ? bottom",
        "bought: .inf",
        "bought: -.inf",
        "bought: .nan",
    ],
    ids=["binary", "set", "infinity", "negative-infinity", "nan"],
)
def test_a_document_holding_what_no_document_can_hold_is_refused(
    scratch_store: AssetStore, tmp_path: Path, held: str
) -> None:
    """Bytes, a set and a float that is not finite are YAML's own vocabulary
    rather than a document's, and a file hand-edited to hold one is refused
    naming the file — the fault is in the document, and whoever has to fix it
    has to be told which (#641, #649).

    Refused here rather than where a face serialises, so the Python binding and
    the HTTP face agree about what a document is and no reply is ever built out
    of a value that cannot be sent. `.inf` and `.nan` are the two that read as
    a type a document does hold: `json.dumps` writes them as `Infinity` and
    `NaN`, which no other binding of this contract reads back (#649).
    """
    document = tmp_path / "catalogue" / "arnold-ce68.yaml"
    document.write_text(f"{document.read_text().rstrip()}\n{held}\n")

    with pytest.raises(ValueError, match="arnold-ce68"):
        scratch_store.model("arnold-ce68")


JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF" + bytes(range(64))
"""Bytes that open as a JPEG does. Not a picture: the store keeps what it is
given and reads none of it, so what is past the magic number is noise."""


def test_a_models_photo_is_kept_beside_its_document(
    scratch_store: AssetStore, tmp_path: Path
) -> None:
    """Under the model's own name, so the name is the whole of what finds it,
    and byte for byte: the store does not scale, crop or re-encode a picture
    somebody took (#626)."""
    scratch_store.put_photo(JPEG, "arnold-ce68")

    assert (tmp_path / "catalogue" / "arnold-ce68.jpg").read_bytes() == JPEG
    assert scratch_store.photo("arnold-ce68") == JPEG


def test_a_model_with_no_photo_has_none(scratch_store: AssetStore) -> None:
    """The document does not say whether there is one — the photo exists when
    the file does — so reading one that was never taken raises, the way a
    railroad with no script does."""
    with pytest.raises(FileNotFoundError):
        scratch_store.photo("arnold-ce68")


def test_a_second_photo_replaces_the_first(scratch_store: AssetStore) -> None:
    """One model has one photo: a better picture is the same file written
    again, and there is no verb for the one before it."""
    scratch_store.put_photo(JPEG, "arnold-ce68")
    better = JPEG + b"\xff\xd9"
    scratch_store.put_photo(better, "arnold-ce68")

    assert scratch_store.photo("arnold-ce68") == better


def test_a_photo_of_a_model_the_installation_has_not_is_refused(
    scratch_store: AssetStore, tmp_path: Path
) -> None:
    """A file beside a document that is not there is a photo of nothing, which
    no screen would read."""
    with pytest.raises(ValueError, match="atlantis"):
        scratch_store.put_photo(JPEG, "atlantis")
    assert not (tmp_path / "catalogue" / "atlantis.jpg").exists()


def test_bytes_that_are_not_a_jpeg_are_refused(
    scratch_store: AssetStore, tmp_path: Path
) -> None:
    """The file is named `.jpg` and what reads it reads the name, so the magic
    number is checked and nothing else is: what the picture shows is the
    person's."""
    with pytest.raises(ValueError, match="JPEG"):
        scratch_store.put_photo(b"\x89PNG\r\n\x1a\n", "arnold-ce68")
    assert not (tmp_path / "catalogue" / "arnold-ce68.jpg").exists()


def test_a_scenario_may_only_place_trains_the_roster_has(
    scratch_store: AssetStore,
) -> None:
    """A train's length is the roster's, so a scenario naming a train the
    railroad does not own has nothing to read (ADR-0039)."""
    doc = meet_document()
    doc["trains"]["phantom"] = {"at": "up_w", "facing": "A-to-B"}
    with pytest.raises(ValueError, match="phantom.*roster"):
        scratch_store.put(doc)


def test_a_scenario_may_place_no_train_at_all(scratch_store: AssetStore) -> None:
    """The cold start of a run built from a drawing and a roster: nothing on
    the rails, every train known and off the layout (ADR-0039)."""
    doc = meet_document()
    doc["trains"] = {}
    doc["requests"] = []
    scratch_store.put(doc)
    scenario = scratch_store.get("crossover-yard/meet")
    assert isinstance(scenario, Scenario)
    assert scenario.trains == {}


def test_meet_scenario_loads_clean(store: AssetStore) -> None:
    scenario = store.get("crossover-yard/meet")
    assert isinstance(scenario, Scenario)
    assert scenario.layout == "crossover-yard"
    assert scenario.trains["express_2"].at == "up_e"
    assert scenario.trains["freight_1"].facing == "A-to-B"
    first = scenario.requests[0]
    assert (first.train, first.depart, first.arrivals) == (
        "freight_1",
        "yard_w.B",
        ("yard_e",),
    )


def test_scenario_layout_must_exist(scratch_store: AssetStore) -> None:
    doc = meet_document()
    doc["layout"] = "atlantis"
    with pytest.raises(ValueError, match="atlantis"):
        scratch_store.put(doc)


def test_train_starting_block_must_exist(scratch_store: AssetStore) -> None:
    doc = meet_document()
    doc["trains"]["freight_1"]["at"] = "yard_q"
    with pytest.raises(ValueError, match="yard_q"):
        scratch_store.put(doc)


def test_train_must_declare_its_facing(scratch_store: AssetStore) -> None:
    doc = meet_document()
    del doc["trains"]["freight_1"]["facing"]
    with pytest.raises(ValueError, match="freight_1.*facing"):
        scratch_store.put(doc)


def test_facing_must_be_one_of_the_two_runs_across_a_block(
    scratch_store: AssetStore,
) -> None:
    doc = meet_document()
    doc["trains"]["freight_1"]["facing"] = "yard_w.A-to-B"
    with pytest.raises(ValueError, match="freight_1"):
        scratch_store.put(doc)


def test_a_facing_that_is_a_bare_end_letter_is_refused(
    scratch_store: AssetStore,
) -> None:
    """`B` names an end and no run (#241): the refusal names the train, so
    the file is a load-time error rather than a train pointed the other way."""
    doc = meet_document()
    doc["trains"]["freight_1"]["facing"] = "B"
    with pytest.raises(ValueError, match="meet.*freight_1.*facing.*'B'"):
        scratch_store.put(doc)


def test_a_placement_facing_a_terminal_blocks_buffer_loads(
    scratch_store: AssetStore,
) -> None:
    """`yard_w.A` is the buffer of the terminal block `yard_w`. A train
    standing nose to it departs by `yard_w.B` (#1489) and is turned at the
    grant (#1518)."""
    doc = meet_document()
    doc["trains"]["freight_1"]["facing"] = "B-to-A"
    scratch_store.put(doc)


def test_request_train_must_be_declared(scratch_store: AssetStore) -> None:
    doc = meet_document()
    doc["requests"][0]["train"] = "ghost"
    with pytest.raises(ValueError, match="ghost"):
        scratch_store.put(doc)


def test_a_request_carrying_at_is_refused(scratch_store: AssetStore) -> None:
    """Submission timing is the scheduler's, and the schema carries none
    (ADR-0047): a file still staggering requests is refused at load rather
    than quietly running everything at once."""
    doc = meet_document()
    doc["requests"][0]["at"] = 2
    with pytest.raises(ValueError, match="at"):
        scratch_store.put(doc)


def test_arrival_blocks_must_exist(scratch_store: AssetStore) -> None:
    doc = meet_document()
    doc["requests"][0]["to"] = ["yard_x.A"]
    with pytest.raises(ValueError, match="arrival 'yard_x.A' names unknown block"):
        scratch_store.put(doc)


def test_a_bare_arrival_block_must_exist_too(scratch_store: AssetStore) -> None:
    """An arrival entry may name a whole block rather than an end — the meet
    scenario's first request does — and the block is read off the entry the
    same way either way, so an unknown one is refused in the same words."""
    doc = meet_document()
    doc["requests"][0]["to"] = ["yard_x"]
    with pytest.raises(ValueError, match="arrival 'yard_x' names unknown block"):
        scratch_store.put(doc)


def test_departure_end_must_be_an_end_or_bare_letter(
    scratch_store: AssetStore,
) -> None:
    doc = meet_document()
    doc["requests"][0]["from"] = "yard_q.B"
    with pytest.raises(ValueError, match="yard_q"):
        scratch_store.put(doc)


def test_a_first_working_must_depart_the_block_the_train_is_placed_in(
    scratch_store: AssetStore,
) -> None:
    doc = meet_document()
    doc["requests"][0]["from"] = "dn_e.A"  # freight_1 is placed in yard_w
    with pytest.raises(ValueError, match="departs 'dn_e'.*stands in 'yard_w'"):
        scratch_store.put(doc)


def test_a_chained_working_may_state_the_block_its_predecessor_fixes(
    scratch_store: AssetStore,
) -> None:
    """The meet's return working: the outward one names ends in one block, so
    where the train parks is written in the file and the working may say it."""
    doc = meet_document()
    doc["requests"].append(
        {"train": "freight_1", "from": "yard_e.A", "to": ["dn_w"]},
    )
    scratch_store.put(doc)
    scenario = scratch_store.get("crossover-yard/meet")
    assert isinstance(scenario, Scenario)
    assert scenario.requests[1].depart == "yard_e.A"


def test_a_chained_workings_stated_block_is_refused_at_load(
    scratch_store: AssetStore,
) -> None:
    """The authoring slip nothing downstream catches: at run time the
    dispatcher takes a stated block for a hint and corrects it from the route
    it chose (#135), so a working that departs somewhere the train never
    stands would run as a silently different experiment (LAYOUT.md)."""
    doc = meet_document()
    doc["requests"].append(
        {"train": "freight_1", "from": "dn_e.A", "to": ["dn_w"]},
    )
    with pytest.raises(ValueError, match="departs 'dn_e'.*stands in 'yard_e'"):
        scratch_store.put(doc)


def test_a_chained_working_states_no_block_where_the_file_fixes_none(
    scratch_store: AssetStore,
) -> None:
    """Its predecessor's arrival ends name two blocks, so which one the train
    parks in is a dispatcher choice: the working writes a bare end letter."""
    doc = meet_document()
    doc["requests"][0]["to"] = ["yard_e.A", "dn_e.A"]
    doc["requests"].append(
        {"train": "freight_1", "from": "yard_e.A", "to": ["dn_w"]},
    )
    with pytest.raises(ValueError, match="dispatcher choice.*bare end letter"):
        scratch_store.put(doc)
    doc["requests"][1]["from"] = "A"
    scratch_store.put(doc)


def test_an_address_typed_onto_a_turnout_is_read_back_unchanged(
    scratch_store: AssetStore,
) -> None:
    """What the editor does with a typed address: save the document, reopen it,
    and read back what was typed (ADR-0022). Nothing checks an address, so a
    string that is not a number has to survive the trip too."""
    doc = scratch_store.drawing("crossover-yard")
    doc["symbols"]["west_ladder"]["addr"] = "LH-3/2"
    scratch_store.put(doc)
    reopened = scratch_store.drawing("crossover-yard")
    assert reopened["symbols"]["west_ladder"]["addr"] == "LH-3/2"


def test_put_is_whole_document_create_or_replace(scratch_store: AssetStore) -> None:
    scratch_store.put(meet_document())
    assert scratch_store.list("crossover-yard") == ["crossover-yard/meet"]

    replaced = meet_document()
    replaced["trains"]["freight_1"]["at"] = "up_w"
    replaced["requests"][0]["from"] = "up_w.B"  # the working departs where it stands
    scratch_store.put(replaced)

    scenario = scratch_store.get("crossover-yard/meet")
    assert isinstance(scenario, Scenario)
    assert scenario.trains["freight_1"].at == "up_w"


def test_put_rejects_invalid_documents_and_writes_nothing(
    scratch_store: AssetStore,
) -> None:
    doc = meet_document()
    doc["trains"]["freight_1"]["at"] = "yard_q"
    with pytest.raises(ValueError):
        scratch_store.put(doc)
    assert scratch_store.list("crossover-yard") == []


def test_put_refuses_a_layout_document(scratch_store: AssetStore) -> None:
    """A layout is derived, never stored, so there is nothing to put it into
    (ADR-0015)."""
    doc: dict[str, Any] = {"layout": "crossover-yard", "blocks": {}, "connections": {}}
    with pytest.raises(ValueError, match="neither a drawing nor a scenario"):
        scratch_store.put(doc)


def test_delete_removes_the_document(scratch_store: AssetStore) -> None:
    scratch_store.put(meet_document())
    scratch_store.delete("crossover-yard/meet")
    assert scratch_store.list("crossover-yard") == []
    with pytest.raises(FileNotFoundError):
        scratch_store.get("crossover-yard/meet")


def test_a_reader_never_sees_a_document_half_written(tmp_path: Path) -> None:
    """A document is replaced in one step, so a reader on another thread gets
    the old one or the new one. Written in place, a read between the
    truncate and the write found an empty file and raised `TypeError`
    (#1223)."""
    store = AssetStore(tmp_path)
    docs = [{"throttle_silence": 10.0}, {"throttle_silence": 20.0}]
    store.put_installation(docs[0])
    done = threading.Event()
    failed: list[Exception] = []
    read: list[dict[str, Any]] = []

    def reader() -> None:
        while not done.is_set():
            try:
                read.append(store.installation())
            except (TypeError, ValueError, yaml.YAMLError) as e:
                failed.append(e)

    thread = threading.Thread(target=reader)
    thread.start()
    try:
        for i in range(2000):
            store.put_installation(docs[i % 2])
    finally:
        done.set()
        thread.join()

    assert failed == []
    assert read and all(doc in docs for doc in read)


def test_a_write_that_fails_leaves_what_was_there_and_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The last step of a write moves a whole file onto the document's path.
    When that step is refused, the document is as it was and the file that
    was to replace it is gone (#1223)."""
    store = AssetStore(tmp_path)
    store.put_installation({"throttle_silence": 10.0})
    before = (tmp_path / "installation.yaml").read_text()

    def refuse(*_: object) -> None:
        raise PermissionError("refused")

    monkeypatch.setattr(os, "replace", refuse)
    with pytest.raises(PermissionError):
        store.put_installation({"throttle_silence": 20.0})
    assert sorted(p.name for p in tmp_path.iterdir()) == ["installation.yaml"]
    assert (tmp_path / "installation.yaml").read_text() == before
