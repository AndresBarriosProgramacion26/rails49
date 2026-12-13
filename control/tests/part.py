"""One part of the suite, for CI, which runs the suite in two jobs.

With `PYTEST_PART=k/n` set, pytest runs part k of n and reports the rest as
deselected. Unset, it runs the whole suite.
"""

import os

import pytest


def part[T](items: list[T], spec: str) -> list[T]:
    """The items of part `spec`, "k/n": every n-th item from the k-th. Parts 1
    to n hold every item once, and neighbouring items, such as the cases of one
    parametrized test, fall in different parts."""
    k, n = (int(x) for x in spec.split("/"))
    return items[k - 1 :: n]


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    spec = os.environ.get("PYTEST_PART")
    if not spec:
        return
    kept = part(items, spec)
    ids = {id(item) for item in kept}
    config.hook.pytest_deselected(items=[item for item in items if id(item) not in ids])
    items[:] = kept
