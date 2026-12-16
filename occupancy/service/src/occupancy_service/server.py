"""Serve the live contract over HTTP under ``/live``, and ``flip``, ``camera-delay`` and ``setup``
beside it. LIVE.md owns what each route of the contract answers, and the README's Camera
calibration and Stored results sections what those three answer."""

import dataclasses
import hashlib
import io
import json
import logging
import math
import mimetypes
import os
import secrets
import socket
import subprocess
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from email import policy
from email.message import Message
from email.parser import BytesParser
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote

import numpy as np
import numpy.typing as npt
import r49
from PIL import Image

from occupancy_service.active_profile import LastMessage
from occupancy_service.archive_writer import MANIFEST as _MANIFEST
from occupancy_service.archive_writer import (
    ArchiveCreator,
    ArchiveWriter,
    Refused,
    can_name,
    etag_of,
    temp_beside,
)
from occupancy_service.camera_delay import CameraDelay, CameraDelays, camera_delay_in
from occupancy_service.capture import CaptureStatus, Frame
from occupancy_service.corpus import Corpus, FetchFailed, Unsent
from occupancy_service.delays import Delays
from occupancy_service.drift import (
    DriftReading,
    DriftUnmeasured,
    FailedFit,
    in_reference_pose,
    luma_of,
)
from occupancy_service.findings import FILES
from occupancy_service.flip import EveryFrame, FlipRefused, FlipTimer, area_in
from occupancy_service.l0 import L0, l0_json
from occupancy_service.l1 import DetectorState, L1Entry, L1Loop, L1Result, L1Stats
from occupancy_service.origin import is_own_page
from occupancy_service.railroad import PLACEHOLDER
from occupancy_service.row import Row, RowRefused, row_asked
from occupancy_service.sensor_bench import Bench, StoredBench, bench_json
from occupancy_service.setup import Processor, classifier_version

_log = logging.getLogger(__name__)

_BASE = "/live"
_LATEST = f"{_BASE}/latest"
_EVENTS = f"{_BASE}/events"
_ARCHIVE = f"{_BASE}/archive/"
_REFERENCE = f"{_BASE}/reference"
_CORPUS = f"{_BASE}/corpus/"
_CORPUS_STATISTICS = f"{_CORPUS}statistics"
_CORPUS_CHANGES = f"{_CORPUS}changes"
_CORPUS_MAIN = f"{_CORPUS}main"
_ALIGN = f"{_BASE}/align"
_FLIP = f"{_BASE}/flip"
_CAMERA_DELAY = f"{_BASE}/camera-delay"
_SETUP = f"{_BASE}/setup"
_ROW = f"{_BASE}/row"
_DELAYS_RESET = f"{_BASE}/delays/reset"
_DETECT_EVERY = f"{_BASE}/detect-every"
_DETECT_PAUSED = f"{_BASE}/detect-paused"
_CLASSIFY_PAUSED = f"{_BASE}/classify-paused"
_AFTER_POLL = 0.01  # Seconds between looks for one, as often as the loop looks for a new frame.
_EVENTS_BUFFER = 1 << 16  # Bytes the system holds for an ``events`` client that is not reading.
_EVENTS_WAKE = 0.1  # Seconds an ``events`` stream waits before it looks at stop() again.
_IDLE_TIMEOUT = 30.0  # Seconds an idle connection stays open, and any one write may take.
_BODY_CHUNK = 1 << 16  # Bytes of a request's body read at a time.
_NO_ARCHIVE = "archive/none"
_NO_CORPUS = "corpus/none"
_NO_FINDINGS = "findings/none"
_UNSENT = "corpus/unsent"
_FETCH_FAILED = "corpus/fetch"
_NOT_JPEG = "frame/jpeg"
_WRONG_SIZE = "frame/size"
_NOT_JSON = "body/json"
_NOT_MULTIPART = "body/multipart"
_NOT_SECONDS = "seconds/number"
_NOT_PAUSED = "paused/boolean"
_NO_DETECTOR = "detector/none"
_DRIFT = "drift"
_PAST_TOLERANCE = "alignment error past the drift tolerance"
_JPEG_QUALITY = 95


@dataclass(frozen=True)
class ServerSettings:
    """Where to listen, and how ``latest?after`` and an ``events`` stream behave. Port 0 takes a
    free port.

    ``latest?after`` waits up to ``after_wait`` seconds for a newer frame. On an ``events`` stream,
    a comment line goes out every ``comment_every`` seconds. A client that takes more than
    ``write_timeout`` seconds to take one event, or has more than ``max_backlog`` changes waiting
    for it, has fallen behind, and is dropped.
    """

    address: str = "127.0.0.1"
    port: int = 8000
    comment_every: float = 15
    write_timeout: float = 2
    max_backlog: int = 1000
    after_wait: float = 1


class LiveServer:
    """A thread per request, reading from ``loop`` and the archive it has open. The caller owns
    the loop."""

    def __init__(
        self,
        settings: ServerSettings,
        loop: L1Loop,
        last_messages: Callable[[], Mapping[str, Mapping[str, LastMessage]]] | None = None,
        railroad: Callable[[], str | None] | None = None,
        archive: str | None = None,
        camera: EveryFrame | None = None,
        processor: Processor | None = None,
        setup: Path | None = None,
        frames: Path | None = None,
        corpus: Corpus | None = None,
    ) -> None:
        """Binds the address, and raises the ``OSError`` when it cannot.

        ``last_messages`` is a ``Publisher``'s, and without it ``latest`` has no such field.
        ``railroad`` gives the loaded railroad's name, None when none is known, for the answer
        with no archive and for the path of one to create. Without it no railroad is known.
        ``archive`` is the archive's path, with ``{railroad}`` in it or not, where an archive may
        be created. Without it none is. The answer with no archive names the railroad only when
        the path has ``{railroad}`` in it. ``camera`` is the capture, for ``flip``. Without it
        there is no such path. ``processor`` is the machine's, and without it ``latest`` has no
        such field. ``setup`` is the folder of stored results: a camera delay and a bench
        result. Without it, or without ``processor``, there is no ``camera-delay`` and no
        ``setup``. ``frames`` is the folder a row's frame is saved in, and without it there is no
        ``row``. ``corpus`` is the box's copy of the corpus, and without it there is none.
        """
        self.settings = settings
        self.corpus = corpus
        self.loop = loop
        self.last_messages = last_messages
        self.railroad = railroad
        self.path_names_railroad = archive is not None and PLACEHOLDER in archive
        self.processor = processor
        self.writer = ArchiveWriter(lambda: loop.archive, loop.reload)
        self.creator = (
            None
            if archive is None
            else ArchiveCreator(archive, railroad or (lambda: None), loop.open)
        )
        self.flips = None if camera is None else FlipTimer(camera)
        self.frames = frames
        self.camera_delays, self.benches = (
            (None, None)
            if setup is None or processor is None
            else (CameraDelays(setup, processor), StoredBench(setup, processor))
        )
        self.stopping = threading.Event()
        # A frame's id starts again at 1 on a restart, and a reader's id from before one must not
        # read as a frame still to come.
        self.run_id = secrets.token_hex(4)
        self._http = ThreadingHTTPServer((settings.address, settings.port), partial(_Handler, self))
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        return self._http.server_address[1]

    def seen_frame(self, frame_id: str) -> int:
        """The ``Frame.id`` of a ``frame_id`` this run gave, and otherwise 0: any frame is newer
        than one from before a restart, or than an id that is no frame's."""
        run_id, _, number = frame_id.rpartition("-")
        if run_id != self.run_id:
            return 0
        try:
            return int(number)
        except ValueError:
            return 0

    def start(self) -> None:
        self._thread = threading.Thread(
            target=self._http.serve_forever, args=(0.05,), name="http", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self.stopping.set()
        if self._thread is not None:
            self._http.shutdown()
            self._thread.join()
            self._thread = None
        self._http.server_close()


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = _IDLE_TIMEOUT
    disable_nagle_algorithm = True

    def __init__(self, live: LiveServer, *args: Any) -> None:
        self.live = live  # Before super(), which handles the request.
        self._unread: int | None = 0  # Bytes left of a write's body. None when that is not known.
        super().__init__(*args)

    def handle_one_request(self) -> None:
        try:
            super().handle_one_request()
        except OSError:
            self.close_connection = True  # The client has gone.

    def do_GET(self) -> None:
        path, _, query = self.path.partition("?")
        try:
            if path == _LATEST:
                self._latest(parse_qs(query))
            elif path == _EVENTS:
                self._events()
            elif (
                path == _SETUP
                and self.live.camera_delays is not None
                and self.live.benches is not None
            ):
                self._setup(self.live.camera_delays, self.live.benches)
            elif path == _ARCHIVE:
                archive = self.live.loop.archive
                if archive is None:
                    self._no_archive()
                else:
                    self._archive_list(Path(archive))
            elif path.startswith(_ARCHIVE):
                archive = self.live.loop.archive
                folder = None if archive is None else Path(archive)
                name = unquote(path.removeprefix(_ARCHIVE))
                self._archive_file(folder, self.live.writer, name)
            elif path == _CORPUS:
                self._corpus()
            elif path == _CORPUS_STATISTICS:
                self._corpus_statistics()
            elif path.removeprefix(_CORPUS) in FILES:
                self._findings(path.removeprefix(_CORPUS))
            elif path == _CORPUS_CHANGES:
                self._corpus_changes()
            elif (found := self._corpus_archive(path)) is not None:
                folder, writer, name = found
                if name:
                    self._archive_file(folder, writer, name)
                else:
                    self._archive_list(folder)
            else:
                self.send_error(404)
        except OSError:
            self.close_connection = True  # The client has gone, or is not reading.

    def do_PUT(self) -> None:
        path = self.path.partition("?")[0]
        if path == _CAMERA_DELAY and self.live.camera_delays is not None:
            self._put_camera_delay(self.live.camera_delays)
        elif path == _DETECT_EVERY:
            self._put_detect_every()
        elif path == _DETECT_PAUSED:
            self._put_detect_paused()
        elif path == _CLASSIFY_PAUSED:
            self._put_classify_paused()
        else:
            self._write(self._put)

    def do_DELETE(self) -> None:
        self._write(self._delete)

    def do_POST(self) -> None:
        path = self.path.partition("?")[0]
        if path == _ALIGN:
            self._align()
        elif path == _FLIP and self.live.flips is not None:
            self._flip(self.live.flips)
        elif path == _ROW and self.live.frames is not None:
            self._row(self.live.frames)
        elif path == _DELAYS_RESET:
            self._reset_delays()
        elif path == _REFERENCE:
            self._new_reference()
        elif path == _CORPUS_MAIN:
            self._corpus_main("discard" in parse_qs(self.path.partition("?")[2], True))
        else:
            self._unread = _body_length(self.headers)
            self._refuse(404)

    def log_message(self, format: str, *args: Any) -> None:
        _log.debug(format, *args)

    def _latest(self, query: Mapping[str, list[str]]) -> None:
        result, stats, frame = self._read(query.get("after", [None])[0])
        fields = _fields(result, stats, frame, self.live.run_id)
        if frame is not None and result.unscored:
            del fields["timings"]
        elif self.live.camera_delays is not None and self.live.benches is not None:
            fields["timings"] |= _report(
                stats, self.live.camera_delays.on(stats), self.live.benches.on(stats)
            )
        if self.live.processor is not None:
            fields["processor"] = _processor(self.live.processor)
        if self.live.last_messages is not None:
            fields["last_messages"] = _last_messages(self.live.last_messages(), result)
        if query.get("times") == ["1"]:
            fields["times"] = {
                f"{self.live.run_id}-{frame_id}": ms
                for frame_id, ms in zip(stats.service_frames, stats.service_ms, strict=True)
            }
        parts = []
        if query.get("patches") == ["1"]:
            patches = {} if frame is None else result.patches
            fields["patches"] = {id: f"patch-{n}" for n, id in enumerate(patches)}
            parts = [
                _part(f"patch-{n}", f"patch-{n}.png", "image/png", _png(patch))
                for n, patch in enumerate(patches.values())
            ]
        if frame is not None:
            parts.insert(0, _part("frame", "frame.jpg", "image/jpeg", frame.jpeg))
        parts.insert(0, _part("json", None, "application/json", _json(fields)))
        boundary = secrets.token_hex(16)
        delimiter = f"--{boundary}\r\n".encode()
        body = b"".join(delimiter + part for part in parts) + f"--{boundary}--\r\n".encode()
        self._reply(body, f"multipart/form-data; boundary={boundary}", no_store=True)

    def _read(self, after: str | None) -> tuple[L1Result, L1Stats, Frame | None]:
        """The newest result and the frame to serve with it. With ``after``, the first with a newer
        frame within ``after_wait``, or else the newest at the end of that."""
        seen = 0 if after is None else self.live.seen_frame(after)
        deadline = time.monotonic() + self.live.settings.after_wait
        while True:
            result, stats = self.live.loop.read()
            # The contract has a frame part at camera.resolution, and no frame part with no frame.
            frame = None if result.wrong_frame_size else result.frame
            newer = frame is not None and frame.id > seen
            if after is None or newer or time.monotonic() >= deadline:
                return result, stats, frame
            self.live.stopping.wait(_AFTER_POLL)

    def _events(self) -> None:
        """Every sensor's state, then each change. Only this client's thread ever waits on it. An
        ``OSError`` from a write drops the client, which reconnects to the full state. So does a
        new manifest, as no event says that a sensor has gone."""
        settings = self.live.settings
        self.close_connection = True
        # A small buffer, so that a client that stops reading is found soon.
        self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, _EVENTS_BUFFER)
        self.connection.settimeout(settings.write_timeout)
        subscription = self.live.loop.subscribe()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            for id, entry in subscription.state.items():
                self.wfile.write(_event(id, entry))
            comment_at = time.monotonic() + settings.comment_every
            while not self.live.stopping.is_set():
                if subscription.outdated or subscription.backlog() > settings.max_backlog:
                    return
                wait = min(_EVENTS_WAKE, max(comment_at - time.monotonic(), 0))
                change = subscription.get(wait)
                if change is not None:
                    self.wfile.write(_event(change.sensor, change.entry))
                if time.monotonic() >= comment_at:
                    self.wfile.write(b": still here\n\n")
                    comment_at += settings.comment_every
        finally:
            subscription.close()

    def _ready_corpus(self) -> Corpus | None:
        """The box's copy of the corpus, or None after answering 404 when there is none."""
        corpus = self.live.corpus
        if corpus is None or not corpus.ready():
            self._reply(_json({"error": _NO_CORPUS}), "application/json", no_store=True, status=404)
            return None
        return corpus

    def _corpus(self) -> None:
        """The commit the box's copy of the corpus is at, and each archive of it."""
        corpus = self._ready_corpus()
        if corpus is None:
            return
        try:
            answer = {
                "commit": corpus.commit(),
                "archives": [dataclasses.asdict(archive) for archive in corpus.archives()],
            }
        except (r49.R49Error, OSError, subprocess.CalledProcessError):
            _log.exception("reading the copy of the corpus failed")
            self.send_error(500)
            return
        self._reply(_json(answer), "application/json", no_store=True)

    def _corpus_statistics(self) -> None:
        """Every archive of the box's copy of the corpus with its statistics."""
        corpus = self._ready_corpus()
        if corpus is None:
            return
        try:
            answer = {"archives": [dataclasses.asdict(archive) for archive in corpus.statistics()]}
        except (r49.R49Error, OSError):
            _log.exception("reading the copy of the corpus failed")
            self.send_error(500)
            return
        self._reply(_json(answer), "application/json", no_store=True)

    def _findings(self, name: str) -> None:
        """The findings file ``name`` of the newest model tag, with the tag in ``Model-Tag``."""
        corpus = self.live.corpus
        found = None if corpus is None or not corpus.ready() else corpus.findings.get(name)
        if found is None:
            self._reply(
                _json({"error": _NO_FINDINGS}), "application/json", no_store=True, status=404
            )
            return
        tag, body = found
        self._reply(body, "application/json", no_store=True, headers={"Model-Tag": tag})

    def _corpus_changes(self) -> None:
        """The files of the box's copy of the corpus that differ from the commit it is at."""
        corpus = self._ready_corpus()
        if corpus is None:
            return
        try:
            answer = dataclasses.asdict(corpus.changes())
        except (OSError, subprocess.CalledProcessError):
            _log.exception("reading the changes of the copy of the corpus failed")
            self.send_error(500)
            return
        self._reply(_json(answer), "application/json", no_store=True)

    def _corpus_main(self, discard: bool) -> None:
        """Bring the box's copy of the corpus to the remote's ``main``, and answer the commit."""
        self._unread = _body_length(self.headers)
        try:
            corpus = self.live.corpus
            if corpus is None or not corpus.ready():
                self._refuse(404, _NO_CORPUS)
                return
            if not _own_page(self.headers.get("Origin"), self.headers.get("Host")):
                self._refuse(403)
                return
            if self._unread is None:
                self._refuse(411)
                return
            for _ in self._body():
                pass
            try:
                commit = corpus.follow_main(discard)
            except Unsent as unsent:
                body = _json({"error": _UNSENT, "files": unsent.files})
                self._reply(body, "application/json", no_store=True, status=409)
                return
            except FetchFailed as failed:
                self._refuse(502, _FETCH_FAILED, reason=str(failed))
                return
            except (OSError, subprocess.CalledProcessError):
                _log.exception("bringing the copy of the corpus to main failed")
                self._refuse(500)
                return
            self._reply(_json({"commit": commit}), "application/json", no_store=True)
        except OSError:
            self.close_connection = True  # The client has gone, or is not reading.

    def _corpus_archive(self, path: str) -> tuple[Path, ArchiveWriter, str] | None:
        """For a path under an archive of the box's copy of the corpus, the archive's folder, its
        writer and the file's name in it, empty for the archive's own path. None for any other
        path."""
        corpus = self.live.corpus
        if corpus is None or not corpus.ready() or not path.startswith(_CORPUS):
            return None
        parts = unquote(path.removeprefix(_CORPUS)).split("/", 2)
        if len(parts) < 3:
            return None
        handle, slug, name = parts
        found = corpus.archive(f"{handle}/{slug}")
        return None if found is None else (*found, name)

    def _archive_list(self, folder: Path) -> None:
        """Every file of the archive in ``folder``, in order of path, with its size and the
        SHA-256 of its bytes. A file being written has a dot name until it is renamed, and is not
        listed."""
        try:
            files = []
            for name in r49.load(folder).entries():
                with (folder / name).open("rb") as file:
                    digest = hashlib.file_digest(file, "sha256").hexdigest()
                    files.append({"path": name, "size": file.tell(), "sha256": digest})
        except (r49.R49Error, OSError):
            _log.exception("listing the archive failed")
            self.send_error(500)
            return
        self._reply(_json({"files": files}), "application/json", no_store=True)

    def _archive_file(self, archive: Path | None, writer: ArchiveWriter, name: str) -> None:
        """The file ``name`` of the archive in ``archive``, the manifest with its ETag where
        ``writer`` can save. With no archive, the manifest's answer says so."""
        # This is a direct request: the server refuses every dot path, as a folder ignores them.
        if any(segment.startswith(".") for segment in name.split("/")):
            self.send_error(404)
            return
        if archive is None:
            if name == _MANIFEST:
                self._no_archive()
            else:
                self.send_error(404)
            return
        try:
            body = r49.load(archive).image(name)
        except (r49.R49Error, OSError):
            _log.exception("reading %r from the archive failed", name)
            self.send_error(500)
            return
        if body is None:
            self.send_error(404)
        elif name == _MANIFEST:
            etag = etag_of(body) if writer.offered() else None
            self._reply(body, "application/json", no_store=True, etag=etag)
        else:
            content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
            self._reply(body, content_type)

    def _no_archive(self) -> None:
        answer: dict[str, str | None] = {"error": _NO_ARCHIVE}
        if self.live.path_names_railroad:
            answer["railroad"] = None if self.live.railroad is None else self.live.railroad()
        self._reply(_json(answer), "application/json", no_store=True, status=404)

    def _write(self, route: Callable[[ArchiveWriter, str, str], None]) -> None:
        """Make the checks of every write, in the order LIVE.md lists them, and then ``route``,
        which takes the archive's writer, the file's name and the ``If-Match`` value. On the box's
        archive, a ``PUT`` with ``If-None-Match: *`` creates the archive instead."""
        self._unread = _body_length(self.headers)
        path = self.path.partition("?")[0]
        creator = None
        try:
            try:
                if path.startswith(_ARCHIVE):
                    writer = self.live.writer
                    name = unquote(path.removeprefix(_ARCHIVE))
                    if self.live.loop.archive is None:
                        creator = self.live.creator
                elif (found := self._corpus_archive(path)) is not None:
                    _, writer, name = found
                else:
                    raise Refused(404)
                if not (writer.offered() or (creator is not None and creator.offered())):
                    self._refuse(405, allow="GET")
                    return
                if not _own_page(self.headers.get("Origin"), self.headers.get("Host")):
                    raise Refused(403)
                if self.command == "PUT" and self.headers.get("If-None-Match") == "*":
                    if creator is None:
                        raise Refused(412)
                    self._create(creator, name)
                    return
                if_match = self.headers.get("If-Match")
                if if_match is None:
                    raise Refused(428)
                writer.check_copy(if_match)
                if not can_name(name):
                    raise Refused(404)
                route(writer, name, if_match)
            except Refused as refused:
                self._refuse(refused.status, refused.rule)
            except (r49.R49Error, OSError):
                _log.exception("%s %r failed", self.command, path)
                self._refuse(500)
        except OSError:
            self.close_connection = True  # The client has gone, or is not reading.

    def _new_reference(self) -> None:
        """Make the checks of a new reference image, in the order LIVE.md lists them, and then put
        it in place with its manifest."""
        self._unread = _body_length(self.headers)
        writer = self.live.writer
        try:
            try:
                if not writer.offered():
                    self._refuse(405, allow="GET")
                    return
                if not _own_page(self.headers.get("Origin"), self.headers.get("Host")):
                    raise Refused(403)
                if_match = self.headers.get("If-Match")
                if if_match is None:
                    raise Refused(428)
                writer.check_copy(if_match)
                self._need_length()
                parts = _form_parts(self.headers.get("Content-Type", ""), b"".join(self._body()))
                if set(parts) != {"manifest", "image"}:
                    raise Refused(422, _NOT_MULTIPART)
                self._no_content(
                    writer.replace_reference(if_match, parts["manifest"], parts["image"])
                )
            except Refused as refused:
                self._refuse(refused.status, refused.rule)
            except (r49.R49Error, OSError):
                _log.exception("replacing the reference image failed")
                self._refuse(500)
        except OSError:
            self.close_connection = True  # The client has gone, or is not reading.

    def _create(self, creator: ArchiveCreator, name: str) -> None:
        """Save the reference image or the manifest of an archive that does not exist yet."""
        creator.check_absent()
        if not can_name(name):
            raise Refused(404)
        self._need_length()
        if name == _MANIFEST:
            self._no_content(creator.put_manifest(b"".join(self._body())))
        else:
            creator.put_reference(name, self._body())
            self._no_content()

    def _align(self) -> None:
        """Make the checks of an align, in the order LIVE.md lists them, and answer the frame in
        the body in the reference image's pose. It changes nothing on the service."""
        self._unread = _body_length(self.headers)
        try:
            try:
                self._need_length()
                body = b"".join(self._body())
                frame = _frame_of(body, self.live.loop.resolution)
                try:
                    reading = self.live.loop.fit(luma_of(frame))
                except Exception:  # A failed fit is reported, whatever an image or archive raises.
                    _log.exception("fitting an alignment for %s failed", _ALIGN)
                    self._refuse(500)
                    return
                if reading is None:
                    self._reply(body, "image/jpeg", no_store=True)
                elif isinstance(reading.fit, FailedFit):
                    self._refuse(422, _DRIFT, reason=reading.fit.reason)
                elif reading.past:
                    self._refuse(422, _DRIFT, reason=_PAST_TOLERANCE)
                else:
                    image = in_reference_pose(frame, reading.fit)
                    self._reply(_jpeg(image), "image/jpeg", no_store=True)
            except Refused as refused:
                self._refuse(refused.status, refused.rule)
        except OSError:
            self.close_connection = True  # The client has gone, or is not reading.

    def _flip(self, flips: FlipTimer) -> None:
        """Answer with the camera's delay for a flip at the moment the request arrived. The
        README's Camera calibration section owns what it answers."""
        flipped_at = datetime.now(UTC)
        self._unread = _body_length(self.headers)
        try:
            if not _own_page(self.headers.get("Origin"), self.headers.get("Host")):
                self._refuse(403)
                return
            if self._unread is None:
                self._refuse(411)
                return
            try:
                area = area_in(b"".join(self._body()))
                body = _json({"delay_ms": flips.delay_ms(flipped_at, area)})
            except FlipRefused as refused:
                self._refuse(refused.status, refused.rule, reason=refused.reason)
                return
            self._reply(body, "application/json", no_store=True)
        except OSError:
            self.close_connection = True  # The client has gone, or is not reading.

    def _row(self, frames: Path) -> None:
        """Make the checks of a row, in the order LIVE.md lists them, then score it, save its
        frame in ``frames`` and answer with both. It changes nothing the loop serves."""
        self._unread = _body_length(self.headers)
        try:
            try:
                if not _own_page(self.headers.get("Origin"), self.headers.get("Host")):
                    raise Refused(403)
                self._need_length()
                asked = row_asked(b"".join(self._body()))
                try:
                    row = self.live.loop.row(
                        asked.sensor, asked.away_from, asked.step_mm, asked.length_mm
                    )
                except RowRefused:
                    raise
                except Exception:  # A failed scoring is reported, whatever the scorer raises.
                    _log.exception("scoring a row for %s failed", _ROW)
                    self._refuse(500)
                    return
                try:
                    name = _save_frame(frames, row.frame)
                except OSError:
                    _log.exception("saving a row's frame failed")
                    self._refuse(500)
                    return
                self._reply(_json(_row_json(row, name)), "application/json", no_store=True)
            except Refused as refused:
                self._refuse(refused.status, refused.rule)
            except RowRefused as refused:
                self._refuse(refused.status, refused.rule, reason=refused.reason)
        except OSError:
            self.close_connection = True  # The client has gone, or is not reading.

    def _reset_delays(self) -> None:
        """Start a new period of service delays."""
        self._unread = _body_length(self.headers)
        try:
            if not _own_page(self.headers.get("Origin"), self.headers.get("Host")):
                self._refuse(403)
                return
            self.live.loop.reset_delays()
            self._no_content()
        except OSError:
            self.close_connection = True  # The client has gone, or is not reading.

    def _put_detect_every(self) -> None:
        """Make the detector wait the seconds in the body after each run, from now on."""
        self._unread = _body_length(self.headers)
        try:
            try:
                if not _own_page(self.headers.get("Origin"), self.headers.get("Host")):
                    raise Refused(403)
                self._need_length()
                if not self.live.loop.detect_every(_seconds_in(b"".join(self._body()))):
                    raise Refused(409, _NO_DETECTOR)
                self._no_content()
            except Refused as refused:
                self._refuse(refused.status, refused.rule)
        except OSError:
            self.close_connection = True  # The client has gone, or is not reading.

    def _put_detect_paused(self) -> None:
        """Pause the detector, or set it running again, as the body says."""
        self._unread = _body_length(self.headers)
        try:
            try:
                if not _own_page(self.headers.get("Origin"), self.headers.get("Host")):
                    raise Refused(403)
                self._need_length()
                if not self.live.loop.set_detector_paused(_paused_in(b"".join(self._body()))):
                    raise Refused(409, _NO_DETECTOR)
                self._no_content()
            except Refused as refused:
                self._refuse(refused.status, refused.rule)
        except OSError:
            self.close_connection = True  # The client has gone, or is not reading.

    def _put_classify_paused(self) -> None:
        """Pause the classifier, or set it running again, as the body says."""
        self._unread = _body_length(self.headers)
        try:
            try:
                if not _own_page(self.headers.get("Origin"), self.headers.get("Host")):
                    raise Refused(403)
                self._need_length()
                self.live.loop.set_classifier_paused(_paused_in(b"".join(self._body())))
                self._no_content()
            except Refused as refused:
                self._refuse(refused.status, refused.rule)
        except OSError:
            self.close_connection = True  # The client has gone, or is not reading.

    def _put_camera_delay(self, delays: CameraDelays) -> None:
        """Store the camera delay in the body with the running setup. The README's Camera
        calibration section owns what it takes."""
        self._unread = _body_length(self.headers)
        try:
            try:
                if not _own_page(self.headers.get("Origin"), self.headers.get("Host")):
                    raise Refused(403)
                self._need_length()
                delay = camera_delay_in(b"".join(self._body()))
                delays.put(delay, self.live.loop.stats())
                self._no_content()
            except Refused as refused:
                self._refuse(refused.status, refused.rule)
            except OSError:
                _log.exception("storing the camera delay failed")
                self._refuse(500)
        except OSError:
            self.close_connection = True  # The client has gone, or is not reading.

    def _setup(self, delays: CameraDelays, benches: StoredBench) -> None:
        """Answer with the stored results of the running setup."""
        answer = {}
        stats = self.live.loop.stats()
        delay, bench = delays.on(stats), benches.on(stats)
        if delay is not None:
            answer["camera_delay"] = _camera_delay(delay)
        if bench is not None:
            answer["bench"] = bench_json(bench)
        self._reply(_json(answer), "application/json", no_store=True)

    def _put(self, writer: ArchiveWriter, name: str, if_match: str) -> None:
        self._need_length()
        if name == _MANIFEST:
            etag = writer.put_manifest(if_match, b"".join(self._body()))
        else:
            writer.put_file(if_match, name, self._body())
            etag = None
        self._no_content(etag)

    def _delete(self, writer: ArchiveWriter, name: str, if_match: str) -> None:
        if self._unread is None:
            raise Refused(411)  # A body of no known length; with no body, none is needed.
        writer.delete(if_match, name)
        self._no_content()

    def _need_length(self) -> None:
        """Refuse a body without a ``Content-Length``."""
        if self._unread is None or "Content-Length" not in self.headers:
            raise Refused(411)

    def _body(self) -> Iterator[bytes]:
        """What is left of the body. A client that sends less than it said raises an ``OSError``."""
        while self._unread:
            chunk = self.rfile.read(min(self._unread, _BODY_CHUNK))
            if not chunk:
                raise ConnectionError("the body ended before its Content-Length")
            self._unread -= len(chunk)
            yield chunk

    def _end_of_body(self) -> None:
        """Take the rest of the body before answering. A client still sending when the connection
        closes may get a reset in place of the answer. With a body of no known length, the
        connection cannot be used again."""
        for _ in self._body():
            pass
        if self._unread is None:
            self.send_header("Connection", "close")

    def _refuse(
        self,
        status: int,
        rule: str | None = None,
        allow: str | None = None,
        reason: str | None = None,
    ) -> None:
        """Refuse with ``rule`` in a JSON ``error`` field, and ``reason`` beside it."""
        refusal = {} if rule is None else {"error": rule}
        if reason is not None:
            refusal["reason"] = reason
        body = _json(refusal) if refusal else b""
        self.send_response(status)
        if allow is not None:
            self.send_header("Allow", allow)
        if rule is not None:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self._end_of_body()
        self.end_headers()
        self.wfile.write(body)

    def _no_content(self, etag: str | None = None) -> None:
        self.send_response(204)
        if etag is not None:
            self.send_header("ETag", etag)
        self._end_of_body()
        self.end_headers()

    def _reply(
        self,
        body: bytes,
        content_type: str,
        no_store: bool = False,
        etag: str | None = None,
        status: int = 200,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if no_store:
            self.send_header("Cache-Control", "no-store")
        if etag is not None:
            self.send_header("ETag", etag)
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)


def _own_page(origin: str | None, host: str | None) -> bool:
    """``is_own_page``, with an ``Origin`` too malformed to read counting as a foreign one."""
    try:
        return is_own_page(origin, host)
    except ValueError:
        return False


def _body_length(headers: Message) -> int | None:
    """The length of a request's body, 0 with no sign of one, and None when it cannot be told."""
    length = headers.get("Content-Length", "0")
    if "Transfer-Encoding" in headers or not (length.isascii() and length.isdigit()):
        return None
    return int(length)


def _form_parts(content_type: str, body: bytes) -> dict[str, bytes]:
    """The parts of a ``multipart/form-data`` body, by name. Empty for any other body."""
    if not content_type.startswith("multipart/form-data"):
        return {}
    head = f"Content-Type: {content_type}\r\n\r\n".encode()
    message = BytesParser(policy=policy.HTTP).parsebytes(head + body)
    if not message.is_multipart():
        return {}
    parts = {}
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        payload = part.get_payload(decode=True)
        if isinstance(name, str) and isinstance(payload, bytes):
            parts[name] = payload
    return parts


def _fields(result: L1Result, stats: L1Stats, frame: Frame | None, run_id: str) -> dict[str, Any]:
    """The JSON part, with what the service offers, without ``patches``. A frame's id is
    ``<run_id>-<Frame.id>``."""
    fields: dict[str, Any] = {
        "version": 1,
        "frame_id": None if frame is None else f"{run_id}-{frame.id}",
        "captured_at": None if frame is None else frame.arrived_at.isoformat(),
        "l1": {id: _entry(entry) for id, entry in result.l1.items()},
        "scores": {} if frame is None else {id: float(p) for id, p in result.scores.items()},
        "changes": {id: stats.changes.get(id, 0) for id in result.l1},
        "timings": _timings(stats),
        "camera": _camera(stats.camera),
    }
    if result.threshold is not None:
        fields["threshold"] = float(result.threshold)
    if result.drift is not None:
        fields["drift"] = _drift(result.drift)
    if result.l0 is not None:
        fields["l0"] = _l0(result.l0, run_id)
    if stats.detector is not None:
        fields["detector"] = _detector(stats.detector)
    if stats.delays is not None:
        fields["delays"] = _delays(stats.delays)
    if stats.classifier is not None:
        fields["classifier"] = {
            "engine": stats.classifier.engine,
            "device": stats.classifier.device,
            "version": classifier_version(),
            "paused": stats.classifier_paused,
        }
        if stats.classifier_dpt is not None:
            fields["classifier"]["dpt"] = stats.classifier_dpt
    return fields


def _l0(l0: L0, run_id: str) -> dict[str, Any]:
    return {"frame_id": f"{run_id}-{l0.frame.id}", **l0_json(l0)}


def _detector(detector: DetectorState) -> dict[str, Any]:
    if detector.state == "failed":
        return {"state": "failed", "reason": detector.reason}
    named = {"state": "ok", "engine": detector.engine, "device": detector.device}
    if detector.model is not None:
        named["model"] = detector.model
    if detector.dpt is not None:
        named["dpt"] = detector.dpt
    if detector.every_s is not None:
        named["every_s"] = detector.every_s
        named["paused"] = detector.paused
    return named


def _delays(delays: Delays) -> dict[str, Any]:
    return {
        "since": delays.since.isoformat(),
        "count": delays.count,
        "max_ms": delays.max_ms,
        "median_ms": delays.median_ms,
        "mean_ms": delays.mean_ms,
        "slowest": [
            {
                "at": slow.at.isoformat(),
                "service_delay_ms": slow.service_delay_ms,
                "capture_ms": slow.capture_ms,
                "decode_ms": slow.decode_ms,
                "cut_ms": slow.cut_ms,
                "classify_ms": slow.classify_ms,
                "sensors": slow.sensors,
                "detector": slow.detector,
                "drift": slow.drift,
            }
            for slow in delays.slowest
        ],
        "by_load": {
            load: {"count": row.count, "max_ms": row.max_ms, "median_ms": row.median_ms}
            for load, row in delays.by_load.items()
        },
    }


def _last_messages(
    sent: Mapping[str, Mapping[str, LastMessage]], result: L1Result
) -> dict[str, Any]:
    """What went out for each sensor in ``result``, which may be fewer than the publisher has."""
    return {
        id: {
            profile: {"message": last.message, "time": last.time.isoformat()}
            for profile, last in by_profile.items()
        }
        for id, by_profile in sent.items()
        if id in result.l1
    }


def _entry(entry: L1Entry) -> dict[str, Any]:
    """An L1 entry as LIVE.md has it: only ``occupied`` has a number, only ``unknown`` a reason."""
    if entry.state == "occupied":
        return {"state": "occupied", "confidence": float(entry.confidence or 0)}
    if entry.state == "unknown":
        return {"state": "unknown", "reason": entry.reason}
    return {"state": "clear"}


def _drift(drift: DriftReading | DriftUnmeasured) -> dict[str, Any]:
    if isinstance(drift, DriftUnmeasured):
        return {"unmeasured": drift.reason}
    if isinstance(drift.fit, FailedFit):
        return {"failed": drift.fit.reason, "tolerance_px": drift.tolerance_px, "past": True}
    return {
        "px": drift.fit.px,
        "alignment": list(drift.fit.homography),
        "error_px": drift.fit.error_px,
        "tolerance_px": drift.tolerance_px,
        "past": drift.past,
    }


def _timings(stats: L1Stats) -> dict[str, float]:
    """The rate, the detector's times where it has them, and the window's stage times, sensors
    scored and service delay and spread where it has them."""
    timings = {"rate_fps": stats.rate_fps}
    if stats.l0 is not None:
        l0 = {
            "detect_ms": stats.l0.detect_ms,
            "l0_rate_fps": stats.l0.rate_fps,
            "l0_age_ms": stats.l0.age_ms,
        }
        timings |= {name: value for name, value in l0.items() if value is not None}
    stages = {
        "capture_ms": stats.capture_ms,
        "decode_ms": stats.decode_ms,
        "cut_ms": stats.cut_ms,
        "classify_ms": stats.classify_ms,
    }
    timings |= {name: ms for name, ms in stages.items() if ms is not None}
    if stats.sensors is not None:
        low, high = np.percentile(stats.service_ms, [5, 95])
        timings |= {
            "sensors": stats.sensors,
            "service_delay_ms": float(np.mean(stats.service_ms)),
            "service_spread_ms": float(high - low),
        }
    return timings


def _report(stats: L1Stats, delay: CameraDelay | None, bench: Bench | None) -> dict[str, float]:
    """The report delay and its spread, where ``delay`` is the stored camera delay and the window
    has a scored frame. Each service delay in the window is added to each of the camera's samples,
    and the spread is over those sums. With ``bench`` too, the delay the bench's line predicts
    for the sensors scored."""
    if delay is None or stats.sensors is None:
        return {}
    camera_ms = float(np.mean(delay.samples_ms))
    low, high = np.percentile(np.add.outer(stats.service_ms, delay.samples_ms), [5, 95])
    report = {
        "report_delay_ms": camera_ms + float(np.mean(stats.service_ms)),
        "spread_ms": float(high - low),
    }
    if bench is not None:
        line = bench.fit
        report["predicted_delay_ms"] = (
            camera_ms + line.fixed_ms + line.per_sensor_ms * stats.sensors
        )
    return report


def _camera(status: CaptureStatus) -> dict[str, Any]:
    camera: dict[str, Any] = {"state": status.state, "rate_fps": status.rate_fps}
    if status.frame_age_ms is not None:
        camera["frame_age_ms"] = status.frame_age_ms
    if status.model is not None:
        camera["model"] = status.model
    if status.usb_id is not None:
        camera["usb_id"] = status.usb_id
    if status.mode_asked is not None:
        camera["mode_asked"] = dataclasses.asdict(status.mode_asked)
    if status.frame_size is not None:
        width, height = status.frame_size
        camera["mode_got"] = {"width": width, "height": height}
    return camera


def _save_frame(folder: Path, frame: Frame) -> str:
    """Write ``frame``'s JPEG bytes to ``folder``, which this makes if need be, under the name of
    when it arrived, in UTC, and give that name. The bytes go to a dot-named temp file in the
    folder, are flushed to disk, then renamed. Raises the ``OSError`` when they cannot."""
    name = frame.arrived_at.astimezone(UTC).strftime("%Y%m%dT%H%M%S.%fZ") + ".jpg"
    with temp_beside(folder / name, [frame.jpeg]) as temp:
        os.replace(temp, folder / name)
    return name


def _row_json(row: Row, frame: str) -> dict[str, Any]:
    return {
        "points": [
            {"mm": point.mm, "score": float(point.score), "occupied": point.occupied}
            for point in row.points
        ],
        "frame": frame,
    }


def _camera_delay(delay: CameraDelay) -> dict[str, Any]:
    low, high = np.percentile(delay.samples_ms, [5, 95])
    return {
        "count": len(delay.samples_ms),
        "mean_ms": float(np.mean(delay.samples_ms)),
        "p5_ms": float(low),
        "p95_ms": float(high),
        "longest_ms": max(delay.samples_ms),
        "screen": delay.screen,
    }


def _processor(processor: Processor) -> dict[str, str]:
    """The model names, with no ``gpu`` where there is none."""
    named = {"cpu": processor.cpu}
    if processor.gpu is not None:
        named["gpu"] = processor.gpu
    return named


def _event(sensor: str, entry: L1Entry) -> bytes:
    return b"data: " + _json({"sensor": sensor, **_entry(entry)}) + b"\n\n"


def _json(value: Any) -> bytes:
    return json.dumps(value, allow_nan=False).encode()


def _seconds_in(body: bytes) -> float:
    """The seconds in ``body``, the JSON object ``{"seconds": <number above 0>}``. Refused with
    422 and the rule it breaks."""
    try:
        sent = json.loads(body, parse_int=float)
    except (ValueError, RecursionError):
        raise Refused(422, _NOT_JSON) from None
    if not isinstance(sent, dict):
        raise Refused(422, _NOT_JSON)
    seconds = sent.get("seconds")
    if not (isinstance(seconds, float) and math.isfinite(seconds) and seconds > 0):
        raise Refused(422, _NOT_SECONDS)
    return seconds


def _paused_in(body: bytes) -> bool:
    """The boolean in ``body``, the JSON object ``{"paused": <boolean>}``. Refused with 422 and
    the rule it breaks."""
    try:
        sent = json.loads(body)
    except (ValueError, RecursionError):
        raise Refused(422, _NOT_JSON) from None
    if not isinstance(sent, dict):
        raise Refused(422, _NOT_JSON)
    paused = sent.get("paused")
    if not isinstance(paused, bool):
        raise Refused(422, _NOT_PAUSED)
    return paused


def _frame_of(body: bytes, resolution: tuple[int, int] | None) -> Image.Image:
    """The JPEG in ``body`` in RGB. Refused when it does not decode as a JPEG, or is not at
    ``resolution`` when there is one."""
    try:
        with Image.open(io.BytesIO(body)) as opened:
            if opened.format != "JPEG":
                raise Refused(422, _NOT_JPEG)
            if resolution is not None and opened.size != resolution:
                raise Refused(422, _WRONG_SIZE)
            return opened.convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        raise Refused(422, _NOT_JPEG) from error


def _jpeg(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, "JPEG", quality=_JPEG_QUALITY)
    return out.getvalue()


def _png(patch: npt.NDArray[np.uint8]) -> bytes:
    out = io.BytesIO()
    Image.fromarray(patch).save(out, "PNG")
    return out.getvalue()


def _part(name: str, filename: str | None, content_type: str, body: bytes) -> bytes:
    """One part of a multipart body, with no delimiter. A part with no ``filename`` reads as a
    string in ``response.formData()``. ``name`` holds no character that needs quoting."""
    disposition = f'form-data; name="{name}"'
    if filename is not None:
        disposition += f'; filename="{filename}"'
    head = f"Content-Disposition: {disposition}\r\nContent-Type: {content_type}\r\n\r\n"
    return head.encode() + body + b"\r\n"
