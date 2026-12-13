"""Tests of the decoder make files and their reader (#1615)."""

import copy
import dataclasses
import re
from typing import Any

import pytest
import yaml

from tc49.lib.makes import (
    MAKES,
    Make,
    Mid,
    Never,
    NotRecognised,
    Product,
    Recognise,
    Straight,
    Top,
    candidates,
    make,
    mid_value,
    recognised,
    shipped,
)

LENZ: dict[str, Any] = {
    "make": "lenz-silver-plus-mini",
    "name": "Lenz Silver+ mini",
    "recognise": {"cv8": 99, "cv7": [96, 96]},
    "straight": [
        {"cv": 3, "value": 0},
        {"cv": 4, "value": 0},
        {"cv": 29, "bit": 4, "value": 0},
        {"cv": 51, "bit": 7, "value": 0},
    ],
    "top": {"cv": 5, "low": 2, "full": 255, "scale": "linear"},
    "mid": {"cv": 6, "start": 2},
    "never": [{"cv": 8}],
}

ESU = "esu-lokpilot-5-micro-dcc"

UNWRITTEN = (1, 7, 8, 17, 18)


def esu() -> dict[str, Any]:
    return yaml.safe_load((MAKES / f"{ESU}.yaml").read_text(encoding="utf-8"))


def lenz(*path: str | int, to: object = ...) -> dict[str, Any]:
    """The Lenz document with the field at `path` set `to` a value, or
    taken out where `to` is left out."""
    doc = copy.deepcopy(LENZ)
    if path:
        inner: Any = doc
        for step in path[:-1]:
            inner = inner[step]
        if to is ...:
            del inner[path[-1]]
        else:
            inner[path[-1]] = to
    return doc


def refused(doc: object, text: str, name: str = "lenz-silver-plus-mini") -> None:
    with pytest.raises(ValueError, match=re.escape(f"make '{name}': {text}")):
        make(doc, name)


def test_shipped_has_the_five_makes_in_sorted_order() -> None:
    assert list(shipped()) == [
        "doehler-haass-dh05c",
        ESU,
        "kato-em13",
        "lenz-silver-plus-mini",
        "nmra",
    ]


def test_the_lenz_file_reads_as_its_make() -> None:
    assert shipped()["lenz-silver-plus-mini"] == Make(
        "lenz-silver-plus-mini",
        "Lenz Silver+ mini",
        Recognise(99, (96, 96), None),
        (Straight(3, 0), Straight(4, 0), Straight(29, 0, 4), Straight(51, 0, 7)),
        Top(5, 2, 255, None),
        Mid(6, 2),
        (Never(8),),
    )


def test_the_lenz_document_reads_as_the_lenz_file() -> None:
    assert make(LENZ, "lenz-silver-plus-mini") == shipped()["lenz-silver-plus-mini"]


def test_the_dh05c_has_a_ratio_scale_no_mid_and_one_product_cv() -> None:
    dh05c = shipped()["doehler-haass-dh05c"]
    assert dh05c.top == Top(5, 0, 127, 1.017)
    assert dh05c.mid is None
    assert dh05c.recognise is not None
    assert dh05c.recognise.product == Product((), (261,), 52)


def test_the_third_make_has_an_index_four_product_cvs_and_a_never_value() -> None:
    third = shipped()[ESU]
    assert third.recognise is not None
    assert third.recognise.product == Product(
        ((31, 0), (32, 255)), (261, 262, 263, 264), 16777391
    )
    assert third.never == (Never(8), Never(54, 0))


def test_nmra_has_no_recognise() -> None:
    assert shipped()["nmra"].recognise is None


@pytest.mark.parametrize("cv", UNWRITTEN)
@pytest.mark.parametrize(
    ("path", "field"),
    [
        (("straight", 0, "cv"), "straight[0].cv"),
        (("top", "cv"), "top.cv"),
        (("mid", "cv"), "mid.cv"),
    ],
)
def test_a_write_of_an_unwritten_cv_is_refused(
    cv: int, path: tuple[str | int, ...], field: str
) -> None:
    refused(lenz(*path, to=cv), f"'{field}' is {cv}, a CV no make file writes")


@pytest.mark.parametrize("cv", UNWRITTEN)
def test_an_index_write_of_an_unwritten_cv_is_refused(cv: int) -> None:
    doc = esu()
    doc["recognise"]["product"]["index"][cv] = 0
    refused(
        doc, f"'recognise.product.index' is {cv}, a CV no make file writes", name=ESU
    )


@pytest.mark.parametrize("cv", UNWRITTEN)
def test_an_unwritten_cv_as_the_start_a_product_cv_or_a_never_reads(cv: int) -> None:
    assert make(lenz("mid", "start", to=cv), "lenz-silver-plus-mini").mid == Mid(6, cv)
    assert make(lenz("never", to=[{"cv": cv}]), "lenz-silver-plus-mini").never == (
        Never(cv),
    )
    doc = esu()
    doc["recognise"]["product"]["cvs"] = [261, 262, 263, cv]
    third = make(doc, ESU)
    assert third.recognise is not None and third.recognise.product is not None
    assert third.recognise.product.cvs == (261, 262, 263, cv)


@pytest.mark.parametrize(
    ("doc", "text"),
    [
        ([LENZ], "the document is ["),
        (lenz("make", to="other"), "'make' is 'other', not the file's name"),
        (
            lenz("colour", to="red"),
            (
                "has 'make', 'name', 'straight', 'top' and 'never', and optionally"
                " 'recognise' and 'mid': missing [], extra ['colour']"
            ),
        ),
        (
            lenz("never"),
            (
                "has 'make', 'name', 'straight', 'top' and 'never', and optionally"
                " 'recognise' and 'mid': missing ['never'], extra []"
            ),
        ),
        (lenz("name", to=""), "'name' is '', not a text"),
        (lenz("name", to=3), "'name' is 3, not a text"),
        (lenz("recognise", to=99), "'recognise' is 99, not a mapping"),
        (lenz("recognise", "cv8"), "'recognise' has 'cv8'"),
        (lenz("recognise", "cv8", to=256), "'recognise.cv8' is 256"),
        (lenz("recognise", "cv7", to=[97, 96]), "'recognise.cv7' is [97, 96]"),
        (lenz("recognise", "cv7", to=[96]), "'recognise.cv7' is [96]"),
        (lenz("recognise", "cv7", to=96), "'recognise.cv7' is 96"),
        (
            lenz("recognise", "product", to={"cvs": [], "value": 0}),
            "'recognise.product.cvs' is []",
        ),
        (
            lenz("recognise", "product", to={"cvs": [261, 261], "value": 0}),
            "'recognise.product.cvs' is [261, 261]",
        ),
        (
            lenz("recognise", "product", to={"cvs": [1, 2, 3, 4, 5], "value": 0}),
            "'recognise.product.cvs' is [1, 2, 3, 4, 5]",
        ),
        (
            lenz("recognise", "product", to={"cvs": [261], "value": 256}),
            "'recognise.product.value' is 256, not a whole number from 0 to 255",
        ),
        (
            lenz("recognise", "product", to={"cvs": [261], "value": -1}),
            "'recognise.product.value' is -1",
        ),
        (
            lenz("recognise", "product", to={"cvs": [261]}),
            "'recognise.product' has 'cvs' and 'value', and optionally 'index'",
        ),
        (
            lenz("recognise", "product", to={"index": {}, "cvs": [261], "value": 0}),
            "'recognise.product.index' is {}",
        ),
        (
            lenz(
                "recognise",
                "product",
                to={"index": {31: 256}, "cvs": [261], "value": 0},
            ),
            "'recognise.product.index' is {31: 256}",
        ),
        (lenz("straight", to={}), "'straight' is {}, not a list"),
        (lenz("straight", 0, "step", to=1), "'straight[0]' has 'cv' and 'value'"),
        (lenz("straight", 2, "bit", to=8), "'straight[2].bit' is 8"),
        (lenz("straight", 2, "value", to=2), "'straight[2].value' is 2"),
        (lenz("straight", 0, "cv", to=1025), "'straight[0].cv' is 1025"),
        (lenz("straight", 0, "cv", to=0), "'straight[0].cv' is 0"),
        (lenz("straight", 0, "cv", to=True), "'straight[0].cv' is True"),
        (lenz("straight", 0, "value", to=256), "'straight[0].value' is 256"),
        (lenz("straight", 0, "value", to=2.0), "'straight[0].value' is 2.0"),
        (
            lenz("top", "step", to=1),
            (
                "'top' has exactly 'cv', 'low', 'full' and 'scale': missing [],"
                " extra ['step']"
            ),
        ),
        (lenz("top", "cv", to=1025), "'top.cv' is 1025"),
        (lenz("top", "low", to=255), "'top.low' is 255"),
        (lenz("top", "full", to=256), "'top.full' is 256"),
        (lenz("top", "scale", to="log"), "'top.scale' is 'log'"),
        (lenz("top", "scale", to={"ratio": 1.0}), "'top.scale.ratio' is 1.0"),
        (lenz("top", "scale", to={"ratio": True}), "'top.scale.ratio' is True"),
        (
            lenz("top", "scale", to={"ratio": float("inf")}),
            "'top.scale.ratio' is inf",
        ),
        (lenz("top", "scale", to={"r": 1.1}), "'top.scale' has exactly 'ratio'"),
        (lenz("top", "low", to=0), "'top.low' is 0, not a value from 1"),
        (lenz("mid", "step", to=1), "'mid' has exactly 'cv' and 'start'"),
        (lenz("mid", "cv", to=1025), "'mid.cv' is 1025"),
        (lenz("mid", "start", to=0), "'mid.start' is 0"),
        (lenz("never", to={}), "'never' is {}, not a list"),
        (lenz("never", 0, "bit", to=1), "'never[0]' has 'cv', and optionally"),
        (lenz("never", 0, "cv", to=0), "'never[0].cv' is 0"),
        (lenz("never", to=[{"cv": 54, "value": 256}]), "'never[0].value' is 256"),
    ],
)
def test_a_field_out_of_shape_is_refused_by_its_name(doc: object, text: str) -> None:
    refused(doc, text)


def test_a_ratio_scale_may_have_a_top_low_of_0() -> None:
    doc = lenz("top", to={"cv": 5, "low": 0, "full": 127, "scale": {"ratio": 1.017}})
    assert make(doc, "lenz-silver-plus-mini").top == Top(5, 0, 127, 1.017)


@pytest.mark.parametrize(
    ("doc", "text"),
    [
        (
            lenz("straight", to=[*LENZ["straight"], {"cv": 5, "value": 0}]),
            "'straight[4].cv' is 5, a CV this file names twice",
        ),
        (
            lenz("straight", to=[*LENZ["straight"], {"cv": 6, "value": 0}]),
            "'straight[4].cv' is 6, a CV this file names twice",
        ),
        (
            lenz("straight", to=[*LENZ["straight"], {"cv": 2, "value": 0}]),
            "'straight[4].cv' is 2, a CV this file names twice",
        ),
        (lenz("mid", "cv", to=5), "'mid.cv' is 5, a CV this file names twice"),
        (lenz("mid", "start", to=6), "'mid.start' is 6, a CV this file names twice"),
    ],
)
def test_the_top_mid_and_start_cvs_are_each_named_once(doc: object, text: str) -> None:
    refused(doc, text)


def test_a_straight_cv_may_appear_twice_for_two_bits() -> None:
    doc = lenz("straight", to=[*LENZ["straight"], {"cv": 29, "bit": 0, "value": 1}])
    assert make(doc, "lenz-silver-plus-mini").straight[-1] == Straight(29, 1, 0)


@pytest.mark.parametrize(
    ("start", "top", "expected"), [(0, 255, 128), (2, 255, 129), (2, 4, 3), (3, 84, 44)]
)
def test_the_mid_value_is_the_mean_a_half_rounded_up(
    start: int, top: int, expected: int
) -> None:
    assert mid_value(start, top) == expected


@pytest.mark.parametrize(
    ("cv8", "cv7", "products", "expected"),
    [
        (97, 53, {"doehler-haass-dh05c": [52]}, "doehler-haass-dh05c"),
        (99, 96, {}, "lenz-silver-plus-mini"),
        (151, 255, {ESU: [175, 0, 0, 1]}, ESU),
        (129, 0, {}, "kato-em13"),
    ],
)
def test_each_decoder_on_the_roster_is_recognised(
    cv8: int, cv7: int, products: dict[str, list[int]], expected: str
) -> None:
    makes = shipped()
    assert [one.make for one in candidates(makes, cv8, cv7)] == [expected]
    assert recognised(makes, cv8, cv7, products).make == expected


def test_nmra_is_never_a_candidate() -> None:
    makes = shipped()
    for cv8 in range(256):
        assert all(one.recognise is not None for one in candidates(makes, cv8, 0))


@pytest.mark.parametrize("products", [{ESU: [174, 0, 0, 1]}, {}, {ESU: [175, 0, 0]}])
def test_a_product_that_does_not_match_is_not_recognised(
    products: dict[str, list[int]],
) -> None:
    with pytest.raises(NotRecognised) as raised:
        recognised(shipped(), 151, 255, products)
    assert str(raised.value) == (
        f"no make matches CV 8 = 151, CV 7 = 255; makes with that CV 8: {ESU}"
    )


def test_a_cv7_outside_the_range_is_not_recognised() -> None:
    makes = shipped()
    assert candidates(makes, 99, 95) == ()
    with pytest.raises(NotRecognised) as raised:
        recognised(makes, 99, 95, {})
    assert str(raised.value) == (
        "no make matches CV 8 = 99, CV 7 = 95; makes with that CV 8:"
        " lenz-silver-plus-mini"
    )


def test_a_cv8_no_make_has_names_none() -> None:
    with pytest.raises(NotRecognised) as raised:
        recognised(shipped(), 13, 0, {})
    assert str(raised.value) == (
        "no make matches CV 8 = 13, CV 7 = 0; makes with that CV 8: none"
    )


def test_two_makes_that_match_are_not_recognised() -> None:
    makes = shipped()
    makes["other"] = dataclasses.replace(makes["lenz-silver-plus-mini"], make="other")
    with pytest.raises(NotRecognised) as raised:
        recognised(makes, 99, 96, {})
    assert str(raised.value) == (
        "more than one make matches CV 8 = 99, CV 7 = 96: lenz-silver-plus-mini, other"
    )
