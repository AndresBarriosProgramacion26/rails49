"""Runs one decoder action at a time over CV requests and says how it stands
on the setup row (GLOSSARY.md, **Decoder setup**; rails49/.github#116).

The rules of every action:

- One action runs at a time. A `tc49/curves/decoder_wanted` that arrives
  while one runs is dropped: no row, no log line.
- The action asks through `tc49/layout/cv_wanted`, one request at a time,
  and waits for each answer on `tc49/layout/cv_answered`. It takes only the
  answer whose `id` it waits for. An `adjust` asks on the main at the
  action's address; `setup` asks on the programming track with no
  address.
- An answer that says `failed`, or no answer within `ANSWER_LIMIT_S`, ends
  the action. The row says `failed` with the step in `detail`, and the
  record is not written.
- The row says `running` when the action starts. The record is written once,
  at the end of an action that succeeded, and the `done` row is published
  after it.

An action's state is held here and lost with the object: a rebuild of the
railroad ends an action with no row.
"""

import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from tc49.curves.steps import Ask, Done, Failed, Steps
from tc49.lib.bus import Bus, Payload
from tc49.lib.cv_request import (
    ANSWER_LIMIT_S,
    CV_ANSWERED,
    CV_WANTED,
    CvRequest,
    cv_answer,
    said_request,
)
from tc49.lib.decoder_setup import (
    DECODER_WANTED,
    DecoderWanted,
    SetupRow,
    said_setup,
    setup_topic,
    wanted_decoder,
)
from tc49.lib.decoders import Decoder
from tc49.lib.inventory import MAIN, PROGRAMMING, DecoderAction, SetupState


@dataclass(frozen=True)
class _Waiting:
    """The request an action waits on, its id and when it was asked."""

    id: str
    ask: Ask
    at: datetime


@dataclass
class _Running:
    """The action that runs: its generator and the request it waits on."""

    addr: str
    action: DecoderAction
    steps: Steps
    waiting: _Waiting | None = None


class Actions:
    def __init__(
        self,
        bus: Bus,
        steps: Callable[[DecoderWanted], Steps | None],
        keep: Callable[[Decoder], None],
        log: Callable[[str], None],
        now: Callable[[], datetime],
    ) -> None:
        """`steps` is the action a request asks for, None where there is
        none. `keep` writes an action's record, or raises `Failed`."""
        self._bus = bus
        self._steps = steps
        self._keep = keep
        self._log = log
        self._now = now
        self._nonce = secrets.token_hex(4)
        self._asked = 0
        self._running: _Running | None = None
        bus.subscribe(DECODER_WANTED, self._on_wanted)
        bus.subscribe(CV_ANSWERED, self._on_answered)

    def tick(self) -> None:
        """Ends the action `failed` where its request has had no answer
        within `ANSWER_LIMIT_S`."""
        running = self._running
        if running is None or running.waiting is None:
            return
        waiting = running.waiting
        if (self._now() - waiting.at).total_seconds() >= ANSWER_LIMIT_S:
            self._end(
                SetupState.FAILED,
                f"{waiting.ask.step}: no answer within {ANSWER_LIMIT_S:g} s",
            )

    def _on_wanted(self, topic: str, payload: Payload) -> None:
        wanted = wanted_decoder(payload)
        if wanted is None or self._running is not None:
            return
        steps = self._steps(wanted)
        if steps is None:
            return
        self._running = _Running(wanted.addr, wanted.action, steps)
        self._publish(SetupRow(wanted.addr, wanted.action, SetupState.RUNNING))
        self._move(None)

    def _on_answered(self, topic: str, payload: Payload) -> None:
        answer = cv_answer(payload)
        running = self._running
        waiting = None if running is None else running.waiting
        if answer is None or waiting is None or answer.id != waiting.id:
            return
        if answer.value is None:
            self._end(SetupState.FAILED, f"{waiting.ask.step}: {answer.failed}")
        else:
            self._move(answer.value)

    def _move(self, value: int | None) -> None:
        """The generator moved on by the value answered, or to its first
        request where None."""
        running = self._running
        assert running is not None
        try:
            ask = next(running.steps) if value is None else running.steps.send(value)
        except StopIteration as stopped:
            done: Done = stopped.value
            try:
                if done.record is not None:
                    self._keep(done.record)
            except Failed as failed:
                self._end(SetupState.FAILED, str(failed))
                return
            self._end(SetupState.DONE, done.detail)
            return
        except Failed as failed:
            self._end(SetupState.FAILED, str(failed))
            return
        self._asked += 1
        running.waiting = _Waiting(f"{self._nonce}-{self._asked}", ask, self._now())
        if running.action is DecoderAction.ADJUST:
            request = CvRequest(
                running.waiting.id, MAIN, ask.cv, ask.value, running.addr
            )
        else:
            request = CvRequest(running.waiting.id, PROGRAMMING, ask.cv, ask.value)
        self._bus.publish(CV_WANTED, said_request(request))

    def _end(self, state: SetupState, detail: str | None) -> None:
        running = self._running
        assert running is not None
        self._running = None
        self._publish(SetupRow(running.addr, running.action, state, detail))
        said = f"{running.action} of '{running.addr}' {state}"
        self._log(said if detail is None else f"{said}: {detail}")

    def _publish(self, row: SetupRow) -> None:
        self._bus.publish(setup_topic(row.addr), said_setup(row))
