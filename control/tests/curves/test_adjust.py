"""The `curves` app's `adjust` on the in-process bus (#1622).

A `WithDecoder` builds the app as `tests/curves/test_setup.py` does. The test
roster's locomotive at "11" has the default maximum speed of 60 km/h, so its
throttle maximum is 75 km/h and at scale N the target is 130.208 mm/s.
"""

from dataclasses import replace
from datetime import timedelta

import pytest
from bus.bus import Payload
from bus.inventory import MAIN, DecoderAction, SetupState

from tc49.curves.curves import locomotive_cars, locomotives
from tc49.lib.cv_request import CV_WANTED, cv_request
from tc49.lib.decoder_setup import SetupRow, setup_topic
from tc49.lib.decoders import Decoder, Measurement
from tests.curves.decoder import DH, LENZ, WithDecoder
from tests.curves.test_curves import NOW, SET_AT, SETTINGS, passed, roster

ADJUST = DecoderAction.ADJUST
DONE = SetupState.DONE
FAILED = SetupState.FAILED
RUNNING = SetupRow("11", ADJUST, SetupState.RUNNING)
AT = "2026-12-02T20:14:05Z"


def lenz(top: int, mid: int, *measurements: Measurement, start: int = 1) -> Decoder:
    """A Lenz decoder set at `SET_AT`, its top CV at `top` and its mid CV at
    `mid`."""
    return Decoder(
        "11",
        measurements,
        "lenz-silver-plus-mini",
        {2: start, 3: 0, 4: 0, 5: top, 6: mid, 29: 10, 51: 0},
        SET_AT,
    )


def dh(top: int, *measurements: Measurement) -> Decoder:
    """A Döhler & Haass decoder set at `SET_AT`, its top CV at `top`."""
    return Decoder(
        "11",
        measurements,
        "doehler-haass-dh05c",
        {3: 0, 4: 0, 5: top, 48: 0, 63: 0, 66: 0, 95: 0, 124: 0, 154: 0, 155: 0},
        SET_AT,
    )


def at(m: Measurement, fraction: float) -> Measurement:
    return replace(m, fraction=fraction)


A = passed(10, 0.2, 70.0)
B = passed(40, 0.1, 34.0)
C = passed(50, 0.5, 173.6)
FIRST = lenz(255, 128, A, B, C)
"""f is 0.374348, and 255 * f is 95.46."""


def test_downwards_the_mid_cv_is_written_first() -> None:
    setting = WithDecoder(LENZ, FIRST)

    setting.wants("adjust")

    assert setting.asks() == [(6, 49), (5, 96)]
    assert setting.rows == [
        RUNNING,
        SetupRow("11", ADJUST, DONE, "CV 5 from 255 to 96"),
    ]
    assert setting.store.put == [
        Decoder(
            "11",
            (at(A, 0.53125), at(B, 0.265625)),
            "lenz-silver-plus-mini",
            {2: 1, 3: 0, 4: 0, 5: 96, 6: 49, 29: 10, 51: 0},
            AT,
        )
    ]
    assert (setting.decoder.cvs[5], setting.decoder.cvs[6]) == (96, 49)


def test_each_request_is_a_write_on_the_main_at_the_cars_address() -> None:
    setting = WithDecoder(LENZ, FIRST)
    frames: list[Payload] = []
    setting.running.bus.subscribe(CV_WANTED, lambda topic, p: frames.append(p))

    setting.wants("adjust")

    read = [cv_request(frame) for frame in frames]
    assert len(read) == 2
    for request in read:
        assert request is not None
        assert (request.track, request.addr) == (MAIN, "11")
        assert request.value is not None


def test_upwards_the_top_cv_is_written_first() -> None:
    """The target is above the highest point: f is 0.9 * 130.208 / 72."""
    one, two, three = (
        passed(10, 0.3, 30.0),
        passed(40, 0.5, 40.0),
        passed(50, 0.9, 72.0),
    )
    setting = WithDecoder(LENZ, lenz(84, 43, one, two, three))

    setting.wants("adjust")

    assert setting.asks() == [(5, 137), (6, 69)]
    assert setting.rows[-1] == SetupRow("11", ADJUST, DONE, "CV 5 from 84 to 137")
    [record] = setting.store.put
    assert record.measurements == (
        at(one, 0.183942),
        at(two, 0.306569),
        at(three, 0.551825),
    )


def test_only_the_passes_since_the_decoder_was_set_count() -> None:
    """From the two since, f is 0.566123; from all four the value would be
    44."""
    one, two = passed(10, 0.5, 300.0), passed(20, 0.6, 360.0)
    three, four = passed(40, 0.25, 60.0), passed(50, 0.5, 115.0)
    setting = WithDecoder(LENZ, lenz(120, 61, one, two, three, four))

    setting.wants("adjust")

    assert setting.asks() == [(6, 35), (5, 68)]
    [record] = setting.store.put
    assert record.measurements == (
        at(one, 0.882353),
        at(three, 0.441176),
        at(four, 0.882353),
    )


def test_the_record_keeps_the_newest_5_in_a_bin() -> None:
    many = [passed(s, 0.2, 70.0) for s in range(10, 17)]
    setting = WithDecoder(LENZ, lenz(255, 128, *many, B, C))

    setting.wants("adjust")

    [record] = setting.store.put
    assert record.measurements == (
        *(at(m, 0.53125) for m in many[2:]),
        at(B, 0.265625),
    )


@pytest.mark.parametrize(
    ("cvs", "held", "asks", "detail", "fraction"),
    [
        (
            LENZ,
            lenz(200, 101, passed(40, 0.5, 20.0)),
            [(5, 255), (6, 128)],
            "CV 5 from 200 to 255",
            0.392157,
        ),
        (
            LENZ,
            lenz(100, 55, passed(40, 0.1, 300.0), start=10),
            [(6, 11), (5, 12)],
            "CV 5 from 100 to 12",
            0.833333,
        ),
        (
            {**DH, 5: 30},
            dh(30, passed(40, 0.05, 400.0)),
            [(5, 0)],
            "CV 5 from 30 to 0",
            0.082908,
        ),
    ],
    ids=["full", "start + 2", "low, a ratio scale"],
)
def test_the_new_value_is_held_within_the_makes_range(
    cvs: dict[int, int],
    held: Decoder,
    asks: list[tuple[int, int]],
    detail: str,
    fraction: float,
) -> None:
    setting = WithDecoder(cvs, held)

    setting.wants("adjust")

    assert setting.asks() == asks
    assert setting.rows == [RUNNING, SetupRow("11", ADJUST, DONE, detail)]
    [record] = setting.store.put
    assert record.measurements == (at(held.measurements[0], fraction),)
    assert record.set_at == AT


def test_a_ratio_scale_downwards() -> None:
    """f is 0.542535."""
    one, two = passed(10, 0.2, 50.0), passed(40, 0.5, 120.0)
    setting = WithDecoder(DH, dh(127, one, two))

    setting.wants("adjust")

    assert setting.asks() == [(5, 91)]
    assert setting.rows[-1] == SetupRow("11", ADJUST, DONE, "CV 5 from 127 to 91")
    [record] = setting.store.put
    assert record.measurements == (at(one, 0.366931), at(two, 0.917327))


@pytest.mark.parametrize(
    ("held", "detail"),
    [
        (lenz(84, 43, passed(40, 1.0, 130.2)), "CV 5 stays at 84"),
        (lenz(255, 128, passed(40, 0.5, 20.0)), "CV 5 stays at 255"),
    ],
    ids=["at the target", "already at full"],
)
def test_where_the_value_does_not_change_nothing_is_written(
    held: Decoder, detail: str
) -> None:
    setting = WithDecoder(LENZ, held)
    setting.running.heard.clear()

    setting.wants("adjust")

    assert setting.rows == [RUNNING, SetupRow("11", ADJUST, DONE, detail)]
    assert setting.decoder.asked == []
    assert setting.store.put == []
    assert setting.store.held["11"] == held
    assert setting.running.heard == []


@pytest.mark.parametrize(
    ("held", "detail"),
    [
        (
            lenz(255, 128, passed(10, 0.5, 173.6)),
            "no pass has been timed since the decoder was last set up",
        ),
        (lenz(255, 128), "no pass has been timed since the decoder was last set up"),
        (None, "the decoder is not set up"),
        (Decoder("11", (passed(40, 0.5, 173.6),)), "the decoder is not set up"),
    ],
    ids=["a pass before", "no pass", "no record", "not set"],
)
def test_with_no_pass_since_or_no_setup_it_fails_and_asks_nothing(
    held: Decoder | None, detail: str
) -> None:
    setting = WithDecoder(LENZ) if held is None else WithDecoder(LENZ, held)

    setting.wants("adjust")

    assert setting.rows == [RUNNING, SetupRow("11", ADJUST, FAILED, detail)]
    assert setting.decoder.asked == []
    assert setting.store.put == []


def test_the_target_is_at_the_installations_scale() -> None:
    """At H0 the target is 239.464 mm/s."""
    setting = WithDecoder(LENZ, FIRST)
    setting.running.say(SETTINGS, {"scale": "H0"})

    setting.wants("adjust")

    assert setting.asks() == [(6, 89), (5, 176)]


def test_a_refused_first_write_fails_and_keeps_the_record() -> None:
    setting = WithDecoder(LENZ, FIRST)
    setting.decoder.failing = {0: "track power must be on for a write on the main"}

    setting.wants("adjust")

    assert setting.rows[-1] == SetupRow(
        "11",
        ADJUST,
        FAILED,
        "writing 49 to CV 6: track power must be on for a write on the main",
    )
    assert len(setting.decoder.asked) == 1
    assert setting.store.put == []


def test_a_refused_second_write_leaves_the_first_in_the_decoder() -> None:
    setting = WithDecoder({**LENZ, 5: 255, 6: 128}, FIRST)
    setting.decoder.failing = {
        1: "the locomotive must stand still for a write on the main"
    }

    setting.wants("adjust")

    assert setting.rows[-1] == SetupRow(
        "11",
        ADJUST,
        FAILED,
        "writing 96 to CV 5: the locomotive must stand still for a write on the main",
    )
    assert (setting.decoder.cvs[6], setting.decoder.cvs[5]) == (49, 255)
    assert setting.store.put == []
    assert setting.store.held["11"] == FIRST


def test_no_answer_within_15_s_fails() -> None:
    setting = WithDecoder(LENZ, FIRST)
    setting.decoder.silent = {0}
    running = setting.running
    setting.wants("adjust")

    running.now = NOW + timedelta(seconds=15)
    running.app.tick()
    running.bus.drain()

    assert setting.rows[-1] == SetupRow(
        "11", ADJUST, FAILED, "writing 49 to CV 6: no answer within 15 s"
    )
    assert setting.store.put == []


def test_a_request_while_an_adjust_runs_is_dropped() -> None:
    setting = WithDecoder(LENZ, FIRST)
    setting.decoder.silent = {0}
    setting.wants("adjust")

    setting.wants("adjust")

    assert setting.rows == [RUNNING]
    assert len(setting.decoder.asked) == 1


def test_the_curve_row_is_published_before_done_from_the_rescaled_record() -> None:
    setting = WithDecoder(LENZ, FIRST)
    running = setting.running
    topics: list[str] = []
    running.bus.subscribe("tc49/curves/state/#", lambda topic, p: topics.append(topic))
    running.bus.drain()
    topics.clear()
    running.heard.clear()

    setting.wants("adjust")

    curve = "tc49/curves/state/curve/11"
    assert topics == [setup_topic("11"), curve, setup_topic("11")]
    [(_topic, row)] = running.curves()
    assert row is not None and row.measurements == 2


def test_locomotive_cars_are_the_cars_at_the_locomotives_addresses() -> None:
    cars = locomotive_cars(roster())

    assert cars == {"11": roster().cars["loco"]}
    assert list(cars) == locomotives(roster())
