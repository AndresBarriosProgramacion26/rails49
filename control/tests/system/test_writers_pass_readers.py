"""Every frame an app writes passes the reader for its topic (#763).

A frame's shape is written in four places — its inventory row, its reader in
`lib/payload.py`, the dict an app builds when it publishes, and BUS.md — and
the trace tap holds the first against the third. Nothing else held a writer
against its reader directly, and one pair met in no test at all: the
`wanted/*` rows `layout` writes and the `desired_*` readers that only
`rails49/dccex` calls (#587).

So the apps are run, everything they publish is recorded, and each recorded
frame is handed to its topic's reader twice: as published, and after a JSON
round trip, which is what a reader on the other side of a broker is handed.
Five kinds of run between them cover every writer in the table:

1. every bench scenario, assembled as the bench assembles it and run to
   quiescence — the dispatcher, scheduler and simulator — and one
   scenario replayed onto a live run as a person's gestures, since
   `train_placed` is only ever the dispatcher's answer to a placement a
   person asked for, and an assembled run places its trains by constructor;
2. one `LayoutInterface` on the railroad `tests/layout/railroad.py` draws,
   driven with that module's helpers — `layout`'s writes, a function press
   among them, since `desired_function` is read only in `rails49/dccex`
   (#1092). Two CV requests, one passed on and one refused, give
   `cv_asked` and `cv_answered`;
3. one scheduler given a store, recording a drag as a timetable (#1352): a
   bench run's scheduler is given none and writes no timetable row;
4. one scheduler given a store that loads a timetable, starts it and
   releases an entry (#1353): the scheduler's `clock_wanted`; and one that
   stops a running timetable, so a row with `stop` is read (#1673);
5. one `curves` app given a stub store, built with one addressed locomotive
   and handed one timed pass (#1478), and one decoder set up against a
   pretend decoder; at its build it publishes the makes row.

A frame the test publishes itself is not checked: it is not an app's.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, cast

import pytest

from tc49.bench.replay import Replay
from tc49.bench.runner import assemble, assemble_live
from tc49.dispatcher.dispatch import submission
from tc49.layout import LayoutInterface
from tc49.lib.bus import InProcessBus, Payload, matches
from tc49.lib.clock import Clock
from tc49.lib.cv_request import (
    CV_ANSWERED,
    CV_WANTED,
    cv_answer,
    cv_request,
    said_answer,
    said_request,
)
from tc49.lib.decoder_setup import DECODER_WANTED, listed_makes, setup_row
from tc49.lib.fast_clock import DAY_S
from tc49.lib.payload import (
    alignment,
    chosen,
    command,
    commanded_power,
    desired_aspect,
    desired_function,
    desired_position,
    desired_speed,
    driving,
    grant,
    granted_aspect,
    kept_allocation,
    kept_facing,
    kept_leading,
    listed_requests,
    loaded_timetable,
    moving,
    overdue,
    placement,
    power,
    readable_id,
    recorded_starts,
    set_transits,
    settled_reading,
    shown_aspects,
    taken,
    timed_pass,
    unknown_sensors,
    wanted_clock,
)
from tc49.lib.speed_curve import speed_curve
from tc49.lib.timetable import Entry, Timetable
from tc49.scheduler.release import restarted
from tests.curves import test_curves
from tests.curves.decoder import LENZ, PretendDecoder
from tests.harness import ASSETS, load
from tests.layout.railroad import (
    ALIGN,
    ASPECTS,
    DEVICE_TRACK,
    DRIVING_WANTED,
    FACING,
    FUNCTION_WANTED,
    MOVE,
    PLACED,
    SENSOR,
    TAKE_WANTED,
    align,
    elapse,
    energised,
    faces,
    move,
    railroad,
    reads,
    report,
    settle,
    stand,
    stock,
    switches,
    switches_function,
    takes,
)
from tests.layout.railroad import runs as passing
from tests.scheduler import test_loading, test_recording

Frame = dict[str, Any]


def _keeps(frame: Frame, key: str, kept: dict[str, str] | None) -> bool:
    """Whether a map the reader answered equals the frame's: an entry
    dropped, added or changed is not kept."""
    stated = frame.get(key)
    return kept is not None and kept == stated


def _submitted(frame: Frame) -> bool:
    rid = readable_id(frame)
    return rid is not None and submission(frame, rid) is not None


def _allocation(frame: Frame) -> bool:
    kept = kept_allocation(frame)
    return (
        kept is not None
        and _keeps(frame, "trains", kept.trains)
        and _keeps(frame, "crossing", kept.crossing)
        and _lists(frame)
    )


def _lists(frame: Frame) -> bool:
    """Whether the requests the reader lists are the frame's, in order."""
    listed = listed_requests(frame)
    return listed is not None and list(listed.items()) == [
        (request["id"], request["train"]) for request in frame["requests"]
    ]


def _timetable(frame: Frame) -> bool:
    """Whether a restart reads the row: no timetable where it names none,
    and otherwise every entry, against a document of that name. Where the
    row has `stop`, a restart reads it, and `recorded_starts` reads each
    train of `stop.trains`."""
    name = loaded_timetable(frame)
    if name is None:
        return set(frame) == {"at", "timetable"} and frame["timetable"] is None
    state = restarted(frame, Timetable(name, "crossover-yard", 0, DAY_S, {}, ()))
    stop = frame.get("stop")
    return (
        state is not None
        and len(state.progress) == len(frame["entries"])
        and (state.stop is None) == (stop is None)
        and (stop is None or len(recorded_starts(frame)) == len(stop["trains"]))
    )


@dataclass(frozen=True)
class Rule:
    """One row of the table: the topics, the reader, and when a frame
    passes it."""

    topic: str  # a filter: the `wanted/*` rows carry the address as a level
    reader: str
    passes: Callable[[Frame], bool]


TABLE: tuple[Rule, ...] = (
    Rule(
        "tc49/layout/move",
        "command",
        lambda f: command(f) is not None,
    ),
    Rule("tc49/layout/align", "alignment", lambda f: alignment(f) is not None),
    Rule(
        "tc49/dispatch/move_granted",
        "grant, granted_aspect, readable_id",
        lambda f: grant(f) is not None
        and granted_aspect(f) is not None
        and readable_id(f) is not None,
    ),
    Rule("tc49/dispatch/route_chosen", "chosen", lambda f: chosen(f) is not None),
    Rule(
        "tc49/dispatch/train_placed",
        "placement",
        lambda f: (read := placement(f)) is not None and read.block is not None,
    ),
    Rule("tc49/dispatch/request_submitted", "submission", _submitted),
    *(
        Rule(
            f"tc49/dispatch/{leaf}",
            "readable_id",
            lambda f: readable_id(f) is not None,
        )
        for leaf in ("request_admitted", "request_rejected", "request_completed")
    ),
    Rule(
        "tc49/dispatch/state/moving",
        "moving",
        lambda f: moving(f) == f.get("moving"),
    ),
    Rule(
        "tc49/dispatch/state/aspects",
        "shown_aspects",
        lambda f: _keeps(f, "aspects", shown_aspects(f)),
    ),
    Rule("tc49/dispatch/state/allocation", "kept_allocation", _allocation),
    Rule(
        "tc49/schedule/state/facing",
        "kept_facing, kept_leading",
        lambda f: _keeps(f, "facing", kept_facing(f))
        and _keeps(f, "leading", kept_leading(f)),
    ),
    Rule(
        "tc49/schedule/state/timetable",
        "loaded_timetable, restarted, recorded_starts",
        _timetable,
    ),
    Rule(
        "tc49/layout/clock_wanted",
        "wanted_clock",
        lambda f: (read := wanted_clock(f)) is not None
        and read.time == f.get("time")
        and read.speed_up == f.get("speed_up"),
    ),
    Rule("tc49/layout/state/power", "power", lambda f: power(f) == f.get("power")),
    Rule(
        "tc49/layout/state/driving",
        "driving",
        lambda f: driving(f) == f.get("driving"),
    ),
    Rule("tc49/layout/state/taken", "taken", lambda f: _keeps(f, "taken", taken(f))),
    Rule(
        "tc49/layout/state/unknown_sensors",
        "unknown_sensors",
        lambda f: unknown_sensors(f) is not None,
    ),
    Rule(
        "tc49/layout/state/overdue",
        "overdue",
        lambda f: overdue(f) is not None,
    ),
    Rule(
        "tc49/layout/state/set",
        "set_transits",
        lambda f: set_transits(f) is not None,
    ),
    Rule(
        "tc49/layout/pass_timed",
        "timed_pass",
        lambda f: timed_pass(f) is not None,
    ),
    Rule(
        "tc49/layout/state/settled/sensor/+",
        "settled_reading",
        lambda f: settled_reading(f) is not None,
    ),
    Rule(
        "tc49/layout/state/wanted/traction/+",
        "desired_speed",
        lambda f: desired_speed(f) is not None,
    ),
    Rule(
        "tc49/layout/state/wanted/point/+",
        "desired_position",
        lambda f: desired_position(f) is not None,
    ),
    Rule(
        "tc49/layout/state/wanted/signal/+",
        "desired_aspect",
        lambda f: desired_aspect(f) is not None,
    ),
    Rule(
        "tc49/layout/state/wanted/function/#",
        "desired_function",
        lambda f: desired_function(f) is not None,
    ),
    Rule(
        "tc49/layout/state/wanted/track",
        "commanded_power",
        lambda f: commanded_power(f) is not None,
    ),
    Rule(
        "tc49/curves/state/curve/+",
        "speed_curve",
        lambda f: (
            (read := speed_curve(f)) is not None
            and read.estimated == f.get("estimated")
        ),
    ),
    Rule(
        "tc49/curves/state/makes",
        "listed_makes",
        lambda f: (
            (read := listed_makes(f)) is not None
            and [one.make for one in read] == [entry["make"] for entry in f["makes"]]
        ),
    ),
    Rule(
        "tc49/layout/cv_asked",
        "cv_request",
        lambda f: (read := cv_request(f)) is not None and said_request(read) == f,
    ),
    Rule(
        "tc49/layout/cv_answered",
        "cv_answer",
        lambda f: (read := cv_answer(f)) is not None and said_answer(read) == f,
    ),
    Rule(
        "tc49/layout/cv_wanted",
        "cv_request",
        lambda f: (read := cv_request(f)) is not None and said_request(read) == f,
    ),
    Rule("tc49/curves/state/setup/+", "setup_row", lambda f: setup_row(f) is not None),
)


Recorded = list[tuple[str, Payload]]


def recording(bus: InProcessBus) -> Recorded:
    """Everything on `tc49/#` from here on. Subscribing hands the new
    subscriber every value already in `bus.last_values` as well, so the state
    a constructor published before anything could subscribe is recorded with
    the rest."""
    seen: Recorded = []
    bus.subscribe("tc49/#", lambda topic, payload: seen.append((topic, payload)))
    return seen


def scenario_ids() -> list[str]:
    return sorted(
        f"{path.parent.name}/{path.name.removesuffix('.scenario.yaml')}"
        for path in (ASSETS / "scenarios").glob("*/*.scenario.yaml")
    )


def bench_run(scenario_id: str) -> Recorded:
    """A bench scenario to quiescence. The harness publishes nothing here but
    the power press, which no row of the table reads."""
    assembly = assemble(*load(scenario_id))
    seen = recording(assembly.bus)
    assembly.simulator.run()
    return seen


REPLAYED = "crossover-yard/meet"


def replayed_run(scenario_id: str) -> Recorded:
    """A scenario replayed onto a live run, ticked with no waiting until every
    request it submits has completed — what `tests/bench/test_replay.py`
    runs. The replay's gestures land on no topic of the table."""
    layout, roster, scenario = load(scenario_id)
    assembly = assemble_live(layout, roster)
    seen = recording(assembly.bus)
    Replay(assembly.bus, scenario)
    ticks = 0

    def done() -> bool:
        nonlocal ticks
        ticks += 1
        completed = [t for t, _p in seen if t == "tc49/dispatch/request_completed"]
        return len(completed) == len(scenario.requests) or ticks > 60

    assembly.simulator.run_live(3600.0, sleep=lambda _: None, stop=done)
    return seen


def layout_run() -> Recorded:
    """`layout` on the bench railroad: switched to `automatic`, `topped` in a
    throttle, the rails live, `single` standing in `up_w` facing the
    crossover, an aspect at the signalled end it departs through and `clear`
    at the far end of `dn_e`, the way set and the train moved over it, a pass
    through `dn_e` timed once the start's speed has stopped changing,
    `lit`'s headlights switched on from a second throttle, and one CV request
    passed on and one refused. The detectors
    report every second of the start, so no sensor goes silent in it. Every
    topic the test writes is left out, so what is left is `layout`'s."""
    clock = Clock()
    bus = InProcessBus(clock)
    seen = recording(bus)
    # No point gap (#1127): the move's traction is written at once.
    app = LayoutInterface(bus, railroad(), stock(), clock, point_gap=0.0)
    bus.drain()
    report(bus)
    settle(bus, app, clock)
    switches(bus, "automatic")
    takes(bus, "topped")
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    bus.publish(
        ASPECTS,
        {"aspects": {"up_w.B": "clear", "up_w.A": "stop", "dn_e.B": "clear"}},
    )
    bus.drain()
    align(bus, "crossover", "to_dn")
    move(bus, "single", "crossover", "to_dn", "dn_e", last=True)
    # `up_w` gives no passing speed and `up_w.B` shows `clear`, so the train
    # gains speed toward its maximum the whole time (#1472, #1659).
    for _second in range(16):
        report(bus)
        passing(bus, app, clock, 1.0)
    reads(bus, "dn_e.A", "occupied")
    elapse(clock, 1.0)
    reads(bus, "dn_e.B", "occupied")
    takes(bus, "lit", "second")
    switches_function(bus, "lit", "headlights", True, "second")
    bus.publish(CV_WANTED, {"id": "w-1", "track": "programming", "cv": 8})
    bus.publish(CV_WANTED, {"id": "w-2", "track": "main", "cv": 5, "value": 84})
    bus.drain()
    ours = {
        DRIVING_WANTED,
        FUNCTION_WANTED,
        CV_WANTED,
        TAKE_WANTED,
        DEVICE_TRACK,
        PLACED,
        FACING,
        ASPECTS,
        ALIGN,
        MOVE,
        SENSOR,
    }
    return [(topic, payload) for topic, payload in seen if topic not in ours]


def recording_run() -> Recorded:
    """A scheduler given a store, as `tests/scheduler/test_recording.py`
    builds one: `untitled` made, a drag recorded and its request completed.
    Every topic the test writes is left out, so what is left is the
    scheduler's."""
    bus = test_recording.recording(test_recording.Store())
    seen = recording(bus)
    test_recording.drag(bus, "freight_1", "dn_e")
    test_recording.say(
        bus,
        "tc49/dispatch/request_completed",
        {"id": test_recording.entries(bus)[0]["request"]},
    )
    ours = {
        test_recording.ALLOCATION,
        test_recording.CLOCK,
        test_recording.POWER,
        test_recording.WANTED,
        "tc49/dispatch/request_completed",
    }
    return [(topic, payload) for topic, payload in seen if topic not in ours]


def loading_run() -> Recorded:
    """A scheduler given a store, as `tests/scheduler/test_loading.py`
    builds one: `evening` loaded with `express_2` standing elsewhere, the
    request to its start block completed and the train there, power on, and
    the entry at 06:02 released. Every topic the test writes is left out,
    so what is left is the scheduler's."""
    entry = Entry(test_recording.at("06:02"), "freight_1", ("dn_e",))
    bus = test_loading.standing(test_recording.Store(test_loading.evening(entry)))
    seen = recording(bus)
    test_loading.load(bus)
    test_recording.say(
        bus, "tc49/dispatch/request_completed", {"id": test_loading.TO_START}
    )
    test_recording.allocation(bus, test_loading.AT_START)
    test_recording.power(bus, "on")
    test_recording.clock(bus, "06:00")
    test_recording.clock(bus, "06:02")
    ours = {
        test_recording.ALLOCATION,
        test_recording.CLOCK,
        test_recording.POWER,
        test_recording.TIMETABLE_WANTED,
        "tc49/dispatch/request_completed",
    }
    return [(topic, payload) for topic, payload in seen if topic not in ours]


def stopping_run() -> Recorded:
    """A scheduler given a store, as `tests/scheduler/test_loading.py`
    builds one: `evening` running with both trains where it starts them,
    the entry at 06:02 released, the timetable stopped with that request in
    flight, and the request then completed, so `stop.trains` names both
    trains. Every topic the test writes is left out, so what is left is the
    scheduler's."""
    entry = Entry(test_recording.at("06:02"), "freight_1", ("dn_e",))
    store = test_recording.Store(
        test_loading.evening(entry, trains=test_loading.IN_PLACE)
    )
    bus = test_loading.standing(store)
    seen = recording(bus)
    test_loading.load(bus)
    test_recording.power(bus, "on")
    test_recording.clock(bus, "06:00")
    test_recording.clock(bus, "06:02")
    test_loading.stop(bus)
    test_recording.say(
        bus,
        "tc49/dispatch/request_completed",
        {"id": test_recording.entries(bus)[0]["request"]},
    )
    assert len(test_recording.row(bus)["stop"]["trains"]) == 2
    ours = {
        test_recording.ALLOCATION,
        test_recording.CLOCK,
        test_recording.POWER,
        test_recording.TIMETABLE_WANTED,
        test_recording.STOP_WANTED,
        "tc49/dispatch/request_completed",
    }
    return [(topic, payload) for topic, payload in seen if topic not in ours]


def curves_run() -> Recorded:
    """A `curves` app as `tests/curves/test_curves.py` builds one: a
    locomotive at "11" and a stub store, handed one timed pass, and one
    decoder set up against a pretend decoder and adjusted on the main after a
    second pass. The passes, the requests and the pretend
    decoder's answers are the test's and left out, so what is left is the
    app's."""
    running = test_curves.Running(test_curves.Store())
    seen = recording(running.bus)
    running.say(test_curves.PASS_TIMED, test_curves.timed())
    PretendDecoder(running.bus, LENZ)
    running.say(DECODER_WANTED, {"addr": "11", "action": "setup"})
    running.now += timedelta(seconds=1)
    running.say(test_curves.PASS_TIMED, test_curves.timed())
    running.say(DECODER_WANTED, {"addr": "11", "action": "adjust"})
    ours = {test_curves.PASS_TIMED, DECODER_WANTED, CV_ANSWERED}
    return [(topic, payload) for topic, payload in seen if topic not in ours]


@pytest.fixture(scope="module")
def runs() -> dict[str, Recorded]:
    recorded = {scenario: bench_run(scenario) for scenario in scenario_ids()}
    recorded[f"{REPLAYED}, replayed"] = replayed_run(REPLAYED)
    recorded["layout"] = layout_run()
    recorded["recording"] = recording_run()
    recorded["loading"] = loading_run()
    recorded["stopping"] = stopping_run()
    recorded["curves"] = curves_run()
    return recorded


def test_the_curves_run_writes_on_the_main_and_ends_its_adjust_done(
    runs: dict[str, Recorded],
) -> None:
    """So the readers test reads the frames of an `adjust`."""
    seen = runs["curves"]
    requests = [cv_request(p) for topic, p in seen if topic == CV_WANTED]
    on_main = [
        (one.cv, one.value)
        for one in requests
        if one is not None and (one.track, one.addr) == ("main", "11")
    ]
    assert on_main == [(6, 18), (5, 35)]
    rows = [setup_row(p) for topic, p in seen if topic == "tc49/curves/state/setup/11"]
    assert [(row.action, row.state, row.detail) for row in rows if row][-2:] == [
        ("adjust", "running", None),
        ("adjust", "done", "CV 5 from 255 to 35"),
    ]


def rule_for(topic: str) -> Rule | None:
    return next((rule for rule in TABLE if matches(rule.topic, topic)), None)


def test_every_topic_in_the_table_has_a_recorded_frame(
    runs: dict[str, Recorded],
) -> None:
    """Otherwise the readers test would pass for nothing having been
    published."""
    heard = {topic for seen in runs.values() for topic, _payload in seen}
    unheard = [
        rule.topic
        for rule in TABLE
        if not any(matches(rule.topic, topic) for topic in heard)
    ]
    assert not unheard, f"no app wrote a frame on: {', '.join(unheard)}"


def test_every_frame_an_app_writes_passes_its_reader(
    runs: dict[str, Recorded],
) -> None:
    """Dropped, fallen back to a default, or a map entry dropped, added or
    changed — as published or after JSON — and the topic, the reader and
    the frame are named. Each distinct failure once, however often a run repeats it."""
    failures: dict[str, None] = {}
    for run, seen in runs.items():
        for topic, payload in seen:
            rule = rule_for(topic)
            if rule is None:
                continue
            for how, frame in (
                ("as published", payload),
                ("after JSON", json.loads(json.dumps(payload))),
            ):
                if not rule.passes(cast(Frame, frame)):
                    failures[
                        f"{topic}: {rule.reader} refused {frame!r} {how}" f" (in {run})"
                    ] = None
    assert not failures, "\n".join(failures)
