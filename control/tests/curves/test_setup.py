"""The `curves` app's decoder setup on the in-process bus (#1620).

A `WithDecoder` builds the app as `tests/curves/test_curves.py` does, with a
pretend decoder on its bus answering each CV request from a table, and reads
the setup rows the app publishes. A read is `(cv, None)` in `asks()`.
"""

import re
from dataclasses import replace
from datetime import timedelta

import pytest

from tc49.lib.bus import Payload
from tc49.lib.cv_request import CV_ANSWERED, CV_WANTED, cv_request
from tc49.lib.decoder_setup import DECODER_WANTED, SetupRow, setup_topic
from tc49.lib.decoders import Decoder, Measurement
from tc49.lib.inventory import PROGRAMMING, DecoderAction, SetupState
from tc49.lib.makes import shipped
from tc49.lib.speed_curve import assumed
from tests.curves.decoder import DH, ESU, KATO, LENZ, NO_ACK, WithDecoder
from tests.curves.test_curves import NOW, PASS_TIMED, timed

SETUP = DecoderAction.SETUP
DONE = SetupState.DONE
FAILED = SetupState.FAILED
RUNNING = SetupRow("11", SETUP, SetupState.RUNNING)
AT = "2026-12-02T20:14:05Z"
CURVE = "tc49/curves/state/curve/11"

LENZ_ASKS = [
    (29, None),
    (1, None),
    (8, None),
    (7, None),
    (3, 0),
    (4, 0),
    (29, None),
    (29, 10),
    (51, None),
    (51, 0),
    (2, None),
    (5, 255),
    (6, 128),
]
LENZ_CVS = {2: 1, 3: 0, 4: 0, 5: 255, 6: 128, 29: 10, 51: 0}
ESU_ASKS = [
    (29, None),
    (1, None),
    (8, None),
    (7, None),
    (31, 0),
    (32, 255),
    (261, None),
    (262, None),
    (263, None),
    (264, None),
    (3, 0),
    (4, 0),
    (23, 0),
    (24, 0),
    (66, 0),
    (95, 0),
    (111, 0),
    (252, 0),
    (254, 0),
    (29, None),
    (29, 14),
    (27, None),
    (27, 24),
    (2, None),
    (5, 255),
    (6, 129),
]

ONE = Measurement(
    "2026-12-01T10:00:00Z", 0.5, "forward", 100.0, "b", "b.A", 2.0, 200, 1
)
TWO = Measurement("2026-12-01T10:01:00Z", 0.3, "reverse", 50.0, "b", "b.B", 4.0, 200, 1)


@pytest.mark.parametrize(
    ("cvs", "asks", "make", "set_cvs", "detail"),
    [
        (
            DH,
            [(29, None), (1, None), (8, None), (7, None), (261, None)]
            + [(cv, 0) for cv in (3, 4, 48, 63, 66, 95, 124, 154, 155)]
            + [(5, 127)],
            "doehler-haass-dh05c",
            {3: 0, 4: 0, 5: 127, 48: 0, 63: 0, 66: 0, 95: 0, 124: 0, 154: 0, 155: 0},
            "Döhler & Haass DH05C: CV 5 at 127",
        ),
        (
            LENZ,
            LENZ_ASKS,
            "lenz-silver-plus-mini",
            LENZ_CVS,
            "Lenz Silver+ mini: CV 5 at 255",
        ),
        (
            ESU,
            ESU_ASKS,
            "esu-lokpilot-5-micro-dcc",
            {2: 3, 3: 0, 4: 0, 5: 255, 6: 129, 23: 0, 24: 0, 27: 24, 29: 14}
            | {66: 0, 95: 0, 111: 0, 252: 0, 254: 0},
            "ESU LokPilot 5 micro DCC: CV 5 at 255",
        ),
        (
            KATO,
            [(29, None), (1, None), (8, None), (7, None)]
            + [(3, 0), (4, 0), (65, 0), (66, 0), (95, 0)]
            + [(29, None), (29, 6), (54, None), (54, 0), (2, None), (5, 255)]
            + [(6, 128)],
            "kato-em13",
            {2: 0, 3: 0, 4: 0, 5: 255, 6: 128, 29: 6, 54: 0, 65: 0, 66: 0, 95: 0},
            "Kato EM13: CV 5 at 255",
        ),
    ],
    ids=["DH", "LENZ", "ESU", "KATO"],
)
def test_each_shipped_make_is_recognised_and_set_up(
    cvs: dict[int, int],
    asks: list[tuple[int, int | None]],
    make: str,
    set_cvs: dict[int, int],
    detail: str,
) -> None:
    setting = WithDecoder(cvs)

    setting.wants("setup")

    assert setting.asks() == asks
    assert setting.rows == [RUNNING, SetupRow("11", SETUP, DONE, detail)]
    assert setting.store.put == [Decoder("11", (), make, set_cvs, AT)]
    for cv, value in asks:
        if value is not None:
            assert setting.decoder.cvs[cv] == value


def test_each_request_is_on_the_programming_track_with_its_own_id() -> None:
    setting = WithDecoder(LENZ)
    frames: list[Payload] = []
    setting.running.bus.subscribe(CV_WANTED, lambda topic, p: frames.append(p))

    setting.wants("setup")

    read = [cv_request(frame) for frame in frames]
    assert len(read) == 13
    ids: list[str] = []
    for request in read:
        assert request is not None
        assert (request.track, request.addr) == (PROGRAMMING, None)
        ids.append(request.id)
    assert len(set(ids)) == 13
    counted = [re.fullmatch(r"[0-9a-f]{8}-(\d+)", one) for one in ids]
    assert [int(found.group(1)) for found in counted if found] == list(range(1, 14))


def test_a_bit_is_changed_and_the_rest_of_the_cv_kept() -> None:
    setting = WithDecoder({**LENZ, 29: 26, 51: 131})

    setting.wants("setup")

    assert (29, 10) in setting.asks()
    assert (51, 3) in setting.asks()
    [record] = setting.store.put
    assert record.cvs is not None
    assert (record.cvs[29], record.cvs[51]) == (10, 3)


def test_a_long_address_is_read_from_cv_17_and_18() -> None:
    setting = WithDecoder({**LENZ, 29: 42, 17: 192, 18: 11})

    setting.wants("setup")

    assert setting.asks()[:3] == [(29, None), (17, None), (18, None)]
    assert (1, None) not in setting.asks()
    assert (29, 42) in setting.asks()
    assert setting.rows[-1].state == DONE


def test_the_wrong_address_fails_before_anything_is_written() -> None:
    setting = WithDecoder({**LENZ, 1: 3})

    setting.wants("setup")

    assert setting.rows[-1] == SetupRow(
        "11",
        SETUP,
        FAILED,
        "the decoder on the programming track has address 3, not 11",
    )
    assert setting.asks() == [(29, None), (1, None)]
    assert setting.store.put == []


def test_the_wrong_long_address_fails() -> None:
    setting = WithDecoder({**LENZ, 29: 42, 17: 196, 18: 210})

    setting.wants("setup")

    assert setting.rows[-1].detail == (
        "the decoder on the programming track has address 1234, not 11"
    )


def test_a_decoder_no_make_matches_fails() -> None:
    setting = WithDecoder({**LENZ, 8: 13, 7: 0})

    setting.wants("setup")

    assert setting.rows[-1] == SetupRow(
        "11",
        SETUP,
        FAILED,
        "no make matches CV 8 = 13, CV 7 = 0; makes with that CV 8: none",
    )
    assert setting.asks()[-1] == (7, None)


def test_a_product_that_does_not_match_fails() -> None:
    setting = WithDecoder({**ESU, 261: 174})

    setting.wants("setup")

    assert setting.rows[-1].detail == (
        "no make matches CV 8 = 151, CV 7 = 255;"
        " makes with that CV 8: esu-lokpilot-5-micro-dcc"
    )
    assert setting.asks()[-1] == (264, None)
    assert setting.store.put == []


def test_two_makes_that_match_fail_and_write_nothing() -> None:
    other = replace(shipped()["lenz-silver-plus-mini"], make="other")
    setting = WithDecoder(LENZ, makes={**shipped(), "other": other})

    setting.wants("setup")

    assert setting.rows[-1].detail == (
        "more than one make matches CV 8 = 99, CV 7 = 96:"
        " lenz-silver-plus-mini, other"
    )
    assert all(value is None for _cv, value in setting.asks())
    assert setting.decoder.cvs == LENZ


def test_a_make_picked_by_hand_reads_no_cv_8_or_7() -> None:
    setting = WithDecoder(LENZ)

    setting.wants("setup", "nmra")

    assert setting.asks() == [
        (29, None),
        (1, None),
        (3, 0),
        (4, 0),
        (29, None),
        (29, 10),
        (2, None),
        (5, 255),
        (6, 128),
    ]
    assert setting.store.put == [
        Decoder("11", (), "nmra", {2: 1, 3: 0, 4: 0, 5: 255, 6: 128, 29: 10}, AT)
    ]
    assert setting.rows[-1].detail == "NMRA standard CVs: CV 5 at 255"


def test_a_make_no_file_names_fails_after_the_address() -> None:
    setting = WithDecoder(LENZ)

    setting.wants("setup", "other")

    assert setting.rows[-1] == SetupRow(
        "11", SETUP, FAILED, "no decoder make is named 'other'"
    )
    assert setting.asks() == [(29, None), (1, None)]


def step(ask: tuple[int, int | None]) -> str:
    cv, value = ask
    return f"reading CV {cv}" if value is None else f"writing {value} to CV {cv}"


PLACES = [("LENZ", n) for n in range(13)] + [("ESU", 4), ("ESU", 6)]
TABLES = {"LENZ": (LENZ, LENZ_ASKS), "ESU": (ESU, ESU_ASKS)}


@pytest.mark.parametrize(("table", "n"), PLACES)
def test_a_failed_answer_ends_the_action_and_keeps_the_record(
    table: str, n: int
) -> None:
    cvs, asks = TABLES[table]
    held = Decoder("11", (ONE,))
    setting = WithDecoder(cvs, held)
    setting.decoder.failing = {n: NO_ACK}
    setting.running.heard.clear()

    setting.wants("setup")

    assert setting.rows[-1] == SetupRow(
        "11", SETUP, FAILED, f"{step(asks[n])}: no acknowledgement from the decoder"
    )
    assert len(setting.decoder.asked) == n + 1
    assert setting.store.put == []
    assert setting.store.held["11"] == held
    assert setting.running.heard == []


def test_a_failed_write_names_the_value_and_the_cv() -> None:
    setting = WithDecoder(LENZ)
    setting.decoder.failing = {7: NO_ACK}

    setting.wants("setup")

    assert setting.rows[-1].detail == (
        "writing 10 to CV 29: no acknowledgement from the decoder"
    )


@pytest.mark.parametrize(("table", "n"), PLACES)
def test_no_answer_within_15_s_ends_the_action_and_a_late_one_is_ignored(
    table: str, n: int
) -> None:
    cvs, asks = TABLES[table]
    held = Decoder("11", (ONE,))
    setting = WithDecoder(cvs, held)
    setting.decoder.silent = {n}
    running = setting.running

    setting.wants("setup")
    assert setting.rows[-1] == RUNNING
    published = len(setting.rows)

    running.now = NOW + timedelta(seconds=14.9)
    running.app.tick()
    running.bus.drain()
    assert len(setting.rows) == published

    running.now = NOW + timedelta(seconds=15)
    running.app.tick()
    running.bus.drain()
    assert setting.rows[-1] == SetupRow(
        "11", SETUP, FAILED, f"{step(asks[n])}: no answer within 15 s"
    )
    assert setting.store.put == []
    assert setting.store.held["11"] == held

    setting.decoder.answers(n)
    running.bus.drain()
    assert len(setting.decoder.asked) == n + 1
    assert len(setting.rows) == published + 1


def test_an_answer_with_another_id_changes_nothing() -> None:
    setting = WithDecoder(LENZ)
    setting.decoder.silent = {0}
    setting.wants("setup")

    setting.running.say(CV_ANSWERED, {"id": "other-1", "cv": 29, "value": 10})

    assert len(setting.decoder.asked) == 1
    assert setting.rows == [RUNNING]


def test_after_a_failed_action_the_next_runs_to_done() -> None:
    setting = WithDecoder(LENZ)
    setting.decoder.failing = {3: NO_ACK}
    setting.wants("setup")
    assert setting.rows[-1].state == FAILED

    setting.decoder.failing = {}
    setting.wants("setup")

    assert setting.rows[-1].state == DONE


def test_a_request_while_an_action_runs_is_dropped() -> None:
    setting = WithDecoder(LENZ)
    setting.decoder.silent = {0}
    setting.wants("setup")

    setting.wants("setup")

    assert setting.rows == [RUNNING]
    assert len(setting.decoder.asked) == 1


@pytest.mark.parametrize(
    "wanted",
    [
        {"addr": "12", "action": "setup"},
        {"addr": "7", "action": "setup"},
        {"addr": "11", "action": "reset"},
    ],
    ids=["a freight car", "no car", "no such action"],
)
def test_a_request_for_no_locomotive_or_no_action_is_dropped(
    wanted: Payload,
) -> None:
    setting = WithDecoder(LENZ)

    setting.running.say(DECODER_WANTED, wanted)

    assert setting.rows == []
    assert setting.decoder.asked == []


def test_a_read_of_a_decoder_that_is_set_up_is_dropped() -> None:
    setting = WithDecoder(LENZ, Decoder("11", (), "lenz-silver-plus-mini", LENZ_CVS))

    setting.wants("read")

    assert setting.rows == []
    assert setting.decoder.asked == []


def test_a_decoder_set_before_is_set_again_with_no_measurements() -> None:
    before = Decoder(
        "11",
        (ONE, TWO),
        "lenz-silver-plus-mini",
        {2: 1, 3: 0, 4: 0, 5: 84, 6: 43, 29: 10, 51: 0},
        "2026-12-01T10:00:30Z",
    )
    setting = WithDecoder(LENZ, before)
    setting.running.heard.clear()

    setting.wants("setup")

    assert setting.store.put == [
        Decoder("11", (), "lenz-silver-plus-mini", LENZ_CVS, AT)
    ]
    assert setting.running.curves() == [(CURVE, assumed("11", "N"))]


def test_the_record_is_written_and_the_curve_row_published_before_done() -> None:
    setting = WithDecoder(LENZ)
    running = setting.running
    seen: list[str] = []
    put = setting.store.put_decoder

    def watched(decoder: Decoder) -> Decoder:
        seen.append(str(running.bus.last_values[setup_topic("11")]["state"]))
        return put(decoder)

    setting.store.put_decoder = watched
    topics: list[str] = []
    running.bus.subscribe("tc49/curves/state/#", lambda topic, p: topics.append(topic))
    running.bus.drain()
    topics.clear()

    setting.wants("setup")

    assert seen == ["running"]
    assert topics == [setup_topic("11"), CURVE, setup_topic("11")]
    assert setting.rows[-1].state == DONE


def test_a_record_the_store_refuses_fails_and_publishes_no_curve_row() -> None:
    setting = WithDecoder(LENZ)
    setting.store.refusing = ValueError("no")
    setting.running.heard.clear()

    setting.wants("setup")

    assert setting.rows[-1] == SetupRow("11", SETUP, FAILED, "writing the record: no")
    assert setting.running.heard == []
    assert "setup of '11' failed: writing the record: no" in setting.running.said


def test_a_pass_timed_while_a_setup_runs_is_dropped_at_its_end() -> None:
    setting = WithDecoder(LENZ)
    running = setting.running
    setting.decoder.silent = {5}
    setting.wants("setup")

    running.say(PASS_TIMED, timed())
    assert len(setting.store.added) == 1
    last = running.curves()[-1][1]
    assert last is not None and last.measurements == 1

    setting.decoder.silent.clear()
    setting.decoder.answers(5)
    running.bus.drain()

    assert setting.rows[-1].state == DONE
    assert setting.store.put[0].measurements == ()
    last = running.curves()[-1][1]
    assert last is not None and last.measurements == 0


def test_the_end_of_an_action_is_said_on_the_log() -> None:
    setting = WithDecoder(LENZ)

    setting.wants("setup")

    assert "setup of '11' done: Lenz Silver+ mini: CV 5 at 255" in setting.running.said
