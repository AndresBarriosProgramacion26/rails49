"""Decoder setup on the bus: the request `tc49/curves/decoder_wanted` and the
rows `tc49/curves/state/setup/<addr>` and `tc49/curves/state/makes`
(GLOSSARY.md, **Decoder setup**, **Decoder make**; rails49/.github#116).

A page asks on `decoder_wanted` for an action on the decoder at `addr`:
`setup`, the first setup, on the programming track, with `make` naming the
decoder's make or left out for `curves` to recognise it; or `adjust`, a later
one, on the main. Nothing answers the request itself.

How the last action on a decoder stands is its setup row, one per address,
the address as the topic's last level: `running`, `done` or `failed`, with
free text for a person in `detail`. The setup rows are cleared at each build,
so an address with no row has had no action since the last build.

The makes row lists the decoder makes control ships, each with the CV writes
refused for a decoder of that make.

A row that cannot be read is dropped, and the row read last stands.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import cast

from tc49.lib.bus import Payload
from tc49.lib.cv_request import CV_MAX, VALUE_MAX, stated_text, stated_whole
from tc49.lib.inventory import DecoderAction, SetupState

DECODER_WANTED = "tc49/curves/decoder_wanted"
SETUP = "tc49/curves/state/setup"
MAKES_ROW = "tc49/curves/state/makes"


def setup_topic(addr: str) -> str:
    """The setup row of the decoder at `addr`."""
    return f"{SETUP}/{addr}"


@dataclass(frozen=True)
class DecoderWanted:
    """One request, read: `make` only with `setup`, and None where `curves`
    is to recognise the make."""

    addr: str
    action: DecoderAction
    make: str | None


@dataclass(frozen=True)
class SetupRow:
    """One setup row, read."""

    addr: str
    action: DecoderAction
    state: SetupState
    detail: str | None = None


@dataclass(frozen=True)
class NeverWrite:
    """A CV write refused for a decoder of a make: every write of `cv`, or
    where `value` is given a write of that value."""

    cv: int
    value: int | None = None


@dataclass(frozen=True)
class ListedMake:
    """One entry of the makes row."""

    make: str
    name: str
    never: tuple[NeverWrite, ...]


def wanted_decoder(payload: object) -> DecoderWanted | None:
    """The action a request asks for, or None where it asks for none. A
    `make` that is present must be a non-empty string, `null` refused, and
    goes with `setup` only. Whether it names a shipped make is the
    responder's."""
    if not isinstance(payload, dict):
        return None
    fields = cast(dict[str, object], payload)
    addr = stated_text(fields.get("addr"))
    action = _word(fields.get("action"), DecoderAction)
    make = stated_text(fields.get("make"))
    if addr is None or action is None:
        return None
    if "make" in fields and (make is None or action is not DecoderAction.SETUP):
        return None
    return DecoderWanted(addr, action, make)


def setup_row(payload: object) -> SetupRow | None:
    """The row a setup payload states, or None where it states none."""
    if not isinstance(payload, dict):
        return None
    row = cast(dict[str, object], payload)
    addr = stated_text(row.get("addr"))
    action = _word(row.get("action"), DecoderAction)
    state = _word(row.get("state"), SetupState)
    detail = row.get("detail")
    if addr is None or action is None or state is None:
        return None
    if "detail" in row and not isinstance(detail, str):
        return None
    return SetupRow(addr, action, state, cast(str | None, detail))


def said_setup(row: SetupRow) -> Payload:
    """The row's payload without `at`, which the binding stamps, and without
    the fields that are None."""
    said: Payload = {"addr": row.addr, "action": str(row.action)}
    said["state"] = str(row.state)
    if row.detail is not None:
        said["detail"] = row.detail
    return said


def listed_makes(payload: object) -> tuple[ListedMake, ...] | None:
    """The makes a makes row lists, in the order given, or None where one
    entry does not read."""
    if not isinstance(payload, dict):
        return None
    stated = cast(dict[str, object], payload).get("makes")
    if not isinstance(stated, list):
        return None
    makes: list[ListedMake] = []
    for entry in cast(list[object], stated):
        listed = _listed_make(entry)
        if listed is None:
            return None
        makes.append(listed)
    return tuple(makes)


def _listed_make(entry: object) -> ListedMake | None:
    if not isinstance(entry, dict):
        return None
    fields = cast(dict[str, object], entry)
    make = stated_text(fields.get("make"))
    name = stated_text(fields.get("name"))
    stated = fields.get("never")
    if make is None or name is None or not isinstance(stated, list):
        return None
    never: list[NeverWrite] = []
    for write in cast(list[object], stated):
        if not isinstance(write, dict):
            return None
        written = cast(dict[str, object], write)
        cv = stated_whole(written.get("cv"), 1, CV_MAX)
        value = stated_whole(written.get("value"), 0, VALUE_MAX)
        if cv is None or ("value" in written and value is None):
            return None
        never.append(NeverWrite(cv, value))
    return ListedMake(make, name, tuple(never))


def said_makes(makes: Sequence[ListedMake]) -> Payload:
    """The makes row's payload without `at`, the entries in the order given."""
    return {
        "makes": [
            {
                "make": listed.make,
                "name": listed.name,
                "never": [_said_never(write) for write in listed.never],
            }
            for listed in makes
        ]
    }


def _said_never(write: NeverWrite) -> Payload:
    if write.value is None:
        return {"cv": write.cv}
    return {"cv": write.cv, "value": write.value}


def _word[W: (DecoderAction, SetupState)](stated: object, words: type[W]) -> W | None:
    """One of the closed set `words`, or None for anything else."""
    if not isinstance(stated, str) or stated not in tuple(words):
        return None
    return words(stated)
