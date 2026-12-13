"""Tests at the drawing seam: the schema, the three derivation passes, and
the refusals (docs/store/DRAWING.md).

The end-to-end proof is the committed railroads: each derives a layout the
validator accepts, with the shape its drawing describes. The rest are
hand-built documents, kept small enough to read as a statement about one pass
each.
"""

from collections import defaultdict
from collections.abc import Callable
from itertools import pairwise
from pathlib import Path
from random import Random
from typing import Any, cast

import pytest
import yaml

from tc49.lib.layout import Layout, Point
from tc49.store import AssetStore
from tc49.store.drawing import BEND, LIBRARY, POSITIONS, Drawing, Use
from tests.store.railroads import RAILROADS, derive, read


def block(length: int = 1000) -> dict[str, Any]:
    return {"kind": "block", "length": length}


def two_blocks(**symbols: Any) -> dict[str, Any]:
    """`west` and `east` capped at their outer ends, plus whatever the test
    wires between them."""
    return {
        "drawing": "d",
        "symbols": {
            "west": block(),
            "east": block(),
            "west_stop": {"kind": "terminal"},
            "east_stop": {"kind": "terminal"},
            **symbols,
        },
        "wires": [["west.A", "west_stop.P"], ["east.B", "east_stop.P"]],
    }


def gap_symbol(*, named: bool = True, connection: str = "gap") -> dict[str, Any]:
    """A turnout that is a junction by itself, its straight road the one way
    between two blocks: its diverging leg is capped by a terminal, wired by
    `gap_wires`."""
    spec: dict[str, Any] = {"kind": "turnout", "connection": connection}
    if named:
        spec["names"] = {"straight": "span"}
    return spec


def gap_wires(toe: str, straight: str, gap: str = "gap") -> list[list[str]]:
    """`gap`'s straight road from `toe` to `straight`, and the terminal that
    caps its diverging leg, which the caller names `<gap>_stop`."""
    return [
        [toe, f"{gap}.toe"],
        [f"{gap}.straight", straight],
        [f"{gap}.diverging", f"{gap}_stop.P"],
    ]


STOP = {"kind": "terminal"}


def flipped(wire: Any) -> Any:
    """A wire with its two pins the other way round, in either written form."""
    if isinstance(wire, dict):
        spec = cast(dict[str, Any], wire)
        return {**spec, "pins": list(reversed(cast(list[Any], spec["pins"])))}
    return list(reversed(cast(list[Any], wire)))


def spanned(**symbols: Any) -> dict[str, Any]:
    doc = two_blocks(gap=gap_symbol(), gap_stop=STOP, **symbols)
    doc["wires"] += gap_wires("west.B", "east.A")
    return doc


# --- the committed drawings ------------------------------------------------


def committed_drawing(name: str) -> Drawing:
    return Drawing.from_document(read(f"{name}.drawing.yaml"))


def committed(name: str) -> Layout:
    """A committed drawing, as the apps read it: derived and validated."""
    return Layout.from_document(derive(read(f"{name}.drawing.yaml")))


@pytest.mark.parametrize("name", RAILROADS)
def test_a_committed_drawing_derives_a_validator_clean_layout(name: str) -> None:
    assert committed(name).name == name


def test_facing_pair_derives_two_blocks_and_the_gap_between_them() -> None:
    layout = committed("facing-pair")
    assert layout.blocks == {"east": 1000, "west": 1000}
    assert layout.connections["gap"].transits == {
        "east_A__west_B": ("east.A", "west.B")
    }
    assert layout.terminal_blocks == frozenset({"west", "east"})


def test_single_track_meet_derives_a_throat_and_a_switch_at_each_end() -> None:
    layout = committed("single-track-meet")
    assert sorted(layout.connections) == [
        "east_switch",
        "east_throat",
        "west_switch",
        "west_throat",
    ]
    assert layout.terminal_blocks == frozenset({"west_1", "west_2", "east_1", "east_2"})
    # Every throat funnels into one block, so nothing here is concurrent.
    assert all(not c.concurrent for c in layout.connections.values())


def test_v0_derives_one_junction_at_station_a_and_three_at_station_c() -> None:
    layout = committed("reversing-loops-v0")
    assert len(layout.blocks) == 14
    # station-C's east end is two throats, not one: blue 1's lead and blue 2's
    # share no track, which is what drawing it from turnouts showed (#58).
    assert sorted(layout.connections) == [
        "station_a",
        "station_c_east_b1",
        "station_c_east_b2",
        "station_c_west",
    ]
    assert sum(len(c.transits) for c in layout.connections.values()) == 29
    assert layout.terminal_blocks == frozenset(
        {"station_a_4", "station_c_4", "station_c_5", "station_c_6", "station_c_7"}
    )
    # A reversing loop's signature: out through one end of a block and back in
    # through the same one (LAYOUT.md).
    at_yellow = layout.transits_at("line_yellow.A")
    assert ("station_a.line_yellow_A__station_a_2_A", "station_a_2.A") in at_yellow
    assert ("station_a.line_yellow_A__station_a_2_B", "station_a_2.B") in at_yellow


def test_station_a_composes_the_concurrency_the_wx310_allows() -> None:
    """#46, from the owner's account on #35. Set straight the WX310 passes two
    trains, one per leg: blue 2 to the A ends while the yellow or blue 1 works
    the B ends. Set crossed it passes one. Nothing in the drawing declares
    that — it is composed from four turnouts and a crossing."""
    station_a = committed("reversing-loops-v0").connections["station_a"]
    # Say it in block ends, the thing the geometry is about, so the assertion
    # holds whatever the transits end up called.
    ends = {name: frozenset(pair) for name, pair in station_a.transits.items()}
    composed = {frozenset((ends[one], ends[two])) for one, two in station_a.concurrent}

    straight = {
        frozenset(
            (
                frozenset((f"station_a_{track}.A", "line_blue_2.B")),
                frozenset((f"station_a_{other}.B", line)),
            )
        )
        for track in (1, 2, 3)
        for other in (1, 2, 3)
        for line in ("line_yellow.A", "line_blue_1.B")
    }
    # The siding is sw39's straight leg alone, so it clears everything that
    # does not reach track 3's B end — including every crossed transit.
    siding = {pair for pair in composed if ends["siding_4"] in pair}
    assert len(siding) == 15
    assert composed - siding == straight


def test_station_c_east_is_two_throats_serving_one_line_each() -> None:
    """#58, settling #35. The netlist's track tiles run blue 1 into sw50 and
    blue 2 into sw49, and the two leads share no track, so the station's east
    end is two connections rather than the one the hand-written layout
    declared. The sidings hang off blue 2's lead, past sw49, not off track 1.

    Said in block ends, which is what the tiles settle; the names are the
    layout's and are asserted separately."""
    layout = committed("reversing-loops-v0")
    b1, b2 = (
        layout.connections["station_c_east_b1"],
        layout.connections["station_c_east_b2"],
    )
    assert {name: frozenset(pair) for name, pair in b1.transits.items()} == {
        "blue_1_2": frozenset(("line_blue_1.A", "station_c_2.B")),
        "blue_1_3": frozenset(("line_blue_1.A", "station_c_3.B")),
    }
    assert {name: frozenset(pair) for name, pair in b2.transits.items()} == {
        "blue_2_1": frozenset(("line_blue_2.A", "station_c_1.B")),
        "siding_5": frozenset(("line_blue_2.A", "station_c_5.A")),
        "siding_4": frozenset(("line_blue_2.A", "station_c_4.A")),
    }
    # Each throat is one turnout's toe, or two in a row, so nothing within
    # either runs together. Across them nothing conflicts at all, which is the
    # point of their being two connections rather than one.
    assert b1.concurrent == frozenset()
    assert b2.concurrent == frozenset()


def test_station_c_west_keeps_its_names_and_gains_the_pairs_its_ladder_allows() -> None:
    """Every transit there is identified by one symbol transit, so the names
    the hand-written layout picked survive being drawn. What is new is the
    concurrency: shunting track 3's sidings shares no switch with the yellow
    reaching track 1 or track 2."""
    station_c_west = committed("reversing-loops-v0").connections["station_c_west"]
    assert sorted(station_c_west.transits) == [
        "siding_6",
        "siding_7",
        "yellow_1",
        "yellow_2",
        "yellow_3",
    ]
    assert station_c_west.concurrent == frozenset(
        frozenset((siding, yellow))
        for siding in ("siding_6", "siding_7")
        for yellow in ("yellow_1", "yellow_2")
    )


# --- pass 1: components give the connections -------------------------------


def test_a_bend_belongs_to_the_connection_it_joins() -> None:
    doc = two_blocks(
        north=block(),
        north_stop={"kind": "terminal"},
        gap={"kind": "turnout", "connection": "gap"},
        bend={"kind": "pin"},
    )
    doc["wires"] += [
        ["west.B", "gap.toe"],
        ["gap.straight", "bend.P"],
        ["bend.P", "east.A"],
        ["gap.diverging", "north.A"],
        ["north.B", "north_stop.P"],
    ]
    derived = derive(doc)
    assert list(derived["connections"]) == ["gap"]
    assert set(derived["connections"]["gap"]["transits"]) == {
        "east_A__west_B",
        "north_A__west_B",
    }


def test_a_junction_of_four_symbols_in_a_chain_stays_one_connection() -> None:
    """station-A's throats are long chains of turnouts, and the union-find that
    groups them has to hold a chain of any length together: a four-turnout
    ladder is the shortest one deep enough to catch a path-compression slip."""
    symbols: dict[str, Any] = {"trunk": block(), "trunk_stop": {"kind": "terminal"}}
    wires = [["trunk.A", "trunk_stop.P"]]
    lead = "trunk.B"
    for track in range(1, 5):
        symbols[f"sw{track}"] = {"kind": "turnout", "connection": "ladder"}
        symbols[f"track{track}"] = block()
        symbols[f"track{track}_stop"] = {"kind": "terminal"}
        wires += [
            [lead, f"sw{track}.toe"],
            [f"sw{track}.straight", f"track{track}.A"],
            [f"track{track}.B", f"track{track}_stop.P"],
        ]
        lead = f"sw{track}.diverging"
    symbols |= {"track5": block(), "track5_stop": {"kind": "terminal"}}
    wires += [[lead, "track5.A"], ["track5.B", "track5_stop.P"]]

    derived = derive({"drawing": "d", "symbols": symbols, "wires": wires})
    assert list(derived["connections"]) == ["ladder"]
    assert len(derived["connections"]["ladder"]["transits"]) == 5


def test_blocks_wired_directly_by_a_nameless_wire_are_refused() -> None:
    """Every movement between blocks is a named transit in a named connection,
    and a bare wire declares neither."""
    doc = two_blocks()
    doc["wires"].append(["west.B", "east.A"])
    with pytest.raises(ValueError, match="connection symbol"):
        derive(doc)


# --- a wire between two blocks is itself the connection --------------------


def joint(*bends: str, named: int = 0, connection: str = "gap") -> dict[str, Any]:
    """`west` and `east` joined through `bends` bend pins, with the wire at
    index `named` carrying the connection's name."""
    doc = two_blocks(**{bend: {"kind": "pin"} for bend in bends})
    pins = ["west.B", *(f"{bend}.P" for bend in bends), "east.A"]
    chain: list[Any] = [list(pair) for pair in pairwise(pins)]
    chain[named] = {"pins": chain[named], "connection": connection}
    doc["wires"] += chain
    return doc


def test_a_named_wire_between_two_blocks_derives_the_connection_it_is() -> None:
    derived = derive(joint())["connections"]
    assert derived == {"gap": {"transits": {"east_A__west_B": ["east.A", "west.B"]}}}


@pytest.mark.parametrize("named", (0, 1, 2))
def test_a_joint_routed_through_bends_takes_its_name_from_any_segment(
    named: int,
) -> None:
    """Routed around a corner the joint is several wires, and which one holds
    the name is a drawing accident, so the whole chain is searched."""
    assert list(derive(joint("b1", "b2", named=named))["connections"]) == ["gap"]


def test_two_names_on_one_joint_are_refused() -> None:
    doc = joint("bend", named=0)
    doc["wires"][-1] = {"pins": doc["wires"][-1], "connection": "other"}
    with pytest.raises(ValueError, match="is named .* one joint takes one name"):
        derive(doc)


def test_a_named_wire_that_joins_no_blocks_is_refused() -> None:
    """The key says this wire is the connection. Inside a junction it is not,
    and the junction's symbols name that."""
    doc = spanned()
    doc["wires"][-1] = {"pins": doc["wires"][-1], "connection": "nope"}
    with pytest.raises(ValueError, match="does not join two blocks"):
        derive(doc)


def reversing_loop() -> dict[str, Any]:
    """`west.B` into a turnout whose straight and diverging legs are joined
    through a bend: a balloon loop with no block on it."""
    doc = two_blocks(
        loop={"kind": "turnout", "connection": "loop"},
        bend={"kind": "pin"},
        east_head={"kind": "terminal"},
    )
    doc["wires"] += [
        ["west.B", "loop.toe"],
        ["loop.straight", "bend.P"],
        ["bend.P", "loop.diverging"],
        ["east.A", "east_head.P"],
    ]
    return doc


def test_a_way_leading_back_into_its_own_end_is_refused() -> None:
    """Leaving a block end and arriving back through it is a reversal, not a
    transit, so the drawing refuses it rather than deriving `west.B` twice."""
    doc = reversing_loop()
    with pytest.raises(ValueError, match="leads back into it"):
        derive(doc)


def test_a_component_with_no_connection_symbol_is_refused() -> None:
    doc = two_blocks(bend={"kind": "pin"})
    doc["wires"] += [["west.B", "bend.P"], ["bend.P", "east.A"]]
    with pytest.raises(ValueError, match="connection symbol"):
        derive(doc)


# --- pass 2: walking symbol transits gives the connection transits ---------


def test_a_junction_derives_one_transit_per_symbol_transit() -> None:
    doc = two_blocks(
        north=block(),
        north_stop={"kind": "terminal"},
        junction={
            "kind": "turnout",
            "connection": "junction",
            "names": {"straight": "through", "diverging": "branch"},
        },
    )
    doc["wires"] += [
        ["west.B", "junction.toe"],
        ["junction.straight", "east.A"],
        ["junction.diverging", "north.A"],
        ["north.B", "north_stop.P"],
    ]
    assert derive(doc)["connections"]["junction"]["transits"] == {
        "branch": ["north.A", "west.B"],
        "through": ["east.A", "west.B"],
    }


def test_a_transit_into_a_terminal_symbol_is_not_derived() -> None:
    doc = two_blocks(
        junction={
            "kind": "turnout",
            "connection": "junction",
            "names": {"straight": "through", "diverging": "branch"},
        },
        siding_stop={"kind": "terminal"},
    )
    doc["wires"] += [
        ["west.B", "junction.toe"],
        ["junction.straight", "east.A"],
        ["junction.diverging", "siding_stop.P"],
    ]
    assert list(derive(doc)["connections"]["junction"]["transits"]) == ["through"]


def test_a_portal_pair_joins_its_wires_and_derives_to_nothing() -> None:
    doc = two_blocks(
        gap=gap_symbol(),
        gap_stop=STOP,
        here={"kind": "portal", "label": "staging"},
        there={"kind": "portal", "label": "staging"},
    )
    doc["wires"] += [*gap_wires("west.B", "here.P"), ["there.P", "east.A"]]
    assert derive(doc)["connections"] == {
        "gap": {"transits": {"span": ["east.A", "west.B"]}}
    }


# --- pass 3: composing symbol concurrency ---------------------------------


def crossover() -> dict[str, Any]:
    """crossover-yard, the railroad whose crossover composes one concurrent
    pair out of four turnouts and a crossing, as a document to change."""
    return read("crossover-yard.drawing.yaml")


# --- the symbol library ---------------------------------------------------


def four_ways(kind: str) -> dict[str, Any]:
    """A crossing or a slip with a terminated block on each of its four
    pins — the smallest drawing that shows what routes the symbol has."""
    doc: dict[str, Any] = {
        "drawing": "d",
        "symbols": {"x": {"kind": kind}},
        "wires": [],
    }
    for name in ("a1", "a2", "b1", "b2"):
        doc["symbols"][name] = block()
        doc["symbols"][f"{name}_stop"] = {"kind": "terminal"}
        doc["wires"] += [[f"{name}.A", f"x.{name}"], [f"{name}.B", f"{name}_stop.P"]]
    return doc


def test_a_turnout_has_two_routes_and_declares_nothing_concurrent() -> None:
    doc = two_blocks(
        north=block(),
        north_stop={"kind": "terminal"},
        points={"kind": "turnout"},
    )
    doc["wires"] += [
        ["west.B", "points.toe"],
        ["points.straight", "east.A"],
        ["points.diverging", "north.A"],
        ["north.B", "north_stop.P"],
    ]
    # Both routes take the toe, so composition leaves them exclusive.
    assert derive(doc)["connections"]["points"] == {
        "transits": {
            "east_A__west_B": ["east.A", "west.B"],
            "north_A__west_B": ["north.A", "west.B"],
        }
    }


@pytest.mark.parametrize(
    "kind, transits",
    [
        ("crossing", [["a1.A", "a2.A"], ["b1.A", "b2.A"]]),
        ("crossing_90", [["a1.A", "a2.A"], ["b1.A", "b2.A"]]),
        ("crossing_90d", [["a1.A", "a2.A"], ["b1.A", "b2.A"]]),
        ("single_slip", [["a1.A", "a2.A"], ["a1.A", "b2.A"], ["b1.A", "b2.A"]]),
        (
            "double_slip",
            [
                ["a1.A", "a2.A"],
                ["a1.A", "b2.A"],
                ["a2.A", "b1.A"],
                ["b1.A", "b2.A"],
            ],
        ),
    ],
)
def test_a_crossing_and_the_slips_are_exclusive(
    kind: str, transits: list[list[str]]
) -> None:
    """Every route through one of these takes the shared frog, so none of the
    pairs composes to concurrent — the derived connection has no `concurrent`
    at all."""
    derived = derive(four_ways(kind))["connections"]["x"]
    assert sorted(derived["transits"].values()) == transits
    assert "concurrent" not in derived


def test_the_scissors_crossover_composes_the_hand_declared_concurrency() -> None:
    """The proof of composition: crossover-yard drawn from four turnouts and
    one crossing derives the four transits the layout declared, and exactly
    the one concurrent pair — the only two ways that share no symbol."""
    crossover = derive(read("crossover-yard.drawing.yaml"))["connections"]["crossover"]
    assert crossover == {
        "transits": {
            "dn_straight": ["dn_e.A", "dn_w.B"],
            "dn_to_up": ["dn_w.B", "up_e.A"],
            "up_straight": ["up_e.A", "up_w.B"],
            "up_to_dn": ["dn_e.A", "up_w.B"],
        },
        "concurrent": [["dn_straight", "up_straight"]],
    }


def test_a_junction_of_several_symbols_takes_the_name_they_declare() -> None:
    doc = two_blocks(
        north=block(),
        north_stop={"kind": "terminal"},
        points={"kind": "turnout", "connection": "throat"},
        bend={"kind": "turnout", "connection": "throat"},
        bend_stop={"kind": "terminal"},
    )
    doc["wires"] += [
        ["west.B", "points.toe"],
        ["points.straight", "east.A"],
        ["points.diverging", "bend.toe"],
        ["bend.straight", "north.A"],
        ["bend.diverging", "bend_stop.P"],
        ["north.B", "north_stop.P"],
    ]
    assert list(derive(doc)["connections"]) == ["throat"]


def test_an_unnamed_junction_of_several_symbols_is_refused() -> None:
    doc = two_blocks(one={"kind": "turnout"}, two={"kind": "turnout"})
    doc["symbols"]["one_stop"] = {"kind": "terminal"}
    doc["symbols"]["two_stop"] = {"kind": "terminal"}
    doc["wires"] += [
        ["west.B", "one.toe"],
        ["one.straight", "two.toe"],
        ["one.diverging", "one_stop.P"],
        ["two.straight", "east.A"],
        ["two.diverging", "two_stop.P"],
    ]
    with pytest.raises(ValueError, match="is unnamed"):
        derive(doc)


def test_symbols_of_one_junction_disagreeing_on_its_name_are_refused() -> None:
    doc = two_blocks(
        gap=gap_symbol(connection="west_end"),
        gap_stop=STOP,
        other=gap_symbol(named=False, connection="east_end"),
        other_stop=STOP,
    )
    doc["wires"] += [
        *gap_wires("west.B", "other.toe"),
        ["other.straight", "east.A"],
        ["other.diverging", "other_stop.P"],
    ]
    with pytest.raises(ValueError, match="are one connection"):
        derive(doc)


def test_two_junctions_taking_the_same_name_are_refused() -> None:
    doc = two_blocks(
        middle=block(),
        west_gap=gap_symbol(named=False, connection="join"),
        west_gap_stop=STOP,
        east_gap=gap_symbol(named=False, connection="join"),
        east_gap_stop=STOP,
    )
    doc["wires"] += [
        *gap_wires("west.B", "middle.A", "west_gap"),
        *gap_wires("middle.B", "east.A", "east_gap"),
    ]
    with pytest.raises(ValueError, match="two junctions are named 'join'"):
        derive(doc)


# --- explain: the way a transit takes, and what excludes it ---------------


def explain(doc: dict[str, Any]) -> dict[str, Any]:
    return Drawing.from_document(doc).explain()


def test_a_transit_reports_the_way_it_takes() -> None:
    """Symbol by symbol and leg by leg, which is what lights a route on the
    canvas."""
    doc = two_blocks(
        north=block(),
        north_stop={"kind": "terminal"},
        points={"kind": "turnout"},
    )
    doc["wires"] += [
        ["west.B", "points.toe"],
        ["points.straight", "east.A"],
        ["points.diverging", "north.A"],
        ["north.B", "north_stop.P"],
    ]
    transits = explain(doc)["connections"]["points"]["transits"]
    assert transits["east_A__west_B"] == {
        "ends": ["east.A", "west.B"],
        "way": [["points", "straight"]],
    }
    assert transits["north_A__west_B"]["way"] == [["points", "diverging"]]


def test_an_exclusion_names_the_symbol_that_causes_it() -> None:
    """The claim DRAWING.md makes about composition, said out loud: a
    turnout's two ways share its toe."""
    doc = two_blocks(
        north=block(),
        north_stop={"kind": "terminal"},
        points={"kind": "turnout"},
    )
    doc["wires"] += [
        ["west.B", "points.toe"],
        ["points.straight", "east.A"],
        ["points.diverging", "north.A"],
        ["north.B", "north_stop.P"],
    ]
    assert explain(doc)["connections"]["points"]["exclusive"] == [
        {"transits": ["east_A__west_B", "north_A__west_B"], "shared": ["points"]}
    ]


def test_transits_that_run_together_are_not_listed_as_exclusive() -> None:
    """Concurrency is the layout's to report; explain says only what stops a
    pair, so a declared-concurrent pair says nothing."""
    excluded = explain(crossover())["connections"]["crossover"]["exclusive"]
    assert ["dn_straight", "up_straight"] not in [pair["transits"] for pair in excluded]
    assert {
        "transits": ["dn_straight", "dn_to_up"],
        "shared": ["dn_w_points"],
    } in excluded


def test_the_scissors_crossover_says_which_frog_excludes_a_pair() -> None:
    """`crossover-yard` drawn from real symbols: the two crossing moves are
    exclusive because both take the diamond, which is the composition
    argument DRAWING.md rests on."""
    crossing = committed_drawing("crossover-yard").explain()["connections"]["crossover"]
    excluded = {
        tuple(pair["transits"]): pair["shared"] for pair in crossing["exclusive"]
    }
    assert "diamond" in excluded[("dn_to_up", "up_to_dn")]
    assert ("dn_straight", "up_straight") not in excluded


def test_station_a_says_the_wx310_is_what_a_crossed_pair_shares() -> None:
    station_a = committed_drawing("reversing-loops-v0").explain()["connections"][
        "station_a"
    ]
    shared = {
        symbol
        for pair in station_a["exclusive"]
        for symbol in pair["shared"]
        if "line_blue_2" in str(pair["transits"])
    }
    assert "sw16" in shared


def test_explain_refuses_what_derivation_refuses() -> None:
    doc = two_blocks()
    doc["wires"].append(["west.B", "east.A"])
    with pytest.raises(ValueError, match="connection symbol"):
        explain(doc)


# --- a block end carries the signal standing at it -------------------------


def signalled(**signals: str) -> dict[str, Any]:
    """`spanned`, with the signals the test puts on `west`."""
    doc = spanned()
    doc["symbols"]["west"] = {**block(), "signals": signals}
    return doc


def test_a_drawing_that_signals_nothing_derives_blocks_of_length_alone() -> None:
    """The whole of the compatibility claim: an unsignalled drawing derives
    the document it derived before a block end could carry a signal."""
    assert derive(spanned())["blocks"] == {
        "east": {"length": 1000},
        "west": {"length": 1000},
    }


@pytest.mark.parametrize("name", RAILROADS)
def test_a_committed_drawing_signals_no_end_and_says_nothing_about_it(
    name: str,
) -> None:
    assert all(
        list(spec) == ["length"]
        for spec in derive(read(f"{name}.drawing.yaml"))["blocks"].values()
    )


def test_a_block_signalling_one_end_derives_the_one_signal() -> None:
    assert derive(signalled(B="41"))["blocks"]["west"] == {
        "length": 1000,
        "signals": {"B": "41"},
    }


def test_a_block_signalling_both_ends_derives_both_in_end_order() -> None:
    derived = derive(signalled(B="41", A="40"))["blocks"]["west"]
    assert derived == {"length": 1000, "signals": {"A": "40", "B": "41"}}
    # Canonical order, so the file's order cannot move a byte of the layout.
    assert list(derived["signals"]) == ["A", "B"]


def test_the_derived_signals_reach_the_layout_the_apps_read() -> None:
    layout = Layout.from_document(derive(signalled(A="40")))
    assert layout.signal_at == {"west.A": "40"}


def test_a_signal_at_an_end_no_block_has_is_refused_naming_the_block() -> None:
    with pytest.raises(ValueError, match="symbol 'west': signals names 'C'"):
        Drawing.from_document(signalled(C="42"))


def test_a_signal_keyed_by_the_lowercase_end_letter_is_refused() -> None:
    """A block's ends are `A` and `B` everywhere — in the wires, in a facing,
    in every end on the bus — so a second spelling of one is a misspelling."""
    with pytest.raises(ValueError, match="signals names 'a'"):
        Drawing.from_document(signalled(a="40"))


def test_two_ends_sharing_a_signal_address_load_and_derive() -> None:
    """Two signals on one address show one aspect together, the way two points
    on one address move together. Nothing asks addresses to be unique."""
    doc = signalled(A="40", B="40")
    assert derive(doc)["blocks"]["west"]["signals"] == {
        "A": "40",
        "B": "40",
    }


def test_a_signal_address_is_taken_as_written_and_never_checked() -> None:
    """What a physical signal answers to is knowledge the drawing cannot hold,
    so an address is a plain string here as a point's is (ADR-0022)."""
    drawing = Drawing.from_document(signalled(A="jmri/LS3"))
    assert drawing.symbols["west"].signals == {"A": "jmri/LS3"}


def test_signalling_an_end_moves_nothing_else_in_the_layout() -> None:
    signals = derive(signalled(A="40", B="41"))
    plain = derive(spanned())
    assert signals["connections"] == plain["connections"]
    assert signals["blocks"]["east"] == plain["blocks"]["east"]


# --- a block carries no stopping distance ----------------------------------


def test_a_block_carrying_a_stopping_distance_is_refused() -> None:
    """`stopping` is no field of a block (#1652): it is refused, naming the
    block, as any other unknown field is. No drawing is rewritten."""
    doc = spanned()
    doc["symbols"]["west"] = {**block(), "stopping": {"B": 40}}
    with pytest.raises(
        ValueError, match=r"symbol 'west': unknown key\(s\) \['stopping'\]"
    ):
        Drawing.from_document(doc)


def test_a_derived_layout_gives_no_block_a_stopping_distance() -> None:
    doc = spanned()
    doc["symbols"]["west"]["signals"] = {"B": "41"}
    assert all("stopping" not in spec for spec in derive(doc)["blocks"].values())


# --- a block carries its passing speed, stopping speed and stop position ---


def paced(**fields: Any) -> dict[str, Any]:
    """`spanned`, with the block speeds and stop position the test puts on
    `west`."""
    doc = spanned()
    doc["symbols"]["west"] = {**block(), **fields}
    return doc


def test_a_block_derives_its_passing_and_stopping_speed_and_stop_position() -> None:
    doc = paced(passing_speed=60, stopping_speed=25.5, stop_position="centered")
    assert derive(doc)["blocks"]["west"] == {
        "length": 1000,
        "passing_speed": 60,
        "stopping_speed": 25.5,
        "stop_position": "centered",
    }


def test_a_block_that_gives_no_speed_or_stop_position_derives_none() -> None:
    derived = derive(spanned())["blocks"]["west"]
    assert not {"passing_speed", "stopping_speed", "stop_position"} & set(derived)


def test_a_stop_position_written_far_is_carried_as_written() -> None:
    assert derive(paced(stop_position="far"))["blocks"]["west"] == {
        "length": 1000,
        "stop_position": "far",
    }


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("passing_speed", 0),
        ("passing_speed", 501),
        ("stopping_speed", "40"),
        ("stopping_speed", True),
        ("stop_position", "middle"),
    ],
)
def test_a_bad_block_speed_or_stop_position_is_refused_naming_the_block(
    key: str, value: Any
) -> None:
    with pytest.raises(ValueError, match=f"symbol 'west': {key} must be"):
        Drawing.from_document(paced(**{key: value}))


def test_the_derived_block_speeds_reach_the_layout_the_apps_read() -> None:
    doc = paced(passing_speed=60, stopping_speed=20, stop_position="centered")
    layout = Layout.from_document(derive(doc))
    assert layout.passing_speed == {"west": 60.0}
    assert layout.stopping_speed == {"west": 20.0}
    assert layout.stop_position == {"west": "centered"}


# --- a block end carries the name its sensor's hardware knows it by --------


def watched(**sensors: str) -> dict[str, Any]:
    """`spanned`, with the sensor addresses the test puts on `west`."""
    doc = spanned()
    doc["symbols"]["west"] = {**block(), "sensors": sensors}
    return doc


def sensors(doc: dict[str, Any], symbol: str = "west") -> dict[str, str]:
    return Drawing.from_document(doc).symbols[symbol].sensors


def test_a_block_saying_nothing_is_watched_at_both_ends_by_the_topic_s_name() -> None:
    """The default, and the whole of the compatibility claim: a drawing
    written before a sensor could be named reads as the string the topic uses
    (ADR-0063)."""
    assert sensors(spanned()) == {"A": "west.A", "B": "west.B"}


@pytest.mark.parametrize("name", RAILROADS)
def test_a_committed_drawing_names_no_sensor_and_derives_what_it_did(
    name: str,
) -> None:
    doc = read(f"{name}.drawing.yaml")
    blocks = {
        symbol
        for symbol, spec in cast(dict[str, Any], doc["symbols"]).items()
        if spec.get("kind") == "block"
    }
    assert blocks
    assert all(
        sensors(doc, symbol) == {end: f"{symbol}.{end}" for end in ("A", "B")}
        for symbol in blocks
    )


def test_a_named_sensor_is_answered_for_and_the_other_end_keeps_the_default() -> None:
    """A system that names its own sensors names one end and not the other as
    readily as both, and the end it does not name is not thereby unwatched."""
    assert sensors(watched(A="LS12")) == {"A": "LS12", "B": "west.B"}


def test_a_sensor_address_is_taken_as_written_and_never_checked() -> None:
    """What the hardware knows a sensor by is knowledge the drawing cannot
    hold, so it is a plain string here as a point's address is (ADR-0022)."""
    assert sensors(watched(A="jmri/LS3", B="17"))["A"] == "jmri/LS3"


def test_a_sensor_at_an_end_no_block_has_is_refused_naming_the_block() -> None:
    with pytest.raises(ValueError, match="symbol 'west': sensors names 'C'"):
        Drawing.from_document(watched(C="LS12"))


def test_a_sensor_keyed_by_the_lowercase_end_letter_is_refused() -> None:
    """A block's ends are `A` and `B` everywhere, so a second spelling of one
    is a misspelling, as it is for a signal."""
    with pytest.raises(ValueError, match="sensors names 'a'"):
        Drawing.from_document(watched(a="LS12"))


def test_naming_a_sensor_moves_nothing_in_the_layout() -> None:
    """A hardware address does not reach the derived layout, exactly as a
    point's does not: what publishes `tc49/layout/sensor` reads the drawing."""
    assert derive(watched(A="LS12", B="LS13")) == derive(spanned())


# --- review: everything the editor draws that is not in the document ------


def test_a_complete_drawing_reviews_clean() -> None:
    review = Drawing.from_document(spanned()).review()
    assert review["red_pins"] == []
    assert review["refused"] is None
    assert review["layout"]["connections"]["gap"]["transits"]
    assert review["explain"]["connections"]["gap"]["transits"]


def test_a_dangling_pin_is_red_and_the_layout_is_refused() -> None:
    """Work in progress: the editor still draws it, derivation still says no,
    and the front end works neither out for itself."""
    doc = two_blocks(points={"kind": "turnout"})
    doc["wires"] += [["west.B", "points.toe"], ["points.straight", "east.A"]]
    review = Drawing.from_document(doc).review()
    assert review["red_pins"] == ["points.diverging"]
    assert review["layout"] is None and review["explain"] is None
    assert "points.diverging" in review["refused"]


# --- review: points that share an address move together ---------------------


def ganged_in_series() -> dict[str, Any]:
    """One way crossing two points on the same address, one lying straight and
    the other diverging. No accessory output can do that."""
    doc = two_blocks(
        swa={"kind": "turnout", "addr": "1", "connection": "throat"},
        swb={"kind": "turnout", "addr": "1", "connection": "throat"},
        swa_stop={"kind": "terminal"},
        swb_stop={"kind": "terminal"},
    )
    doc["wires"] += [
        ["west.B", "swa.toe"],
        ["swa.straight", "swb.toe"],
        ["swa.diverging", "swa_stop.P"],
        ["swb.diverging", "east.A"],
        ["swb.straight", "swb_stop.P"],
    ]
    return doc


def ganged_across_concurrent() -> dict[str, Any]:
    """Two ways that may run at once, each crossing a point on address
    `1`, one straight and one diverging."""
    doc = crossover()
    for name, leg, spare in (
        ("up", "straight", "diverging"),
        ("dn", "diverging", "straight"),
    ):
        points = f"sw{name}"
        doc["symbols"][points] = {
            "kind": "turnout",
            "addr": "1",
            "connection": "crossover",
        }
        doc["symbols"][f"{points}_stop"] = {"kind": "terminal"}
        doc["wires"].remove([f"{name}_w.B", f"{name}_w_points.toe"])
        doc["wires"] += [
            [f"{name}_w.B", f"{points}.toe"],
            [f"{points}.{leg}", f"{name}_w_points.toe"],
            [f"{points}.{spare}", f"{points}_stop.P"],
        ]
    return doc


def test_points_on_one_address_at_odds_in_one_way_are_a_fault() -> None:
    faults = Drawing.from_document(ganged_in_series()).review()["motor_faults"]
    assert [(f["addr"], f["positions"]) for f in faults] == [
        ("1", {"closed": ["swa"], "thrown": ["swb"]})
    ]
    assert len(faults[0]["transits"]) == 1


def test_points_on_one_address_at_odds_across_concurrent_ways_are_a_fault() -> None:
    """Each way is throwable alone; the pair is not, and only the pair is the
    fault. Declared concurrent is a promise two trains may hold it at once."""
    faults = Drawing.from_document(ganged_across_concurrent()).review()["motor_faults"]
    assert [(f["addr"], f["transits"]) for f in faults] == [
        ("1", ["dn_straight", "up_straight"])
    ]


def test_points_on_one_address_agreeing_are_no_fault() -> None:
    doc = ganged_in_series()
    doc["wires"].remove(["swb.diverging", "east.A"])
    doc["wires"].remove(["swb.straight", "swb_stop.P"])
    doc["wires"] += [["swb.straight", "east.A"], ["swb.diverging", "swb_stop.P"]]
    assert Drawing.from_document(doc).review()["motor_faults"] == []


@pytest.mark.parametrize("name", RAILROADS)
def test_a_committed_drawing_can_be_thrown(name: str) -> None:
    """reversing-loops is the one that gangs points: `5` moves sw1 and sw2, `1`
    moves sw6 through sw9, which is what the hardware needs and why that throat
    has fewer usable ways than its geometry suggests."""
    assert committed_drawing(name).review()["motor_faults"] == []


def test_a_bend_short_of_its_second_wire_is_red() -> None:
    doc = two_blocks(bend={"kind": "pin"})
    doc["wires"].append(["west.B", "bend.P"])
    assert Drawing.from_document(doc).review()["red_pins"] == ["bend.P", "east.A"]


def test_junctions_are_the_symbols_that_form_them_and_the_name_they_take() -> None:
    """What the editor tints as one region, computed the way derivation
    computes it rather than a second time in TypeScript, and named so the
    region can be matched to its connection without deriving anything."""
    junctions = committed_drawing("crossover-yard").review()["junctions"]
    assert {
        "name": "crossover",
        "names": ["crossover"],
        "symbols": [
            "diamond",
            "dn_e_points",
            "dn_w_points",
            "up_e_points",
            "up_w_points",
        ],
    } in junctions
    assert sorted(j["name"] for j in junctions) == [
        "crossover",
        "east_ladder",
        "west_ladder",
    ]


def test_a_terminal_is_not_a_junction() -> None:
    """Every non-block symbol is a component of its own, but a terminal
    declares no transit and derives no connection, so tinting it as a region
    would say something untrue."""
    junctions = committed_drawing("reversing-loops-v0").review()["junctions"]
    tinted = {symbol for junction in junctions for symbol in junction["symbols"]}
    assert not [symbol for symbol in tinted if symbol.endswith("_stop")]
    assert sorted(j["name"] for j in junctions) == [
        "station_a",
        "station_c_east_b1",
        "station_c_east_b2",
        "station_c_west",
    ]


def test_a_joint_is_reported_with_the_wires_that_may_carry_its_name() -> None:
    """The editor mints the name a bare wire between two blocks needs, so it
    has to be told which wires want one. Working that out means walking the
    drawing, which is what the front end does not do."""
    assert Drawing.from_document(joint("b1", "b2", named=1)).joints() == [
        {
            "ends": ["east.A", "west.B"],
            "wires": [["b1.P", "west.B"], ["b1.P", "b2.P"], ["b2.P", "east.A"]],
            "name": "gap",
            "names": ["gap"],
        }
    ]


def test_a_joint_nobody_has_named_is_reported_without_a_name() -> None:
    """The normal state a moment after the wire is drawn, and the case the
    editor answers by minting."""
    doc = joint()
    doc["wires"][-1] = doc["wires"][-1]["pins"]
    joints = Drawing.from_document(doc).joints()
    assert [(j["name"], j["names"]) for j in joints] == [(None, [])]
    assert joints[0]["wires"] == [["east.A", "west.B"]]


def test_a_joint_named_twice_is_told_apart_from_one_named_not_at_all() -> None:
    """Deriving either is refused; reviewing is not, because the editor draws
    the drawing that caused the refusal. The editor mints a name for the one
    and leaves the other alone, so the two cases have to be distinguishable."""
    doc = joint("bend", named=0)
    doc["wires"][-1] = {"pins": doc["wires"][-1], "connection": "other"}
    twice = Drawing.from_document(doc).joints()
    assert [(j["name"], j["names"]) for j in twice] == [(None, ["gap", "other"])]


def test_a_way_through_a_junction_is_not_a_joint() -> None:
    """A junction's symbols name their connection, so those wires must not be
    offered a name of their own."""
    assert Drawing.from_document(spanned()).joints() == []
    assert committed_drawing("crossover-yard").joints() == []


# --- the wire rule, proven exact -------------------------------------------


Wire = tuple[str, str]  # a wire, as the sorted pair of pins naming it
Edge = tuple[str, Wire | None, Use | None]


def hops(drawing: Drawing, ends: tuple[str, str], used: tuple[Use, ...]) -> set[Wire]:
    """The wires a way is actually drawn over, found by re-walking it pin by
    pin rather than by asking the rule.

    Derivation records a way as its two block ends and the symbol legs it
    took, and keeps no wires; the hops are recovered by walking the pin graph
    — wires, the leg of each symbol the way crosses, and the pairing a portal
    wears — for the one simple path between the ends that crosses exactly
    those legs. A pairing joins two pins and is not a wire, so it carries no
    key and contributes none.

    A second algorithm on purpose. Comparing the rule against a copy of
    itself would prove nothing about either.
    """
    joins: dict[str, list[Edge]] = defaultdict(list)
    for wire in drawing.wires:
        key = cast(Wire, tuple(sorted(wire)))
        joins[wire[0]].append((wire[1], key, None))
        joins[wire[1]].append((wire[0], key, None))
    for symbol, leg in used:
        if not leg:
            continue  # a joiner takes no leg of its own; it is passed through
        a, b = drawing.symbols[symbol].transits[leg]
        joins[f"{symbol}.{a}"].append((f"{symbol}.{b}", None, (symbol, leg)))
        joins[f"{symbol}.{b}"].append((f"{symbol}.{a}", None, (symbol, leg)))
    portals = [name for name, _ in used if drawing.symbols[name].kind == "portal"]
    for one in portals:
        for two in portals:
            if one != two and drawing.symbols[one].label == drawing.symbols[two].label:
                joins[f"{one}.P"].append((f"{two}.P", None, None))

    walked: list[frozenset[Wire]] = []

    def step(
        node: str,
        seen: frozenset[str],
        wires: frozenset[Wire],
        crossed: frozenset[Use],
    ) -> None:
        name = node.partition(".")[0]
        kind = drawing.symbols[name].kind
        if kind == "block" and node != ends[0]:
            if node == ends[1] and crossed == frozenset(used):
                walked.append(wires)
            return  # any other block end stops the way, as the walk does
        if kind in {BEND, "portal"}:
            crossed |= {(name, "")}
        for other, wire, use in joins[node]:
            if other in seen:
                continue
            step(
                other,
                seen | {other},
                wires if wire is None else wires | {wire},
                crossed if use is None else crossed | {use},
            )

    step(ends[0], frozenset({ends[0]}), frozenset(), frozenset())
    assert len(walked) == 1, f"{ends} through {used} walks {len(walked)} ways"
    return set(walked[0])


def ways(drawing: Drawing) -> list[tuple[tuple[str, str], tuple[Use, ...]]]:
    """Every way of a drawing, as the explanation states it."""
    return [
        (
            cast(tuple[str, str], tuple(transit["ends"])),
            tuple(cast(Use, tuple(use)) for use in transit["way"]),
        )
        for connection in drawing.explain()["connections"].values()
        for transit in connection["transits"].values()
    ]


@pytest.mark.parametrize("name", RAILROADS)
def test_the_wire_rule_is_exact_on_every_way_of_every_railroad(name: str) -> None:
    """The rule that decides which wires a way is drawn over holds no more and
    no less than the hops the walk takes.

    The rule is cheap — a subset test per wire — and the front end transcribes
    it to light a committed route and a chosen transit (#140, #142). It could
    in theory over-light: a wire between two pins of one crossed symbol is in
    the set whether the way runs over it or not. This says the case does not
    arise on any drawing that exists, in the store, where the rule lives,
    rather than in a browser painting a route over a wire no train will take.
    """
    drawing = committed_drawing(name)
    walked = ways(drawing)
    assert walked, f"{name} has no ways to check"
    for ends, used in walked:
        assert set(drawing.wires_on(ends, used)) == hops(drawing, ends, used)


def portal_joint() -> dict[str, Any]:
    """`west` and `east` joined by a wire each into a portal pair: one joint,
    crossing the canvas rather than a corner. The pairing joins the two
    portals and is not a wire, so the chain is two."""
    doc = two_blocks(
        here={"kind": "portal", "label": "hop"},
        there={"kind": "portal", "label": "hop"},
    )
    doc["wires"] += [
        {"pins": ["west.B", "here.P"], "connection": "gap"},
        ["there.P", "east.A"],
    ]
    return doc


def test_the_wire_rule_is_exact_on_the_shapes_no_railroad_is_drawn_with() -> None:
    """A joint chained through bend pins, and a joint whose chain crosses a
    portal pair. Neither is on a committed railroad — the parametrised test
    above covers what is — and both are exactly the shapes the front end's
    copy of the rule has to get right, a joint lighting nothing at all today.
    """
    for doc in (joint("b1", "b2"), portal_joint()):
        drawing = Drawing.from_document(doc)
        for ends, used in ways(drawing):
            assert set(drawing.wires_on(ends, used)) == hops(drawing, ends, used)


def test_a_joint_through_a_portal_pair_is_the_two_wires_and_not_the_pairing() -> None:
    """The pairing is how a joint's chain crosses the canvas, not a wire on
    it (GLOSSARY.md), so nothing downstream has one to draw."""
    assert Drawing.from_document(portal_joint()).joints() == [
        {
            "ends": ["east.A", "west.B"],
            "wires": [["here.P", "west.B"], ["east.A", "there.P"]],
            "name": "gap",
            "names": ["gap"],
        }
    ]


def with_portals(*labels: str) -> dict[str, Any]:
    """A drawing that derives, plus a portal per label wired to a terminal of
    its own — so nothing here is a red pin and the only thing wrong is what
    the labels do or do not pair."""
    doc = spanned()
    for i, label in enumerate(labels):
        doc["symbols"][f"p{i}"] = {"kind": "portal", "label": label}
        doc["symbols"][f"p{i}_stop"] = {"kind": "terminal"}
        doc["wires"].append([f"p{i}.P", f"p{i}_stop.P"])
    return doc


def test_a_label_no_second_portal_wears_is_reported_with_the_portal() -> None:
    """The refusal names one label and stops, so two lone portals used to
    report one and reveal the next on the fix. The finding names them all."""
    review = Drawing.from_document(with_portals("staging", "hidden")).review()
    assert review["unpaired_portals"] == [
        {"label": "hidden", "portals": ["p1"]},
        {"label": "staging", "portals": ["p0"]},
    ]


def test_a_label_three_portals_wear_is_reported_the_same_way() -> None:
    """Both halves of "a label pairs exactly two" are one finding: a third
    mouth is no more a pair than a lone one, and derivation refuses both."""
    doc = with_portals("staging", "staging", "staging")
    assert Drawing.from_document(doc).review()["unpaired_portals"] == [
        {"label": "staging", "portals": ["p0", "p1", "p2"]}
    ]


def test_a_drawing_whose_labels_all_pair_reports_no_unpaired_portal() -> None:
    doc = two_blocks(
        gap=gap_symbol(),
        gap_stop=STOP,
        here={"kind": "portal", "label": "staging"},
        there={"kind": "portal", "label": "staging"},
    )
    doc["wires"] += [*gap_wires("west.B", "here.P"), ["there.P", "east.A"]]
    review = Drawing.from_document(doc).review()
    assert review["unpaired_portals"] == []
    assert review["refused"] is None


def test_an_unpaired_label_is_reported_beside_the_rest_of_the_review() -> None:
    """The finding is one of several: reviewing a drawing that will not derive
    still answers with its red pins, its junctions and its joints, and the
    refusal stays a refusal — this changes what is reported, not what
    derives."""
    doc = with_portals("staging")
    doc["symbols"]["north"] = block()
    doc["symbols"]["points"] = {"kind": "turnout", "connection": "throat"}
    doc["wires"][1] = {"pins": ["east.B", "north.A"], "connection": "hop"}
    doc["wires"].append(["north.B", "east_stop.P"])
    review = Drawing.from_document(doc).review()
    assert [f["label"] for f in review["unpaired_portals"]] == ["staging"]
    assert review["red_pins"] == ["points.diverging", "points.straight", "points.toe"]
    assert [j["name"] for j in review["junctions"]] == ["gap", "throat"]
    assert [j["name"] for j in review["joints"]] == ["hop"]
    assert review["layout"] is None and review["refused"] is not None


@pytest.mark.parametrize("name", RAILROADS)
def test_review_answers_however_damaged_the_drawing_is(name: str) -> None:
    """The editor reviews on every edit, so a half-finished drawing has to come
    back with an answer rather than an exception. Symbols and wires are removed
    at random: a schema error is the loader's to raise, but anything that loads
    must review."""
    rng = Random(49)
    base = read(f"{name}.drawing.yaml")
    for _ in range(200):
        doc = yaml.safe_load(yaml.safe_dump(base))
        for _ in range(rng.randint(1, 4)):
            if rng.random() < 0.5 and doc["symbols"]:
                del doc["symbols"][rng.choice(list(doc["symbols"]))]
            elif doc["wires"]:
                doc["wires"].pop(rng.randrange(len(doc["wires"])))
        try:
            drawing = Drawing.from_document(doc)
        except (ValueError, TypeError):
            continue  # a schema error, which the server answers as a 400
        review = drawing.review()
        assert isinstance(review["red_pins"], list)
        assert (review["layout"] is None) == (review["refused"] is not None)


def test_junctions_are_reported_even_when_the_drawing_will_not_derive() -> None:
    doc = two_blocks(points={"kind": "turnout"})
    doc["wires"] += [["west.B", "points.toe"], ["points.straight", "east.A"]]
    review = Drawing.from_document(doc).review()
    assert review["junctions"] == [
        {"name": "points", "names": [], "symbols": ["points"]}
    ]
    assert review["refused"] is not None


def test_a_junction_the_drawing_has_not_named_reports_no_name() -> None:
    """Two turnouts wired together and neither writing `connection` is a
    refusal at derivation. The region is still there to be tinted and named,
    so it comes back with a null name rather than an exception."""
    doc = two_blocks(
        north=block(),
        north_stop={"kind": "terminal"},
        south=block(),
        south_stop={"kind": "terminal"},
        one={"kind": "turnout"},
        two={"kind": "turnout"},
    )
    doc["wires"] += [
        ["west.B", "one.toe"],
        ["one.straight", "two.toe"],
        ["one.diverging", "north.A"],
        ["north.B", "north_stop.P"],
        ["two.straight", "east.A"],
        ["two.diverging", "south.A"],
        ["south.B", "south_stop.P"],
    ]
    review = Drawing.from_document(doc).review()
    assert review["junctions"] == [
        {"name": None, "names": [], "symbols": ["one", "two"]}
    ]
    assert "unnamed" in review["refused"]

    # Named twice instead of not at all: the same null name, and the names
    # someone typed, which is what stops the editor minting over them.
    doc["symbols"]["one"]["connection"] = "station_a"
    doc["symbols"]["two"]["connection"] = "station_c"
    review = Drawing.from_document(doc).review()
    assert review["junctions"] == [
        {"name": None, "names": ["station_a", "station_c"], "symbols": ["one", "two"]}
    ]


def test_a_way_looping_back_into_its_block_is_the_offending_way() -> None:
    """The refusal is a statement about a route, and a sentence beside the
    drawing cannot point at one (ADR-0024). The walk that failed is what the
    editor lights, in the shape `explain` gives a transit's way, so the canvas
    lights it with the machinery the netlist pane already uses."""
    review = Drawing.from_document(reversing_loop()).review()
    assert review["refused"] is not None
    assert review["offending"] == [
        {
            "ends": ["west.B", "west.B"],
            "way": [["loop", "straight"], ["bend", ""], ["loop", "diverging"]],
        }
    ]


def passing_loop() -> dict[str, Any]:
    """`west` and `east` joined by two roads between a turnout at each end,
    with no block on either: two ways between one pair of block ends."""
    doc = two_blocks(
        west_points={"kind": "turnout", "connection": "gap"},
        east_points={"kind": "turnout", "connection": "gap"},
    )
    doc["wires"] += [
        ["west.B", "west_points.toe"],
        ["west_points.straight", "east_points.straight"],
        ["west_points.diverging", "east_points.diverging"],
        ["east_points.toe", "east.A"],
    ]
    return doc


def test_two_transits_deriving_one_name_come_back_as_both_ways() -> None:
    """Two paths joining one pair of block ends: neither is the offender, so
    both light."""
    review = Drawing.from_document(passing_loop()).review()
    assert "two transits named" in review["refused"]
    assert review["offending"] == [
        {
            "ends": ["east.A", "west.B"],
            "way": [["east_points", "straight"], ["west_points", "straight"]],
        },
        {
            "ends": ["east.A", "west.B"],
            "way": [["east_points", "diverging"], ["west_points", "diverging"]],
        },
    ]


def test_a_refusal_that_is_not_about_a_way_offends_no_way() -> None:
    """A dangling pin is a mark on the pin, not a route, so there is nothing
    here to light and nothing raised in working that out."""
    doc = two_blocks(points={"kind": "turnout"})
    doc["wires"] += [["west.B", "points.toe"], ["points.straight", "east.A"]]
    review = Drawing.from_document(doc).review()
    assert review["refused"] is not None
    assert review["offending"] == []


def test_a_drawing_that_derives_offends_no_way() -> None:
    assert Drawing.from_document(spanned()).review()["offending"] == []


# --- names and determinism ------------------------------------------------


def test_unnamed_transits_take_a_name_derived_from_their_block_ends() -> None:
    doc = two_blocks(gap=gap_symbol(named=False), gap_stop=STOP)
    doc["wires"] += gap_wires("west.B", "east.A")
    assert list(derive(doc)["connections"]["gap"]["transits"]) == ["east_A__west_B"]


def test_a_named_symbol_transit_overrides_the_derived_name() -> None:
    assert list(derive(spanned())["connections"]["gap"]["transits"]) == ["span"]


def test_derived_names_do_not_depend_on_drawing_order_or_pin_ids() -> None:
    doc = two_blocks(gap=gap_symbol(named=False), gap_stop=STOP)
    doc["wires"] += gap_wires("west.B", "east.A")

    # The turnout the other way round: its toe now faces east.
    shuffled = two_blocks(gap=gap_symbol(named=False), gap_stop=STOP)
    shuffled["symbols"] = dict(reversed(list(shuffled["symbols"].items())))
    shuffled["wires"] = [
        flipped(wire) for wire in gap_wires("east.A", "west.B")
    ] + list(reversed(shuffled["wires"]))

    assert yaml.safe_dump(derive(doc), sort_keys=False) == yaml.safe_dump(
        derive(shuffled), sort_keys=False
    )


@pytest.mark.parametrize("name", RAILROADS)
def test_the_derived_layout_survives_a_drawing_file_reorder(name: str) -> None:
    """Symbol and wire order is drawing-file bookkeeping, and a symbol carries
    no position at all, so neither can move a byte of the derived layout. Every
    railroad, since order-sensitivity shows up first in the biggest component:
    `reversing-loops`'s station-A is a chain a dozen symbols long."""
    doc = read(f"{name}.drawing.yaml")
    shuffled = {
        **doc,
        "symbols": dict(reversed(list(doc["symbols"].items()))),
        "wires": [flipped(wire) for wire in reversed(doc["wires"])],
    }
    assert yaml.safe_dump(derive(shuffled), sort_keys=False) == yaml.safe_dump(
        derive(doc), sort_keys=False
    )


def test_the_derived_layout_has_canonical_key_order() -> None:
    doc = crossover()
    doc["symbols"] = dict(reversed(list(doc["symbols"].items())))
    doc["wires"] = [flipped(wire) for wire in reversed(doc["wires"])]
    derived = derive(doc)
    assert list(derived["blocks"]) == [
        "dn_e",
        "dn_w",
        "up_e",
        "up_w",
        "yard_e",
        "yard_w",
    ]
    assert list(derived["connections"]["crossover"]["transits"]) == [
        "dn_straight",
        "dn_to_up",
        "up_straight",
        "up_to_dn",
    ]
    # The pair sorted within.
    assert derived["connections"]["crossover"]["concurrent"] == [
        ["dn_straight", "up_straight"]
    ]


def test_connections_are_in_canonical_order() -> None:
    doc = two_blocks(
        middle=block(),
        west_gap=gap_symbol(named=False, connection="west_gap"),
        west_gap_stop=STOP,
        east_gap=gap_symbol(named=False, connection="east_gap"),
        east_gap_stop=STOP,
    )
    doc["wires"] += [
        *gap_wires("west.B", "middle.A", "west_gap"),
        *gap_wires("middle.B", "east.A", "east_gap"),
    ]
    assert list(derive(doc)["connections"]) == ["east_gap", "west_gap"]


def test_colliding_derived_names_are_refused() -> None:
    with pytest.raises(ValueError, match="two transits named 'east_A__west_B'"):
        derive(passing_loop())


# --- refusals: an incomplete drawing saves but never derives --------------


def dangling() -> dict[str, Any]:
    doc = two_blocks(gap=gap_symbol(), gap_stop=STOP)
    # east.A and gap.straight left unwired
    doc["wires"] += [["west.B", "gap.toe"], ["gap.diverging", "gap_stop.P"]]
    return doc


def unpaired_portal() -> dict[str, Any]:
    doc = two_blocks(
        gap=gap_symbol(), gap_stop=STOP, here={"kind": "portal", "label": "staging"}
    )
    doc["wires"] += [*gap_wires("west.B", "here.P"), ["east.A", "here.P"]]
    return doc


def test_a_dangling_pin_refuses_to_derive() -> None:
    with pytest.raises(ValueError, match="pin 'east.A' takes one wire, got 0"):
        derive(dangling())


def test_an_over_wired_pin_refuses_to_derive() -> None:
    doc = spanned()
    doc["wires"].append(["gap.straight", "west.B"])
    with pytest.raises(ValueError, match="takes one wire, got 2"):
        derive(doc)


def test_a_bend_joining_one_wire_refuses_to_derive() -> None:
    doc = spanned(bend={"kind": "pin"}, stray={"kind": "terminal"})
    doc["wires"].append(["bend.P", "stray.P"])
    with pytest.raises(ValueError, match="free-standing pin 'bend.P' joins two wires"):
        derive(doc)


@pytest.mark.parametrize("portals", [1, 3])
def test_a_label_worn_by_other_than_two_portals_refuses_to_derive(portals: int) -> None:
    doc = spanned()
    for i in range(portals):
        doc["symbols"][f"p{i}"] = {"kind": "portal", "label": "staging"}
    with pytest.raises(ValueError, match="label 'staging' is worn by"):
        derive(doc)


@pytest.mark.parametrize("broken", [dangling, unpaired_portal])
def test_an_incomplete_drawing_loads_and_saves(broken: Any, tmp_path: Path) -> None:
    doc = broken()
    assert Drawing.from_document(doc).name == "d"
    store = AssetStore(tmp_path)
    store.put(doc)
    assert store.list() == ["d"]
    with pytest.raises(ValueError):
        store.get("d")
    store.delete("d")
    assert store.list() == []


# --- schema errors: caught at load, before anything is saved --------------


Mutate = Callable[[dict[str, Any]], object]

_SCHEMA_ERRORS: list[tuple[Mutate, str]] = [
    (lambda d: d["symbols"].update(gap={"kind": "signal"}), "unknown kind"),
    (lambda d: d["wires"].append(["west.B", "gap.Z"]), "unknown pin"),
    (lambda d: d["wires"].append(["west.B", "west.B"]), "distinct pins"),
    (
        lambda d: d["symbols"].update(points={"kind": "turnout", "concurrent": []}),
        "unknown key",
    ),
    (
        lambda d: d["symbols"].update(
            points={"kind": "turnout", "names": {"through": "to_up"}}
        ),
        "names unknown transit",
    ),
    (lambda d: d["symbols"]["west"].update(length=0), "positive integer"),
    (lambda d: d["symbols"].update(here={"kind": "portal"}), "missing key"),
    (lambda d: d["symbols"]["west"].update(at=[1, 2, 3]), "at must be two integers"),
    (lambda d: d["symbols"]["west"].update(at=["a", "b"]), "at must be two integers"),
    # Only a widget takes half squares (#1277).
    (lambda d: d["symbols"]["west"].update(at=[0.5, 0]), "at must be two integers"),
    (lambda d: d["symbols"]["west"].update(rot=45), "rot must be one of"),
    (lambda d: d["symbols"]["west"].update(flip="yes"), "flip must be true or false"),
    # A fixed crossing has no motor, so there is nothing for an address to
    # answer to (ADR-0022).
    (
        lambda d: d["symbols"].update(points={"kind": "crossing", "addr": "31"}),
        "unknown key",
    ),
    # Each kind is drawn one way, so nothing picks between appearances.
    (
        lambda d: d["symbols"].update(points={"kind": "crossing", "angle": "shallow"}),
        "unknown key",
    ),
]


def test_the_motorised_kinds_are_the_ones_with_a_motor() -> None:
    """ADR-0022's table, which a fixed crossing is not in: it has no motor, so
    it has no position to be commanded into and takes no address."""
    assert set(POSITIONS) == {"turnout", "single_slip", "double_slip"}


@pytest.mark.parametrize("kind", sorted(POSITIONS))
def test_every_leg_of_a_motorised_kind_wants_one_of_the_two_positions(
    kind: str,
) -> None:
    """One motor, two positions: a way through the symbol takes some leg, and
    the leg has to say which way the points must lie, whichever leg it is."""
    assert set(POSITIONS[kind]) == set(LIBRARY[kind])
    assert set(POSITIONS[kind].values()) == {"closed", "thrown"}


@pytest.mark.parametrize("kind", sorted(POSITIONS))
def test_a_motorised_symbol_takes_the_address_hardware_answers_to(kind: str) -> None:
    """`addr` is a plain string neither the schema nor derivation checks: what
    a physical point answers to is knowledge the drawing cannot hold
    (ADR-0022)."""
    doc = two_blocks(points={"kind": kind, "addr": "31"})
    assert Drawing.from_document(doc).symbols["points"].addr == "31"


def test_an_address_written_as_digits_is_read_as_the_string_it_names() -> None:
    """`addr: 31` in the yaml is the accessory number 31, not an integer the
    schema has to refuse, and the drawing it is on derives."""
    doc = two_blocks(points={"kind": "turnout", "addr": 31})
    assert Drawing.from_document(doc).symbols["points"].addr == "31"


def throat(**spec: Any) -> dict[str, Any]:
    """`west` reaching `east` straight or `north` diverging, over one point."""
    doc = two_blocks(
        north=block(),
        north_stop={"kind": "terminal"},
        points={"kind": "turnout", **spec},
    )
    doc["wires"] += [
        ["west.B", "points.toe"],
        ["points.straight", "east.A"],
        ["points.diverging", "north.A"],
        ["north.B", "north_stop.P"],
    ]
    return doc


def test_an_address_changes_nothing_in_the_layout_but_the_points() -> None:
    """The derived layout's shape does not depend on an address being there
    (#94) — everything except the `points` key itself (ADR-0031)."""
    addressed = derive(throat(addr="31"))
    bare = derive(throat())
    assert "points" in addressed["connections"]["points"]
    del addressed["connections"]["points"]["points"]
    assert addressed == bare


def test_a_way_names_every_point_it_crosses_and_the_position_it_wants() -> None:
    """The layout's whole knowledge of hardware: an address and a position,
    per way, in the position the leg that way takes wants (ADR-0031)."""
    assert derive(throat(addr="31"))["connections"]["points"]["points"] == {
        "east_A__west_B": [{"addr": "31", "position": "closed"}],
        "north_A__west_B": [{"addr": "31", "position": "thrown"}],
    }


def test_a_point_wearing_no_address_is_left_out() -> None:
    """A drawing may be finished as topology and unfinished as wiring: it
    derives, and the layout carries only what can be thrown. The connection
    then has nothing to say and says nothing, as `concurrent` does."""
    assert "points" not in derive(throat())["connections"]["points"]


def test_a_bare_address_derives() -> None:
    """An address names no system: it is the string the drawing carries and
    the hardware answers to, and `5` is as good an accessory number as
    anything else (ADR-0059, withdrawing the system level of ADR-0043).
    Whatever is wired acts on the addresses it recognises, so there is nothing
    here for the drawing to refuse."""
    assert derive(throat(addr="31"))["connections"]["points"]["points"] == {
        "east_A__west_B": [{"addr": "31", "position": "closed"}],
        "north_A__west_B": [{"addr": "31", "position": "thrown"}],
    }


@pytest.mark.parametrize("addr", ["31", "/31", "dccex/", "/"])
def test_any_non_empty_address_is_taken_as_written(addr: str) -> None:
    """Nothing checks the address's shape any more than it checks whether
    anything answers to it: only the railroad knows what is true, and an
    address nobody answers to does no harm (ADR-0059)."""
    assert derive(throat(addr=addr))["connections"]["points"]["points"] == {
        "east_A__west_B": [{"addr": addr, "position": "closed"}],
        "north_A__west_B": [{"addr": addr, "position": "thrown"}],
    }


def test_an_address_naming_a_system_is_taken_whatever_the_system_is() -> None:
    """A slash is no longer a level the contract reads, so an address that
    happens to carry one is a string like any other — what the deployer wired
    is what the hardware is asked for (ADR-0059)."""
    assert derive(throat(addr="jmri/LT3"))["connections"]["points"]["points"] == {
        "east_A__west_B": [{"addr": "jmri/LT3", "position": "closed"}],
        "north_A__west_B": [{"addr": "jmri/LT3", "position": "thrown"}],
    }


def test_a_drawing_wearing_no_address_at_all_still_derives() -> None:
    """The refusal is about an address that is there and cannot be reached,
    never about one that is absent: the committed railroads that wear none
    derive as they always did, and the simulator needs none (ADR-0030)."""
    unaddressed = [
        name
        for name in RAILROADS
        if not any(symbol.addr for symbol in committed_drawing(name).symbols.values())
    ]
    assert unaddressed, "no railroad is left to prove an absent address derives"
    for name in unaddressed:
        assert committed(name).name == name


def test_a_bare_address_still_loads() -> None:
    """Checked where the drawing derives and never at save, with the pin
    rules: an address half-typed is parked and reopened, and it is the layout
    the apps read that has to be drivable (DRAWING.md)."""
    assert Drawing.from_document(throat(addr="31")).symbols["points"].addr == "31"


def test_one_address_wanted_in_both_positions_is_emitted_verbatim() -> None:
    """The way cannot be thrown at all, and the layout says so rather than
    dropping the transit: derivation's topology never depends on an address
    (#94), and `motor_faults` is where the fault is reported."""
    assert derive(ganged_in_series())["connections"]["throat"]["points"] == {
        "east_A__west_B": [
            {"addr": "1", "position": "closed"},
            {"addr": "1", "position": "thrown"},
        ]
    }


def test_reversing_loops_ganged_points_come_out_one_entry_each() -> None:
    """The railroad that gangs points, worked through by hand from its wires.

    `A1.A` reaches `A4.B` over `sw2` alone, lying straight, and `sw2` shares
    address `101` with `sw1`, so one entry is the whole of it. `A2.A` reaches
    `CE1.B` over five points: `sw1` straight (`101`), `sw3` diverging (`102`),
    then `sw8` and `sw7` both straight — which are two of the four on `105`,
    wanting the same position, so they collapse to one — and `sw10` diverging
    (`106`). Sorted by address, four entries for five points.
    """
    points = committed("reversing-loops").connections["j1"].points
    assert points["A1_A__A4_B"] == (Point("101", "closed"),)
    assert points["A2_A__CE1_B"] == (
        Point("101", "closed"),
        Point("102", "thrown"),
        Point("105", "closed"),
        Point("106", "thrown"),
    )


def test_a_turnout_at_45_closes_on_its_straight_leg() -> None:
    """`closed` takes `straight` and `thrown` takes `diverging` however the
    turnout is turned (#1295)."""
    points = derive(throat(addr="31", rot=45))["connections"]["points"]
    assert points["points"] == {
        "east_A__west_B": [{"addr": "31", "position": "closed"}],
        "north_A__west_B": [{"addr": "31", "position": "thrown"}],
    }


@pytest.mark.parametrize("rot", [0, 45, 90, 135, 180, 225, 270, 315])
@pytest.mark.parametrize("flip", [False, True])
def test_a_turnout_loads_at_each_of_its_eight_turns(rot: int, flip: bool) -> None:
    """A turnout turns in 45° steps, flipped and not (#1295)."""
    Drawing.from_document(
        two_blocks(points={"kind": "turnout", "rot": rot, "flip": flip})
    )


@pytest.mark.parametrize(
    "spec",
    [
        {"kind": "turnout", "rot": 30},
        {"kind": "turnout", "rot": 360},
        {"kind": "turnout", "rot": "45"},
        {"kind": "single_slip", "rot": 45},
        {"kind": "double_slip", "rot": 135},
        {"kind": "crossing", "rot": 225},
        {"kind": "terminal", "rot": 315},
    ],
)
def test_a_turn_the_kind_does_not_take_is_refused(spec: dict[str, Any]) -> None:
    """Only a turnout takes the 45° steps, and it takes no other (#1295)."""
    with pytest.raises(ValueError, match="symbol 'points': rot must be one of"):
        Drawing.from_document(two_blocks(points=spec))


def test_closed_leg_is_refused() -> None:
    """A turnout's straight road is turned onto the diagonal instead
    (#1295)."""
    with pytest.raises(ValueError, match=r"symbol 'points': unknown key\(s\)"):
        Drawing.from_document(
            two_blocks(points={"kind": "turnout", "closed_leg": "diverging"})
        )


def test_placement_loads_and_derives_to_the_same_layout() -> None:
    """Geometry is the drawing's alone (ADR-0018): placing every symbol, and
    placing them somewhere else, derives the same layout as placing none."""
    bare = spanned()
    placed = spanned()
    for i, symbol in enumerate(placed["symbols"].values()):
        symbol.update(at=[i * 2, 3], rot=90, flip=True)
    assert derive(placed) == derive(bare)


def test_the_90_degree_crossings_are_two_kinds_sharing_one_pin_set() -> None:
    """Their footprints and pin positions differ, which is why they are two
    kinds rather than two appearances of one (ui/EDITOR.md); what they declare
    is the same two exclusive routes over the same four pins."""
    for kind in ("crossing_90", "crossing_90d"):
        doc = two_blocks(points={"kind": kind})
        symbol = Drawing.from_document(doc).symbols["points"]
        assert symbol.pins == ("a1", "a2", "b1", "b2")
        assert symbol.transits == {"a": ("a1", "a2"), "b": ("b1", "b2")}
        assert symbol.concurrent == frozenset()


def test_a_block_takes_no_label() -> None:
    """A block's key is its only name (#82). The display label it once took is
    refused outright rather than ignored, so a file still carrying one is a
    finding at load rather than a name that quietly stops being drawn."""
    doc = spanned()
    doc["symbols"]["west"]["label"] = "Zürich HB Gleis 1"
    with pytest.raises(ValueError, match=r"unknown key\(s\) \['label'\]"):
        Drawing.from_document(doc)


def test_the_generic_connection_symbol_is_an_unknown_kind() -> None:
    """A junction is drawn from the library or is a named wire; a symbol
    declaring its own pins and transits is no kind the format has."""
    doc = two_blocks(
        gap={"kind": "connection", "pins": ["A", "B"], "transits": [["A", "B"]]}
    )
    with pytest.raises(ValueError, match="symbol 'gap': unknown kind 'connection'"):
        Drawing.from_document(doc)


@pytest.mark.parametrize("mutate, message", _SCHEMA_ERRORS)
def test_schema_errors(mutate: Mutate, message: str) -> None:
    doc = two_blocks(gap=gap_symbol())
    mutate(doc)
    with pytest.raises((ValueError, TypeError), match=message):
        Drawing.from_document(doc)


# --- widgets ---------------------------------------------------------------


def widgets() -> dict[str, Any]:
    """The three widgets of #927, one of each kind."""
    return {
        "current": {
            "kind": "text",
            "at": [2, 1],
            "text": "normal",
            "align": "center",
            "default": "—",
        },
        "lights": {
            "kind": "toggle",
            "at": [2, 3],
            "on": '{"lights": true}',
            "off": '{"lights": false}',
            "default": "off",
        },
        "horn": {"kind": "button", "at": [6, 3], "payload": "horn"},
    }


def test_widgets_load_and_derive_to_the_same_layout() -> None:
    """A widget has no pins and no transits (ADR-0087), so the layout, its
    explanation and its review are what they are without one."""
    bare = spanned()
    with_widgets = {**spanned(), "widgets": widgets()}
    drawing = Drawing.from_document(with_widgets)
    assert set(drawing.widgets) == {"current", "lights", "horn"}
    assert drawing.derive() == Drawing.from_document(bare).derive()
    assert drawing.explain() == Drawing.from_document(bare).explain()
    assert drawing.review() == Drawing.from_document(bare).review()


def test_a_widget_loads_with_what_it_was_given() -> None:
    drawing = Drawing.from_document({**spanned(), "widgets": widgets()})
    current, lights, horn = (
        drawing.widgets[name] for name in ("current", "lights", "horn")
    )
    assert (current.kind, current.at) == ("text", (2, 1))
    assert (current.text, current.align, current.default) == (
        "normal",
        "center",
        "—",
    )
    assert (lights.on, lights.off, lights.default) == (
        '{"lights": true}',
        '{"lights": false}',
        "off",
    )
    assert horn.payload == "horn"


def test_a_widget_aligns_to_the_centre_unless_told_otherwise() -> None:
    doc = {**spanned(), "widgets": {"w": {"kind": "text", "at": [0, 0]}}}
    assert Drawing.from_document(doc).widgets["w"].align == "center"


def test_a_drawing_without_widgets_has_none() -> None:
    assert Drawing.from_document(spanned()).widgets == {}


def test_a_widget_sits_on_a_half_square() -> None:
    """Beside the track, between two rows of it (#1277)."""
    widget = {"kind": "button", "at": [2.5, -0.5], "payload": "horn"}
    doc = {**spanned(), "widgets": {"horn": widget}}
    assert Drawing.from_document(doc).widgets["horn"].at == (2.5, -0.5)


def test_the_widgets_the_editor_writes_load() -> None:
    """What the editor places (#928, #939): the schema's defaults left
    unwritten, a button's payload its own name and a toggle's on and off
    `on` and `off`; and a text widget as its dialog writes one back.
    `ui/test/filing.test.ts` saves the same mapping."""
    written = {
        "current": {"kind": "text", "at": [0, 4], "align": "left", "default": "—"},
        "button1": {"kind": "button", "at": [4, 4], "payload": "button1"},
        "toggle1": {"kind": "toggle", "at": [8, 4], "on": "on", "off": "off"},
        "text1": {"kind": "text", "at": [0, 6]},
        "button2": {"kind": "button", "at": [4.5, 6], "payload": "button2"},
    }
    drawing = Drawing.from_document({**spanned(), "widgets": written})
    assert set(drawing.widgets) == set(written)
    assert drawing.widgets["text1"].text == "normal"


def _widget_error(name: str, **change: Any) -> Mutate:
    """Gives the drawing the three widgets, with one key of one of them
    changed, or removed where the change is None."""

    def mutate(doc: dict[str, Any]) -> None:
        doc["widgets"] = widgets()
        spec = doc["widgets"][name]
        for key, value in change.items():
            if value is None:
                del spec[key]
            else:
                spec[key] = value

    return mutate


def _renamed(to: Any) -> Mutate:
    def mutate(doc: dict[str, Any]) -> None:
        doc["widgets"] = widgets()
        doc["widgets"][to] = doc["widgets"].pop("horn")

    return mutate


_WIDGET_AT = "widget 'horn': at must be two whole or half numbers"

_WIDGET_ERRORS: list[tuple[Mutate, str]] = [
    (_renamed("a.b"), r"widget name 'a\.b'"),
    (_renamed("a/b"), "widget name 'a/b'"),
    (_renamed("a b"), "widget name 'a b'"),
    (_renamed("+"), r"widget name '\+'"),
    (_renamed(""), "widget name ''"),
    (_renamed(7), "widget name 7"),
    (lambda d: d.update(widgets=[]), "widgets must be a mapping"),
    (lambda d: d.update(widgets={"w": "text"}), "widget 'w' must be a mapping"),
    (_widget_error("horn", kind="slider"), "widget 'horn': unknown kind 'slider'"),
    (_widget_error("horn", kind=None), "widget 'horn': unknown kind None"),
    (_widget_error("horn", at=[1]), _WIDGET_AT),
    (_widget_error("horn", at=[1, "2"]), _WIDGET_AT),
    (_widget_error("horn", at=[1.25, 0]), _WIDGET_AT),
    (_widget_error("horn", at=[True, 0]), _WIDGET_AT),
    (_widget_error("horn", at=[1, 2, 3]), _WIDGET_AT),
    (_widget_error("horn", at=None), r"widget 'horn': missing key\(s\) \['at'\]"),
    (
        _widget_error("horn", size=[3, 1]),
        r"widget 'horn': unknown key\(s\) \['size'\]",
    ),
    (
        _widget_error("current", size=[3, 1]),
        r"widget 'current': unknown key\(s\) \['size'\]",
    ),
    (
        _widget_error("horn", text="large"),
        r"widget 'horn': unknown key\(s\) \['text'\]",
    ),
    (
        _widget_error("lights", align="left"),
        r"widget 'lights': unknown key\(s\) \['align'\]",
    ),
    (
        _widget_error("horn", rot=90),
        r"widget 'horn': unknown key\(s\) \['rot'\]",
    ),
    (_widget_error("current", text="huge"), "widget 'current': text must be"),
    (_widget_error("current", align="justify"), "widget 'current': align must be"),
    (
        _widget_error("current", default=3),
        "widget 'current': default must be a string",
    ),
    (
        _widget_error("current", payload="x"),
        r"widget 'current': unknown key\(s\) \['payload'\]",
    ),
    (
        _widget_error("horn", payload=None),
        r"widget 'horn': missing key\(s\) \['payload'\]",
    ),
    (
        _widget_error("horn", payload=["horn"]),
        "widget 'horn': payload must be a string",
    ),
    (
        _widget_error("horn", on="x"),
        r"widget 'horn': unknown key\(s\) \['on'\]",
    ),
    (
        _widget_error("lights", off='{"lights": true}'),
        "widget 'lights': on and off must differ",
    ),
    (
        _widget_error("lights", off=None),
        r"widget 'lights': missing key\(s\) \['off'\]",
    ),
    (_widget_error("lights", on=1), "widget 'lights': on must be a string"),
    (
        _widget_error("lights", default="x"),
        "widget 'lights': default must be 'on' or 'off'",
    ),
    (
        _widget_error("lights", default='{"lights": true}'),
        "widget 'lights': default must be 'on' or 'off'",
    ),
    (
        _widget_error("horn", default="on"),
        r"widget 'horn': unknown key\(s\) \['default'\]",
    ),
]


@pytest.mark.parametrize("mutate, message", _WIDGET_ERRORS)
def test_widget_schema_errors(mutate: Mutate, message: str) -> None:
    """Each rule of a widget refuses the drawing the way any schema fault
    does, naming the widget."""
    doc = spanned()
    mutate(doc)
    with pytest.raises((ValueError, TypeError), match=message):
        Drawing.from_document(doc)


def test_the_store_refuses_to_save_a_bad_widget(tmp_path: Path) -> None:
    store = AssetStore(tmp_path)
    doc = {**spanned(), "widgets": {"w": {"kind": "slider", "at": [0, 0]}}}
    with pytest.raises(ValueError, match="widget 'w'"):
        store.put(doc)


def two_points_in_series(reported: list[str]) -> dict[str, Any]:
    """One way over `swa` at `12` and `swb` at `13`."""
    doc = ganged_in_series()
    doc["symbols"]["swa"]["addr"] = "12"
    doc["symbols"]["swb"]["addr"] = "13"
    doc["reported"] = reported
    return doc


def test_a_reported_address_marks_its_points_in_the_layout() -> None:
    """`reported` is a fact about an address, so every point wearing it is
    marked and every other point is not (ADR-0097, decision 1). The document
    leaves the key out where it would be false."""
    doc = two_points_in_series(["12"])
    assert derive(doc)["connections"]["throat"]["points"] == {
        "east_A__west_B": [
            {"addr": "12", "position": "closed", "reported": True},
            {"addr": "13", "position": "thrown"},
        ]
    }
    layout = Layout.from_document(derive(doc))
    assert layout.connections["throat"].points == {
        "east_A__west_B": (
            Point("12", "closed", reported=True),
            Point("13", "thrown", reported=False),
        )
    }


def test_reported_is_held_by_the_drawing() -> None:
    doc = throat(addr="12")
    doc["reported"] = ["12"]
    assert Drawing.from_document(doc).reported == frozenset({"12"})


def test_a_drawing_without_reported_derives_what_it_did() -> None:
    """The layout document is quiet: an unreported point carries no key."""
    assert derive(throat(addr="12")) == derive({**throat(addr="12"), "reported": []})
    assert derive(throat(addr="12"))["connections"]["points"]["points"] == {
        "east_A__west_B": [{"addr": "12", "position": "closed"}],
        "north_A__west_B": [{"addr": "12", "position": "thrown"}],
    }


def test_a_reported_address_no_symbol_has_is_refused() -> None:
    doc = throat(addr="12")
    doc["reported"] = ["99"]
    with pytest.raises(ValueError, match="'99'"):
        Drawing.from_document(doc)


def test_a_reported_address_a_signal_has_is_refused() -> None:
    """`reported` names a point's address; a signal's is not a symbol's
    `addr`."""
    doc = throat(addr="12")
    doc["symbols"]["west"]["signals"] = {"B": "40"}
    doc["reported"] = ["40"]
    with pytest.raises(ValueError, match="'40'"):
        Drawing.from_document(doc)


@pytest.mark.parametrize("reported", ["12", [12], {"12": True}, [None]])
def test_reported_is_a_list_of_strings(reported: Any) -> None:
    doc = throat(addr="12")
    doc["reported"] = reported
    with pytest.raises(ValueError, match="reported"):
        Drawing.from_document(doc)
