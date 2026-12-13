"""Decoder setup on the bus: the request `tc49/curves/decoder_wanted`, the
rows `tc49/curves/state/setup/<addr>` and `tc49/curves/state/makes`, and how
each is read (rails49/.github#116)."""

import json

from tc49.lib.decoder_setup import (
    DecoderWanted,
    ListedMake,
    NeverWrite,
    SetupRow,
    listed_makes,
    said_makes,
    said_setup,
    setup_row,
    wanted_decoder,
)
from tc49.lib.inventory import DecoderAction, SetupState


def test_a_request_reads_as_the_action_it_names() -> None:
    assert wanted_decoder({"addr": "11", "action": "setup"}) == DecoderWanted(
        "11", DecoderAction.SETUP, None
    )
    assert wanted_decoder(
        {"addr": "11", "action": "setup", "make": "nmra"}
    ) == DecoderWanted("11", DecoderAction.SETUP, "nmra")
    assert wanted_decoder({"addr": "11", "action": "adjust"}) == DecoderWanted(
        "11", DecoderAction.ADJUST, None
    )


def test_a_field_the_request_does_not_name_changes_nothing() -> None:
    assert wanted_decoder(
        {"addr": "11", "action": "setup", "make": "nmra", "junk": 1}
    ) == DecoderWanted("11", DecoderAction.SETUP, "nmra")


def test_a_request_that_cannot_be_read_is_dropped() -> None:
    whole: dict[str, object] = {"addr": "11", "action": "setup"}

    def without(field: str) -> dict[str, object]:
        return {key: value for key, value in whole.items() if key != field}

    refused: list[object] = [
        None,
        "11",  # not an object
        [whole],
        without("addr"),
        {**whole, "addr": ""},
        {**whole, "addr": 11},
        without("action"),
        {**whole, "action": "reset"},
        {**whole, "action": "read"},
        {**whole, "action": 1},
        {**whole, "make": ""},
        {**whole, "make": None},
        {**whole, "make": 7},
        {"addr": "11", "action": "adjust", "make": "nmra"},
    ]
    for payload in refused:
        assert wanted_decoder(payload) is None, payload


ROWS = (
    SetupRow("11", DecoderAction.SETUP, SetupState.RUNNING),
    SetupRow("11", DecoderAction.ADJUST, SetupState.FAILED, detail="no answer"),
    SetupRow("11", DecoderAction.SETUP, SetupState.DONE, detail="Lenz: CV 5 at 255"),
)


def test_a_said_setup_row_reads_back_as_itself() -> None:
    for row in ROWS:
        assert setup_row(said_setup(row)) == row, row


def test_a_said_setup_row_reads_back_after_a_json_round_trip() -> None:
    for row in ROWS:
        payload = json.loads(json.dumps({"at": 31.0, **said_setup(row)}))
        assert setup_row(payload) == row, row


def test_a_setup_row_says_nothing_optional_it_does_not_have() -> None:
    row = SetupRow("11", DecoderAction.SETUP, SetupState.RUNNING)
    assert said_setup(row) == {"addr": "11", "action": "setup", "state": "running"}


def test_a_done_setup_row_says_its_action_state_and_detail_and_nothing_else() -> None:
    row = SetupRow("11", DecoderAction.ADJUST, SetupState.DONE, "CV 5 from 255 to 84")
    assert said_setup(row) == {
        "addr": "11",
        "action": "adjust",
        "state": "done",
        "detail": "CV 5 from 255 to 84",
    }


def test_a_setup_row_that_cannot_be_read_is_dropped() -> None:
    whole: dict[str, object] = {
        "at": 31.0,
        "addr": "11",
        "action": "setup",
        "state": "done",
    }

    def without(field: str) -> dict[str, object]:
        return {key: value for key, value in whole.items() if key != field}

    refused: list[object] = [
        None,
        "11",
        [whole],
        without("addr"),
        {**whole, "addr": ""},
        {**whole, "addr": 11},
        without("action"),
        {**whole, "action": "reset"},
        {**whole, "action": "read"},
        without("state"),
        {**whole, "state": "waiting"},
        {**whole, "detail": 7},
    ]
    for payload in refused:
        assert setup_row(payload) is None, payload


MAKES = (
    ListedMake(
        "esu-lokpilot-5-micro-dcc",
        "ESU LokPilot 5 micro DCC",
        (NeverWrite(8), NeverWrite(54, 0)),
    ),
    ListedMake("nmra", "NMRA standard CVs", (NeverWrite(8),)),
)


def test_said_makes_read_back_as_themselves() -> None:
    assert listed_makes(said_makes(MAKES)) == MAKES
    payload = json.loads(json.dumps({"at": 3.0, **said_makes(list(MAKES))}))
    assert listed_makes(payload) == MAKES


def test_a_never_write_says_its_value_only_where_it_has_one() -> None:
    assert said_makes(MAKES) == {
        "makes": [
            {
                "make": "esu-lokpilot-5-micro-dcc",
                "name": "ESU LokPilot 5 micro DCC",
                "never": [{"cv": 8}, {"cv": 54, "value": 0}],
            },
            {"make": "nmra", "name": "NMRA standard CVs", "never": [{"cv": 8}]},
        ]
    }


def test_no_makes_read_as_none_listed() -> None:
    assert listed_makes({"makes": []}) == ()


def test_a_makes_row_that_cannot_be_read_is_dropped() -> None:
    good: dict[str, object] = {"make": "nmra", "name": "NMRA", "never": []}

    def entry(**fields: object) -> dict[str, object]:
        return {"makes": [{**good, **fields}]}

    def never(*writes: object) -> dict[str, object]:
        return entry(never=list(writes))

    nameless = {key: value for key, value in good.items() if key != "name"}
    unlisted = {key: value for key, value in good.items() if key != "never"}
    refused: list[object] = [
        None,
        "makes",
        [good],
        {},
        {"makes": {}},
        {"makes": ["nmra"]},
        entry(make=""),
        {"makes": [nameless]},
        {"makes": [unlisted]},
        entry(never={}),
        never({}),
        never({"cv": 0}),
        never({"cv": 8, "value": 256}),
        never({"cv": 8, "value": None}),
        {"makes": [good, {**good, "make": ""}]},
    ]
    for payload in refused:
        assert listed_makes(payload) is None, payload
