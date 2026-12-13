"""A CV request passed on or refused (rails49/.github#116).

`layout` is the one responder to `cv_wanted`. A request it can read goes out
on `cv_asked` with the same fields, for a translator to serve. It answers
`failed` on `cv_answered` itself, and passes nothing on, for a request whose
shape is wrong or that the railroad's state would make unsafe or lost: what
is wrong with the request comes before the state of the railroad. It keeps
nothing about a request.
"""

import pytest

from tc49.lib.bus import InProcessBus, Payload
from tc49.lib.cv_request import CV_ANSWERED, CV_ASKED, CV_WANTED
from tests.layout.railroad import (
    NEVER_SILENT_S,
    build,
    commanded,
    drains,
    energised,
    faces,
    heard,
    runs,
    speeds,
    stand,
    takes,
    turns,
    wired,
)

READ = {"id": "k3x9-1", "track": "programming", "cv": 8}
WRITE = {"id": "k3x9-2", "track": "main", "addr": "11", "cv": 5, "value": 84}


def asks(bus: InProcessBus, payload: object) -> None:
    """The stock view or `curves` asking to read or write a CV."""
    bus.publish(CV_WANTED, payload)  # type: ignore[arg-type]
    bus.drain()


def listening(
    bus: InProcessBus,
) -> tuple[list[tuple[str, Payload]], list[tuple[str, Payload]]]:
    """Every `cv_asked` and every `cv_answered` from here on."""
    return heard(bus, CV_ASKED), heard(bus, CV_ANSWERED)


def test_a_read_on_the_programming_track_is_passed_on_with_power_off() -> None:
    bus, _app = build()
    asked, answered = listening(bus)
    asks(bus, READ)

    assert asked == [(CV_ASKED, READ)]
    assert answered == []


def test_a_write_on_the_programming_track_is_passed_on_with_power_off() -> None:
    bus, _app = build()
    asked, answered = listening(bus)
    write = {"id": "k3x9-3", "track": "programming", "cv": 3, "value": 0}
    asks(bus, write)

    assert asked == [(CV_ASKED, write)]
    assert answered == []


def test_a_write_on_the_main_is_passed_on_with_its_fields_in_order() -> None:
    bus, _app = build()
    energised(bus)
    asked, answered = listening(bus)
    asks(bus, WRITE)

    assert asked == [(CV_ASKED, WRITE)]
    assert list(asked[0][1]) == ["id", "track", "addr", "cv", "value"]
    assert answered == []


def test_a_field_the_contract_does_not_name_is_left_out() -> None:
    bus, _app = build()
    asked, _answered = listening(bus)
    asks(bus, {**READ, "junk": 1})

    assert asked == [(CV_ASKED, READ)]


def test_nothing_is_kept_so_a_repeat_is_passed_on_again() -> None:
    bus, _app = build()
    asked, _answered = listening(bus)
    asks(bus, READ)
    asks(bus, READ)

    assert asked == [(CV_ASKED, READ), (CV_ASKED, READ)]


@pytest.mark.parametrize(
    ("request_", "answer"),
    [
        (
            {"id": "k3x9-4", "track": "main", "addr": "11", "cv": 8},
            {
                "id": "k3x9-4",
                "cv": 8,
                "failed": "a CV is read on the programming track only",
            },
        ),
        (
            {"id": "k3x9-5", "track": "main", "cv": 5, "value": 84},
            {
                "id": "k3x9-5",
                "cv": 5,
                "failed": "a write on the main needs the decoder's address",
            },
        ),
        (
            {"id": "k3x9-6", "track": "programming", "addr": "11", "cv": 8},
            {
                "id": "k3x9-6",
                "cv": 8,
                "failed": "a request on the programming track names no address",
            },
        ),
    ],
)
def test_a_request_of_the_wrong_shape_is_refused(
    request_: Payload, answer: Payload
) -> None:
    bus, _app = build()
    energised(bus)
    asked, answered = listening(bus)
    asks(bus, request_)

    assert asked == []
    assert answered == [(CV_ANSWERED, answer)]


POWER_NOT_ON = {
    "id": "k3x9-2",
    "cv": 5,
    "failed": "track power must be on for a write on the main",
}


def test_a_write_on_the_main_with_power_off_is_refused() -> None:
    bus, _app = build()
    asked, answered = listening(bus)
    asks(bus, WRITE)

    assert asked == []
    assert answered == [(CV_ANSWERED, POWER_NOT_ON)]


def test_a_write_on_the_main_while_draining_is_refused() -> None:
    bus, _app = build()
    energised(bus)
    drains(bus)
    assert bus.last_values["tc49/layout/state/power"]["power"] == "draining"
    asked, answered = listening(bus)
    asks(bus, WRITE)

    assert asked == []
    assert answered == [(CV_ANSWERED, POWER_NOT_ON)]


def test_the_shape_of_the_request_is_checked_before_the_power() -> None:
    bus, _app = build()
    asked, answered = listening(bus)
    asks(bus, {"id": "k3x9-5", "track": "main", "cv": 5, "value": 84})

    assert asked == []
    assert answered == [
        (
            CV_ANSWERED,
            {
                "id": "k3x9-5",
                "cv": 5,
                "failed": "a write on the main needs the decoder's address",
            },
        )
    ]


def test_a_write_on_the_main_to_a_running_locomotive_is_refused() -> None:
    """Running is the last speed written on the address: `single` at `"3"`
    under way, `"11"` never written and so standing."""
    bus, app, clock = wired(
        sensor_silence_s=NEVER_SILENT_S, throttle_silence_s=NEVER_SILENT_S
    )
    energised(bus)
    written = commanded(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    takes(bus, "single")
    turns(bus, "single", 150)
    assert [speed for addr, speed in speeds(written) if addr == "3"][-1] != 0.0
    asked, answered = listening(bus)
    asks(bus, {**WRITE, "addr": "3"})
    asks(bus, WRITE)

    assert answered == [
        (
            CV_ANSWERED,
            {
                "id": "k3x9-2",
                "cv": 5,
                "failed": "the locomotive must stand still for a write on the main",
            },
        )
    ]
    assert asked == [(CV_ASKED, WRITE)]

    turns(bus, "single", 0)
    runs(bus, app, clock, 1.0)
    assert [speed for addr, speed in speeds(written) if addr == "3"][-1] == 0.0
    asks(bus, {**WRITE, "id": "k3x9-7", "addr": "3"})

    assert asked[-1] == (CV_ASKED, {**WRITE, "id": "k3x9-7", "addr": "3"})


@pytest.mark.parametrize(
    "request_",
    [
        {"id": "k3x9-8", "track": "programming", "cv": 2000},
        {"id": "k3x9-8", "track": "siding", "cv": 8},
    ],
)
def test_a_request_that_cannot_be_read_is_answered_to_its_id(
    request_: Payload,
) -> None:
    """With no `cv`: the request named none that reads."""
    bus, _app = build()
    asked, answered = listening(bus)
    asks(bus, request_)

    assert asked == []
    assert answered == [
        (CV_ANSWERED, {"id": "k3x9-8", "failed": "the request could not be read"})
    ]


@pytest.mark.parametrize(
    "request_",
    [
        {"track": "programming", "cv": 8},
        {**READ, "id": ""},
        {**READ, "id": 7},
        "k3x9-1",
    ],
)
def test_a_request_with_no_id_that_reads_is_dropped(request_: object) -> None:
    """An answer goes to an id, and there is none (ADR-0034)."""
    bus, _app = build()
    asked, answered = listening(bus)
    asks(bus, request_)

    assert asked == []
    assert answered == []
