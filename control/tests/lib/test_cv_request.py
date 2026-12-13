"""A CV request and its answer: `tc49/layout/cv_wanted`, `cv_asked` and
`cv_answered`, how each is read and said (rails49/.github#116, #1612)."""

import json

import pytest

from tc49.lib.cv_request import (
    CvAnswer,
    CvRequest,
    cv_answer,
    cv_request,
    said_answer,
    said_request,
)
from tc49.lib.inventory import MAIN, PROGRAMMING

READ: dict[str, object] = {"id": "k3x9-1", "track": "programming", "cv": 8}
"""A read on the programming track."""

WRITE: dict[str, object] = {
    "id": "k3x9-2",
    "track": "main",
    "addr": "11",
    "cv": 5,
    "value": 84,
}
"""A write on the main to the decoder at address 11."""

ANSWERED: dict[str, object] = {"id": "k3x9-1", "cv": 8, "value": 151}
REFUSED: dict[str, object] = {
    "id": "k3x9-2",
    "cv": 5,
    "failed": "track power is not on",
}
UNREAD: dict[str, object] = {"id": "k3x9-3", "failed": "the request could not be read"}
"""A `failed` answer to a request that could not be read: it has no `cv`."""


def test_a_request_reads_as_the_request_it_states() -> None:
    """As published and as a broker hands it over."""
    read = CvRequest("k3x9-1", PROGRAMMING, 8)
    write = CvRequest("k3x9-2", MAIN, 5, 84, "11")
    assert cv_request(READ) == read
    assert cv_request(WRITE) == write
    assert cv_request(json.loads(json.dumps(READ))) == read
    assert cv_request(json.loads(json.dumps(WRITE))) == write


def test_a_request_reads_at_the_ends_of_its_ranges() -> None:
    assert cv_request({**READ, "cv": 1}) == CvRequest("k3x9-1", PROGRAMMING, 1)
    assert cv_request({**READ, "cv": 1024}) == CvRequest("k3x9-1", PROGRAMMING, 1024)
    assert cv_request({**WRITE, "value": 0}) == CvRequest("k3x9-2", MAIN, 5, 0, "11")
    assert cv_request({**WRITE, "value": 255}) == CvRequest(
        "k3x9-2", MAIN, 5, 255, "11"
    )


def test_a_request_layout_refuses_still_reads() -> None:
    """The reader does not check `track` against `addr` and `value`: `layout`
    answers these, and needs the `id` and the `cv` to."""
    assert cv_request({**READ, "track": "main"}) == CvRequest("k3x9-1", MAIN, 8)
    no_addr = {key: value for key, value in WRITE.items() if key != "addr"}
    assert cv_request(no_addr) == CvRequest("k3x9-2", MAIN, 5, 84)
    assert cv_request({**READ, "addr": "11"}) == CvRequest(
        "k3x9-1", PROGRAMMING, 8, addr="11"
    )


def test_a_field_the_contract_does_not_name_is_ignored() -> None:
    assert cv_request({**READ, "junk": 1}) == cv_request(READ)


def _without(payload: dict[str, object], key: str) -> dict[str, object]:
    return {name: value for name, value in payload.items() if name != key}


@pytest.mark.parametrize(
    "payload",
    [
        "read CV 8",  # not an object
        _without(READ, "id"),
        {**READ, "id": ""},
        {**READ, "id": 7},
        _without(READ, "track"),
        {**READ, "track": "siding"},
        _without(READ, "cv"),
        {**READ, "cv": 0},
        {**READ, "cv": 1025},
        {**READ, "cv": 5.0},  # a whole number is written as one
        {**READ, "cv": True},
        {**READ, "cv": "5"},
        {**WRITE, "value": -1},
        {**WRITE, "value": 256},
        {**WRITE, "value": 84.0},
        {**WRITE, "value": True},
        {**WRITE, "value": None},  # null is no value
        {**WRITE, "addr": ""},
        {**WRITE, "addr": 11},  # an address is a string
        {**WRITE, "addr": None},
    ],
)
def test_a_payload_stating_no_request_reads_as_none(payload: object) -> None:
    assert cv_request(payload) is None


def test_an_answer_reads_as_the_answer_it_states() -> None:
    """As published and as a broker hands it over."""
    answers = {
        "answered": (ANSWERED, CvAnswer("k3x9-1", 8, value=151)),
        "refused": (REFUSED, CvAnswer("k3x9-2", 5, failed="track power is not on")),
        "unread": (
            UNREAD,
            CvAnswer("k3x9-3", None, failed="the request could not be read"),
        ),
    }
    for payload, read in answers.values():
        assert cv_answer(payload) == read
        assert cv_answer(json.loads(json.dumps(payload))) == read


@pytest.mark.parametrize(
    "payload",
    [
        "151",  # not an object
        _without(ANSWERED, "id"),
        {**ANSWERED, "id": ""},
        {**ANSWERED, "failed": "no"},  # both
        {"id": "k3x9-1", "cv": 8},  # neither
        _without(ANSWERED, "cv"),  # a value with no cv
        {**ANSWERED, "cv": 0},
        {**ANSWERED, "cv": 1025},
        {**ANSWERED, "cv": True},
        {**ANSWERED, "cv": 5.0},
        {**ANSWERED, "value": -1},
        {**ANSWERED, "value": 256},
        {**ANSWERED, "value": True},
        {**ANSWERED, "value": 3.0},
        {**REFUSED, "failed": ""},
        {**REFUSED, "failed": 7},
    ],
)
def test_a_payload_stating_no_answer_reads_as_none(payload: object) -> None:
    assert cv_answer(payload) is None


@pytest.mark.parametrize("payload", [READ, WRITE])
def test_a_said_request_reads_back_as_itself(payload: dict[str, object]) -> None:
    read = cv_request(payload)
    assert read is not None
    assert said_request(read) == payload


def test_a_said_request_keeps_the_rows_order() -> None:
    read = cv_request(WRITE)
    assert read is not None
    assert list(said_request(read)) == ["id", "track", "addr", "cv", "value"]


@pytest.mark.parametrize("payload", [ANSWERED, REFUSED, UNREAD])
def test_a_said_answer_reads_back_as_itself(payload: dict[str, object]) -> None:
    read = cv_answer(payload)
    assert read is not None
    assert said_answer(read) == payload
