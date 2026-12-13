"""Tests at the face seam, with no socket and no release API.

The face is two things and they are tested as two. **Routing** is a function
of a method, a path and a body, and what it answers is a status and a body —
so every question about what the face says is asked of `Face.answer` directly,
with what fetches a URL injected, and none of those tests opens a socket or
reaches a network. **The server** is the port that carries it, and what is
asserted of it is that it is handed back unstarted, that a request on it gets
the answer routing gave, that serving it leaves the mirror's own port and the
device alone, and — for the one route whose answer is not the end of the
connection — that the station's bytes ride it both ways (#14).

Nothing in the gate reaches the release API (docs/dccex_usb/README.md), so the
source here is a fake that answers from a dict, and the URLs are on a TLD that
resolves nowhere in case that ever stops being true. Nothing in it writes a
command station either: what a flash does to a device is `test_firmware.py`'s,
so the flasher here is usually a stand-in that says what became of a gesture
and never touches a cable. The one test that wires the real one up gives it a
pty and a fake esptool, as that file does.
"""

import asyncio
import contextlib
import gc
import json
import os
import socket
import struct
import time
import warnings
from collections.abc import Awaitable, Callable, Generator, Sequence
from http import HTTPStatus
from pathlib import Path
from typing import cast

import pytest

from dccex_usb.face import (
    CRLF,
    HEAD_END,
    NO_JOURNAL,
    NO_LOG,
    NO_STORE,
    STATUS,
    Answered,
    Counts,
    Ends,
    Face,
    Joins,
    Keeps,
    Kept,
    Loopback,
    Server,
    Writes,
    requested,
    response,
    under,
)
from dccex_usb.firmware import Doing, Flasher, Ran, Refusal, Saw, Stage, Wrote
from dccex_usb.framing import MAX_MESSAGE
from dccex_usb.journal import Journal
from dccex_usb.log import Log as Logged
from dccex_usb.station import READ_SIZE, to_stderr
from dccex_usb.store import Store
from dccex_usb.stream import CLOSE, GOING_AWAY, accepted
from tests.dccex_usb.test_firmware import FakeFetch
from tests.dccex_usb.test_station import (
    SHUTDOWN_S,
    Log,
    Pty,
    arriving,
    connect,
    open_fds,
    released,
    send,
    station,
    wedge,
)
from tests.dccex_usb.test_stream import masked
from tests.stores import Store as Fake

RELEASES = "https://api.example.invalid/repos/rails49/CommandStation-EX/releases"
ELSEWHERE = "https://api.example.invalid/repos/someone-else/CommandStation-EX/releases"

TAGS = ["v5.6.4-rails49.1", "v5.6.3-rails49.2"]
"""What the source carries, newest first, as the release API lists them."""

PUBLISHED = {
    "v5.6.4-rails49.1": "2025-09-14T10:32:07Z",
    "v5.6.3-rails49.2": "2025-08-02T18:05:44Z",
}
"""When the source published each of them, as the release API stamps them."""


def listing(tags: Sequence[str] = TAGS) -> bytes:
    """A releases document, as the API answers the source with one.

    Carrying more than the face reads, because the API does: what is asserted
    is the three facts about each release, and a reader that took the whole
    entry would be taken down by whatever the service returned the day it
    returned something else.
    """
    return json.dumps(
        [
            {
                "tag_name": tag,
                "name": f"CommandStation-EX {tag}",
                "published_at": PUBLISHED[tag],
                "assets": [
                    {
                        "name": "firmware.bin",
                        "browser_download_url": f"https://example.invalid/{tag}.bin",
                        "digest": "sha256:…",
                    }
                ],
            }
            for tag in tags
        ]
    ).encode()


CARRIED = [
    {
        "tag": tag,
        "title": f"CommandStation-EX {tag}",
        "published": PUBLISHED[tag],
        "flashable": True,
    }
    for tag in TAGS
]
"""What the face answers for `listing()`: each release as its **tag**, its
title, the moment it was published and whether it carries a firmware to write
with a digest to check the write against (#8, #81)."""


class Source:
    """The release API, faked: what it answers, and what was asked of it."""

    def __init__(self, answer: bytes | Exception | None = None) -> None:
        self._answer: bytes | Exception = listing() if answer is None else answer
        self.asked: list[str] = []

    async def __call__(self, url: str) -> bytes:
        self.asked.append(url)
        if isinstance(self._answer, Exception):
            raise self._answer
        return self._answer


TAG = TAGS[0]
"""The tag a caller names when it asks for a build to be written."""


class Writing:
    """The flasher, faked: the tags it was asked to write, what it says became
    of them, and how far it says the one in flight has got.

    It is the whole of what the face needs of the thing that holds the device
    (`Writes`), which is why a test can stand in for it: what a flash does to
    a station is `test_firmware.py`'s, and what a caller is told about it is
    this file's.
    """

    def __init__(self, wrote: Wrote | None = None, doing: Doing | None = None) -> None:
        self._wrote = wrote
        self.doing = doing
        self.asked: list[str] = []

    async def wanted(self, tag: str) -> Wrote:
        self.asked.append(tag)
        if self._wrote is not None:
            return self._wrote
        return Wrote(None, f"flashed '{tag}'")


class Counting:
    """The mirror, faked: how many clients it says are on its port.

    It is the whole of what the face needs to answer the count (`Counts`),
    which is why a test can stand in for it: what makes a client one is
    `test_station.py`'s, and what a page is told about them is this file's.
    """

    def __init__(self, clients: int = 0) -> None:
        self.clients = clients


def asking(tag: str = TAG) -> bytes:
    """A flash asked for, as the page's body says it: a tag and nothing else,
    because a tag is the only thing a caller names (GLOSSARY.md)."""
    return json.dumps({"tag": tag}).encode()


def face(
    fetch: Source | None = None,
    releases: str = RELEASES,
    flasher: Writes | None = None,
    counts: Counts | None = None,
    store: Keeps | None = None,
    journal: Kept | None = None,
    log: Kept | None = None,
) -> Face:
    """The face a test asks something of, built in one place.

    What it is configured with is the source of releases, what fetches a URL —
    a fake, because nothing in the gate reaches the release API — what writes
    a release onto the station, which is a fake for the same reason (the gate
    has no command station and runs no esptool), and the mirror the count of
    clients is read off, which is a fake because no port is bound here.

    The store is left out by default, which is a mirror started with no
    `--store`: the three script routes then answer a status and a sentence,
    and every other route answers as it always did. What the script routes are
    asked of is a face built with `holding()` below.

    The **journal** is left out by default for the same reason and says so the
    same way, and what its two routes are asked of is a face built with
    `kept()` below (ADR-0022 d.4).
    """
    return Face(
        releases,
        fetch=fetch if fetch is not None else Source(),
        flasher=flasher if flasher is not None else Writing(),
        counts=counts if counts is not None else Counting(),
        store=store,
        journal=journal,
        log=log,
    )


def test_a_request_to_the_face_answers_the_releases_the_source_carries() -> None:
    """The whole of what the face is for here: a client asks what releases
    the configured source carries and gets them back — the **tag** each is
    named by, the moment it was published and whether there is a firmware on
    it to write — so nobody has to type a tag from memory and nobody has to
    ask the release API themselves (#8)."""
    answered = asyncio.run(face().answer("GET", "/releases", b""))

    assert answered.status == HTTPStatus.OK
    assert answered.body == {"releases": CARRIED}


def test_the_releases_go_back_in_the_order_the_source_lists_them() -> None:
    """The order is the source's and is passed on as it came. Which of them is
    newest is a question about the dates that go back with them, and the page
    that draws them is what asks it (#8)."""
    answered = asyncio.run(
        face(Source(listing(list(reversed(TAGS))))).answer("GET", "/releases", b"")
    )

    listed = answered.body["releases"]
    assert isinstance(listed, list)
    named = cast(list[dict[str, object]], listed)
    assert [release["tag"] for release in named] == list(reversed(TAGS))


def test_a_release_with_no_firmware_on_it_is_listed_and_says_so() -> None:
    """A release published with nothing to write is a thing the source does,
    and a page that showed it like the rest would send an operator to a tag
    this app would refuse. It is listed, and it is listed as not flashable
    (#8, `firmware.py`)."""
    bare = json.dumps(
        [{"tag_name": TAG, "published_at": PUBLISHED[TAG], "assets": []}]
    ).encode()

    answered = asyncio.run(face(Source(bare)).answer("GET", "/releases", b""))

    assert answered.status == HTTPStatus.OK
    assert answered.body == {
        "releases": [
            {"tag": TAG, "title": "", "published": PUBLISHED[TAG], "flashable": False}
        ]
    }


def test_a_release_whose_firmware_reports_no_digest_is_not_flashable() -> None:
    """A firmware the source reports no digest for is one this app refuses to
    write — unchecked is not written (`firmware.py`, control ADR-0065 d.4) —
    so the flag the page offers the row on says so. Otherwise the sequence
    stops the locomotives and cuts track power for a write the mirror was never
    going to accept (#81).

    Listed all the same, like a release with no asset at all: what the source
    carries is what the page is shown, and the sentence stays the mirror's to
    give if somebody asks for this tag anyway.
    """
    unchecked = json.dumps(
        [
            {
                "tag_name": TAG,
                "published_at": PUBLISHED[TAG],
                "assets": [
                    {
                        "name": "firmware.bin",
                        "browser_download_url": f"https://example.invalid/{TAG}.bin",
                    }
                ],
            }
        ]
    ).encode()

    answered = asyncio.run(face(Source(unchecked)).answer("GET", "/releases", b""))

    assert answered.status == HTTPStatus.OK
    assert answered.body == {
        "releases": [
            {"tag": TAG, "title": "", "published": PUBLISHED[TAG], "flashable": False}
        ]
    }


def test_a_release_the_source_stamped_no_date_on_is_listed_without_one() -> None:
    """A draft carries no date, and a service under no obligation to us may
    stop carrying one at all. What the source carries is what the page is
    shown: the release is listed with an empty date rather than dropped, and
    the page puts it where a release with no date goes."""
    undated = json.dumps([{"tag_name": TAG, "assets": []}]).encode()

    answered = asyncio.run(face(Source(undated)).answer("GET", "/releases", b""))

    assert answered.status == HTTPStatus.OK
    assert answered.body == {
        "releases": [{"tag": TAG, "title": "", "published": "", "flashable": False}]
    }


def test_the_releases_are_read_from_the_source_the_face_was_configured_with() -> None:
    source = Source()

    asyncio.run(face(source, ELSEWHERE).answer("GET", "/releases", b""))

    assert source.asked == [ELSEWHERE]


def test_no_request_can_redirect_the_source() -> None:
    """The one thing the LAN's lack of authentication makes dangerous. A
    request that names a source — in the query, in the body, or both — is
    answered out of the configured one, because nothing reads either
    (control ADR-0042, firmware.py)."""
    source = Source()

    answered = asyncio.run(
        face(source).answer(
            "GET",
            f"/releases?releases={ELSEWHERE}&source={ELSEWHERE}",
            json.dumps({"releases": ELSEWHERE}).encode(),
        )
    )

    assert source.asked == [RELEASES]
    assert answered.status == HTTPStatus.OK
    assert answered.body == {"releases": CARRIED}


def test_a_source_that_cannot_be_reached_is_a_status_and_a_reason() -> None:
    """The release API is somebody else's service: the mirror mirrors what it
    is doing rather than falling over with it."""
    asked = face(Source(OSError("no route to host")))

    answered = asyncio.run(asked.answer("GET", "/releases", b""))

    assert answered.status == HTTPStatus.BAD_GATEWAY
    assert "no route to host" in str(answered.body["reason"])
    assert RELEASES in str(answered.body["reason"])


@pytest.mark.parametrize(
    "said",
    [
        pytest.param(b"<html>not json at all</html>", id="not json"),
        pytest.param(b'{"message": "Not Found"}', id="not a list"),
        pytest.param(
            b'[{"message": "Not Found"}]', id="a list of what is not a release"
        ),
    ],
)
def test_a_source_that_answers_with_nothing_usable_is_a_status_and_a_reason(
    said: bytes,
) -> None:
    asked = face(Source(said))

    answered = asyncio.run(asked.answer("GET", "/releases", b""))

    assert answered.status == HTTPStatus.BAD_GATEWAY
    assert RELEASES in str(answered.body["reason"])


def test_a_source_that_carries_no_releases_yet_is_an_empty_answer() -> None:
    """Not a refusal: the source answered, and what it said is that nothing
    has been published there. A page that said the API was unreachable would
    send somebody looking at the network."""
    asked = face(Source(listing([])))

    answered = asyncio.run(asked.answer("GET", "/releases", b""))

    assert answered.status == HTTPStatus.OK
    assert answered.body == {"releases": []}


def test_a_path_the_face_does_not_answer_is_a_refusal() -> None:
    """A face is private to its app and is not somewhere else to get at the
    railroad (GLOSSARY.md): what it does not answer, it says it does not."""
    source = Source()

    answered = asyncio.run(face(source).answer("GET", "/layout", b""))

    assert answered.status == HTTPStatus.NOT_FOUND
    assert source.asked == []


def test_the_releases_are_read_and_not_written() -> None:
    """A tag is chosen among what is published, and publishing is not this
    app's business. What writes one onto the station is #13, and it is not
    this path however it is asked for."""
    source = Source()

    answered = asyncio.run(face(source).answer("POST", "/releases", b""))

    assert answered.status == HTTPStatus.METHOD_NOT_ALLOWED
    assert source.asked == []


# -- the clients on the mirror's port -----------------------------------------


def test_the_face_says_how_many_clients_are_on_the_mirror_s_port() -> None:
    """The app's own business about itself: what the station cannot say and the
    app that holds the port can, so it is asked of that app (ADR-0008 d.4). It
    is the one reading the page drew that way, and the page stopped drawing it
    at #111; the face answers it still."""
    answered = asyncio.run(face(counts=Counting(3)).answer("GET", "/clients", b""))

    assert answered.status == HTTPStatus.OK
    assert answered.body == {"clients": 3}


def test_the_count_is_read_when_it_is_asked_for_and_never_kept() -> None:
    """A count held on the face would go stale between a client leaving and
    somebody asking. It is the fan-out's number, read at the question."""
    mirror = Counting(1)
    asking_face = face(counts=mirror)

    first = asyncio.run(asking_face.answer("GET", "/clients", b""))
    mirror.clients = 2
    second = asyncio.run(asking_face.answer("GET", "/clients", b""))

    assert (first.body, second.body) == ({"clients": 1}, {"clients": 2})


def test_nobody_on_the_port_is_a_count_and_not_a_refusal() -> None:
    """An empty port is an answer: on the box this UI exists for, a page and
    nothing else is the ordinary case (ADR-0008)."""
    answered = asyncio.run(face(counts=Counting(0)).answer("GET", "/clients", b""))

    assert answered.status == HTTPStatus.OK
    assert answered.body == {"clients": 0}


def test_the_count_is_read_and_not_written() -> None:
    """There is nothing here to change: who is on 2560 is decided by who
    dialled it, and never by a request to this face."""
    answered = asyncio.run(face().answer("POST", "/clients", b""))

    assert answered.status == HTTPStatus.METHOD_NOT_ALLOWED


# -- the flash ---------------------------------------------------------------


def test_a_named_tag_is_written_onto_the_station_and_the_caller_is_answered() -> None:
    """The gesture the face was written for (#13): the page names a release,
    the app that holds the device writes it, and whoever asked is told what
    happened rather than sent to read a log on the box (control ADR-0050)."""
    writing = Writing()

    answered = asyncio.run(face(flasher=writing).answer("POST", "/flash", asking()))

    assert writing.asked == [TAG]
    assert answered.status == HTTPStatus.OK
    assert answered.body == {"flashed": TAG}


def test_every_way_a_flash_is_refused_reaches_the_caller() -> None:
    """Nothing the flasher can turn a gesture down for is missing a status of
    its own: a refusal that fell through to one would tell a page the mirror
    had broken when what happened is that a tag names no release."""
    assert set(STATUS) == set(Refusal)


@pytest.mark.parametrize(
    "refusal, status",
    [
        pytest.param(Refusal.LATEST, HTTPStatus.BAD_REQUEST, id="latest"),
        pytest.param(Refusal.IN_FLIGHT, HTTPStatus.CONFLICT, id="one in flight"),
        pytest.param(
            Refusal.NO_STATION, HTTPStatus.SERVICE_UNAVAILABLE, id="no station"
        ),
        pytest.param(Refusal.NO_RELEASE, HTTPStatus.NOT_FOUND, id="no such release"),
        pytest.param(
            Refusal.SOURCE_AWAY, HTTPStatus.BAD_GATEWAY, id="the source is away"
        ),
        pytest.param(Refusal.NO_ASSET, HTTPStatus.BAD_GATEWAY, id="no firmware"),
        pytest.param(Refusal.NO_DIGEST, HTTPStatus.BAD_GATEWAY, id="no digest"),
        pytest.param(
            Refusal.NOT_PUBLISHED, HTTPStatus.BAD_GATEWAY, id="not what was published"
        ),
        pytest.param(
            Refusal.TOOL_FAILED, HTTPStatus.INTERNAL_SERVER_ERROR, id="esptool failed"
        ),
        pytest.param(
            Refusal.TOOL_KILLED, HTTPStatus.GATEWAY_TIMEOUT, id="esptool was killed"
        ),
        pytest.param(
            Refusal.RAISED, HTTPStatus.INTERNAL_SERVER_ERROR, id="something raised"
        ),
    ],
)
def test_what_a_flash_was_refused_for_is_a_status_and_a_reason(
    refusal: Refusal, status: HTTPStatus
) -> None:
    """Each of them a status the caller can act on: what it may ask again
    (409), what is the station's doing (503), what is the source's (502), and
    what is a page's own (400). The sentence is the flasher's, whole."""
    said = "the flasher's own sentence"

    answered = asyncio.run(
        face(flasher=Writing(Wrote(refusal, said))).answer("POST", "/flash", asking())
    )

    assert answered.status == status
    assert answered.body == {"reason": said}


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(b"", id="nothing"),
        pytest.param(b"v5.6.4-rails49.1", id="not json"),
        pytest.param(b'["v5.6.4-rails49.1"]', id="not an object"),
        pytest.param(b'{"release": "v5.6.4-rails49.1"}', id="names no tag"),
        pytest.param(b'{"tag": ""}', id="an empty tag"),
        pytest.param(b'{"tag": 5}', id="a tag that is not a name"),
    ],
)
def test_a_body_that_names_no_tag_is_refused_before_the_device(body: bytes) -> None:
    """A tag is the one thing a flash is asked with, and it is read the way a
    payload is read — one field, and every shape it is not is a refusal —
    because it arrives from a LAN with no authentication on it (control
    ADR-0042)."""
    writing = Writing()

    answered = asyncio.run(face(flasher=writing).answer("POST", "/flash", body))

    assert answered.status == HTTPStatus.BAD_REQUEST
    assert answered.body["reason"]
    assert writing.asked == []


def test_how_far_the_flash_in_flight_has_got_is_read_off_the_face() -> None:
    """What ADR-0012 adds (d.2): a flash is minutes long, and the page that
    asked — or any other tab, including one opened half way through — reads the
    stage and the percentage off this rather than waiting on the POST."""
    writing = Writing(doing=Doing(TAG, Stage.WRITING, 46))

    answered = asyncio.run(face(flasher=writing).answer("GET", "/flash", b""))

    assert answered.status == HTTPStatus.OK
    assert answered.body == {
        "flashing": {"tag": TAG, "stage": "writing", "percent": 46}
    }
    assert writing.asked == [], "reading how far a flash has got wrote the station"


@pytest.mark.parametrize(
    "stage",
    [
        pytest.param(Stage.FETCHING, id="fetching"),
        pytest.param(Stage.CHECKING, id="checking"),
        pytest.param(Stage.VERIFYING, id="verifying"),
    ],
)
def test_a_flash_that_is_not_writing_yet_carries_no_percentage(stage: Stage) -> None:
    """esptool counts the blocks it sends, and nothing counts a fetch or a
    hash: the stage is the whole of the reading outside the writing, and a
    number standing in for one would be a reading nobody made (ADR-0012
    d.2)."""
    answered = asyncio.run(
        face(flasher=Writing(doing=Doing(TAG, stage, None))).answer(
            "GET", "/flash", b""
        )
    )

    assert answered.status == HTTPStatus.OK
    assert answered.body == {
        "flashing": {"tag": TAG, "stage": stage.value, "percent": None}
    }


def test_no_flash_running_is_what_the_face_says_and_not_a_refusal() -> None:
    """The ordinary answer on a box where nobody is writing the station: the
    page asks on load so that a tab opened mid-flash shows one (ADR-0012 d.3),
    and most of the time there is none to show."""
    answered = asyncio.run(face(flasher=Writing()).answer("GET", "/flash", b""))

    assert answered.status == HTTPStatus.OK
    assert answered.body == {"flashing": None}


@pytest.mark.parametrize(
    "method", [pytest.param("PUT", id="put"), pytest.param("DELETE", id="deleted")]
)
def test_a_flash_is_asked_for_with_post_and_read_with_get(method: str) -> None:
    """Two things at this path and no third: the station is written by asking
    for it, and how far that has got is read."""
    writing = Writing()

    answered = asyncio.run(face(flasher=writing).answer(method, "/flash", asking()))

    assert answered.status == HTTPStatus.METHOD_NOT_ALLOWED
    assert writing.asked == []


def test_no_request_can_redirect_the_source_a_flash_is_written_from() -> None:
    """The same rule as the releases, on the path where it costs the most: a
    body that names a source is written out of the configured one, because
    nothing reads one. A source on the wire would let anyone on the wifi have
    the station run an arbitrary binary (control ADR-0042, firmware.py)."""
    writing = Writing()

    answered = asyncio.run(
        face(flasher=writing).answer(
            "POST",
            f"/flash?releases={ELSEWHERE}",
            json.dumps({"tag": TAG, "releases": ELSEWHERE}).encode(),
        )
    )

    assert writing.asked == [TAG]
    assert answered.status == HTTPStatus.OK


# -- the railroad's script ---------------------------------------------------

RAILROAD = "crossover-yard"
"""The railroad whose script is being edited. A name and nothing more: which
railroad is running is the bus's to say and is a row in `control`'s UI, so the
face names none of them (ADR-0015 d.5)."""

SCRIPT = '@on("power")\ndef power(t):\n    t.default()\n'
"""A script that compiles: the shortest thing of the shape a railroad's
document has (`dccex.script`, `dccex.sample`)."""

BROKEN = '@on("power")\ndef power(t)\n    t.default()\n'
"""The same script with the colon off the second line, which is where Python
says it stops making sense."""


def holding(store: Fake) -> Face:
    """A face reading and writing `store`, which is the fake of `control`'s
    routes on loopback (`tests/stores.py`).

    A fake and not a stand-in for the reader: the routes are `control`'s and
    documented there, so what is asserted here is the face against those
    routes as they are written down rather than against a second copy of what
    this app believes about them (ADR-0014, consequences,
    rails49/control#586). Nothing reaches a network — the fake is bound on
    loopback by the test that opens it.
    """
    return face(store=Store(store.url))


def test_the_railroads_are_not_listed_here(store: Fake) -> None:
    """The page edits the loaded railroad's script and no other, and which
    railroad that is is the bus's to say: a list is a thing nobody asks for
    now, so there is no route to ask it at (#238, ADR-0015 d.5 as amended)."""
    store.opens()

    answered = asyncio.run(holding(store).answer("GET", "/railroads", b""))

    assert answered.status == HTTPStatus.NOT_FOUND


def test_the_face_reads_one_railroad_s_script(store: Fake) -> None:
    """The text as the store holds it, under the railroad it is for."""
    store.holds(RAILROAD, SCRIPT)
    store.opens()

    answered = asyncio.run(holding(store).answer("GET", f"/scripts/{RAILROAD}", b""))

    assert answered.status == HTTPStatus.OK
    assert answered.body == {"script": RAILROAD, "text": SCRIPT}


def test_a_railroad_with_no_script_is_a_404_and_not_an_outage(store: Fake) -> None:
    """The ordinary state of a railroad nobody has written one for. It is the
    answer the page opens the sample under, so it cannot read as a store that
    could not be asked (ADR-0015 d.5)."""
    store.opens()

    answered = asyncio.run(holding(store).answer("GET", f"/scripts/{RAILROAD}", b""))

    assert answered.status == HTTPStatus.NOT_FOUND
    assert RAILROAD in str(answered.body["reason"])
    assert store.url in str(answered.body["reason"])


def test_a_script_applied_is_put_to_the_store(store: Fake) -> None:
    """What Apply comes to: the text compiles, so it reaches the store as the
    railroad's document and the page is told it was applied (ADR-0015 d.5).

    Server-side, which is the whole reason this route exists: a browser on the
    page's origin cannot reach the store, and a UI talks to the bus, the store
    and its own app's face (the organisation's ADR-0002).
    """
    store.opens()

    answered = asyncio.run(
        holding(store).answer(
            "PUT", f"/scripts/{RAILROAD}", json.dumps({"text": SCRIPT}).encode()
        )
    )

    assert answered.status == HTTPStatus.OK
    assert answered.body == {"applied": RAILROAD}
    assert store.saved == [(RAILROAD, {"script": RAILROAD, "text": SCRIPT})]


def test_a_script_that_does_not_compile_never_reaches_the_store(store: Fake) -> None:
    """The line and the message, and a store that was not asked (ADR-0015
    d.5).

    A stored text that does not compile is a railroad stood down at the next
    fetch for a document nobody was told was broken (d.3, d.4), so the compile
    comes first and the refusal carries what Python said: a page that showed
    only that the script is bad would leave somebody reading a page of Python
    for the line.
    """
    store.opens()

    answered = asyncio.run(
        holding(store).answer(
            "PUT", f"/scripts/{RAILROAD}", json.dumps({"text": BROKEN}).encode()
        )
    )

    assert answered.status == HTTPStatus.BAD_REQUEST
    assert "line 2" in str(answered.body["reason"])
    assert "expected" in str(answered.body["reason"])
    assert store.saved == []


def test_a_script_is_compiled_and_never_run(store: Fake) -> None:
    """Compiling says the text is Python and nothing else (ADR-0015 d.5).

    A document that raises the moment it runs compiles perfectly well, and it
    is applied: what its handlers do is the translator's to find out, in the
    process that has a station to send to (`dccex.script`). A face that ran one
    would be running a person's code beside every throttle's bytes, and this
    text is the one that says which happened.
    """
    store.opens()
    raises = 'raise RuntimeError("this script ran")\n'

    answered = asyncio.run(
        holding(store).answer(
            "PUT", f"/scripts/{RAILROAD}", json.dumps({"text": raises}).encode()
        )
    )

    assert answered.status == HTTPStatus.OK
    assert store.saved == [(RAILROAD, {"script": RAILROAD, "text": raises})]


def test_a_script_of_comments_alone_is_applied(store: Fake) -> None:
    """What a railroad with no script of its own is offered to start from: the
    sample, commented out (#185). It compiles to nothing, which is a railroad
    the translator sends its own commands for (ADR-0013 d.2)."""
    store.opens()
    commented = "# nothing yet\n"

    answered = asyncio.run(
        holding(store).answer(
            "PUT", f"/scripts/{RAILROAD}", json.dumps({"text": commented}).encode()
        )
    )

    assert answered.status == HTTPStatus.OK
    assert store.saved == [(RAILROAD, {"script": RAILROAD, "text": commented})]


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(b"", id="nothing"),
        pytest.param(b"not json at all", id="not json"),
        pytest.param(b'"a script"', id="not a document"),
        pytest.param(b"{}", id="no text in it"),
        pytest.param(b'{"text": 12}', id="a text that is not a string"),
        pytest.param(b'{"script": "crossover-yard"}', id="the railroad and no text"),
    ],
)
def test_a_body_that_names_no_text_is_refused_before_the_store(
    store: Fake, body: bytes
) -> None:
    """Read the way every payload here is read: one field, and every shape it
    is not is a refusal rather than an exception."""
    store.opens()

    answered = asyncio.run(holding(store).answer("PUT", f"/scripts/{RAILROAD}", body))

    assert answered.status == HTTPStatus.BAD_REQUEST
    assert store.saved == []


def test_a_store_that_is_away_is_a_status_and_a_reason(store: Fake) -> None:
    """The store is somebody else's service on the box's own network, and the
    mirror says what it is doing rather than falling over with it — the same
    status the releases get for the same reason. The store is not opened
    here."""
    asked = holding(store)

    for method, path, body in (
        ("GET", f"/scripts/{RAILROAD}", b""),
        ("PUT", f"/scripts/{RAILROAD}", json.dumps({"text": SCRIPT}).encode()),
    ):
        answered = asyncio.run(asked.answer(method, path, body))

        assert answered.status == HTTPStatus.BAD_GATEWAY, path
        assert store.url in str(answered.body["reason"]), path


def test_a_mirror_with_no_store_says_so_and_answers_everything_else() -> None:
    """A mirror is an app that holds a cable and repeats it, and a box running
    one beside a command station and nothing else has no store to be given
    (ADR-0001). The two script routes say that in a sentence; the station's
    own five answer as they always did."""
    asked = face()

    for method, path in (
        ("GET", f"/scripts/{RAILROAD}"),
        ("PUT", f"/scripts/{RAILROAD}"),
    ):
        answered = asyncio.run(
            asked.answer(method, path, json.dumps({"text": SCRIPT}).encode())
        )

        assert answered.status == HTTPStatus.SERVICE_UNAVAILABLE, path
        assert answered.body == {"reason": NO_STORE}, path

    assert asyncio.run(asked.answer("GET", "/releases", b"")).status == HTTPStatus.OK


@pytest.mark.parametrize(
    "method",
    [pytest.param("POST", id="posted"), pytest.param("DELETE", id="deleted")],
)
def test_a_script_is_read_with_get_and_applied_with_put(
    store: Fake, method: str
) -> None:
    """Two verbs and no third. Deleting a script is not on this face (#185's
    out of scope), and a POST is not how a document with a name of its own is
    written — the store's own route takes a PUT (ADR-0015 d.1)."""
    store.holds(RAILROAD, SCRIPT)
    store.opens()

    answered = asyncio.run(holding(store).answer(method, f"/scripts/{RAILROAD}", b""))

    assert answered.status == HTTPStatus.METHOD_NOT_ALLOWED
    assert store.saved == []


@pytest.mark.parametrize(
    "path",
    [
        pytest.param("/scripts", id="no railroad"),
        pytest.param("/scripts/", id="an empty name"),
        pytest.param("/scripts/a/b", id="a name with a level in it"),
        pytest.param("/scripts/crossover-yard/text", id="something below one"),
    ],
)
def test_a_path_that_names_no_one_railroad_is_not_a_route(
    store: Fake, path: str
) -> None:
    """One level below the route and no deeper, which is the line the store
    draws on its own paths: a railroad called `a/b` is a name nobody has
    rather than a route of its own. `/scripts` with nothing on it is not every
    railroad at once."""
    store.opens()

    answered = asyncio.run(holding(store).answer("GET", path, b""))

    assert answered.status == HTTPStatus.NOT_FOUND
    assert store.asked == []


@pytest.mark.parametrize(
    "path,railroad",
    [
        pytest.param("/scripts/crossover-yard", "crossover-yard", id="a name"),
        pytest.param("/scripts/two%20words", "two words", id="a space in one"),
        pytest.param("/scripts/a%2Fb", None, id="a level escaped into one"),
        pytest.param("/scripts", None, id="no railroad"),
        pytest.param("/releases", None, id="another route"),
    ],
)
def test_the_railroad_a_path_names_is_the_name_itself(
    path: str, railroad: str | None
) -> None:
    """A browser escapes what it puts in a path, and the store is asked about
    the railroad's own name: the unescaping is the face's and the escaping for
    the store is `store.py`'s, so a railroad with a space in its name is one
    name all the way through.

    A name with a level escaped into it is no railroad here either. Unescaping
    it and then refusing it is what keeps `a/b` a name the store does not have
    rather than a route of its own, which is the line the store draws on its
    own paths (rails49/control#586).
    """
    assert under(path) == railroad


# -- the journal -------------------------------------------------------------

LINES = (
    '{"at": "2026-10-12T18:00:00.000+00:00", "railroad": "crossover-yard",'
    ' "build": "g1", "said": "<p1>"}\n'
    '{"at": "2026-10-12T18:00:01.000+00:00", "railroad": "crossover-yard",'
    ' "build": "g1", "said": "<* TRACK C INVERT (fast) *>", "district": "C",'
    ' "mode": "MAIN_AUTO", "limit": 2000}\n'
)
"""Two lines of a journal, as the translator wrote them (ADR-0022 d.2,
`dccex.journal`). Text and not objects: what the face serves is the file's
bytes, so what a test writes is what it expects back."""


def kept(path: Path, text: str = LINES) -> Face:
    """A face serving the journal at `path`, which is the file the translator
    appends to on the volume both containers mount (ADR-0022 d.4).

    The real reader on a real file, because what is asserted of this route
    is the file: a stand-in that answered bytes would say nothing about a trim
    the translator renames over it.
    """
    if text:
        path.write_text(text, encoding="utf-8")
    return face(journal=Journal(path))


def test_the_journal_goes_back_as_the_bytes_the_translator_wrote(
    tmp_path: Path,
) -> None:
    """The file as it is, and nothing read out of it: the face serves what
    another app wrote and decides nothing about a line (ADR-0022 d.4, d.3).

    What a line means is the page's, in one pure function over the whole file
    (d.5, `ui/src/journal.js`).
    """
    path = tmp_path / "journal.jsonl"

    answered = asyncio.run(kept(path).answer("GET", "/journal", b""))

    assert answered.status == HTTPStatus.OK
    assert answered.served == LINES.encode()
    assert answered.body == {}


def test_a_journal_that_is_not_there_is_an_empty_body_and_not_a_404(
    tmp_path: Path,
) -> None:
    """The ordinary state of a box whose translator has written no line yet:
    the volume is mounted and the file is not made until something is
    appended. A status that said the record was missing would send somebody
    looking for a mount that is there."""
    answered = asyncio.run(
        kept(tmp_path / "journal.jsonl", "").answer("GET", "/journal", b"")
    )

    assert answered.status == HTTPStatus.OK
    assert answered.served == b""


def test_the_face_reads_no_line_of_the_journal(tmp_path: Path) -> None:
    """The bytes as they are, whatever is in them (ADR-0022 d.4).

    A journal whose last line is half written is what a reader finds while the
    translator is in the middle of one, and a face that parsed the file would
    answer an outage for a record that is perfectly good up to there. What a
    line means is the page's, over the whole file (d.3, d.5).
    """
    path = tmp_path / "journal.jsonl"
    half = LINES + '{"at": "2026-10-12T18:00:02.000+00:00", "rail'

    answered = asyncio.run(kept(path, half).answer("GET", "/journal", b""))

    assert answered.status == HTTPStatus.OK
    assert answered.served == half.encode()


def test_the_journal_goes_back_as_lines_and_not_as_a_document(
    tmp_path: Path,
) -> None:
    """One JSON object per line is what the translator writes, and it is what
    the answer says it is: a page that read this as JSON would have one
    document to parse and a parse error for a file with two lines in it."""
    path = tmp_path / "journal.jsonl"

    on_the_wire = response(asyncio.run(kept(path).answer("GET", "/journal", b"")))

    assert b"Content-Type: application/x-ndjson" in on_the_wire
    assert on_the_wire.endswith(LINES.encode())
    assert f"Content-Length: {len(LINES.encode())}".encode() in on_the_wire


def test_a_trim_renamed_over_the_journal_is_what_is_served_next(
    tmp_path: Path,
) -> None:
    """The translator trims the file by renaming a new one over it (ADR-0022
    d.4), and the face opens the file by name on every read."""
    path = tmp_path / "journal.jsonl"
    asked = kept(path)
    asyncio.run(asked.answer("GET", "/journal", b""))
    trimmed = tmp_path / "journal.jsonl.trimmed"
    trimmed.write_text(LINES.splitlines(keepends=True)[-1], encoding="utf-8")
    trimmed.replace(path)

    answered = asyncio.run(asked.answer("GET", "/journal", b""))

    assert answered.served == LINES.splitlines(keepends=True)[-1].encode()


def test_a_mirror_with_no_journal_says_so() -> None:
    """A box mirroring a cable with nothing else running has no translator
    beside it and no record to serve (ADR-0022 d.1), so the route answers a
    status and a sentence the way the script routes do with no store. The
    station's own routes answer as they always did."""
    asked = face()

    answered = asyncio.run(asked.answer("GET", "/journal", b""))

    assert answered.status == HTTPStatus.SERVICE_UNAVAILABLE
    assert answered.body == {"reason": NO_JOURNAL}
    assert answered.served is None

    assert asyncio.run(asked.answer("GET", "/releases", b"")).status == HTTPStatus.OK


@pytest.mark.parametrize(
    "method",
    [
        pytest.param("PUT", id="put"),
        pytest.param("POST", id="posted"),
        pytest.param("DELETE", id="deleted"),
    ],
)
def test_the_journal_is_read_with_get_and_nothing_else(
    tmp_path: Path, method: str
) -> None:
    """Nothing writes or empties the file through the face: the journal is
    the translator's to keep, and it trims it itself (ADR-0022 d.1, d.4)."""
    path = tmp_path / "journal.jsonl"

    answered = asyncio.run(kept(path).answer(method, "/journal", LINES.encode()))

    assert answered.status == HTTPStatus.METHOD_NOT_ALLOWED
    assert path.read_text(encoding="utf-8") == LINES


def test_a_page_from_another_origin_reaches_no_journal(tmp_path: Path) -> None:
    """The record keeps the rule the rest of the face keeps (ADR-0004 d.4). A
    page somewhere else that could read it would be reading what a railroad
    has been doing through an interface private to this app."""
    path = tmp_path / "journal.jsonl"

    answered = asyncio.run(
        kept(path).answer("GET", "/journal", b"", origin=ELSEWHERE_ORIGIN, host=LABEL)
    )

    assert answered.status == HTTPStatus.FORBIDDEN
    assert answered.served is None
    assert path.read_text(encoding="utf-8") == LINES


# -- the stream --------------------------------------------------------------

KEY = "dGhlIHNhbXBsZSBub25jZQ=="
"""What a browser names when it opens a stream. RFC 6455's own example, so the
token that answers it is the standard's and not this suite's."""


def test_a_page_opening_the_stream_is_answered_with_the_token_it_asked_for() -> None:
    """The gesture #14 adds: the page asks for the station's conversation and
    the face says it may have it. What rides on it afterwards is not routing's
    — this answer is the last thing about the connection that is a request."""
    answered = asyncio.run(face().answer("GET", "/stream", b"", key=KEY))

    assert answered.status == HTTPStatus.SWITCHING_PROTOCOLS
    assert answered.upgrade == accepted(KEY)


def test_the_stream_is_opened_by_upgrading_and_fetched_no_other_way() -> None:
    """There is nothing at this path to read: what it carries is what the
    station is saying now, and a caller that asked for it as a page asked for
    a thing that does not exist."""
    answered = asyncio.run(face().answer("GET", "/stream", b""))

    assert answered.status == HTTPStatus.BAD_REQUEST
    assert answered.body["reason"]
    assert not answered.upgrade


@pytest.mark.parametrize(
    "method", [pytest.param("POST", id="posted"), pytest.param("PUT", id="put")]
)
def test_the_stream_is_opened_and_not_written_to(method: str) -> None:
    """What a page types reaches the station on the stream it already has, and
    not as a request: the mirror's port is what a message is written to, and a
    request that carried one would be a second way in (ADR-0007)."""
    answered = asyncio.run(face().answer(method, "/stream", b"<t 3 50 1>", key=KEY))

    assert answered.status == HTTPStatus.METHOD_NOT_ALLOWED
    assert not answered.upgrade


def test_an_answer_that_is_not_an_upgrade_says_so_on_the_wire() -> None:
    """The two shapes an answer has: a status with a JSON body, or the upgrade
    that hands the connection over. A caller reading one as the other is a page
    holding a socket nobody is going to talk on."""
    fetched = response(Answered(HTTPStatus.OK, {"releases": CARRIED}))
    opened = response(Answered(HTTPStatus.SWITCHING_PROTOCOLS, {}, accepted(KEY)))

    assert b"Content-Type: application/json" in fetched
    assert b"Connection: close" in fetched
    assert b"101 Switching Protocols" in opened
    assert accepted(KEY).encode() in opened
    assert b"Content-Length" not in opened


# -- the door's side ---------------------------------------------------------

LABEL = "dccex.example.invalid"
"""The box's `dccex` label: the one origin the page and the face share."""

PAGE = f"https://{LABEL}"
"""What a browser sends as the origin of a page served at that label. It is
`https` where the face is spoken to over plain HTTP, because the door
terminates TLS and the face is behind it (ADR-0004)."""

ELSEWHERE_ORIGIN = "https://somebody-else.example.invalid"


def test_a_page_on_the_face_s_own_origin_is_answered() -> None:
    """The page the face exists for: it is served at the label, it asks under
    the prefix, and its browser says so."""
    answered = asyncio.run(
        face().answer("GET", "/releases", b"", origin=PAGE, host=LABEL)
    )

    assert answered.status == HTTPStatus.OK
    assert answered.body == {"releases": CARRIED}


@pytest.mark.parametrize(
    "origin",
    [
        pytest.param(ELSEWHERE_ORIGIN, id="another label"),
        pytest.param("http://" + LABEL + ".example.invalid", id="a longer name"),
        pytest.param("null", id="no origin a browser will name"),
    ],
)
def test_a_page_from_another_origin_is_refused(origin: str) -> None:
    """A face is private to its app and is on the page's origin (ADR-0004).
    A page somewhere else asking this app about the command station is
    refused before it is routed, so what it asks for does not matter."""
    source = Source()

    answered = asyncio.run(
        face(source).answer("GET", "/releases", b"", origin=origin, host=LABEL)
    )

    assert answered.status == HTTPStatus.FORBIDDEN
    assert LABEL in str(answered.body["reason"])
    assert source.asked == []


def test_a_page_from_another_origin_may_not_open_the_stream() -> None:
    """The route the origin check matters most on. A browser does not ask
    before opening a stream — there is no preflight on one — so the origin it
    names is the whole of what keeps a page somewhere else off the command
    station's conversation (ADR-0004 d.4)."""
    answered = asyncio.run(
        face().answer(
            "GET", "/stream", b"", origin=ELSEWHERE_ORIGIN, host=LABEL, key=KEY
        )
    )

    assert answered.status == HTTPStatus.FORBIDDEN
    assert not answered.upgrade


def test_a_caller_that_names_no_origin_is_not_a_page_from_another_one() -> None:
    """`curl` on the box, and a page's own browser on a same-origin read: an
    origin is what a browser attaches, and holding a page to one is the whole
    of what this check is. What limits the rest is the LAN (control
    ADR-0042)."""
    answered = asyncio.run(face().answer("GET", "/releases", b"", host=LABEL))

    assert answered.status == HTTPStatus.OK


@pytest.mark.parametrize(
    "method,path",
    [
        pytest.param("GET", "/scripts/crossover-yard", id="a script read"),
        pytest.param("PUT", "/scripts/crossover-yard", id="a script applied"),
    ],
)
def test_a_page_from_another_origin_reaches_no_script(
    store: Fake, method: str, path: str
) -> None:
    """The routes that reach `control`'s store keep the rule the rest keep
    (ADR-0004 d.4, #185).

    It matters more here than on the station's own routes: a page somewhere
    else that could apply a script would be editing a railroad's document
    through an interface that is private to this app, and the store's own
    refusal never sees the request — what asks it is this app, on the box's
    network, with no origin on the ask at all (`store.py`).
    """
    store.holds("crossover-yard", SCRIPT)
    store.opens()

    answered = asyncio.run(
        holding(store).answer(
            method,
            path,
            json.dumps({"text": SCRIPT}).encode(),
            origin=ELSEWHERE_ORIGIN,
            host=LABEL,
        )
    )

    assert answered.status == HTTPStatus.FORBIDDEN
    assert store.asked == []
    assert store.saved == []


UNREADABLE = "//[v"
"""A request target that `urlsplit` cannot read: a host that opens an IPv6
literal and never closes it. A browser does not send this; something pointed
at the port by hand does."""


@pytest.mark.parametrize(
    "asked",
    [
        pytest.param(UNREADABLE, id="an unclosed IPv6 literal"),
        pytest.param("http://[::1", id="a whole URL with one"),
    ],
)
def test_a_target_that_cannot_be_read_is_refused_rather_than_dropped(
    asked: str,
) -> None:
    """A malformed target is a bad request and is answered as one. Reading it
    is `urlsplit`'s, which raises on a host it cannot parse rather than
    returning something; left to escape, that ends the connection with no
    answer on it at all and a traceback on the box."""
    source = Source()

    answered = asyncio.run(face(source).answer("GET", asked, b""))

    assert answered.status == HTTPStatus.BAD_REQUEST
    assert source.asked == []


def test_an_origin_that_cannot_be_read_is_somewhere_else() -> None:
    """An origin is held to the host it names, so one that cannot be read
    names no host and is not this one. It is refused like any other page from
    somewhere else — the direction that is safe when the check cannot be
    made — rather than raising out of the routing."""
    source = Source()

    answered = asyncio.run(
        face(source).answer("GET", "/releases", b"", origin="http://[::1", host=LABEL)
    )

    assert answered.status == HTTPStatus.FORBIDDEN
    assert source.asked == []


def test_the_prefix_is_stripped_before_the_face_sees_it() -> None:
    """The face's address is a path prefix on the page's origin, and the door
    takes it off on the way through (ADR-0004). So the face answers
    `/releases` and not the address a browser types: a prefix arriving here
    is a door that did not strip it, which is a path this does not answer."""
    source = Source()

    answered = asyncio.run(face(source).answer("GET", "/dccex-usb/releases", b""))

    assert answered.status == HTTPStatus.NOT_FOUND
    assert source.asked == []


PATIENCE_S = 2.0
TIMEOUT_S = 5.0


def request(
    method: str = "GET",
    target: str = "/releases",
    body: bytes = b"",
    origin: str = "",
) -> bytes:
    """One HTTP request, as the UI's page makes it and as the door passes it
    on: the label it was addressed to, and the origin of the page that asked
    where a browser attached one."""
    head = (
        f"{method} {target} HTTP/1.1\r\n"
        f"Host: {LABEL}\r\n"
        + (f"Origin: {origin}\r\n" if origin else "")
        + f"Content-Length: {len(body)}\r\n"
        "\r\n"
    )
    return head.encode() + body


async def ask(port: int, asked: bytes = request()) -> tuple[int, object]:
    """Ask the face over TCP and read the whole answer back.

    Read to end-of-file rather than by the length it reports: what is asserted
    is what the face said, and a reader that trusted the header could not
    notice a body that disagreed with it.
    """
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        writer.write(asked)
        await writer.drain()
        answered = await reader.read()
    finally:
        writer.close()
        await writer.wait_closed()
    head, _, body = answered.partition(b"\r\n\r\n")
    status = int(head.split(b" ")[1])
    return status, json.loads(body)


class Unjoined:
    """What joins the mirror's port here, and never does. A test that wants a
    stream says how the mirror is reached, and every other one is about a face
    that is asked a question and answers it."""

    async def __call__(self) -> Ends:
        raise AssertionError("the mirror's port was joined")


def served(
    asked: Face | None = None,
    *,
    joins: Joins | None = None,
    log: Callable[[str], None] = to_stderr,
    patience_s: float = PATIENCE_S,
) -> Server:
    """The face on a port the OS chooses, built in one place.

    What a test names is what it is about — a face configured its own way, how
    the mirror is joined for a monitor, the log it reads, the patience it runs
    out of — and everything else is what the app is served with. The port is
    always the OS's: a suite that bound the face's own would pass or fail on
    what else the machine is running.
    """
    return Server(
        asked if asked is not None else face(),
        0,
        joins=joins if joins is not None else Unjoined(),
        log=log,
        patience_s=patience_s,
    )


def test_the_server_is_handed_back_unstarted() -> None:
    """Constructing one binds nothing: a test starts it, asks it the port the
    OS chose, and stops it, which is the split `Station` is driven by."""

    async def started_and_stopped() -> None:
        server = served()
        with pytest.raises(RuntimeError):
            assert server.port

        await server.start()
        port = server.port
        assert port > 0
        status, _ = await ask(port)
        assert status == HTTPStatus.OK

        await server.close()
        with pytest.raises(OSError):
            await asyncio.open_connection("127.0.0.1", port)

    asyncio.run(asyncio.wait_for(started_and_stopped(), TIMEOUT_S))


def test_a_request_on_the_port_is_answered_with_what_routing_said() -> None:
    async def asked() -> tuple[int, object]:
        server = served()
        await server.start()
        try:
            return await ask(server.port)
        finally:
            await server.close()

    status, body = asyncio.run(asyncio.wait_for(asked(), TIMEOUT_S))

    assert status == HTTPStatus.OK
    assert body == {"releases": CARRIED}


def test_a_script_applied_on_the_port_reaches_the_store(store: Fake) -> None:
    """The one route with a body that is not a tag, over TCP (#185).

    Routing is asked directly everywhere else in this file, because routing is
    a function; what is asserted here is the step between — a `PUT` with a
    page of Python in it, read off the connection by the length it named and
    handed to the route that stores it.
    """
    store.opens()

    async def asked() -> tuple[int, object]:
        server = served(holding(store))
        await server.start()
        try:
            return await ask(
                server.port,
                request(
                    "PUT",
                    f"/scripts/{RAILROAD}",
                    json.dumps({"text": SCRIPT}).encode(),
                    origin=PAGE,
                ),
            )
        finally:
            await server.close()

    status, body = asyncio.run(asyncio.wait_for(asked(), TIMEOUT_S))

    assert status == HTTPStatus.OK
    assert body == {"applied": RAILROAD}
    assert store.saved == [(RAILROAD, {"script": RAILROAD, "text": SCRIPT})]


@pytest.mark.parametrize(
    "asked, status",
    [
        pytest.param(
            request(target="/layout"), HTTPStatus.NOT_FOUND, id="no such path"
        ),
        pytest.param(
            request(method="POST", body=b'{"tag": "v5.6.4-rails49.1"}'),
            HTTPStatus.METHOD_NOT_ALLOWED,
            id="a method with a body",
        ),
        pytest.param(b"hello?\r\n\r\n", HTTPStatus.BAD_REQUEST, id="not a request"),
        pytest.param(
            b"GET /releases HTTP/1.1\r\nContent-Length: 0\r\nContent-Length: 7\r\n\r\n",
            HTTPStatus.BAD_REQUEST,
            id="two answers to how much body is coming",
        ),
        pytest.param(
            request(origin=ELSEWHERE_ORIGIN),
            HTTPStatus.FORBIDDEN,
            id="a page from another origin",
        ),
    ],
)
def test_what_the_face_will_not_answer_comes_back_as_a_status_and_a_reason(
    asked: bytes, status: int
) -> None:
    """Including the request with a body: it is read off the connection
    before the answer goes back, so a caller gets its status rather than a
    connection closed under what it was still sending."""

    async def refused() -> tuple[int, object]:
        server = served()
        await server.start()
        try:
            return await ask(server.port, asked)
        finally:
            await server.close()

    got, body = asyncio.run(asyncio.wait_for(refused(), TIMEOUT_S))

    assert got == status
    assert isinstance(body, dict) and body["reason"]


def test_the_page_s_own_origin_arrives_on_the_head_and_is_answered() -> None:
    """The other half of the refusal above: what the door passes on is the
    label it answered on and the origin the browser named, and a page on that
    label is the caller the face is for."""

    async def asked() -> tuple[int, object]:
        server = served()
        await server.start()
        try:
            return await ask(server.port, request(origin=PAGE))
        finally:
            await server.close()

    status, body = asyncio.run(asyncio.wait_for(asked(), TIMEOUT_S))

    assert status == HTTPStatus.OK
    assert body == {"releases": CARRIED}


IMPATIENT_S = 0.05
"""A patience small enough that a flash outlasts it here the way a real one
outlasts ten seconds."""

WRITES_S = IMPATIENT_S * 5


class Slow:
    """A flasher that takes longer than the caller's patience, which every
    real one does: esptool is a minute or two."""

    doing: Doing | None = None

    def __init__(self, takes_s: float) -> None:
        self._takes_s = takes_s

    async def wanted(self, tag: str) -> Wrote:
        await asyncio.sleep(self._takes_s)
        return Wrote(None, f"flashed '{tag}'")


def test_a_flash_is_answered_however_long_the_station_takes() -> None:
    """What a request is given is the caller's time and not the station's. A
    flash is minutes of esptool with a timeout of its own (firmware.py), and a
    face that timed its own answer out would leave the page that asked with a
    closed socket and a station that was written anyway — the one outcome
    nobody can say anything about afterwards."""

    async def asked() -> tuple[int, object]:
        server = served(face(flasher=Slow(WRITES_S)), patience_s=IMPATIENT_S)
        await server.start()
        try:
            return await ask(
                server.port, request(method="POST", target="/flash", body=asking())
            )
        finally:
            await server.close()

    status, body = asyncio.run(asyncio.wait_for(asked(), TIMEOUT_S))

    assert status == HTTPStatus.OK
    assert body == {"flashed": TAG}


def test_a_caller_that_says_nothing_is_let_go_of() -> None:
    """The other half of that: what the patience is for is a caller that
    opened a connection and never asked anything, which the process holding
    the command station does not wait on for as long as the railroad runs."""

    async def waited() -> bytes:
        server = served(patience_s=IMPATIENT_S)
        await server.start()
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", server.port)
            try:
                return await reader.read()
            finally:
                writer.close()
                with contextlib.suppress(ConnectionResetError):
                    await writer.wait_closed()
        finally:
            await server.close()

    assert asyncio.run(asyncio.wait_for(waited(), TIMEOUT_S)) == b""


def test_a_source_that_cannot_be_reached_is_said_on_the_box_as_well() -> None:
    """The caller is told, and so is whoever is reading the app's log: a
    release API that is away is not the caller's doing, and the page that asked
    may be nobody's at the moment (control ADR-0050). What the face refuses a
    caller for stays the caller's own to read."""
    said: list[str] = []

    async def asked() -> tuple[int, object]:
        server = served(face(Source(OSError("no route to host"))), log=said.append)
        await server.start()
        try:
            return await ask(server.port)
        finally:
            await server.close()

    status, _ = asyncio.run(asyncio.wait_for(asked(), TIMEOUT_S))

    assert status == HTTPStatus.BAD_GATEWAY
    assert [line for line in said if "no route to host" in line]


def test_what_the_face_refuses_a_caller_for_is_not_said_on_the_box() -> None:
    said: list[str] = []

    async def asked() -> tuple[int, object]:
        server = served(log=said.append)
        await server.start()
        try:
            return await ask(server.port, request(target="/layout"))
        finally:
            await server.close()

    status, _ = asyncio.run(asyncio.wait_for(asked(), TIMEOUT_S))

    assert status == HTTPStatus.NOT_FOUND
    assert said == []


# -- the wiring --------------------------------------------------------------


def test_a_tag_asked_for_on_the_face_is_written_by_the_mirror_that_holds_it() -> None:
    """The whole of it through one socket, with a pty for the command station:
    a page asks the face for a named release, the mirror lets the device go,
    esptool is run on it, the mirror takes it back, and the caller is answered.

    What runs is a fake, because esptool cannot write a pty and nothing in the
    gate may need a command station — and it is what says the device was away
    while it ran, which is the one ordering that can leave the railroad with a
    closed port and no firmware (control ADR-0065).
    """

    async def scenario() -> None:
        log = Log()
        cable = Pty()
        mirror = station(cable.path, log)
        held: list[bool] = []

        async def runner(command: Sequence[str], timeout_s: float, saw: Saw) -> Ran:
            held.append(mirror.held)
            return Ran(0, "")

        flasher = Flasher(mirror, RELEASES, fetch=FakeFetch(), runner=runner, log=log)
        streamed = served(face(flasher=flasher))
        await mirror.start()
        await streamed.start()
        try:
            await log.wait_for("serial open")

            status, body = await ask(
                streamed.port, request(method="POST", target="/flash", body=asking())
            )

            assert (status, body) == (HTTPStatus.OK, {"flashed": TAG})
            assert held == [False], "esptool ran with the mirror on the port"
            await log.wait_for_count("serial open", 2)
            assert mirror.held, "the mirror did not take the device back"
        finally:
            await streamed.close()
            await mirror.close()
            cable.close()

    asyncio.run(asyncio.wait_for(scenario(), TIMEOUT_S))


def test_how_far_a_flash_has_got_is_read_while_the_flash_is_still_running() -> None:
    """ADR-0012 through a socket, with a pty for the command station: esptool
    is writing, the page asks how far that has got on a second request, and it
    is answered while the POST that asked for the flash is still waiting (d.1,
    d.2, d.3). A tab opened mid-flash reads the same thing.

    What runs is a fake and it says one of esptool's progress lines, because
    nothing in the gate may need a command station.
    """

    async def scenario() -> None:
        log = Log()
        cable = Pty()
        mirror = station(cable.path, log)
        writing = asyncio.Event()
        let_go = asyncio.Event()

        async def runner(command: Sequence[str], timeout_s: float, saw: Saw) -> Ran:
            saw(
                "Writing at 0x00010000 ━━━━━━━━━━━━━╸                 46.0% 482345/1048576 [0s] "
            )
            writing.set()
            await let_go.wait()
            return Ran(0, "")

        flasher = Flasher(mirror, RELEASES, fetch=FakeFetch(), runner=runner, log=log)
        streamed = served(face(flasher=flasher))
        await mirror.start()
        await streamed.start()
        try:
            await log.wait_for("serial open")
            flash = asyncio.create_task(
                ask(
                    streamed.port,
                    request(method="POST", target="/flash", body=asking()),
                )
            )
            await writing.wait()

            asked = await ask(streamed.port, request(target="/flash"))

            assert asked == (
                HTTPStatus.OK,
                {"flashing": {"tag": TAG, "stage": "writing", "percent": 46}},
            )
            let_go.set()
            assert await flash == (HTTPStatus.OK, {"flashed": TAG})
            assert await ask(streamed.port, request(target="/flash")) == (
                HTTPStatus.OK,
                {"flashing": None},
            )
        finally:
            let_go.set()
            await streamed.close()
            await mirror.close()
            cable.close()

    asyncio.run(asyncio.wait_for(scenario(), TIMEOUT_S))


def test_serving_the_face_disturbs_neither_the_device_nor_the_mirror_s_port() -> None:
    """The face beside the real mirror, with a pty for the command station.

    A face is one more thing in the process that holds the railroad's one
    serial device, so what is asserted here is everything it does not do: it
    is a port of its own, the station's conversation goes on through the
    mirror's port both ways while the face is answering, and the device is
    still held afterwards.
    """

    async def scenario() -> None:
        log = Log()
        cable = Pty()
        mirror = station(cable.path, log)
        streamed = served()
        await mirror.start()
        await streamed.start()
        try:
            await log.wait_for("serial open")
            assert streamed.port != mirror.port

            status, body = await ask(streamed.port)
            assert (status, body) == (HTTPStatus.OK, {"releases": CARRIED})

            reader, writer = await connect(mirror)
            await send(writer, b"<s>")
            assert await arriving(cable.master, len(b"<s>")) == b"<s>"
            os.write(cable.master, b"<iDCC-EX>")
            assert await reader.readexactly(len(b"<iDCC-EX>")) == b"<iDCC-EX>"
            assert mirror.held, "the face took the device from the mirror"

            writer.close()
            await writer.wait_closed()
        finally:
            await streamed.close()
            await mirror.close()
            cable.close()

    asyncio.run(asyncio.wait_for(scenario(), TIMEOUT_S))


# -- the monitor's stream ----------------------------------------------------


def upgrade(origin: str = "", target: str = "/stream", key: str = KEY) -> bytes:
    """What a browser sends to open a stream: a request like any other, with
    the key that says what it is opening and the origin of the page it is
    opening from."""
    head = (
        f"GET {target} HTTP/1.1\r\n"
        f"Host: {LABEL}\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        "Sec-WebSocket-Version: 13\r\n"
        f"Sec-WebSocket-Key: {key}\r\n" + (f"Origin: {origin}\r\n" if origin else "")
    ) + CRLF
    return head.encode()


class Browser:
    """The monitor's end of a stream, as a browser speaks it.

    Written out here rather than asking the app to frame for the test: what is
    under test is the wire, and a harness that framed with the code it is
    checking could not notice the two agreeing on something no browser does.
    """

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self._reader = reader
        self._writer = writer
        self.heard = bytearray()
        self.goodbye = b""

    @classmethod
    async def opened(
        cls, port: int, origin: str = PAGE, deaf: bool = False
    ) -> "Browser":
        """A page on the face's own origin, with its stream open.

        A deaf one cannot take much unread, the way `connect_deaf` makes one
        on 2560: what the mirror sees is the same client either way — one that
        stops taking bytes — reached in a fraction of the traffic.
        """
        sock = socket.socket()
        if deaf:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 2048)
        sock.setblocking(False)
        await asyncio.get_running_loop().sock_connect(sock, ("127.0.0.1", port))
        reader, writer = await asyncio.open_connection(sock=sock)
        writer.write(upgrade(origin))
        await writer.drain()
        head = await reader.readuntil(HEAD_END)
        assert b"101 Switching Protocols" in head, head
        assert accepted(KEY).encode() in head, head
        return cls(reader, writer)

    async def types(self, message: bytes) -> None:
        """One masked frame, as a page typing at the station sends it."""
        self._writer.write(masked(message))
        await self._writer.drain()

    async def goes(self) -> None:
        """The close a page sends when it is done with the stream, which is
        how a browser ends one it is not being disconnected from."""
        self._writer.write(masked(b"", CLOSE))
        await self._writer.drain()

    async def frame(self) -> tuple[int, bytes]:
        """The next frame the face sent, and what kind it is."""
        head = await self._reader.readexactly(2)
        assert not head[1] & 0x80, "the face masked what it sent"
        size = head[1] & 0x7F
        if size == 126:
            size = int.from_bytes(await self._reader.readexactly(2), "big")
        return head[0] & 0x0F, await self._reader.readexactly(size)

    async def run(self) -> None:
        """Keep listening until the stream ends, and remember what was said."""
        while True:
            try:
                opcode, payload = await self.frame()
            except (asyncio.IncompleteReadError, ConnectionError):
                return
            if opcode == CLOSE:
                self.goodbye = payload
                return
            self.heard += payload

    async def hears(self, count: int, timeout: float = TIMEOUT_S) -> None:
        deadline = time.monotonic() + timeout
        while len(self.heard) < count:
            if time.monotonic() > deadline:
                raise AssertionError(f"heard {len(self.heard)} bytes, not {count}")
            await asyncio.sleep(0.005)

    def close(self) -> None:
        self._writer.close()


def test_a_page_on_the_stream_is_one_more_client_of_the_mirror() -> None:
    """The whole of #14 through one port, with a pty for the command station.

    A page opens the stream on the same port the face answers its other
    requests on, and what it gets is a client of 2560: every byte the station
    says, in step with a client that dialled the port itself, and what it
    types reaching the device as a whole `<…>` message by the mirror's own
    framing. The port it dialled goes on behaving exactly as it did, with the
    page on the stream and without it.
    """

    async def scenario() -> None:
        log = Log()
        cable = Pty()
        mirror = station(cable.path, log)
        streamed = served(joins=Loopback(mirror))
        await mirror.start()
        await streamed.start()
        watching = None
        try:
            await log.wait_for("serial open")
            reader, writer = await connect(mirror)
            page = await Browser.opened(streamed.port)
            watching = asyncio.create_task(page.run())
            await log.wait_for_count("client connected", 2)

            os.write(cable.master, b"<iDCC-EX V-5.4.16 G-9db8d0e>")

            said = b"<iDCC-EX V-5.4.16 G-9db8d0e>"
            assert await reader.readexactly(len(said)) == said
            await page.hears(len(said))
            assert bytes(page.heard) == said

            # And what the page types reaches the device whole, across two
            # frames, which is how a browser may split anything it sends.
            await page.types(b"<t 3 ")
            await page.types(b"50 1>")
            assert await arriving(cable.master, len(b"<t 3 50 1>")) == b"<t 3 50 1>"

            # The client that dialled 2560 is unaffected, both ways.
            await send(writer, b"<s>")
            assert await arriving(cable.master, len(b"<s>")) == b"<s>"

            # And the face is still a face: one port carries the upgrade and
            # the requests that are not one (ADR-0004 d.3).
            assert await ask(streamed.port) == (HTTPStatus.OK, {"releases": CARRIED})

            page.close()
            writer.close()
        finally:
            if watching is not None:
                watching.cancel()
            await streamed.close()
            await mirror.close()
            cable.close()

    asyncio.run(asyncio.wait_for(scenario(), TIMEOUT_S))


def test_a_stream_asked_for_before_the_mirror_serves_is_refused_with_503() -> None:
    """The window an app has on the way up and on the way down: the face is
    answering and the mirror's port is not there. `Station.port` says so by
    raising, and the caller is told the station is away — an answer it can
    read — rather than having its connection closed on a traceback.

    `mirroring` only notices a station that has stopped within its own period,
    so this window is real on the way down and not only at startup.
    """
    log = Log()

    async def asked() -> tuple[int, object]:
        mirror = station(os.devnull, log)
        # Never started: `port` raises, which is what a stream asked for in
        # the window between the face serving and the mirror doing so meets.
        server = served(joins=Loopback(mirror))
        await server.start()
        try:
            return await ask(server.port, upgrade())
        finally:
            await server.close()

    status, body = asyncio.run(asyncio.wait_for(asked(), TIMEOUT_S))

    assert status == HTTPStatus.SERVICE_UNAVAILABLE
    assert isinstance(body, dict) and body["reason"]


def test_a_page_that_stops_reading_is_cut_off_on_the_mirror_s_own_rule() -> None:
    """A monitor that has stopped reading is a client of 2560 that has stopped
    reading: nothing is buffered for it here, so what lets go of it is the
    mirror's own bound on how far behind a client may fall, and the mirror's
    own line says so (`station.py`, ADR-0007)."""

    async def scenario() -> None:
        log = Log()
        cable = Pty()
        mirror = station(cable.path, log)
        streamed = served(joins=Loopback(mirror))
        await mirror.start()
        await streamed.start()
        try:
            page = await asyncio.wait_for(
                Browser.opened(streamed.port, deaf=True), TIMEOUT_S
            )
            await log.wait_for("serial open")
            await wedge(cable, until=lambda: bool(log.said("client disconnected")))

            assert "too far behind" in await log.wait_for("client disconnected")
            page.close()
        finally:
            await asyncio.wait_for(streamed.close(), TIMEOUT_S)
            await asyncio.wait_for(mirror.close(), SHUTDOWN_S)
            cable.close()

    asyncio.run(scenario())


def test_an_outage_disconnects_a_page_alongside_the_clients_on_2560(
    tmp_path: Path,
) -> None:
    """The grace is the outage's and the stream is in it. A client cannot tell
    an away device from a quiet one, and this stream has no way to tell it
    either: the connection closing is the whole signal, and a page gets it as
    a stream that closed and says why (control ADR-0066)."""

    async def scenario() -> None:
        log = Log()
        mirror = station(str(tmp_path / "dccex"), log)
        streamed = served(joins=Loopback(mirror))
        await mirror.start()
        await streamed.start()
        try:
            dialled, writer = await connect(mirror)
            page = await Browser.opened(streamed.port)
            watching = asyncio.create_task(page.run())

            assert await asyncio.wait_for(dialled.read(READ_SIZE), TIMEOUT_S) == b""
            await asyncio.wait_for(watching, TIMEOUT_S)

            assert page.goodbye[:2] == GOING_AWAY.to_bytes(2, "big")
            assert "disconnecting" in await log.wait_for("device still away")
            page.close()
            writer.close()
        finally:
            await streamed.close()
            await mirror.close()

    asyncio.run(asyncio.wait_for(scenario(), TIMEOUT_S))


def test_what_a_page_types_is_framed_by_the_mirror_s_rule_and_capped_by_it() -> None:
    """The cap on a message is the mirror's and reaches the page through it.

    A frame carries 64 KiB and a message the station answers to is a kilobyte,
    so the two are not the same bound and only one of them is about `<…>`: a
    page that types past `framing.MAX_MESSAGE` without its `>` has that
    message discarded, and the bytes after it dropped until the next `<`,
    exactly as a client on 2560 does. Nothing in the stream knows this rule.
    """

    async def scenario() -> None:
        log = Log()
        cable = Pty()
        mirror = station(cable.path, log)
        streamed = served(joins=Loopback(mirror))
        await mirror.start()
        await streamed.start()
        try:
            await log.wait_for("serial open")
            page = await Browser.opened(streamed.port)

            await page.types(b"<" + b"t" * (MAX_MESSAGE + 1))
            await page.types(b"><a 12 1>")

            assert await arriving(cable.master, len(b"<a 12 1>")) == b"<a 12 1>"
            page.close()
        finally:
            await streamed.close()
            await mirror.close()
            cable.close()

    asyncio.run(asyncio.wait_for(scenario(), TIMEOUT_S))


def test_two_pages_typing_at_once_never_interleave_a_command() -> None:
    """Two monitors open, both typing, and two whole messages at the device.

    `test_station.py` holds this for two clients that dialled 2560 themselves.
    This is the same claim for the two the page reaches the port by, because
    that is the one an operator meets: two people on the UI at the layout, each
    typing at the same command station. The bytes are handed over one at a
    time and alternately, which is the worst a network can do to them, and what
    reaches the cable is still one message and then the other.

    Nothing in the stream is what makes it so — the framing is the mirror's and
    has no second version here (ADR-0007 d.2). What the page adds is at the
    other end: the box holds what is typed until it is a whole message and
    writes it in one frame (`ui/src/stream.ts`, #6), so a browser never even
    offers the mirror half a command.

    **And no command station is attached.** The device is a pty, as everything
    else in this suite that drives one is, so sending is exercised on a machine
    with nothing plugged into it.
    """

    async def scenario() -> None:
        log = Log()
        cable = Pty()
        mirror = station(cable.path, log)
        streamed = served(joins=Loopback(mirror))
        await mirror.start()
        await streamed.start()
        watching: list[asyncio.Task[None]] = []
        try:
            await log.wait_for("serial open")
            one = await Browser.opened(streamed.port)
            two = await Browser.opened(streamed.port)
            watching = [asyncio.create_task(page.run()) for page in (one, two)]
            await log.wait_for_count("client connected", 2)

            first, second = b"<t 3 50 1>", b"<a 12 1>"
            for at in range(max(len(first), len(second))):
                if at < len(first):
                    await one.types(first[at : at + 1])
                if at < len(second):
                    await two.types(second[at : at + 1])

            got = await arriving(cable.master, len(first) + len(second))
            assert got in (first + second, second + first)

            # And what the station answers goes to both of them, because a
            # monitor is a client of the port and the port answers nobody in
            # particular: the reply to a typed command arrives in the stream
            # the same way every other byte does.
            answered = b"<X>"
            os.write(cable.master, answered)
            for page in (one, two):
                await page.hears(len(answered))
                assert bytes(page.heard) == answered

            one.close()
            two.close()
        finally:
            for direction in watching:
                direction.cancel()
            await streamed.close()
            await mirror.close()
            cable.close()

    asyncio.run(asyncio.wait_for(scenario(), TIMEOUT_S))


def test_the_app_going_down_lets_go_of_a_page_on_the_stream() -> None:
    """A stream is open for as long as somebody is watching the railroad, so
    the app ending is what ends it. Closing the face aborts the connection the
    way the mirror aborts a client's, both directions come back, and the
    client this monitor had on the mirror's port goes with them — a shutdown
    that waited on a page would hold the device it is trying to let go of
    (`station.py`, `__main__.mirroring`)."""

    async def scenario() -> None:
        log = Log()
        cable = Pty()
        mirror = station(cable.path, log)
        streamed = served(joins=Loopback(mirror))
        await mirror.start()
        await streamed.start()
        try:
            await log.wait_for("serial open")
            page = await Browser.opened(streamed.port)
            watching = asyncio.create_task(page.run())
            await log.wait_for("client connected")

            await asyncio.wait_for(streamed.close(), SHUTDOWN_S)

            await asyncio.wait_for(watching, TIMEOUT_S)
            # And the client it had on the mirror's port left with it, which
            # the mirror says in the line every client leaves by.
            await log.wait_for("client disconnected")
            page.close()
        finally:
            await streamed.close()
            await mirror.close()
            cable.close()

    asyncio.run(asyncio.wait_for(scenario(), TIMEOUT_S))


UNREAD_BYTES = 2048
"""What the kernels either side of a mirror-side connection are allowed to
hold in the test below.

Set small before the connection is made, the way `connect_deaf` sets it on a
client of 2560: what is under test is a connection with something on it that
is not moving, and a loopback socket left to size itself up would want
megabytes typed at it before there was anything left over to be outstanding.
"""

UNTAKEN_BYTES = 32 * 1024
"""What a page types at a mirror that is taking none of it.

More than those kernels hold, so the rest is left in this app's own buffer for
the connection — and well under the 64 KiB a writer is paused at, so the write
comes back and the page is still the thing that ends the stream rather than a
drain that never returns. Bulk and not `<…>` messages: nothing frames on the
far end here, and the mirror's framing is `test_station.py`'s.
"""

RELEASED_S = 2.0
"""How long the descriptors have to come back before a test says they did not:
long enough not to call a loaded machine a hang, and inside the timeout the
scenario runs under, so what goes red is this assertion and not the clock."""


class Unread:
    """The mirror's port with nobody taking what is sent to it.

    A stand-in and not a `Station`, because what is wanted of the far end is
    the one thing a working mirror will not do: take a client's bytes and then
    stop, and stay stopped. It accepts the client the face joins for a stream
    and reads nothing off it ever after, and the buffers either side are
    `UNREAD_BYTES` so that a page reaches that state in a frame rather than in
    megabytes.

    It is loopback and nothing further, as every other socket in this file is.
    """

    def __init__(self) -> None:
        self._listening = socket.socket()
        self._listening.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, UNREAD_BYTES)
        self._listening.bind(("127.0.0.1", 0))
        self._listening.listen(1)
        self._listening.setblocking(False)
        self._taken: list[socket.socket] = []

    async def __call__(self) -> Ends:
        loop = asyncio.get_running_loop()
        joining = asyncio.ensure_future(loop.sock_accept(self._listening))
        joining_to = socket.socket()
        joining_to.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, UNREAD_BYTES)
        joining_to.setblocking(False)
        await loop.sock_connect(joining_to, self._listening.getsockname())
        taken, _ = await joining
        self._taken.append(taken)
        return await asyncio.open_connection(sock=joining_to)

    def close(self) -> None:
        """Let go of what the test is holding, which it never read."""
        for taken in self._taken:
            taken.close()
        self._listening.close()


def test_a_stream_that_ends_with_bytes_the_mirror_never_took_is_aborted_too() -> None:
    """The fifth place a client of the mirror's port is let go of, and the
    rule is the four others' (`station.py`).

    The page here has typed more at the station than this connection has
    carried, so what is left is outstanding in the app's own buffer for a
    connection that is not moving, and then the page goes. Closing that
    connection politely is a wait for those bytes to reach a peer that is not
    taking them — which is the very buffer being given up — so the descriptor
    would never come back and neither would a shutdown that waited on it. It
    is aborted instead, as at the cut-off, at the end of a grace, in the
    handler every client leaves by, and when the app itself is going.

    What this holds is the stream's exit specifically (`Monitor.ridden`),
    which is where the connection is let go of today.
    """

    async def scenario() -> None:
        mirror = Unread()
        streamed = served(joins=mirror)
        await streamed.start()
        try:
            page = await Browser.opened(streamed.port)
            watching = asyncio.create_task(page.run())

            await page.types(b"t" * UNTAKEN_BYTES)
            held = open_fds()

            await page.goes()
            await asyncio.wait_for(watching, TIMEOUT_S)

            # The two the face was holding for this stream: its end of the
            # browser's socket, and its client on the mirror's port. The
            # bytes the page typed went with the second, which a polite close
            # would still be waiting to hand over — the mirror's end of it is
            # the test's here and has read none of them.
            assert await released(held - 2, RELEASED_S) == held - 2
            page.close()
        finally:
            await streamed.close()
            mirror.close()

    asyncio.run(asyncio.wait_for(scenario(), TIMEOUT_S))


RESET_S = 0.05
"""How long the loop is given to see a connection the browser reset.

The browser goes in the middle of the one `await` the face spends joining the
mirror, and what makes the write after it fail is the reset having been read
off the socket by then rather than the socket having been closed. A hand-back
to the loop and a moment on a loopback connection is that, with room to spare.
"""

WRITING_S = 0.1
"""The patience an upgrade that is never written runs out of. Short, because
the test waits it out; longer than a machine under load needs to get from
joining to writing, because what is under test is the write and not the clock.
"""

FOREVER_S = 60.0
"""A write that does not come back inside any patience here, and inside the
timeout the scenario runs under either way."""


class Joined:
    """The mirror's port with the client the face joined for a stream on it.

    A stand-in and not a `Station`, for the reason `Unread` is one: what a
    test asks of the far end here is whether that client is still there, and
    a mirror says so only in its own time and its own count of clients.

    Joining is also the one moment a test is inside the window these tests are
    about — the face joins the mirror, and writes the upgrade after it — so
    what a browser does in the middle of that window is done from here.
    """

    def __init__(self) -> None:
        self._listening = socket.socket()
        self._listening.bind(("127.0.0.1", 0))
        self._listening.listen(1)
        self._listening.setblocking(False)
        self._taken: socket.socket | None = None
        self.while_joining: Callable[[], Awaitable[None]] | None = None

    async def __call__(self) -> Ends:
        loop = asyncio.get_running_loop()
        joining = asyncio.ensure_future(loop.sock_accept(self._listening))
        joining_to = socket.socket()
        joining_to.setblocking(False)
        await loop.sock_connect(joining_to, self._listening.getsockname())
        taken, _ = await joining
        taken.setblocking(False)
        self._taken = taken
        ends = await asyncio.open_connection(sock=joining_to)
        if self.while_joining is not None:
            await self.while_joining()
        return ends

    async def let_go(self, timeout: float = RELEASED_S) -> None:
        """Wait for the face's end of that client to go.

        Reading the mirror's end is the whole question. A connection the face
        has let go of ends here — nothing was ever written on it, so its end
        arrives as a close as readily as a reset, and the descriptor behind it
        is back either way — and one left behind is a read that never comes
        back, which is what this waits `timeout` to say.
        """
        loop = asyncio.get_running_loop()
        deadline = time.monotonic() + timeout
        while self._taken is None and time.monotonic() < deadline:
            await asyncio.sleep(0.005)
        assert self._taken is not None, "the mirror's port was never joined"
        try:
            left = await asyncio.wait_for(loop.sock_recv(self._taken, 1), timeout)
        except ConnectionResetError:
            return
        except TimeoutError:
            raise AssertionError(
                "the client joined for the stream is still on the mirror's port"
            ) from None
        assert left == b"", f"the mirror's client is still talking: {left!r}"

    def close(self) -> None:
        """Let go of what the test is holding."""
        if self._taken is not None:
            self._taken.close()
        self._listening.close()


class Unwritten(Server):
    """A face whose upgrade is never written.

    The stand-in is the write and not a socket, because a write that does not
    come back is not something a browser can be made to do: an upgrade is a
    hundred-odd bytes, and a peer that has stopped reading holds them in its
    kernel without the face ever waiting on them. Everything either side of
    the write is the app's own — the client on the mirror's port, the patience
    the write is given, and the handler a timeout leaves through.
    """

    async def _handed(self, writer: asyncio.StreamWriter, answered: Answered) -> None:
        await asyncio.sleep(FOREVER_S)


async def dialled(port: int) -> socket.socket:
    """A browser with the face's port open and nothing asked of it yet.

    A socket of the test's own rather than a `Browser`, which reads the
    upgrade back and asserts it arrived: here there is no upgrade to read,
    and what the browser is for is to have asked and to be let go of.
    """
    browser = socket.socket()
    browser.setblocking(False)
    await asyncio.get_running_loop().sock_connect(browser, ("127.0.0.1", port))
    return browser


async def asks_for_the_stream(browser: socket.socket) -> None:
    """The upgrade sent, which is what sets the face joining the mirror."""
    await asyncio.get_running_loop().sock_sendall(browser, upgrade())


LINGER_OFF = struct.pack("ii", 1, 0)
"""`SO_LINGER` with no time on it: the close sends a reset rather than a
goodbye, which is a browser that went away rather than one that said so."""


def resetting(browser: socket.socket) -> Callable[[], Awaitable[None]]:
    """The browser going, the way one that has crashed or been closed goes:
    a reset rather than a goodbye, which is what makes the write after it
    fail rather than disappear."""

    async def gone() -> None:
        browser.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, LINGER_OFF)
        browser.close()
        await asyncio.sleep(RESET_S)

    return gone


@contextlib.contextmanager
def forgotten() -> Generator[list[str]]:
    """What asyncio said, while this ran, about connections nobody closed.

    A connection an app has let go of is closed by the app. One it has left
    behind is closed by the collector instead, which says so on the way past
    — so a collection forced at the end and nothing said is the difference
    between a connection given up and a connection forgotten, and it is what
    stops a leak from passing for a fix on a machine whose collector is
    prompt enough to close the socket before a test can look at it.

    There are two collections and the first one is not belt and braces. Every
    test before this one leaves cycles behind, and until something reaps them
    their transports are unclosed and have said nothing yet. The collection at
    the end would reap those too, and their warnings would land in this window
    and be read as this block's — an unclosed transport forgotten anywhere in
    the suite, reported against whichever test used this. So the first
    collection empties that backlog *before* the window opens, which leaves
    the second one nothing to reap but what ran inside it (#65).
    """
    said: list[str] = []
    # Outside `catch_warnings`, so what it reaps is not only reaped before the
    # window but says so outside it.
    gc.collect()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        yield said
        gc.collect()
        said += [
            str(warned.message)
            for warned in caught
            if "unclosed" in str(warned.message)
        ]


def test_an_upgrade_that_cannot_be_written_lets_go_of_the_client_it_joined() -> None:
    """The window between joining the mirror and handing the upgrade over.

    The stream is joined first and the upgrade written second, on purpose: a
    caller told its stream is open and then handed a closed socket has been
    told something untrue. But the write is the step that can fail, and the
    monitor's exit — the one thing that lets go of a client on the mirror's
    port — is past it. A browser that reset and a write that does not come
    back leave through the handler's own `except`, which aborts the browser's
    side and knows nothing of the mirror's.

    Two things are asserted and both are needed: the mirror's end of that
    client ending, which is the client not being left on the port, and
    nothing said about a connection nobody closed — because a connection left
    behind is closed by the collector soon enough to look like one that was
    let go of (#51).
    """

    async def scenario() -> None:
        mirror = Joined()
        streamed = served(joins=mirror)
        await streamed.start()
        browser = None
        try:
            browser = await dialled(streamed.port)
            # Set before anything is asked: the face joins the mirror as soon
            # as it has read the request, and this is what is waiting there.
            mirror.while_joining = resetting(browser)
            await asks_for_the_stream(browser)
            await mirror.let_go()
        finally:
            if browser is not None:
                browser.close()
            await streamed.close()
            mirror.close()

    with forgotten() as left:
        asyncio.run(asyncio.wait_for(scenario(), TIMEOUT_S))

    assert left == [], left


def test_an_upgrade_that_is_never_written_lets_go_of_the_client_it_joined() -> None:
    """The same window, run out of rather than reset.

    The write is given the caller's patience and no more, and a browser that
    is not taking what it asked for is let go of rather than waited on. The
    mirror's client goes with it, and the browser's side is aborted by the
    handler exactly as it is for every other way an exchange ends badly.
    """

    async def scenario() -> None:
        mirror = Joined()
        streamed = Unwritten(face(), 0, joins=mirror, patience_s=WRITING_S)
        await streamed.start()
        browser = None
        try:
            browser = await dialled(streamed.port)
            await asks_for_the_stream(browser)
            await mirror.let_go()
            # The browser is let go of too, and by the handler: what it reads
            # is its connection ending with no upgrade ever written on it.
            loop = asyncio.get_running_loop()
            assert await asyncio.wait_for(loop.sock_recv(browser, 1), RELEASED_S) == b""
        finally:
            if browser is not None:
                browser.close()
            await streamed.close()
            mirror.close()

    with forgotten() as left:
        asyncio.run(asyncio.wait_for(scenario(), TIMEOUT_S))

    assert left == [], left


# -- the log ------------------------------------------------------------------

LOGGED = (
    "2026-10-28T19:38:30.000+00:00 dccex: starting, built from d97a0bc\n"
    "2026-10-28T19:38:31.000+00:00 the station answers, so start runs\n"
)
"""Two lines of the translator's log, as it copies them (`dccex.log`)."""


def logged(path: Path, text: str = LOGGED) -> Face:
    """A face serving the log at `path`, the real reader on a real file."""
    if text:
        path.write_text(text, encoding="utf-8")
    return face(log=Logged(path))


def test_the_log_goes_back_whole_as_text(tmp_path: Path) -> None:
    answered = asyncio.run(logged(tmp_path / "log.txt").answer("GET", "/log", b""))

    assert answered.status == HTTPStatus.OK
    assert answered.served == LOGGED.encode()
    on_the_wire = response(answered)
    assert b"Content-Type: text/plain; charset=utf-8\r\n" in on_the_wire
    assert b"Content-Range" not in on_the_wire
    assert on_the_wire.endswith(LOGGED.encode())


def test_a_range_from_a_byte_answers_from_that_byte(tmp_path: Path) -> None:
    """A page polling once a second reads only the lines that are new."""
    first = len(LOGGED.splitlines(keepends=True)[0])
    answered = asyncio.run(
        logged(tmp_path / "log.txt").answer("GET", "/log", b"", span=f"bytes={first}-")
    )

    assert answered.status == HTTPStatus.PARTIAL_CONTENT
    assert answered.served == LOGGED.encode()[first:]
    size = len(LOGGED)
    assert answered.span == f"bytes {first}-{size - 1}/{size}"
    assert f"Content-Range: bytes {first}-{size - 1}/{size}\r\n".encode() in (
        response(answered)
    )


def test_a_range_at_the_end_is_nothing_new(tmp_path: Path) -> None:
    size = len(LOGGED)
    answered = asyncio.run(
        logged(tmp_path / "log.txt").answer("GET", "/log", b"", span=f"bytes={size}-")
    )

    assert answered.status == HTTPStatus.PARTIAL_CONTENT
    assert answered.served == b""


def test_a_range_past_the_end_answers_416(tmp_path: Path) -> None:
    """What a page reads as a trim, and fetches the whole file again."""
    size = len(LOGGED)
    answered = asyncio.run(
        logged(tmp_path / "log.txt").answer(
            "GET", "/log", b"", span=f"bytes={size + 1}-"
        )
    )

    assert answered.status == HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE
    assert answered.served is None
    assert f"Content-Range: bytes */{size}\r\n".encode() in response(answered)


@pytest.mark.parametrize(
    "span",
    [
        pytest.param("bytes=0-10", id="closed"),
        pytest.param("bytes=-10", id="suffix"),
        pytest.param("lines=3-", id="unit"),
    ],
)
def test_a_range_of_another_shape_answers_the_whole_log(
    tmp_path: Path, span: str
) -> None:
    answered = asyncio.run(
        logged(tmp_path / "log.txt").answer("GET", "/log", b"", span=span)
    )

    assert answered.status == HTTPStatus.OK
    assert answered.served == LOGGED.encode()


def test_a_log_that_is_not_there_is_an_empty_body(tmp_path: Path) -> None:
    answered = asyncio.run(logged(tmp_path / "log.txt", "").answer("GET", "/log", b""))

    assert answered.status == HTTPStatus.OK
    assert answered.served == b""


def test_a_mirror_with_no_log_says_so() -> None:
    answered = asyncio.run(face().answer("GET", "/log", b""))

    assert answered.status == HTTPStatus.SERVICE_UNAVAILABLE
    assert answered.body == {"reason": NO_LOG}
    assert answered.served is None


def test_the_log_is_read_with_get_and_nothing_else(tmp_path: Path) -> None:
    path = tmp_path / "log.txt"

    answered = asyncio.run(logged(path).answer("PUT", "/log", b""))

    assert answered.status == HTTPStatus.METHOD_NOT_ALLOWED
    assert path.read_text(encoding="utf-8") == LOGGED


def test_a_page_from_another_origin_reaches_no_log(tmp_path: Path) -> None:
    answered = asyncio.run(
        logged(tmp_path / "log.txt").answer(
            "GET", "/log", b"", origin=ELSEWHERE_ORIGIN, host=LABEL
        )
    )

    assert answered.status == HTTPStatus.FORBIDDEN
    assert answered.served is None


def test_the_range_a_request_names_is_read_off_its_head() -> None:
    asked = requested(b"GET /log HTTP/1.1\r\nRange: bytes=120-\r\n\r\n")

    assert asked is not None
    assert asked.span == "bytes=120-"
