"""A pretend decoder for the `curves` app's decoder actions (#1620).

`PretendDecoder` is a table of CV values that answers CV requests: it plays
`layout` and a translator in one. A real `LayoutInterface` would need a
railroad, track power and traction state these tests do not turn on, and
what `layout` refuses is tested in `tests/layout`. `failing` gives a
refusal's answer.

The four tables are the starting values of the four decoders in the research
note (rails49/.github `docs/research/decoder-setup-cvs.md`, "Values in the
roster entries", with the product values of its sections 1.7 and 3.7). CV 1
is 11 in each, the test roster's address. CV 155 of `DH` is its default from
section 1.4.
"""

from collections.abc import Mapping

from tc49.lib.bus import Bus, Payload
from tc49.lib.cv_request import (
    CV_ANSWERED,
    CV_WANTED,
    CvAnswer,
    CvRequest,
    cv_request,
    said_answer,
)
from tc49.lib.decoder_setup import DECODER_WANTED, SETUP, SetupRow, setup_row
from tc49.lib.decoders import Decoder
from tc49.lib.inventory import PROGRAMMING
from tc49.lib.makes import Make
from tests.curves.test_curves import Running, Store

NO_ACK = "no acknowledgement from the decoder"

DH = {1: 11, 7: 53, 8: 97, 261: 52, 2: 0, 3: 0, 4: 0, 5: 127, 27: 64, 29: 10,
      48: 5, 61: 63, 62: 1, 63: 0, 66: 0, 95: 0, 124: 0, 132: 4, 133: 9,
      137: 16, 154: 0, 155: 0}  # fmt: skip
LENZ = {1: 11, 7: 96, 8: 99, 2: 1, 3: 0, 4: 0, 5: 150, 6: 48, 29: 10, 50: 0,
        51: 0, 58: 4, 59: 8}  # fmt: skip
ESU = {1: 11, 7: 255, 8: 151, 261: 175, 262: 0, 263: 0, 264: 1, 2: 3, 3: 0,
       4: 0, 5: 255, 6: 88, 23: 0, 24: 0, 27: 24, 29: 14, 49: 17, 66: 128,
       95: 128, 101: 64, 111: 0, 113: 31, 124: 4, 252: 0, 254: 0}  # fmt: skip
KATO = {1: 11, 7: 0, 8: 129, 2: 0, 3: 0, 4: 0, 5: 64, 6: 32, 29: 6, 54: 0,
        55: 128, 56: 48, 57: 6, 61: 0, 65: 0, 66: 0, 95: 0}  # fmt: skip


class PretendDecoder:
    """A table of CV values on `bus`, answering each CV request.

    `asked` holds every request read, in order. A request at a place in
    `silent`, counted from 0, is left unanswered; one at a place in
    `failing` is answered `failed` with its text and changes nothing.
    Otherwise, on the programming track, a read is answered with the table's
    value, or `failed` `NO_ACK` where the table has no such CV, and a write
    changes the table and is answered with the value. On the main a write is
    answered with the value and changes the table where its `addr` is the
    decoder's; a read is left unanswered."""

    def __init__(self, bus: Bus, cvs: Mapping[int, int], addr: str = "11") -> None:
        self._bus = bus
        self.cvs = dict(cvs)
        self.addr = addr
        self.asked: list[CvRequest] = []
        self.silent: set[int] = set()
        self.failing: dict[int, str] = {}
        bus.subscribe(CV_WANTED, self._on_wanted)

    def _on_wanted(self, topic: str, payload: Payload) -> None:
        request = cv_request(payload)
        if request is None:
            return
        self.asked.append(request)
        if len(self.asked) - 1 not in self.silent:
            self.answers(len(self.asked) - 1)

    def answers(self, place: int) -> None:
        """Answers the request at `place` now, as it would have been
        answered."""
        request = self.asked[place]
        if place in self.failing:
            self._answer(CvAnswer(request.id, request.cv, failed=self.failing[place]))
        elif request.track == PROGRAMMING and request.value is None:
            held = self.cvs.get(request.cv)
            failed = NO_ACK if held is None else None
            self._answer(CvAnswer(request.id, request.cv, held, failed))
        elif request.value is not None:
            if request.track == PROGRAMMING or request.addr == self.addr:
                self.cvs[request.cv] = request.value
            self._answer(CvAnswer(request.id, request.cv, request.value))

    def _answer(self, answer: CvAnswer) -> None:
        self._bus.publish(CV_ANSWERED, said_answer(answer))


class WithDecoder:
    """A `Running` with a pretend decoder on its bus, and every setup row
    published since, in order."""

    def __init__(
        self,
        cvs: Mapping[int, int],
        *held: Decoder,
        makes: Mapping[str, Make] | None = None,
    ) -> None:
        self.store = Store(*held)
        self.running = Running(self.store, *held, makes=makes)
        self.decoder = PretendDecoder(self.running.bus, cvs)
        self.rows: list[SetupRow] = []
        self.running.bus.subscribe(f"{SETUP}/#", self._on_row)

    def _on_row(self, topic: str, payload: Payload) -> None:
        row = setup_row(payload)
        assert row is not None, payload
        self.rows.append(row)

    def wants(self, action: str, make: str | None = None) -> None:
        """Asks for `action` on the decoder at "11", and drains: an action
        nothing holds up has ended when this returns."""
        wanted: Payload = {"addr": "11", "action": action}
        if make is not None:
            wanted["make"] = make
        self.running.say(DECODER_WANTED, wanted)

    def asks(self) -> list[tuple[int, int | None]]:
        """`(cv, value)` of each request the decoder read."""
        return [(request.cv, request.value) for request in self.decoder.asked]
