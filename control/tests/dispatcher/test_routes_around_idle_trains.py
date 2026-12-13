"""A launch spends its budget `k` on routes that cross no block where a train
with no request stands (#1684)."""

import pytest

from tc49.dispatcher import FullRoute, Incremental
from tc49.dispatcher.dispatch import Request, State
from tc49.dispatcher.locking import Launched, Refused
from tc49.dispatcher.table import Table
from tc49.lib.layout import Layout

Strategy = type[Incremental | FullRoute]
STRATEGIES: list[Strategy] = [Incremental, FullRoute]


def bypass() -> Layout:
    """`home` to `dest` by `short` in two transits, or by `a` and `b` in three."""
    return Layout.from_document(
        {
            "layout": "bypass",
            "blocks": {
                block: {"length": 1000} for block in ("home", "short", "a", "b", "dest")
            },
            "connections": {
                "j1": {
                    "transits": {"s": ["home.B", "short.A"], "l": ["home.B", "a.A"]}
                },
                "j2": {"transits": {"t": ["a.B", "b.A"]}},
                "j3": {
                    "transits": {"s": ["short.B", "dest.A"], "l": ["b.B", "dest.A"]}
                },
            },
        }
    )


def launch(
    strategy: Strategy, parked: str, requested: frozenset[str] = frozenset()
) -> Launched | Refused | None:
    """`runner` in `home` asks for `dest`, with `parked` standing in `parked`;
    `requested` are the trains with a request."""
    layout = bypass()
    stands = {"runner": "home", "parked": parked}
    state = State(
        layout,
        {"runner": 600, "parked": 600},
        Table(
            layout,
            {block: train for train, block in stands.items()},
            stands,
            {},
            occupied={train: [block] for train, block in stands.items()},
        ),
        requested=requested,
    )
    request = Request("r-1", "runner", "home.B", ("dest.A",), 0)
    return strategy(layout, 1).launch(request, "home", "home.B", state)


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_a_longer_route_around_a_train_with_no_request_is_launched(
    strategy: Strategy,
) -> None:
    launched = launch(strategy, "short")

    assert isinstance(launched, Launched)
    assert launched.route.blocks == ("home", "a", "b", "dest")


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_with_no_route_around_it_the_refusal_names_the_train(
    strategy: Strategy,
) -> None:
    refused = launch(strategy, "dest")

    assert isinstance(refused, Refused)
    assert {"resource": "dest", "holder": "parked"} in refused.obstacles


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_a_train_with_a_request_of_its_own_is_not_steered_around(
    strategy: Strategy,
) -> None:
    """It moves on by itself, so the shortest route is tried and waits for it."""
    refused = launch(strategy, "short", frozenset({"runner", "parked"}))

    assert isinstance(refused, Refused)
    assert refused.obstacles == [{"resource": "short", "holder": "parked"}]
