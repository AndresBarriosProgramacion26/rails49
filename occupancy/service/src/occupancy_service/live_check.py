"""Check a running implementation against LIVE.md. Format and consistency only."""

import argparse
import hashlib
import io
import json
import math
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime
from email.message import Message
from email.parser import BytesHeaderParser
from http.client import HTTPException
from typing import Any
from urllib.parse import quote

import r49
from PIL import Image, UnidentifiedImageError

_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})")
_PATCH_PART = re.compile(r"patch-\d+")
_SLOWEST = 10  # The most results `delays` lists in `slowest`.
_FOREIGN_ORIGIN = "http://live-check.invalid"
_ABSENT_FILE = "live-check-absent.jpg"
_NOT_A_MANIFEST = b"live-check: not a manifest"


@dataclass(frozen=True)
class Failure:
    """One broken rule. ``rule`` is the id LIVE.md lists; ``message`` is for people."""

    rule: str
    message: str


@dataclass(frozen=True)
class _NoArchive:
    """What ``_read_manifest`` gives for a service with no archive. ``names_railroad`` is whether
    the answer has a ``railroad``, as one whose archive's path holds ``{railroad}`` does."""

    railroad: str | None
    names_railroad: bool


@dataclass(frozen=True)
class _Part:
    name: str | None
    filename: str | None
    body: bytes


class _Broken(Exception):
    """A failure that leaves the rest of an answer impossible to check."""

    def __init__(self, rule: str, message: str) -> None:
        self.failure = Failure(rule, message)


def check(
    base_url: str, timeout: float = 10, save: bool = False, events_for: float | None = None
) -> list[Failure]:
    """Every rule the implementation at ``base_url`` breaks. Empty when it conforms.

    ``timeout`` is the longest wait for each answer and each read. ``events`` is read until every
    sensor has its state, or until the first line that comes ``events_for`` seconds after the
    reading began, ``timeout`` when None.

    Only with ``save`` does this write: ``manifest.json``, with the bytes it holds, and with a
    body that is no manifest.
    """
    base = base_url.rstrip("/")
    manifest, failures = _read_manifest(f"{base}/archive/manifest.json", timeout)
    if manifest is None:
        return failures
    if isinstance(manifest, _NoArchive):
        sensors: set[str] = set()
        size = None  # With no archive, a frame is at the camera's own size.
    else:
        found, broken = _read_sensors(f"{base}/archive/sensors.json", timeout)
        if found is None:
            return [*failures, *broken]
        failures.extend(broken)
        sensors = {sensor.id for sensor in found}
        resolution = manifest.camera.resolution
        size = (resolution.width, resolution.height)

    def check_latest(query: str) -> dict[str, Any]:
        """Add what is wrong with this answer to ``failures``, and return its JSON fields."""
        try:
            fields, parts = fetch_latest(f"{base}/latest{query}", timeout)
        except _Broken as broken:
            failures.append(broken.failure)
            return {}
        failures.extend(_latest_failures(fields, parts, sensors, size))
        return fields

    frame_id = check_latest("").get("frame_id")
    with_patches = check_latest("?patches=1&times=1")
    if isinstance(frame_id, str):
        after = check_latest(f"?after={quote(frame_id, safe='')}&patches=1&times=1")
        if "patches" in with_patches and after.get("frame_id") and "patches" not in after:
            failures.append(Failure("patches/after", "patches=1 stops working alongside after"))
    listen = timeout if events_for is None else events_for
    failures.extend(_events_failures(f"{base}/events", sensors, timeout, listen))
    if save:
        if isinstance(manifest, _NoArchive):
            failures.extend(_create_failures(f"{base}/archive/manifest.json", manifest, timeout))
        else:
            failures.extend(_save_failures(f"{base}/archive", timeout))
    return list(dict.fromkeys(failures))


def _read_manifest(url: str, timeout: float) -> tuple[Any, list[Failure]]:
    """The manifest, a ``_NoArchive`` when the service has none, or None when it cannot be read,
    and what is wrong with the answer."""
    try:
        status, headers, body = _get(url, timeout)
    except _Broken as broken:
        return None, [broken.failure]
    if status == 404:
        try:
            answer = _parse_json(body)
        except ValueError:
            answer = None
        if isinstance(answer, dict) and answer.get("error") == "archive/none":
            names_railroad = "railroad" in answer
            railroad = answer.get("railroad")
            if railroad is not None and not _is_text(railroad):
                return _NoArchive(None, names_railroad), [
                    Failure("archive/none", f"railroad is {railroad!r}")
                ]
            return _NoArchive(railroad, names_railroad), []
    if status != 200:
        return None, [Failure("archive/status", f"GET {url} answered {status}")]
    failures = []
    if headers.get_content_type() != "application/json":
        failures.append(
            Failure("archive/content-type", f"manifest.json is {headers.get_content_type()}")
        )
    try:
        return r49.parse_manifest(body), failures
    except r49.R49Error as error:
        return None, [*failures, Failure("archive/manifest", f"{error.rule}: {error}")]


def _read_sensors(url: str, timeout: float) -> tuple[list[r49.Sensor] | None, list[Failure]]:
    """The archive's sensors, none when it has no sensors file, or None when the file cannot be
    read, and what is wrong with the answer."""
    try:
        status, _, body = _get(url, timeout)
    except _Broken as broken:
        return None, [broken.failure]
    if status == 404:
        return [], []
    if status != 200:
        return None, [Failure("archive/status", f"GET {url} answered {status}")]
    try:
        return r49.parse_sensors_file(body).sensors, []
    except r49.R49Error as error:
        return None, [Failure("archive/sensors", f"{error.rule}: {error}")]


def fetch_latest(url: str, timeout: float) -> tuple[dict[str, Any], dict[str, _Part]]:
    """The JSON part's fields and the parts by name. A reader takes a name's first part."""
    status, headers, body = _get(url, timeout)
    if status != 200:
        raise _Broken("latest/status", f"latest answered {status}")
    boundary = headers.get_boundary()
    if headers.get_content_type() != "multipart/form-data" or not boundary:
        raise _Broken("latest/content-type", "the answer is not multipart/form-data")
    parts: dict[str, _Part] = {}
    for part in _parse_parts(body, boundary):
        if part.name is not None:
            parts.setdefault(part.name, part)
    json_part = parts.get("json")
    if json_part is None:
        raise _Broken("latest/json-part", "no part named json")
    if json_part.filename is not None:
        raise _Broken("latest/json-part", "the json part has a filename")
    try:
        fields = _parse_json(json_part.body)
    except ValueError as error:
        raise _Broken("latest/json-part", f"the json part is not JSON: {error}") from None
    if not isinstance(fields, dict):
        raise _Broken("latest/json-part", "the json part is not an object")
    return fields, parts


def _latest_failures(
    fields: dict[str, Any],
    parts: dict[str, _Part],
    sensors: set[str],
    size: tuple[int, int] | None,
) -> Iterator[Failure]:
    version = fields.get("version")
    if type(version) is not int or version != 1:
        yield Failure("latest/version", f"version is {version!r}, not the integer 1")
    frame_id, captured_at = fields.get("frame_id"), fields.get("captured_at")
    l1 = fields.get("l1")
    frame = parts.get("frame")
    if frame is None:
        if fields.get("frame_id", "absent") is not None:
            yield Failure("latest/frame-id", "with no frame, frame_id is not null")
        if fields.get("captured_at", "absent") is not None:
            yield Failure("latest/captured-at", "with no frame, captured_at is not null")
        if parts.keys() != {"json"}:
            yield Failure("latest/no-frame-parts", "with no frame, there is a part other than json")
        if isinstance(l1, dict) and any(
            not (isinstance(entry, dict) and entry.get("state") == "unknown")
            for entry in l1.values()
        ):
            yield Failure("latest/no-frame-state", "no frame part while a sensor is not unknown")
    else:
        if not _is_text(frame_id):
            yield Failure("latest/frame-id", f"frame_id is {frame_id!r}, not a non-empty string")
        if not _is_time(captured_at):
            yield Failure(
                "latest/captured-at", f"captured_at {captured_at!r} is not an RFC 3339 time"
            )
        yield from _frame_failures(frame, size)
    yield from _l1_map_failures(l1, sensors)
    yield from _unscored_failures(fields, frame is not None)
    for field, valid in _OPTIONAL.items():
        if field in fields and not valid(fields[field], sensors):
            yield Failure(f"optional/{field}", f"{field} is malformed: {fields[field]!r}")
    yield from _patches_failures(fields, parts)


_UNSCORED = ("track power off", "classifier paused")


def _unscored_failures(fields: dict[str, Any], framed: bool) -> Iterator[Failure]:
    """A score or a patch for a sensor that reads ``unknown`` because nothing is scored, or
    ``timings`` with a frame part while one does."""
    l1 = fields.get("l1")
    if not isinstance(l1, dict):
        return
    unscored = {
        sensor
        for sensor, entry in l1.items()
        if isinstance(entry, dict)
        and entry.get("state") == "unknown"
        and entry.get("reason") in _UNSCORED
    }
    for field in ("scores", "patches"):
        named = fields.get(field)
        if isinstance(named, dict) and unscored & named.keys():
            yield Failure("latest/unscored", f"{field} names a sensor that was not scored")
    if framed and unscored and "timings" in fields:
        yield Failure("latest/unscored", "a frame that was not scored comes with timings")


def _frame_failures(frame: _Part, size: tuple[int, int] | None) -> Iterator[Failure]:
    """What is wrong with the frame part. With ``size`` None, a frame of any size will do."""
    if not frame.filename:
        yield Failure("frame/no-filename", "the frame part has no filename")
    try:
        with Image.open(io.BytesIO(frame.body)) as image:
            image.load()
            found, jpeg_format = image.size, image.format == "JPEG"
    except UnidentifiedImageError:
        # Not Pillow's message: it has an address in it, which defeats check()'s dedupe.
        yield Failure("frame/jpeg", "the frame part is not an image")
        return
    except (OSError, Image.DecompressionBombError) as error:
        yield Failure("frame/jpeg", f"the frame part does not decode: {error}")
        return
    if not jpeg_format:
        yield Failure("frame/jpeg", "the frame part is not a JPEG")
    if size is not None and found != size:
        yield Failure("frame/size", f"the frame is {found}, and camera.resolution is {size}")


def _l1_map_failures(l1: Any, sensors: set[str]) -> Iterator[Failure]:
    if not isinstance(l1, dict):
        yield Failure("l1/shape", "l1 is not an object of sensor id to entry")
        return
    for sensor in sorted(sensors - l1.keys()):
        yield Failure("l1/missing-sensor", f"no L1 entry for {sensor!r}")
    for sensor in sorted(l1.keys() - sensors):
        yield Failure("l1/extra-sensor", f"{sensor!r} is not a sensor in the manifest")
    for sensor, entry in l1.items():
        yield from _l1_entry_failures(sensor, entry)


def _l1_entry_failures(sensor: str, entry: Any) -> Iterator[Failure]:
    state = entry.get("state") if isinstance(entry, dict) else None
    if state == "occupied":
        if not _is_number(entry.get("confidence"), high=1):
            yield Failure("l1/occupied-confidence", f"{sensor!r} has no confidence from 0 to 1")
    elif state == "clear":
        if "confidence" in entry:
            yield Failure("l1/clear-confidence", f"{sensor!r} is clear with a confidence")
    elif state == "unknown":
        if not _is_text(entry.get("reason")):
            yield Failure("l1/unknown-reason", f"{sensor!r} is unknown with no reason")
        if "confidence" in entry:
            yield Failure("l1/unknown-confidence", f"{sensor!r} is unknown with a confidence")
    else:
        yield Failure("l1/state", f"{sensor!r} has no state of occupied, clear or unknown")


def _patches_failures(fields: dict[str, Any], parts: dict[str, _Part]) -> Iterator[Failure]:
    patches = fields.get("patches")
    if not isinstance(patches, dict):
        return
    for sensor, name in patches.items():
        if not isinstance(name, str):
            continue
        part = parts.get(name)
        if part is None:
            yield Failure("patches/missing-part", f"{sensor!r} names part {name!r}: no such part")
        elif not part.filename:
            yield Failure("patches/no-filename", f"part {name!r} has no filename")


def _events_failures(
    url: str, sensors: set[str], timeout: float, listen: float
) -> Iterator[Failure]:
    seen: set[str] = set()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            content_type = response.headers.get_content_type()
            if content_type != "text/event-stream":
                yield Failure("events/content-type", f"the stream is {content_type}")
            for data in _event_data(response, time.monotonic() + listen):
                try:
                    event = _parse_json(data)
                except ValueError:
                    event = None
                sensor = event.get("sensor") if isinstance(event, dict) else None
                if not _is_text(sensor):
                    yield Failure("events/data", f"an event is not an L1 entry: {data!r}")
                elif sensor not in sensors:
                    yield Failure("events/extra-sensor", f"{sensor!r} is not in the manifest")
                else:
                    seen.add(sensor)
                    yield from _l1_entry_failures(sensor, event)
                if seen >= sensors:
                    return
    except urllib.error.HTTPError as error:
        yield Failure("events/status", f"GET {url} answered {error.code}")
        return
    except urllib.error.URLError as error:
        yield Failure("http/unreachable", f"GET {url} failed: {error.reason}")
        return
    except (OSError, HTTPException):
        pass  # A silent or dropped stream ends the reading. What it did not send is below.
    for sensor in sorted(sensors - seen):
        yield Failure("events/missing-sensor", f"no state for {sensor!r} on connecting")


def _save_failures(archive: str, timeout: float) -> list[Failure]:
    """What is wrong with saving, or with not offering it, by what the manifest's answer says."""
    url = f"{archive}/manifest.json"
    try:
        _, headers, body = _send("GET", url, timeout)
        etag = headers.get("ETag")
        if etag is None:
            return _not_offered_failures(archive, body, timeout)
        return _offered_failures(url, etag, body, timeout)
    except _Broken as broken:
        return [broken.failure]


def _not_offered_failures(archive: str, manifest: bytes, timeout: float) -> list[Failure]:
    failures = []
    writes = [
        ("PUT", f"{archive}/manifest.json", manifest),
        ("DELETE", f"{archive}/{_ABSENT_FILE}", None),
    ]
    for method, url, data in writes:
        status, headers, _ = _send(method, url, timeout, data)
        if status != 405 or headers.get("Allow") != "GET":
            message = f"with no ETag, {method} answered {status}, Allow {headers.get('Allow')!r}"
            failures.append(Failure("save/not-offered", message))
    return failures


def _offered_failures(url: str, etag: str, manifest: bytes, timeout: float) -> list[Failure]:
    """Each refusal, on the manifest's own bytes while a service that wrongly takes them comes to
    no harm. A service that takes the one manifest that is not those gets them back."""
    failures = []
    expected = f'"{hashlib.sha256(manifest).hexdigest()}"'
    if etag != expected:
        failures.append(Failure("save/etag", f"the ETag is {etag}, and the bytes make {expected}"))

    def refused(rule: str, status: int, want: int, how: str) -> None:
        if status != want:
            failures.append(Failure(rule, f"{how} answered {status}, not {want}"))

    no_match = _send("PUT", url, timeout, manifest)[0]
    refused("save/if-match-missing", no_match, 428, "a save with no If-Match")
    stale = _send("PUT", url, timeout, manifest, {"If-Match": '"live-check-stale"'})[0]
    refused("save/if-match-stale", stale, 412, "a save with another If-Match")
    foreign = _send("PUT", url, timeout, manifest, {"If-Match": etag, "Origin": _FOREIGN_ORIGIN})[0]
    refused("save/origin", foreign, 403, "a save with a foreign Origin")
    create = _send("PUT", url, timeout, _NOT_A_MANIFEST, {"If-None-Match": "*"})[0]
    refused("create/exists", create, 412, "a create over the archive it read")

    status, headers, body = _send("PUT", url, timeout, b"{}", {"If-Match": etag})
    refused("save/manifest-refused", status, 422, "a save of a manifest with no version")
    if status == 422 and not _has_error_field(body):
        failures.append(Failure("save/manifest-refused", "a 422 has no JSON error field"))
    if 200 <= status < 300:
        written = headers.get("ETag") or f'"{hashlib.sha256(b"{}").hexdigest()}"'
        _send("PUT", url, timeout, manifest, {"If-Match": written})

    status, headers, _ = _send("PUT", url, timeout, manifest, {"If-Match": etag})
    refused("save/rewrite", status, 204, "a rewrite of the same bytes")
    if status == 204 and headers.get("ETag") != etag:
        message = f"a rewrite of the same bytes gave the ETag {headers.get('ETag')}, not {etag}"
        failures.append(Failure("save/rewrite", message))
    return failures


def _create_failures(url: str, no_archive: _NoArchive, timeout: float) -> list[Failure]:
    """What is wrong with creating an archive where there is none, by saving a manifest no service
    may take with ``If-None-Match: *``. It is refused with 422, or 409 when the answer has
    ``"railroad": null``."""
    create = {"If-None-Match": "*"}
    try:
        status, headers, _ = _send("PUT", url, timeout, _NOT_A_MANIFEST)
        if status == 405:
            if headers.get("Allow") == "GET":
                return []
            return [Failure("create/not-offered", f"405 with Allow {headers.get('Allow')!r}")]
        failures = []

        def refused(rule: str, status: int, want: int, how: str) -> None:
            if status != want:
                failures.append(Failure(rule, f"{how} answered {status}, not {want}"))

        refused("create/if-none-match-missing", status, 428, "a save with no If-None-Match")
        foreign = _send("PUT", url, timeout, _NOT_A_MANIFEST, create | {"Origin": _FOREIGN_ORIGIN})
        refused("create/origin", foreign[0], 403, "a create with a foreign Origin")
        status, _, body = _send("PUT", url, timeout, _NOT_A_MANIFEST, create)
        if not (status == 409 and no_archive.names_railroad and no_archive.railroad is None):
            refused("create/refused", status, 422, "a create of a body that is no manifest")
            if status == 422 and not _has_error_field(body):
                failures.append(Failure("create/refused", "a 422 has no JSON error field"))
        return failures
    except _Broken as broken:
        return [broken.failure]


def _has_error_field(body: bytes) -> bool:
    try:
        answer = _parse_json(body)
    except ValueError:
        return False
    return isinstance(answer, dict) and _is_text(answer.get("error"))


def _event_data(lines: Iterable[bytes], deadline: float) -> Iterator[bytes]:
    """The data of each event ``EventSource.onmessage`` would see, until ``deadline``."""
    data: list[bytes] = []
    named = False
    for raw in lines:
        if time.monotonic() > deadline:
            return
        line = raw.rstrip(b"\r\n")
        if not line:
            if data and not named:
                yield b"\n".join(data)
            data, named = [], False
        elif line.startswith(b"data:"):
            data.append(line.removeprefix(b"data:").removeprefix(b" "))
        elif line.startswith(b"event:"):
            named = True


def _by_sensor(value: Any, sensors: set[str], valid: Callable[[Any], bool]) -> bool:
    return isinstance(value, dict) and all(
        sensor in sensors and valid(entry) for sensor, entry in value.items()
    )


def _has_numbers(value: Any, keys: tuple[str, ...]) -> bool:
    return isinstance(value, dict) and all(_is_number(value[key]) for key in keys if key in value)


def _is_count(value: Any) -> bool:
    return type(value) is int and value >= 0


def _is_camera(value: Any) -> bool:
    return (
        _has_numbers(value, ("rate_fps", "frame_age_ms"))
        and value.get("state", "ok") in ("ok", "lost")
        and all(_is_text(value[key]) for key in ("model", "usb_id") if key in value)
        and ("mode_asked" not in value or _is_mode(value["mode_asked"], with_rate=True))
        and ("mode_got" not in value or _is_mode(value["mode_got"], with_rate=False))
    )


def _is_mode(value: Any, with_rate: bool) -> bool:
    """A ``width`` and ``height`` in whole pixels, and with ``with_rate`` a ``rate_fps``."""
    return (
        isinstance(value, dict)
        and all(_is_size(value.get(key)) for key in ("width", "height"))
        and (not with_rate or _is_number(value.get("rate_fps")))
    )


def _is_size(value: Any) -> bool:
    return type(value) is int and value > 0


def _is_processor(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and _is_text(value.get("cpu"))
        and ("gpu" not in value or _is_text(value["gpu"]))
    )


def _is_patch_part(value: Any) -> bool:
    return isinstance(value, str) and _PATCH_PART.fullmatch(value) is not None


def _is_drift(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    if "unmeasured" in value:
        return _is_text(value["unmeasured"])
    tolerance: Any = value.get("tolerance_px")
    if "failed" in value:
        return (
            _is_text(value["failed"])
            and _is_number(tolerance)
            and value.get("past") is True
            and not {"px", "alignment", "error_px"} & value.keys()
        )
    error: Any = value.get("error_px")
    return (
        _is_number(value.get("px"))
        and _is_alignment(value.get("alignment"))
        and _is_number(error)
        and _is_number(tolerance)
        and value.get("past") is (error > tolerance)
    )


def _is_alignment(value: Any) -> bool:
    """Nine finite numbers of any sign, the last 1."""
    return (
        isinstance(value, list)
        and len(value) == 9
        and all(
            isinstance(n, int | float) and not isinstance(n, bool) and math.isfinite(n)
            for n in value
        )
        and value[8] == 1
    )


def _is_l0(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and _is_text(value.get("frame_id"))
        and _is_time(value.get("captured_at"))
        and isinstance(value.get("detections"), list)
        and all(_is_detection(detection) for detection in value["detections"])
    )


def _is_detection(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    centre: Any = value.get("centre")
    return (
        isinstance(centre, dict)
        and _is_real(centre.get("x"))
        and _is_real(centre.get("y"))
        and _is_number(value.get("length"))
        and _is_number(value.get("width"))
        and _is_real(value.get("angle"))
        and _is_text(value.get("class"))
        and _is_number(value.get("confidence"), high=1)
    )


def _is_detector(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    if value.get("state") == "failed":
        return _is_text(value.get("reason"))
    return (
        value.get("state") == "ok"
        and _is_classifier(value)
        and ("model" not in value or _is_text(value["model"]))
        and ("every_s" not in value or (_is_number(value["every_s"]) and value["every_s"] > 0))
        and ("every_s" in value) == isinstance(value.get("paused"), bool)
    )


def _is_classifier(value: Any) -> bool:
    """``engine``, ``device`` and an optional ``dpt``, as ``classifier`` and an ``ok`` detector
    give them, and the ``version`` that ``classifier`` may give."""
    return (
        isinstance(value, dict)
        and _is_text(value.get("engine"))
        and _is_text(value.get("device"))
        and ("version" not in value or _is_text(value["version"]))
        and ("dpt" not in value or (_is_number(value["dpt"]) and value["dpt"] > 0))
    )


def _is_delays(value: Any) -> bool:
    """A period's figures, with at most 10 of its slowest results, slowest first, and its rows
    by load."""
    if not (
        isinstance(value, dict)
        and _is_time(value.get("since"))
        and _is_count(value.get("count"))
        and all(_is_number(value.get(key)) for key in ("max_ms", "median_ms", "mean_ms"))
        and _is_by_load(value.get("by_load"))
    ):
        return False
    slowest: Any = value.get("slowest")
    if not (
        isinstance(slowest, list)
        and len(slowest) <= _SLOWEST
        and all(_is_slow_result(result) for result in slowest)
    ):
        return False
    delays = [result["service_delay_ms"] for result in slowest]
    return delays == sorted(delays, reverse=True)


def _is_slow_result(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and _is_time(value.get("at"))
        and all(
            _is_number(value.get(key))
            for key in ("service_delay_ms", "capture_ms", "decode_ms", "cut_ms", "classify_ms")
        )
        and _is_count(value.get("sensors"))
        and isinstance(value.get("detector"), bool)
        and isinstance(value.get("drift"), bool)
    )


def _is_by_load(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and value.keys() <= {"neither", "detector", "drift"}
        and all(
            isinstance(row, dict)
            and _is_count(row.get("count"))
            and row["count"] > 0
            and _is_number(row.get("max_ms"))
            and _is_number(row.get("median_ms"))
            for row in value.values()
        )
    )


def _is_last_message(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and isinstance(value.get("message"), dict)
        and _is_time(value.get("time"))
    )


def _is_by_profile(value: Any) -> bool:
    return isinstance(value, dict) and all(_is_last_message(entry) for entry in value.values())


_OPTIONAL: dict[str, Callable[[Any, set[str]], bool]] = {
    "l0": lambda value, _: _is_l0(value),
    "detector": lambda value, _: _is_detector(value),
    "classifier": lambda value, _: (
        _is_classifier(value) and isinstance(value.get("paused", False), bool)
    ),
    "processor": lambda value, _: _is_processor(value),
    "scores": lambda value, sensors: _by_sensor(value, sensors, lambda v: _is_number(v, high=1)),
    "threshold": lambda value, _: _is_number(value, high=1),
    "patches": lambda value, sensors: _by_sensor(value, sensors, _is_patch_part)
    and len(set(value.values())) == len(value),
    "times": lambda value, _: isinstance(value, dict)
    and all(_is_text(frame_id) and _is_number(ms) for frame_id, ms in value.items()),
    "changes": lambda value, sensors: _by_sensor(value, sensors, _is_count),
    "timings": lambda value, _: _has_numbers(
        value,
        (
            "capture_ms",
            "decode_ms",
            "cut_ms",
            "classify_ms",
            "service_delay_ms",
            "service_spread_ms",
            "report_delay_ms",
            "spread_ms",
            "predicted_delay_ms",
            "rate_fps",
            "detect_ms",
            "l0_rate_fps",
            "l0_age_ms",
        ),
    )
    and _is_count(value.get("sensors", 0)),
    "delays": lambda value, _: _is_delays(value),
    "camera": lambda value, _: _is_camera(value),
    "drift": lambda value, _: _is_drift(value),
    "last_messages": lambda value, sensors: _by_sensor(value, sensors, _is_by_profile),
}


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value)


def _is_real(value: Any) -> bool:
    """A finite JSON number of either sign."""
    return isinstance(value, int | float) and not isinstance(value, bool)


def _is_time(value: Any) -> bool:
    """An RFC 3339 time with an offset, which ``Date.parse`` and Python both read."""
    if not (isinstance(value, str) and _TIME.fullmatch(value)):
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def _is_number(value: Any, high: float = sys.float_info.max) -> bool:
    """A finite JSON number from 0 to ``high``. Every number in the contract is one."""
    return isinstance(value, int | float) and not isinstance(value, bool) and 0 <= value <= high


def _get(url: str, timeout: float) -> tuple[int, Message, bytes]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return response.status, response.headers, response.read()
    except urllib.error.HTTPError as error:
        with error:
            return error.code, error.headers, error.read()
    except (OSError, HTTPException) as error:
        raise _Broken("http/unreachable", f"GET {url} failed: {error}") from None


def _send(
    method: str,
    url: str,
    timeout: float,
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, Message, bytes]:
    """Any answer at all, with its body, a refusal's too."""
    request = urllib.request.Request(url, data, headers or {}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.headers, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read()
    except (OSError, HTTPException) as error:
        raise _Broken("http/unreachable", f"{method} {url} failed: {error}") from None


def _parse_json(data: bytes) -> Any:
    """JSON as ``JSON.parse`` reads it, which refuses NaN and Infinity."""

    def refuse(constant: str) -> None:
        raise ValueError(f"{constant} is not JSON")

    try:
        return json.loads(data.decode(), parse_constant=refuse)
    except RecursionError:
        raise ValueError("nested too deep") from None


def _parse_parts(body: bytes, boundary: str) -> list[_Part]:
    """Split a multipart body as a browser does: CRLF only, and a closing delimiter."""
    parts = []
    for segment in (b"\r\n" + body).split(b"\r\n--" + boundary.encode())[1:]:
        if segment.startswith(b"--"):
            return parts
        head, _, payload = segment.partition(b"\r\n\r\n")
        headers = BytesHeaderParser().parsebytes(head.lstrip(b"\r\n"))
        parts.append(_Part(_param(headers, "name"), _param(headers, "filename"), payload))
    raise _Broken("latest/multipart", "the multipart body has no closing delimiter")


def _param(headers: Message, key: str) -> str | None:
    value = headers.get_param(key, header="content-disposition")
    return value if isinstance(value, str) else None


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="live-check", description="Check a running implementation against LIVE.md."
    )
    parser.add_argument("base_url", help="the URL that latest, events and archive/ sit under")
    parser.add_argument(
        "--save",
        action="store_true",
        help="also check saving, which rewrites manifest.json with the bytes it holds",
    )
    args = parser.parse_args(argv)
    failures = check(args.base_url, save=args.save)
    for failure in failures:
        print(f"{failure.rule}: {failure.message}")
    if failures:
        sys.exit(1)
    print("conforms to LIVE.md")
