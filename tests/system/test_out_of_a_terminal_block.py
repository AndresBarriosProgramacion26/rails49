"""A train run nose-first into a terminal block leaves it nose-first, with
every app that has a say in it on one bus (#1489, #1518).

The railroad is `test_far_sensor_stop.py`'s line of four blocks, `d` being
terminal: its B end is the buffer. `freight` runs from `a` into `d` nose to
the buffer, and then back to `c`, out through the end it came in by. The
scheduler turns it when the move back is granted, so its rear leads on the
way back, and the locomotive's direction is the reverse of the one it had on
the way in (ADR-0084).
"""

from tc49.scheduler.scheduler import FACING
from tests.layout.railroad import runs, speeds
from tests.system.test_far_sensor_stop import TRAIN, Railroad

STEP_S = 3.0
"""Long enough for the speed limit to be reached under momentum."""


def enters(railroad: Railroad, behind: str, ahead: str) -> None:
    """The train passing from the sensor `behind` into the block whose end
    `ahead` is, as far as that block's other sensor, with time for its speed
    to be reached and for that sensor's arrival where the train has no
    further move."""
    far = f"{ahead[:-1]}{'B' if ahead.endswith('A') else 'A'}"
    railroad.read(ahead)
    railroad.read(behind, "clear")
    runs(railroad.bus, railroad.app, railroad.clock, STEP_S)
    railroad.read(ahead, "clear")
    railroad.read(far)
    railroad.arrives()


def facing(railroad: Railroad) -> str:
    return str(railroad.bus.last_values[FACING]["facing"][TRAIN])


def leading(railroad: Railroad) -> str:
    return str(railroad.bus.last_values[FACING]["leading"][TRAIN])


def test_a_train_run_nose_first_into_a_terminal_block_leaves_nose_first() -> None:
    railroad = Railroad()

    railroad.requests("d.A")
    runs(railroad.bus, railroad.app, railroad.clock, STEP_S)
    enters(railroad, "a.B", "b.A")
    enters(railroad, "b.B", "c.A")
    enters(railroad, "c.B", "d.A")
    assert len(railroad.completed) == 1
    assert facing(railroad) == "d.A-to-B"
    assert leading(railroad) == "head"
    out = [speed for _addr, speed in speeds(railroad.written) if speed != 0.0]
    assert out and all(speed > 0 for speed in out)
    railroad.written.clear()
    granted = len(railroad.granted)

    railroad.requests("c.B")
    assert len(railroad.granted) == granted + 1
    assert facing(railroad) == "d.B-to-A"
    assert leading(railroad) == "rear"
    runs(railroad.bus, railroad.app, railroad.clock, STEP_S)
    railroad.read("d.A")
    railroad.read("d.B", "clear")
    enters(railroad, "d.A", "c.B")
    assert len(railroad.completed) == 2
    assert facing(railroad) == "c.B-to-A"
    assert leading(railroad) == "rear"
    back = [speed for _addr, speed in speeds(railroad.written) if speed != 0.0]
    assert back and all(speed < 0 for speed in back)
