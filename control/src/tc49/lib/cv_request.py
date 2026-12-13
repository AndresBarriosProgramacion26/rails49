"""A CV request and its answer on the bus: `tc49/layout/cv_wanted`,
`tc49/layout/cv_asked` and `tc49/layout/cv_answered` (GLOSSARY.md, **CV**;
rails49/.github#116).

A page asks on `cv_wanted` to read or write one CV of a decoder: on the main,
the decoder at `addr`, or on the programming track, the decoder standing
there. `value` makes the request a write, and its absence a read. `layout` is
the one responder. It passes a request it can read on as `cv_asked`, which a
translator subscribes, or answers it `failed` itself. Whatever serves the
request answers on `cv_answered`, with the `value` or with why it `failed`.

On the programming track an answer's `value` is what the decoder
acknowledged: the value read, or the value written and verified. On the main
it is the value sent, and nothing says the decoder took it.

No answer is promised. An asker that has none within `ANSWER_LIMIT_S` of
publishing a request counts the request failed, and takes only the answer
whose `id` it is waiting for.

A request is an event and not a state: none of the three topics is retained,
and none is ever replayed, so a request made while nothing serves it is lost.
"""

from dataclasses import dataclass
from typing import cast

from tc49.lib.bus import Payload
from tc49.lib.inventory import CV_TRACKS

CV_WANTED = "tc49/layout/cv_wanted"
CV_ASKED = "tc49/layout/cv_asked"
CV_ANSWERED = "tc49/layout/cv_answered"

CV_MAX = 1024
"""A CV's number is a whole number from 1 to this."""

VALUE_MAX = 255
"""A CV's value is a whole number from 0 to this."""

ANSWER_LIMIT_S = 15.0
"""The seconds an asker waits for an answer before it counts the request
failed."""


@dataclass(frozen=True)
class CvRequest:
    """One request, read: `value` None is a read."""

    id: str
    track: str
    cv: int
    value: int | None = None
    addr: str | None = None


@dataclass(frozen=True)
class CvAnswer:
    """One answer, read: `value` or `failed`, never both. `cv` is None only
    on a `failed` answer to a request that could not be read."""

    id: str
    cv: int | None
    value: int | None = None
    failed: str | None = None


def cv_request(payload: object) -> CvRequest | None:
    """The request a `cv_wanted` or `cv_asked` payload states, or None where
    it states none. A field that is present must read, `null` included. The
    reader does not check `track` against `addr` and `value`."""
    if not isinstance(payload, dict):
        return None
    row = cast(dict[str, object], payload)
    rid = stated_text(row.get("id"))
    track = row.get("track")
    cv = stated_whole(row.get("cv"), 1, CV_MAX)
    value = stated_whole(row.get("value"), 0, VALUE_MAX)
    addr = stated_text(row.get("addr"))
    if rid is None or not isinstance(track, str) or track not in CV_TRACKS:
        return None
    if cv is None:
        return None
    if ("value" in row and value is None) or ("addr" in row and addr is None):
        return None
    return CvRequest(rid, track, cv, value, addr)


def said_request(request: CvRequest) -> Payload:
    """The payload of `request`, in the row's order, without the fields that
    are None."""
    said: Payload = {"id": request.id, "track": request.track}
    if request.addr is not None:
        said["addr"] = request.addr
    said["cv"] = request.cv
    if request.value is not None:
        said["value"] = request.value
    return said


def cv_answer(payload: object) -> CvAnswer | None:
    """The answer a `cv_answered` payload states, or None where it states
    none: it has `value` or `failed`, never both and never neither, and `cv`
    is left out only beside `failed`."""
    if not isinstance(payload, dict):
        return None
    row = cast(dict[str, object], payload)
    rid = stated_text(row.get("id"))
    cv = stated_whole(row.get("cv"), 1, CV_MAX)
    value = stated_whole(row.get("value"), 0, VALUE_MAX)
    failed = stated_text(row.get("failed"))
    if rid is None or ("cv" in row and cv is None):
        return None
    if ("value" in row) == ("failed" in row):
        return None
    if "value" in row and (value is None or cv is None):
        return None
    if "failed" in row and failed is None:
        return None
    return CvAnswer(rid, cv, value, failed)


def said_answer(answer: CvAnswer) -> Payload:
    """The payload of `answer`, in the row's order, without the fields that
    are None."""
    said: Payload = {"id": answer.id}
    if answer.cv is not None:
        said["cv"] = answer.cv
    if answer.value is not None:
        said["value"] = answer.value
    if answer.failed is not None:
        said["failed"] = answer.failed
    return said


def stated_text(stated: object) -> str | None:
    """A non-empty string, or None for anything else."""
    return stated if isinstance(stated, str) and stated else None


def stated_whole(stated: object, low: int, high: int) -> int | None:
    """A whole number from `low` to `high`, a boolean refused: JSON `true` is
    an `int` here."""
    if isinstance(stated, bool) or not isinstance(stated, int):
        return None
    return stated if low <= stated <= high else None
