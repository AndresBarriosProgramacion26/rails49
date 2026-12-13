"""Tests of a decoder's document: what one locomotive has measured (#1476,
#1542)."""

from dataclasses import replace
from typing import cast

import pytest

from tc49.lib.decoders import (
    Decoder,
    Measurement,
    address,
    appended,
    fraction_bin,
    kept_decoder,
    measurement,
    passes_since,
    rescaled,
)

PASS = {
    "at": "2026-12-02T20:14:05Z",
    "fraction": 0.3,
    "direction": "forward",
    "speed": 707.7,
    "block": "up_w",
    "entry": "up_w.A",
    "seconds": 2.402,
    "length": 1700,
    "cars": 4,
}


def timed(direction: str, second: int, fraction: float = 0.5) -> Measurement:
    return Measurement(
        f"2026-12-02T20:{second // 60:02d}:{second % 60:02d}Z",
        fraction,
        direction,
        100.0,
        "up_w",
        "up_w.B",
        2.0,
        200,
        3,
    )


SET = Decoder(
    "3",
    (timed("forward", 5),),
    "lenz-silver-plus-mini",
    {2: 2, 3: 0, 5: 255, 6: 129, 29: 6},
    "2026-12-02T20:00:01Z",
)


def test_the_51st_of_a_bin_drops_that_bins_oldest_whatever_its_direction() -> None:
    other = tuple(timed("forward", s, 0.3) for s in range(3))
    directions = ("forward", "reverse")
    full = tuple(timed(directions[s % 2], s, 0.52) for s in range(3, 53))
    decoder = Decoder("11", other + full)

    newest = timed("forward", 3500, 0.54)
    after = appended(decoder, newest)

    assert after.measurements == other + full[1:] + (newest,)


def test_a_record_with_51_in_one_bin_is_refused() -> None:
    doc = Decoder("11", tuple(timed("forward", s) for s in range(51))).document()
    with pytest.raises(ValueError, match="51"):
        kept_decoder(doc, "11")


def test_a_record_with_50_in_each_of_two_bins_reads() -> None:
    measurements = tuple(timed("forward", s, 0.5) for s in range(50)) + tuple(
        timed("reverse", s, 0.9) for s in range(50, 100)
    )
    doc = Decoder("11", measurements).document()
    assert kept_decoder(doc, "11").measurements == measurements


@pytest.mark.parametrize(
    ("fraction", "expected"),
    [(0.01, 0), (0.05, 1), (0.15, 3), (0.35, 7), (0.6, 12), (0.7, 14), (0.95, 19)],
)
def test_a_fraction_falls_in_the_bin_of_its_twentieth(
    fraction: float, expected: int
) -> None:
    assert fraction_bin(fraction) == expected


def test_fraction_1_falls_in_the_last_bin_with_095() -> None:
    assert fraction_bin(1.0) == fraction_bin(0.95) == 19


def test_a_bin_under_50_keeps_every_measurement() -> None:
    decoder = Decoder("11", (timed("forward", 0),))
    after = appended(decoder, timed("reverse", 1))
    assert after == Decoder("11", (timed("forward", 0), timed("reverse", 1)))


@pytest.mark.parametrize(
    "decoder",
    [
        Decoder("11", ()),
        Decoder("3", (timed("forward", 0), timed("reverse", 1))),
        SET,
    ],
)
def test_a_decoder_reads_back_from_its_document(decoder: Decoder) -> None:
    assert kept_decoder(decoder.document(), decoder.addr) == decoder


def test_a_decoder_never_set_has_no_make_cvs_or_set_at() -> None:
    decoder = Decoder("11", ())
    assert (decoder.make, decoder.cvs, decoder.set_at) == (None, None, None)


def test_a_document_of_addr_and_measurements_reads() -> None:
    doc = {"addr": "11", "measurements": [PASS]}
    assert kept_decoder(doc, "11") == Decoder("11", (measurement(PASS),))


@pytest.mark.parametrize("extra", [{"top_speed": 120}, {"x": 1}])
def test_a_document_with_another_field_is_refused(extra: dict[str, object]) -> None:
    """The refusal names the fields a document has."""
    with pytest.raises(ValueError, match="'addr', 'measurements' and optionally"):
        kept_decoder({"addr": "11", **extra, "measurements": []}, "11")


def test_a_document_missing_a_field_is_refused() -> None:
    with pytest.raises(ValueError, match="'addr', 'measurements' and optionally"):
        kept_decoder({"addr": "11"}, "11")


def test_the_document_has_its_keys_in_the_contracts_order() -> None:
    doc = Decoder("11", (measurement(PASS),)).document()
    assert list(doc) == ["addr", "measurements"]
    assert doc["measurements"] == [PASS]


def test_a_set_document_has_its_keys_and_cvs_in_the_contracts_order() -> None:
    doc = SET.document()
    assert list(doc) == ["addr", "make", "cvs", "set_at", "measurements"]
    cvs = {"2": 2, "3": 0, "5": 255, "6": 129, "29": 6}
    assert doc["cvs"] == cvs
    assert list(cast(dict[str, int], doc["cvs"])) == list(cvs)


@pytest.mark.parametrize(
    "taken",
    [
        ("make",),
        ("cvs",),
        ("set_at",),
        ("make", "cvs"),
        ("make", "set_at"),
        ("cvs", "set_at"),
    ],
)
def test_a_document_with_one_or_two_of_make_cvs_and_set_at_is_refused(
    taken: tuple[str, ...],
) -> None:
    doc = {key: value for key, value in SET.document().items() if key not in taken}
    with pytest.raises(ValueError, match="'make', 'cvs' and 'set_at' together"):
        kept_decoder(doc, "3")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("make", "other"),
        ("make", 3),
        ("make", None),
        ("cvs", {}),
        ("cvs", []),
        ("cvs", {"05": 1}),
        ("cvs", {"0": 1}),
        ("cvs", {"1025": 1}),
        ("cvs", {5: 84}),
        ("cvs", {"x": 1}),
        ("cvs", {"5": 256}),
        ("cvs", {"5": -1}),
        ("cvs", {"5": True}),
        ("cvs", {"5": 84.0}),
        ("set_at", "yesterday"),
        ("set_at", "2026-13-01T00:00:00Z"),
        ("set_at", 0),
    ],
)
def test_a_set_field_the_contract_refuses_names_the_field(
    field: str, value: object
) -> None:
    with pytest.raises(ValueError, match=f"'{field}'"):
        kept_decoder({**SET.document(), field: value}, "3")


def test_cvs_1_and_1024_with_values_0_and_255_read() -> None:
    doc = {**SET.document(), "cvs": {"1": 0, "1024": 255}}
    assert kept_decoder(doc, "3").cvs == {1: 0, 1024: 255}


def test_a_measurement_appended_keeps_make_cvs_and_set_at() -> None:
    after = appended(SET, timed("reverse", 9))
    assert (after.make, after.cvs, after.set_at) == (SET.make, SET.cvs, SET.set_at)


def test_a_document_filed_under_another_address_is_refused() -> None:
    with pytest.raises(ValueError, match="'12'"):
        kept_decoder({"addr": "13", "measurements": []}, "12")


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"at": "yesterday"}, "at"),
        ({"fraction": 0}, "fraction"),
        ({"fraction": 1.5}, "fraction"),
        ({"fraction": True}, "fraction"),
        ({"direction": "up"}, "direction"),
        ({"speed": 0}, "speed"),
        ({"speed": float("inf")}, "speed"),
        ({"block": ""}, "block"),
        ({"entry": "up_e.A"}, "entry"),
        ({"entry": "up_w"}, "entry"),
        ({"entry": "up_w.C"}, "entry"),
        ({"seconds": 0}, "seconds"),
        ({"seconds": -1.0}, "seconds"),
        ({"seconds": float("inf")}, "seconds"),
        ({"seconds": float("nan")}, "seconds"),
        ({"seconds": True}, "seconds"),
        ({"seconds": "2"}, "seconds"),
        ({"length": 0}, "length"),
        ({"length": 1700.0}, "length"),
        ({"length": 1700.5}, "length"),
        ({"length": True}, "length"),
        ({"cars": 0}, "cars"),
        ({"cars": 2.0}, "cars"),
        ({"extra": 1}, "extra"),
    ],
)
def test_a_measurement_the_contract_refuses_names_the_field(
    change: dict[str, object], field: str
) -> None:
    with pytest.raises((ValueError, TypeError), match=field):
        measurement({**PASS, **change})


@pytest.mark.parametrize("missing", sorted(PASS))
def test_a_measurement_missing_a_field_names_it(missing: str) -> None:
    doc = {key: value for key, value in PASS.items() if key != missing}
    with pytest.raises((ValueError, TypeError), match=missing):
        measurement(doc)


def test_a_measurement_reads_back_from_its_document() -> None:
    one = measurement(PASS)
    assert (one.entry, one.seconds, one.length) == ("up_w.A", 2.402, 1700)
    assert one.document() == PASS
    assert list(one.document()) == list(PASS)


@pytest.mark.parametrize("addr", ["", "a/b", ".x"])
def test_an_address_that_cannot_be_a_file_name_is_refused(addr: str) -> None:
    with pytest.raises(ValueError):
        address(addr)


def test_an_address_is_itself() -> None:
    assert address("11") == "11"


FOUR = tuple(timed("forward", s) for s in (1, 2, 3, 4))


def test_the_passes_since_are_those_after_set_at_in_their_order() -> None:
    assert passes_since(FOUR, "2026-12-02T20:00:02Z") == FOUR[2:]


def test_with_no_set_at_every_pass_counts() -> None:
    assert passes_since(FOUR, None) == FOUR


def test_a_pass_at_the_second_of_set_at_is_not_since() -> None:
    assert passes_since(FOUR, "2026-12-02T20:00:04Z") == ()


def fractions(measurements: tuple[Measurement, ...]) -> list[float]:
    return [one.fraction for one in measurements]


def test_a_rescaled_measurement_keeps_its_at() -> None:
    """Every measurement rescaled is before the new `set_at`."""
    two = tuple(timed("forward", s, 0.3) for s in (1, 2))
    assert passes_since(rescaled(two, 0.5), "2026-12-02T20:00:02Z") == ()


def test_rescaling_divides_each_fraction_and_drops_one_above_1() -> None:
    three = tuple(timed("forward", s, f) for s, f in ((1, 0.2), (2, 0.4), (3, 0.6)))
    assert rescaled(three, 0.5) == (
        replace(three[0], fraction=0.4),
        replace(three[1], fraction=0.8),
    )


@pytest.mark.parametrize(
    ("fraction", "ratio", "expected"),
    [(0.5, 0.5, 1.0), (0.3, 2.0, 0.15), (0.3, 84 / 255, 0.910714)],
)
def test_a_rescaled_fraction_is_rounded_to_six_places(
    fraction: float, ratio: float, expected: float
) -> None:
    (one,) = rescaled((timed("forward", 1, fraction),), ratio)
    assert one.fraction == expected


def test_a_fraction_that_rescales_to_0_is_dropped() -> None:
    assert rescaled((timed("forward", 1, 0.000001),), 4.0) == ()


def test_rescaling_keeps_the_newest_five_of_a_bin() -> None:
    eight = tuple(timed("forward", s, 0.26) for s in range(8))
    assert rescaled(eight, 0.5) == tuple(
        replace(one, fraction=0.52) for one in eight[3:]
    )


def test_rescaling_keeps_five_of_the_new_bin_where_two_bins_fall_in_one() -> None:
    eight = tuple(timed("forward", s, 0.5 if s < 4 else 0.58) for s in range(8))
    after = rescaled(eight, 2.0)
    assert fractions(after) == [0.25, 0.29, 0.29, 0.29, 0.29]
    assert [one.at for one in after] == [one.at for one in eight[3:]]


def test_rescaling_keeps_five_in_each_bin() -> None:
    twelve = tuple(timed("forward", s, 0.26 if s < 6 else 0.46) for s in range(12))
    assert fractions(rescaled(twelve, 0.5)) == [0.52] * 5 + [0.92] * 5


def test_a_record_of_rescaled_measurements_reads() -> None:
    measurements = rescaled(
        tuple(timed("forward", s, 0.1 + s / 100) for s in range(60)), 0.8
    )
    doc = Decoder("11", measurements).document()
    assert kept_decoder(doc, "11").measurements == measurements
