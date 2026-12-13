"""`tc49/layout/move`: the dispatcher publishes it right after each grant at
`caution` or `clear` (#1664).

It carries the grant's train and block, the grant's qualified transit
split into `connection` and `transit`, and `last`: whether the block is the
last of the route of the train's request (#1681). No speed: `layout` works
that out itself (#1659). A grant at `stop` gets no `move`.

Driven at the bus on `crossover-yard/meet`, the trace read back.
"""

from typing import Any

import pytest

from tc49.bench.runner import Assembly, assemble_live
from tc49.lib.scenario import TrainSpec
from tests.harness import events, load, press, settled

REQUEST_WANTED = "tc49/schedule/request_wanted"
MOVE_WITHDRAWN = "tc49/layout/move_withdrawn"

STOOD = {
    "freight_1": TrainSpec("yard_w", "A-to-B"),
    "express_2": TrainSpec("up_e", "B-to-A"),
}


def running_on(dest: str = "yard_e.A") -> Assembly:
    """`freight_1` asked to `dest`, run from `yard_w` into `dn_w` and granted
    its move on into `dn_e`. Its route to `yard_e.A` has four blocks, and its
    route to `dn_e.A` three: `yard_w`, `dn_w`, `dn_e`."""
    layout, roster, _ = load("crossover-yard/meet")
    assembly = assemble_live(layout, roster, STOOD)
    for sensor in ("dn_w.B", "dn_e.A", "dn_e.B"):
        press(assembly, *settled(sensor, False))
    press(assembly, REQUEST_WANTED, {"train": "freight_1", "dest": [dest]})
    press(assembly, *settled("dn_w.A"))
    return assembly


def grants_and_moves(assembly: Assembly) -> list[dict[str, Any]]:
    """Each `move_granted` and `move` in trace order, without the stamps."""
    return [
        {key: value for key, value in line.items() if key not in ("time", "at")}
        for line in events(assembly.trace)
        if line["event"] in ("move_granted", "move")
    ]


def moved(grant: dict[str, Any], last: bool) -> dict[str, Any]:
    """The `move` a grant is owed: the grant's fields, and `last`, which the
    grant does not state."""
    connection, _, transit = grant["transit"].partition(".")
    return {
        "event": "move",
        "train": grant["train"],
        "connection": connection,
        "transit": transit,
        "into": grant["into"],
        "last": last,
    }


def test_each_grant_is_followed_by_its_move() -> None:
    """Two grants, each at `caution` or `clear`, each followed at once by one
    `move` with the five fields and no other. Neither enters the last block
    of the route."""
    lines = grants_and_moves(running_on())

    assert [line["event"] for line in lines] == [
        "move_granted",
        "move",
        "move_granted",
        "move",
    ]
    assert lines[1] == {
        "event": "move",
        "train": "freight_1",
        "connection": "west_ladder",
        "transit": "to_dn",
        "into": "dn_w",
        "last": False,
    }
    for grant, move in zip(lines[::2], lines[1::2], strict=True):
        assert grant["aspect"] in ("caution", "clear")
        assert move == moved(grant, last=False)


def test_a_move_says_whether_the_request_ends_in_the_block_it_enters() -> None:
    """On a route of three blocks the `move` into the second carries `last`
    false and the `move` into the third `last` true (#1681)."""
    lines = grants_and_moves(running_on("dn_e.A"))

    assert [
        (line["into"], line["last"]) for line in lines if line["event"] == "move"
    ] == [("dn_w", False), ("dn_e", True)]


@pytest.mark.parametrize(
    ("dest", "last"), [("yard_e.A", False), ("dn_e.A", True)], ids=["on", "last"]
)
def test_a_move_granted_again_after_move_withdrawn_gets_another_move(
    dest: str, last: bool
) -> None:
    """`layout` takes the move into `dn_e` back. When the sensor reads clear
    the move is granted again, and a second `move` follows it, with the
    `last` of the one before it (#1681)."""
    assembly = running_on(dest)
    press(assembly, *settled("dn_e.A"))
    press(
        assembly,
        MOVE_WITHDRAWN,
        {"train": "freight_1", "transit": "crossover.dn_straight", "into": "dn_e"},
    )
    press(assembly, *settled("dn_e.A", False))

    lines = grants_and_moves(assembly)

    assert [line["event"] for line in lines] == ["move_granted", "move"] * 3
    assert lines[-1] == lines[3] == moved(lines[-2], last)
    assert lines[-1]["into"] == "dn_e"
