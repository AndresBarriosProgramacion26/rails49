"""What a decoder action asks, one CV request at a time (GLOSSARY.md,
**Decoder setup**; rails49/.github#116).

An action is a generator. It yields an `Ask`, one CV request, and is sent the
value the answer carried; it returns a `Done`, how an action that succeeded
ends, or raises `Failed`, whose text says where it stopped. Each request
depends on the answers before it, and the generator keeps its place between
two answers while the app's loop is driven by the bus. This module reads no
bus, no store and no clock.

`address` checks that the decoder on the programming track is the car's. It
reads CV 29. Where bit 5 of it is set, the bit worth 32, the decoder has a
long address: CV 17 and CV 18 are read, and the address is
(CV 17 - 192) * 256 + CV 18. Otherwise the address is CV 1. The address,
as decimal text, must be the car's.

`setup` is the first setup of a decoder, on the programming track, in five
steps:

1. The address check. Nothing has been written where it fails.
2. The make: the one the request names, or the one CV 8, CV 7 and each
   candidate's product CVs fit (`tc49.lib.makes`). A candidate's index CVs
   are written before its product CVs are read.
3. Each of the make's straight-through writes, in order. A write of one bit
   reads the CV, changes that bit and writes the whole value.
4. Where the make has a mid CV, the start CV is read. The top-speed CV is
   written at its highest value, then the mid CV at `mid_value`.
5. The decoder's record: the make, each CV written in steps 3 and 4 and the
   start CV read, with the value its answer carried, the time, and no
   measurements. The index CVs are not in it.

`adjust` is a later press of decoder setup, on the main, in four steps:

1. The points fitted to the passes since the record's `set_at`. It fails
   where the decoder is not set up or there is no pass since.
2. The new value of the top-speed CV: the one that brings the points to
   `target`, by `fraction_reaching` and `new_top` (`tc49.lib.top_speed`).
   Where it is the value the record holds, the action ends and writes
   nothing.
3. The top-speed CV, and the mid CV at `mid_value` where the make has one.
   The mid CV is written first when the top goes down, so that it is never
   above the top CV in the decoder.
4. The decoder's record: the CVs written, the time, and every measurement
   rescaled by the ratio the top speed changed by.
"""

from collections.abc import Callable, Generator, Mapping
from dataclasses import dataclass, replace

from tc49.curves.fit import points
from tc49.lib.decoders import Decoder, passes_since, rescaled
from tc49.lib.makes import Make, NotRecognised, candidates, mid_value, recognised
from tc49.lib.top_speed import fraction_reaching, new_top, ratio_applied, target


@dataclass(frozen=True)
class Ask:
    """One CV request: `value` None is a read."""

    cv: int
    value: int | None = None

    @property
    def step(self) -> str:
        """What a setup row's `detail` calls the request."""
        if self.value is None:
            return f"reading CV {self.cv}"
        return f"writing {self.value} to CV {self.cv}"


@dataclass(frozen=True)
class Done:
    """How an action that succeeded ends: the row's `detail`, and the record
    to write, None where the action writes none."""

    detail: str | None = None
    record: Decoder | None = None


class Failed(Exception):
    """The action cannot go on. The text is the setup row's `detail`."""


type Steps = Generator[Ask, int, Done]

NOT_SET = "the decoder is not set up"
"""The `detail` of an action that needs a record with CVs and finds none."""


def address(addr: str) -> Generator[Ask, int, None]:
    """Fails unless the decoder on the programming track has address
    `addr`."""
    cv29 = yield Ask(29)
    if cv29 & 1 << 5:
        high = yield Ask(17)
        low = yield Ask(18)
        read = (high - 192) * 256 + low
    else:
        read = yield Ask(1)
    if str(read) != addr:
        raise Failed(
            f"the decoder on the programming track has address {read}, not {addr}"
        )


def setup(
    addr: str, makes: Mapping[str, Make], make: str | None, at: Callable[[], str]
) -> Steps:
    """The first setup of the decoder at `addr`, of the make named `make`
    or, where None, of the one its CVs fit. `at` is the time the record
    says it was set."""
    yield from address(addr)
    if make is not None:
        if make not in makes:
            raise Failed(f"no decoder make is named '{make}'")
        chosen = makes[make]
    else:
        chosen = yield from _recognised(makes)
    cvs: dict[int, int] = {}
    for entry in chosen.straight:
        value = entry.value
        if entry.bit is not None:
            held = yield Ask(entry.cv)
            value = held | 1 << entry.bit if entry.value else held & ~(1 << entry.bit)
        cvs[entry.cv] = yield Ask(entry.cv, value)
    top, mid = chosen.top, chosen.mid
    if mid is None:
        cvs[top.cv] = yield Ask(top.cv, top.full)
    else:
        start = yield Ask(mid.start)
        cvs[mid.start] = start
        cvs[top.cv] = yield Ask(top.cv, top.full)
        cvs[mid.cv] = yield Ask(mid.cv, mid_value(start, top.full))
    return Done(
        detail=f"{chosen.name}: CV {top.cv} at {top.full}",
        record=Decoder(addr, (), chosen.make, cvs, at()),
    )


def adjust(
    record: Decoder | None,
    max_speed: float,
    scale: str,
    makes: Mapping[str, Make],
    at: Callable[[], str],
) -> Steps:
    """A later setup of the decoder `record` is of, whose car's maximum
    speed is `max_speed` scale km/h at the installation's `scale`. `at` is
    the time the record says it was set."""
    if record is None or record.cvs is None or record.make is None:
        raise Failed(NOT_SET)
    make = makes[record.make]
    since = passes_since(record.measurements, record.set_at)
    fitted = points([(m.fraction, m.speed) for m in since])
    if not fitted:
        raise Failed("no pass has been timed since the decoder was last set up")
    f = fraction_reaching(fitted, target(max_speed, scale))
    top, mid = make.top, make.mid
    current = record.cvs[top.cv]
    start = None if mid is None else record.cvs[mid.start]
    new = new_top(top, current, f, start)
    if new == current:
        return Done(detail=f"CV {top.cv} stays at {current}")
    writes = [(top.cv, new)]
    if mid is not None:
        mid_write = (mid.cv, mid_value(record.cvs[mid.start], new))
        writes = [mid_write, *writes] if new < current else [*writes, mid_write]
    cvs = dict(record.cvs)
    for cv, value in writes:
        cvs[cv] = yield Ask(cv, value)
    return Done(
        detail=f"CV {top.cv} from {current} to {new}",
        record=replace(
            record,
            cvs=cvs,
            set_at=at(),
            measurements=rescaled(
                record.measurements, ratio_applied(top, current, new)
            ),
        ),
    )


def _recognised(makes: Mapping[str, Make]) -> Generator[Ask, int, Make]:
    """The make the decoder's CV 8, CV 7 and product CVs fit."""
    cv8 = yield Ask(8)
    cv7 = yield Ask(7)
    products: dict[str, list[int]] = {}
    for one in candidates(makes, cv8, cv7):
        product = one.recognise.product if one.recognise is not None else None
        if product is None:
            continue
        for cv, value in product.index:
            yield Ask(cv, value)
        read: list[int] = []
        for cv in product.cvs:
            read.append((yield Ask(cv)))
        products[one.make] = read
    try:
        return recognised(makes, cv8, cv7, products)
    except NotRecognised as refused:
        raise Failed(str(refused)) from refused
