"""The shape of a decoder's document, `decoders/<addr>.yaml` at the store
root: what the `curves` app has measured of the locomotive at one address
(#1476, #1542).

The store checks each document with it, and the store's client reads the
store's answers with it, so the shape is here and not in either (ADR-0013).
A measurement is one timed pass: the magnitude of the fraction written, the
direction it was written in, the speed the train ran at, in mm/s on the
track, and where and how it was timed: the block, the end entered by, the
seconds and the length the speed comes from, and the train's cars (#1536).
A record keeps the newest `KEPT_PER_BIN` measurements in each bin of
fraction, whatever their direction.

Once control has set the decoder, a record also has `make`, `cvs` and
`set_at`, all three or none (rails49/.github#116): the name of the decoder
make file control ships that it was set by, the value of each CV control
last wrote to it or, for the start CV, read, and when control last wrote
its top-speed CV, UTC as a measurement's `at` is. A `cvs` key is the CV
number as text in the document, `"1"` to `"1024"` with no leading zero, and
an `int` in a `Decoder`.
"""

import math
import re
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, cast

from tc49.lib.cv_request import CV_MAX, VALUE_MAX
from tc49.lib.makes import shipped
from tc49.lib.timetable import segment

BINS = 20
"""How many bins of fraction there are, each 0.05 wide."""

KEPT_PER_BIN = 50
"""How many measurements a decoder keeps in each bin of fraction. A pass
beyond it drops the oldest of its bin."""

KEPT_RESCALED = 5
"""How many measurements a decoder keeps in each bin of fraction when its
measurements are rescaled."""

DIRECTIONS = ("forward", "reverse")
"""The direction a fraction was written in: `forward` for a positive one,
`reverse` for a negative one."""

_AT = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")

_CV = re.compile(r"[1-9]\d{0,3}")

_SET_FIELDS = ("make", "cvs", "set_at")

_MEASUREMENT_FIELDS = (
    "at",
    "fraction",
    "direction",
    "speed",
    "block",
    "entry",
    "seconds",
    "length",
    "cars",
)


def fraction_bin(fraction: float) -> int:
    """The bin of a fraction's magnitude, from 0 to `BINS - 1`: its
    twentieth, with fraction 1 in the last bin. The store keeps measurements
    by it and the fit pools them by it."""
    return min(int(fraction * BINS), BINS - 1)


@dataclass(frozen=True)
class Measurement:
    """One timed pass: when, the fraction's magnitude and direction, the
    speed in mm/s on the track, the block it was timed in and the end it
    entered by, the seconds and the length in mm the speed comes from, and
    the train's cars."""

    at: str
    fraction: float
    direction: str
    speed: float
    block: str
    entry: str
    seconds: float
    length: int
    cars: int

    def document(self) -> dict[str, object]:
        """The store's document."""
        return {
            "at": self.at,
            "fraction": self.fraction,
            "direction": self.direction,
            "speed": self.speed,
            "block": self.block,
            "entry": self.entry,
            "seconds": self.seconds,
            "length": self.length,
            "cars": self.cars,
        }


@dataclass(frozen=True)
class Decoder:
    """What the store keeps of one decoder address: the measurements, newest
    last, and, once control has set the decoder, the name of its make file,
    the value of each CV control last wrote to it or, for the start CV,
    read, and when control last wrote its top-speed CV. The last three are
    set together or not at all."""

    addr: str
    measurements: tuple[Measurement, ...]
    make: str | None = None
    cvs: dict[int, int] | None = None
    set_at: str | None = None

    def document(self) -> dict[str, object]:
        """The store's document: `cvs` keyed by the CV number as text, in
        ascending order."""
        doc: dict[str, object] = {"addr": self.addr}
        if self.make is not None:
            doc["make"] = self.make
            doc["cvs"] = {
                str(cv): value for cv, value in sorted((self.cvs or {}).items())
            }
            doc["set_at"] = self.set_at
        doc["measurements"] = [one.document() for one in self.measurements]
        return doc


def _number(value: object) -> bool:
    """Whether `value` is a finite number. A bool is not one."""
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
    )


def measurement(doc: object) -> Measurement:
    """The `Measurement` a document says, or `ValueError` or `TypeError`
    naming the field: exactly `at`, `fraction`, `direction`, `speed`,
    `block`, `entry`, `seconds`, `length` and `cars`, each as the contract
    has it."""
    if not isinstance(doc, dict):
        raise TypeError(
            "a measurement is a document of "
            + ", ".join(map(repr, _MEASUREMENT_FIELDS))
        )
    fields = cast(dict[str, Any], doc)
    if set(fields) != set(_MEASUREMENT_FIELDS):
        missing = sorted(set(_MEASUREMENT_FIELDS) - set(fields))
        extra = sorted(map(str, set(fields) - set(_MEASUREMENT_FIELDS)))
        raise ValueError(
            "a measurement has exactly "
            + ", ".join(map(repr, _MEASUREMENT_FIELDS))
            + f": missing {missing}, extra {extra}"
        )
    at = fields["at"]
    if not isinstance(at, str) or not _AT.fullmatch(at) or not _a_time(at):
        raise ValueError(f"measurement 'at' is {at!r}, not 'YYYY-MM-DDTHH:MM:SSZ'")
    fraction = fields["fraction"]
    if not _number(fraction) or not 0 < fraction <= 1:
        raise ValueError(
            f"measurement 'fraction' is {fraction!r}, not a number above 0"
            " and at most 1"
        )
    direction = fields["direction"]
    if direction not in DIRECTIONS:
        raise ValueError(
            f"measurement 'direction' is {direction!r}, not 'forward' or 'reverse'"
        )
    speed = fields["speed"]
    if not _number(speed) or not speed > 0:
        raise ValueError(
            f"measurement 'speed' is {speed!r}, not a number of mm/s above 0"
        )
    block = fields["block"]
    if not isinstance(block, str) or not block:
        raise ValueError(f"measurement 'block' is {block!r}, not a block's name")
    entry = fields["entry"]
    if entry not in (f"{block}.A", f"{block}.B"):
        raise ValueError(
            f"measurement 'entry' is {entry!r}, not '{block}.A' or '{block}.B'"
        )
    seconds = fields["seconds"]
    if not _number(seconds) or not seconds > 0:
        raise ValueError(f"measurement 'seconds' is {seconds!r}, not a number above 0")
    length = fields["length"]
    if not _whole(length):
        raise ValueError(
            f"measurement 'length' is {length!r}, not a whole number of mm from 1"
        )
    cars = fields["cars"]
    if not _whole(cars):
        raise ValueError(f"measurement 'cars' is {cars!r}, not a whole number from 1")
    return Measurement(
        at,
        float(fraction),
        direction,
        float(speed),
        block,
        entry,
        float(seconds),
        length,
        cars,
    )


def _whole(value: object) -> bool:
    """Whether `value` is a whole number from 1. A bool is not one, nor a
    whole number written `2.0`."""
    return not isinstance(value, bool) and isinstance(value, int) and value >= 1


def _a_time(at: str) -> bool:
    """Whether `at`, in the shape `_AT` holds, is a time that exists."""
    try:
        datetime.fromisoformat(at)
    except ValueError:
        return False
    return True


def kept_decoder(doc: object, addr: str) -> Decoder:
    """The `Decoder` a store document filed under `addr` says, or
    `ValueError` or `TypeError` naming what is wrong: `addr` that is `addr`,
    `measurements` each as `measurement` reads it and at most `KEPT_PER_BIN`
    in each bin of fraction, and `make`, `cvs` and `set_at` all three or
    none: `make` the name of a shipped make file, `cvs` a map, not empty,
    from a CV number as text, `"1"` to `"1024"`, to a value from 0 to 255,
    and `set_at` a time as a measurement's `at` is. Nothing else."""
    if not isinstance(doc, dict):
        raise TypeError(f"decoder '{addr}': a document of 'addr' and 'measurements'")
    fields = cast(dict[str, Any], doc)
    missing = sorted({"addr", "measurements"} - set(fields))
    extra = sorted(map(str, set(fields) - {"addr", "measurements", *_SET_FIELDS}))
    if missing or extra:
        raise ValueError(
            f"decoder '{addr}' has 'addr', 'measurements' and optionally 'make',"
            f" 'cvs' and 'set_at': missing {missing}, extra {extra}"
        )
    if fields["addr"] != addr:
        raise ValueError(
            f"decoder '{addr}': 'addr' is {fields['addr']!r}, not its file's name"
        )
    absent = [key for key in _SET_FIELDS if key not in fields]
    if 0 < len(absent) < len(_SET_FIELDS):
        raise ValueError(
            f"decoder '{addr}' has 'make', 'cvs' and 'set_at' together or none"
            f" of them: missing {absent}"
        )
    make: str | None = None
    cvs: dict[int, int] | None = None
    set_at: str | None = None
    if not absent:
        make = _make(addr, fields["make"])
        cvs = _cvs(addr, fields["cvs"])
        set_at = fields["set_at"]
        if (
            not isinstance(set_at, str)
            or not _AT.fullmatch(set_at)
            or not _a_time(set_at)
        ):
            raise ValueError(
                f"decoder '{addr}': 'set_at' is {set_at!r}, not 'YYYY-MM-DDTHH:MM:SSZ'"
            )
    listed = fields["measurements"]
    if not isinstance(listed, list):
        raise TypeError(f"decoder '{addr}': 'measurements' is a list")
    measurements = tuple(measurement(one) for one in cast(list[object], listed))
    for each in range(BINS):
        count = sum(fraction_bin(one.fraction) == each for one in measurements)
        if count > KEPT_PER_BIN:
            raise ValueError(
                f"decoder '{addr}': {count} measurements in the bin of fraction"
                f" {each / BINS:g} to {(each + 1) / BINS:g}, more than {KEPT_PER_BIN}"
            )
    return Decoder(addr, measurements, make, cvs, set_at)


def _make(addr: str, make: object) -> str:
    """`make` where it names a shipped make file, or `ValueError`."""
    makes = shipped()
    if not isinstance(make, str) or make not in makes:
        raise ValueError(
            f"decoder '{addr}': 'make' is {make!r}, not a shipped make: "
            + ", ".join(makes)
        )
    return make


def _cvs(addr: str, cvs: object) -> dict[int, int]:
    """`cvs` read as a map from a CV number to a value, or `ValueError`
    naming the key or the value that is wrong."""
    if not isinstance(cvs, dict) or not cvs:
        raise ValueError(
            f"decoder '{addr}': 'cvs' is {cvs!r}, not a map from a CV number to"
            " a value, not empty"
        )
    read: dict[int, int] = {}
    for key, value in cast(dict[object, object], cvs).items():
        if not isinstance(key, str) or not _CV.fullmatch(key) or int(key) > CV_MAX:
            raise ValueError(
                f"decoder '{addr}': 'cvs' has the key {key!r}, not a CV number"
                f" from '1' to '{CV_MAX}' as text"
            )
        if (
            isinstance(value, bool)
            or not isinstance(value, int)
            or not 0 <= value <= VALUE_MAX
        ):
            raise ValueError(
                f"decoder '{addr}': 'cvs' '{key}' is {value!r}, not a whole number"
                f" from 0 to {VALUE_MAX}"
            )
        read[int(key)] = value
    return read


def appended(decoder: Decoder, one: Measurement) -> Decoder:
    """`decoder` with `one` added last, and the oldest of its bin dropped,
    whatever its direction, while that bin holds more than `KEPT_PER_BIN`."""
    measurements = [*decoder.measurements, one]
    its = fraction_bin(one.fraction)
    over = sum(fraction_bin(m.fraction) == its for m in measurements) - KEPT_PER_BIN
    kept: list[Measurement] = []
    for m in measurements:
        if over > 0 and fraction_bin(m.fraction) == its:
            over -= 1
            continue
        kept.append(m)
    return replace(decoder, measurements=tuple(kept))


def passes_since(
    measurements: tuple[Measurement, ...], set_at: str | None
) -> tuple[Measurement, ...]:
    """The measurements whose `at` is later than `set_at`, when the top-speed
    CV was last written, in their order, or all of them where `set_at` is
    None. One at the second of `set_at` is not since. Both are in the form
    `YYYY-MM-DDTHH:MM:SSZ`, whose order as text is the order in time."""
    if set_at is None:
        return measurements
    return tuple(one for one in measurements if one.at > set_at)


def rescaled(
    measurements: tuple[Measurement, ...], ratio: float
) -> tuple[Measurement, ...]:
    """`measurements` after the top speed changed `ratio` times: each
    fraction divided by `ratio` and rounded to six places, every other field
    kept, `at` among them. One whose new fraction is above 1, or rounds to
    0, is dropped. Of the rest, the newest `KEPT_RESCALED` in each bin of the
    new fraction are kept, in their order."""
    moved = [
        replace(one, fraction=round(one.fraction / ratio, 6)) for one in measurements
    ]
    left = [one for one in moved if 0 < one.fraction <= 1]
    kept: list[Measurement] = []
    count = [0] * BINS
    for one in reversed(left):
        its = fraction_bin(one.fraction)
        if count[its] < KEPT_RESCALED:
            count[its] += 1
            kept.append(one)
    return tuple(reversed(kept))


def address(addr: str) -> str:
    """`addr` where it can be a file's name: not empty, with no `/` and no
    leading `.`. Any other is a `ValueError`."""
    return segment(addr, "the address")
