"""The readers of the desired half of the device vocabulary, one per row this
app acts on (`control`'s `docs/BUS.md`, *Device vocabulary*).

Each answers `None` where the row cannot be read. A translator answers
nothing, so a frame it cannot read is dropped, and one that raised would be
taken down by whatever published it (`docs/BUS.md`, rule 4).

control ADR-0075 declares `tc49.lib.payload` for no other repository, so
these are copied from `control`'s `src/tc49/lib/payload.py` at 8950c92.
`clock`, which reads `tc49/layout/state/clock`, is this app's own.

A CV request on `tc49/layout/cv_asked` is the one frame this app answers, so
one it cannot read is answered `failed` where its `id` reads (`readable_id`).
`cv_request` repeats the rules of `control`'s `src/tc49/lib/cv_request.py` at
cd1e949, the commit `uv.lock` names, which control ADR-0075 declares for no
other repository either.
"""

import math
from dataclasses import dataclass
from typing import cast

from tc49.lib.inventory import MAIN, OFF, ON, PROGRAMMING

from dccex.commands import CV_MAX, VALUE_MAX


def commanded_power(payload: object) -> str | None:
    """The power a `wanted/track` value asks the railroad for: `on` or
    `off`, or None where it asks for none (control ADR-0078 d.5)."""
    if not isinstance(payload, dict):
        return None
    wanted = cast(dict[str, object], payload).get("power")
    if not isinstance(wanted, str) or wanted not in (ON, OFF):
        return None
    return wanted


def desired_speed(payload: object) -> float | None:
    """The speed a `wanted/traction` value asks a locomotive for, a fraction
    of its maximum signed for direction, or None where it asks for none.

    A boolean is not a speed: JSON `true` is an `int` in Python and would
    otherwise be full speed forward. A fraction past −1.0 … 1.0 is still read;
    what it is worth is the translator's.
    """
    if not isinstance(payload, dict):
        return None
    stated = cast(dict[str, object], payload).get("speed")
    if isinstance(stated, bool) or not isinstance(stated, (int, float)):
        return None
    return float(stated)


def desired_position(payload: object) -> str | None:
    """The position a `wanted/point` value asks a point for, or None where it
    asks for none."""
    return _stated(payload, "position")


def desired_aspect(payload: object) -> str | None:
    """The aspect a `wanted/signal` value asks a signal for, or None where it
    asks for none."""
    return _stated(payload, "aspect")


def desired_function(payload: object) -> bool | None:
    """Whether a `wanted/function` value asks a function on, or None where it
    asks for nothing this can read. Only a JSON boolean is a value; the words
    `on` and `off` are not (control ADR-0063)."""
    if not isinstance(payload, dict):
        return None
    stated = cast(dict[str, object], payload).get("value")
    return stated if isinstance(stated, bool) else None


def clock(payload: object) -> tuple[int, float] | None:
    """The fast clock a `state/clock` value says, as the station gets it:
    the time of day in whole fast seconds since midnight, `0..86399`, and
    the fast seconds per real second, finite and more than `0`. The row's
    `time` counts from midnight of day 0 and has no upper limit. None where
    the payload says no such clock (control ADR-0090)."""
    if not isinstance(payload, dict):
        return None
    said = cast(dict[str, object], payload)
    time, speed_up = said.get("time"), said.get("speed_up")
    if isinstance(time, bool) or not isinstance(time, int) or time < 0:
        return None
    if isinstance(speed_up, bool) or not isinstance(speed_up, (int, float)):
        return None
    return (time % 86400, speed_up) if 0 < speed_up < math.inf else None


def _stated(payload: object, field: str) -> str | None:
    """One named string field of a row, or None where the payload states no
    such thing."""
    if not isinstance(payload, dict):
        return None
    stated = cast(dict[str, object], payload).get(field)
    return stated if isinstance(stated, str) else None


@dataclass(frozen=True)
class CvRequest:
    """One request on `tc49/layout/cv_asked`, read: `value` None is a
    read."""

    id: str
    track: str
    cv: int
    value: int | None = None
    addr: str | None = None


def cv_request(payload: object) -> CvRequest | None:
    """The request a `cv_asked` payload states, or None where it states
    none. A field that is present must read, `null` included, and a field the
    contract does not name is ignored. `track` is not checked against `addr`
    and `value`: that is the translator's."""
    if not isinstance(payload, dict):
        return None
    row = cast(dict[str, object], payload)
    rid = _text(row.get("id"))
    track = row.get("track")
    cv = _whole(row.get("cv"), 1, CV_MAX)
    value = _whole(row.get("value"), 0, VALUE_MAX)
    addr = _text(row.get("addr"))
    if rid is None or track not in (MAIN, PROGRAMMING) or cv is None:
        return None
    if ("value" in row and value is None) or ("addr" in row and addr is None):
        return None
    return CvRequest(rid, cast(str, track), cv, value, addr)


def readable_id(payload: object) -> str | None:
    """The `id` of a payload that is an object, or None where it is not a
    non-empty string."""
    if not isinstance(payload, dict):
        return None
    return _text(cast(dict[str, object], payload).get("id"))


def _text(stated: object) -> str | None:
    """A non-empty string, or None."""
    return stated if isinstance(stated, str) and stated else None


def _whole(stated: object, low: int, high: int) -> int | None:
    """A whole number from `low` to `high`, or None. A boolean is not one:
    JSON `true` is an `int` here."""
    if isinstance(stated, bool) or not isinstance(stated, int):
        return None
    return stated if low <= stated <= high else None
