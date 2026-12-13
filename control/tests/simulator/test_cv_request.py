"""The simulator and a CV request (rails49/.github#116).

The simulator subscribes no `cv_wanted`: on a simulated railroad nothing
passes a request on and nothing answers it, and the asker counts it failed
after its limit.
"""

from tc49.lib.bus import InProcessBus, Payload
from tc49.lib.clock import Clock
from tc49.lib.cv_request import CV_ANSWERED, CV_ASKED, CV_WANTED
from tc49.simulator import Simulator
from tests.harness import load

READ = {"id": "k3x9-1", "track": "programming", "cv": 8}
WRITE = {"id": "k3x9-2", "track": "main", "addr": "11", "cv": 5, "value": 84}


def test_nothing_answers_a_cv_request() -> None:
    layout, _roster, _scenario = load("crossover-yard/meet")
    clock = Clock()
    bus = InProcessBus(clock)
    Simulator(bus, layout, clock)
    bus.drain()
    seen: list[tuple[str, Payload]] = []
    for topic in (CV_ASKED, CV_ANSWERED):
        bus.subscribe(topic, lambda topic, payload: seen.append((topic, payload)))
    bus.publish(CV_WANTED, READ)
    bus.publish(CV_WANTED, WRITE)
    bus.drain()

    assert seen == []
