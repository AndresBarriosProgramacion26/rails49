"""A decoder make's file, `decoder_makes/<make>.yaml` beside this module, its
reader, and which make a decoder's CVs fit (#1615).

A make file says how to recognise one make of decoder from its CVs, and what
decoder setup writes to it. Its fields:

- `make`: the file's name without `.yaml`.
- `name`: the make as a person reads it, a text that is not empty.
- `recognise`, optional: how to tell this make from its CVs. A make without
  it is one a person picks.
  - `cv8`: the value CV 8 reads.
  - `cv7`, optional: `[low, high]`, the values CV 7 may read, both counted
    in, `low` not above `high`.
  - `product`, optional: a number the decoder carries in more CVs.
    - `index`, optional: `{cv: value, ...}`, not empty, written in the
      file's order before the product CVs are read.
    - `cvs`: 1 to 4 CV numbers, each once, read in order, low byte first:
      the values read `v0, v1, ...` make `v0 + 256*v1 + 65536*v2 + ...`.
    - `value`: the number they make, which as many bytes as `cvs` has can
      hold.
- `straight`: a list, which may be empty, of the writes that leave the
  decoder no curve, ramp or trim of its own. Each entry is `{cv, value}`,
  or `{cv, bit, value}` for one bit of the CV: `bit` from 0, the bit worth
  1, to 7, the bit worth 128, and `value` 0 or 1.
- `top`: the CV that sets the speed at full throttle. Exactly `cv`, `low`
  and `full`, the lowest value setup writes and the value of full speed,
  `low` under `full`, and `scale`: `linear`, where the speed goes with the
  value and `low` is at least 1, or `{ratio: r}`, where each step of the
  value multiplies the speed by `r`, a finite number above 1.
- `mid`, optional: the CV that sets the speed at mid throttle. Exactly
  `cv` and `start`, the CV that sets the speed at the lowest throttle.
  Setup writes `cv` with `mid_value` and leaves `start` as it is.
- `never`: a list, which may be empty, of `{cv}`, a CV setup never writes,
  or `{cv, value}`, a value it never writes to that CV.

A CV number is a whole number from 1 to 1024, and a value one from 0 to
255. A bool is neither, nor a whole number written `2.0`. No file writes CV
1, 7, 8, 17 or 18, in `straight`, `top.cv`, `mid.cv` or the index. `top.cv`,
`mid.cv` and `mid.start` are three different CVs, and no `straight` entry
names one of them.

The Lenz file, whole:

```yaml
make: lenz-silver-plus-mini
name: Lenz Silver+ mini
recognise:
  cv8: 99
  cv7: [96, 96]
straight:
  - { cv: 3, value: 0 }
  - { cv: 4, value: 0 }
  - { cv: 29, bit: 4, value: 0 }
  - { cv: 51, bit: 7, value: 0 }
top: { cv: 5, low: 2, full: 255, scale: linear }
mid: { cv: 6, start: 2 }
never:
  - { cv: 8 }
```
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeGuard, cast

import yaml

from tc49.lib.cv_request import CV_MAX, VALUE_MAX

MAKES = Path(__file__).parent / "decoder_makes"
"""The directory of the make files."""

UNWRITTEN = (1, 7, 8, 17, 18)
"""The CVs no make file writes: the address in 1, 17 and 18, the version in
7, and in 8 the maker, where a write resets the decoder."""


@dataclass(frozen=True)
class Product:
    """A number the decoder carries in `cvs`, low byte first, read after
    each `(cv, value)` of `index` is written in order."""

    index: tuple[tuple[int, int], ...]
    cvs: tuple[int, ...]
    value: int


@dataclass(frozen=True)
class Recognise:
    """What a decoder of the make reads: CV 8, CV 7 between the lowest and
    the highest value of `cv7`, both counted in, and the product."""

    cv8: int
    cv7: tuple[int, int] | None
    product: Product | None


@dataclass(frozen=True)
class Straight:
    """A write setup makes: `value` to `cv`, or to its `bit`, 0 the bit
    worth 1."""

    cv: int
    value: int
    bit: int | None = None


@dataclass(frozen=True)
class Top:
    """The CV of the speed at full throttle: the lowest value setup writes,
    the value of full speed, and the ratio of one step, None on a linear
    scale."""

    cv: int
    low: int
    full: int
    ratio: float | None


@dataclass(frozen=True)
class Mid:
    """The CV of the speed at mid throttle, and the CV of the speed at the
    lowest throttle."""

    cv: int
    start: int


@dataclass(frozen=True)
class Never:
    """A write setup never makes: `value` to `cv`, or any value where
    `value` is None."""

    cv: int
    value: int | None = None


@dataclass(frozen=True)
class Make:
    """One make file."""

    make: str
    name: str
    recognise: Recognise | None
    straight: tuple[Straight, ...]
    top: Top
    mid: Mid | None
    never: tuple[Never, ...]


class NotRecognised(Exception):
    """A decoder's CVs fit no make, or more than one."""


def mid_value(start: int, top: int) -> int:
    """The mid CV's value: the mean of the start CV's and the top CV's
    values, a half rounded up."""
    return (start + top + 1) // 2


def _whole(value: object, low: int, high: int) -> TypeGuard[int]:
    """Whether `value` is a whole number from `low` to `high`. A bool is
    not one, nor a whole number written `2.0`."""
    return (
        not isinstance(value, bool) and isinstance(value, int) and low <= value <= high
    )


def _refused(name: str, field: str, value: object, what: str) -> ValueError:
    """The refusal of `value` at `field`, or of the document where `field`
    is empty."""
    where = f"'{field}'" if field else "the document"
    return ValueError(f"make '{name}': {where} is {value!r}, not {what}")


def _as_list(value: object) -> list[object]:
    """`value` where it is a list, or an empty list."""
    return cast(list[object], value) if isinstance(value, list) else []


def _as_pairs(value: object) -> list[tuple[object, object]]:
    """The items of `value` where it is a mapping, or an empty list."""
    return (
        list(cast(dict[object, object], value).items())
        if isinstance(value, dict)
        else []
    )


def _listed(keys: Sequence[str]) -> str:
    quoted = [repr(key) for key in keys]
    return (
        quoted[0] if len(quoted) == 1 else ", ".join(quoted[:-1]) + " and " + quoted[-1]
    )


def _fields(
    name: str,
    field: str,
    doc: object,
    keys: Sequence[str],
    optional: Sequence[str] = (),
) -> dict[str, Any]:
    """`doc` as a mapping with `keys` and any of `optional`, or `ValueError`
    naming `field`, or the document where `field` is empty."""
    may = _listed(keys) + (f", and optionally {_listed(optional)}" if optional else "")
    if not optional:
        may = "exactly " + may
    if not isinstance(doc, dict):
        raise _refused(name, field, doc, f"a mapping of {may}")
    fields = cast(dict[str, Any], doc)
    missing = sorted(set(keys) - set(fields))
    extra = sorted(map(str, set(fields) - set(keys) - set(optional)))
    if missing or extra:
        where = f"'{field}' " if field else ""
        raise ValueError(
            f"make '{name}': {where}has {may}: missing {missing}, extra {extra}"
        )
    return fields


def _cv(name: str, field: str, value: object) -> int:
    if not _whole(value, 1, CV_MAX):
        raise _refused(name, field, value, f"a CV number from 1 to {CV_MAX}")
    return value


def _value(name: str, field: str, value: object) -> int:
    if not _whole(value, 0, VALUE_MAX):
        raise _refused(name, field, value, f"a value from 0 to {VALUE_MAX}")
    return value


def _list(name: str, field: str, value: object) -> list[object]:
    if not isinstance(value, list):
        raise _refused(name, field, value, "a list")
    return cast(list[object], value)


def _product(name: str, doc: object) -> Product:
    fields = _fields(name, "recognise.product", doc, ("cvs", "value"), ("index",))
    index: tuple[tuple[int, int], ...] = ()
    if "index" in fields:
        given: object = fields["index"]
        pairs = _as_pairs(given)
        if not pairs or not all(
            _whole(cv, 1, CV_MAX) and _whole(value, 0, VALUE_MAX) for cv, value in pairs
        ):
            raise _refused(
                name,
                "recognise.product.index",
                given,
                "a mapping from a CV number to a value, not empty",
            )
        index = tuple((cast(int, cv), cast(int, value)) for cv, value in pairs)
    cvs: object = fields["cvs"]
    listed = _as_list(cvs)
    if (
        not 1 <= len(listed) <= 4
        or not all(_whole(cv, 1, CV_MAX) for cv in listed)
        or len(set(listed)) != len(listed)
    ):
        raise _refused(
            name, "recognise.product.cvs", cvs, "a list of 1 to 4 CV numbers, each once"
        )
    most = 256 ** len(listed) - 1
    value = fields["value"]
    if not _whole(value, 0, most):
        raise _refused(
            name, "recognise.product.value", value, f"a whole number from 0 to {most}"
        )
    return Product(index, tuple(cast(list[int], listed)), value)


def _recognise(name: str, doc: object) -> Recognise:
    fields = _fields(name, "recognise", doc, ("cv8",), ("cv7", "product"))
    cv8 = _value(name, "recognise.cv8", fields["cv8"])
    cv7: tuple[int, int] | None = None
    if "cv7" in fields:
        given: object = fields["cv7"]
        pair = _as_list(given)
        low, high = (pair[0], pair[1]) if len(pair) == 2 else (None, None)
        if not (
            _whole(low, 0, VALUE_MAX) and _whole(high, 0, VALUE_MAX) and low <= high
        ):
            raise _refused(
                name,
                "recognise.cv7",
                given,
                "a list of two values, the first not above the second",
            )
        cv7 = (low, high)
    product = _product(name, fields["product"]) if "product" in fields else None
    return Recognise(cv8, cv7, product)


def _straight(name: str, field: str, doc: object) -> Straight:
    fields = _fields(name, field, doc, ("cv", "value"), ("bit",))
    cv = _cv(name, f"{field}.cv", fields["cv"])
    if "bit" not in fields:
        return Straight(cv, _value(name, f"{field}.value", fields["value"]))
    bit = fields["bit"]
    if not _whole(bit, 0, 7):
        raise _refused(name, f"{field}.bit", bit, "a whole number from 0 to 7")
    value = fields["value"]
    if not _whole(value, 0, 1):
        raise _refused(name, f"{field}.value", value, "0 or 1 beside a 'bit'")
    return Straight(cv, value, bit)


def _top(name: str, doc: object) -> Top:
    fields = _fields(name, "top", doc, ("cv", "low", "full", "scale"))
    cv = _cv(name, "top.cv", fields["cv"])
    low = _value(name, "top.low", fields["low"])
    full = _value(name, "top.full", fields["full"])
    scale = fields["scale"]
    ratio: float | None = None
    if scale != "linear":
        if not isinstance(scale, dict):
            raise _refused(
                name, "top.scale", scale, "'linear' or a mapping of exactly 'ratio'"
            )
        given = _fields(name, "top.scale", cast(dict[str, object], scale), ("ratio",))[
            "ratio"
        ]
        if (
            isinstance(given, bool)
            or not isinstance(given, (int, float))
            or not math.isfinite(given)
            or not given > 1
        ):
            raise _refused(name, "top.scale.ratio", given, "a finite number above 1")
        ratio = float(given)
    if not low < full:
        raise _refused(name, "top.low", low, f"a value under 'top.full', {full}")
    if ratio is None and low < 1:
        raise _refused(name, "top.low", low, "a value from 1 on a 'linear' scale")
    return Top(cv, low, full, ratio)


def _mid(name: str, doc: object) -> Mid:
    fields = _fields(name, "mid", doc, ("cv", "start"))
    return Mid(
        _cv(name, "mid.cv", fields["cv"]), _cv(name, "mid.start", fields["start"])
    )


def _never(name: str, field: str, doc: object) -> Never:
    fields = _fields(name, field, doc, ("cv",), ("value",))
    cv = _cv(name, f"{field}.cv", fields["cv"])
    if "value" not in fields:
        return Never(cv)
    return Never(cv, _value(name, f"{field}.value", fields["value"]))


def make(doc: object, name: str) -> Make:
    """The make a document filed as `<name>.yaml` says, or `ValueError`
    naming the field, as the module's docstring has the file."""
    fields = _fields(
        name,
        "",
        doc,
        ("make", "name", "straight", "top", "never"),
        ("recognise", "mid"),
    )
    if fields["make"] != name:
        raise _refused(name, "make", fields["make"], "the file's name")
    title = fields["name"]
    if not isinstance(title, str) or not title:
        raise _refused(name, "name", title, "a text that is not empty")
    recognise = _recognise(name, fields["recognise"]) if "recognise" in fields else None
    straight = tuple(
        _straight(name, f"straight[{i}]", one)
        for i, one in enumerate(_list(name, "straight", fields["straight"]))
    )
    top = _top(name, fields["top"])
    mid = _mid(name, fields["mid"]) if "mid" in fields else None
    never = tuple(
        _never(name, f"never[{i}]", one)
        for i, one in enumerate(_list(name, "never", fields["never"]))
    )

    index = recognise.product.index if recognise and recognise.product else ()
    straights = [(f"straight[{i}].cv", one.cv) for i, one in enumerate(straight)]
    own = [("top.cv", top.cv)]
    if mid is not None:
        own += [("mid.cv", mid.cv), ("mid.start", mid.start)]
    writes = [("recognise.product.index", cv) for cv, _ in index] + straights
    for field, cv in writes + own[:2]:
        if cv in UNWRITTEN:
            raise ValueError(
                f"make '{name}': '{field}' is {cv}, a CV no make file writes"
            )
    for i, (field, cv) in enumerate(own + straights):
        if cv in [earlier for _, earlier in own[:i]]:
            raise ValueError(
                f"make '{name}': '{field}' is {cv}, a CV this file names twice"
            )
    return Make(name, title, recognise, straight, top, mid, never)


def shipped() -> dict[str, Make]:
    """Every make file in `MAKES`, by `make`, in sorted order. A file that
    does not read raises."""
    read = (
        make(yaml.safe_load(path.read_text(encoding="utf-8")), path.stem)
        for path in sorted(MAKES.glob("*.yaml"))
    )
    return {one.make: one for one in read}


def candidates(makes: Mapping[str, Make], cv8: int, cv7: int) -> tuple[Make, ...]:
    """The makes, in the order of `makes`, a decoder reading `cv8` in CV 8
    and `cv7` in CV 7 can be: those with a `recognise` whose `cv8` is `cv8`
    and whose `cv7` range, where it has one, holds `cv7`. A candidate with a
    product still needs its product CVs read."""
    return tuple(
        one
        for one in makes.values()
        if one.recognise is not None
        and one.recognise.cv8 == cv8
        and (
            one.recognise.cv7 is None
            or one.recognise.cv7[0] <= cv7 <= one.recognise.cv7[1]
        )
    )


def _carries(one: Make, values: Sequence[int] | None) -> bool:
    """Whether `values`, read from `one`'s product CVs, make its product. A
    make with no product carries it whatever was read."""
    assert one.recognise is not None
    product = one.recognise.product
    if product is None:
        return True
    if values is None or len(values) != len(product.cvs):
        return False
    return sum(value * 256**i for i, value in enumerate(values)) == product.value


def recognised(
    makes: Mapping[str, Make],
    cv8: int,
    cv7: int,
    products: Mapping[str, Sequence[int]],
) -> Make:
    """The one make a decoder fits, from CV 8, CV 7 and, by `make`, the
    values read from each candidate's product CVs, in order. No match or
    more than one raises `NotRecognised`."""
    matches = [
        one
        for one in candidates(makes, cv8, cv7)
        if _carries(one, products.get(one.make))
    ]
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise NotRecognised(
            f"more than one make matches CV 8 = {cv8}, CV 7 = {cv7}: "
            + ", ".join(one.make for one in matches)
        )
    same = [
        one.make
        for one in makes.values()
        if one.recognise is not None and one.recognise.cv8 == cv8
    ]
    raise NotRecognised(
        f"no make matches CV 8 = {cv8}, CV 7 = {cv7}; makes with that CV 8: "
        + (", ".join(same) or "none")
    )
