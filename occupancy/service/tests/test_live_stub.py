"""The checker against occupancy's stand-in service, ``bin/live-stub.mjs``, with frames and track
power each on and off."""

import re
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from occupancy_service.live_check import check

LIVE_STUB = Path(__file__).parents[2] / "bin" / "live-stub.mjs"


@contextmanager
def live_stub(*options: str) -> Iterator[str]:
    """The stand-in started with ``options`` on a free port, and its base URL. It runs 20 frames a
    second, so a wait on ``after`` takes at most 0.05 s, and is stopped on leaving."""
    stub = subprocess.Popen(
        ["node", str(LIVE_STUB), "--port", "0", "--fps", "20", *options],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert stub.stdout is not None
        for line in stub.stdout:
            found = re.search(r"on port (\d+)", line)
            if found:
                yield f"http://127.0.0.1:{found[1]}/live"
                return
        raise AssertionError(f"live-stub exited with {stub.wait()}")
    finally:
        stub.terminate()
        stub.wait()


@pytest.mark.parametrize(
    "options",
    [(), ("--power-off",), ("--no-frames",), ("--no-frames", "--power-off")],
    ids=["frames", "power-off", "no-frames", "no-frames-power-off"],
)
def test_the_stand_in_conforms(options: tuple[str, ...]) -> None:
    with live_stub(*options) as base:
        assert check(base, timeout=5, events_for=0.5) == []
